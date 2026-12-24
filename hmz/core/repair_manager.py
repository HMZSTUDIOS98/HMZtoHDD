"""Health scanning and DISM/SFC repair for online and offline Windows targets."""

from __future__ import annotations

import contextlib
import platform
import re
import tempfile
import winreg
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Iterator

from hmz.core.catalog import OfflineWindowsInfo, inspect_offline_windows
from hmz.core.iso_manager import dismount_iso, find_install_image, mount_iso
from hmz.core.runner import run_command


@dataclass(frozen=True)
class RepairImage:
    index: int
    name: str
    architecture: str
    version: str
    edition: str
    source_path: str
    source_kind: str

    @property
    def label(self) -> str:
        fields = [f"[{self.index}] {self.name}"]
        if self.version:
            fields.append(f"build {self.version}")
        if self.architecture:
            fields.append(self.architecture)
        if self.edition:
            fields.append(self.edition)
        return " • ".join(fields)


class RepairSourceRequired(RuntimeError):
    """DISM could not find healthy replacement files without a supplied source."""


def _machine_architecture(value: str) -> str:
    normalized = value.strip().casefold()
    if normalized in {"amd64", "x64", "64-bit", "9"}:
        return "x64"
    if normalized in {"x86", "i386", "32-bit", "0"}:
        return "x86"
    if normalized in {"arm64", "aarch64", "12"}:
        return "ARM64"
    return value


def _registry_current_version(root) -> dict[str, str]:
    path = r"SOFTWARE\Microsoft\Windows NT\CurrentVersion"
    values: dict[str, str] = {}
    with winreg.OpenKey(root, path) as key:
        for name in ("ProductName", "DisplayVersion", "CurrentBuildNumber", "CurrentBuild", "UBR", "EditionID"):
            try:
                value, _ = winreg.QueryValueEx(key, name)
            except FileNotFoundError:
                continue
            values[name.casefold()] = str(value)
    return values


def inspect_running_windows() -> OfflineWindowsInfo:
    values = _registry_current_version(winreg.HKEY_LOCAL_MACHINE)
    build = values.get("currentbuildnumber") or values.get("currentbuild", "")
    product = values.get("productname", "")
    if not product or not build:
        raise RuntimeError("Çalışan Windows sürüm bilgileri kayıt defterinden okunamadı.")
    return OfflineWindowsInfo(
        drive="online",
        product_name=product,
        display_version=values.get("displayversion", ""),
        build=build,
        edition=values.get("editionid", ""),
        architecture=_machine_architecture(platform.machine()),
        installed_kbs=frozenset(),
    )


def _target(windows_drive: str | None) -> OfflineWindowsInfo:
    return inspect_running_windows() if not windows_drive else inspect_offline_windows(windows_drive)


def scan_repair_target(
    windows_drive: str | None = None,
    *,
    on_output: Callable[[str], None] | None = None,
) -> tuple[OfflineWindowsInfo, str]:
    """Identify a target Windows and run its DISM component-store health scan."""
    info = _target(windows_drive)
    online = info.drive == "online"
    image_arg = "/Online" if online else f"/Image:{info.drive}\\"
    if on_output:
        on_output(
            f"[Onarım] Hedef: {info.product_name} {info.display_version} Build {info.build} "
            f"/ {info.edition} / {info.architecture} ({'çalışan Windows' if online else info.drive})"
        )
        on_output("[Onarım] DISM bileşen deposu taranıyor; birkaç dakika sürebilir...")
    result = run_command(
        ["dism", "/English", image_arg, "/Cleanup-Image", "/ScanHealth"],
        on_output=on_output,
    )
    if result.returncode:
        raise RuntimeError(f"DISM sağlık taraması başarısız oldu:\n{result.stdout}")
    return info, result.stdout


