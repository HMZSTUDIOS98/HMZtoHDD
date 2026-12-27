"""Main PySide6 window for HMZtoHDD NT 6.0 with grouped sidebar navigation and Dark/Light theme switcher."""

from __future__ import annotations

import ctypes
import sys

from PySide6.QtCore import QSettings, QSize, Qt
from PySide6.QtGui import QColor, QFont, QIcon, QPixmap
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

from hmz import __app_name__, __build__, __nt_version__
from hmz.core.privileges import is_admin, relaunch_as_admin
from hmz.core.system_helpers import cleanup_stale_state
from hmz.ui.assets import asset_path, load_icon
from hmz.ui.widgets.about_tab import AboutTab
from hmz.ui.widgets.disk_health_tab import DiskHealthTab
from hmz.ui.widgets.feedback_tab import FeedbackTab
from hmz.ui.widgets.install_tab import InstallTab
from hmz.ui.widgets.iso_tab import IsoTab
from hmz.ui.widgets.log_console import LogConsole
from hmz.ui.widgets.media_tab import MediaTab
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
    min-height: 34px;
    padding: 7px 10px;
    border-radius: 6px;
    margin: 2px 4px;
}
QListWidget#NavList::item:selected {
    background-color: #2563eb;
    color: #ffffff;
    font-weight: 600;
}
QListWidget#NavList::item:hover:!selected:!disabled {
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
QLineEdit, QComboBox, QPlainTextEdit, QTextBrowser, QListWidget, QTableWidget, QSpinBox {
    background-color: #1d2028;
    border: 1px solid #323746;
    border-radius: 6px;
    padding: 6px 8px;
    color: #e6e9ef;
}
QHeaderView::section {
    background-color: #232733;
    color: #cbd5e1;
    border: 1px solid #323746;
    padding: 5px;
    font-weight: 600;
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
#AboutHeroCard {
    background: qlineargradient(x1:0, y1:0, x2:1, y2:1, stop:0 #1b2436, stop:1 #1a1d28);
    border: 1px solid #334155;
    border-radius: 12px;
}
#HeroIconWrap {
    background-color: #141925;
    border: 1px solid #334155;
    border-radius: 14px;
}
#AboutHeroTitle {
    font-size: 22px;
    font-weight: 700;
    color: #60a5fa;
    background: transparent;
}
#AboutCard {
    background-color: #191c24;
    border: 1px solid #2a2e39;
    border-radius: 10px;
}
#AboutSectionTitle {
    font-size: 14px;
    font-weight: 700;
    color: #93c5fd;
    background: transparent;
}
#FeatureMiniCard {
    background-color: #1e222d;
    border: 1px solid #2f3545;
    border-radius: 8px;
}
#FeatureMiniTitle {
    font-size: 13px;
    font-weight: 700;
    color: #e2e8f0;
    background: transparent;
}
#AboutMuted {
    color: #94a3b8;
    background: transparent;
}
#StudioLogoBox {
    background-color: #14161f;
    border: 1px solid #4c1d95;
    border-radius: 10px;
}
#AboutHeroCard QLabel, #AboutCard QLabel, #FeatureMiniCard QLabel, #StudioLogoBox QLabel, #HeroIconWrap QLabel {
    background-color: transparent;
}
#AboutHeroCard QLabel#BadgeBlue, #BadgeBlue {
    background-color: #1e3a8a;
    color: #bfdbfe;
    border-radius: 10px;
    padding: 3px 10px;
    font-size: 11px;
    font-weight: 700;
}
#AboutHeroCard QLabel#BadgePurple, #BadgePurple {
    background-color: #4c1d95;
    color: #e9d5ff;
    border-radius: 10px;
    padding: 3px 10px;
    font-size: 11px;
    font-weight: 700;
}
#AboutHeroCard QLabel#BadgeGreen, #BadgeGreen {
    background-color: #14532d;
    color: #bbf7d0;
    border-radius: 10px;
    padding: 3px 10px;
    font-size: 11px;
    font-weight: 700;
}
"""

LIGHT_STYLESHEET = """
QMainWindow, QWidget {
    background-color: #f4f6fa;
    color: #1e293b;
    font-family: "Segoe UI", sans-serif;
    font-size: 13px;
}
#Sidebar {
    background-color: #e8edf5;
    border-right: 1px solid #cbd5e1;
}
#AppTitle {
    font-size: 18px;
    font-weight: 700;
    color: #1d4ed8;
}
#AppSub {
    font-size: 11px;
    color: #475569;
}
QListWidget#NavList {
    background-color: transparent;
    border: none;
    outline: none;
}
QListWidget#NavList::item {
    min-height: 34px;
    padding: 7px 10px;
    border-radius: 6px;
    margin: 2px 4px;
    color: #1e293b;
}
QListWidget#NavList::item:selected {
    background-color: #2563eb;
    color: #ffffff;
    font-weight: 600;
}
QListWidget#NavList::item:hover:!selected:!disabled {
    background-color: #dbe3f0;
}
QGroupBox {
    border: 1px solid #cbd5e1;
    border-radius: 8px;
    margin-top: 10px;
    padding: 12px;
    font-weight: 600;
    color: #1d4ed8;
    background-color: #ffffff;
}
QGroupBox::title {
    subcontrol-origin: margin;
    left: 10px;
    padding: 0 6px;
}
QLineEdit, QComboBox, QPlainTextEdit, QTextBrowser, QListWidget, QTableWidget, QSpinBox {
    background-color: #ffffff;
    border: 1px solid #cbd5e1;
    border-radius: 6px;
    padding: 6px 8px;
    color: #0f172a;
}
QHeaderView::section {
    background-color: #e2e8f0;
    color: #1e293b;
    border: 1px solid #cbd5e1;
    padding: 5px;
    font-weight: 600;
}
QPushButton {
    background-color: #e2e8f0;
    border: 1px solid #cbd5e1;
    border-radius: 6px;
    padding: 7px 14px;
    font-weight: 500;
    color: #0f172a;
}
QPushButton:hover {
    background-color: #cbd5e1;
}
QPushButton#PrimaryButton {
    background-color: #2563eb;
    border-color: #1d4ed8;
    color: #ffffff;
    font-weight: 600;
}
QPushButton#PrimaryButton:hover {
    background-color: #1d4ed8;
}
QProgressBar {
    background-color: #e2e8f0;
    border: 1px solid #cbd5e1;
    border-radius: 6px;
    text-align: center;
    height: 20px;
    color: #0f172a;
}
QProgressBar::chunk {
    background-color: #2563eb;
    border-radius: 5px;
}
#AboutHeroCard {
    background: qlineargradient(x1:0, y1:0, x2:1, y2:1, stop:0 #e0ecff, stop:1 #f1f5f9);
    border: 1px solid #bfdbfe;
    border-radius: 12px;
}
#HeroIconWrap {
    background-color: #ffffff;
    border: 1px solid #cbd5e1;
    border-radius: 14px;
}
#AboutHeroTitle {
    font-size: 22px;
    font-weight: 700;
    color: #1d4ed8;
    background: transparent;
}
#AboutCard {
    background-color: #ffffff;
    border: 1px solid #cbd5e1;
    border-radius: 10px;
}
#AboutSectionTitle {
    font-size: 14px;
    font-weight: 700;
    color: #1d4ed8;
    background: transparent;
}
#FeatureMiniCard {
    background-color: #f8fafc;
    border: 1px solid #e2e8f0;
    border-radius: 8px;
}
#FeatureMiniTitle {
    font-size: 13px;
    font-weight: 700;
    color: #0f172a;
    background: transparent;
}
#AboutMuted {
    color: #475569;
    background: transparent;
}
#StudioLogoBox {
    background-color: #161822;
    border: 1px solid #7e22ce;
    border-radius: 10px;
}
#AboutHeroCard QLabel, #AboutCard QLabel, #FeatureMiniCard QLabel, #StudioLogoBox QLabel, #HeroIconWrap QLabel {
    background-color: transparent;
}
#AboutHeroCard QLabel#BadgeBlue, #BadgeBlue {
    background-color: #dbeafe;
    color: #1e40af;
    border-radius: 10px;
    padding: 3px 10px;
    font-size: 11px;
    font-weight: 700;
}
#AboutHeroCard QLabel#BadgePurple, #BadgePurple {
    background-color: #f3e8ff;
    color: #6b21a8;
    border-radius: 10px;
    padding: 3px 10px;
    font-size: 11px;
    font-weight: 700;
}
#AboutHeroCard QLabel#BadgeGreen, #BadgeGreen {
    background-color: #dcfce7;
    color: #166534;
    border-radius: 10px;
    padding: 3px 10px;
    font-size: 11px;
    font-weight: 700;
}
"""


class MainWindow(QMainWindow):
    """Main application window with grouped sidebar navigation, theme switcher, and shared log console."""

    def __init__(self) -> None:
        super().__init__()
        self.settings = QSettings("HMZSTUDIOS98", "HMZtoHDD")
        self._theme = str(self.settings.value("ui/theme", "dark"))

        self.setWindowTitle(__app_name__)
        self.resize(1120, 780)
        self.setMinimumSize(880, 620)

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
        sidebar.setFixedWidth(290)
        side_layout = QVBoxLayout(sidebar)
        side_layout.setContentsMargins(10, 14, 10, 14)
        side_layout.setSpacing(8)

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
        sub = QLabel(f"{__nt_version__} • Build {__build__} Alpha")
        sub.setObjectName("AppSub")
        sub.setWordWrap(True)
        title_col.addWidget(title)
        title_col.addWidget(sub)
        brand_row.addLayout(title_col, 1)
        side_layout.addLayout(brand_row)

        self.console = LogConsole()
        self.stack = QStackedWidget()
        self.install_tab = InstallTab(self.console)
        self.media_tab = MediaTab(self.console)
        self.iso_tab = IsoTab(self.console)
        self.offline_tab = OfflineTab(self.console)
        self.disk_health_tab = DiskHealthTab(self.console)
        self.repair_tab = RepairTab(self.console)
        self.update_tab = UpdateTab(self.console)
        self.feedback_tab = FeedbackTab(self.console)
        self.about_tab = AboutTab()

        self.nav_list = QListWidget()
        self.nav_list.setObjectName("NavList")
        self.nav_list.setIconSize(QSize(22, 22))
        self.nav_list.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.nav_list.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self.nav_list.setTextElideMode(Qt.TextElideMode.ElideRight)

        nav_sections: list[tuple[str, list[tuple[str, str, QWidget]]]] = [
            (
                "KURULUM & MEDYA",
                [
                    ("HDD / SSD'ye Kur", "icons/nav_install.png", self.install_tab),
                    ("Medya Yazdır (USB / DVD)", "icons/disk_drive.png", self.media_tab),
                    ("ISO Düzenleyici", "icons/nav_iso.png", self.iso_tab),
                ],
            ),
            (
                "BAKIM & ONARIM",
                [
                    ("Kurulu Windows Düzenle", "icons/nav_offline.png", self.offline_tab),
                    ("Disk Sağlığı & Onarım", "icons/disk_drive.png", self.disk_health_tab),
                    ("Windows Onarım", "icons/shield_admin.png", self.repair_tab),
                ],
            ),
            (
                "UYGULAMA",
                [
                    ("Güncelleme & Araçlar", "icons/nav_update.png", self.update_tab),
                    ("Geri Bildirim", "icons/nav_about.png", self.feedback_tab),
                    ("Hakkında", "icons/nav_about.png", self.about_tab),
                ],
            ),
        ]

        first_selectable_row = -1
        for section_title, entries in nav_sections:
            header_item = QListWidgetItem(section_title)
            header_item.setFlags(Qt.ItemFlag.NoItemFlags)
            hdr_font = QFont()
            hdr_font.setPointSize(8)
            hdr_font.setBold(True)
            header_item.setFont(hdr_font)
            header_item.setForeground(QColor("#64748b"))
            header_item.setData(Qt.ItemDataRole.UserRole, None)
            self.nav_list.addItem(header_item)
            for label, icon_rel, widget in entries:
                stack_index = self.stack.addWidget(self._wrap_scroll(widget))
                item = QListWidgetItem(load_icon(icon_rel), label)
                item.setToolTip(label)
                item.setData(Qt.ItemDataRole.UserRole, stack_index)
                self.nav_list.addItem(item)
                if first_selectable_row < 0:
                    first_selectable_row = self.nav_list.count() - 1

        side_layout.addWidget(self.nav_list, 1)

        self.theme_btn = QPushButton()
        self.theme_btn.clicked.connect(self.toggle_theme)
        side_layout.addWidget(self.theme_btn)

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
        right_layout.addWidget(self.stack, 1)
        right_layout.addWidget(self.console)
        main_layout.addWidget(right_panel, 1)

        self.nav_list.currentItemChanged.connect(self._on_nav_changed)
        if first_selectable_row >= 0:
            self.nav_list.setCurrentRow(first_selectable_row)

        self.apply_theme(self._theme)

        for msg in cleanup_stale_state():
            self.console.append_log(f"[Başlangıç] {msg}")
        self.install_tab.refresh_disks()

    def apply_theme(self, theme: str) -> None:
        self._theme = "light" if theme == "light" else "dark"
        self.setStyleSheet(LIGHT_STYLESHEET if self._theme == "light" else DARK_STYLESHEET)
        self.theme_btn.setText("Tema: Açık (Koyu'ya Geç)" if self._theme == "light" else "Tema: Koyu (Açık'a Geç)")
        self.settings.setValue("ui/theme", self._theme)

    def toggle_theme(self) -> None:
        self.apply_theme("light" if self._theme == "dark" else "dark")

    def _on_nav_changed(self, current: QListWidgetItem | None, _previous: QListWidgetItem | None) -> None:
        if current is None:
            return
        stack_idx = current.data(Qt.ItemDataRole.UserRole)
        if isinstance(stack_idx, int):
            self.stack.setCurrentIndex(stack_idx)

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
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("HMZ.HMZtoHDD.App")
        except Exception:
            pass

    app = QApplication(sys.argv)
    icon_file = asset_path("logo.ico")
    if icon_file.exists():
        app.setWindowIcon(QIcon(str(icon_file)))

    win = MainWindow()
    win.show()
    return app.exec()
