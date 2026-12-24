"""Windows disk & partition discovery and safe DiskPart preparation."""

from __future__ import annotations

import json
import os
import string
import tempfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

from hmz.core.runner import run_command, run_powershell


@dataclass
class PartitionInfo:
    """Represents a partition/volume on a physical disk."""

    disk_number: int
    partition_number: int
    drive_letter: str | None
    label: str
    filesystem: str
    size_bytes: int
    free_bytes: int | None
    is_boot: bool = False
    is_system: bool = False

    @property
    def size_gb(self) -> float:
        return round(self.size_bytes / (1024**3), 2)


@dataclass
class DiskInfo:
    """Represents a physical disk."""

    number: int
    friendly_name: str
    serial_number: str
    bus_type: str
    partition_style: str
    size_bytes: int
    is_system: bool
    is_boot: bool
    is_offline: bool
    partitions: list[PartitionInfo] = field(default_factory=list)

    @property
    def size_gb(self) -> float:
        return round(self.size_bytes / (1024**3), 2)

    @property
    def display_label(self) -> str:
        tag = " [SİSTEM]" if self.is_system or self.is_boot else ""
        return (
            f"Disk {self.number}: {self.friendly_name} "
            f"({self.size_gb} GB, {self.bus_type}, {self.partition_style}){tag}"
        )


def list_disks() -> list[DiskInfo]:
    """Query physical disks and their partitions via PowerShell Storage cmdlets."""
    ps_script = r"""
    $disks = Get-Disk | Sort-Object Number | ForEach-Object {
        $d = $_
        $parts = Get-Partition -DiskNumber $d.Number -ErrorAction SilentlyContinue | ForEach-Object {
            $p = $_
            $vol = Get-Volume -Partition $p -ErrorAction SilentlyContinue
            $letter = if ($p.DriveLetter) { [string]$p.DriveLetter } else { $null }
            [PSCustomObject]@{
                disk_number = [int]$d.Number
                partition_number = [int]$p.PartitionNumber
                drive_letter = $letter
                label = if ($vol -and $vol.FileSystemLabel) { [string]$vol.FileSystemLabel } else { "" }
                filesystem = if ($vol -and $vol.FileSystem) { [string]$vol.FileSystem } else { "" }
                size_bytes = [int64]$p.Size
                free_bytes = if ($vol) { [int64]$vol.SizeRemaining } else { $null }
                is_boot = [bool]$p.IsBoot
                is_system = [bool]$p.IsSystem
            }
        }
        [PSCustomObject]@{
            number = [int]$d.Number
            friendly_name = [string]$d.FriendlyName
            serial_number = [string]$d.SerialNumber
            bus_type = [string]$d.BusType
            partition_style = [string]$d.PartitionStyle
            size_bytes = [int64]$d.Size
            is_system = [bool]$d.IsSystem
            is_boot = [bool]$d.IsBoot
            is_offline = [bool]$d.IsOffline
            partitions = @($parts)
        }
    }
    @($disks) | ConvertTo-Json -Depth 5
    """
    res = run_powershell(ps_script)
    if res.returncode != 0:
        raise RuntimeError(f"Diskler listelenemedi: {res.stdout}")

    raw = res.stdout.strip()
    if not raw:
        return []

    data = json.loads(raw)
    if isinstance(data, dict):
        data = [data]

    disks: list[DiskInfo] = []
    for item in data:
        parts = [
            PartitionInfo(
                disk_number=p["disk_number"],
                partition_number=p["partition_number"],
                drive_letter=p.get("drive_letter"),
                label=p.get("label", ""),
                filesystem=p.get("filesystem", ""),
                size_bytes=p["size_bytes"],
                free_bytes=p.get("free_bytes"),
                is_boot=bool(p.get("is_boot", False)),
                is_system=bool(p.get("is_system", False)),
            )
            for p in item.get("partitions", [])
        ]
        disks.append(
            DiskInfo(
                number=item["number"],
                friendly_name=item.get("friendly_name", "Unknown Disk"),
                serial_number=item.get("serial_number", ""),
                bus_type=item.get("bus_type", ""),
                partition_style=item.get("partition_style", "RAW"),
                size_bytes=item["size_bytes"],
                is_system=bool(item.get("is_system", False)),
                is_boot=bool(item.get("is_boot", False)),
                is_offline=bool(item.get("is_offline", False)),
                partitions=parts,
            )
        )
    return disks


def find_offline_windows_drives() -> list[str]:
    """Return mounted drive roots (e.g. 'W:\\') that contain an offline Windows installation."""
    system_drive = os.environ.get("SystemDrive", "C:").upper().rstrip("\\/")
    found: list[str] = []
    for letter in string.ascii_uppercase:
        drive = f"{letter}:"
        if drive == system_drive:
            continue
        software_hive = Path(f"{drive}\\Windows\\System32\\config\\SOFTWARE")
        try:
            if software_hive.is_file():
                found.append(f"{drive}\\")
        except OSError:
            continue
    return found