def _parse_wim_image(path: Path, index: int, *, on_output=None) -> RepairImage:
    result = run_command(
        ["dism", "/English", "/Get-WimInfo", f"/WimFile:{path}", f"/Index:{index}"],
        on_output=on_output,
    )
    if result.returncode:
        raise RuntimeError(f"Onarım kaynağı okunamadı ({path.name}, indeks {index}):\n{result.stdout}")
    fields: dict[str, str] = {}
    for line in result.stdout.splitlines():
        match = re.match(r"^\s*(Name|Architecture|Version|Edition)\s*:\s*(.*?)\s*$", line, re.IGNORECASE)
        if match:
            fields[match.group(1).casefold()] = match.group(2)
    name = fields.get("name", "")
    if not name:
        raise RuntimeError(f"Onarım kaynağının {index}. sürüm adı okunamadı.")
    return RepairImage(
        index=index,
        name=name,
        architecture=_machine_architecture(fields.get("architecture", "")),
        version=fields.get("version", ""),
        edition=fields.get("edition", ""),
        source_path=str(path),
        source_kind=path.suffix.casefold().lstrip("."),
    )


def inspect_repair_source(
    source_path: str | Path,
    *,
    on_output: Callable[[str], None] | None = None,
) -> list[RepairImage]:
    """List repair images in a WIM/ESD or Windows ISO without modifying the source."""
    source = Path(source_path).resolve()
    if not source.is_file() or source.suffix.casefold() not in {".iso", ".wim", ".esd"}:
        raise ValueError("Onarım kaynağı Windows ISO, WIM veya ESD dosyası olmalıdır.")
    mounted = False
    image_path = source
    try:
        if source.suffix.casefold() == ".iso":
            root = mount_iso(source)
            mounted = True
            image_path = find_install_image(root)
            if image_path is None:
                raise FileNotFoundError("ISO içinde sources\\install.wim veya install.esd bulunamadı.")
        info_result = run_command(["dism", "/English", "/Get-WimInfo", f"/WimFile:{image_path}"], on_output=on_output)
        if info_result.returncode:
            raise RuntimeError(f"WIM/ESD içindeki Windows sürümleri okunamadı:\n{info_result.stdout}")
        editions: list[RepairImage] = []
        for line in info_result.stdout.splitlines():
            match = re.match(r"^\s*(?:Index|Dizin)\s*:\s*(\d+)\s*$", line, re.IGNORECASE)
            if match:
                editions.append(_parse_wim_image(image_path, int(match.group(1)), on_output=on_output))
        if not editions:
            raise RuntimeError("Onarım kaynağında Windows sürümü bulunamadı.")
        return editions
    finally:
        if mounted:
            dismount_iso(source)


def _family_from_name(name: str, build: str) -> str:
    if "windows 11" in name.casefold() or (build.isdigit() and int(build) >= 22000):
        return "Windows 11"
    if "windows 10" in name.casefold() or (build.isdigit() and int(build) >= 10240):
        return "Windows 10"
    return name.split(" ", 2)[0] if name else ""


def _release_from_build(build: str) -> str:
    return {
        "26200": "25H2", "26100": "24H2", "22631": "23H2", "22621": "22H2",
        "22000": "21H2", "19045": "22H2", "19044": "21H2", "19043": "21H1",
        "19042": "20H2", "19041": "2004",
    }.get(build, "")


def _edition_key(value: str) -> str:
    normalized = re.sub(r"[^a-z0-9]", "", value.casefold())
    for canonical, aliases in {
        "professional": ("professional", "pro"),
        "core": ("core", "home"),
        "enterprise": ("enterprise",),
        "education": ("education",),
    }.items():
        if any(alias in normalized for alias in aliases):
            return canonical
    return normalized


