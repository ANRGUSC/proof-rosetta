"""Interactive, advisory Lean checks. One package and document per JSON-lines session."""
import argparse
import json
import os
from pathlib import Path
import queue
import re
import signal
import subprocess
import sqlite3
import sys
import threading
import time

from check_lean import select_lake


def snapshot(root, document):
    """Watch package sources and local build products, excluding the in-memory draft."""
    files = {}
    for directory, dirs, names in os.walk(root, onerror=raise_io):
        dirs[:] = [d for d in dirs if not d.startswith(".")]
        for name in names:
            path = Path(directory) / name
            if path != document and (name.endswith(".lean") or name in (
                    "lean-toolchain", "lake-manifest.json", "lakefile.toml")):
                stat = path.stat()
                files[path] = (stat.st_mtime_ns, stat.st_ctime_ns, stat.st_size, stat.st_ino)
    for path in (root / ".lake/build/lib/lean").rglob("*"):
        if not path.name.endswith((".olean", ".olean.private", ".olean.server", ".ir")):
            continue
        stat = path.stat()
        files[path] = (stat.st_mtime_ns, stat.st_ctime_ns, stat.st_size, stat.st_ino)
    return files


def change(previous, text):
    """One range edit. Keep the unchanged prefix on the server (UTF-16 positions)."""
    start = 0
    for a, b in zip(previous, text):
        if a != b:
            break
        start += 1
    if not start or "\r" in previous:
        return dict(text=text)

    def position(offset):
        line = previous.count("\n", 0, offset)
        tail = previous[previous.rfind("\n", 0, offset) + 1:offset]
        return dict(line=line, character=len(tail.encode("utf-16-le")) // 2)

    return dict(range=dict(start=position(start), end=position(len(previous))), text=text[start:])


def raise_io(error):
    raise error


def read_frames(stream, messages, session=None):
    try:
        while True:
            size = None
            while True:
                line = stream.readline()
                if not line:
                    raise EOFError("Lean closed the connection")
                if not line.strip():
                    break
                key, value = line.split(b":", 1)
                if key.lower() == b"content-length":
                    size = int(value)
            if not size:
                raise ValueError("Missing LSP message size")
            if session is not None:
                session.received_bytes += size
            messages.put(json.loads(stream.read(size)))
    except (EOFError, ValueError, OSError) as exc:
        messages.put(RuntimeError(str(exc)))


class Session:
    def __init__(self, root, module, timeout=90, threads=None):
        if not re.fullmatch(r"[A-Za-z_]\w*(?:\.[A-Za-z_]\w*)*", module):
            raise ValueError("Expected a Lean module name")
        self.root = root.resolve()
        self.document = self.root.joinpath(*module.split(".")).with_suffix(".lean")
        if self.document.resolve() != self.document:
            raise ValueError("Draft path must not traverse symlinks")
        self.uri = self.document.as_uri()
        self.timeout = timeout
        self.proc = None
        self.serial = 0
        self.previous = ""
        self.sent_bytes = self.received_bytes = self.starts = 0
        self.startup_s = self.opening_s = self.scan_s = 0.0
        self.threads = threads

    def close(self):
        proc = self.proc
        if not proc:
            return
        try:
            if proc.poll() is None:
                self.request("shutdown", None, timeout=1)
                self.send(method="exit", params=None)
                proc.wait(timeout=1)
        except (OSError, RuntimeError, ValueError, subprocess.TimeoutExpired):
            # Also handle a timed-out or crashed language server.
            if proc.poll() is None:
                if os.name == "posix":
                    try:
                        os.killpg(proc.pid, signal.SIGKILL)
                    except ProcessLookupError:
                        pass
                else:
                    proc.kill()
        finally:
            self.proc = None
            proc.wait()
            self.reader.join(timeout=1)
            try:
                proc.stdin.close()
            except BrokenPipeError:
                pass
            proc.stdout.close()

    def send(self, **fields):
        body = json.dumps(dict(jsonrpc="2.0", **fields)).encode()
        self.sent_bytes += len(body)
        self.proc.stdin.write(f"Content-Length: {len(body)}\r\n\r\n".encode() + body)
        self.proc.stdin.flush()

    def request(self, method, params, *, timeout=None):
        self.serial += 1
        self.send(id=self.serial, method=method, params=params)
        deadline = time.monotonic() + (self.timeout if timeout is None else timeout)
        while True:
            try:
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    raise queue.Empty
                message = self.messages.get(timeout=remaining)
            except queue.Empty:
                raise TimeoutError(f"Timed out waiting for {method}") from None
            if isinstance(message, Exception):
                raise message
            if "method" in message:
                if "id" in message:
                    self.send(id=message["id"], result=None)
                elif message["method"] == "textDocument/publishDiagnostics":
                    data = message["params"]
                    if data["uri"] == self.uri and data.get("version") == self.version:
                        self.diagnostics = data["diagnostics"]
            elif message.get("id") == self.serial:
                if "result" not in message:
                    raise RuntimeError(str(message.get("error", "Invalid LSP reply")))
                return message["result"]

    def start(self, state):
        start = time.perf_counter()
        pin = (self.root / "lean-toolchain").read_text(encoding="utf-8-sig").strip()
        if not pin or pin.startswith("-") or any(c.isspace() for c in pin):
            raise ValueError("Invalid lean-toolchain")
        env = dict(os.environ, ELAN_TOOLCHAIN=pin, GIT_ALLOW_PROTOCOL="file",
                   MATHLIB_NO_CACHE_ON_UPDATE="1")
        lake = select_lake(self.root, pin, env, sys.stderr, offline=True)
        if lake[0] == "wsl":
            raise RuntimeError("Run draft_lean.py inside WSL for Linux document URIs")
        self.state, self.version = state, 0
        self.messages = queue.Queue()
        self.starts += 1
        if self.threads:
            env["LEAN_NUM_THREADS"] = str(self.threads)
        self.proc = subprocess.Popen([*lake, "env", "lean", "--server", "-Dserver.reportDelayMs=0"],
                                     start_new_session=os.name == "posix",
                                     cwd=self.root, env=env, stdin=subprocess.PIPE, stdout=subprocess.PIPE)
        self.reader = threading.Thread(target=read_frames, args=(self.proc.stdout, self.messages, self), daemon=True)
        self.reader.start()
        init = self.request("initialize", dict(processId=None, rootUri=self.root.as_uri(), capabilities={}))
        sync = init["capabilities"].get("textDocumentSync")
        self.incremental = (sync.get("change") if isinstance(sync, dict) else sync) == 2
        self.send(method="initialized", params={})
        self.startup_s += time.perf_counter() - start

    def search(self, name):
        """Bounded textual candidates, never proof evidence."""
        if not isinstance(name, str) or not name.strip():
            raise ValueError("Supply part of a declaration name")
        pattern = re.compile(r"\b(?:theorem|lemma|def|abbrev|class|structure)\s+([\w.']+)")
        hits = []
        for source in sorted(snapshot(self.root, self.document)):
            if source.suffix != ".lean":
                continue
            for line, text in enumerate(source.read_text(encoding="utf-8-sig").splitlines(), 1):
                match = pattern.search(text)
                if match and name.casefold() in match[1].casefold():
                    module = ".".join(source.relative_to(self.root).with_suffix("").parts)
                    hits.append(dict(module=module, line=line, candidate=text.strip()[:300]))
                    if len(hits) == 25:
                        return hits
        return hits

    def check(self, text, goal=None):
        return self.batch([dict(text=text, goal=goal)])[0]

    def _snapshot(self):
        start = time.perf_counter()
        state = snapshot(self.root, self.document)
        self.scan_s += time.perf_counter() - start
        return state

    def batch(self, edits):
        """Amortize both filesystem walks across a transaction. Discard all on drift."""
        if not isinstance(edits, list) or not 1 <= len(edits) <= 256:
            raise ValueError("Expected 1–256 edits")
        try:
            state = self._snapshot()
            if self.proc and (state != self.state or self.proc.poll() is not None):
                self.close()
            results = [self._edit(state, **edit) for edit in edits]
            if self._snapshot() != state:
                raise RuntimeError("Package changed while checking. Rebuild dependencies and retry.")
            return results
        except Exception:
            self.close()
            raise

    def _edit(self, state, text, goal=None):
        if not isinstance(text, str) or (goal is not None and (
                not isinstance(goal, list) or len(goal) != 2 or
                any(type(n) is not int or n < 0 for n in goal))):
            raise ValueError("Supply text and optionally goal [line, UTF-16 column], zero-based")
        if not self.proc:
            self.start(state)
        self.version += 1
        self.diagnostics = None
        doc = dict(uri=self.uri, version=self.version)
        if self.version == 1:
            opening = time.perf_counter()
            self.send(method="textDocument/didOpen",
                      params=dict(textDocument=dict(doc, languageId="lean4", text=text)))
        else:
            self.send(method="textDocument/didChange",
                      params=dict(textDocument=doc, contentChanges=[change(self.previous, text)
                      if getattr(self, "incremental", False) else dict(text=text)]))
        self.request("textDocument/waitForDiagnostics", doc)
        if self.version == 1:
            self.opening_s += time.perf_counter() - opening
        if self.diagnostics is None:
            raise RuntimeError("Missing diagnostics for this document version")
        result = dict(draft=True, version=self.version, diagnostics=self.diagnostics)
        if goal is not None:
            result["goal"] = self.request("$/lean/plainGoal", dict(
                textDocument=dict(uri=self.uri), position=dict(line=goal[0], character=goal[1])))
        self.previous = text
        return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("package", type=Path)
    parser.add_argument("module")
    parser.add_argument("--idle", type=int, default=600, help="Idle lifetime in seconds")
    args = parser.parse_args()
    if args.idle <= 0:
        parser.error("--idle must be positive")
    session = Session(args.package, args.module)
    lines = queue.Queue()

    def read_lines():
        with os.fdopen(os.dup(sys.stdin.fileno()), encoding="utf-8") as stream:
            for line in stream:
                lines.put(line)
        lines.put(None)

    threading.Thread(target=read_lines, daemon=True).start()
    try:
        while True:
            try:
                line = lines.get(timeout=args.idle)
            except queue.Empty:
                break
            if line is None:
                break
            try:
                data = json.loads(line)
                if isinstance(data, dict) and set(data) == {"search"}:
                    result = dict(draft=True, candidates=session.search(data["search"]))
                elif isinstance(data, dict) and set(data) == {"batch"}:
                    result = dict(draft=True, edits=session.batch(data["batch"]))
                elif isinstance(data, dict) and set(data) == {"sweep"}:
                    from proof_search import sweep
                    result = dict(draft=True, results=sweep(session, **data["sweep"]))
                elif isinstance(data, dict) and "portfolio" in data:
                    from proof_search import search
                    result = search(session, **data["portfolio"])
                elif data == {"reset": True}:
                    session.close()
                    result = dict(reset=True)
                else:
                    result = session.check(**data)
            except (ValueError, KeyError, TypeError, OSError, RuntimeError, sqlite3.Error) as exc:
                result = dict(draft=True, error=str(exc),
                              fallback=["check_lean.py", str(args.package), "--offline", "--target", args.module])
            print(json.dumps(result), flush=True)
    finally:
        session.close()


if __name__ == "__main__":
    main()
