"""Main dark-themed PySide6 window for HMZtoWindows."""

from __future__ import annotations

import ctypes
import sys

from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QIcon, QPixmap
from PySide6.QtWidgets import (
    QApplication,
    QFrame,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QMainWindow,
    QPushButton,
    QScrollArea,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from hmz import __app_name__, __build__
from hmz.core.privileges import is_admin, relaunch_as_admin
from hmz.core.system_helpers import cleanup_stale_state
from hmz.ui.assets import asset_path, load_icon
from hmz.ui.widgets.about_tab import AboutTab
from hmz.ui.widgets.install_tab import InstallTab
from hmz.ui.widgets.iso_tab import IsoTab
from hmz.ui.widgets.log_console import LogConsole
from hmz.ui.widgets.offline_tab import OfflineTab
from hmz.ui.widgets.repair_tab import RepairTab
from hmz.ui.widgets.update_tab import UpdateTab

DARK_STYLESHEET = """
QMainWindow, QWidget {
    background-color: #14161b;
    color: #e6e9ef;
    font-family: "Segoe UI", sans-serif;
    font-size: 13px;
}
#Sidebar {
    background-color: #1b1e26;
    border-right: 1px solid #2a2e39;
}
#AppTitle {
    font-size: 18px;
    font-weight: 700;
    color: #60a5fa;
}
#AppSub {
    font-size: 11px;
    color: #9ca3af;
}
QListWidget#NavList {
    background-color: transparent;
    border: none;
    outline: none;
}
QListWidget#NavList QScrollBar:horizontal {
    height: 0px;
    margin: 0px;
}
QListWidget#NavList::item {
    min-height: 38px;
    padding: 9px 10px;
    border-radius: 6px;
    margin: 2px 4px;
}
QListWidget#NavList::item:selected {
    background-color: #2563eb;
    color: #ffffff;
    font-weight: 600;
}
QListWidget#NavList::item:hover:!selected {
    background-color: #262a35;
}
QGroupBox {
    border: 1px solid #2a2e39;
    border-radius: 8px;
    margin-top: 10px;
    padding: 12px;
    font-weight: 600;
    color: #93c5fd;
}
QGroupBox::title {
    subcontrol-origin: margin;
    left: 10px;
    padding: 0 6px;
}
QLineEdit, QComboBox, QPlainTextEdit, QListWidget {
    background-color: #1d2028;
    border: 1px solid #323746;
    border-radius: 6px;
    padding: 6px 8px;
    color: #e6e9ef;
}
QPushButton {
    background-color: #272b36;
    border: 1px solid #3a4050;
    border-radius: 6px;
    padding: 7px 14px;
    font-weight: 500;
}
QPushButton:hover {
    background-color: #323846;
}
QPushButton#PrimaryButton {
    background-color: #2563eb;
    border-color: #3b82f6;
    color: #ffffff;
    font-weight: 600;
}
QPushButton#PrimaryButton:hover {
    background-color: #1d4ed8;
}
QProgressBar {
    background-color: #1d2028;
    border: 1px solid #323746;
    border-radius: 6px;
    text-align: center;
    height: 20px;
}
QProgressBar::chunk {
    background-color: #2563eb;
    border-radius: 5px;
}
"""


class MainWindow(QMainWindow):
    """Main application window with sidebar navigation and shared log console."""

    def __init__(self) -> None:
        super().__init__()
        self.setWindowTitle(__app_name__)
        self.resize(1040, 740)
        self.setMinimumSize(820, 600)
        self.setStyleSheet(DARK_STYLESHEET)

        icon_file = asset_path("logo.ico")
        png_file = asset_path("logo.png")
        if icon_file.exists():
            self.setWindowIcon(QIcon(str(icon_file)))
        elif png_file.exists():
            self.setWindowIcon(QIcon(str(png_file)))

        central = QWidget()
        self.setCentralWidget(central)
        main_layout = QHBoxLayout(central)
        main_layout.setContentsMargins(0, 0, 0, 0)
        main_layout.setSpacing(0)

        sidebar = QFrame()
        sidebar.setObjectName("Sidebar")
        sidebar.setFixedWidth(300)
        side_layout = QVBoxLayout(sidebar)
        side_layout.setContentsMargins(10, 16, 10, 16)
        side_layout.setSpacing(10)

        brand_row = QHBoxLayout()
        brand_row.setSpacing(10)
        if png_file.exists():
            logo_lbl = QLabel()
            pix = QPixmap(str(png_file)).scaled(
                40,
                40,
                Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.SmoothTransformation,
            )
            logo_lbl.setPixmap(pix)
            logo_lbl.setFixedSize(40, 40)
            brand_row.addWidget(logo_lbl)

        title_col = QVBoxLayout()
        title_col.setSpacing(2)
        title = QLabel(__app_name__)
        title.setObjectName("AppTitle")
        sub = QLabel(f"NT 5.0 • Build {__build__} Alpha")
        sub.setObjectName("AppSub")
        sub.setWordWrap(True)
        title_col.addWidget(title)
        title_col.addWidget(sub)
        brand_row.addLayout(title_col, 1)
        side_layout.addLayout(brand_row)

        self.nav_list = QListWidget()
        self.nav_list.setObjectName("NavList")
        self.nav_list.setIconSize(QSize(24, 24))
        self.nav_list.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.nav_list.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self.nav_list.setTextElideMode(Qt.TextElideMode.ElideRight)
        for label, icon_rel in (
            ("HDD / SSD'ye Kur", "icons/nav_install.png"),
            ("ISO Düzenleyici", "icons/nav_iso.png"),
            ("Kurulu Windows Düzenle", "icons/nav_offline.png"),
            ("Windows Onarım", "icons/shield_admin.png"),
            ("Güncelleme & Araçlar", "icons/nav_update.png"),
            ("Hakkında", "icons/nav_about.png"),
        ):
            item = QListWidgetItem(load_icon(icon_rel), label)
            item.setToolTip(label)
            self.nav_list.addItem(item)
        self.nav_list.setCurrentRow(0)
        side_layout.addWidget(self.nav_list, 1)

        admin_ok = is_admin()
        badge_row = QHBoxLayout()
        if admin_ok:
            shield_lbl = QLabel()
            shield_pix = QPixmap(str(asset_path("icons/shield_admin.png"))).scaled(
                20, 20, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation
            )
            shield_lbl.setPixmap(shield_pix)
            badge_row.addWidget(shield_lbl)
        badge = QLabel("Yönetici Modu: AKTİF" if admin_ok else "Yönetici Modu: YOK")
        badge.setAlignment(Qt.AlignmentFlag.AlignCenter)
        badge.setStyleSheet(
            "padding: 6px; border-radius: 6px; font-weight: 600; "
            + ("background-color: #14532d; color: #86efac;" if admin_ok else "background-color: #7f1d1d; color: #fca5a5;")
        )
        badge_row.addWidget(badge, 1)
        side_layout.addLayout(badge_row)

        if not admin_ok:
            elevate_btn = QPushButton("Yönetici Olarak Başlat")
            elevate_btn.clicked.connect(self._elevate)
            side_layout.addWidget(elevate_btn)

        main_layout.addWidget(sidebar)

        right_panel = QWidget()
        right_layout = QVBoxLayout(right_panel)
        right_layout.setContentsMargins(16, 16, 16, 16)
        right_layout.setSpacing(10)

        self.console = LogConsole()
        self.stack = QStackedWidget()
        self.install_tab = InstallTab(self.console)
        self.iso_tab = IsoTab(self.console)
        self.offline_tab = OfflineTab(self.console)
        self.repair_tab = RepairTab(self.console)
        self.update_tab = UpdateTab(self.console)
        self.about_tab = AboutTab()

        self.stack.addWidget(self._wrap_scroll(self.install_tab))
        self.stack.addWidget(self._wrap_scroll(self.iso_tab))
        self.stack.addWidget(self._wrap_scroll(self.offline_tab))
        self.stack.addWidget(self._wrap_scroll(self.repair_tab))
        self.stack.addWidget(self._wrap_scroll(self.update_tab))
        self.stack.addWidget(self._wrap_scroll(self.about_tab))

        right_layout.addWidget(self.stack, 1)
        right_layout.addWidget(self.console)
        main_layout.addWidget(right_panel, 1)

        self.nav_list.currentRowChanged.connect(self.stack.setCurrentIndex)
        for msg in cleanup_stale_state():
            self.console.append_log(f"[Başlangıç] {msg}")
        self.install_tab.refresh_disks()

    @staticmethod
    def _wrap_scroll(widget: QWidget) -> QScrollArea:
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setWidget(widget)
        return scroll

    def _elevate(self) -> None:
        if relaunch_as_admin():
            QApplication.quit()


def run_app() -> int:
    if sys.platform == "win32":
        try:
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("HMZ.HMZtoWindows.App")
        except Exception:
            pass

    app = QApplication(sys.argv)
    icon_file = asset_path("logo.ico")
    if icon_file.exists():
        app.setWindowIcon(QIcon(str(icon_file)))

    win = MainWindow()
    win.show()
    return app.exec()
