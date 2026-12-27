"""Online (/Online) & Offline (/Image) Windows editor: drivers, Appx, updates, features, and registry tweaks."""

from __future__ import annotations

import json
import os
import re
import tempfile
import threading
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from hmz.core.runner import run_command, run_powershell


@dataclass
class AppxPackageInfo:
    """Represents a provisioned Appx package in an online or offline Windows image."""

    display_name: str
    package_name: str
    version: str
    recommend_remove: bool = False
    recommendation_reason: str = "Paket tanınmadı; güvenlik için korunuyor."
    comprehensive_candidate: bool = False


@dataclass(frozen=True)
class OnlineUpdateItem:
    """Represents an available update discovered by Windows Update Agent (WUA)."""

    update_id: str
    title: str
    kb_articles: tuple[str, ...]
    size_bytes: int
    is_mandatory: bool = False
    reboot_may_be_required: bool = False


@dataclass(frozen=True)
class WindowsFeatureInfo:
    """Represents an optional Windows feature from DISM /Get-Features."""

    name: str
    state: str


_KEEP_PACKAGE_MARKERS = (
    "framework", "vclibs", "net.native", "ui.xaml", "windowsstore", "storepurchaseapp",
    "appinstaller", "desktopappexperience", "shellexperience", "client.cbs",
    "aad.brokerplugin", "sechealthui", "windowsdefender", "startmenuexperiencehost",
)
_OPTIONAL_APP_MARKERS = (
    "microsoft.bingnews", "microsoft.bingweather", "microsoft.gethelp", "microsoft.getstarted",
    "microsoft.microsoftsolitairecollection", "microsoft.windowsmaps", "microsoft.people",
    "microsoft.zunemusic", "microsoft.zunevideo", "microsoft.yourphone", "microsoft.xboxapp",
    "microsoft.xboxgamingoverlay", "microsoft.549981c3f5f10", "microsoft.windowsfeedbackhub",
    "microsoft.todos", "microsoft.office.onenote",
)
_COMPREHENSIVE_APP_MARKERS = (
    "microsoft.3dbuilder", "microsoft.microsoft3dviewer", "microsoft.mixedreality.portal",
    "microsoft.skypeapp", "microsoft.windowsalarms", "microsoft.windowssoundrecorder",
    "microsoft.windowscommunicationsapps", "microsoft.clipchamp", "microsoft.windowscamera",
)


def classify_appx_package(package: AppxPackageInfo) -> AppxPackageInfo:
    """Only recommend removal for known optional consumer apps."""
    identity = f"{package.package_name} {package.display_name}".casefold()
    if any(marker in identity for marker in _KEEP_PACKAGE_MARKERS):
        return AppxPackageInfo(
            package.display_name, package.package_name, package.version, False,
            "Windows bileşeni veya çalışma zamanı bağımlılığı olarak korundu.", False,
        )
    if any(marker in identity for marker in _OPTIONAL_APP_MARKERS):
        return AppxPackageInfo(
            package.display_name, package.package_name, package.version, True,
            "Güvenli temizlik profili: tanınan isteğe bağlı tüketici uygulaması.", False,
        )
    if any(marker in identity for marker in _COMPREHENSIVE_APP_MARKERS):
        return AppxPackageInfo(
            package.display_name, package.package_name, package.version, False,
            "Kapsamlı profilde seçilebilir isteğe bağlı uygulama; kullanıyorsanız koruyun.", True,
        )
    return AppxPackageInfo(
        package.display_name, package.package_name, package.version, False,
        "Paket tanınmadı; güvenlik için korunuyor.", False,
    )


def _is_removable_package(pkg: AppxPackageInfo, *, allow_comprehensive: bool) -> bool:
    return pkg.recommend_remove or (allow_comprehensive and pkg.comprehensive_candidate)


def _unique_hive_mount(root: str, tag: str) -> str:
    return f"{root}\\HMZ_REG_{tag}_{os.getpid()}_{uuid.uuid4().hex[:8]}"


def _system_drive() -> str:
    return os.environ.get("SystemDrive", "C:").upper().rstrip("\\/")


def is_online_target(windows_drive: str | None) -> bool:
    """Return True if `windows_drive` refers to the currently running Windows OS."""
    if windows_drive is None:
        return True
    raw = windows_drive.strip()
    if not raw or raw.casefold() in {"online", "/online"}:
        return True
    if re.fullmatch(r"[A-Za-z]:?[\\/]*", raw):
        drive = raw[0].upper() + ":"
        return drive == _system_drive()
    return False


def _image_argument(windows_drive: str) -> str:
    """Normalize a drive letter ('W', 'W:', 'W:\\') or mounted WIM folder path for DISM /Image."""
    raw = windows_drive.strip()
    if re.fullmatch(r"[A-Za-z]:?[\\/]*", raw):
        return raw[0].upper() + ":\\"
    return str(Path(raw).resolve())


def _dism_target_arg(windows_drive: str | None) -> tuple[bool, str]:
    """Return `(is_online, dism_arg)` where `dism_arg` is `/Online` or `/Image:<path>`."""
    if is_online_target(windows_drive):
        return True, "/Online"
    assert windows_drive is not None
    return False, f"/Image:{_image_argument(windows_drive)}"


