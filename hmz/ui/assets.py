"""Asset path, responsive banner, and QIcon helpers for HMZtoWindows UI."""

from __future__ import annotations

import sys
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtGui import QIcon, QPixmap, QResizeEvent
from PySide6.QtWidgets import QLabel, QSizePolicy


def asset_path(rel_path: str) -> Path:
    """Resolve an asset path relative to `assets/` in source or PyInstaller bundle."""
    base = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parents[2]))
    return base / "assets" / rel_path


def load_icon(rel_path: str) -> QIcon:
    """Load a QIcon from `assets/<rel_path>` if it exists."""
    p = asset_path(rel_path)
    return QIcon(str(p)) if p.exists() else QIcon()


class ResponsiveBanner(QLabel):
    """Banner label that scales smoothly to fit available horizontal space."""

    def __init__(self, pixmap: QPixmap, max_height: int = 84) -> None:
        super().__init__()
        self._source_pixmap = pixmap
        self._max_height = max_height
        self.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.setMinimumWidth(1)
        self.setFixedHeight(max_height)
        self._update_scaled()

    def resizeEvent(self, event: QResizeEvent) -> None:
        super().resizeEvent(event)
        self._update_scaled()

    def _update_scaled(self) -> None:
        if self._source_pixmap.isNull():
            return
        target_w = max(1, self.width())
        target_h = max(1, self._max_height)
        scaled = self._source_pixmap.scaled(
            target_w,
            target_h,
            Qt.AspectRatioMode.KeepAspectRatio,
            Qt.TransformationMode.SmoothTransformation,
        )
        self.setPixmap(scaled)


def make_banner_label(rel_path: str, height: int = 84) -> QLabel:
    """Create a responsive banner QLabel from `assets/<rel_path>`."""
    p = asset_path(rel_path)
    if p.exists():
        return ResponsiveBanner(QPixmap(str(p)), max_height=height)
    return QLabel()
