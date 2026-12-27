"""Application update checker, repo-locked verified Setup downloader, and system tool readiness check."""

from __future__ import annotations

import ctypes
from ctypes import wintypes
import hashlib
import json
import os
import re
import shutil
import subprocess
import tempfile
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from hmz import __version__
from hmz.core.iso_manager import find_iso_builder

DEFAULT_UPDATE_URL = "https://api.github.com/repos/HMZSTUDIOS98/HMZtoHDD/releases"
TRUSTED_RELEASE_DOWNLOAD_PREFIX = "https://github.com/HMZSTUDIOS98/HMZtoHDD/releases/download/"
_SEMVER_RE = re.compile(
    r"[vV]?(?P<core>\d+(?:\.\d+)*)(?:-(?P<pre>[0-9A-Za-z.-]+))?(?:\+[0-9A-Za-z.-]+)?"
)


@dataclass
class UpdateInfo:
    """Result of checking a remote release endpoint."""

    current_version: str
    latest_version: str
    has_update: bool
    release_url: str
    notes: str
    setup_asset_name: str = ""
    setup_download_url: str = ""
    setup_size: int = 0
    setup_sha256: str = ""
    checksum_download_url: str = ""


def parse_version(version_str: str) -> tuple[int, ...]:
    """Parse a semantic version like 'v0.2.1' into `(0, 2, 1)`."""
    cleaned = version_str.strip().lstrip("vV")
    nums = [int(p) for p in re.findall(r"\d+", cleaned)]
    return tuple(nums) if nums else (0,)


def _version_key(version_str: str) -> tuple[tuple[int, ...], int, tuple[tuple[int, int | str], ...]]:
    """Build a sortable key that follows SemVer prerelease ordering."""
    match = _SEMVER_RE.fullmatch(version_str.strip())
    if not match:
        core = parse_version(version_str)
        prerelease = None
    else:
        core = tuple(int(part) for part in match.group("core").split("."))
        prerelease = match.group("pre")

    core = core or (0,)
    while len(core) > 1 and core[-1] == 0:
        core = core[:-1]

    if prerelease is None:
        return core, 1, ()

    identifiers: list[tuple[int, int | str]] = []
    for identifier in prerelease.split("."):
        if identifier.isdigit():
            identifiers.append((0, int(identifier)))
        else:
            identifiers.append((1, identifier.lower()))
    return core, 0, tuple(identifiers)


def _release_version(release: dict[str, object]) -> str | None:
    """Read a version from a release tag, or infer it from its title."""
    tag = str(release.get("tag_name") or release.get("version") or "").strip()
    if tag and _SEMVER_RE.fullmatch(tag):
        return tag

    title = str(release.get("name") or "")
    match = re.search(r"(?i)\bv?(\d+(?:\.\d+)*)(?:[- ]?(alpha|beta|rc)(?:[.-]?(\d+))?)?", title)
    if not match:
        return None

    core, stage, stage_number = match.groups()
    if stage is None:
        stage_match = re.search(r"(?i)\b(alpha|beta|rc)(?:[. -]?(\d+))?\b", title)
        if stage_match:
            stage, stage_number = stage_match.groups()
    if stage:
        return f"{core}-{stage.lower()}" + (f".{stage_number}" if stage_number else "")
    return core


def _is_prerelease(release: dict[str, object], version: str) -> bool:
    """Treat GitHub-marked prereleases and channel-suffixed tags as prereleases."""
    return bool(release.get("prerelease")) or _version_key(version)[1] == 0


def _is_trusted_repo_asset_url(url: str) -> bool:
    """Only allow Setup/checksum download URLs from the official HMZSTUDIOS98/HMZtoHDD repository."""
    return url.startswith(TRUSTED_RELEASE_DOWNLOAD_PREFIX)


