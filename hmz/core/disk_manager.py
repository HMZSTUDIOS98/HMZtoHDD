"""Windows disk & partition discovery, safe DiskPart preparation, and temporary EFI mount helpers."""

from __future__ import annotations

import contextlib
import json
import re
import tempfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Iterator

from hmz.core.runner import run_command, run_powershell
from hmz.core.system_helpers import detect_offline_windows_drives

_DRIVE_LETTER_RE = re.compile(r"^[ABD-Z]$")
_SAFE_LABEL_RE = re.compile(r"^[A-Za-z0-9 _-]{1,32}$")
_EFI_GPT_GUID = "{c12a7328-f81f-11d2-ba4b-00a0c93ec93b}"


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
    is_efi: bool = False
    gpt_type: str = ""

    @property
    def size_gb(self) -> float:
        return round(self.size_bytes / (1024**3), 2)

    @property
    def display_label(self) -> str:
        if self.drive_letter:
            letter = self.drive_letter.upper().rstrip(":")
            tag = " [EFI]" if self.is_efi else ""
            return f"{letter}: ({self.label or 'Bölüm'}, {self.filesystem or '?'}, {self.size_gb} GB){tag}"
        if self.is_efi:
            return f"Disk {self.disk_number} Bölüm {self.partition_number} (Harfsiz EFI, {self.size_gb} GB — otomatik bağlanır)"
        return f"Disk {self.disk_number} Bölüm {self.partition_number} (Harfsiz, {self.filesystem or '?'}, {self.size_gb} GB)"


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
    def is_usb(self) -> bool:
        return self.bus_type.strip().upper() in {"USB", "SD", "MMC"}

    @property
    def display_label(self) -> str:
        tag = " [SİSTEM]" if self.is_system or self.is_boot else ""
        return (
            f"Disk {self.number}: {self.friendly_name} "
            f"({self.size_gb} GB, {self.bus_type}, {self.partition_style}){tag}"
        )


def _validate_disk_number(disk_number: int) -> int:
    if not isinstance(disk_number, int) or disk_number < 0:
        raise ValueError(f"Geçersiz disk numarası: {disk_number}")
    return disk_number


def _validate_drive_letter(letter: str, field_name: str = "Sürücü harfi") -> str:
    clean = str(letter).strip().upper().rstrip(":\\/")
    if not _DRIVE_LETTER_RE.fullmatch(clean):
        raise ValueError(f"Geçersiz {field_name}: '{letter}'. D-Z arasında tek harf olmalıdır.")
    return clean


def _validate_volume_label(label: str) -> str:
    clean = str(label).strip()
    if not _SAFE_LABEL_RE.fullmatch(clean):
        raise ValueError(
            "Geçersiz bölüm etiketi: yalnızca harf, rakam, boşluk, '_' ve '-' içerebilir (en fazla 32 karakter)."
        )
    return clean


