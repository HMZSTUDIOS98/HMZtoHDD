"""Application update checker and system deployment tool readiness check."""

from __future__ import annotations

import json
import re
import shutil
import urllib.error
import urllib.request
from dataclasses import dataclass

from hmz import __version__
from hmz.core.iso_manager import find_iso_builder

DEFAULT_UPDATE_URL = "https://api.github.com/repos/hmz/HMZtoWindows/releases/latest"


@dataclass
class UpdateInfo:
    """Result of checking a remote release endpoint."""

    current_version: str
    latest_version: str
    has_update: bool
    release_url: str
    notes: str


def parse_version(version_str: str) -> tuple[int, ...]:
    """Parse a semantic version like 'v0.2.1' into `(0, 2, 1)`."""
    cleaned = version_str.strip().lstrip("vV")
    nums = [int(p) for p in re.findall(r"\d+", cleaned)]
    return tuple(nums) if nums else (0,)


def is_newer_version(latest: str, current: str = __version__) -> bool:
    """Return True if `latest` is strictly newer than `current`."""
    return parse_version(latest) > parse_version(current)


def check_for_updates(url: str = DEFAULT_UPDATE_URL, timeout: float = 8.0) -> UpdateInfo:
    """Fetch release JSON from `url` and compare against `__version__`."""
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": f"HMZtoWindows/{__version__}",
            "Accept": "application/vnd.github+json",
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            data = json.loads(resp.read().decode("utf-8", errors="replace"))
    except urllib.error.HTTPError as exc:
        if exc.code == 404:
            raise RuntimeError("Uzak sürüm deposu bulunamadı (404). URL'yi kontrol edin.") from exc
        raise RuntimeError(f"Güncelleme sunucusu hatası: HTTP {exc.code}") from exc
    except urllib.error.URLError as exc:
        raise RuntimeError(f"Sunucuya bağlanılamadı: {exc.reason}") from exc

    latest = str(data.get("tag_name") or data.get("version") or __version__)
    release_url = str(data.get("html_url") or url)
    notes = str(data.get("body") or data.get("notes") or "").strip()

    return UpdateInfo(
        current_version=__version__,
        latest_version=latest.lstrip("vV"),
        has_update=is_newer_version(latest, __version__),
        release_url=release_url,
        notes=notes,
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