def _validated_offline_windows_drive(windows_drive: str) -> str:
    """Validate an offline Windows drive letter and return `'X:'` (with single trailing colon)."""
    raw = windows_drive.strip().rstrip("\\/")
    if re.fullmatch(r"[A-Za-z]", raw):
        drive = raw.upper() + ":"
    elif len(raw) >= 2 and raw[1] == ":" and raw[0].isalpha():
        drive = raw[:2].upper()
    else:
        raise ValueError("Çevrimdışı Windows için sürücü harfi girin (ör. W:\\).")
    root = Path(f"{drive}\\")
    if not (root / "Windows" / "System32" / "config" / "SOFTWARE").is_file():
        raise FileNotFoundError(f"{drive}\\ üzerinde geçerli Windows bulunamadı.")
    if _system_drive() == drive:
        raise ValueError("Çalışan Windows çevrimdışı hedef olamaz. İkincil Windows sürücüsü seçin.")
    return drive


def scan_running_windows_updates(
    *,
    on_output: Callable[[str], None] | None = None,
    cancel_event: threading.Event | None = None,
) -> list[OnlineUpdateItem]:
    """Scan available software updates on the running Windows via Windows Update Agent (WUA)."""
    script = r'''
$ErrorActionPreference = 'Stop'
$session = New-Object -ComObject Microsoft.Update.Session
$searcher = $session.CreateUpdateSearcher()
$found = $searcher.Search("IsInstalled=0 and IsHidden=0 and Type='Software'")
$items = @()
foreach ($u in $found.Updates) {
    $kbs = @()
    foreach ($kb in $u.KBArticleIDs) { $kbs += ('KB' + $kb) }
    $items += [PSCustomObject]@{
        update_id = [string]$u.Identity.UpdateID
        title = [string]$u.Title
        kb_articles = @($kbs)
        size_bytes = [int64]$u.MaxDownloadSize
        is_mandatory = [bool]$u.IsMandatory
        reboot_may_be_required = [bool]$u.InstallationBehavior.RebootBehavior
    }
}
@($items) | ConvertTo-Json -Depth 4
'''
    if on_output:
        on_output("[WU] Çalışan Windows için Windows Update taraması başlatılıyor...")
    res = run_powershell(script, cancel_event=cancel_event)
    if res.cancelled:
        raise RuntimeError("Windows Update taraması iptal edildi.")
    if res.returncode != 0:
        raise RuntimeError(
            "Windows Update taraması başarısız oldu (Windows Update hizmetinin açık ve internet bağlantısının aktif olduğundan emin olun):\n"
            + res.stdout
        )
    raw = res.stdout.strip()
    if not raw:
        return []
    data = json.loads(raw)
    if isinstance(data, dict):
        data = [data]
    updates = [
        OnlineUpdateItem(
            update_id=str(item.get("update_id", "")),
            title=str(item.get("title", "")),
            kb_articles=tuple(str(k) for k in (item.get("kb_articles") or [])),
            size_bytes=int(item.get("size_bytes", 0) or 0),
            is_mandatory=bool(item.get("is_mandatory", False)),
            reboot_may_be_required=bool(item.get("reboot_may_be_required", False)),
        )
        for item in data
        if item.get("update_id")
    ]
    if on_output:
        on_output(f"[WU] {len(updates)} uygulanabilir güncelleme bulundu.")
    return updates


def install_running_windows_updates(
    update_ids: list[str] | None = None,
    *,
    on_output: Callable[[str], None] | None = None,
    cancel_event: threading.Event | None = None,
) -> bool:
    """Download and install selected (or all) software updates on the running Windows. Returns reboot_required."""
    ids_json = json.dumps(update_ids or [])
    script = r'''
$ErrorActionPreference = 'Stop'
$wanted = @()
if ($env:HMZ_WU_IDS) {
    $parsed = $env:HMZ_WU_IDS | ConvertFrom-Json
    if ($parsed) { $wanted = @($parsed) }
}
Write-Output '[WU] Güncellemeler hazırlanıyor...'
$session = New-Object -ComObject Microsoft.Update.Session
$searcher = $session.CreateUpdateSearcher()
$found = $searcher.Search("IsInstalled=0 and IsHidden=0 and Type='Software'")
$updates = New-Object -ComObject Microsoft.Update.UpdateColl
foreach ($update in $found.Updates) {
    if ($wanted.Count -gt 0 -and ($wanted -notcontains [string]$update.Identity.UpdateID)) { continue }
    if (-not $update.EulaAccepted) { $update.AcceptEula() }
    [void]$updates.Add($update)
    Write-Output ('[WU] Seçildi: ' + $update.Title)
}
if ($updates.Count -eq 0) {
    Write-Output '[WU] Kurulacak uygun güncelleme bulunamadı.'
    Write-Output 'HMZ_REBOOT_REQUIRED=False'
    exit 0
}
Write-Output ('[WU] ' + $updates.Count + ' güncelleme indiriliyor...')
$downloader = $session.CreateUpdateDownloader()
$downloader.Updates = $updates
$download = $downloader.Download()
if ($download.ResultCode -notin 2,3) { throw ('İndirme başarısız. Windows Update kodu: ' + $download.ResultCode) }
for ($i = 0; $i -lt $updates.Count; $i++) {
    if (-not $updates.Item($i).IsDownloaded) { throw ('İndirilemedi: ' + $updates.Item($i).Title) }
}
Write-Output '[WU] İndirme bitti; güncellemeler kuruluyor...'
$installer = $session.CreateUpdateInstaller()
$installer.Updates = $updates
$installer.AllowSourcePrompts = $false
$result = $installer.Install()
for ($i = 0; $i -lt $updates.Count; $i++) {
    $itemResult = $result.GetUpdateResult($i)
    Write-Output ('[WU] Sonuç ' + $itemResult.ResultCode + ': ' + $updates.Item($i).Title)
    if ($itemResult.ResultCode -notin 2,3) {
        throw ('Güncelleme kurulamadı: ' + $updates.Item($i).Title + ' (WUA kodu ' + $itemResult.ResultCode + ')')
    }
}
if ($result.ResultCode -notin 2,3) { throw ('Kurulum başarısız. Windows Update kodu: ' + $result.ResultCode) }
Write-Output ('HMZ_REBOOT_REQUIRED=' + $result.RebootRequired)
'''
    result = run_powershell(
        script,
        on_output=on_output,
        cancel_event=cancel_event,
        env={"HMZ_WU_IDS": ids_json},
    )
    if result.cancelled:
        raise RuntimeError("Windows Update kurulumu iptal edildi.")
    if result.returncode != 0:
        raise RuntimeError(f"Çalışan Windows güncellenemedi:\n{result.stdout}")
    return "HMZ_REBOOT_REQUIRED=True" in result.stdout