def build_diskpart_script(
    disk_number: int,
    *,
    boot_mode: str = "UEFI",
    efi_letter: str = "S",
    windows_letter: str = "W",
    efi_size_mb: int = 260,
    label: str = "Windows",
    windows_size_mb: int | None = None,
    create_winre: bool = False,
) -> str:
    """Generate a DiskPart script for clean UEFI/GPT or Legacy/MBR Windows layout."""
    mode = boot_mode.upper().strip()
    if mode not in ("UEFI", "LEGACY"):
        raise ValueError(f"Desteklenmeyen boot modu: {boot_mode}")

    if windows_size_mb is not None and windows_size_mb < 20480:
        raise ValueError("Windows bölümü en az 20480 MB (20 GB) olmalıdır.")

    if mode == "UEFI":
        lines = [
            f"select disk {disk_number}",
            "clean",
            "convert gpt",
            f"create partition efi size={efi_size_mb}",
            'format quick fs=fat32 label="System"',
            f"assign letter={efi_letter}",
            "create partition msr size=16",
        ]
        if windows_size_mb is not None:
            lines.extend([
                f"create partition primary size={windows_size_mb}",
                f'format quick fs=ntfs label="{label}"',
                f"assign letter={windows_letter}",
            ])
            if create_winre:
                lines.extend([
                    "create partition primary size=650",
                    'format quick fs=ntfs label="Recovery"',
                    'set id="de94bba4-06d1-4d40-a16a-bfd50179d6ac"',
                    "gpt attributes=0x8000000000000001",
                ])
            lines.extend([
                "create partition primary",
                'format quick fs=ntfs label="Data"',
            ])
        else:
            lines.append("create partition primary")
            if create_winre:
                lines.append("shrink desired=650")
            lines.extend([
                f'format quick fs=ntfs label="{label}"',
                f"assign letter={windows_letter}",
            ])
            if create_winre:
                lines.extend([
                    "create partition primary",
                    'format quick fs=ntfs label="Recovery"',
                    'set id="de94bba4-06d1-4d40-a16a-bfd50179d6ac"',
                    "gpt attributes=0x8000000000000001",
                ])
        lines.append("exit")
    else:
        lines = [
            f"select disk {disk_number}",
            "clean",
            "convert mbr",
            "create partition primary size=500",
            'format quick fs=ntfs label="System Reserved"',
            "active",
            f"assign letter={efi_letter}",
        ]
        if windows_size_mb is not None:
            lines.extend([
                f"create partition primary size={windows_size_mb}",
                f'format quick fs=ntfs label="{label}"',
                f"assign letter={windows_letter}",
                "create partition primary",
                'format quick fs=ntfs label="Data"',
            ])
        else:
            lines.extend([
                "create partition primary",
                f'format quick fs=ntfs label="{label}"',
                f"assign letter={windows_letter}",
            ])
        lines.append("exit")
    return "\n".join(lines) + "\n"


def get_available_drive_letters(exclude: set[str] | None = None) -> list[str]:
    """Return unused Windows drive letters from Z..D (preferring high letters)."""
    ps = "(Get-PSDrive -PSProvider FileSystem).Name -join ','"
    res = run_powershell(ps)
    used = {c.strip().upper() for c in res.stdout.split(",") if c.strip()}
    if exclude:
        used |= {c.upper() for c in exclude}
    candidates = [chr(code) for code in range(ord("Z"), ord("C"), -1)]
    return [letter for letter in candidates if letter not in used]


def prepare_disk_for_install(
    disk: DiskInfo,
    *,
    boot_mode: str = "UEFI",
    efi_letter: str | None = None,
    windows_letter: str | None = None,
    windows_size_mb: int | None = None,
    create_winre: bool = False,
    allow_system_disk: bool = False,
    on_output: Callable[[str], None] | None = None,
) -> tuple[str, str]:
    """Wipe and partition `disk` using DiskPart. Returns `(efi_letter, windows_letter)`."""
    if (disk.is_system or disk.is_boot) and not allow_system_disk:
        raise PermissionError(
            f"Güvenlik engeli: Disk {disk.number} aktif sistem/boot diskidir ve silinemez."
        )

    free_letters = get_available_drive_letters()
    if len(free_letters) < 2:
        raise RuntimeError("Yeterli boş sürücü harfi bulunamadı.")

    win_l = (windows_letter or free_letters[0]).upper().rstrip(":")
    efi_l = (
        efi_letter
        or next((l for l in free_letters if l != win_l), free_letters[1])
    ).upper().rstrip(":")

    script = build_diskpart_script(
        disk.number,
        boot_mode=boot_mode,
        efi_letter=efi_l,
        windows_letter=win_l,
        windows_size_mb=windows_size_mb,
        create_winre=create_winre,
    )

    with tempfile.NamedTemporaryFile(
        mode="w", suffix=".txt", encoding="utf-8", delete=False
    ) as tmp:
        tmp.write(script)
        script_path = Path(tmp.name)

    try:
        if on_output:
            on_output(f"[DiskPart] Disk {disk.number} ({boot_mode}) hazırlanıyor...")
        res = run_command(["diskpart", "/s", str(script_path)], on_output=on_output)
        if res.returncode != 0:
            raise RuntimeError(f"DiskPart başarısız oldu (kod {res.returncode}):\n{res.stdout}")
    finally:
        script_path.unlink(missing_ok=True)

    return efi_l, win_l
