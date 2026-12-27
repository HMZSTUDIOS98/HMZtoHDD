"""ISO mount/extract/inspect/rebuild and WIM/ESD inspection via DISM."""

from __future__ import annotations

import os
import re
import shutil
import tempfile
import threading
import winreg
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

from hmz.core.offline_editor import (
    AppxPackageInfo,
    _convert_esd_to_wim,
    apply_offline_registry_tweaks,
    inject_drivers,
    remove_appx_from_image,
    scan_image_appx_packages,
)
from hmz.core.runner import run_command, run_powershell
from hmz.core.system_helpers import is_user_writable_dir, require_free_space
from hmz.core.unattend import save_unattend_xml

FAT32_MAX_FILE_BYTES = 4 * 1024 * 1024 * 1024 - 1


@dataclass
class WimEdition:
    """Represents an edition inside install.wim or install.esd."""

    index: int
    name: str
    description: str
    size_bytes: int

    @property
    def size_gb(self) -> float:
        return round(self.size_bytes / (1024**3), 2)

    @property
    def display_label(self) -> str:
        return f"[{self.index}] {self.name} ({self.size_gb} GB)"


@dataclass
class IsoAppxScan:
    editions: list[WimEdition]
    image_name: str
    selected_index: int
    packages: list[AppxPackageInfo]


@dataclass
class IsoInspection:
    """Smart inspection result for a Windows, Linux, or generic OS ISO."""

    iso_path: Path
    iso_size_bytes: int
    os_kind: str  # "Windows 11", "Windows 10", "Windows", "Linux", "Diğer"
    is_windows: bool
    is_windows_11: bool
    has_boot_wim: bool
    has_efi_boot: bool
    has_bios_boot: bool
    install_image_name: str
    install_image_size_bytes: int
    needs_wim_split_for_fat32: bool
    editions: list[WimEdition] = field(default_factory=list)
    recommendations: list[str] = field(default_factory=list)


def mount_iso(iso_path: str | Path) -> str:
    """Mount an ISO file safely via env-var passing (no PowerShell injection) and return its drive root."""
    path = str(Path(iso_path).resolve())
    ps = (
        "$img = Mount-DiskImage -ImagePath $env:HMZ_ISO_PATH -PassThru; "
        "$vol = $img | Get-Volume; "
        "if (-not $vol -or -not $vol.DriveLetter) { "
        "  Start-Sleep -Milliseconds 400; "
        "  $vol = (Get-DiskImage -ImagePath $env:HMZ_ISO_PATH) | Get-Volume "
        "}; "
        "if (-not $vol -or -not $vol.DriveLetter) { throw 'ISO sürücü harfi alınamadı.' }; "
        "Write-Output ($vol.DriveLetter + ':\\')"
    )
    res = run_powershell(ps, env={"HMZ_ISO_PATH": path})
    if res.returncode != 0:
        raise RuntimeError(f"ISO bağlanamadı: {res.stdout}")
    return res.stdout.strip().splitlines()[-1].strip()


def dismount_iso(iso_path: str | Path) -> None:
    """Dismount a previously mounted ISO file safely via env-var passing."""
    path = str(Path(iso_path).resolve())
    ps = "Dismount-DiskImage -ImagePath $env:HMZ_ISO_PATH -ErrorAction SilentlyContinue"
    run_powershell(ps, env={"HMZ_ISO_PATH": path})


def find_install_image(root_dir: str | Path) -> Path | None:
    """Locate `sources/install.wim`, `sources/install.esd`, or `sources/install.swm` under `root_dir`."""
    root = Path(root_dir)
    for candidate in ("sources/install.wim", "sources/install.esd", "sources/install.swm"):
        p = root / candidate
        if p.exists():
            return p
    return None


