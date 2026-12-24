"""System-level helpers: disk space checks, stale hive/temp cleanup, and offline Windows detection."""

from __future__ import annotations

import os
import shutil
import tempfile
import winreg
from pathlib import Path

import psutil

from hmz.core.runner import run_command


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
    enough, free_b, req_b = check_free_space(target_path, required_bytes)
    if not enough:
        raise RuntimeError(
            f"{label} için yeterli boş disk alanı yok "
            f"(Mevcut: {format_gb(free_b)}, Tahmini gereken: {format_gb(req_b)})."
        )


def format_gb(num_bytes: int) -> str:
    return f"{num_bytes / (1024 ** 3):.2f} GB"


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
        if software_hive.is_file():
            found.append(f"{drive}\\")
    return sorted(set(found))


def cleanup_stale_state() -> list[str]:
    """Unload any leftover HMZ registry hives and remove stale temp folders on startup."""
    cleaned: list[str] = []

    # 1. Unload stale HKLM\HMZ* hives
    try:
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, "") as hklm:
            idx = 0
            stale_subkeys: list[str] = []
            while True:
                try:
                    name = winreg.EnumKey(hklm, idx)
                    idx += 1
                    if name.startswith("HMZtoHDD_") or name in {"HMZ_SYS", "HMZ_SW"}:
                        stale_subkeys.append(f"HKLM\\{name}")
                except OSError:
                    break
        for mount in stale_subkeys:
            res = run_command(["reg", "unload", mount])
            if res.returncode == 0:
                cleaned.append(f"Registry hive kapatıldı: {mount}")
    except OSError:
        pass

    # 2. Unload stale HKU\HMZ_DEF hive
    try:
        with winreg.OpenKey(winreg.HKEY_USERS, "HMZ_DEF"):
            pass
        res = run_command(["reg", "unload", "HKU\\HMZ_DEF"])
        if res.returncode == 0:
            cleaned.append("Registry hive kapatıldı: HKU\\HMZ_DEF")
    except OSError:
        pass

    # 3. Clean stale temporary directories left by crashed runs
    tmp_root = Path(tempfile.gettempdir())
    prefixes = ("hmztohdd-scan-", "hmztohdd-edit-", "hmz-repair-source-", "hmz-drv-export-")
    for entry in tmp_root.iterdir():
        if entry.is_dir() and entry.name.startswith(prefixes):
            try:
                shutil.rmtree(entry, ignore_errors=False)
                cleaned.append(f"Geçici klasör temizlendi: {entry.name}")
            except Exception:
                pass

    return cleaned