def update_running_windows_online(*, on_output: Callable[[str], None] | None = None) -> None:
    """Download and install all available software updates on the currently running Windows."""
    install_running_windows_updates(None, on_output=on_output)


def add_offline_windows_update(
    windows_drive: str | None,
    package_path: str | Path,
    *,
    on_output: Callable[[str], None] | None = None,
    cancel_event: threading.Event | None = None,
) -> None:
    """Apply a `.msu` or `.cab` update to either the running Windows (/Online) or an offline Windows drive."""
    package = Path(package_path).resolve()
    if not package.is_file() or package.suffix.lower() not in {".cab", ".msu"}:
        raise ValueError("Güncelleme paketi .msu veya .cab olmalıdır.")

    if is_online_target(windows_drive):
        if package.suffix.lower() == ".msu":
            if on_output:
                on_output(f"[Update-Online] MSU paketi wusa.exe ile kuruluyor: {package.name}")
            res = run_command(
                ["wusa.exe", str(package), "/quiet", "/norestart"],
                on_output=on_output,
                cancel_event=cancel_event,
            )
            if res.cancelled:
                raise RuntimeError("Güncelleme kurulumu iptal edildi.")
            # 0=OK, 3010=Reboot Required, 2359302 (0x240006)=Already installed
            if res.returncode not in (0, 3010, 2359302):
                raise RuntimeError(
                    f"MSU paketi çalışan Windows'a kurulamadı (wusa kodu {res.returncode}):\n{res.stdout}"
                )
            if on_output and res.returncode == 2359302:
                on_output(f"[Update-Online] Paket zaten kurulu: {package.name}")
            elif on_output and res.returncode == 3010:
                on_output("[Update-Online] Güncelleme kuruldu; yeniden başlatma gerekiyor.")
            return
        if on_output:
            on_output(f"[Update-Online] CAB paketi DISM /Online ile kuruluyor: {package.name}")
        res = run_command(
            ["dism", "/English", "/Online", "/Add-Package", f"/PackagePath:{package}", "/NoRestart"],
            on_output=on_output,
            cancel_event=cancel_event,
        )
        if res.cancelled:
            raise RuntimeError("Güncelleme kurulumu iptal edildi.")
        if res.returncode not in (0, 3010):
            raise RuntimeError(f"CAB paketi çalışan Windows'a eklenemedi:\n{res.stdout}")
        return

    assert windows_drive is not None
    drive = _validated_offline_windows_drive(windows_drive)
    res = run_command(
        ["dism", "/English", f"/Image:{drive}\\", "/Add-Package", f"/PackagePath:{package}", "/PreventPending"],
        on_output=on_output,
        cancel_event=cancel_event,
    )
    if res.cancelled:
        raise RuntimeError("Güncelleme işlemi iptal edildi.")
    if res.returncode not in (0, 3010):
        raise RuntimeError(f"Güncelleme eklenemedi:\n{res.stdout}")


def add_offline_provisioned_appx(
    windows_drive: str | None,
    package_path: str | Path,
    *,
    dependency_paths: list[str | Path] | None = None,
    license_path: str | Path | None = None,
    skip_license: bool = False,
    on_output: Callable[[str], None] | None = None,
) -> None:
    online, target_arg = _dism_target_arg(windows_drive)
    if not online:
        assert windows_drive is not None
        drive = _validated_offline_windows_drive(windows_drive)
        target_arg = f"/Image:{drive}\\"

    package = Path(package_path).resolve()
    if not package.is_file() or package.suffix.lower() not in {".appx", ".appxbundle"}:
        raise ValueError("Uygulama paketi .appx veya .appxbundle olmalıdır.")
    dependencies = [Path(p).resolve() for p in (dependency_paths or [])]
    if any(not p.is_file() or p.suffix.lower() != ".appx" for p in dependencies):
        raise ValueError("Bağımlılıklar geçerli .appx dosyaları olmalıdır.")
    license_file = Path(license_path).resolve() if license_path else None
    if license_file and (not license_file.is_file() or license_file.suffix.lower() != ".xml"):
        raise ValueError("Lisans dosyası .xml olmalıdır.")
    if bool(license_file) == bool(skip_license):
        raise ValueError("Lisans XML'i seçin veya lisanssız kurumsal paket için lisansı atlayın.")
    args = ["dism", "/English", target_arg, "/Add-ProvisionedAppxPackage", f"/PackagePath:{package}"]
    args.extend(f"/DependencyPackagePath:{p}" for p in dependencies)
    args.append(f"/LicensePath:{license_file}" if license_file else "/SkipLicense")
    result = run_command(args, on_output=on_output)
    if result.returncode:
        raise RuntimeError(f"Appx uygulaması eklenemedi:\n{result.stdout}")