def parse_dism_wim_info(output: str) -> list[WimEdition]:
    """Parse `dism /Get-WimInfo` output into a list of `WimEdition`."""
    editions: list[WimEdition] = []
    current: dict[str, str] = {}

    def _flush() -> None:
        if "index" in current and "name" in current:
            raw_size = current.get("size", "0").replace(".", "").replace(",", "")
            digits = re.findall(r"\d+", raw_size)
            size_val = int(digits[0]) if digits else 0
            editions.append(
                WimEdition(
                    index=int(current["index"]),
                    name=current["name"],
                    description=current.get("description", current["name"]),
                    size_bytes=size_val,
                )
            )

    for line in output.splitlines():
        stripped = line.strip()
        if not stripped:
            continue
        m_idx = re.match(r"^(?:Index|Dizin)\s*:\s*(\d+)$", stripped, re.IGNORECASE)
        if m_idx:
            _flush()
            current = {"index": m_idx.group(1)}
            continue
        m_name = re.match(r"^(?:Name|Ad)\s*:\s*(.+)$", stripped, re.IGNORECASE)
        if m_name:
            current["name"] = m_name.group(1).strip()
            continue
        m_desc = re.match(r"^(?:Description|Açıklama)\s*:\s*(.+)$", stripped, re.IGNORECASE)
        if m_desc:
            current["description"] = m_desc.group(1).strip()
            continue
        m_size = re.match(r"^(?:Size|Boyut)\s*:\s*(.+)$", stripped, re.IGNORECASE)
        if m_size:
            current["size"] = m_size.group(1).strip()

    _flush()
    return editions


def get_wim_editions(wim_path: str | Path) -> list[WimEdition]:
    """Run DISM `/Get-WimInfo` on a WIM/ESD file and return editions."""
    path = str(Path(wim_path).resolve())
    res = run_command(["dism", "/English", "/Get-WimInfo", f"/WimFile:{path}"])
    if res.returncode != 0:
        raise RuntimeError(f"WIM/ESD okunamadı (Yönetici yetkisi gerekebilir):\n{res.stdout}")
    return parse_dism_wim_info(res.stdout)


def classify_iso_structure(
    iso_path: Path,
    iso_size_bytes: int,
    *,
    entries_lower: set[str],
    has_boot_wim: bool,
    has_efi_boot: bool,
    has_bios_boot: bool,
    install_image_name: str,
    install_image_size_bytes: int,
    editions: list[WimEdition],
) -> IsoInspection:
    """Pure classification logic for smart Rufus-style ISO analysis and recommendations."""
    is_windows = bool(install_image_name or (has_boot_wim and "setup.exe" in entries_lower))
    edition_names = " ".join(e.name.casefold() for e in editions)
    stem_lower = iso_path.stem.casefold()
    is_win11 = is_windows and ("windows 11" in edition_names or "win11" in stem_lower or "windows11" in stem_lower)
    is_win10 = is_windows and not is_win11 and ("windows 10" in edition_names or "win10" in stem_lower)

    linux_markers = {
        "casper", "isolinux", "live", "arch", "ubuntu", "fedora", "boot/grub",
        ".disk", "dists", "pool", "images/efiboot.img",
    }
    is_linux = (not is_windows) and (
        bool(entries_lower & linux_markers)
        or any(tok in stem_lower for tok in ("ubuntu", "debian", "fedora", "mint", "arch", "kali", "manjaro", "linux", "pop", "opensuse"))
    )

    if is_win11:
        os_kind = "Windows 11"
    elif is_win10:
        os_kind = "Windows 10"
    elif is_windows:
        os_kind = "Windows"
    elif is_linux:
        os_kind = "Linux"
    else:
        os_kind = "Diğer"

    needs_split = (
        install_image_name.casefold().endswith(".wim")
        and install_image_size_bytes > FAT32_MAX_FILE_BYTES
    )

    recs: list[str] = []
    if is_win11:
        recs.append("Windows 11 algılandı: TPM 2.0, Secure Boot, RAM ve CPU gereksinimlerini kaldırma (LabConfig) önerilir.")
        recs.append("Microsoft Hesabı zorunluluğunu kaldırma (BypassNRO), OOBE gizlilik atlama ve otomatik BitLocker kapatma önerilir.")
    elif is_win10 or is_windows:
        recs.append("Windows kurulum ISO'su algılandı: isteğe bağlı yerel hesap ve OOBE atlama eklenebilir.")
    elif is_linux:
        recs.append("Linux ISO'su algılandı: Hibrit Linux medyaları için 'DD (Ham İmaj) Modu' veya FAT32 + GPT/MBR önerilir.")
    else:
        recs.append("Genel ISO algılandı: dosya yapısı kopyalama (ISO modu) veya ham DD modu seçilebilir.")

    if needs_split:
        gb = install_image_size_bytes / (1024**3)
        recs.append(
            f"install.wim ({gb:.2f} GB) FAT32'nin 4 GB sınırını aşıyor: Secure Boot uyumlu FAT32 için otomatik .swm bölme kullanılacak."
        )
    if not has_efi_boot:
        recs.append("ISO içinde UEFI boot dosyası bulunamadı; Legacy (MBR) modu önerilir.")

    return IsoInspection(
        iso_path=iso_path,
        iso_size_bytes=iso_size_bytes,
        os_kind=os_kind,
        is_windows=is_windows,
        is_windows_11=is_win11,
        has_boot_wim=has_boot_wim,
        has_efi_boot=has_efi_boot,
        has_bios_boot=has_bios_boot,
        install_image_name=install_image_name,
        install_image_size_bytes=install_image_size_bytes,
        needs_wim_split_for_fat32=needs_split,
        editions=editions,
        recommendations=recs,
    )


