"""About tab for HMZtoWindows."""

from __future__ import annotations

import platform
import sys
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import (
    QDialog,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QPlainTextEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from hmz import __app_name__, __build__, __nt_version__, __version__
from hmz.ui.assets import asset_path


class AboutTab(QWidget):
    """Displays application logo, version, features, and environment info."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        root = QVBoxLayout(self)
        root.setSpacing(14)

        header_box = QGroupBox()
        header_layout = QHBoxLayout(header_box)
        header_layout.setSpacing(16)

        png_path = asset_path("logo.png")
        if png_path.exists():
            logo_lbl = QLabel()
            pix = QPixmap(str(png_path)).scaled(
                88,
                88,
                Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.SmoothTransformation,
            )
            logo_lbl.setPixmap(pix)
            logo_lbl.setFixedSize(88, 88)
            header_layout.addWidget(logo_lbl)

        info_col = QVBoxLayout()
        title = QLabel(f"{__app_name__} — {__nt_version__} Build {__build__} Alpha")
        title.setStyleSheet("font-size: 20px; font-weight: 700; color: #60a5fa;")
        desc = QLabel(
            f"Sürüm: v{__version__} • Erken erişim test sürümü.\n"
            "Ücretsiz ve açık kaynaklı WinToHDD alternatifi.\n"
            "USB/DVD olmadan doğrudan HDD/SSD'ye Windows kurulumu, "
            "ISO düzenleme (autounattend.xml) ve offline sistem özelleştirme aracı."
        )
        desc.setWordWrap(True)
        info_col.addWidget(title)
        info_col.addWidget(desc)
        header_layout.addLayout(info_col, 1)
        root.addWidget(header_box)

        feat_group = QGroupBox("Neler Yapabilir?")
        feat_layout = QVBoxLayout(feat_group)
        features = [
            "• ISO / WIM / ESD içindeki Windows sürümlerini okuyup doğrudan hedef diske kurar.",
            "• Sistem diski silme koruması ile yanlışlıkla aktif Windows diskini silmeyi engeller.",
            "• TPM 2.0, Secure Boot, RAM ve Microsoft Hesabı bypass içeren autounattend.xml üretir.",
            "• Kurulu (offline) Windows'a .inf sürücü ekler, Registry ayarları uygular ve bloatware temizler.",
        ]
        for line in features:
            lbl = QLabel(line)
            lbl.setWordWrap(True)
            feat_layout.addWidget(lbl)
        root.addWidget(feat_group)

        env_group = QGroupBox("Ortam Bilgileri")
        env_form = QFormLayout(env_group)
        env_form.addRow("Python Sürümü:", QLabel(platform.python_version()))
        env_form.addRow("İşletim Sistemi:", QLabel(f"{platform.system()} {platform.release()} ({platform.machine()})"))
        env_form.addRow("Çalışma Modu:", QLabel("Derlenmiş EXE" if getattr(sys, "frozen", False) else "Python Kaynak Kodu"))
        env_form.addRow("Lisans:", QLabel("GNU GPL v3.0"))
        root.addWidget(env_group)

        btn_row = QHBoxLayout()
        self.eula_btn = QPushButton("Kullanıcı Sözleşmesi (EULA) ve Haklar")
        self.gpl_btn = QPushButton("GNU GPL v3.0 Lisansını Oku")
        btn_row.addWidget(self.eula_btn)
        btn_row.addWidget(self.gpl_btn)
        btn_row.addStretch(1)
        root.addLayout(btn_row)
        root.addStretch(1)

        self.eula_btn.clicked.connect(lambda: self._show_doc("Kullanıcı Sözleşmesi (EULA)", "EULA.txt"))
        self.gpl_btn.clicked.connect(lambda: self._show_doc("GNU GPL v3.0 Lisansı", "LICENSE"))

    def _show_doc(self, title: str, filename: str) -> None:
        base = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parents[3]))
        candidates = [
            base / filename,
            Path(sys.executable).resolve().parent / filename,
        ]
        target = next((p for p in candidates if p.exists()), None)
        text = target.read_text(encoding="utf-8", errors="replace") if target else f"{filename} dosyası bulunamadı."

        dlg = QDialog(self)
        dlg.setWindowTitle(title)
        dlg.resize(640, 460)
        lay = QVBoxLayout(dlg)
        view = QPlainTextEdit(text)
        view.setReadOnly(True)
        close_btn = QPushButton("Kapat")
        close_btn.clicked.connect(dlg.accept)
        lay.addWidget(view, 1)
        lay.addWidget(close_btn)
        dlg.exec()