def inject_drivers(
    windows_drive: str | None,
    driver_folder: str | Path,
    *,
    recurse: bool = True,
    force_unsigned: bool = False,
    tolerant: bool = True,
    on_output: Callable[[str], None] | None = None,
    cancel_event: threading.Event | None = None,
) -> tuple[int, int]:
    """Inject `.inf` drivers into the running Windows (`pnputil`) or an offline Windows/WIM (`DISM`).

    Returns `(succeeded_count, failed_count)`.
    When `tolerant=True`, a single incompatible `.inf` will be skipped with a warning rather than failing the whole batch.
    """
    drv_path = Path(driver_folder).resolve()
    if not drv_path.exists():
        raise FileNotFoundError(f"Sürücü klasörü bulunamadı: {drv_path}")

    inf_files = sorted(drv_path.rglob("*.inf") if recurse else drv_path.glob("*.inf"))
    if not inf_files:
        raise FileNotFoundError(f"Belirtilen klasörde hiç `.inf` sürücü dosyası bulunamadı: {drv_path}")

    if is_online_target(windows_drive):
        pattern = str(drv_path / "*.inf")
        cmd = ["pnputil", "/add-driver", pattern]
        if recurse:
            cmd.append("/subdirs")
        cmd.append("/install")
        if on_output:
            on_output(f"[Driver-Online] {len(inf_files)} .inf dosyası çalışan Windows'a yükleniyor (pnputil)...")
        res = run_command(cmd, on_output=on_output, cancel_event=cancel_event)
        if res.cancelled:
            raise RuntimeError("Sürücü kurulumu iptal edildi.")
        # pnputil: 0=ok, 259=no more items / already up-to-date, 3010=reboot required
        if res.returncode in (0, 259, 3010):
            return len(inf_files), 0
        if not tolerant:
            raise RuntimeError(f"Çalışan Windows'a sürücü eklenemedi (pnputil kod {res.returncode}):\n{res.stdout}")
        # Per-INF fallback so incompatible drivers don't block valid ones
        ok_count, fail_count = 0, 0
        for inf in inf_files:
            if cancel_event and cancel_event.is_set():
                raise RuntimeError("Sürücü kurulumu iptal edildi.")
            r = run_command(["pnputil", "/add-driver", str(inf), "/install"], on_output=on_output, cancel_event=cancel_event)
            if r.returncode in (0, 259, 3010):
                ok_count += 1
            else:
                fail_count += 1
                if on_output:
                    on_output(f"[Driver-Uyarı] Atlandı ({inf.name}, kod {r.returncode}).")
        if ok_count == 0:
            raise RuntimeError(f"Hiçbir sürücü çalışan Windows'a yüklenemedi ({fail_count} başarısız).")
        if on_output:
            on_output(f"[Driver-Online] Tamamlandı: {ok_count} başarılı, {fail_count} atlandı.")
        return ok_count, fail_count

    assert windows_drive is not None
    image = _image_argument(windows_drive)
    cmd = ["dism", "/English", f"/Image:{image}", "/Add-Driver", f"/Driver:{drv_path}"]
    if recurse:
        cmd.append("/Recurse")
    if force_unsigned:
        cmd.append("/ForceUnsigned")
    if on_output:
        on_output(f"[Driver] {len(inf_files)} .inf sürücü enjekte ediliyor: {drv_path} -> {image}")
    res = run_command(cmd, on_output=on_output, cancel_event=cancel_event)
    if res.cancelled:
        raise RuntimeError("Sürücü enjeksiyonu iptal edildi.")
    if res.returncode == 0:
        return len(inf_files), 0

    # DISM code 2 or 50 often indicates 1+ incompatible/unsigned INF while others succeeded.
    if not tolerant:
        raise RuntimeError(f"Sürücü enjeksiyonu başarısız (DISM kod {res.returncode}):\n{res.stdout}")

    if on_output:
        on_output(
            f"[Driver] Toplu DISM enjeksiyonu kısmi hata döndürdü (kod {res.returncode}); "
            "uyumlu sürücüleri korumak için tek tek uygulanıyor..."
        )
    ok_count, fail_count = 0, 0
    for inf in inf_files:
        if cancel_event and cancel_event.is_set():
            raise RuntimeError("Sürücü enjeksiyonu iptal edildi.")
        single_cmd = ["dism", "/English", f"/Image:{image}", "/Add-Driver", f"/Driver:{inf}"]
        if force_unsigned:
            single_cmd.append("/ForceUnsigned")
        r = run_command(single_cmd, on_output=on_output, cancel_event=cancel_event)
        if r.returncode == 0:
            ok_count += 1
        else:
            fail_count += 1
            if on_output:
                on_output(f"[Driver-Uyarı] Uyumsuz/imzasız sürücü atlandı: {inf.name} (DISM kod {r.returncode})")
    if ok_count == 0:
        raise RuntimeError(f"Hiçbir sürücü hedef Windows'a eklenemedi ({fail_count} başarısız).\n{res.stdout}")
    if on_output:
        on_output(f"[Driver] Sürücü enjeksiyonu tamamlandı: {ok_count} başarılı, {fail_count} atlandı.")
    return ok_count, fail_count