def _release_setup_asset(release: dict[str, object], version: str) -> tuple[str, str, int, str, str]:
    """Find the version-matched Setup and optional checksum assets in a release."""
    assets = release.get("assets")
    if not isinstance(assets, list):
        return "", "", 0, "", ""
    expected_name = f"HMZtoHDD-v{version.lstrip('vV')}-Setup.exe"
    asset_by_name = {
        str(asset.get("name", "")).casefold(): asset
        for asset in assets if isinstance(asset, dict)
    }
    setup = asset_by_name.get(expected_name.casefold())
    if setup is None:
        return "", "", 0, "", ""
    name = str(setup.get("name", ""))
    url = str(setup.get("browser_download_url", ""))
    size = int(setup.get("size", 0) or 0)
    digest_value = str(setup.get("digest", "") or "")
    digest_match = re.fullmatch(r"(?i)sha256:([a-f0-9]{64})", digest_value)
    digest = digest_match.group(1).lower() if digest_match else ""
    checksum = asset_by_name.get(f"{name}.sha256".casefold())
    checksum_url = str(checksum.get("browser_download_url", "")) if checksum else ""
    if not _is_trusted_repo_asset_url(url):
        return "", "", 0, "", ""
    if checksum_url and not _is_trusted_repo_asset_url(checksum_url):
        checksum_url = ""
    return name, url, size, digest, checksum_url


def _trusted_github_download(url: str) -> bool:
    parsed = urllib.parse.urlparse(url)
    if parsed.scheme.casefold() != "https":
        return False
    host = (parsed.hostname or "").casefold()
    return host in {
        "github.com", "objects.githubusercontent.com", "release-assets.githubusercontent.com",
    }


def _download_bytes(url: str, *, user_agent: str, timeout: float = 45.0) -> bytes:
    if not _is_trusted_repo_asset_url(url):
        raise RuntimeError("Release beklenmeyen bir indirme sunucusu döndürdü.")
    request = urllib.request.Request(url, headers={"User-Agent": user_agent, "Accept": "application/octet-stream"})
    with urllib.request.urlopen(request, timeout=timeout) as response:
        if not _trusted_github_download(response.geturl()):
            raise RuntimeError("İndirme GitHub dışındaki bir adrese yönlendirildi.")
        return response.read()


def verify_setup_file(setup_path: Path, expected_sha256: str) -> str:
    """Verify MZ header and SHA-256 hash of a Setup EXE on disk (prevents TOCTOU tampering)."""
    if not setup_path.is_file() or setup_path.suffix.casefold() != ".exe":
        raise FileNotFoundError(f"Güncelleme Setup dosyası bulunamadı: {setup_path}")
    if not re.fullmatch(r"[a-f0-9]{64}", expected_sha256.casefold()):
        raise ValueError("Geçerli bir SHA-256 doğrulama özeti sağlanmadı.")
    digest = hashlib.sha256()
    with setup_path.open("rb") as stream:
        header = stream.read(2)
        if header != b"MZ":
            raise RuntimeError("Setup dosyası geçerli bir Windows çalıştırılabilir (MZ) dosyası değil.")
        digest.update(header)
        while block := stream.read(1024 * 1024):
            digest.update(block)
    actual = digest.hexdigest().lower()
    if actual != expected_sha256.lower():
        raise RuntimeError(
            "Setup dosyasının SHA-256 doğrulaması başarısız! Dosya indirme sonrasında değiştirilmiş veya bozulmuş olabilir."
        )
    return actual


def resolve_expected_setup_sha256(info: UpdateInfo) -> str:
    """Obtain the authoritative 64-hex SHA-256 hash from release metadata or `.sha256` asset."""
    expected_hash = info.setup_sha256
    if not expected_hash and info.checksum_download_url:
        checksum_text = _download_bytes(
            info.checksum_download_url,
            user_agent=f"HMZtoHDD/{info.current_version}",
        ).decode("ascii", errors="replace")
        match = re.search(r"\b([a-fA-F0-9]{64})\b", checksum_text)
        if match:
            expected_hash = match.group(1).lower()
    if not re.fullmatch(r"[a-f0-9]{64}", expected_hash.casefold()):
        raise RuntimeError("Setup için SHA-256 doğrulaması yok. Release'e Setup .sha256 dosyasını da ekleyin.")
    return expected_hash.lower()


