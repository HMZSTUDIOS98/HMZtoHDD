"""ISO mount/extract/rebuild and WIM/ESD inspection via DISM."""

from __future__ import annotations

import re
import shutil
import tempfile
import threading
from dataclasses import dataclass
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
from hmz.core.system_helpers import require_free_space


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


def mount_iso(iso_path: str | Path) -> str:
    """Mount an ISO file and return its assigned drive root (e.g. 'E:\\')."""
    path = str(Path(iso_path).resolve())
    ps = (
        f"$img = Mount-DiskImage -ImagePath '{path}' -PassThru; "
        "$vol = $img | Get-Volume; "
        "if (-not $vol.DriveLetter) { throw 'ISO sürücü harfi alınamadı.' }; "
        "Write-Output ($vol.DriveLetter + ':\\')"
    )
    res = run_powershell(ps)
    if res.returncode != 0:
        raise RuntimeError(f"ISO bağlanamadı: {res.stdout}")
    return res.stdout.strip().splitlines()[-1].strip()


def dismount_iso(iso_path: str | Path) -> None:
    """Dismount a previously mounted ISO file."""
    path = str(Path(iso_path).resolve())
    ps = f"Dismount-DiskImage -ImagePath '{path}' -ErrorAction SilentlyContinue"
    run_powershell(ps)


def find_install_image(root_dir: str | Path) -> Path | None:
    """Locate `sources/install.wim` or `sources/install.esd` under `root_dir`."""
    root = Path(root_dir)
    for candidate in ("sources/install.wim", "sources/install.esd"):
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


def scan_iso_appx_packages(iso_path: str | Path, index: int | None = None, *,
                           on_output: Callable[[str], None] | None = None) -> IsoAppxScan:
    """Scan the selected Windows edition's provisioned Appx packages in a source ISO."""
    iso = Path(iso_path).resolve()
    if not iso.is_file() or iso.suffix.lower() != ".iso":
        raise FileNotFoundError(f"Geçerli bir Windows ISO seçin: {iso}")
    escaped = str(iso).replace("'", "''")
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
            on_output(f"[ISO] {selected.name}: {len(packages)} paket, "
                      f"{sum(package.recommend_remove for package in packages)} kaldırma adayı.")
        return IsoAppxScan(editions, image.name, selected.index, packages)
    finally:
        dismount_iso(iso)


def _export_single_edition(
    image_path: Path,
    edition_index: int,
    edition_name: str,
    *,
    compress_esd: bool = False,
    on_output: Callable[[str], None] | None = None,
) -> Path:
    """Export only the selected edition to WIM or ESD and replace the working image."""
    target_ext = ".esd" if compress_esd else ".wim"
    compress_mode = "recovery" if compress_esd else "max"
    temp_out = image_path.with_name(f"install.hmz-export{target_ext}")
    temp_out.unlink(missing_ok=True)
    if on_output:
        on_output(
            f"[ISO] Sürüm dışa aktarılıyor ({'ESD sıkıştırma' if compress_esd else 'WIM'}): "
            f"[{edition_index}] {edition_name}"
        )
    res = run_command(
        [
            "dism",
            "/English",
            "/Export-Image",
            f"/SourceImageFile:{image_path}",
            f"/SourceIndex:{edition_index}",
            f"/DestinationImageFile:{temp_out}",
            f"/DestinationName:{edition_name}",
            f"/Compress:{compress_mode}",
            "/CheckIntegrity",
        ],
        on_output=on_output,
    )
    if res.returncode != 0:
        temp_out.unlink(missing_ok=True)
        raise RuntimeError(f"İmaj dışa aktarılamadı:\n{res.stdout}")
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
        )
        if mount.returncode != 0:
            raise RuntimeError(f"Windows imajı özelleştirme için bağlanamadı:\n{mount.stdout}")
        committed = False
        try:
            if has_drivers:
                inject_drivers(str(mount_dir), driver_dir, on_output=on_output)
            for pkg in updates:
                if not pkg.is_file() or pkg.suffix.lower() not in {".cab", ".msu"}:
                    raise ValueError(f"Geçersiz güncelleme paketi: {pkg}")
                if on_output:
                    on_output(f"[ISO] Güncelleme ekleniyor: {pkg.name}")
                pkg_res = run_command(
                    ["dism", "/English", f"/Image:{mount_dir}", "/Add-Package", f"/PackagePath:{pkg}", "/PreventPending"],
                    on_output=on_output,
                )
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


