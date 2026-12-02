"""Subprocess execution with real-time output streaming and cancellation."""

from __future__ import annotations

import os
import subprocess
import threading
from dataclasses import dataclass
from typing import Callable


@dataclass
class CommandResult:
    """Result of a completed command execution."""

    returncode: int
    stdout: str
    stderr: str
    cancelled: bool = False


def run_command(
    cmd: list[str] | str,
    *,
    shell: bool = False,
    on_output: Callable[[str], None] | None = None,
    cancel_event: threading.Event | None = None,
    cwd: str | None = None,
    env: dict[str, str] | None = None,
) -> CommandResult:
    """Run a command synchronously while streaming output lines to `on_output`."""
    creationflags = 0
    if os.name == "nt":
        creationflags = subprocess.CREATE_NO_WINDOW

    proc = subprocess.Popen(
        cmd,
        shell=shell,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        stdin=subprocess.DEVNULL,
        cwd=cwd,
        env=env,
        creationflags=creationflags,
    )

    collected: list[str] = []
    cancelled = False

    def _kill_proc() -> None:
        try:
            proc.terminate()
            proc.wait(timeout=3)
        except Exception:
            try:
                proc.kill()
            except Exception:
                pass

    if proc.stdout is not None:
        buf = bytearray()
        while True:
            if cancel_event is not None and cancel_event.is_set():
                cancelled = True
                _kill_proc()
                break

            chunk = proc.stdout.read(1)
            if not chunk:
                if buf:
                    text = buf.decode("utf-8", errors="replace").strip()
                    if text:
                        collected.append(text)
                        if on_output:
                            on_output(text)
                break

            if chunk in (b"\n", b"\r"):
                if buf:
                    text = buf.decode("utf-8", errors="replace").strip()
                    buf.clear()
                    if text:
                        collected.append(text)
                        if on_output:
                            on_output(text)
            else:
                buf.extend(chunk)

    returncode = proc.wait()
    return CommandResult(
        returncode=returncode,
        stdout="\n".join(collected),
        stderr="",
        cancelled=cancelled,
    )


def run_powershell(
    script: str,
    *,
    on_output: Callable[[str], None] | None = None,
    cancel_event: threading.Event | None = None,
) -> CommandResult:
    """Execute a PowerShell script block with UTF-8 output encoding."""
    wrapped = (
        "[Console]::OutputEncoding = [System.Text.Encoding]::UTF8; "
        "$ErrorActionPreference = 'Stop'; "
        f"{script}"
    )
    return run_command(
        [
            "powershell",
            "-NoProfile",
            "-NonInteractive",
            "-ExecutionPolicy",
            "Bypass",
            "-Command",
            wrapped,
        ],
        on_output=on_output,
        cancel_event=cancel_event,
    )
