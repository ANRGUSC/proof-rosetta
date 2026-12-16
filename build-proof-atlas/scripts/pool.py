"""A package-scoped, advisory Lean pool. No cache entry is proof evidence."""
from collections import Counter
from concurrent.futures import Future, TimeoutError as FutureTimeout
import json
import os
from pathlib import Path
import re
import signal
import subprocess
import sys
from threading import Lock, Thread
import time

from check_lean import select_lake
from draft_lean import Session, snapshot


def _read(path):
    try:
        return Path(path).read_text()
    except OSError:
        return ""


def capacity():
    """Linux host/cgroup-v2 limits where available, portable fallback elsewhere."""
    cpus = len(os.sched_getaffinity(0)) if hasattr(os, "sched_getaffinity") else os.cpu_count() or 1
    limit = _read("/sys/fs/cgroup/cpu.max").split()
    if len(limit) == 2 and limit[0].isdigit() and int(limit[1]) > 0:
        cpus = min(cpus, max(1, int(limit[0]) // int(limit[1])))
    mem = re.search(r"MemAvailable:\s*(\d+)", _read("/proc/meminfo"))
    mb = int(mem[1]) // 1024 if mem else 4096
    bound, used = (_read("/sys/fs/cgroup/memory." + k).strip() for k in ("max", "current"))
    if bound.isdigit() and used.isdigit():
        mb = min(mb, max(0, (int(bound) - int(used)) // (1 << 20)))
    return cpus, mb


def resources(requested, backend, budget, waves, quick=False, threads=None):
    """Select lanes. Prefer native Lean command parallelism on small frontiers."""
    if type(requested) is not int or not 0 <= requested <= 64:
        raise ValueError("Expected 0–64 workers")
    if backend not in ("auto", "lsp", "shared"):
        raise ValueError("Expected auto, lsp or shared backend")
    if threads is not None:
        if backend == "lsp" or type(threads) is not int or not 1 <= threads <= 64:
            raise ValueError("Choose 1–64 Lean threads for a shared process")
        backend = "shared"
    cpus, available = capacity()
    if budget is not None and budget <= 0:
        raise ValueError("Expected a positive memory budget")
    mb = min(available, budget) if budget is not None else int(available * .75)
    width = max(map(len, waves), default=1)
    lanes = min(width, cpus, requested or (1 + (width-1)//(16 if quick else 6)))
    if backend == "auto":
        # A one-shot sweep can finish without ever importing the Lean tactic driver.
        # When RAM is tight prefer one lazy incremental document over loading it eagerly.
        backend = "lsp" if mb < 1152 or (lanes == 1 and len(waves) <= 2) else "shared"
    # Initial admission estimates, not process RSS limits. A hard limit requires OS isolation.
    memory_slots = (mb - 640) // 96 if backend == "shared" else mb // 768
    lanes = max(1, min(lanes, memory_slots, 64))
    runtime = threads or (lanes if requested else max(2, lanes))
    return dict(workers_requested=requested, workers=lanes, backend=backend, cpus=cpus,
                budget_mb=mb, available_mb=available,
                threads=min(cpus, runtime, max(1, memory_slots)) if backend == "shared" else min(cpus, runtime))


def kill(proc):
    if os.name == "posix":
        try:
            os.killpg(proc.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
    elif proc.poll() is None:
        proc.kill()


class Shared:
    """One imported environment, separate immutable command states per RPC."""
    def __init__(self, root, imports, threads, timeout):
        self.root, self.imports, self.threads, self.timeout = root, imports, threads, timeout
        self.guard, self.pending_lock = Lock(), Lock()
        self.proc, self.serial = None, 0
        self.stats = Counter()

    def _read(self, proc, pending):
        tail = []
        try:
            for line in proc.stdout:
                self.stats["received_bytes"] += len(line)
                if not line.startswith(b"ROSETTA "):
                    tail = (tail + [line.decode(errors="replace")[:250]])[-4:]
                    continue
                msg = json.loads(line[8:])
                payload = msg["result"]
                if not isinstance(payload, dict):
                    raise ValueError("Invalid Lean worker response")
                with self.pending_lock:
                    fut = pending.pop(msg["id"])
                fut.set_result(payload)
        except (OSError, ValueError, KeyError, TypeError) as exc:
            tail.append(str(exc))
        finally:
            with self.pending_lock:
                for fut in pending.values():
                    fut.set_exception(RuntimeError("Lean draft service stopped. " + " ".join(tail)))
                pending.clear()
                pending[None] = None  # no send after the reader has begun shutdown

    def _send(self, i, msg):
        future = Future()
        with self.pending_lock:
            if None in self.pending or not self.reader.is_alive() or self.proc.poll() is not None:
                raise RuntimeError("Lean draft service exited")
            self.pending[i] = future
        data = (json.dumps(msg, ensure_ascii=False) + "\n").encode()
        self.proc.stdin.write(data)
        self.proc.stdin.flush()
        self.stats["sent_bytes"] += len(data)
        return future

    def _stop(self, force):
        if not self.proc:
            return
        p, self.proc = self.proc, None
        if force:
            kill(p)
        try:
            p.stdin.close()
        except BrokenPipeError:
            pass
        try:
            p.wait(timeout=2)
        except subprocess.TimeoutExpired:
            kill(p)
            p.wait()
        self.reader.join(timeout=2)
        p.stdout.close()

    def _start(self):
        start = time.perf_counter()
        pin = (self.root/"lean-toolchain").read_text(encoding="utf-8-sig").strip()
        if not pin or pin.startswith("-") or any(c.isspace() for c in pin):
            raise ValueError("Invalid lean-toolchain")
        env = dict(os.environ, ELAN_TOOLCHAIN=pin, GIT_ALLOW_PROTOCOL="file",
                   MATHLIB_NO_CACHE_ON_UPDATE="1")
        lake = select_lake(self.root, pin, env, sys.stderr, offline=True)
        cmd = [*lake, "env", "lean", f"-j{self.threads}", "--run", str(Path(__file__).with_name("Pool.lean").resolve())]
        self.proc = subprocess.Popen(cmd, cwd=self.root, env=env, stdin=subprocess.PIPE,
                                     stdout=subprocess.PIPE, start_new_session=os.name == "posix")
        self.pending = {}
        self.reader = Thread(target=self._read, args=(self.proc, self.pending), daemon=True)
        self.reader.start()
        try:
            data = self._send(0, self.imports).result(self.timeout)
            self.stats["import_s"] += data["import_ns"] / 1e9
            self.stats["starts"] += 1
            self.stats["startup_s"] += time.perf_counter()-start
        except BaseException as exc:
            self._stop(True)
            if isinstance(exc, FutureTimeout):
                raise TimeoutError("Lean worker exceeded the startup deadline") from exc
            raise

    def start(self):
        with self.guard:
            if not self.proc:
                self._start()

    def close(self):
        with self.guard:
            self._stop(False)

    def check(self, context, body, lines):
        with self.guard:
            if not self.proc:
                self._start()
            p = self.proc
            self.serial += 1
            i = self.serial
            sent = time.perf_counter()
            try:
                reply = self._send(i, dict(id=i, body=body, context=context))
            except (OSError, RuntimeError):
                self._stop(True)
                raise
        try:
            result = reply.result(self.timeout)
        except (OSError, RuntimeError, FutureTimeout) as exc:
            with self.guard:
                if p is self.proc:
                    self._stop(True)
            if isinstance(exc, FutureTimeout):
                raise TimeoutError("Lean worker exceeded the draft deadline") from exc
            raise
        elapsed = time.perf_counter() - sent
        if "error" in result:
            raise RuntimeError(result["error"][:800])
        with self.guard:
            self.stats["rpc_s"] += elapsed
            core = (result["body_ns"] + result["context_ns"]) / 1e9
            self.stats["rpc_other_s"] += max(0, elapsed - core)
            self.stats["context_hits"] += int(result["reused"] > 0)
            self.stats["context_bytes_reused"] += result["reused"]
            self.stats["body_s"] += result["body_ns"] / 1e9
            self.stats["context_s"] += result["context_ns"] / 1e9
        for msg in result["diagnostics"]:
            msg["range"] = dict(start=dict(line=msg.pop("line")+lines))
        return dict(draft=True, diagnostics=result["diagnostics"], version=i)


class Lane:
    """Keep only known helpers and the exact generated prerequisite closure."""
    def __init__(self, server):
        self.root, self.server, self.context = server.root, server, ""
        self.helpers = [_read(Path(__file__).with_name(f)) for f in ("Portfolio.lean", "Semantic.lean")]

    def check(self, text):
        imports = re.match(r"(?:import [^\n]+\n)+", text)
        if not imports or not set(imports[0].splitlines()).issubset(self.server.imports.splitlines()):
            raise ValueError("Unexpected draft imports")
        body = text[imports.end():]
        prefix = ""
        for helper in self.helpers:
            if helper and body.startswith(helper+"\n"):
                prefix += helper+"\n"
                body = body[len(helper)+1:]
        if self.context and body.startswith(self.context+"\n"):
            prefix += self.context
            body = body[len(self.context):]
        return self.server.check(prefix, body, imports[0].count("\n") + prefix.count("\n"))


class DraftPool:
    """Pass one pool to repeated execute calls. Never reuse across package or code changes."""
    def __init__(self, timeout=300):
        self.timeout, self.sessions, self.server, self.key = timeout, [], None, None
        self.run_lock = Lock()
        self.locks = {}

    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.close()

    def close(self):
        if self.server:
            self.server.close()
        else:
            for session in self.sessions:
                session.close()
        self.sessions, self.key, self.server = [], None, None
        self.locks.clear()

    def metrics(self):
        if self.server:
            return self.server.stats.copy()
        return Counter(starts=sum(s.starts for s in self.sessions),
                       startup_s=sum(s.startup_s for s in self.sessions),
                       opening_s=sum(s.opening_s for s in self.sessions),
                       scan_s=sum(s.scan_s for s in self.sessions),
                       sent_bytes=sum(s.sent_bytes for s in self.sessions),
                       received_bytes=sum(s.received_bytes for s in self.sessions))

    def prepare(self, root, imports, quick, cfg, fallback, locks=None):
        locks = locks or {}
        # Changing the number of active RPCs need not restart a fixed-size Lean runtime.
        processes = 1 if cfg["backend"] == "shared" else cfg["workers"]
        key = (root, imports, quick, cfg["backend"], processes, cfg["threads"], snapshot(root, None))
        if self.key == key and all(self.locks.get(k, v) == v for k,v in locks.items()):
            self.locks.update(locks)
            if self.server and len(self.sessions) != cfg["workers"]:
                self.sessions = [Lane(self.server) for _ in range(cfg["workers"])]
            cfg["backend"] = "shared" if self.server else "lsp"
            cfg["workers"] = len(self.sessions)
            return self.metrics()
        self.close()
        if cfg["backend"] == "shared":
            extra = "" if quick else "import Lean.Elab.Tactic.Basic\nimport Lean.Util.Sorry\n"
            self.server = Shared(root, extra + imports + "\n", cfg["threads"], self.timeout)
            try:
                self.server.start()
                self.sessions = [Lane(self.server) for _ in range(cfg["workers"])]
            except (OSError, RuntimeError, FutureTimeout) as exc:
                self.close()
                if not fallback:
                    raise
                cfg.update(backend="lsp", workers=1, fallback=str(exc)[:500])
        if not self.server:
            self.sessions = [Session(root, f"RosettaDraft{i}", timeout=self.timeout,
                                     threads=max(1, cfg["threads"] // cfg["workers"]))
                             for i in range(cfg["workers"])]
        self.key = key
        self.locks.update(locks)
        return Counter()
