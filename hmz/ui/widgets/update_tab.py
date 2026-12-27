"""Update & System Tools status tab with Markdown release notes, live download speed, and TOCTOU-safe launch."""

from __future__ import annotations

import threading
from pathlib import Path
import webbrowser

from PySide6.QtCore import QEvent, QSettings, Qt, Signal
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QTextBrowser,
    QVBoxLayout,
    QWidget,
)

from hmz import __version__
from hmz.core.system_helpers import format_mb
from hmz.core.updater import (
    DEFAULT_UPDATE_URL,
    UpdateInfo,
    check_for_updates,
    check_system_tools,
    download_update_setup,
    launch_update_setup,
)
from hmz.ui.assets import load_icon
from hmz.ui.widgets.log_console import LogConsole, WorkerThread

BETA_TARGET_DATE = "15 Ocak 2027"


class UpdateTab(QWidget):
    """Tab for checking application updates (with Markdown release notes) and inspecting system tools."""

    _dl_progress = Signal(int, int, float)

    def __init__(self, console: LogConsole, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.console = console
        self._worker: WorkerThread | None = None
        self._cancel_event = threading.Event()
        self._last_release_url: str | None = None
        self._downloaded_setup_path: Path | None = None
        self._downloaded_setup_sha256: str | None = None
        self._update_download_active = False
        self.settings = QSettings("HMZSTUDIOS98", "HMZtoHDD")
        self._alpha_build = "-alpha" in __version__.casefold()
        self._development_build = any(
            channel in __version__.casefold() for channel in ("-alpha", "-beta", "-rc")
        )

        root = QVBoxLayout(self)
        root.setSpacing(12)

        upd_group = QGroupBox("Uygulama Güncellemesi (Resmi HMZtoHDD GitHub Releases)")
        upd_form = QFormLayout(upd_group)

        self.cur_ver_label = QLabel(f"v{__version__}")
        self.cur_ver_label.setStyleSheet("font-weight: 700; color: #60a5fa;")
        upd_form.addRow("Mevcut Sürüm:", self.cur_ver_label)

        self.beta_updates_check = QCheckBox("Beta sürümlerini hemen almak istiyorum")
        if self._alpha_build:
            beta_tooltip = (
                "BETAAA NE ZAMAN GELİYOR?!\n"
                f"Planlanan çıkış: {BETA_TARGET_DATE}\n"
                "Takvimleri aç: kutu Alpha aşamasında kilitli. Tıklayıp çıkış planını gör."
            )
        else:
            beta_tooltip = "Açıkken Alpha ve Beta ön sürümleri kararlı sürümden önce gösterilir."
        self.beta_updates_check.setToolTip(beta_tooltip)
        self.beta_updates_check.setChecked(
            False if self._alpha_build else
            self.settings.value("updates/include_prereleases", False, type=bool)
        )
        self.beta_updates_check.setEnabled(not self._alpha_build)
        self.beta_updates_check.toggled.connect(self._save_beta_preference)
        beta_row = QWidget()
        beta_row_layout = QVBoxLayout(beta_row)
        beta_row_layout.setContentsMargins(0, 0, 0, 0)
        beta_row_layout.setSpacing(4)
        beta_row_layout.addWidget(self.beta_updates_check)
        self.beta_info_label = QLabel()
        self.beta_info_label.setWordWrap(True)
        self.beta_info_label.setStyleSheet("color: #fbbf24; font-size: 12px;")
        self.beta_info_label.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self.beta_info_label.setVisible(False)
        beta_row_layout.addWidget(self.beta_info_label)
        beta_row.setToolTip(beta_tooltip)
        if self._alpha_build:
            self.beta_updates_check.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
            beta_row.setCursor(Qt.CursorShape.PointingHandCursor)
            beta_row.installEventFilter(self)
        self.beta_row = beta_row
        upd_form.addRow("Güncelleme Kanalı:", beta_row)

        url_row = QHBoxLayout()
        self.url_edit = QLineEdit(DEFAULT_UPDATE_URL)
        self.url_edit.setReadOnly(True)
        self.url_edit.setToolTip("Güvenlik nedeniyle güncelleme kaynağı resmi HMZtoHDD GitHub deposuna kilitlidir.")
        self.check_btn = QPushButton(load_icon("icons/nav_update.png"), "Güncellemeleri Denetle")
        self.check_btn.setObjectName("PrimaryButton")
        url_row.addWidget(self.url_edit, 1)
        url_row.addWidget(self.check_btn)
        upd_form.addRow("Resmi Sürüm API:", url_row)

        self.status_label = QLabel("Henüz kontrol edilmedi.")
        self.status_label.setWordWrap(True)
        upd_form.addRow("Durum:", self.status_label)

        # Markdown-rendered Release Notes viewer
        self.notes_box = QTextBrowser()
        self.notes_box.setReadOnly(True)
        self.notes_box.setOpenExternalLinks(True)
        self.notes_box.setMinimumHeight(140)
        self.notes_box.setMaximumHeight(240)
        self.notes_box.setMarkdown("*Sürüm notları (Markdown) denetim sonrasında burada görünecek...*")
        upd_form.addRow("Sürüm Notları (.md):", self.notes_box)

        action_row = QHBoxLayout()
        self.open_release_btn = QPushButton("İndirme Sayfasını Aç")
        self.open_release_btn.setVisible(False)
        self.install_update_btn = QPushButton("İndirilen Kurulumu Çalıştır")
        self.install_update_btn.setObjectName("PrimaryButton")
        self.install_update_btn.setVisible(False)
        action_row.addWidget(self.open_release_btn)
        action_row.addWidget(self.install_update_btn)
        action_row.addStretch(1)
        upd_form.addRow("", action_row)
        root.addWidget(upd_group)

        tools_group = QGroupBox("Sistem Araçları Durumu (Windows Kurulum, Disk & ISO)")
        tools_layout = QVBoxLayout(tools_group)
        self.tools_form = QFormLayout()
        tools_layout.addLayout(self.tools_form)

        self.refresh_tools_btn = QPushButton("Araçları Yeniden Tara")
        tools_layout.addWidget(self.refresh_tools_btn)
        root.addWidget(tools_group)
        root.addStretch(1)

        self._dl_progress.connect(self._on_download_progress)
        self.check_btn.clicked.connect(self._check_updates)
        self.open_release_btn.clicked.connect(self._open_release)
        self.install_update_btn.clicked.connect(self._launch_downloaded_setup)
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
        if self._worker is not None and self._worker.isRunning():
            return
        url = DEFAULT_UPDATE_URL
        self.url_edit.setText(url)
        self.check_btn.setEnabled(False)
        self.status_label.setText("Güncellemeler denetleniyor...")
        self.console.append_log(f"[Güncelleme] Kontrol ediliyor: {url}")

        worker = WorkerThread(
            check_for_updates,
            url,
            include_prereleases=(self._development_build or self.beta_updates_check.isChecked()),
        )
        worker.finished_ok.connect(self._on_update_result)
        worker.failed.connect(self._on_update_error)
        worker.finished.connect(self._on_update_check_finished)
        self._worker = worker
        worker.start()

    def _on_update_check_finished(self) -> None:
        if not self._update_download_active:
            self.check_btn.setEnabled(True)

    def _save_beta_preference(self, enabled: bool) -> None:
        self.settings.setValue("updates/include_prereleases", enabled)
        self.settings.sync()
        channel = "Alpha/Beta ön sürümleri" if enabled else "kararlı sürümler"
        self.console.append_log(f"[Güncelleme] Kanal tercihi: {channel}")

    def eventFilter(self, watched, event) -> bool:
        if (
            self._alpha_build
            and watched is self.beta_row
            and event.type() == QEvent.Type.MouseButtonRelease
            and event.button() == Qt.MouseButton.LeftButton
        ):
            self._show_beta_release_info()
            return True
        return super().eventFilter(watched, event)

    def _show_beta_release_info(self) -> None:
        detail = (
            f"Takvimleri aç: planlanan Beta çıkışı {BETA_TARGET_DATE}.\n\n"
            "Şu an Alpha testindeyiz; bu seçenek Beta hazır olana kadar kilitli. "
            "Test edilecek yenilikler tamamlanınca Beta sürümü GitHub Releases'te yayımlanacak."
        )
        self.beta_info_label.setText(
            f"Planlanan Beta çıkışı: {BETA_TARGET_DATE}. Yeni özellikler test edilince Releases'te yayımlanacak."
        )
        self.beta_info_label.setVisible(True)
        QMessageBox.information(self, "BETAAA NE ZAMAN GELİYOR?!", detail)

    def _on_update_result(self, info: UpdateInfo) -> None:
        if info.notes:
            self.notes_box.setMarkdown(info.notes)
        else:
            self.notes_box.setMarkdown("*Bu sürüm için sürüm notu bulunmuyor.*")

        if info.has_update:
            self.status_label.setText(f"Yeni sürüm mevcut: v{info.latest_version}")
            self.status_label.setStyleSheet("color: #86efac; font-weight: 700;")
            self._last_release_url = info.release_url
            self._downloaded_setup_path = None
            self._downloaded_setup_sha256 = None
            self.install_update_btn.setVisible(False)
            self.open_release_btn.setVisible(True)
            if info.setup_download_url:
                self._start_update_download(info)
            else:
                self.status_label.setText(
                    f"Yeni sürüm v{info.latest_version} bulundu; Release'e sürümle eşleşen Setup ve SHA-256 eklenmemiş."
                )
        else:
            self.status_label.setText(f"Güncelsiniz (v{info.current_version})")
            self.status_label.setStyleSheet("color: #93c5fd;")
            self.open_release_btn.setVisible(False)
            self.install_update_btn.setVisible(False)
        self.console.append_log(f"[Güncelleme] {self.status_label.text()}")

    def _start_update_download(self, info: UpdateInfo) -> None:
        self._update_download_active = True
        self._cancel_event.clear()
        self.check_btn.setEnabled(False)
        self.open_release_btn.setVisible(False)
        self.install_update_btn.setVisible(False)
        self.status_label.setText(f"v{info.latest_version} Setup indiriliyor ve SHA-256 doğrulanıyor...")
        self.console.set_cancel_handler(self._cancel_event.set)
        self.console.set_progress(0, f"v{info.latest_version} Setup indiriliyor...")

        def task():
            return download_update_setup(
                info,
                on_output=worker.log_line.emit,
                on_progress=lambda dl, tot, spd: self._dl_progress.emit(dl, tot, spd),
                cancel_event=self._cancel_event,
            )

        worker = WorkerThread(task)
        worker.log_line.connect(self.console.append_log)
        worker.finished_ok.connect(self._on_setup_downloaded)
        worker.failed.connect(self._on_setup_download_error)
        worker.finished.connect(self._on_setup_download_finished)
        self._worker = worker
        worker.start()

    def _on_download_progress(self, downloaded: int, total: int, speed_bps: float) -> None:
        speed_mb = speed_bps / (1024 * 1024)
        if total > 0:
            pct = min(100.0, (downloaded / total) * 100.0)
            msg = f"İndiriliyor: {format_mb(downloaded)} / {format_mb(total)} (%{pct:.0f}, {speed_mb:.1f} MB/s)"
            self.console.set_progress(pct, msg)
            self.status_label.setText(msg)
        else:
            msg = f"İndiriliyor: {format_mb(downloaded)} ({speed_mb:.1f} MB/s)"
            self.console.set_busy(msg)
            self.status_label.setText(msg)

    def _on_setup_downloaded(self, result: tuple[Path, str]) -> None:
        setup_path, verified_sha256 = result
        self._downloaded_setup_path = Path(setup_path)
        self._downloaded_setup_sha256 = verified_sha256
        self.console.set_progress(100, f"Setup doğrulandı: {self._downloaded_setup_path.name}")
        self.status_label.setText(
            f"Setup indirildi ve SHA-256 doğrulandı: {self._downloaded_setup_path.name} (Çalıştırmak için onay bekleniyor)"
        )
        self.install_update_btn.setVisible(True)
        self.open_release_btn.setVisible(bool(self._last_release_url))
        self.console.append_log(
            "[Güncelleme] Setup indirildi ve SHA-256 doğrulandı. Kullanıcı onayı ile başlatılacak."
        )
        reply = QMessageBox.question(
            self,
            "Güncelleme İndirildi",
            f"Yeni kurulum paketi indirildi ve SHA-256 ile doğrulandı:\n{self._downloaded_setup_path.name}\n\n"
            "Kurulum sihirbazı şimdi başlatılsın mı? (Uygulama kapatılıp Setup açılacaktır)",
        )
        if reply == QMessageBox.StandardButton.Yes:
            self._launch_downloaded_setup()

    def _launch_downloaded_setup(self) -> None:
        if not self._downloaded_setup_path or not self._downloaded_setup_path.is_file():
            QMessageBox.warning(self, "Dosya Bulunamadı", "İndirilen kurulum dosyası bulunamadı. Lütfen yeniden denetleyin.")
            self.install_update_btn.setVisible(False)
            return
        try:
            launch_update_setup(
                self._downloaded_setup_path,
                expected_sha256=self._downloaded_setup_sha256,
            )
        except Exception as exc:
            self.status_label.setText(f"Setup başlatılamadı: {exc}")
            self.console.append_log(f"[Güncelleme Hatası] {exc}")
            QMessageBox.critical(self, "Setup Başlatılamadı", str(exc))
            return
        QApplication.quit()

    def _on_setup_download_error(self, message: str) -> None:
        self.console.set_progress(0, "Güncelleme indirilemedi")
        self.status_label.setText(f"Setup indirilemedi/doğrulanamadı: {message}")
        self.status_label.setStyleSheet("color: #fca5a5;")
        self.open_release_btn.setVisible(True)
        self.console.append_log(f"[Güncelleme Hatası] {message}")
        QMessageBox.warning(
            self,
            "Otomatik Güncelleme Başlatılamadı",
            f"Setup indirilemedi veya doğrulanamadı:\n{message}\n\nRelease sayfasını elle açabilirsiniz.",
        )

    def _on_setup_download_finished(self) -> None:
        self._update_download_active = False
        self.console.set_cancel_handler(None)
        self.check_btn.setEnabled(True)

    def _on_update_error(self, msg: str) -> None:
        self.status_label.setText(f"Kontrol başarısız: {msg}")
        self.status_label.setStyleSheet("color: #fca5a5;")
        self.console.append_log(f"[Güncelleme Hatası] {msg}")

    def _open_release(self) -> None:
        if self._last_release_url:
            webbrowser.open(self._last_release_url)