def customize_iso(source_iso: str | Path, work_dir: str | Path, output_iso: str | Path,
                  edition_index: int, package_names: list[str], *, unattend=None,
                  driver_dir: str | Path | None = None,
                  update_packages: list[str | Path] | None = None,
                  registry_tweaks: dict[str, bool] | None = None,
                  keep_only_selected_edition: bool = False,
                  compress_esd: bool = False,
                  cancel_event: threading.Event | None = None,
                  on_output: Callable[[str], None] | None = None) -> Path:
    """Extract a clean source ISO copy, apply selected package changes, and rebuild it."""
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
    extract_iso(source, work, on_output=on_output)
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
        image = remove_appx_from_image(image, edition_index, package_names, on_output=on_output)
    if cancel_event and cancel_event.is_set():
        raise RuntimeError("İşlem kullanıcı tarafından iptal edildi.")

    image = _apply_wim_offline_changes(
        image,
        edition_index,
        driver_dir=driver_dir,
        update_packages=update_packages,
        registry_tweaks=registry_tweaks,
        on_output=on_output,
    )

    if keep_only_selected_edition or compress_esd:
        if compress_esd and not keep_only_selected_edition and len(editions) > 1:
            if on_output:
                on_output("[ISO] ESD sıkıştırma seçili sürüm için uygulanıyor...")
        _export_single_edition(
            image,
            edition_index,
            selected_ed.name,
            compress_esd=compress_esd,
            on_output=on_output,
        )

    if unattend is not None:
        path = save_unattend_xml(unattend, work / "autounattend.xml")
        if on_output:
            on_output(f"[ISO] Katılımsız kurulum yanıtı eklendi: {path.name}")
    return rebuild_bootable_iso(work, output, on_output=on_output)


def extract_iso(
    iso_path: str | Path,
    dest_dir: str | Path,
    *,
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
        res = run_command(
            [
                "robocopy",
                str(drive_root),
                str(dest),
                "/E",
                "/R:1",
                "/W:1",
                "/NP",
                "/NFL",
                "/NDL",
            ],
            on_output=on_output,
        )
        if res.returncode >= 8:
            raise RuntimeError(f"Robocopy hatası (kod {res.returncode}):\n{res.stdout}")
    finally:
        dismount_iso(iso_path)
    if on_output:
        on_output("[ISO] Çıkarma tamamlandı.")
    return dest


def find_iso_builder() -> tuple[str, Path] | None:
    """Find `oscdimg.exe` (Windows ADK) or `xorriso` on the system."""
    adk_candidates = [
        Path(r"C:\Program Files (x86)\Windows Kits\10\Assessment and Deployment Kit\Deployment Tools\amd64\Oscdimg\oscdimg.exe"),
        Path(r"C:\Program Files (x86)\Windows Kits\11\Assessment and Deployment Kit\Deployment Tools\amd64\Oscdimg\oscdimg.exe"),
    ]
    for p in adk_candidates:
        if p.exists():
            return ("oscdimg", p)

    for tool in ("oscdimg", "oscdimg.exe", "xorriso", "mkisofs"):
        found = shutil.which(tool)
        if found:
            kind = "oscdimg" if "oscdimg" in tool else "xorriso"
            return (kind, Path(found))
    return None


def rebuild_bootable_iso(
    source_dir: str | Path,
    output_iso: str | Path,
    *,
    label: str = "HMZ_WIN",
    on_output: Callable[[str], None] | None = None,
) -> Path:
    """Create a dual BIOS+UEFI bootable Windows ISO from `source_dir`."""
    src = Path(source_dir).resolve()
    out = Path(output_iso).resolve()
    out.parent.mkdir(parents=True, exist_ok=True)

    etfsboot = src / "boot" / "etfsboot.com"
    efisys = src / "efi" / "microsoft" / "boot" / "efisys.bin"
    if not efisys.exists():
        raise FileNotFoundError(f"UEFI boot dosyası bulunamadı: {efisys}")

    builder = find_iso_builder()
    if builder is None:
        raise FileNotFoundError(
            "Bootable ISO oluşturmak için `oscdimg.exe` (Windows ADK) veya `xorriso` gerekli."
        )

    kind, tool_path = builder
    if kind == "oscdimg":
        bootdata = (
            f"-bootdata:2#p0,e,b{etfsboot}#pEF,e,b{efisys}"
            if etfsboot.exists()
            else f"-bootdata:1#pEF,e,b{efisys}"
        )
        cmd = [
            str(tool_path),
            "-m",
            "-o",
            "-u2",
            "-udfver102",
            f"-l{label}",
            bootdata,
            str(src),
            str(out),
        ]
    else:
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

    if on_output:
        on_output(f"[ISO] Bootable ISO oluşturuluyor ({kind}): {out}")
    res = run_command(cmd, on_output=on_output)
    if res.returncode != 0:
        raise RuntimeError(f"ISO oluşturma başarısız:\n{res.stdout}")
    if on_output:
        on_output(f"[ISO] Hazır: {out}")
    return out
