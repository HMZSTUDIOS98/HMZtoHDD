"""Microsoft Update Catalog search, POST download resolution, redirect-safe downloads, and online/offline servicing."""

from __future__ import annotations

import base64
import binascii
import hashlib
import json
import os
import platform
import re
import shutil
import tempfile
import threading
import urllib.error
import urllib.parse
import urllib.request
import uuid
import winreg
import zipfile
from dataclasses import dataclass
from html.parser import HTMLParser
from pathlib import Path
from typing import Callable

from hmz import __version__
from hmz.core.offline_editor import (
    _validated_offline_windows_drive,
    add_offline_windows_update,
    inject_drivers,
    is_online_target,
)
from hmz.core.runner import run_command

CATALOG_ROOT = "https://www.catalog.update.microsoft.com"
CATALOG_AGENT = f"HMZtoHDD/{__version__}"

_TRUSTED_MS_HOST_EXACT = {
    "download.windowsupdate.com",
    "catalog.s.download.windowsupdate.com",
    "catalog.sf.dl.delivery.mp.microsoft.com",
    "dl.delivery.mp.microsoft.com",
}
_TRUSTED_MS_HOST_SUFFIXES = (
    ".download.windowsupdate.com",
    ".dl.delivery.mp.microsoft.com",
)


@dataclass(frozen=True)
class OfflineWindowsInfo:
    drive: str  # "online" or e.g. "W:"
    product_name: str
    display_version: str
    build: str
    edition: str
    architecture: str
    installed_kbs: frozenset[str]

    @property
    def catalog_product(self) -> str:
        name = self.product_name
        if "Windows 11" in name or (self.build.isdigit() and int(self.build) >= 22000):
            return "Windows 11"
        if "Windows 10" in name:
            return "Windows 10"
        return name or "Windows"


@dataclass(frozen=True)
class CatalogItem:
    update_id: str
    title: str
    products: str
    classification: str
    last_updated: str
    version: str
    size: str
    is_driver: bool
    already_installed: bool = False


@dataclass(frozen=True)
class CatalogFile:
    file_name: str
    url: str
    sha256: str


