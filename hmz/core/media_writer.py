"""Rufus-style bootable USB creator (ISO & DD modes) and CD/DVD burner (Windows IMAPI2)."""

from __future__ import annotations

import ctypes
import json
import os
import threading
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from hmz.core.disk_manager import DiskInfo, prepare_disk_for_winpe_setup, run_diskpart_script
from hmz.core.installer import _apply_bootsect_if_needed, copy_windows_setup_media
from hmz.core.iso_manager import dismount_iso, mount_iso
from hmz.core.runner import run_powershell
from hmz.core.unattend import UnattendConfig

_GENERIC_WRITE = 0x40000000
_GENERIC_READ = 0x80000000
_FILE_SHARE_READ = 0x00000001
_FILE_SHARE_WRITE = 0x00000002
_OPEN_EXISTING = 3
_FILE_FLAG_NO_BUFFERING = 0x20000000
_FILE_FLAG_WRITE_THROUGH = 0x80000000
_FSCTL_LOCK_VOLUME = 0x00090018
_FSCTL_DISMOUNT_VOLUME = 0x00090020
_INVALID_HANDLE_VALUE = ctypes.c_void_p(-1).value


@dataclass(frozen=True)
class UsbWriteOptions:
    """Parameters for writing an OS ISO to a USB drive."""

    iso_path: Path
    target_disk: DiskInfo
    partition_scheme: str = "GPT"  # "GPT" (UEFI) or "MBR" (BIOS/UEFI)
    filesystem: str = "FAT32"  # "FAT32", "NTFS", "EXFAT"
    write_mode: str = "iso"  # "iso" (file copy + split WIM) or "dd" (raw sector copy)
    volume_label: str = "HMZ_MEDIA"
    unattend: UnattendConfig | None = None
    allow_non_usb: bool = False


@dataclass(frozen=True)
class OpticalDriveInfo:
    """Represents a CD/DVD/BD recorder exposed by Windows IMAPI2."""

    unique_id: str
    drive_letter: str
    vendor: str
    product: str
    media_present: bool
    media_type: str
    free_mb: int

    @property
    def display_label(self) -> str:
        media_str = f"{self.media_type} ({self.free_mb} MB boş)" if self.media_present else "Medya yok"
        return f"{self.drive_letter} — {self.vendor} {self.product} [{media_str}]".strip()


def validate_usb_target(disk: DiskInfo, *, allow_non_usb: bool = False) -> None:
    """Protect against accidentally wiping system/boot or fixed internal disks."""
    if disk.is_system or disk.is_boot:
        raise PermissionError(
            f"Güvenlik engeli: Disk {disk.number} aktif sistem/boot diskidir ve medya yazdırılamaz."
        )
    if not allow_non_usb and not disk.is_usb:
        raise PermissionError(
            f"Güvenlik engeli: Disk {disk.number} ({disk.bus_type}) USB/çıkarılabilir aygıt olarak görünmüyor."
        )


def _write_raw_dd_image(
    iso_path: Path,
    disk: DiskInfo,
    *,
    on_output: Callable[[str], None] | None = None,
    on_progress: Callable[[float], None] | None = None,
    cancel_event: threading.Event | None = None,
) -> None:
    """Write raw ISO bytes sector-by-sector directly to `\\\\.\\PhysicalDriveN` (ideal for hybrid Linux ISOs)."""
    if os.name != "nt":
        raise RuntimeError("DD ham yazma modu yalnızca Windows üzerinde desteklenir.")

    iso_size = iso_path.stat().st_size
    if disk.size_bytes and iso_size > disk.size_bytes:
        raise RuntimeError("ISO dosyası hedef USB diskin kapasitesinden daha büyük.")

    if on_output:
        on_output(f"[USB-DD] Disk {disk.number} üzerindeki bölümler temizleniyor...")
    run_diskpart_script(f"select disk {disk.number}\nclean\noffline disk\nonline disk\nexit\n", on_output=on_output)

    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.CreateFileW.restype = ctypes.c_void_p
    kernel32.DeviceIoControl.argtypes = (
        ctypes.c_void_p, ctypes.c_uint32, ctypes.c_void_p, ctypes.c_uint32,
        ctypes.c_void_p, ctypes.c_uint32, ctypes.POINTER(ctypes.c_ulong), ctypes.c_void_p,
    )
    kernel32.WriteFile.argtypes = (
        ctypes.c_void_p, ctypes.c_void_p, ctypes.c_uint32,
        ctypes.POINTER(ctypes.c_ulong), ctypes.c_void_p,
    )
    kernel32.FlushFileBuffers.argtypes = (ctypes.c_void_p,)
    kernel32.CloseHandle.argtypes = (ctypes.c_void_p,)
    device_path = f"\\\\.\\PhysicalDrive{disk.number}"
    handle = kernel32.CreateFileW(
        device_path,
        _GENERIC_READ | _GENERIC_WRITE,
        _FILE_SHARE_READ | _FILE_SHARE_WRITE,
        None,
        _OPEN_EXISTING,
        _FILE_FLAG_WRITE_THROUGH,
        None,
    )
    if handle is None or handle == _INVALID_HANDLE_VALUE or handle == 0 or handle == -1:
        err = ctypes.get_last_error()
        raise OSError(err, f"Fiziksel disk açılamadı ({device_path}, hata {err}). Yönetici yetkisi gerekir.")

    try:
        bytes_ret = ctypes.c_ulong(0)
        kernel32.DeviceIoControl(handle, _FSCTL_LOCK_VOLUME, None, 0, None, 0, ctypes.byref(bytes_ret), None)
        kernel32.DeviceIoControl(handle, _FSCTL_DISMOUNT_VOLUME, None, 0, None, 0, ctypes.byref(bytes_ret), None)

        if on_output:
            on_output(f"[USB-DD] Ham imaj yazılıyor: {iso_path.name} -> {device_path}")

        chunk_size = 1024 * 1024  # 1 MiB (sector aligned)
        written_total = 0
        with iso_path.open("rb") as src:
            while True:
                if cancel_event and cancel_event.is_set():
                    raise RuntimeError("DD yazma işlemi kullanıcı tarafından iptal edildi.")
                data = src.read(chunk_size)
                if not data:
                    break
                rem = len(data) % 512
                if rem:
                    data += b"\x00" * (512 - rem)
                written = ctypes.c_ulong(0)
                ok = kernel32.WriteFile(handle, data, len(data), ctypes.byref(written), None)
                if not ok:
                    err = ctypes.get_last_error()
                    raise OSError(err, f"USB diske yazma hatası (kod {err}).")
                written_total += written.value
                if on_progress and iso_size > 0:
                    on_progress(min(99.0, (written_total / iso_size) * 100.0))

        kernel32.FlushFileBuffers(handle)
        if on_progress:
            on_progress(100.0)
        if on_output:
            on_output(f"[USB-DD] Ham imaj yazımı tamamlandı ({written_total / (1024**2):.1f} MB).")
    finally:
        kernel32.CloseHandle(handle)