def download_update_setup(
    info: UpdateInfo,
    *,
    on_output: Callable[[str], None] | None = None,
    on_progress: Callable[[int, int, float], None] | None = None,
    cancel_event: threading.Event | None = None,
) -> tuple[Path, str]:
    """Download (or reuse verified cached) GitHub Setup asset and return `(setup_path, verified_sha256)`."""
    if not info.setup_asset_name or not info.setup_download_url:
        raise RuntimeError("Bu Release için sürümle eşleşen HMZtoHDD Setup dosyası eklenmemiş.")
    if not _is_trusted_repo_asset_url(info.setup_download_url):
        raise RuntimeError("Güvenlik engeli: Setup indirme bağlantısı resmi HMZtoHDD GitHub deposuna ait değil.")
    if Path(info.setup_asset_name).name != info.setup_asset_name or not info.setup_asset_name.casefold().endswith(".exe"):
        raise RuntimeError("Release Setup dosyasının adı güvenli değil.")

    expected_hash = resolve_expected_setup_sha256(info)

    local_app_data = os.environ.get("LOCALAPPDATA")
    destination_root = (
        Path(local_app_data) / "HMZtoHDD" / "updates"
        if local_app_data
        else Path(tempfile.gettempdir()) / "HMZtoHDD" / "updates"
    )
    destination_root.mkdir(parents=True, exist_ok=True)
    destination = destination_root / info.setup_asset_name

    # Reuse already-downloaded Setup if its SHA-256 still matches exactly
    if destination.is_file():
        try:
            verify_setup_file(destination, expected_hash)
            size = destination.stat().st_size
            if on_progress:
                on_progress(size, size, 0.0)
            if on_output:
                on_output(f"[Güncelleme] Önbellekteki Setup SHA-256 ile doğrulandı (yeniden indirilmedi): {destination.name}")
            return destination, expected_hash
        except Exception:
            destination.unlink(missing_ok=True)

    partial = destination.with_name(destination.name + ".download")
    if on_output:
        on_output(f"[Güncelleme] Setup indiriliyor ve doğrulanıyor: {info.setup_asset_name}")
    request = urllib.request.Request(
        info.setup_download_url,
        headers={"User-Agent": f"HMZtoHDD/{info.current_version}", "Accept": "application/octet-stream"},
    )
    digest = hashlib.sha256()
    downloaded = 0
    started = time.monotonic()
    try:
        with urllib.request.urlopen(request, timeout=90) as response, partial.open("wb") as output:
            if not _trusted_github_download(response.geturl()):
                raise RuntimeError("İndirme GitHub dışındaki bir adrese yönlendirildi.")
            total = info.setup_size or int(response.headers.get("Content-Length") or 0)
            while block := response.read(256 * 1024):
                if cancel_event and cancel_event.is_set():
                    raise RuntimeError("Güncelleme indirmesi kullanıcı tarafından iptal edildi.")
                output.write(block)
                digest.update(block)
                downloaded += len(block)
                if on_progress:
                    elapsed = max(0.05, time.monotonic() - started)
                    on_progress(downloaded, total, downloaded / elapsed)
        if info.setup_size and downloaded != info.setup_size:
            raise RuntimeError(f"Setup dosyasının boyutu beklenenden farklı ({downloaded} / {info.setup_size} bayt).")
        actual_hash = digest.hexdigest().lower()
        if actual_hash != expected_hash:
            raise RuntimeError("İndirilen Setup dosyasının SHA-256 doğrulaması başarısız.")
        with partial.open("rb") as stream:
            if stream.read(2) != b"MZ":
                raise RuntimeError("İndirilen dosya geçerli bir Windows Setup EXE'si değil.")
        os.replace(partial, destination)
    except Exception:
        partial.unlink(missing_ok=True)
        raise
    if on_output:
        on_output(f"[Güncelleme] SHA-256 doğrulandı: {actual_hash}")
        on_output(f"[Güncelleme] Setup hazır: {destination}")
    return destination, expected_hash


def launch_update_setup(setup_path: str | Path, *, expected_sha256: str | None = None) -> None:
    """Re-verify SHA-256 (if provided) and start the verified Setup elevated in automatic in-place update mode."""
    setup = Path(setup_path).resolve()
    if not setup.is_file() or setup.suffix.casefold() != ".exe":
        raise FileNotFoundError(f"Güncelleme Setup dosyası bulunamadı: {setup}")
    if expected_sha256 is not None:
        verify_setup_file(setup, expected_sha256)

    if os.name == "nt":
        shell32 = ctypes.WinDLL("shell32", use_last_error=True)
        shell_execute = shell32.ShellExecuteW
        shell_execute.argtypes = (
            wintypes.HWND,
            wintypes.LPCWSTR,
            wintypes.LPCWSTR,
            wintypes.LPCWSTR,
            wintypes.LPCWSTR,
            ctypes.c_int,
        )
        shell_execute.restype = ctypes.c_void_p
        result = shell_execute(
            None,
            "runas",
            str(setup),
            "/HMZUPDATE=1 /CLOSEAPPLICATIONS",
            str(setup.parent),
            1,
        )
        if not result or result <= 32:
            error_code = ctypes.get_last_error()
            if error_code == 1223:
                raise RuntimeError("Yükseltme isteği kullanıcı tarafından iptal edildi.")
            raise OSError(error_code, f"Güncelleme Setup'ı başlatılamadı (ShellExecute sonucu {result}).")
        return
    subprocess.Popen([str(setup)], cwd=str(setup.parent), close_fds=True)