def list_provisioned_appx(windows_drive: str | None) -> list[AppxPackageInfo]:
    """List provisioned Appx packages on the running Windows (/Online) or an offline drive/WIM mount."""
    _online, target_arg = _dism_target_arg(windows_drive)
    res = run_command(["dism", "/English", target_arg, "/Get-ProvisionedAppxPackages"])
    if res.returncode != 0:
        raise RuntimeError(f"Appx paketleri listelenemedi:\n{res.stdout}")

    packages: list[AppxPackageInfo] = []
    cur: dict[str, str] = {}
    for line in res.stdout.splitlines():
        s = line.strip()
        if m := re.match(r"^DisplayName\s*:\s*(.+)$", s, re.IGNORECASE):
            cur["display"] = m.group(1).strip()
        elif m := re.match(r"^Version\s*:\s*(.+)$", s, re.IGNORECASE):
            cur["version"] = m.group(1).strip()
        elif m := re.match(r"^PackageName\s*:\s*(.+)$", s, re.IGNORECASE):
            cur["pkg"] = m.group(1).strip()
            packages.append(
                classify_appx_package(AppxPackageInfo(
                    display_name=cur.get("display", cur["pkg"]),
                    package_name=cur["pkg"],
                    version=cur.get("version", ""),
                ))
            )
            cur = {}
    return packages


def remove_provisioned_appx(
    windows_drive: str | None,
    package_names: list[str],
    *,
    allow_comprehensive: bool = True,
    on_output: Callable[[str], None] | None = None,
) -> None:
    """Remove selected provisioned Appx packages from the running Windows or an offline Windows drive."""
    online, target_arg = _dism_target_arg(windows_drive)
    if not online:
        assert windows_drive is not None
        drive = _validated_offline_windows_drive(windows_drive)
        target_arg = f"/Image:{drive}\\"

    packages = {p.package_name: p for p in list_provisioned_appx(windows_drive)}
    blocked = [
        name for name in package_names
        if name not in packages or not _is_removable_package(packages[name], allow_comprehensive=allow_comprehensive)
    ]
    if blocked:
        raise PermissionError("Korunması gereken veya tanınmayan paketler kaldırılamaz: " + ", ".join(blocked))
    for pkg in package_names:
        if on_output:
            on_output(f"[Appx] Kaldırılıyor ({'Çalışan' if online else target_arg}): {pkg}")
        res = run_command(
            [
                "dism",
                "/English",
                target_arg,
                "/Remove-ProvisionedAppxPackage",
                f"/PackageName:{pkg}",
            ],
            on_output=on_output,
        )
        if res.returncode != 0:
            raise RuntimeError(f"{pkg} kaldırılamadı:\n{res.stdout}")


def scan_image_appx_packages(
    image_path: str | Path,
    index: int,
    *,
    on_output: Callable[[str], None] | None = None,
) -> list[AppxPackageInfo]:
    """Mount a WIM or export/mount one ESD index read-only and inspect provisioned apps."""
    source = Path(image_path).resolve()
    if not source.is_file() or source.suffix.lower() not in {".wim", ".esd"}:
        raise FileNotFoundError(f"WIM/ESD imajı bulunamadı: {source}")
    if index < 1:
        raise ValueError("İmaj indeksi bir veya daha büyük olmalıdır.")
    with tempfile.TemporaryDirectory(prefix="hmztohdd-scan-") as temp_name:
        temp = Path(temp_name)
        mount_dir = temp / "mount"
        mount_dir.mkdir()
        mount_image = source
        mount_index = index
        if source.suffix.lower() == ".esd":
            mount_image = temp / "scan.wim"
            export = run_command([
                "dism", "/English", "/Export-Image", f"/SourceImageFile:{source}",
                f"/SourceIndex:{index}", f"/DestinationImageFile:{mount_image}",
                "/DestinationName:HMZtoHDD Scan", "/Compress:max", "/CheckIntegrity",
            ], on_output=on_output)
            if export.returncode:
                raise RuntimeError(f"ESD imajı tarama için hazırlanamadı:\n{export.stdout}")
            mount_index = 1
        mounted = run_command([
            "dism", "/English", "/Mount-Image", f"/ImageFile:{mount_image}",
            f"/Index:{mount_index}", f"/MountDir:{mount_dir}", "/ReadOnly",
        ], on_output=on_output)
        if mounted.returncode:
            raise RuntimeError(f"Windows imajı tarama için bağlanamadı:\n{mounted.stdout}")
        try:
            return list_provisioned_appx(str(mount_dir))
        finally:
            unmount = run_command([
                "dism", "/English", "/Unmount-Image", f"/MountDir:{mount_dir}", "/Discard",
            ], on_output=on_output)
            if unmount.returncode:
                raise RuntimeError(f"Tarama imajı bağlantısı kapatılamadı:\n{unmount.stdout}")


