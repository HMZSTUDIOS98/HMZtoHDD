"""WinToHDD-style direct Windows deployment engine (DiskPart + DISM + BCDBoot)."""

from __future__ import annotations

import re
import tempfile
import threading
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from hmz.core.disk_manager import DiskInfo, prepare_disk_for_install
from hmz.core.iso_manager import dismount_iso, find_install_image, mount_iso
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
    wipe_disk: bool = True
    existing_windows_letter: str | None = None
    existing_efi_letter: str | None = None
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


def install_windows(
    opts: InstallOptions,
    *,
    on_output: Callable[[str], None] | None = None,
    on_progress: Callable[[float], None] | None = None,
    cancel_event: threading.Event | None = None,
) -> None:
    """Deploy Windows from ISO/WIM/ESD directly onto a target HDD/SSD."""
    src = Path(opts.source_path).resolve()
    if not src.exists():
        raise FileNotFoundError(f"Kaynak dosya bulunamadı: {src}")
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
            if not opts.existing_windows_letter or not opts.existing_efi_letter:
                raise ValueError("Mevcut bölüm kurulumu için Windows ve EFI sürücü harfleri gerekli.")
            win_letter = opts.existing_windows_letter.upper().rstrip(":")
            efi_letter = opts.existing_efi_letter.upper().rstrip(":")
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
                on_progress(5.0 + (pct * 0.87))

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
            on_progress(94.0)

        win_dir = f"{win_letter}:\\Windows"
        firmware_flag = "UEFI" if opts.boot_mode.upper() == "UEFI" else "BIOS"
        if on_output:
            on_output(f"[4/4] Önyükleme (BCD) yazılıyor: {win_dir} -> {efi_letter}: ({firmware_flag})")

        bcd_res = run_command(
            ["bcdboot", win_dir, "/s", f"{efi_letter}:", "/f", firmware_flag],
            on_output=on_output,
            cancel_event=cancel_event,
        )
        if bcd_res.returncode != 0:
            raise RuntimeError(f"BCDBoot başarısız (kod {bcd_res.returncode}):\n{bcd_res.stdout}")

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
            set_portable_os(win_letter, enabled=True, on_output=on_output)

        if opts.export_host_drivers:
            with tempfile.TemporaryDirectory(prefix="hmztohdd-hostdrv-") as drv_tmp:
                export_host_drivers(drv_tmp, on_output=on_output)
                inject_drivers(win_letter, drv_tmp, on_output=on_output)

        if on_progress:
            on_progress(100.0)
        if on_output:
            on_output("[TAMAMLANDI] Windows kurulumu başarıyla tamamlandı! Bilgisayarı yeniden başlatıp hedef diskten boot edebilirsiniz.")

    finally:
        if mounted_iso is not None:
            dismount_iso(mounted_iso)
