"""Windows deployment engine: USB/DVD-style Classic WinPE Setup AND Direct DISM deployment."""

from __future__ import annotations

import re
import shutil
import tempfile
import threading
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from hmz.core.disk_manager import (
    DiskInfo,
    prepare_disk_for_install,
    prepare_disk_for_winpe_setup,
    temporary_partition_letter,
)
from hmz.core.iso_manager import (
    FAT32_MAX_FILE_BYTES,
    dismount_iso,
    find_install_image,
    mount_iso,
)
from hmz.core.offline_editor import (
    apply_offline_registry_tweaks,
    export_host_drivers,
    inject_drivers,
    list_provisioned_appx,
    remove_provisioned_appx,
    set_portable_os,
)
from hmz.core.runner import run_command
from hmz.core.system_helpers import check_free_space, format_gb
from hmz.core.unattend import UnattendConfig, save_unattend_xml


@dataclass
class InstallOptions:
    """Parameters for deploying Windows to a target disk or partition."""

    source_path: Path
    edition_index: int
    target_disk: DiskInfo
    boot_mode: str = "UEFI"
    install_mode: str = "winpe_setup"  # "winpe_setup" (USB/DVD-like) or "direct" (DISM Apply-Image)
    wipe_disk: bool = True
    existing_windows_letter: str | None = None
    existing_efi_letter: str | None = None
    existing_efi_partition_number: int | None = None
    unattend: UnattendConfig | None = None
    edition_name: str = ""
    optimize_windows11: bool = False
    allow_system_disk: bool = False
    windows_size_mb: int | None = None
    create_winre: bool = False
    portable_os: bool = False
    export_host_drivers: bool = False


_PROGRESS_RE = re.compile(r"(\d+(?:\.\d+)?)\s*%")


def parse_dism_progress(line: str) -> float | None:
    """Extract percentage (0.0 - 100.0) from a DISM output line if present."""
    match = _PROGRESS_RE.search(line)
    if not match:
        return None
    val = float(match.group(1))
    return min(100.0, max(0.0, val))


def copy_windows_setup_media(
    iso_root: Path,
    dest_root: Path,
    *,
    filesystem: str = "FAT32",
    unattend: UnattendConfig | None = None,
    include_host_drivers: bool = False,
    on_output: Callable[[str], None] | None = None,
    on_progress: Callable[[float], None] | None = None,
    cancel_event: threading.Event | None = None,
) -> None:
    """Copy Windows ISO setup files onto `dest_root`, auto-splitting >4GB install.wim to .swm on FAT32."""
    install_img = find_install_image(iso_root)
    needs_split = (
        filesystem.upper() == "FAT32"
        and install_img is not None
        and install_img.suffix.lower() == ".wim"
        and install_img.stat().st_size > FAT32_MAX_FILE_BYTES
    )

    if on_output:
        on_output(f"[Setup] Windows kurulum dosyaları kopyalanıyor -> {dest_root}")
    cmd = [
        "robocopy",
        str(iso_root),
        str(dest_root),
        "/E",
        "/R:1",
        "/W:1",
        "/NP",
        "/NFL",
        "/NDL",
    ]
    if needs_split and install_img is not None:
        cmd.extend(["/XF", str(install_img)])
        if on_output:
            on_output("[Setup] install.wim 4 GB'tan büyük; kopyalama sonrası FAT32 uyumlu .swm parçalarına bölünecek.")

    res = run_command(cmd, on_output=on_output, cancel_event=cancel_event)
    if res.cancelled:
        raise RuntimeError("Kurulum hazırlığı kullanıcı tarafından iptal edildi.")
    if res.returncode >= 8:
        raise RuntimeError(f"Kurulum dosyaları kopyalanamadı (Robocopy kod {res.returncode}):\n{res.stdout}")

    if on_progress:
        on_progress(60.0 if needs_split else 85.0)

    if needs_split and install_img is not None:
        swm_target = dest_root / "sources" / "install.swm"
        swm_target.parent.mkdir(parents=True, exist_ok=True)
        if on_output:
            on_output(f"[Setup] DISM /Split-Image başlatılıyor (3800 MB parçalar) -> {swm_target}")

        def _split_line(line: str) -> None:
            if on_output:
                on_output(line)
            pct = parse_dism_progress(line)
            if pct is not None and on_progress:
                on_progress(60.0 + pct * 0.25)

        split_res = run_command(
            [
                "dism",
                "/English",
                "/Split-Image",
                f"/ImageFile:{install_img}",
                f"/SWMFile:{swm_target}",
                "/FileSize:3800",
            ],
            on_output=_split_line,
            cancel_event=cancel_event,
        )
        if split_res.cancelled:
            raise RuntimeError("WIM bölme işlemi iptal edildi.")
        if split_res.returncode != 0:
            raise RuntimeError(f"install.wim bölünemedi:\n{split_res.stdout}")

    if unattend is not None:
        ua_path = save_unattend_xml(unattend, dest_root / "autounattend.xml")
        if on_output:
            on_output(f"[Setup] Katılımsız kurulum yanıt dosyası eklendi: {ua_path}")

    if include_host_drivers:
        winpe_drv_dir = dest_root / "$WinPEDriver$"
        export_host_drivers(winpe_drv_dir, on_output=on_output, cancel_event=cancel_event)
        if on_output:
            on_output(f"[Setup] Mevcut bilgisayarın sürücüleri $WinPEDriver$ içine eklendi.")


