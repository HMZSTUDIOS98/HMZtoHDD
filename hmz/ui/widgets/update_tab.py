"""Update & System Tools status tab."""

from __future__ import annotations

import webbrowser

from PySide6.QtWidgets import (
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from hmz import __version__
from hmz.core.updater import (
    DEFAULT_UPDATE_URL,
    UpdateInfo,
    check_for_updates,
    check_system_tools,
)
from hmz.ui.assets import load_icon
from hmz.ui.widgets.log_console import LogConsole, WorkerThread


class UpdateTab(QWidget):
    """Tab for checking application updates and inspecting system deployment tools."""

    def __init__(self, console: LogConsole, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.console = console
        self._worker: WorkerThread | None = None
        self._last_release_url: str | None = None

        root = QVBoxLayout(self)
        root.setSpacing(12)

        upd_group = QGroupBox("Uygulama Güncellemesi")
        upd_form = QFormLayout(upd_group)

        self.cur_ver_label = QLabel(f"v{__version__}")
        self.cur_ver_label.setStyleSheet("font-weight: 700; color: #60a5fa;")
        upd_form.addRow("Mevcut Sürüm:", self.cur_ver_label)

        url_row = QHBoxLayout()
        self.url_edit = QLineEdit(DEFAULT_UPDATE_URL)
        self.check_btn = QPushButton(load_icon("icons/nav_update.png"), "Güncellemeleri Denetle")
        self.check_btn.setObjectName("PrimaryButton")
        url_row.addWidget(self.url_edit, 1)
        url_row.addWidget(self.check_btn)
        upd_form.addRow("Sürüm API URL:", url_row)

        self.status_label = QLabel("Henüz kontrol edilmedi.")
        upd_form.addRow("Durum:", self.status_label)

        self.notes_box = QPlainTextEdit()
        self.notes_box.setReadOnly(True)
        self.notes_box.setMaximumHeight(110)
        self.notes_box.setPlaceholderText("Sürüm notları burada görünecek...")
        upd_form.addRow("Sürüm Notları:", self.notes_box)

        self.open_release_btn = QPushButton("İndirme Sayfasını Aç")
        self.open_release_btn.setVisible(False)
        upd_form.addRow("", self.open_release_btn)
        root.addWidget(upd_group)

        tools_group = QGroupBox("Sistem Araçları Durumu (Windows Kurulum & ISO)")
        tools_layout = QVBoxLayout(tools_group)
        self.tools_form = QFormLayout()
        tools_layout.addLayout(self.tools_form)

        self.refresh_tools_btn = QPushButton("Araçları Yeniden Tara")
        tools_layout.addWidget(self.refresh_tools_btn)
        root.addWidget(tools_group)
        root.addStretch(1)

        self.check_btn.clicked.connect(self._check_updates)
        self.open_release_btn.clicked.connect(self._open_release)
        self.refresh_tools_btn.clicked.connect(self.refresh_tools)

        self.refresh_tools()

    def refresh_tools(self) -> None:
        while self.tools_form.rowCount() > 0:
            self.tools_form.removeRow(0)
        for name, status in check_system_tools().items():
            lbl = QLabel(status)
            ok = not status.startswith("Bulunamadı")
            lbl.setStyleSheet("color: #86efac;" if ok else "color: #fca5a5;")
            lbl.setWordWrap(True)
            self.tools_form.addRow(f"{name}:", lbl)

    def _check_updates(self) -> None:
        url = self.url_edit.text().strip()
        if not url:
            QMessageBox.warning(self, "Eksik Bilgi", "Lütfen geçerli bir sürüm URL'si girin.")
            return

        self.check_btn.setEnabled(False)
        self.status_label.setText("Güncellemeler denetleniyor...")
        self.console.append_log(f"[Güncelleme] Kontrol ediliyor: {url}")

        worker = WorkerThread(check_for_updates, url)
        worker.finished_ok.connect(self._on_update_result)
        worker.failed.connect(self._on_update_error)
        worker.finished.connect(lambda: self.check_btn.setEnabled(True))
        self._worker = worker
        worker.start()

    def _on_update_result(self, info: UpdateInfo) -> None:
        if info.has_update:
            self.status_label.setText(f"Yeni sürüm mevcut: v{info.latest_version}")
            self.status_label.setStyleSheet("color: #86efac; font-weight: 700;")
            self._last_release_url = info.release_url
            self.open_release_btn.setVisible(True)
        else:
            self.status_label.setText(f"Güncelsiniz (v{info.current_version})")
            self.status_label.setStyleSheet("color: #93c5fd;")
            self.open_release_btn.setVisible(False)
        self.notes_box.setPlainText(info.notes or "Sürüm notu bulunmuyor.")
        self.console.append_log(f"[Güncelleme] {self.status_label.text()}")

    def _on_update_error(self, msg: str) -> None:
        self.status_label.setText(f"Kontrol başarısız: {msg}")
        self.status_label.setStyleSheet("color: #fca5a5;")
        self.console.append_log(f"[Güncelleme Hatası] {msg}")

    def _open_release(self) -> None:
        if self._last_release_url:
            webbrowser.open(self._last_release_url)