def _convert_esd_to_wim(esd_path: Path, *, on_output: Callable[[str], None] | None = None) -> Path:
    """Export all ESD editions in order and verify the WIM before replacing the work copy."""
    from hmz.core.iso_manager import get_wim_editions
    editions = get_wim_editions(esd_path)
    if not editions:
        raise RuntimeError("ESD içinde Windows sürümü bulunamadı.")
    destination = esd_path.with_name("install.hmz-working.wim")
    destination.unlink(missing_ok=True)
    for edition in editions:
        if on_output:
            on_output(f"[DISM] Sürüm WIM'e aktarılıyor: [{edition.index}] {edition.name}")
        result = run_command([
            "dism", "/English", "/Export-Image", f"/SourceImageFile:{esd_path}",
            f"/SourceIndex:{edition.index}", f"/DestinationImageFile:{destination}",
            f"/DestinationName:{edition.name}", "/Compress:max", "/CheckIntegrity",
        ], on_output=on_output)
        if result.returncode:
            destination.unlink(missing_ok=True)
            raise RuntimeError(f"ESD sürümü WIM'e aktarılamadı ({edition.name}):\n{result.stdout}")
    converted = get_wim_editions(destination)
    if [(e.index, e.name) for e in editions] != [(e.index, e.name) for e in converted]:
        destination.unlink(missing_ok=True)
        raise RuntimeError("Aktarılan Windows sürümleri kaynak ESD ile eşleşmiyor.")
    wim_path = esd_path.with_suffix(".wim")
    backup = esd_path.with_suffix(".esd.hmz-backup")
    if wim_path.exists() or backup.exists():
        destination.unlink(missing_ok=True)
        raise FileExistsError("Çalışma klasöründe install.wim veya geçici ESD yedeği var.")
    esd_path.replace(backup)
    try:
        destination.replace(wim_path)
    except Exception:
        backup.replace(esd_path)
        raise
    backup.unlink()
    return wim_path


def remove_appx_from_image(
    image_path: str | Path,
    index: int,
    package_names: list[str],
    *,
    allow_comprehensive: bool = True,
    on_output: Callable[[str], None] | None = None,
) -> Path:
    """Remove selected known optional (safe or comprehensive) packages from a working Windows image."""
    source = Path(image_path).resolve()
    if not package_names:
        return source
    available = {p.package_name: p for p in scan_image_appx_packages(source, index, on_output=on_output)}
    blocked = [
        name for name in package_names
        if name not in available or not _is_removable_package(available[name], allow_comprehensive=allow_comprehensive)
    ]
    if blocked:
        raise PermissionError("ISO taramasında korunacak paketler kaldırılamaz: " + ", ".join(blocked))
    working = _convert_esd_to_wim(source, on_output=on_output) if source.suffix.lower() == ".esd" else source
    with tempfile.TemporaryDirectory(prefix="hmztohdd-edit-") as temp_name:
        mount_dir = Path(temp_name) / "mount"
        mount_dir.mkdir()
        mount = run_command([
            "dism", "/English", "/Mount-Image", f"/ImageFile:{working}",
            f"/Index:{index}", f"/MountDir:{mount_dir}",
        ], on_output=on_output)
        if mount.returncode:
            raise RuntimeError(f"Windows imajı düzenleme için bağlanamadı:\n{mount.stdout}")
        committed = False
        try:
            current = {p.package_name: p for p in list_provisioned_appx(str(mount_dir))}
            for name in package_names:
                if name not in current or not _is_removable_package(current[name], allow_comprehensive=allow_comprehensive):
                    raise PermissionError(f"Paket kaldırma öncesi korumalı olarak belirlendi: {name}")
                result = run_command([
                    "dism", "/English", f"/Image:{mount_dir}", "/Remove-ProvisionedAppxPackage",
                    f"/PackageName:{name}",
                ], on_output=on_output)
                if result.returncode:
                    raise RuntimeError(f"{name} kaldırılamadı:\n{result.stdout}")
            result = run_command([
                "dism", "/English", "/Unmount-Image", f"/MountDir:{mount_dir}", "/Commit",
            ], on_output=on_output)
            if result.returncode:
                raise RuntimeError(f"Düzenlenen imaj kaydedilemedi:\n{result.stdout}")
            committed = True
        finally:
            if not committed:
                run_command(["dism", "/English", "/Unmount-Image", f"/MountDir:{mount_dir}", "/Discard"])
    return working


