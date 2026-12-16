"""Launch a test checker from both subprocess and Lake on the host platform."""
import os
from pathlib import Path
import stat
import sys


def checker_launcher(script: Path) -> Path:
    if os.name == "nt":
        launcher = script.with_suffix(".cmd")
        launcher.write_text(f'@"{sys.executable}" "%~dp0{script.name}" %*\n', encoding="utf-8")
        return launcher
    script.chmod(script.stat().st_mode | stat.S_IXUSR)
    return script


def lake_checker_for_test():
    """Only stub the external checker subprocess on explicitly requested test runs.

    Lean compilation, declaration export, root validation and receipt construction stay live.
    The production verifier does not inspect this environment variable.
    """
    import contextlib
    import subprocess
    from unittest.mock import patch
    if os.environ.get("PROOF_ATLAS_TEST_STUB_EXTERNAL_LAKE") != "1":
        return contextlib.nullcontext()
    run = subprocess.run

    def invoke(cmd, *args, **kwargs):
        if isinstance(cmd,list) and "check" in cmd and "--paranoid" in cmd:
            pos = cmd.index("check")
            assert cmd[pos+1] == "--paranoid" and len(cmd) == pos+3
            assert cmd[-1].startswith("--from-export=")
            path = Path(cmd[-1].split("=",1)[1])
            assert path.is_file() and path.stat().st_size > 0
            return subprocess.CompletedProcess(cmd,0,b"test double accepted export\n",b"")
        return run(cmd,*args,**kwargs)
    return patch.object(subprocess,"run",side_effect=invoke)


def check_fixture_kernels(test, result, verify_ci, pin, targets):
    kernels = result["kernels_checked"]
    test.assertEqual(kernels[:3], ["lean-kernel", "comparator", "lean4checker"])
    if verify_ci.supports_lake_paranoid(pin):
        test.assertEqual(kernels[3], "lake-check-paranoid")
        test.assertTrue(set(kernels[4:]) <= set(verify_ci.KNOWN_PARANOID_KERNELS))
        export = result["challenge_harness"]["lean"]["paranoid_export"]
        test.assertEqual(export["modules"], ["Solution"])
        test.assertEqual(len(export["declarations"]), targets)
        test.assertRegex(export["sha256"],r"^[a-f0-9]{64}$")
    else:
        test.assertEqual(len(kernels), 3)