def validate_repair_source(target: OfflineWindowsInfo, image: RepairImage) -> None:
    target_family = _family_from_name(target.product_name, target.build)
    source_build = image.version.split(".")[2] if len(image.version.split(".")) >= 3 else ""
    source_family = _family_from_name(image.name, source_build)
    if image.architecture and _machine_architecture(image.architecture) != _machine_architecture(target.architecture):
        raise ValueError(f"Onarım kaynağı mimarisi uyuşmuyor: {image.architecture} / hedef {target.architecture}.")
    if target_family and source_family and target_family != source_family:
        raise ValueError(f"Windows sürüm ailesi uyuşmuyor: kaynak {source_family}, hedef {target_family}.")
    target_release = target.display_version.strip().casefold()
    source_release = _release_from_build(source_build).casefold()
    if target_release and source_release and target_release != source_release:
        raise ValueError(f"Windows sürümü uyuşmuyor: kaynak {source_release}, hedef {target.display_version}.")
    if target.build and source_build and not (target_release and source_release) and target.build != source_build:
        raise ValueError(f"Windows build'i uyuşmuyor: kaynak {source_build}, hedef {target.build}.")
    target_edition = _edition_key(target.edition or target.product_name)
    source_edition = _edition_key(image.edition or image.name)
    if target_edition and source_edition and target_edition != source_edition:
        raise ValueError(f"Windows sürümü uyuşmuyor: kaynak {image.name}, hedef {target.product_name} ({target.edition}).")
    if not image.architecture:
        raise ValueError("Onarım kaynağının mimarisi belirlenemedi; güvenlik için kaynak kullanılmadı.")


@contextlib.contextmanager
def _prepared_source(
    source_path: str | Path,
    image: RepairImage,
    *,
    on_output: Callable[[str], None] | None = None,
) -> Iterator[tuple[Path, str, int]]:
    source = Path(source_path).resolve()
    mounted = False
    temp_context = tempfile.TemporaryDirectory(prefix="hmz-repair-source-")
    temp = Path(temp_context.name)
    try:
        image_path = source
        if source.suffix.casefold() == ".iso":
            root = mount_iso(source)
            mounted = True
            image_path = find_install_image(root)
            if image_path is None:
                raise FileNotFoundError("ISO içinde install.wim veya install.esd bulunamadı.")
        if image_path.suffix.casefold() == ".esd":
            exported = temp / "repair-source.wim"
            if on_output:
                on_output(f"[Onarım] Seçili ESD sürümü onarım WIM'ine aktarılıyor: [{image.index}] {image.name}")
            result = run_command([
                "dism", "/English", "/Export-Image", f"/SourceImageFile:{image_path}",
                f"/SourceIndex:{image.index}", f"/DestinationImageFile:{exported}",
                f"/DestinationName:{image.name}", "/Compress:max", "/CheckIntegrity",
            ], on_output=on_output)
            if result.returncode:
                raise RuntimeError(f"Onarım için ESD sürümü WIM'e aktarılamadı:\n{result.stdout}")
            yield exported, "WIM", 1
        else:
            yield image_path, "WIM", image.index
    finally:
        if mounted:
            dismount_iso(source)
        temp_context.cleanup()