def apply_offline_registry_tweaks(
    windows_drive: str | None,
    *,
    bypass_win11: bool = False,
    disable_telemetry: bool = False,
    optimize_win11: bool = False,
    classic_context_menu: bool = False,
    show_file_extensions: bool = False,
    disable_bing_search: bool = False,
    on_output: Callable[[str], None] | None = None,
) -> None:
    """Apply selected registry tweaks to either the running Windows (live HKLM/HKCU) or an offline drive/WIM."""
    def _reg(args: list[str], *, check: bool = True):
        res = run_command(["reg", *args])
        if check and res.returncode != 0:
            raise RuntimeError(f"reg {' '.join(args)} hatası:\n{res.stdout}")
        return res

    if is_online_target(windows_drive):
        if bypass_win11:
            for key in (
                "BypassTPMCheck", "BypassSecureBootCheck", "BypassRAMCheck",
                "BypassCPUCheck", "BypassStorageCheck",
            ):
                _reg(["add", r"HKLM\SYSTEM\Setup\LabConfig", "/v", key, "/t", "REG_DWORD", "/d", "1", "/f"])
            if on_output:
                on_output("[Reg-Online] Windows 11 donanım kontrolleri devre dışı bırakıldı.")
        if optimize_win11:
            for service in ("DiagTrack", "dmwappushservice"):
                skey = f"HKLM\\SYSTEM\\CurrentControlSet\\Services\\{service}"
                if _reg(["query", skey], check=False).returncode == 0:
                    _reg(["add", skey, "/v", "Start", "/t", "REG_DWORD", "/d", "4", "/f"])
                    if on_output:
                        on_output(f"[Optimize-Online] Tanılama hizmeti kapatıldı: {service}")
        if disable_telemetry or optimize_win11:
            _reg([
                "add", r"HKLM\SOFTWARE\Policies\Microsoft\Windows\DataCollection",
                "/v", "AllowTelemetry", "/t", "REG_DWORD", "/d", "0", "/f",
            ])
            if on_output:
                on_output("[Reg-Online] Tanılama veri ilkesi ayarlandı (AllowTelemetry=0).")
        if classic_context_menu:
            _reg([
                "add", r"HKCU\Software\Classes\CLSID\{86ca1aa0-34aa-4e8b-a509-50c905bae2a2}\InprocServer32",
                "/ve", "/t", "REG_SZ", "/d", "", "/f",
            ])
            if on_output:
                on_output("[Reg-Online] Klasik Windows 10 sağ tık menüsü etkinleştirildi (Explorer yeniden başlatılınca aktif olur).")
        if show_file_extensions:
            _reg([
                "add", r"HKCU\Software\Microsoft\Windows\CurrentVersion\Explorer\Advanced",
                "/v", "HideFileExt", "/t", "REG_DWORD", "/d", "0", "/f",
            ])
            if on_output:
                on_output("[Reg-Online] Dosya uzantılarını gösterme açıldı.")
        if disable_bing_search:
            _reg([
                "add", r"HKCU\Software\Policies\Microsoft\Windows\Explorer",
                "/v", "DisableSearchBoxSuggestions", "/t", "REG_DWORD", "/d", "1", "/f",
            ])
            if on_output:
                on_output("[Reg-Online] Başlat menüsü Bing araması kapatıldı.")
        return

    assert windows_drive is not None
    root = Path(_image_argument(windows_drive))
    sys_hive = root / "Windows" / "System32" / "config" / "SYSTEM"
    sw_hive = root / "Windows" / "System32" / "config" / "SOFTWARE"
    def_hive = root / "Users" / "Default" / "NTUSER.DAT"

    if not sys_hive.exists() or not sw_hive.exists():
        raise FileNotFoundError(f"{root} üzerinde geçerli bir Windows kurulumu bulunamadı.")

    loaded: list[str] = []
    sys_mount = _unique_hive_mount("HKLM", "SYS")
    sw_mount = _unique_hive_mount("HKLM", "SW")
    def_mount = _unique_hive_mount("HKU", "DEF")

    try:
        if bypass_win11 or optimize_win11:
            _reg(["load", sys_mount, str(sys_hive)])
            loaded.append(sys_mount)
        if bypass_win11:
            for key in (
                "BypassTPMCheck", "BypassSecureBootCheck", "BypassRAMCheck",
                "BypassCPUCheck", "BypassStorageCheck",
            ):
                _reg(["add", f"{sys_mount}\\Setup\\LabConfig", "/v", key, "/t", "REG_DWORD", "/d", "1", "/f"])
            if on_output:
                on_output("[Reg] Windows 11 donanım kontrolleri devre dışı bırakıldı.")

        if optimize_win11:
            select = _reg(["query", f"{sys_mount}\\Select", "/v", "Current"])
            match = re.search(r"Current\s+REG_DWORD\s+0x([0-9a-f]+)", select.stdout, re.IGNORECASE)
            if not match:
                raise RuntimeError("Çevrimdışı Windows'un etkin ControlSet bilgisi okunamadı.")
            control_set = f"ControlSet{int(match.group(1), 16):03d}"
            for service in ("DiagTrack", "dmwappushservice"):
                service_key = f"{sys_mount}\\{control_set}\\Services\\{service}"
                if _reg(["query", service_key], check=False).returncode == 0:
                    _reg(["add", service_key, "/v", "Start", "/t", "REG_DWORD", "/d", "4", "/f"])
                    if on_output:
                        on_output(f"[Optimize] İsteğe bağlı tanılama hizmeti kapatıldı: {service}")
            if on_output:
                on_output("[Optimize] Yalnızca DiagTrack ve dmwappushservice hedeflendi; temel Windows hizmetleri değiştirilmedi.")

        if disable_telemetry or optimize_win11:
            _reg(["load", sw_mount, str(sw_hive)])
            loaded.append(sw_mount)
            _reg([
                "add", f"{sw_mount}\\Policies\\Microsoft\\Windows\\DataCollection",
                "/v", "AllowTelemetry", "/t", "REG_DWORD", "/d", "0", "/f",
            ])
            if on_output:
                on_output("[Optimize] Tanılama veri ilkesi en düşük değere ayarlandı (AllowTelemetry=0).")

        if (classic_context_menu or show_file_extensions or disable_bing_search) and def_hive.exists():
            _reg(["load", def_mount, str(def_hive)])
            loaded.append(def_mount)

            if classic_context_menu:
                _reg([
                    "add",
                    f"{def_mount}\\Software\\Classes\\CLSID\\{{86ca1aa0-34aa-4e8b-a509-50c905bae2a2}}\\InprocServer32",
                    "/ve", "/t", "REG_SZ", "/d", "", "/f",
                ])
                if on_output:
                    on_output("[Reg] Klasik Windows 10 sağ tık menüsü etkinleştirildi.")

            if show_file_extensions:
                _reg([
                    "add",
                    f"{def_mount}\\Software\\Microsoft\\Windows\\CurrentVersion\\Explorer\\Advanced",
                    "/v", "HideFileExt", "/t", "REG_DWORD", "/d", "0", "/f",
                ])
                if on_output:
                    on_output("[Reg] Dosya uzantılarını gösterme açıldı.")

            if disable_bing_search:
                _reg([
                    "add",
                    f"{def_mount}\\Software\\Policies\\Microsoft\\Windows\\Explorer",
                    "/v", "DisableSearchBoxSuggestions", "/t", "REG_DWORD", "/d", "1", "/f",
                ])
                if on_output:
                    on_output("[Reg] Başlat menüsü Bing araması kapatıldı.")
    finally:
        for hive_mount in reversed(loaded):
            run_command(["reg", "unload", hive_mount])