def write_iso_to_usb(
    opts: UsbWriteOptions,
    *,
    on_output: Callable[[str], None] | None = None,
    on_progress: Callable[[float], None] | None = None,
    cancel_event: threading.Event | None = None,
) -> None:
    """Write a Windows, Linux, or generic OS ISO to a USB drive in ISO or DD mode."""
    iso = Path(opts.iso_path).resolve()
    if not iso.is_file() or iso.suffix.lower() != ".iso":
        raise FileNotFoundError(f"Geçerli bir .iso dosyası seçin: {iso}")
    validate_usb_target(opts.target_disk, allow_non_usb=opts.allow_non_usb)

    mode = opts.write_mode.strip().lower()
    if mode == "dd":
        _write_raw_dd_image(iso, opts.target_disk, on_output=on_output, on_progress=on_progress, cancel_event=cancel_event)
        return
    if mode != "iso":
        raise ValueError(f"Desteklenmeyen USB yazma modu: {opts.write_mode}")

    boot_mode = "UEFI" if opts.partition_scheme.upper().strip() == "GPT" else "LEGACY"
    fs = opts.filesystem.upper().strip()
    fill_entire = True
    setup_size_mb = 30000
    if fs == "FAT32" and opts.target_disk.size_bytes > 32 * (1024**3):
        # DiskPart refuses `format fs=fat32` on partitions > 32 GB; cap primary partition to 32000 MB.
        fill_entire = False
        setup_size_mb = 32000
        if on_output:
            on_output("[USB] 32 GB üstü USB'de Windows FAT32 sınırı nedeniyle 32 GB FAT32 önyükleme bölümü oluşturuluyor.")

    if on_output:
        on_output(f"[1/3] USB bellek hazırlanıyor: Disk {opts.target_disk.number} ({opts.partition_scheme}, {fs})...")
    usb_letter = prepare_disk_for_winpe_setup(
        opts.target_disk,
        boot_mode=boot_mode,
        setup_size_mb=setup_size_mb,
        filesystem=fs,
        label=opts.volume_label or "HMZ_MEDIA",
        fill_entire_disk=fill_entire,
        allow_system_disk=False,
        on_output=on_output,
    )
    if on_progress:
        on_progress(12.0)

    if on_output:
        on_output(f"[2/3] ISO bağlanıyor ve USB belleğe ({usb_letter}:\\) yazılıyor...")
    iso_root = Path(mount_iso(iso))
    try:
        copy_windows_setup_media(
            iso_root,
            Path(f"{usb_letter}:\\"),
            filesystem=fs,
            unattend=opts.unattend,
            include_host_drivers=False,
            on_output=on_output,
            on_progress=on_progress,
            cancel_event=cancel_event,
        )
        if on_output:
            on_output("[3/3] Önyükleme kayıtları tamamlanıyor...")
        _apply_bootsect_if_needed(iso_root, usb_letter, boot_mode=boot_mode, on_output=on_output)
        if on_progress:
            on_progress(100.0)
        if on_output:
            on_output(f"[TAMAMLANDI] USB kurulum medyası hazır ({usb_letter}:\\)!")
    finally:
        dismount_iso(iso)


