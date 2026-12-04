"""Application update checker and system deployment tool readiness check."""

from __future__ import annotations

import json
import hashlib
import os
import re
import shutil
import subprocess
import tempfile
import ctypes
from ctypes import wintypes
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from pathlib import Path

from hmz import __version__
from hmz.core.iso_manager import find_iso_builder

DEFAULT_UPDATE_URL = "https://api.github.com/repos/HMZSTUDIOS98/HMZtoHDD/releases"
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

    # SemVer ignores trailing zero components for ordering (5.0.1 == 5.0.1.0).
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

    # GitHub releases may be created with a generic tag (for example ``Release``).
    # Use a version in the release title as a fallback so existing releases remain
    # checkable, while future tags should still use vX.Y.Z-channel explicitly.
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
    if not url.startswith("https://github.com/"):
        return "", "", 0, "", ""
    return name, url, size, digest, checksum_url


def _trusted_github_download(url: str) -> bool:
    host = urllib.parse.urlparse(url).hostname or ""
    return host.casefold() in {
        "github.com", "objects.githubusercontent.com", "release-assets.githubusercontent.com",
    }


def _download_bytes(url: str, *, user_agent: str, timeout: float = 45.0) -> bytes:
    if not _trusted_github_download(url):
        raise RuntimeError("Release beklenmeyen bir indirme sunucusu döndürdü.")
    request = urllib.request.Request(url, headers={"User-Agent": user_agent, "Accept": "application/octet-stream"})
    with urllib.request.urlopen(request, timeout=timeout) as response:
        if not _trusted_github_download(response.geturl()):
            raise RuntimeError("İndirme GitHub dışındaki bir adrese yönlendirildi.")
        return response.read()


def download_update_setup(info: UpdateInfo, *, on_output=None) -> Path:
    """Download the matching GitHub Setup asset and verify its SHA-256 before saving."""
    if not info.setup_asset_name or not info.setup_download_url:
        raise RuntimeError("Bu Release için sürümle eşleşen HMZtoHDD Setup dosyası eklenmemiş.")
    if Path(info.setup_asset_name).name != info.setup_asset_name or not info.setup_asset_name.casefold().endswith(".exe"):
        raise RuntimeError("Release Setup dosyasının adı güvenli değil.")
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

    local_app_data = os.environ.get("LOCALAPPDATA")
    destination_root = Path(local_app_data) / "HMZtoHDD" / "updates" if local_app_data else Path(tempfile.gettempdir()) / "HMZtoHDD" / "updates"
    destination_root.mkdir(parents=True, exist_ok=True)
    destination = destination_root / info.setup_asset_name
    partial = destination.with_name(destination.name + ".download")
    if on_output:
        on_output(f"[Güncelleme] Setup indiriliyor ve doğrulanıyor: {info.setup_asset_name}")
    request = urllib.request.Request(
        info.setup_download_url,
        headers={"User-Agent": f"HMZtoHDD/{info.current_version}", "Accept": "application/octet-stream"},
    )
    digest = hashlib.sha256()
    downloaded = 0
    try:
        if not _trusted_github_download(info.setup_download_url):
            raise RuntimeError("Release beklenmeyen bir indirme sunucusu döndürdü.")
        with urllib.request.urlopen(request, timeout=90) as response, partial.open("wb") as output:
            if not _trusted_github_download(response.geturl()):
                raise RuntimeError("İndirme GitHub dışındaki bir adrese yönlendirildi.")
            while block := response.read(1024 * 1024):
                output.write(block)
                digest.update(block)
                downloaded += len(block)
        if info.setup_size and downloaded != info.setup_size:
            raise RuntimeError(f"Setup dosyasının boyutu beklenenden farklı ({downloaded} / {info.setup_size} bayt).")
        actual_hash = digest.hexdigest()
        if actual_hash.casefold() != expected_hash.casefold():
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
    return destination


def launch_update_setup(setup_path: str | Path) -> None:
    """Start the verified Setup elevated in automatic in-place update mode."""
    setup = Path(setup_path).resolve()
    if not setup.is_file() or setup.suffix.casefold() != ".exe":
        raise FileNotFoundError(f"Güncelleme Setup dosyası bulunamadı: {setup}")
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
    """Fetch release JSON and optionally include Alpha/Beta prereleases."""
    # Development builds must always see releases marked as prereleases.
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

    # GitHub's collection endpoint can briefly omit a newly published release
    # even though /releases/latest already serves it. Merge that endpoint into
    # the collection so the updater can see a fresh Latest release immediately.
    # Keep custom endpoints untouched unless they use the standard Releases URL.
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
                # The collection response still contains usable releases; a
                # temporary failure of the supplementary endpoint is non-fatal.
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
                    "Yayımlanmış Release bulundu ancak sürüm etiketi geçerli değil. "
                    "Etiketi v5.0.6485-alpha veya v5.0.6486-beta biçiminde ayarlayın."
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
                "Yayımlanmış Release sürüm etiketi okunamadı. "
                "Etiketi v5.0.6485-alpha veya v5.0.6486-beta biçiminde ayarlayın."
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


def check_system_tools() -> dict[str, str]:
    """Check availability of Windows deployment tools on this machine."""
    tools: dict[str, str] = {}
    for exe in ("dism", "diskpart", "bcdboot", "reg", "robocopy"):
        found = shutil.which(exe)
        tools[exe.upper()] = found if found else "Bulunamadı"

    iso_builder = find_iso_builder()
    tools["ISO Oluşturucu (oscdimg/xorriso)"] = (
        f"{iso_builder[0]} ({iso_builder[1]})" if iso_builder else "Bulunamadı (Windows ADK gerekli)"
    )
    return tools
