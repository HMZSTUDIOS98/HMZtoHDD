"""Windows UAC / Administrator privilege helpers."""

from __future__ import annotations

import ctypes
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


def relaunch_as_admin(extra_args: list[str] | None = None) -> bool:
    """Relaunch the current Python script or frozen EXE with UAC elevation.

    Returns True if ShellExecuteW succeeded (caller should then exit).
    """
    if sys.platform != "win32":
        return False

    raw_args = extra_args if extra_args is not None else sys.argv[1:]
    if getattr(sys, "frozen", False):
        args = [f'"{arg}"' for arg in raw_args]
    else:
        script = str(Path(sys.argv[0]).resolve())
        args = [f'"{script}"'] + [f'"{arg}"' for arg in raw_args]
    params = " ".join(args)

    rc = ctypes.windll.shell32.ShellExecuteW(
        None,
        "runas",
        sys.executable,
        params,
        None,
        1,
    )
    return int(rc) > 32
