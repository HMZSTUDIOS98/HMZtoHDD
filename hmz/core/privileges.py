"""Windows UAC / Administrator privilege helpers."""

from __future__ import annotations

import ctypes
import subprocess
import sys
from pathlib import Path


def is_admin() -> bool:
    """Return True if the current process has Administrator privileges."""
    if sys.platform != "win32":
        return False
    try:
        return bool(ctypes.windll.shell32.IsUserAnAdmin())
    except Exception:
        return False


def format_elevation_params(raw_args: list[str], *, frozen: bool | None = None, script_path: str | None = None) -> str:
    """Safely quote Windows command-line arguments using subprocess.list2cmdline."""
    is_frozen = getattr(sys, "frozen", False) if frozen is None else frozen
    if is_frozen:
        argv = list(raw_args)
    else:
        script = script_path or str(Path(sys.argv[0]).resolve())
        argv = [script, *raw_args]
    return subprocess.list2cmdline(argv)


def relaunch_as_admin(extra_args: list[str] | None = None) -> bool:
    """Relaunch the current Python script or frozen EXE with UAC elevation.

    Returns True if ShellExecuteW succeeded (caller should then exit).
    """
    if sys.platform != "win32":
        return False

    raw_args = extra_args if extra_args is not None else sys.argv[1:]
    params = format_elevation_params(raw_args)

    rc = ctypes.windll.shell32.ShellExecuteW(
        None,
        "runas",
        sys.executable,
        params,
        None,
        1,
    )
    return int(rc) > 32
