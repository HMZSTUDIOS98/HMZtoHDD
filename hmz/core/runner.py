"""Subprocess execution with real-time output streaming and instant cancellation."""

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


def _terminate_process_tree(proc: subprocess.Popen) -> None:
    """Terminate a process (and on Windows its child tree) safely."""
    if proc.poll() is not None:
        return
    try:
        if os.name == "nt":
            subprocess.run(
                ["taskkill", "/F", "/T", "/PID", str(proc.pid)],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                creationflags=subprocess.CREATE_NO_WINDOW,
                timeout=5,
                check=False,
            )
    except Exception:
        pass
    try:
        proc.terminate()
        proc.wait(timeout=2)
    except Exception:
        try:
            proc.kill()
        except Exception:
            pass


def run_command(
    cmd: list[str] | str,
    *,
    shell: bool = False,
    on_output: Callable[[str], None] | None = None,
    cancel_event: threading.Event | None = None,
    cwd: str | None = None,
    env: dict[str, str] | None = None,
) -> CommandResult:
    """Run a command synchronously while streaming output lines and honoring cancel_event promptly."""
    creationflags = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
    proc_env: dict[str, str] | None = None
    if env is not None:
        proc_env = os.environ.copy()
        proc_env.update(env)

    proc = subprocess.Popen(
        cmd,
        shell=shell,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        stdin=subprocess.DEVNULL,
        cwd=cwd,
        env=proc_env,
        creationflags=creationflags,
    )

    collected: list[str] = []
    cancelled_flag = [False]
    done_event = threading.Event()

    watchdog: threading.Thread | None = None
    if cancel_event is not None:
        def _watch_cancel() -> None:
            while not done_event.is_set():
                if cancel_event.is_set():
                    cancelled_flag[0] = True
                    _terminate_process_tree(proc)
                    return
                done_event.wait(0.15)

        watchdog = threading.Thread(target=_watch_cancel, daemon=True)
        watchdog.start()

    try:
        if proc.stdout is not None:
            buf = bytearray()
            while True:
                if cancel_event is not None and cancel_event.is_set():
                    cancelled_flag[0] = True
                    _terminate_process_tree(proc)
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
    finally:
        done_event.set()
        if watchdog is not None:
            watchdog.join(timeout=1.0)

    returncode = proc.wait()
    return CommandResult(
        returncode=returncode,
        stdout="\n".join(collected),
        stderr="",
        cancelled=cancelled_flag[0],
    )


def run_powershell(
    script: str,
    *,
    on_output: Callable[[str], None] | None = None,
    cancel_event: threading.Event | None = None,
    env: dict[str, str] | None = None,
) -> CommandResult:
    """Execute a PowerShell script block with UTF-8 output encoding and optional extra env vars."""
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
        env=env,
    )