def is_newer_version(latest: str, current: str = __version__) -> bool:
    """Return True if `latest` is strictly newer than `current`."""
    return _version_key(latest) > _version_key(current)


def check_for_updates(
    url: str = DEFAULT_UPDATE_URL,
    timeout: float = 8.0,
    include_prereleases: bool = _version_key(__version__)[1] == 0,
) -> UpdateInfo:
    """Fetch release JSON from the official HMZtoHDD GitHub repository and check SemVer updates."""
    parsed = urllib.parse.urlparse(url)
    if parsed.scheme.casefold() != "https" or (parsed.hostname or "").casefold() != "api.github.com":
        raise RuntimeError("Güvenlik engeli: Güncelleme kontrolü yalnızca resmi GitHub API (https://api.github.com) üzerinden yapılabilir.")

    include_prereleases = include_prereleases or _version_key(__version__)[1] == 0
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": f"HMZtoHDD/{__version__}",
            "Accept": "application/vnd.github+json",
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            data = json.loads(resp.read().decode("utf-8", errors="replace"))
    except urllib.error.HTTPError as exc:
        if exc.code == 404:
            raise RuntimeError(
                "GitHub deposu veya yayımlanmış Release bulunamadı (404). "
                "Güncelleme denetimi için Releases bölümünde en az bir sürüm yayımlanmalıdır."
            ) from exc
        raise RuntimeError(f"Güncelleme sunucusu hatası: HTTP {exc.code}") from exc
    except urllib.error.URLError as exc:
        raise RuntimeError(f"Sunucuya bağlanılamadı: {exc.reason}") from exc

    if isinstance(data, list):
        published_releases = [
            item for item in data if isinstance(item, dict) and not item.get("draft")
        ]
        normalized_url = url.rstrip("/")
        if normalized_url.endswith("/releases"):
            latest_request = urllib.request.Request(
                normalized_url + "/latest",
                headers={
                    "User-Agent": f"HMZtoHDD/{__version__}",
                    "Accept": "application/vnd.github+json",
                },
            )
            try:
                with urllib.request.urlopen(latest_request, timeout=timeout) as resp:
                    latest_release = json.loads(resp.read().decode("utf-8", errors="replace"))
                if (
                    isinstance(latest_release, dict)
                    and not latest_release.get("draft")
                    and latest_release.get("tag_name")
                ):
                    latest_tag = str(latest_release["tag_name"]).casefold()
                    if not any(str(item.get("tag_name", "")).casefold() == latest_tag for item in published_releases):
                        published_releases.append(latest_release)
            except (urllib.error.URLError, urllib.error.HTTPError, TimeoutError, json.JSONDecodeError):
                pass
        releases = [
            (item, version)
            for item in published_releases
            for version in [_release_version(item)]
            if version is not None
        ]
        if not releases:
            if published_releases:
                raise RuntimeError(
                    f"Yayımlanmış Release bulundu ancak sürüm etiketi geçerli değil. "
                    f"Etiketi v{__version__} biçiminde ayarlayın."
                )
            raise RuntimeError(
                "HMZtoHDD GitHub deposunda henüz yayımlanmış bir Release yok. "
                "Güncelleme kontrolü için Releases bölümünden en az bir sürüm yayımlayın."
            )
        available = [
            (item, version) for item, version in releases
            if include_prereleases or not _is_prerelease(item, version)
        ]
        if not available:
            raise RuntimeError(
                "Henüz kararlı sürüm yayımlanmamış. Alpha/Beta sürümlerini görmek için "
                "'Beta sürümlerini hemen almak istiyorum' seçeneğini açın."
            )
        release, latest = max(available, key=lambda pair: _version_key(pair[1]))
    elif isinstance(data, dict):
        release = data
        latest = _release_version(release)
        if latest is None:
            raise RuntimeError(
                f"Yayımlanmış Release sürüm etiketi okunamadı. Etiketi v{__version__} biçiminde ayarlayın."
            )
        if not include_prereleases and _is_prerelease(release, latest):
            raise RuntimeError(
                "Bu adreste yalnızca bir Alpha/Beta ön sürümü var. Ön sürümleri görmek için "
                "'Beta sürümlerini hemen almak istiyorum' seçeneğini açın."
            )
    else:
        raise RuntimeError("Güncelleme sunucusundan beklenmeyen yanıt alındı.")

    release_url = str(release.get("html_url") or url)
    notes = str(release.get("body") or release.get("notes") or "").strip()
    asset_name, asset_url, asset_size, setup_hash, checksum_url = _release_setup_asset(release, latest)

    return UpdateInfo(
        current_version=__version__,
        latest_version=latest.lstrip("vV"),
        has_update=is_newer_version(latest, __version__),
        release_url=release_url,
        notes=notes,
        setup_asset_name=asset_name,
        setup_download_url=asset_url,
        setup_size=asset_size,
        setup_sha256=setup_hash,
        checksum_download_url=checksum_url,
    )