def inspect_iso_details(
    iso_path: str | Path,
    *,
    on_output: Callable[[str], None] | None = None,
) -> IsoInspection:
    """Mount an ISO read-only and inspect OS family, editions, boot files, and 4 GB WIM status."""
    iso = Path(iso_path).resolve()
    if not iso.is_file() or iso.suffix.lower() != ".iso":
        raise FileNotFoundError(f"Geçerli bir .iso dosyası seçin: {iso}")
    iso_size = iso.stat().st_size
    if on_output:
        on_output(f"[ISO Analiz] İnceleniyor: {iso.name}")
    root = Path(mount_iso(iso))
    try:
        entries_lower: set[str] = set()
        for child in root.iterdir():
            entries_lower.add(child.name.casefold())
        for rel in ("boot/grub", "images/efiboot.img"):
            if (root / rel).exists():
                entries_lower.add(rel)

        has_boot_wim = (root / "sources" / "boot.wim").is_file()
        has_efi_boot = (
            (root / "efi" / "boot" / "bootx64.efi").is_file()
            or (root / "efi" / "microsoft" / "boot" / "efisys.bin").is_file()
            or (root / "efi").is_dir()
        )
        has_bios_boot = (
            (root / "boot" / "etfsboot.com").is_file()
            or (root / "bootmgr").is_file()
            or (root / "isolinux").is_dir()
        )

        img = find_install_image(root)
        img_name = img.name if img else ""
        img_size = img.stat().st_size if img else 0
        editions: list[WimEdition] = []
        if img is not None:
            try:
                editions = get_wim_editions(img)
            except Exception as exc:
                if on_output:
                    on_output(f"[ISO Analiz] Sürüm listesi okunamadı (devam ediliyor): {exc}")

        info = classify_iso_structure(
            iso,
            iso_size,
            entries_lower=entries_lower,
            has_boot_wim=has_boot_wim,
            has_efi_boot=has_efi_boot,
            has_bios_boot=has_bios_boot,
            install_image_name=img_name,
            install_image_size_bytes=img_size,
            editions=editions,
        )
        if on_output:
            on_output(f"[ISO Analiz] Tespit edilen sistem: {info.os_kind} ({len(info.editions)} sürüm)")
        return info
    finally:
        dismount_iso(iso)


def scan_iso_appx_packages(
    iso_path: str | Path,
    index: int | None = None,
    *,
    on_output: Callable[[str], None] | None = None,
) -> IsoAppxScan:
    """Scan the selected Windows edition's provisioned Appx packages in a source ISO."""
    iso = Path(iso_path).resolve()
    if not iso.is_file() or iso.suffix.lower() != ".iso":
        raise FileNotFoundError(f"Geçerli bir Windows ISO seçin: {iso}")
    if on_output:
        on_output(f"[ISO] ISO bağlanıyor ve sürümler okunuyor: {iso.name}")
    root = mount_iso(iso)
    try:
        image = find_install_image(root)
        if image is None:
            raise FileNotFoundError("ISO içinde sources\\install.wim veya install.esd bulunamadı.")
        editions = get_wim_editions(image)
        if not editions:
            raise RuntimeError("ISO içindeki Windows sürümleri okunamadı.")
        selected_index = index or editions[0].index
        selected = next((edition for edition in editions if edition.index == selected_index), None)
        if selected is None:
            raise ValueError(f"ISO'da {selected_index} numaralı Windows sürümü yok.")
        packages = scan_image_appx_packages(image, selected.index, on_output=on_output)
        if on_output:
            on_output(
                f"[ISO] {selected.name}: {len(packages)} paket, "
                f"{sum(package.recommend_remove for package in packages)} kaldırma adayı."
            )
        return IsoAppxScan(editions, image.name, selected.index, packages)
    finally:
        dismount_iso(iso)