def list_disks() -> list[DiskInfo]:
    """Query physical disks and their partitions via PowerShell Storage cmdlets."""
    ps_script = r"""
    $disks = Get-Disk | Sort-Object Number | ForEach-Object {
        $d = $_
        $parts = Get-Partition -DiskNumber $d.Number -ErrorAction SilentlyContinue | ForEach-Object {
            $p = $_
            $vol = Get-Volume -Partition $p -ErrorAction SilentlyContinue
            $letter = if ($p.DriveLetter -and [int][char]$p.DriveLetter -gt 0) { [string]$p.DriveLetter } else { $null }
            $gpt = if ($p.GptType) { [string]$p.GptType } else { "" }
            $ptype = if ($p.Type) { [string]$p.Type } else { "" }
            $isEfi = ($gpt.ToLowerInvariant() -eq '{c12a7328-f81f-11d2-ba4b-00a0c93ec93b}') -or ($ptype -eq 'System')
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
                is_efi = [bool]$isEfi
                gpt_type = $gpt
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
                disk_number=int(p["disk_number"]),
                partition_number=int(p["partition_number"]),
                drive_letter=p.get("drive_letter"),
                label=p.get("label", ""),
                filesystem=p.get("filesystem", ""),
                size_bytes=int(p["size_bytes"]),
                free_bytes=p.get("free_bytes"),
                is_boot=bool(p.get("is_boot", False)),
                is_system=bool(p.get("is_system", False)),
                is_efi=bool(p.get("is_efi", False))
                or str(p.get("gpt_type", "")).casefold() == _EFI_GPT_GUID,
                gpt_type=str(p.get("gpt_type", "")),
            )
            for p in item.get("partitions", [])
        ]
        disks.append(
            DiskInfo(
                number=int(item["number"]),
                friendly_name=item.get("friendly_name", "Unknown Disk"),
                serial_number=item.get("serial_number", ""),
                bus_type=item.get("bus_type", ""),
                partition_style=item.get("partition_style", "RAW"),
                size_bytes=int(item["size_bytes"]),
                is_system=bool(item.get("is_system", False)),
                is_boot=bool(item.get("is_boot", False)),
                is_offline=bool(item.get("is_offline", False)),
                partitions=parts,
            )
        )
    return disks


def list_usb_disks() -> list[DiskInfo]:
    """Return non-system USB / removable disks suitable as installation media targets."""
    return [d for d in list_disks() if d.is_usb and not d.is_system and not d.is_boot]


def find_offline_windows_drives() -> list[str]:
    """Alias for `detect_offline_windows_drives` (kept for backward compatibility)."""
    return detect_offline_windows_drives()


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
    """Generate a sanitized DiskPart script for clean UEFI/GPT or Legacy/MBR Windows layout."""
    d_num = _validate_disk_number(disk_number)
    efi_l = _validate_drive_letter(efi_letter, "EFI/Boot harfi")
    win_l = _validate_drive_letter(windows_letter, "Windows harfi")
    if efi_l == win_l:
        raise ValueError("EFI/Boot harfi ile Windows harfi aynı olamaz.")
    safe_label = _validate_volume_label(label)

    mode = boot_mode.upper().strip()
    if mode not in ("UEFI", "LEGACY"):
        raise ValueError(f"Desteklenmeyen boot modu: {boot_mode}")
    if efi_size_mb < 100 or efi_size_mb > 4096:
        raise ValueError("EFI bölüm boyutu 100 MB ile 4096 MB arasında olmalıdır.")
    if windows_size_mb is not None and windows_size_mb < 20480:
        raise ValueError("Windows bölümü en az 20480 MB (20 GB) olmalıdır.")

    if mode == "UEFI":
        lines = [
            f"select disk {d_num}",
            "clean",
            "convert gpt",
            f"create partition efi size={efi_size_mb}",
            'format quick fs=fat32 label="System"',
            f"assign letter={efi_l}",
            "create partition msr size=16",
        ]
        if windows_size_mb is not None:
            lines.extend([
                f"create partition primary size={windows_size_mb}",
                f'format quick fs=ntfs label="{safe_label}"',
                f"assign letter={win_l}",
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
                f'format quick fs=ntfs label="{safe_label}"',
                f"assign letter={win_l}",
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
            f"select disk {d_num}",
            "clean",
            "convert mbr",
            "create partition primary size=500",
            'format quick fs=ntfs label="System Reserved"',
            "active",
            f"assign letter={efi_l}",
        ]
        if windows_size_mb is not None:
            lines.extend([
                f"create partition primary size={windows_size_mb}",
                f'format quick fs=ntfs label="{safe_label}"',
                f"assign letter={win_l}",
                "create partition primary",
                'format quick fs=ntfs label="Data"',
            ])
        else:
            lines.extend([
                "create partition primary",
                f'format quick fs=ntfs label="{safe_label}"',
                f"assign letter={win_l}",
            ])
        lines.append("exit")
    return "\n".join(lines) + "\n"


def build_winpe_setup_diskpart_script(
    disk_number: int,
    *,
    boot_mode: str = "UEFI",
    setup_letter: str = "W",
    setup_size_mb: int = 10240,
    filesystem: str = "FAT32",
    label: str = "HMZ_SETUP",
    fill_entire_disk: bool = False,
) -> str:
    """Generate a DiskPart script creating a bootable Windows Setup (WinPE) partition.

    When `fill_entire_disk` is False (HDD/SSD mode), only `setup_size_mb` is allocated
    so the remaining disk space stays unallocated for Windows Setup to install into.
    """
    d_num = _validate_disk_number(disk_number)
    letter = _validate_drive_letter(setup_letter, "Kurulum bölümü harfi")
    safe_label = _validate_volume_label(label)
    mode = boot_mode.upper().strip()
    if mode not in ("UEFI", "LEGACY"):
        raise ValueError(f"Desteklenmeyen boot modu: {boot_mode}")
    fs = filesystem.upper().strip()
    if fs not in ("FAT32", "NTFS", "EXFAT"):
        raise ValueError(f"Desteklenmeyen dosya sistemi: {filesystem}")
    if not fill_entire_disk and (setup_size_mb < 4096 or setup_size_mb > 32000):
        raise ValueError("Kurulum bölümü boyutu 4096 MB ile 32000 MB arasında olmalıdır.")
    if fs == "FAT32" and not fill_entire_disk and setup_size_mb > 32000:
        raise ValueError("FAT32 bölümü en fazla 32000 MB olabilir.")

    lines = [
        f"select disk {d_num}",
        "clean",
        "convert gpt" if mode == "UEFI" else "convert mbr",
        "create partition primary" if fill_entire_disk else f"create partition primary size={setup_size_mb}",
        f'format quick fs={fs.lower()} label="{safe_label}"',
    ]
    if mode == "LEGACY":
        lines.append("active")
    lines.extend([
        f"assign letter={letter}",
        "exit",
    ])
    return "\n".join(lines) + "\n"


def run_diskpart_script(script: str, *, on_output: Callable[[str], None] | None = None) -> None:
    """Execute a DiskPart script via temporary file."""
    with tempfile.NamedTemporaryFile(mode="w", suffix=".txt", encoding="utf-8", delete=False) as tmp:
        tmp.write(script)
        script_path = Path(tmp.name)
    try:
        res = run_command(["diskpart", "/s", str(script_path)], on_output=on_output)
        if res.returncode != 0:
            raise RuntimeError(f"DiskPart başarısız oldu (kod {res.returncode}):\n{res.stdout}")
    finally:
        script_path.unlink(missing_ok=True)


def get_available_drive_letters(exclude: set[str] | None = None) -> list[str]:
    """Return unused Windows drive letters from Z..D (preferring high letters)."""
    ps = "(Get-PSDrive -PSProvider FileSystem).Name -join ','"
    res = run_powershell(ps)
    used = {c.strip().upper() for c in res.stdout.split(",") if c.strip()}
    if exclude:
        used |= {c.upper() for c in exclude}
    candidates = [chr(code) for code in range(ord("Z"), ord("C"), -1)]
    return [letter for letter in candidates if letter not in used]


@contextlib.contextmanager
def temporary_partition_letter(
    disk_number: int,
    partition_number: int,
    *,
    on_output: Callable[[str], None] | None = None,
) -> Iterator[str]:
    """Temporarily assign a free drive letter to a letterless partition (e.g. EFI) and remove it afterwards."""
    d_num = _validate_disk_number(disk_number)
    if not isinstance(partition_number, int) or partition_number < 1:
        raise ValueError(f"Geçersiz bölüm numarası: {partition_number}")
    free_letters = get_available_drive_letters()
    if not free_letters:
        raise RuntimeError("Harfsiz EFI bölümü için boş sürücü harfi bulunamadı.")
    letter = free_letters[0]
    assign_script = (
        f"select disk {d_num}\n"
        f"select partition {partition_number}\n"
        f"assign letter={letter}\n"
        "exit\n"
    )
    remove_script = (
        f"select disk {d_num}\n"
        f"select partition {partition_number}\n"
        f"remove letter={letter}\n"
        "exit\n"
    )
    if on_output:
        on_output(f"[DiskPart] Harfsiz bölüm (Disk {d_num}, Bölüm {partition_number}) geçici olarak {letter}: harfine bağlanıyor...")
    run_diskpart_script(assign_script, on_output=on_output)
    try:
        yield letter
    finally:
        try:
            run_diskpart_script(remove_script)
        except Exception:
            pass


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
    if on_output:
        on_output(f"[DiskPart] Disk {disk.number} ({boot_mode}) hazırlanıyor...")
    run_diskpart_script(script, on_output=on_output)
    return efi_l, win_l


def prepare_disk_for_winpe_setup(
    disk: DiskInfo,
    *,
    boot_mode: str = "UEFI",
    setup_size_mb: int = 10240,
    filesystem: str = "FAT32",
    label: str = "HMZ_SETUP",
    fill_entire_disk: bool = False,
    allow_system_disk: bool = False,
    on_output: Callable[[str], None] | None = None,
) -> str:
    """Wipe and prepare a disk with a bootable Windows Setup (WinPE) partition. Returns its drive letter."""
    if (disk.is_system or disk.is_boot) and not allow_system_disk:
        raise PermissionError(
            f"Güvenlik engeli: Disk {disk.number} aktif sistem/boot diskidir ve silinemez."
        )
    free_letters = get_available_drive_letters()
    if not free_letters:
        raise RuntimeError("Kurulum bölümü için boş sürücü harfi bulunamadı.")
    letter = free_letters[0]
    script = build_winpe_setup_diskpart_script(
        disk.number,
        boot_mode=boot_mode,
        setup_letter=letter,
        setup_size_mb=setup_size_mb,
        filesystem=filesystem,
        label=label,
        fill_entire_disk=fill_entire_disk,
    )
    if on_output:
        on_output(f"[DiskPart] Disk {disk.number} klasik kurulum bölümü ({boot_mode}, {filesystem}) olarak hazırlanıyor...")
    run_diskpart_script(script, on_output=on_output)
    return letter
