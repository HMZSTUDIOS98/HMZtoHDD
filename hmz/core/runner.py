"""Subprocess execution with real-time output streaming and cancellation."""

from __future__ import annotations

import os
import shutil
import subprocess
import tempfile
import threading
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

import psutil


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


def check_free_space(path: str | Path, required_bytes: int, label: str = "Hedef konum") -> None:
    """Ensure the drive containing `path` has at least `required_bytes` free space."""
    if required_bytes <= 0:
        return
    target = Path(path).resolve()
    probe = target
    while not probe.exists() and probe.parent != probe:
        probe = probe.parent
    usage = psutil.disk_usage(str(probe))
    if usage.free < required_bytes:
        free_gb = usage.free / (1024**3)
        req_gb = required_bytes / (1024**3)
        raise RuntimeError(
            f"{label} üzerinde yeterli boş disk alanı yok: "
            f"gereken ~{req_gb:.1f} GB, mevcut {free_gb:.1f} GB ({probe})."
        )


def cleanup_stale_state() -> None:
    """Unload orphaned HMZ registry hives and clean leftover temporary directories."""
    if os.name == "nt":
        for fixed_hive in ("HKLM\\HMZ_SYS", "HKLM\\HMZ_SW", "HKU\\HMZ_DEF"):
            q = run_command(["reg", "query", fixed_hive])
            if q.returncode == 0:
                run_command(["reg", "unload", fixed_hive])

        q_hklm = run_command(["reg", "query", "HKLM"])
        if q_hklm.returncode == 0:
            for line in q_hklm.stdout.splitlines():
                key = line.strip()
                if key.upper().startswith("HKLM\\HMZTOHDD_"):
                    run_command(["reg", "unload", key])

    temp_root = Path(tempfile.gettempdir())
    for prefix in ("hmztohdd-", "hmz-repair-source-"):
        for entry in temp_root.glob(f"{prefix}*"):
            if entry.is_dir():
                shutil.rmtree(entry, ignore_errors=True)