def _export_editions(
    image_path: Path,
    editions_to_export: list[WimEdition],
    *,
    compress_esd: bool = False,
    cancel_event: threading.Event | None = None,
    on_output: Callable[[str], None] | None = None,
) -> Path:
    """Export one or all editions to WIM or ESD and replace the working image."""
    target_ext = ".esd" if compress_esd else ".wim"
    compress_mode = "recovery" if compress_esd else "max"
    temp_out = image_path.with_name(f"install.hmz-export{target_ext}")
    temp_out.unlink(missing_ok=True)
    for edition in editions_to_export:
        if cancel_event and cancel_event.is_set():
            temp_out.unlink(missing_ok=True)
            raise RuntimeError("İşlem kullanıcı tarafından iptal edildi.")
        if on_output:
            on_output(
                f"[ISO] Sürüm dışa aktarılıyor ({'ESD sıkıştırma' if compress_esd else 'WIM'}): "
                f"[{edition.index}] {edition.name}"
            )
        res = run_command(
            [
                "dism",
                "/English",
                "/Export-Image",
                f"/SourceImageFile:{image_path}",
                f"/SourceIndex:{edition.index}",
                f"/DestinationImageFile:{temp_out}",
                f"/DestinationName:{edition.name}",
                f"/Compress:{compress_mode}",
                "/CheckIntegrity",
            ],
            on_output=on_output,
            cancel_event=cancel_event,
        )
        if res.cancelled:
            temp_out.unlink(missing_ok=True)
            raise RuntimeError("İşlem kullanıcı tarafından iptal edildi.")
        if res.returncode != 0:
            temp_out.unlink(missing_ok=True)
            raise RuntimeError(f"İmaj dışa aktarılamadı ({edition.name}):\n{res.stdout}")
    final_path = image_path.with_name(f"install{target_ext}")
    if image_path.exists():
        image_path.unlink()
    if final_path.exists() and final_path != temp_out:
        final_path.unlink()
    temp_out.replace(final_path)
    return final_path