def _apply_bootsect_if_needed(
    iso_root: Path,
    drive_letter: str,
    *,
    boot_mode: str,
    on_output: Callable[[str], None] | None = None,
) -> None:
    """Write MBR/PBR boot code for Legacy BIOS boot when bootsect.exe is available."""
    if boot_mode.upper() != "LEGACY":
        return
    bootsect = iso_root / "boot" / "bootsect.exe"
    exe = str(bootsect) if bootsect.is_file() else (shutil.which("bootsect") or "")
    if not exe:
        if on_output:
            on_output("[Uyarı] bootsect.exe bulunamadı; Legacy BIOS önyükleme kaydı yazılamadı.")
        return
    if on_output:
        on_output(f"[Boot] Legacy önyükleme kaydı yazılıyor: {drive_letter}:")
    res = run_command([exe, "/nt60", f"{drive_letter}:", "/mbr"], on_output=on_output)
    if res.returncode != 0:
        raise RuntimeError(f"bootsect başarısız oldu:\n{res.stdout}")


def _install_winpe_setup(
    opts: InstallOptions,
    *,
    on_output: Callable[[str], None] | None = None,
    on_progress: Callable[[float], None] | None = None,
    cancel_event: threading.Event | None = None,
) -> None:
    """Prepare a USB/DVD-like bootable Windows Setup (WinPE) partition directly on the target disk."""
    src = Path(opts.source_path).resolve()
    if src.suffix.lower() != ".iso":
        raise ValueError(
            "USB/DVD tarzı klasik Windows Setup modu için tam Windows `.iso` dosyası seçilmelidir. "
            "Tekil `install.wim`/`install.esd` dosyaları için 'Hızlı Direkt Kurulum' modunu kullanın."
        )

    if on_output:
        on_output(f"[1/4] Windows ISO bağlanıyor: {src.name}")
    iso_root = Path(mount_iso(src))
    try:
        if not (iso_root / "sources" / "boot.wim").is_file():
            raise FileNotFoundError(
                "ISO içinde `sources\\boot.wim` bulunamadı; bu ISO klasik Windows Setup ortamı içermiyor."
            )
        if cancel_event and cancel_event.is_set():
            raise RuntimeError("İşlem kullanıcı tarafından iptal edildi.")

        iso_mb = int(src.stat().st_size / (1024 * 1024))
        setup_size_mb = min(30000, max(8192, iso_mb + 2048))
        fs = "FAT32" if setup_size_mb <= 30000 and opts.boot_mode.upper() == "UEFI" else "NTFS"

        if opts.wipe_disk:
            if on_output:
                on_output(
                    f"[2/4] Disk {opts.target_disk.number} klasik kurulum için hazırlanıyor "
                    f"({opts.boot_mode}, {setup_size_mb} MB {fs} kurulum bölümü + kalan alan ayrılmamış)..."
                )
            setup_letter = prepare_disk_for_winpe_setup(
                opts.target_disk,
                boot_mode=opts.boot_mode,
                setup_size_mb=setup_size_mb,
                filesystem=fs,
                label="HMZ_SETUP",
                fill_entire_disk=False,
                allow_system_disk=opts.allow_system_disk,
                on_output=on_output,
            )
        else:
            if not opts.existing_windows_letter:
                raise ValueError("Mevcut bölüm modunda kurulum dosyalarının yazılacağı sürücü harfini seçin.")
            setup_letter = opts.existing_windows_letter.upper().rstrip(":\\/")
            enough, free_b, req_b = check_free_space(f"{setup_letter}:\\", int(src.stat().st_size * 1.15))
            if not enough:
                raise RuntimeError(
                    f"{setup_letter}:\\ bölümünde yeterli boş alan yok "
                    f"(Mevcut: {format_gb(free_b)}, Gereken: {format_gb(req_b)})."
                )
            # Detect target volume filesystem
            part_match = next(
                (p for p in opts.target_disk.partitions if (p.drive_letter or "").upper() == setup_letter),
                None,
            )
            if part_match and part_match.filesystem:
                fs = part_match.filesystem.upper()

        if on_progress:
            on_progress(10.0)

        dest_root = Path(f"{setup_letter}:\\")
        if on_output:
            on_output(f"[3/4] Klasik Windows Kurulum medyası hazırlanıyor -> {dest_root}")
        copy_windows_setup_media(
            iso_root,
            dest_root,
            filesystem=fs,
            unattend=opts.unattend,
            include_host_drivers=opts.export_host_drivers,
            on_output=on_output,
            on_progress=on_progress,
            cancel_event=cancel_event,
        )

        if on_output:
            on_output(f"[4/4] Önyükleme kayıtları doğrulanıyor ({opts.boot_mode})...")
        _apply_bootsect_if_needed(iso_root, setup_letter, boot_mode=opts.boot_mode, on_output=on_output)

        if on_progress:
            on_progress(100.0)
        if on_output:
            on_output(
                "[TAMAMLANDI] Klasik USB/DVD tarzı Windows Kurulum ortamı hedef diske hazırlandı! "
                "Bilgisayarı yeniden başlatıp BIOS/UEFI Boot menüsünden bu diski seçtiğinizde "
                "gerçek Windows Kurulum Sihirbazı açılacak ve diskin kalan ayrılmamış alanına Windows'u kurabileceksiniz."
            )
    finally:
        dismount_iso(src)


