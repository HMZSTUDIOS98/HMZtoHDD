"""HMZtoWindows application entry point with automatic UAC elevation."""

from __future__ import annotations

import sys

from hmz.core.privileges import is_admin, relaunch_as_admin
from hmz.ui.main_window import run_app


def main() -> int:
    if sys.platform == "win32" and "--no-uac" not in sys.argv and not is_admin():
        if relaunch_as_admin():
            return 0
    return run_app()


if __name__ == "__main__":
    sys.exit(main())