def _apply_wim_offline_changes(
    image_path: Path,
    edition_index: int,
    *,
    driver_dir: str | Path | None = None,
    update_packages: list[str | Path] | None = None,
    registry_tweaks: dict[str, bool] | None = None,
    cancel_event: threading.Event | None = None,
    on_output: Callable[[str], None] | None = None,
) -> Path:
    """Mount a WIM image and apply drivers, updates, and registry tweaks."""
    tweaks = {k: bool(v) for k, v in (registry_tweaks or {}).items() if v}
    updates = [Path(p).resolve() for p in (update_packages or []) if str(p).strip()]
    has_drivers = bool(driver_dir and str(driver_dir).strip())
    if not has_drivers and not updates and not tweaks:
        return image_path

    working = _convert_esd_to_wim(image_path, on_output=on_output) if image_path.suffix.lower() == ".esd" else image_path
    with tempfile.TemporaryDirectory(prefix="hmztohdd-wimedit-") as temp_name:
        mount_dir = Path(temp_name) / "mount"
        mount_dir.mkdir()
        mount = run_command(
            [
                "dism",
                "/English",
                "/Mount-Image",
                f"/ImageFile:{working}",
                f"/Index:{edition_index}",
                f"/MountDir:{mount_dir}",
            ],
            on_output=on_output,
            cancel_event=cancel_event,
        )
        if mount.cancelled:
            raise RuntimeError("İşlem kullanıcı tarafından iptal edildi.")
        if mount.returncode != 0:
            raise RuntimeError(f"Windows imajı özelleştirme için bağlanamadı:\n{mount.stdout}")
        committed = False
        try:
            if has_drivers:
                inject_drivers(str(mount_dir), driver_dir, on_output=on_output)
            for pkg in updates:
                if cancel_event and cancel_event.is_set():
                    raise RuntimeError("İşlem kullanıcı tarafından iptal edildi.")
                if not pkg.is_file() or pkg.suffix.lower() not in {".cab", ".msu"}:
                    raise ValueError(f"Geçersiz güncelleme paketi: {pkg}")
                if on_output:
                    on_output(f"[ISO] Güncelleme ekleniyor: {pkg.name}")
                pkg_res = run_command(
                    ["dism", "/English", f"/Image:{mount_dir}", "/Add-Package", f"/PackagePath:{pkg}", "/PreventPending"],
                    on_output=on_output,
                    cancel_event=cancel_event,
                )
                if pkg_res.cancelled:
                    raise RuntimeError("İşlem kullanıcı tarafından iptal edildi.")
                if pkg_res.returncode != 0:
                    raise RuntimeError(f"Güncelleme paketi eklenemedi ({pkg.name}):\n{pkg_res.stdout}")
            if tweaks:
                apply_offline_registry_tweaks(
                    str(mount_dir),
                    bypass_win11=tweaks.get("bypass_win11", False),
                    disable_telemetry=tweaks.get("disable_telemetry", False),
                    optimize_win11=tweaks.get("optimize_win11", False),
                    classic_context_menu=tweaks.get("classic_context_menu", False),
                    show_file_extensions=tweaks.get("show_file_extensions", False),
                    disable_bing_search=tweaks.get("disable_bing_search", False),
                    on_output=on_output,
                )
            unmount = run_command(
                ["dism", "/English", "/Unmount-Image", f"/MountDir:{mount_dir}", "/Commit"],
                on_output=on_output,
            )
            if unmount.returncode != 0:
                raise RuntimeError(f"Düzenlenen imaj kaydedilemedi:\n{unmount.stdout}")
            committed = True
        finally:
            if not committed:
                run_command(["dism", "/English", "/Unmount-Image", f"/MountDir:{mount_dir}", "/Discard"])
    return working


def customize_iso(
    source_iso: str | Path,
    work_dir: str | Path,
    output_iso: str | Path,
    edition_index: int,
    package_names: list[str],
    *,
    unattend=None,
    driver_dir: str | Path | None = None,
    update_packages: list[str | Path] | None = None,
    registry_tweaks: dict[str, bool] | None = None,
    keep_only_selected_edition: bool = False,
    compress_esd: bool = False,
    cancel_event: threading.Event | None = None,
    on_output: Callable[[str], None] | None = None,
) -> Path:
    """Extract a clean source ISO copy, apply selected package/driver/update/registry changes, and rebuild it."""
    source, work, output = Path(source_iso).resolve(), Path(work_dir).resolve(), Path(output_iso).resolve()
    if not source.is_file() or source.suffix.lower() != ".iso":
        raise FileNotFoundError(f"Geçerli kaynak ISO bulunamadı: {source}")
    if output == source or output.suffix.lower() != ".iso":
        raise ValueError("Yeni çıktı, kaynak ISO'dan farklı bir .iso dosyası olmalıdır.")
    if output.exists():
        raise FileExistsError(f"Mevcut ISO üzerine yazılmıyor: {output}")
    try:
        output.relative_to(work)
    except ValueError:
        pass
    else:
        raise ValueError("Yeni ISO, çalışma klasörünün dışında olmalıdır.")
    if work.exists() and any(work.iterdir()):
        raise FileExistsError("ISO için boş bir çalışma klasörü seçin.")

    iso_size = source.stat().st_size
    require_free_space(work, int(iso_size * 2.2), "ISO çalışma klasörü")
    require_free_space(output, int(iso_size * 1.1), "Çıktı ISO konumu")

    if cancel_event and cancel_event.is_set():
        raise RuntimeError("İşlem kullanıcı tarafından iptal edildi.")

    if on_output:
        on_output("[ISO] Kaynak ISO çalışma kopyasına çıkarılıyor...")
    extract_iso(source, work, on_output=on_output, cancel_event=cancel_event)
    if cancel_event and cancel_event.is_set():
        raise RuntimeError("İşlem kullanıcı tarafından iptal edildi.")

    image = find_install_image(work)
    if image is None:
        raise FileNotFoundError("Çalışma kopyasında install.wim veya install.esd bulunamadı.")

    editions = get_wim_editions(image)
    selected_ed = next((e for e in editions if e.index == edition_index), None)
    if selected_ed is None:
        raise ValueError(f"İmajda {edition_index} numaralı Windows sürümü bulunamadı.")

    if package_names:
        image = remove_appx_from_image(
            image,
            edition_index,
            package_names,
            allow_comprehensive=True,
            on_output=on_output,
        )
    if cancel_event and cancel_event.is_set():
        raise RuntimeError("İşlem kullanıcı tarafından iptal edildi.")

    image = _apply_wim_offline_changes(
        image,
        edition_index,
        driver_dir=driver_dir,
        update_packages=update_packages,
        registry_tweaks=registry_tweaks,
        cancel_event=cancel_event,
        on_output=on_output,
    )

    if keep_only_selected_edition or compress_esd:
        export_list = [selected_ed] if keep_only_selected_edition else editions
        _export_editions(
            image,
            export_list,
            compress_esd=compress_esd,
            cancel_event=cancel_event,
            on_output=on_output,
        )

    if unattend is not None:
        path = save_unattend_xml(unattend, work / "autounattend.xml")
        if on_output:
            on_output(f"[ISO] Katılımsız kurulum yanıtı eklendi: {path.name}")
    return rebuild_bootable_iso(work, output, on_output=on_output, cancel_event=cancel_event)