class _CatalogTableParser(HTMLParser):
    """Extract the server-rendered update table without browser scripting."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.items: list[CatalogItem] = []
        self._row_id = ""
        self._cells: list[str] = []
        self._cell: list[str] | None = None

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        attrs_map = dict(attrs)
        if tag == "tr":
            row_id = attrs_map.get("id") or ""
            match = re.fullmatch(r"([0-9a-fA-F-]{36})_R\d+", row_id)
            if match:
                self._row_id = match.group(1)
                self._cells = []
        elif tag == "td" and self._row_id:
            self._cell = []
        elif tag in {"br", "div", "p"} and self._cell is not None:
            self._cell.append(" ")

    def handle_data(self, data: str) -> None:
        if self._cell is not None:
            self._cell.append(data)

    def handle_endtag(self, tag: str) -> None:
        if tag == "td" and self._cell is not None:
            self._cells.append(" ".join("".join(self._cell).split()))
            self._cell = None
        elif tag == "tr" and self._row_id:
            if len(self._cells) >= 6:
                title = self._cells[1]
                classification = self._cells[3]
                self.items.append(CatalogItem(
                    update_id=self._row_id,
                    title=title,
                    products=self._cells[2],
                    classification=classification,
                    last_updated=self._cells[4],
                    version=self._cells[5],
                    size=self._cells[6] if len(self._cells) > 6 else "",
                    is_driver="driver" in classification.casefold(),
                ))
            self._row_id = ""
            self._cells = []


def is_trusted_catalog_download_url(url: str) -> bool:
    """Validate that a Catalog download URL (and any redirect target) belongs to trusted Microsoft CDNs."""
    parsed = urllib.parse.urlparse(url)
    if parsed.scheme.casefold() not in {"https", "http"}:
        return False
    host = (parsed.hostname or "").casefold()
    if not host:
        return False
    if host in _TRUSTED_MS_HOST_EXACT:
        return True
    return any(host.endswith(suffix) for suffix in _TRUSTED_MS_HOST_SUFFIXES)


def _http_get(url: str, *, timeout: float = 40.0) -> bytes:
    request = urllib.request.Request(url, headers={
        "User-Agent": CATALOG_AGENT,
        "Accept": "text/html,application/xhtml+xml,application/xml,*/*",
    })
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return response.read()


def _http_post_form(url: str, form_data: dict[str, str], *, timeout: float = 40.0) -> bytes:
    encoded = urllib.parse.urlencode(form_data).encode("utf-8")
    request = urllib.request.Request(
        url,
        data=encoded,
        method="POST",
        headers={
            "User-Agent": CATALOG_AGENT,
            "Content-Type": "application/x-www-form-urlencoded",
            "Accept": "text/html,application/xhtml+xml,application/xml,*/*",
        },
    )
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return response.read()


def _registry_values(windows_drive: str, *, on_output: Callable[[str], None] | None = None) -> dict[str, str]:
    drive = _validated_offline_windows_drive(windows_drive)
    software_hive = Path(f"{drive}\\Windows\\System32\\config\\SOFTWARE")
    hive_name = f"HMZtoHDD_{os.getpid()}_{uuid.uuid4().hex[:8]}"
    hive_mount = f"HKLM\\{hive_name}"
    loaded = False
    try:
        load = run_command(["reg", "load", hive_mount, str(software_hive)], on_output=on_output)
        if load.returncode:
            raise RuntimeError(f"Çevrimdışı Windows kayıt defteri açılamadı:\n{load.stdout}")
        loaded = True
        query = run_command([
            "reg", "query", hive_mount + r"\Microsoft\Windows NT\CurrentVersion",
        ], on_output=on_output)
        if query.returncode:
            raise RuntimeError(f"Windows sürüm bilgileri okunamadı:\n{query.stdout}")
        values: dict[str, str] = {}
        for line in query.stdout.splitlines():
            match = re.match(
                r"^\s*(ProductName|DisplayVersion|CurrentBuildNumber|CurrentBuild|UBR|EditionID)\s+REG_\w+\s+(.+?)\s*$",
                line,
                re.IGNORECASE,
            )
            if match:
                values[match.group(1).casefold()] = match.group(2)
        return values
    finally:
        if loaded:
            unload = run_command(["reg", "unload", hive_mount], on_output=on_output)
            if unload.returncode:
                raise RuntimeError(f"Çevrimdışı kayıt defteri bağlantısı kapatılamadı:\n{unload.stdout}")


def _windows_architecture(windows_drive: str) -> str:
    kernel = Path(f"{windows_drive}\\Windows\\System32\\ntoskrnl.exe")
    with kernel.open("rb") as stream:
        if stream.read(2) != b"MZ":
            raise RuntimeError("Çevrimdışı Windows çekirdek dosyası geçerli bir PE dosyası değil.")
        stream.seek(0x3C)
        pe_offset_bytes = stream.read(4)
        if len(pe_offset_bytes) != 4:
            raise RuntimeError("Windows mimarisi okunamadı.")
        pe_offset = int.from_bytes(pe_offset_bytes, "little")
        stream.seek(pe_offset)
        if stream.read(4) != b"PE\0\0":
            raise RuntimeError("Windows çekirdek dosyasının PE başlığı geçersiz.")
        machine = int.from_bytes(stream.read(2), "little")
    architectures = {0x8664: "x64", 0x014C: "x86", 0xAA64: "ARM64"}
    if machine not in architectures:
        raise RuntimeError(f"Tanımlanmayan Windows mimarisi: 0x{machine:04X}")
    return architectures[machine]


def _online_architecture() -> str:
    m = platform.machine().strip().casefold()
    if m in {"amd64", "x86_64", "x64"}:
        return "x64"
    if m in {"arm64", "aarch64"}:
        return "ARM64"
    return "x86"


def inspect_online_windows(*, on_output: Callable[[str], None] | None = None) -> OfflineWindowsInfo:
    """Inspect the currently running Windows version, build, arch, and installed KB packages."""
    values: dict[str, str] = {}
    with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Microsoft\Windows NT\CurrentVersion") as key:
        for name in ("ProductName", "DisplayVersion", "CurrentBuildNumber", "CurrentBuild", "UBR", "EditionID"):
            try:
                val, _ = winreg.QueryValueEx(key, name)
            except FileNotFoundError:
                continue
            values[name.casefold()] = str(val)
    build = values.get("currentbuildnumber") or values.get("currentbuild", "")
    edition = values.get("editionid", "")
    version = values.get("displayversion", "")
    product = values.get("productname", "") or "Windows"
    if build.isdigit() and int(build) >= 22000 and "Windows 10" in product:
        product = product.replace("Windows 10", "Windows 11")
    architecture = _online_architecture()
    pkg_res = run_command(["dism", "/English", "/Online", "/Get-Packages"])
    installed_kbs = (
        frozenset(kb.upper() for kb in re.findall(r"\bKB\d{6,8}\b", pkg_res.stdout, re.IGNORECASE))
        if pkg_res.returncode == 0
        else frozenset()
    )
    if on_output:
        on_output(f"[Catalog] Hedef (Çalışan Windows): {product} {version} Build {build} / {edition} / {architecture}")
        on_output(f"[Catalog] Kurulu KB paketi: {len(installed_kbs)}")
    return OfflineWindowsInfo("online", product, version, build, edition, architecture, installed_kbs)


def inspect_offline_windows(
    windows_drive: str | None,
    *,
    on_output: Callable[[str], None] | None = None,
) -> OfflineWindowsInfo:
    """Inspect either the running Windows (when online target) or an offline Windows installation."""
    if is_online_target(windows_drive):
        return inspect_online_windows(on_output=on_output)
    assert windows_drive is not None
    drive = _validated_offline_windows_drive(windows_drive)
    values = _registry_values(drive, on_output=on_output)
    architecture = _windows_architecture(drive)
    package_result = run_command(["dism", "/English", f"/Image:{drive}\\", "/Get-Packages"], on_output=on_output)
    if package_result.returncode:
        raise RuntimeError(f"Hedef Windows'un kurulu paketleri okunamadı:\n{package_result.stdout}")
    installed_kbs = frozenset(kb.upper() for kb in re.findall(r"\bKB\d{6,8}\b", package_result.stdout, re.IGNORECASE))
    build = values.get("currentbuildnumber") or values.get("currentbuild", "")
    edition = values.get("editionid", "")
    version = values.get("displayversion", "")
    product = values.get("productname", "")
    if not product:
        raise RuntimeError("Çevrimdışı Windows ürün adı kayıt defterinde bulunamadı.")
    if build.isdigit() and int(build) >= 22000 and "Windows 10" in product:
        product = product.replace("Windows 10", "Windows 11")
    if on_output:
        on_output(f"[Catalog] Hedef: {product} {version} Build {build} / {edition} / {architecture}")
        on_output(f"[Catalog] Kurulu KB paketi: {len(installed_kbs)}")
    return OfflineWindowsInfo(drive, product, version, build, edition, architecture, installed_kbs)


def search_catalog(query: str, *, on_output: Callable[[str], None] | None = None) -> list[CatalogItem]:
    clean = " ".join(query.split())
    if not clean:
        raise ValueError("Catalog araması için arama metni boş olamaz.")
    url = CATALOG_ROOT + "/Search.aspx?q=" + urllib.parse.quote(clean, safe="")
    if on_output:
        on_output(f"[Catalog] Microsoft Update Catalog aranıyor: {clean}")
    parser = _CatalogTableParser()
    parser.feed(_http_get(url).decode("utf-8", errors="replace"))
    return parser.items


def scan_offline_updates(
    windows_drive: str | None,
    *,
    on_output: Callable[[str], None] | None = None,
) -> tuple[OfflineWindowsInfo, list[CatalogItem]]:
    info = inspect_offline_windows(windows_drive, on_output=on_output)
    query = f"{info.catalog_product} {info.display_version} {info.architecture} cumulative update"
    items = search_catalog(query, on_output=on_output)
    candidates = [
        item for item in items
        if not item.is_driver
        and "cumulative update" in item.title.casefold()
        and "preview" not in item.title.casefold()
        and any(token in item.title.casefold() for token in (info.catalog_product.casefold(), "windows"))
    ]
    installed = info.installed_kbs
    candidates = [
        CatalogItem(**{
            **item.__dict__,
            "already_installed": bool(set(re.findall(r"KB\d{6,8}", item.title, re.IGNORECASE)) & installed),
        })
        for item in candidates
    ]
    if on_output:
        on_output(f"[Catalog] Hedef Windows için {len(candidates)} toplu güncelleme adayı bulundu.")
    return info, candidates[:25]


def scan_oem_drivers(
    windows_drive: str | None,
    manufacturer: str,
    model: str,
    *,
    on_output: Callable[[str], None] | None = None,
) -> tuple[OfflineWindowsInfo, list[CatalogItem]]:
    if not manufacturer.strip() or not model.strip():
        raise ValueError("OEM üreticisini ve bilgisayar modelini girin.")
    info = inspect_offline_windows(windows_drive, on_output=on_output)
    maker = manufacturer.strip()
    model_text = " ".join(model.split())
    model_codes = re.findall(r"(?=[A-Za-z0-9.-]*\d)[A-Za-z0-9.-]+", model_text)
    concise_model = " ".join(model_codes[:2]) or " ".join(model_text.split()[-2:])
    queries = [
        f"{maker} {model_text} driver",
        f"{maker} {concise_model} driver" if concise_model.casefold() != model_text.casefold() else "",
        f"{maker} {model_text}",
    ]
    vendors = {
        "dell": ("dell",), "hp": ("hp", "hewlett-packard"),
        "lenovo": ("lenovo",), "asus": ("asus",), "acer": ("acer",),
        "msi": ("msi",), "microsoft": ("microsoft",),
    }
    aliases = vendors.get(maker.casefold(), (maker.casefold(),))
    drivers: list[CatalogItem] = []
    searched: set[str] = set()
    for query in queries:
        if not query or query.casefold() in searched:
            continue
        searched.add(query.casefold())
        items = search_catalog(query, on_output=on_output)
        drivers = [
            item for item in items
            if item.is_driver
            and any(alias in f"{item.title} {item.products}".casefold() for alias in aliases)
        ]
        if drivers:
            break
    if on_output:
        on_output(f"[Catalog] {maker} {model_text} için {len(drivers)} üretici sürücü sonucu bulundu.")
    return info, drivers[:25]


def parse_download_dialog_html(html: str) -> list[CatalogFile]:
    """Parse Microsoft Update Catalog DownloadDialog.aspx JS block into `CatalogFile` entries."""
    file_indices = sorted({int(index) for index in re.findall(r"downloadInformation\[0\]\.files\[(\d+)\] = new Object", html)})
    files: list[CatalogFile] = []
    for index in file_indices:
        start_marker = f"downloadInformation[0].files[{index}] = new Object();"
        start = html.find(start_marker)
        if start < 0:
            continue
        next_match = re.search(
            r"downloadInformation\[0\]\.files\[\d+\] = new Object\(\);",
            html[start + len(start_marker):],
        )
        next_start = start + len(start_marker) + next_match.start() if next_match else -1
        end_marker = "downloadInformation[0].allFilesExist"
        end = html.find(end_marker, start)
        if next_start >= 0:
            end = min(end, next_start) if end >= 0 else next_start
        chunk = html[start:end if end >= 0 else len(html)]
        fields = {
            key: value for key, value in re.findall(
                rf"downloadInformation\[0\]\.files\[{index}\]\.(url|fileName|sha256)\s*=\s*'([^']*)'", chunk
            )
        }
        if not fields.get("url") or not fields.get("fileName"):
            continue
        encoded_hash = fields.get("sha256", "")
        try:
            sha256 = base64.b64decode(encoded_hash, validate=True).hex() if encoded_hash else ""
        except (ValueError, binascii.Error):
            raise RuntimeError("Microsoft Catalog, dosya için geçerli SHA-256 bilgisi döndürmedi.")
        # Unescape JS hex/unicode escapes in URL if present
        raw_url = fields["url"].replace("\\u0026", "&").replace("\\/", "/")
        files.append(CatalogFile(fields["fileName"], raw_url, sha256))
    return files


def _catalog_files(update_id: str) -> list[CatalogFile]:
    if not re.fullmatch(r"[0-9a-fA-F-]{36}", update_id):
        raise ValueError("Catalog güncelleme kimliği geçersiz.")
    payload = json.dumps([{"size": 0, "updateID": update_id, "uidInfo": update_id}], separators=(",", ":"))
    dialog_url = CATALOG_ROOT + "/DownloadDialog.aspx"

    # Microsoft Update Catalog expects POST form submission for DownloadDialog.aspx
    html = _http_post_form(dialog_url, {"updateIDs": payload}).decode("utf-8", errors="replace")
    files = parse_download_dialog_html(html)
    if not files:
        # Fallback GET in case Microsoft changes dialog behavior
        fallback_url = dialog_url + "?updateIDs=" + urllib.parse.quote(payload, safe="")
        html = _http_get(fallback_url).decode("utf-8", errors="replace")
        files = parse_download_dialog_html(html)
    if not files:
        raise RuntimeError("Catalog bu güncelleme/sürücü için indirilebilir paket döndürmedi.")
    return files


def _download_file(
    file: CatalogFile,
    dest: Path,
    *,
    require_sha256: bool = True,
    on_output: Callable[[str], None] | None = None,
    cancel_event: threading.Event | None = None,
) -> Path:
    if not is_trusted_catalog_download_url(file.url):
        raise RuntimeError(
            f"Catalog güvenilir olmayan bir indirme adresi döndürdü ({file.url}); güvenlik için indirme durduruldu."
        )
    if require_sha256 and not file.sha256:
        raise RuntimeError(
            f"Güvenlik engeli: Catalog, '{file.file_name}' dosyası için SHA-256 doğrulama özeti sağlamadı."
        )

    safe_name = Path(file.file_name).name
    if safe_name != file.file_name or safe_name in {"", ".", ".."}:
        raise RuntimeError("Catalog geçersiz bir paket dosya adı döndürdü.")

    # Prefer HTTPS even if Catalog returned an http://download.windowsupdate.com link
    download_urls = [file.url]
    if file.url.lower().startswith("http://"):
        download_urls.insert(0, "https://" + file.url[len("http://"):])

    dest.mkdir(parents=True, exist_ok=True)
    path = dest / safe_name
    if on_output:
        on_output(f"[Catalog] İndiriliyor: {safe_name}")

    last_exc: Exception | None = None
    for candidate_url in download_urls:
        digest = hashlib.sha256()
        try:
            request = urllib.request.Request(candidate_url, headers={"User-Agent": CATALOG_AGENT})
            with urllib.request.urlopen(request, timeout=90) as response:
                final_url = response.geturl()
                if not is_trusted_catalog_download_url(final_url):
                    raise RuntimeError(
                        f"İndirme Microsoft dışındaki bir adrese yönlendirildi ({final_url}); işlem durduruldu."
                    )
                with path.open("wb") as output:
                    while block := response.read(1024 * 1024):
                        if cancel_event and cancel_event.is_set():
                            raise RuntimeError("Catalog indirmesi iptal edildi.")
                        output.write(block)
                        digest.update(block)
            if file.sha256 and digest.hexdigest().casefold() != file.sha256.casefold():
                path.unlink(missing_ok=True)
                raise RuntimeError(f"İndirilen paketin SHA-256 doğrulaması başarısız: {safe_name}")
            return path
        except urllib.error.URLError as exc:
            path.unlink(missing_ok=True)
            last_exc = exc
            continue
        except Exception:
            path.unlink(missing_ok=True)
            raise

    raise RuntimeError(f"Catalog paketi indirilemedi ({safe_name}): {last_exc}")


def download_catalog_item(
    item: CatalogItem,
    destination: str | Path,
    *,
    require_sha256: bool = True,
    on_output: Callable[[str], None] | None = None,
    cancel_event: threading.Event | None = None,
) -> list[Path]:
    folder = Path(destination).resolve()
    folder.mkdir(parents=True, exist_ok=True)
    files = _catalog_files(item.update_id)
    return [
        _download_file(file, folder, require_sha256=require_sha256, on_output=on_output, cancel_event=cancel_event)
        for file in files
    ]


def apply_catalog_update(
    windows_drive: str | None,
    item: CatalogItem,
    *,
    on_output: Callable[[str], None] | None = None,
    cancel_event: threading.Event | None = None,
) -> None:
    if item.is_driver:
        raise ValueError("Sürücü sonucu güncelleme paketi olarak uygulanamaz.")
    online = is_online_target(windows_drive)
    drive = None if online else _validated_offline_windows_drive(windows_drive or "")

    with tempfile.TemporaryDirectory(prefix="hmz-catalog-update-") as temp_name:
        package_dir = Path(temp_name)
        packages = download_catalog_item(item, package_dir, on_output=on_output, cancel_event=cancel_event)
        unsupported = [path.name for path in packages if path.suffix.casefold() not in {".msu", ".cab"}]
        if unsupported:
            raise RuntimeError("Catalog güncellemesi desteklenmeyen dosya türü döndürdü: " + ", ".join(unsupported))

        if online:
            if on_output:
                on_output(f"[Catalog] {len(packages)} paket çalışan Windows'a uygulanıyor...")
            for pkg in packages:
                add_offline_windows_update("online", pkg, on_output=on_output, cancel_event=cancel_event)
            return

        if on_output:
            on_output(f"[Catalog] {len(packages)} paket DISM ile {drive}\\ çevrimdışı Windows'una uygulanıyor.")
        result = run_command([
            "dism", "/English", f"/Image:{drive}\\", "/Add-Package",
            f"/PackagePath:{package_dir}", "/PreventPending",
        ], on_output=on_output, cancel_event=cancel_event)
        if result.cancelled:
            raise RuntimeError("Catalog güncellemesi iptal edildi.")
        if result.returncode not in (0, 3010):
            raise RuntimeError(f"Catalog güncellemesi uygulanamadı:\n{result.stdout}")


def apply_catalog_driver(
    windows_drive: str | None,
    item: CatalogItem,
    *,
    on_output: Callable[[str], None] | None = None,
    cancel_event: threading.Event | None = None,
) -> None:
    if not item.is_driver:
        raise ValueError("Güncelleme sonucu sürücü olarak uygulanamaz.")
    online = is_online_target(windows_drive)
    target = "online" if online else _validated_offline_windows_drive(windows_drive or "") + "\\"

    with tempfile.TemporaryDirectory(prefix="hmz-catalog-driver-") as temp_name:
        temp = Path(temp_name)
        package_dir = temp / "packages"
        extracted = temp / "drivers"
        packages = download_catalog_item(item, package_dir, on_output=on_output, cancel_event=cancel_event)
        extracted.mkdir()
        expand = shutil.which("expand.exe") or str(Path(os.environ.get("WINDIR", r"C:\Windows")) / "System32" / "expand.exe")
        for package in packages:
            if package.suffix.casefold() == ".cab":
                out_dir = extracted / package.stem
                out_dir.mkdir(exist_ok=True)
                result = run_command([expand, "-F:*", str(package), str(out_dir)], on_output=on_output, cancel_event=cancel_event)
                if result.returncode:
                    raise RuntimeError(f"Sürücü CAB paketi açılamadı ({package.name}):\n{result.stdout}")
            elif package.suffix.casefold() == ".zip":
                out_dir = extracted / package.stem
                out_dir.mkdir(exist_ok=True)
                with zipfile.ZipFile(package) as archive:
                    for member in archive.infolist():
                        target_member = (out_dir / member.filename).resolve()
                        if out_dir.resolve() not in target_member.parents and target_member != out_dir.resolve():
                            raise RuntimeError("Sürücü arşivinde güvenli olmayan dosya yolu var.")
                    archive.extractall(out_dir)
            else:
                raise RuntimeError(f"Catalog sürücüsü desteklenmeyen paket türü döndürdü: {package.name}")
        if not any(extracted.rglob("*.inf")):
            raise RuntimeError("İndirilen sürücü paketinde kullanılabilecek `.inf` dosyası bulunamadı.")
        inject_drivers(target, extracted, recurse=True, tolerant=True, on_output=on_output, cancel_event=cancel_event)