def repair_windows(
    windows_drive: str | None = None,
    *,
    source_path: str | Path | None = None,
    source_index: int | None = None,
    on_output: Callable[[str], None] | None = None,
) -> None:
    """Run DISM RestoreHealth followed by SFC on the selected Windows target."""
    info = _target(windows_drive)
    online = info.drive == "online"
    image_arg = "/Online" if online else f"/Image:{info.drive}\\"
    source_image = next((img for img in inspect_repair_source(source_path, on_output=on_output)
                         if img.index == source_index), None) if source_path else None
    if source_path and source_image is None:
        raise ValueError("Onarım kaynağında seçilen Windows indeksi bulunamadı; kaynağı yeniden tarayın.")
    if source_image:
        validate_repair_source(info, source_image)
        with _prepared_source(source_path, source_image, on_output=on_output) as (prepared, source_kind, prepared_index):
            repair_source = f"/Source:{source_kind}:{prepared}:{prepared_index}" if source_kind == "WIM" else f"/Source:{prepared}"
            args = ["dism", "/English", image_arg, "/Cleanup-Image", "/RestoreHealth", repair_source]
            if online:
                args.append("/LimitAccess")
            if on_output:
                on_output("[Onarım] DISM, seçilen sürüm/mimariyle uyumlu kaynak kullanılarak onarılıyor.")
            result = run_command(args, on_output=on_output)
            if result.returncode:
                raise RuntimeError(f"DISM onarımı başarısız oldu:\n{result.stdout}")
            _run_sfc(info, on_output=on_output)
    else:
        if on_output:
            on_output("[Onarım] DISM onarımı Windows'un yapılandırılmış onarım kaynağını kullanacak.")
        result = run_command(
            ["dism", "/English", image_arg, "/Cleanup-Image", "/RestoreHealth"],
            on_output=on_output,
        )
        if result.returncode:
            output = result.stdout
            if any(code in output.casefold() for code in ("0x800f081f", "0x800f0906", "source files could not be found")):
                raise RepairSourceRequired("SOURCE_REQUIRED: DISM onarım dosyalarını bulamadı. Aynı Windows sürümüne uygun ISO/WIM/ESD seçip yeniden deneyin.\n" + output)
            raise RuntimeError(f"DISM onarımı başarısız oldu:\n{output}")
        _run_sfc(info, on_output=on_output)


def _run_sfc(info: OfflineWindowsInfo, *, on_output: Callable[[str], None] | None = None) -> None:
    online = info.drive == "online"
    args = ["sfc", "/scannow"]
    if not online:
        root = f"{info.drive}\\"
        args.extend([f"/offbootdir:{root}", f"/offwindir:{root}Windows"])
    if on_output:
        on_output("[Onarım] DISM tamamlandı; şimdi Sistem Dosyası Denetleyicisi (SFC) çalışıyor.")
    result = run_command(args, on_output=on_output)
    if result.returncode:
        raise RuntimeError(f"DISM onarımı tamamlandı ancak SFC başarısız oldu:\n{result.stdout}")


def repair_boot_bcd(
    windows_drive: str,
    *,
    efi_drive: str | None = None,
    firmware: str = "UEFI",
    on_output: Callable[[str], None] | None = None,
) -> None:
    """Repair Windows boot files (BCD) on a target offline Windows installation via BCDBoot."""
    win_d = windows_drive.strip().rstrip("\\/").rstrip(":").upper()
    if len(win_d) != 1 or not win_d.isalpha():
        raise ValueError("Geçerli bir Windows sürücü harfi girin (ör. W).")
    win_dir = Path(f"{win_d}:\\Windows")
    if not (win_dir / "System32" / "config" / "SOFTWARE").is_file():
        raise FileNotFoundError(f"{win_d}:\\ üzerinde geçerli bir Windows kurulumu bulunamadı.")

    fw = firmware.upper().strip()
    if fw not in {"UEFI", "BIOS", "ALL"}:
        raise ValueError("Firmware modu UEFI, BIOS veya ALL olmalıdır.")

    cmd = ["bcdboot", str(win_dir)]
    if efi_drive and efi_drive.strip():
        efi_d = efi_drive.strip().rstrip("\\/").rstrip(":").upper()
        if len(efi_d) != 1 or not efi_d.isalpha():
            raise ValueError("Geçerli bir EFI/Boot sürücü harfi girin (ör. S).")
        cmd.extend(["/s", f"{efi_d}:"])
    cmd.extend(["/f", fw])

    if on_output:
        on_output(f"[BCD] Önyükleme dosyaları yazılıyor: {' '.join(cmd)}")
    res = run_command(cmd, on_output=on_output)
    if res.returncode != 0:
        raise RuntimeError(f"BCDBoot başarısız oldu (kod {res.returncode}):\n{res.stdout}")
    if on_output:
        on_output("[BCD] Önyükleme (BCD) onarımı başarıyla tamamlandı.")