def extract_iso(
    iso_path: str | Path,
    dest_dir: str | Path,
    *,
    exclude_files: list[str] | None = None,
    cancel_event: threading.Event | None = None,
    on_output: Callable[[str], None] | None = None,
) -> Path:
    """Mount an ISO and copy all files into `dest_dir`."""
    dest = Path(dest_dir).resolve()
    dest.mkdir(parents=True, exist_ok=True)
    if on_output:
        on_output(f"[ISO] Bağlanıyor: {iso_path}")
    drive_root = Path(mount_iso(iso_path))
    try:
        if on_output:
            on_output(f"[ISO] Dosyalar çıkarılıyor -> {dest}")
        cmd = [
            "robocopy",
            str(drive_root),
            str(dest),
            "/E",
            "/R:1",
            "/W:1",
            "/NP",
            "/NFL",
            "/NDL",
        ]
        if exclude_files:
            cmd.append("/XF")
            cmd.extend(exclude_files)
        res = run_command(cmd, on_output=on_output, cancel_event=cancel_event)
        if res.cancelled:
            raise RuntimeError("ISO çıkarma işlemi iptal edildi.")
        if res.returncode >= 8:
            raise RuntimeError(f"Robocopy hatası (kod {res.returncode}):\n{res.stdout}")
    finally:
        dismount_iso(iso_path)
    if on_output:
        on_output("[ISO] Çıkarma tamamlandı.")
    return dest


def _find_adk_from_registry() -> Path | None:
    if os.name != "nt":
        return None
    roots_key = r"SOFTWARE\Microsoft\Windows Kits\Installed Roots"
    for access in (winreg.KEY_READ | winreg.KEY_WOW64_64KEY, winreg.KEY_READ | winreg.KEY_WOW64_32KEY):
        try:
            with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, roots_key, 0, access) as key:
                for val_name in ("KitsRoot10", "KitsRoot11"):
                    try:
                        kit_root, _ = winreg.QueryValueEx(key, val_name)
                    except FileNotFoundError:
                        continue
                    candidate = (
                        Path(str(kit_root).rstrip("\\/"))
                        / "Assessment and Deployment Kit"
                        / "Deployment Tools"
                        / "amd64"
                        / "Oscdimg"
                        / "oscdimg.exe"
                    )
                    if candidate.is_file():
                        return candidate
        except OSError:
            continue
    return None