def format_github_releases_markdown(releases: list[dict[str, object]], *, current_version: str = __version__) -> str:
    """Format GitHub Releases JSON entries into a clean Markdown changelog document."""
    published = [r for r in releases if isinstance(r, dict) and not r.get("draft")]
    if not published:
        return "*GitHub üzerinde henüz yayımlanmış bir sürüm notu bulunamadı.*"

    sections: list[str] = ["# HMZtoHDD — GitHub Sürüm Notları\n"]
    cur_norm = current_version.strip().lstrip("vV").casefold()
    for rel in published[:10]:
        tag = str(rel.get("tag_name") or "").strip()
        title = str(rel.get("name") or tag or "Sürüm").strip()
        pub_date = str(rel.get("published_at") or rel.get("created_at") or "")[:10]
        body = str(rel.get("body") or "").strip() or "_Bu sürüm için açıklama girilmemiş._"
        html_url = str(rel.get("html_url") or "").strip()

        badge = " `Mevcut Sürüm`" if tag.lstrip("vV").casefold() == cur_norm else ""
        date_str = f" — *{pub_date}*" if pub_date else ""
        sections.append(f"## {title}{badge}{date_str}")
        if html_url:
            sections.append(f"[GitHub Release Sayfası]({html_url})\n")
        sections.append(body + "\n\n---\n")
    return "\n".join(sections).strip() + "\n"


def fetch_github_release_notes(
    url: str = DEFAULT_UPDATE_URL,
    *,
    timeout: float = 8.0,
) -> tuple[str, str]:
    """Fetch live Markdown release notes directly from the official GitHub Releases API.

    Returns `(markdown_text, releases_page_url)`.
    """
    parsed = urllib.parse.urlparse(url)
    if parsed.scheme.casefold() != "https" or (parsed.hostname or "").casefold() != "api.github.com":
        raise RuntimeError("Sürüm notları yalnızca resmi GitHub API üzerinden çekilebilir.")

    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": f"HMZtoHDD/{__version__}",
            "Accept": "application/vnd.github+json",
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            data = json.loads(resp.read().decode("utf-8", errors="replace"))
    except urllib.error.HTTPError as exc:
        raise RuntimeError(f"GitHub sürüm notları alınamadı (HTTP {exc.code}).") from exc
    except urllib.error.URLError as exc:
        raise RuntimeError(f"GitHub sunucusuna bağlanılamadı: {exc.reason}") from exc

    releases = data if isinstance(data, list) else ([data] if isinstance(data, dict) else [])
    md = format_github_releases_markdown(releases)
    page_url = "https://github.com/HMZSTUDIOS98/HMZtoHDD/releases"
    for rel in releases:
        if isinstance(rel, dict) and not rel.get("draft") and rel.get("html_url"):
            page_url = str(rel["html_url"])
            break
    return md, page_url


def check_system_tools() -> dict[str, str]:
    """Check availability of Windows deployment tools on this machine."""
    tools: dict[str, str] = {}
    for exe in ("dism", "diskpart", "bcdboot", "reg", "robocopy", "pnputil", "chkdsk"):
        found = shutil.which(exe)
        tools[exe.upper()] = found if found else "Bulunamadı"

    iso_builder = find_iso_builder()
    tools["ISO Oluşturucu (oscdimg/xorriso)"] = (
        f"{iso_builder[0]} ({iso_builder[1]})" if iso_builder else "Bulunamadı (Windows ADK gerekli)"
    )
    return tools