def export_host_drivers(
    dest_dir: str | Path,
    *,
    on_output: Callable[[str], None] | None = None,
    cancel_event: threading.Event | None = None,
) -> Path:
    """Export third-party drivers from the currently running Windows using pnputil."""
    dest = Path(dest_dir).resolve()
    dest.mkdir(parents=True, exist_ok=True)
    if on_output:
        on_output(f"[Driver] Çalışan Windows sürücüleri dışa aktarılıyor -> {dest}")
    res = run_command(["pnputil", "/export-driver", "*", str(dest)], on_output=on_output, cancel_event=cancel_event)
    if res.cancelled:
        raise RuntimeError("Sürücü dışa aktarma iptal edildi.")
    if res.returncode != 0 and not any(dest.rglob("*.inf")):
        raise RuntimeError(f"Mevcut sistem sürücüleri dışa aktarılamadı:\n{res.stdout}")
    return dest


def set_portable_os(
    windows_drive: str,
    *,
    enabled: bool = True,
    on_output: Callable[[str], None] | None = None,
) -> None:
    """Set PortableOperatingSystem flag (Windows To Go) in the offline SYSTEM hive."""
    root = Path(_image_argument(windows_drive))
    sys_hive = root / "Windows" / "System32" / "config" / "SYSTEM"
    if not sys_hive.exists():
        raise FileNotFoundError(f"{root} üzerinde SYSTEM kayıt defteri bulunamadı.")

    hive_mount = _unique_hive_mount("HKLM", "WTG")
    loaded = False
    try:
        res = run_command(["reg", "load", hive_mount, str(sys_hive)])
        if res.returncode != 0:
            raise RuntimeError(f"SYSTEM hive yüklenemedi:\n{res.stdout}")
        loaded = True
        select = run_command(["reg", "query", f"{hive_mount}\\Select", "/v", "Current"])
        match = re.search(r"Current\s+REG_DWORD\s+0x([0-9a-f]+)", select.stdout, re.IGNORECASE)
        control_set = f"ControlSet{int(match.group(1), 16):03d}" if match else "ControlSet001"
        val = "1" if enabled else "0"
        add_res = run_command([
            "reg", "add", f"{hive_mount}\\{control_set}\\Control",
            "/v", "PortableOperatingSystem", "/t", "REG_DWORD", "/d", val, "/f",
        ])
        if add_res.returncode != 0:
            raise RuntimeError(f"PortableOperatingSystem yazılamadı:\n{add_res.stdout}")
        if on_output:
            on_output(f"[Windows To Go] PortableOperatingSystem={val} ayarlandı ({control_set}).")
    finally:
        if loaded:
            run_command(["reg", "unload", hive_mount])


def list_windows_features(windows_drive: str | None = None) -> list[WindowsFeatureInfo]:
    """List Windows optional features for the running OS (/Online) or an offline Windows drive."""
    online, target_arg = _dism_target_arg(windows_drive)
    if not online:
        assert windows_drive is not None
        drive = _validated_offline_windows_drive(windows_drive)
        target_arg = f"/Image:{drive}\\"

    res = run_command(["dism", "/English", target_arg, "/Get-Features", "/Format:List"])
    if res.returncode != 0:
        raise RuntimeError(f"Windows özellikleri listelenemedi:\n{res.stdout}")

    features: list[WindowsFeatureInfo] = []
    cur_name = ""
    for line in res.stdout.splitlines():
        s = line.strip()
        if m := re.match(r"^Feature Name\s*:\s*(.+)$", s, re.IGNORECASE):
            cur_name = m.group(1).strip()
        elif m := re.match(r"^State\s*:\s*(.+)$", s, re.IGNORECASE):
            if cur_name:
                features.append(WindowsFeatureInfo(name=cur_name, state=m.group(1).strip()))
                cur_name = ""
    return features


def set_windows_feature_state(
    windows_drive: str | None,
    feature_name: str,
    *,
    enable: bool,
    on_output: Callable[[str], None] | None = None,
) -> None:
    """Enable or disable a Windows optional feature via DISM."""
    if not feature_name.strip():
        raise ValueError("Özellik adı boş olamaz.")
    online, target_arg = _dism_target_arg(windows_drive)
    if not online:
        assert windows_drive is not None
        drive = _validated_offline_windows_drive(windows_drive)
        target_arg = f"/Image:{drive}\\"

    action = "/Enable-Feature" if enable else "/Disable-Feature"
    cmd = ["dism", "/English", target_arg, action, f"/FeatureName:{feature_name.strip()}", "/NoRestart"]
    if enable:
        cmd.append("/All")
    if on_output:
        on_output(f"[Özellik] {feature_name} -> {'Etkinleştiriliyor' if enable else 'Devre dışı bırakılıyor'}...")
    res = run_command(cmd, on_output=on_output)
    if res.returncode not in (0, 3010):
        raise RuntimeError(f"Özellik değiştirilemedi ({feature_name}):\n{res.stdout}")