def find_iso_builder() -> tuple[str, Path] | None:
    """Find `oscdimg.exe` (Windows ADK) or `xorriso` from trusted system locations."""
    reg_adk = _find_adk_from_registry()
    if reg_adk is not None:
        return ("oscdimg", reg_adk)

    adk_candidates = [
        Path(r"C:\Program Files (x86)\Windows Kits\10\Assessment and Deployment Kit\Deployment Tools\amd64\Oscdimg\oscdimg.exe"),
        Path(r"C:\Program Files (x86)\Windows Kits\11\Assessment and Deployment Kit\Deployment Tools\amd64\Oscdimg\oscdimg.exe"),
        Path(r"C:\Program Files\Windows Kits\10\Assessment and Deployment Kit\Deployment Tools\amd64\Oscdimg\oscdimg.exe"),
        Path(r"C:\Program Files\Windows Kits\11\Assessment and Deployment Kit\Deployment Tools\amd64\Oscdimg\oscdimg.exe"),
    ]
    for p in adk_candidates:
        if p.is_file():
            return ("oscdimg", p)

    # Only accept PATH tools from admin-protected system directories (avoid PATH hijacking).
    for tool in ("oscdimg", "oscdimg.exe", "xorriso", "mkisofs"):
        found = shutil.which(tool)
        if found:
            tool_path = Path(found).resolve()
            if not is_user_writable_dir(tool_path.parent):
                kind = "oscdimg" if "oscdimg" in tool else "xorriso"
                return (kind, tool_path)
    return None


def build_oscdimg_bootdata(source_dir: Path) -> str:
    """Build oscdimg `-bootdata` using relative paths (safe even when source_dir contains spaces)."""
    etfsboot = source_dir / "boot" / "etfsboot.com"
    efisys = source_dir / "efi" / "microsoft" / "boot" / "efisys.bin"
    if not efisys.exists():
        raise FileNotFoundError(f"UEFI boot dosyası bulunamadı: {efisys}")
    if etfsboot.exists():
        return r"-bootdata:2#p0,e,bboot\etfsboot.com#pEF,e,befi\microsoft\boot\efisys.bin"
    return r"-bootdata:1#pEF,e,befi\microsoft\boot\efisys.bin"


def rebuild_bootable_iso(
    source_dir: str | Path,
    output_iso: str | Path,
    *,
    label: str = "HMZ_WIN",
    cancel_event: threading.Event | None = None,
    on_output: Callable[[str], None] | None = None,
) -> Path:
    """Create a dual BIOS+UEFI bootable Windows ISO from `source_dir`."""
    src = Path(source_dir).resolve()
    out = Path(output_iso).resolve()
    out.parent.mkdir(parents=True, exist_ok=True)

    builder = find_iso_builder()
    if builder is None:
        raise FileNotFoundError(
            "Bootable ISO oluşturmak için `oscdimg.exe` (Windows ADK) veya sistem dizininde `xorriso` gerekli."
        )

    kind, tool_path = builder
    if kind == "oscdimg":
        bootdata = build_oscdimg_bootdata(src)
        cmd = [
            str(tool_path),
            "-m",
            "-o",
            "-u2",
            "-udfver102",
            f"-l{label}",
            bootdata,
            ".",
            str(out),
        ]
        cwd = str(src)
    else:
        efisys = src / "efi" / "microsoft" / "boot" / "efisys.bin"
        if not efisys.exists():
            raise FileNotFoundError(f"UEFI boot dosyası bulunamadı: {efisys}")
        cmd = [
            str(tool_path),
            "-as",
            "mkisofs",
            "-iso-level",
            "4",
            "-udf",
            "-V",
            label,
            "-e",
            "efi/microsoft/boot/efisys.bin",
            "-no-emul-boot",
            "-o",
            str(out),
            str(src),
        ]
        cwd = None

    if on_output:
        on_output(f"[ISO] Bootable ISO oluşturuluyor ({kind}): {out}")
    res = run_command(cmd, cwd=cwd, on_output=on_output, cancel_event=cancel_event)
    if res.cancelled:
        out.unlink(missing_ok=True)
        raise RuntimeError("ISO oluşturma işlemi iptal edildi.")
    if res.returncode != 0:
        raise RuntimeError(f"ISO oluşturma başarısız:\n{res.stdout}")
    if on_output:
        on_output(f"[ISO] Hazır: {out}")
    return out