def _apply_bcdboot(
    win_dir: str,
    efi_letter: str,
    firmware_flag: str,
    *,
    on_output: Callable[[str], None] | None = None,
    cancel_event: threading.Event | None = None,
) -> None:
    if on_output:
        on_output(f"[4/4] Önyükleme (BCD) yazılıyor: {win_dir} -> {efi_letter}: ({firmware_flag})")
    bcd_res = run_command(
        ["bcdboot", win_dir, "/s", f"{efi_letter}:", "/f", firmware_flag],
        on_output=on_output,
        cancel_event=cancel_event,
    )
    if bcd_res.cancelled:
        raise RuntimeError("Kurulum kullanıcı tarafından iptal edildi.")
    if bcd_res.returncode != 0:
        raise RuntimeError(f"BCDBoot başarısız (kod {bcd_res.returncode}):\n{bcd_res.stdout}")


def install_windows(
    opts: InstallOptions,
    *,
    on_output: Callable[[str], None] | None = None,
    on_progress: Callable[[float], None] | None = None,
    cancel_event: threading.Event | None = None,
) -> None:
    """Deploy Windows via USB/DVD-like WinPE Setup (default) or Direct DISM Apply-Image."""
    src = Path(opts.source_path).resolve()
    if not src.exists():
        raise FileNotFoundError(f"Kaynak dosya bulunamadı: {src}")

    if opts.install_mode == "winpe_setup":
        _install_winpe_setup(opts, on_output=on_output, on_progress=on_progress, cancel_event=cancel_event)
        return

    if opts.optimize_windows11 and "windows 11" not in opts.edition_name.casefold():
        raise ValueError("Windows 11 optimizasyonu için Windows 11 sürümü seçilmelidir.")

    mounted_iso: Path | None = None
    wim_path: Path

    try:
        if src.suffix.lower() == ".iso":
            if on_output:
                on_output(f"[1/4] ISO bağlanıyor: {src.name}")
            iso_root = mount_iso(src)
            mounted_iso = src
            found = find_install_image(iso_root)
            if found is None:
                raise FileNotFoundError(
                    f"ISO içinde sources/install.wim veya install.esd bulunamadı: {iso_root}"
                )
            wim_path = found
        else:
            wim_path = src

        if cancel_event and cancel_event.is_set():
            raise RuntimeError("İşlem kullanıcı tarafından iptal edildi.")

        efi_letter: str | None = None
        if opts.wipe_disk:
            if on_output:
                on_output(f"[2/4] Disk {opts.target_disk.number} bölümlendiriliyor ({opts.boot_mode})...")
            efi_letter, win_letter = prepare_disk_for_install(
                opts.target_disk,
                boot_mode=opts.boot_mode,
                windows_size_mb=opts.windows_size_mb,
                create_winre=opts.create_winre,
                allow_system_disk=opts.allow_system_disk,
                on_output=on_output,
            )
        else:
            if not opts.existing_windows_letter:
                raise ValueError("Mevcut bölüm kurulumu için Windows sürücü harfi gerekli.")
            if not opts.existing_efi_letter and not opts.existing_efi_partition_number:
                raise ValueError("Mevcut bölüm kurulumu için EFI/Boot bölümü seçilmelidir.")
            win_letter = opts.existing_windows_letter.upper().rstrip(":\\/")
            efi_letter = opts.existing_efi_letter.upper().rstrip(":\\/") if opts.existing_efi_letter else None
            min_required = max(18 * 1024 ** 3, int(wim_path.stat().st_size * 2.2))
            enough, free_b, req_b = check_free_space(f"{win_letter}:\\", min_required)
            if not enough:
                raise RuntimeError(
                    f"{win_letter}:\\ bölümünde yeterli boş alan yok "
                    f"(Mevcut: {format_gb(free_b)}, Önerilen en az: {format_gb(req_b)})."
                )

        if on_progress:
            on_progress(5.0)

        apply_dir = f"{win_letter}:\\"
        if on_output:
            on_output(
                f"[3/4] İmaj uygulanıyor: {wim_path.name} (Index {opts.edition_index}) -> {apply_dir}"
            )

        def _handle_dism_line(line: str) -> None:
            if on_output:
                on_output(line)
            pct = parse_dism_progress(line)
            if pct is not None and on_progress:
                on_progress(5.0 + (pct * 0.85))

        dism_cmd = [
            "dism",
            "/English",
            "/Apply-Image",
            f"/ImageFile:{wim_path}",
            f"/Index:{opts.edition_index}",
            f"/ApplyDir:{apply_dir}",
        ]
        res = run_command(dism_cmd, on_output=_handle_dism_line, cancel_event=cancel_event)
        if res.cancelled:
            raise RuntimeError("Kurulum kullanıcı tarafından iptal edildi.")
        if res.returncode != 0:
            raise RuntimeError(f"DISM Apply-Image başarısız (kod {res.returncode}):\n{res.stdout}")

        if opts.unattend is not None:
            panther = Path(f"{win_letter}:\\Windows\\Panther\\unattend.xml")
            save_unattend_xml(opts.unattend, panther)
            if on_output:
                on_output(f"[+] Katılımsız kurulum dosyası eklendi: {panther}")

        if on_progress:
            on_progress(92.0)

        win_dir = f"{win_letter}:\\Windows"
        firmware_flag = "UEFI" if opts.boot_mode.upper() == "UEFI" else "BIOS"

        if efi_letter:
            _apply_bcdboot(win_dir, efi_letter, firmware_flag, on_output=on_output, cancel_event=cancel_event)
        elif opts.existing_efi_partition_number:
            with temporary_partition_letter(
                opts.target_disk.number,
                opts.existing_efi_partition_number,
                on_output=on_output,
            ) as temp_efi:
                _apply_bcdboot(win_dir, temp_efi, firmware_flag, on_output=on_output, cancel_event=cancel_event)

        if opts.optimize_windows11:
            if on_output:
                on_output("[Optimize] Windows 11 için güvenli temizlik profili uygulanıyor.")
            try:
                optional_apps = [p.package_name for p in list_provisioned_appx(apply_dir) if p.recommend_remove]
                if optional_apps:
                    if on_output:
                        on_output(f"[Optimize] {len(optional_apps)} tanınan isteğe bağlı uygulama kaldırılacak.")
                    remove_provisioned_appx(apply_dir, optional_apps, on_output=on_output)
                elif on_output:
                    on_output("[Optimize] Güvenli profilde kaldırılacak isteğe bağlı uygulama bulunmadı.")
                apply_offline_registry_tweaks(
                    apply_dir,
                    disable_telemetry=True,
                    optimize_win11=True,
                    on_output=on_output,
                )
            except Exception as exc:
                raise RuntimeError(
                    "Windows diske uygulandı ve önyükleme dosyaları hazırlandı ancak Windows 11 optimizasyonu tamamlanamadı. "
                    f"Hedef disk önyüklenebilir durumda; ayrıntı: {exc}"
                ) from exc

        if opts.portable_os:
            set_portable_os(apply_dir, enabled=True, on_output=on_output)

        if opts.export_host_drivers:
            with tempfile.TemporaryDirectory(prefix="hmztohdd-hostdrv-") as drv_tmp:
                export_host_drivers(drv_tmp, on_output=on_output, cancel_event=cancel_event)
                inject_drivers(apply_dir, drv_tmp, tolerant=True, on_output=on_output, cancel_event=cancel_event)

        if on_progress:
            on_progress(100.0)
        if on_output:
            on_output("[TAMAMLANDI] Windows kurulumu başarıyla tamamlandı! Bilgisayarı yeniden başlatıp hedef diskten boot edebilirsiniz.")

    finally:
        if mounted_iso is not None:
            dismount_iso(mounted_iso)
