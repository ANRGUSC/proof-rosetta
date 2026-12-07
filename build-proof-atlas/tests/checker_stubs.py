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
