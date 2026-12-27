"""System-level helpers: disk space checks, SHA-256 hashing, stale hive/temp cleanup, and offline Windows detection."""

from __future__ import annotations

import hashlib
import os
import shutil
import tempfile
import threading
import winreg
from pathlib import Path
from typing import Callable

import psutil

from hmz.core.runner import run_command

_STALE_HIVE_PREFIXES = ("HMZtoHDD_", "HMZ_REG_")
_STALE_FIXED_HKLM = {"HMZ_SYS", "HMZ_SW", "HMZ_WTG_SYS"}
_STALE_TEMP_PREFIXES = (
    "hmztohdd-",
    "hmz-repair-source-",
    "hmz-drv-export-",
    "hmz-catalog-",
    "hmz-winpe-",
)


def check_free_space(target_path: str | Path, required_bytes: int) -> tuple[bool, int, int]:
    """Return `(has_enough, free_bytes, required_bytes)` for `target_path`."""
    p = Path(target_path).resolve()
    probe = p
    while not probe.exists() and probe.parent != probe:
        probe = probe.parent
    usage = psutil.disk_usage(str(probe))
    return usage.free >= required_bytes, int(usage.free), int(required_bytes)


def require_free_space(target_path: str | Path, required_bytes: int, label: str = "Hedef konum") -> None:
    """Raise RuntimeError if `target_path` has less than `required_bytes` free space."""
    if required_bytes <= 0:
        return
    enough, free_b, req_b = check_free_space(target_path, required_bytes)
    if not enough:
        raise RuntimeError(
            f"{label} için yeterli boş disk alanı yok "
            f"(Mevcut: {format_gb(free_b)}, Tahmini gereken: {format_gb(req_b)})."
        )


def format_gb(num_bytes: int) -> str:
    return f"{num_bytes / (1024 ** 3):.2f} GB"


def format_mb(num_bytes: int) -> str:
    return f"{num_bytes / (1024 ** 2):.1f} MB"


def compute_file_sha256(
    file_path: str | Path,
    *,
    on_progress: Callable[[float], None] | None = None,
    cancel_event: threading.Event | None = None,
) -> str:
    """Compute lowercase SHA-256 hex digest for a file with optional progress & cancellation."""
    path = Path(file_path).resolve()
    if not path.is_file():
        raise FileNotFoundError(f"Dosya bulunamadı: {path}")
    total = path.stat().st_size
    done = 0
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        while block := stream.read(4 * 1024 * 1024):
            if cancel_event is not None and cancel_event.is_set():
                raise RuntimeError("SHA-256 hesaplama kullanıcı tarafından iptal edildi.")
            digest.update(block)
            done += len(block)
            if on_progress and total > 0:
                on_progress(min(100.0, (done / total) * 100.0))
    if on_progress:
        on_progress(100.0)
    return digest.hexdigest().lower()


def is_user_writable_dir(path: Path) -> bool:
    """Return True if `path` is inside common user-writable or temporary directories."""
    resolved = str(path.resolve()).casefold()
    protected_roots = []
    for env_name in ("ProgramFiles", "ProgramFiles(x86)", "SystemRoot", "WINDIR"):
        val = os.environ.get(env_name)
        if val:
            protected_roots.append(str(Path(val).resolve()).casefold())
    for root in protected_roots:
        if resolved == root or resolved.startswith(root + "\\"):
            return False
    return True


def detect_offline_windows_drives() -> list[str]:
    """Return drive roots (e.g. 'D:\\') containing an offline Windows installation."""
    sys_drive = os.environ.get("SystemDrive", "C:").upper().rstrip("\\/")
    found: list[str] = []
    for part in psutil.disk_partitions(all=False):
        mount = part.mountpoint
        if not mount or len(mount) < 2:
            continue
        drive = mount[:2].upper()
        if drive == sys_drive:
            continue
        software_hive = Path(f"{drive}\\Windows\\System32\\config\\SOFTWARE")
        try:
            if software_hive.is_file():
                found.append(f"{drive}\\")
        except OSError:
            continue
    return sorted(set(found))


def cleanup_stale_state() -> list[str]:
    """Unload any leftover HMZ registry hives and remove stale temp folders on startup."""
    cleaned: list[str] = []

    if os.name == "nt":
        # 1. Unload stale HKLM hives
        try:
            stale_hklm: list[str] = []
            with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, "") as hklm:
                idx = 0
                while True:
                    try:
                        name = winreg.EnumKey(hklm, idx)
                        idx += 1
                        if name.startswith(_STALE_HIVE_PREFIXES) or name in _STALE_FIXED_HKLM:
                            stale_hklm.append(f"HKLM\\{name}")
                    except OSError:
                        break
            for mount in stale_hklm:
                res = run_command(["reg", "unload", mount])
                if res.returncode == 0:
                    cleaned.append(f"Registry hive kapatıldı: {mount}")
        except OSError:
            pass

        # 2. Unload stale HKU hives
        try:
            stale_hku: list[str] = []
            with winreg.OpenKey(winreg.HKEY_USERS, "") as hku:
                idx = 0
                while True:
                    try:
                        name = winreg.EnumKey(hku, idx)
                        idx += 1
                        if name == "HMZ_DEF" or name.startswith(_STALE_HIVE_PREFIXES):
                            stale_hku.append(f"HKU\\{name}")
                    except OSError:
                        break
            for mount in stale_hku:
                res = run_command(["reg", "unload", mount])
                if res.returncode == 0:
                    cleaned.append(f"Registry hive kapatıldı: {mount}")
        except OSError:
            pass

    # 3. Clean stale temporary directories left by crashed runs
    tmp_root = Path(tempfile.gettempdir())
    try:
        for entry in tmp_root.iterdir():
            if entry.is_dir() and entry.name.startswith(_STALE_TEMP_PREFIXES):
                try:
                    shutil.rmtree(entry, ignore_errors=False)
                    cleaned.append(f"Geçici klasör temizlendi: {entry.name}")
                except Exception:
                    pass
    except OSError:
        pass

    return cleaned