def list_optical_drives() -> list[OpticalDriveInfo]:
    """Enumerate CD/DVD/BD optical recorders via Windows native IMAPI2 COM."""
    ps_script = r"""
    $master = New-Object -ComObject IMAPI2.MsftDiscMaster2
    $drives = @()
    foreach ($uid in $master) {
        $rec = New-Object -ComObject IMAPI2.MsftDiscRecorder2
        $rec.InitializeDiscRecorder($uid)
        $vol = ""
        if ($rec.VolumePathNames -and $rec.VolumePathNames.Count -gt 0) {
            $vol = [string]$rec.VolumePathNames[0]
        }
        $fmt = New-Object -ComObject IMAPI2.MsftDiscFormat2Data
        $mediaPresent = $false
        $mediaType = ""
        $freeMb = 0
        try {
            $fmt.Recorder = $rec
            if (-not $fmt.CurrentMediaStatus -or $fmt.TotalSectorsOnMedia -gt 0) {
                $mediaPresent = $true
                $mediaType = [string]$fmt.CurrentPhysicalMediaType
                $freeMb = [int]([math]::Floor(($fmt.FreeSectorsOnMedia * 2048.0) / 1048576.0))
            }
        } catch {}
        $drives += [PSCustomObject]@{
            unique_id = [string]$uid
            drive_letter = $vol
            vendor = ([string]$rec.VendorId).Trim()
            product = ([string]$rec.ProductId).Trim()
            media_present = [bool]$mediaPresent
            media_type = $mediaType
            free_mb = [int]$freeMb
        }
    }
    @($drives) | ConvertTo-Json -Depth 4
    """
    res = run_powershell(ps_script)
    if res.returncode != 0:
        return []
    raw = res.stdout.strip()
    if not raw:
        return []
    data = json.loads(raw)
    if isinstance(data, dict):
        data = [data]
    return [
        OpticalDriveInfo(
            unique_id=str(d.get("unique_id", "")),
            drive_letter=str(d.get("drive_letter", "")),
            vendor=str(d.get("vendor", "")),
            product=str(d.get("product", "")),
            media_present=bool(d.get("media_present", False)),
            media_type=str(d.get("media_type", "")),
            free_mb=int(d.get("free_mb", 0) or 0),
        )
        for d in data
        if d.get("unique_id")
    ]


def burn_iso_to_optical(
    iso_path: str | Path,
    recorder_unique_id: str,
    *,
    eject_after: bool = True,
    on_output: Callable[[str], None] | None = None,
    cancel_event: threading.Event | None = None,
) -> None:
    """Burn an ISO image to CD/DVD/BD using Windows IMAPI2 COM (paths passed safely via env vars)."""
    iso = Path(iso_path).resolve()
    if not iso.is_file() or iso.suffix.lower() != ".iso":
        raise FileNotFoundError(f"Geçerli bir .iso dosyası seçin: {iso}")
    if not recorder_unique_id.strip():
        raise ValueError("Optik yazıcı seçilmedi.")

    ps_script = r"""
    $isoPath = $env:HMZ_BURN_ISO
    $uid = $env:HMZ_RECORDER_UID
    $eject = ($env:HMZ_BURN_EJECT -eq '1')
    Write-Output "[CD/DVD] Optik yazıcı hazırlanıyor..."
    $recorder = New-Object -ComObject IMAPI2.MsftDiscRecorder2
    $recorder.InitializeDiscRecorder($uid)
    $format = New-Object -ComObject IMAPI2.MsftDiscFormat2Data
    $format.Recorder = $recorder
    $format.ClientName = "HMZtoHDD"
    if (-not $format.IsRecorderSupported($recorder)) {
        throw "Seçili optik sürücü veri yazdırmayı desteklemiyor."
    }
    if (-not $format.IsCurrentMediaSupported($recorder)) {
        throw "Sürücüde yazılabilir boş bir CD/DVD medyası bulunamadı."
    }
    Write-Output "[CD/DVD] ISO akışı açılıyor: $isoPath"
    $isoMgr = New-Object -ComObject IMAPI2FS.MsftIsoImageManager
    $isoMgr.SetPath($isoPath)
    $stream = $isoMgr.Stream
    Write-Output "[CD/DVD] Disk yazdırılıyor; lütfen işlem bitene kadar diski çıkarmayın..."
    $format.Write($stream)
    Write-Output "[CD/DVD] Yazdırma başarıyla tamamlandı!"
    if ($eject) {
        try { $recorder.EjectMedia() } catch {}
    }
    """
    res = run_powershell(
        ps_script,
        on_output=on_output,
        cancel_event=cancel_event,
        env={
            "HMZ_BURN_ISO": str(iso),
            "HMZ_RECORDER_UID": recorder_unique_id.strip(),
            "HMZ_BURN_EJECT": "1" if eject_after else "0",
        },
    )
    if res.cancelled:
        raise RuntimeError("CD/DVD yazdırma işlemi iptal edildi.")
    if res.returncode != 0:
        raise RuntimeError(f"CD/DVD yazdırma başarısız oldu:\n{res.stdout}")
