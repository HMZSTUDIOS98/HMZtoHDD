"""Rufus-style USB & CD/DVD Bootable Media Creator with Smart Windows ISO Analysis & SHA-256 verification."""

from __future__ import annotations

import threading
from pathlib import Path

from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QFileDialog,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from hmz.core.disk_health import get_disk_health_by_number
from hmz.core.disk_manager import DiskInfo, list_disks
from hmz.core.iso_manager import IsoInspection, inspect_iso_details
from hmz.core.media_writer import (
    OpticalDriveInfo,
    UsbWriteOptions,
    burn_iso_to_optical,
    list_optical_drives,
    write_iso_to_usb,
)
from hmz.core.system_helpers import compute_file_sha256, format_gb
from hmz.core.unattend import UnattendConfig
from hmz.ui.assets import load_icon
from hmz.ui.widgets.log_console import LogConsole, WorkerThread


class MediaTab(QWidget):
    """Create bootable USB drives or burn CD/DVD media from Windows, Linux, and other OS ISOs."""

    def __init__(self, console: LogConsole, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.console = console
        self._worker: WorkerThread | None = None
        self._cancel_event = threading.Event()
        self._usb_disks: list[DiskInfo] = []
        self._optical_drives: list[OpticalDriveInfo] = []
        self._inspection: IsoInspection | None = None

        root = QVBoxLayout(self)
        root.setSpacing(12)

        # 1. ISO Selection + Smart Inspection + SHA-256 Verification
        iso_group = QGroupBox("1. İşletim Sistemi ISO Seçimi & Akıllı Analiz (Windows / Linux / Diğer)")
        iso_form = QFormLayout(iso_group)
        iso_row = QHBoxLayout()
        self.iso_edit = QLineEdit()
        self.iso_edit.setPlaceholderText("Windows, Ubuntu, Fedora, Debian vb. .iso dosyasını seçin...")
        self.iso_browse_btn = QPushButton("ISO Seç")
        self.iso_analyze_btn = QPushButton(load_icon("icons/nav_iso.png"), "ISO'yu Analiz Et")
        self.iso_analyze_btn.setObjectName("PrimaryButton")
        iso_row.addWidget(self.iso_edit, 1)
        iso_row.addWidget(self.iso_browse_btn)
        iso_row.addWidget(self.iso_analyze_btn)
        iso_form.addRow("ISO Dosyası:", iso_row)

        self.analysis_label = QLabel("ISO henüz analiz edilmedi. Seçilen ISO'nun işletim sistemi türü ve öneriler burada gösterilir.")
        self.analysis_label.setWordWrap(True)
        self.analysis_label.setStyleSheet("color: #93c5fd;")
        iso_form.addRow("Analiz & Öneri:", self.analysis_label)

        sha_row = QHBoxLayout()
        self.sha_expected_edit = QLineEdit()
        self.sha_expected_edit.setPlaceholderText("İsteğe bağlı: karşılaştırılacak resmi SHA-256 özeti")
        self.sha_calc_btn = QPushButton("SHA-256 Hesapla / Doğrula")
        sha_row.addWidget(self.sha_expected_edit, 1)
        sha_row.addWidget(self.sha_calc_btn)
        iso_form.addRow("ISO Doğrulama:", sha_row)
        self.sha_result_label = QLabel("")
        self.sha_result_label.setWordWrap(True)
        self.sha_result_label.setVisible(False)
        iso_form.addRow("", self.sha_result_label)
        root.addWidget(iso_group)

        # 2. Target Media Selector (USB vs CD/DVD)
        target_group = QGroupBox("2. Hedef Medya (USB Bellek veya CD / DVD)")
        target_form = QFormLayout(target_group)

        self.media_mode_combo = QComboBox()
        self.media_mode_combo.addItem("USB Bellek / Harici Sürücüye Yazdır (Rufus Tarzı)", "usb")
        self.media_mode_combo.addItem("CD / DVD / Blu-ray Diskine Yazdır (Windows IMAPI2)", "optical")
        target_form.addRow("Medya Türü:", self.media_mode_combo)

        # USB Controls
        self.usb_panel = QWidget()
        usb_form = QFormLayout(self.usb_panel)
        usb_form.setContentsMargins(0, 0, 0, 0)
        usb_row = QHBoxLayout()
        self.usb_combo = QComboBox()
        self.show_all_disks_chk = QCheckBox("Tüm harici diskleri göster")
        self.refresh_usb_btn = QPushButton("USB Yenile")
        usb_row.addWidget(self.usb_combo, 1)
        usb_row.addWidget(self.show_all_disks_chk)
        usb_row.addWidget(self.refresh_usb_btn)
        usb_form.addRow("Hedef USB:", usb_row)

        opts_row = QHBoxLayout()
        self.scheme_combo = QComboBox()
        self.scheme_combo.addItems(["GPT (UEFI)", "MBR (BIOS / UEFI-CSM)"])
        self.fs_combo = QComboBox()
        self.fs_combo.addItems(["FAT32 (4 GB+ otomatik .swm bölme)", "NTFS", "exFAT"])
        self.write_mode_combo = QComboBox()
        self.write_mode_combo.addItem("ISO Dosya Modu (Önerilen — Windows & UEFI)", "iso")
        self.write_mode_combo.addItem("DD Ham İmaj Modu (Hibrit Linux ISO'ları)", "dd")
        opts_row.addWidget(self.scheme_combo)
        opts_row.addWidget(self.fs_combo)
        opts_row.addWidget(self.write_mode_combo)
        usb_form.addRow("Biçim & Mod:", opts_row)

        self.label_edit = QLineEdit("HMZ_MEDIA")
        self.label_edit.setMaxLength(32)
        usb_form.addRow("Birim Etiketi:", self.label_edit)
        target_form.addRow(self.usb_panel)

        # Optical CD/DVD Controls
        self.optical_panel = QWidget()
        opt_form = QFormLayout(self.optical_panel)
        opt_form.setContentsMargins(0, 0, 0, 0)
        opt_row = QHBoxLayout()
        self.optical_combo = QComboBox()
        self.refresh_opt_btn = QPushButton("CD/DVD Sürücülerini Tara")
        opt_row.addWidget(self.optical_combo, 1)
        opt_row.addWidget(self.refresh_opt_btn)
        opt_form.addRow("Optik Yazıcı:", opt_row)
        self.eject_chk = QCheckBox("Yazdırma bitince CD/DVD kapağını otomatik çıkar")
        self.eject_chk.setChecked(True)
        opt_form.addRow("", self.eject_chk)
        self.optical_panel.setVisible(False)
        target_form.addRow(self.optical_panel)
        root.addWidget(target_group)

        # 3. Rufus-style Windows 11/10 User Experience Suggestions
        self.wue_group = QGroupBox("3. Windows ISO Önerileri (Rufus Tarzı Özelleştirme — Yalnızca Windows + ISO Modu)")
        wue_layout = QVBoxLayout(self.wue_group)
        self.chk_wue_enable = QCheckBox("Medyaya Windows özelleştirme yanıt dosyası (autounattend.xml) ekle")
        self.chk_wue_hw = QCheckBox("Windows 11 donanım gereksinimlerini kaldır (4 GB+ RAM, Secure Boot ve TPM 2.0)")
        self.chk_wue_msa = QCheckBox("Çevrimiçi Microsoft Hesabı zorunluluğunu kaldır (BypassNRO)")
        self.chk_wue_oobe = QCheckBox("Veri toplama / gizlilik sorularını ve OOBE ekranlarını atla")
        self.chk_wue_bitlocker = QCheckBox("BitLocker otomatik cihaz şifrelemesini devre dışı bırak")
        for chk in (self.chk_wue_enable, self.chk_wue_hw, self.chk_wue_msa, self.chk_wue_oobe, self.chk_wue_bitlocker):
            wue_layout.addWidget(chk)

        user_row = QHBoxLayout()
        user_row.addWidget(QLabel("İsteğe bağlı yerel kullanıcı adı:"))
        self.wue_user_edit = QLineEdit()
        self.wue_user_edit.setPlaceholderText("Boş bırakılırsa Windows kurulumda sorar (ör. Admin)")
        user_row.addWidget(self.wue_user_edit, 1)
        wue_layout.addLayout(user_row)
        root.addWidget(self.wue_group)

        # Start button
        btn_row = QHBoxLayout()
        btn_row.addStretch(1)
        self.write_btn = QPushButton(load_icon("icons/disk_drive.png"), "Medyayı Yazdırmaya Başla")
        self.write_btn.setObjectName("PrimaryButton")
        btn_row.addWidget(self.write_btn)
        root.addLayout(btn_row)
        root.addStretch(1)

        self.iso_browse_btn.clicked.connect(self._browse_iso)
        self.iso_analyze_btn.clicked.connect(self._analyze_iso)
        self.sha_calc_btn.clicked.connect(self._calc_sha256)
        self.media_mode_combo.currentIndexChanged.connect(self._on_mode_changed)
        self.refresh_usb_btn.clicked.connect(self.refresh_usb_disks)
        self.show_all_disks_chk.toggled.connect(self.refresh_usb_disks)
        self.refresh_opt_btn.clicked.connect(self.refresh_optical_drives)
        self.write_mode_combo.currentIndexChanged.connect(self._update_wue_state)
        self.write_btn.clicked.connect(self._start_write)

        self._update_wue_state()
        self.refresh_usb_disks()

    def _is_busy(self) -> bool:
        return self._worker is not None and self._worker.isRunning()

    def _on_mode_changed(self) -> None:
        is_usb = self.media_mode_combo.currentData() == "usb"
        self.usb_panel.setVisible(is_usb)
        self.optical_panel.setVisible(not is_usb)
        self._update_wue_state()
        if not is_usb and not self._optical_drives:
            self.refresh_optical_drives()

    def _update_wue_state(self) -> None:
        is_usb = self.media_mode_combo.currentData() == "usb"
        is_iso_mode = self.write_mode_combo.currentData() == "iso"
        is_win = self._inspection.is_windows if self._inspection else True
        self.wue_group.setEnabled(is_usb and is_iso_mode and is_win)

    def _browse_iso(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "İşletim Sistemi ISO Seç", "", "ISO Dosyaları (*.iso)")
        if path:
            self.iso_edit.setText(path)
            self._inspection = None
            self.sha_result_label.setVisible(False)
            self._analyze_iso()

    def _analyze_iso(self) -> None:
        if self._is_busy():
            return
        iso_text = self.iso_edit.text().strip()
        if not iso_text or not Path(iso_text).is_file():
            QMessageBox.warning(self, "ISO Gerekli", "Lütfen geçerli bir `.iso` dosyası seçin.")
            return
        self.iso_analyze_btn.setEnabled(False)
        self.console.set_busy("ISO içeriği ve işletim sistemi türü analiz ediliyor...")

        def _task() -> IsoInspection:
            return inspect_iso_details(iso_text, on_output=worker.log_line.emit)

        worker = WorkerThread(_task)
        worker.log_line.connect(self.console.append_log)
        worker.finished_ok.connect(self._on_iso_analyzed)
        worker.failed.connect(self._on_error)
        worker.finished.connect(lambda: self.iso_analyze_btn.setEnabled(True))
        self._worker = worker
        worker.start()

    def _on_iso_analyzed(self, info: IsoInspection) -> None:
        self._inspection = info
        lines = [
            f"Tespit: {info.os_kind} • Boyut: {format_gb(info.iso_size_bytes)} • "
            f"UEFI: {'Var' if info.has_efi_boot else 'Yok'} • BIOS: {'Var' if info.has_bios_boot else 'Yok'}"
        ]
        if info.editions:
            lines.append(f"Sürümler ({len(info.editions)}): " + ", ".join(e.name for e in info.editions[:4]) + ("..." if len(info.editions) > 4 else ""))
        for rec in info.recommendations:
            lines.append("• " + rec)
        self.analysis_label.setText("\n".join(lines))

        if info.is_windows_11:
            self.chk_wue_enable.setChecked(True)
            self.chk_wue_hw.setChecked(True)
            self.chk_wue_msa.setChecked(True)
            self.chk_wue_oobe.setChecked(True)
            self.chk_wue_bitlocker.setChecked(True)
            self.write_mode_combo.setCurrentIndex(0)
        elif info.is_windows:
            self.chk_wue_enable.setChecked(False)
            self.chk_wue_hw.setChecked(False)
            self.chk_wue_msa.setChecked(True)
            self.chk_wue_oobe.setChecked(True)
            self.write_mode_combo.setCurrentIndex(0)
        elif info.os_kind == "Linux":
            self.chk_wue_enable.setChecked(False)
            self.write_mode_combo.setCurrentIndex(1)  # Suggest DD mode for hybrid Linux ISOs

        if not info.has_efi_boot:
            self.scheme_combo.setCurrentIndex(1)
        self._update_wue_state()
        self.console.set_progress(100, f"ISO analizi tamamlandı ({info.os_kind}).")

    def _calc_sha256(self) -> None:
        if self._is_busy():
            return
        iso_text = self.iso_edit.text().strip()
        if not iso_text or not Path(iso_text).is_file():
            QMessageBox.warning(self, "ISO Gerekli", "Önce doğrulamak istediğiniz ISO dosyasını seçin.")
            return
        self._cancel_event.clear()
        self.sha_calc_btn.setEnabled(False)
        self.console.set_cancel_handler(self._cancel_event.set)
        self.console.set_progress(0, "ISO SHA-256 hesaplanıyor...")

        def _task() -> str:
            return compute_file_sha256(
                iso_text,
                on_progress=lambda p: worker.progress.emit(p),
                cancel_event=self._cancel_event,
            )

        worker = WorkerThread(_task)
        worker.progress.connect(lambda p: self.console.set_progress(p, f"SHA-256 hesaplanıyor... %{p:.0f}"))
        worker.finished_ok.connect(self._on_sha_ready)
        worker.failed.connect(self._on_error)
        worker.finished.connect(lambda: (self.console.set_cancel_handler(None), self.sha_calc_btn.setEnabled(True)))
        self._worker = worker
        worker.start()

    def _on_sha_ready(self, actual: str) -> None:
        expected = self.sha_expected_edit.text().strip().lower()
        self.sha_result_label.setVisible(True)
        if expected:
            if actual == expected:
                self.sha_result_label.setText(f"[EŞLEŞTİ] SHA-256 doğrulandı: {actual}")
                self.sha_result_label.setStyleSheet("color: #86efac; font-weight: 700;")
            else:
                self.sha_result_label.setText(f"[UYUŞMUYOR!] Hesaplanan: {actual}")
                self.sha_result_label.setStyleSheet("color: #fca5a5; font-weight: 700;")
        else:
            self.sha_result_label.setText(f"SHA-256: {actual}")
            self.sha_result_label.setStyleSheet("color: #93c5fd;")
        self.console.append_log(f"[SHA-256] {actual}")
        self.console.set_progress(100, "SHA-256 hesaplandı.")

    def refresh_usb_disks(self) -> None:
        if self._is_busy():
            return
        self.refresh_usb_btn.setEnabled(False)
        include_all = self.show_all_disks_chk.isChecked()

        def _task() -> list[DiskInfo]:
            disks = list_disks()
            return [
                d for d in disks
                if not d.is_system and not d.is_boot and (include_all or d.is_usb)
            ]

        worker = WorkerThread(_task)
        worker.finished_ok.connect(self._on_usb_loaded)
        worker.failed.connect(self._on_error)
        worker.finished.connect(lambda: self.refresh_usb_btn.setEnabled(True))
        self._worker = worker
        worker.start()

    def _on_usb_loaded(self, disks: list[DiskInfo]) -> None:
        self._usb_disks = disks
        self.usb_combo.clear()
        for d in disks:
            self.usb_combo.addItem(d.display_label)
        if not disks:
            self.usb_combo.addItem("USB bellek bulunamadı (takıp 'USB Yenile' butonuna basın)")

    def refresh_optical_drives(self) -> None:
        if self._is_busy():
            return
        self.refresh_opt_btn.setEnabled(False)
        worker = WorkerThread(list_optical_drives)
        worker.finished_ok.connect(self._on_optical_loaded)
        worker.failed.connect(self._on_error)
        worker.finished.connect(lambda: self.refresh_opt_btn.setEnabled(True))
        self._worker = worker
        worker.start()

    def _on_optical_loaded(self, drives: list[OpticalDriveInfo]) -> None:
        self._optical_drives = drives
        self.optical_combo.clear()
        for drv in drives:
            self.optical_combo.addItem(drv.display_label, drv.unique_id)
        if not drives:
            self.optical_combo.addItem("CD/DVD yazıcı sürücü bulunamadı", "")

    def _start_write(self) -> None:
        if self._is_busy():
            return
        iso_text = self.iso_edit.text().strip()
        if not iso_text or not Path(iso_text).is_file():
            QMessageBox.warning(self, "ISO Gerekli", "Lütfen geçerli bir `.iso` dosyası seçin.")
            return

        if self.media_mode_combo.currentData() == "optical":
            uid = self.optical_combo.currentData()
            if not uid:
                QMessageBox.warning(self, "Optik Yazıcı Yok", "Önce geçerli bir CD/DVD yazıcı seçin.")
                return
            if QMessageBox.question(
                self,
                "CD / DVD Yazdırma Onayı",
                f"{Path(iso_text).name} imajı seçili CD/DVD medyasına yazdırılacak.\nDevam edilsin mi?",
            ) != QMessageBox.StandardButton.Yes:
                return
            self._cancel_event.clear()
            self.write_btn.setEnabled(False)
            self.console.set_cancel_handler(self._cancel_event.set)
            self.console.set_busy("CD/DVD yazdırılıyor (IMAPI2)...")

            def _burn() -> None:
                burn_iso_to_optical(
                    iso_text,
                    uid,
                    eject_after=self.eject_chk.isChecked(),
                    on_output=worker.log_line.emit,
                    cancel_event=self._cancel_event,
                )

            worker = WorkerThread(_burn)
            worker.log_line.connect(self.console.append_log)
            worker.finished_ok.connect(lambda _: (
                self.console.set_progress(100, "CD/DVD yazdırma tamamlandı!"),
                QMessageBox.information(self, "Başarılı", "ISO imajı CD/DVD'ye başarıyla yazdırıldı!"),
            ))
            worker.failed.connect(self._on_error)
            worker.finished.connect(self._on_write_done)
            self._worker = worker
            worker.start()
            return

        # USB write flow
        idx = self.usb_combo.currentIndex()
        if not self._usb_disks or not (0 <= idx < len(self._usb_disks)):
            QMessageBox.warning(self, "Hedef USB Yok", "Lütfen geçerli bir USB bellek seçin.")
            return
        disk = self._usb_disks[idx]

        # Pre-Flight SMART Health Shield
        health = get_disk_health_by_number(disk.number)
        health_note = ""
        if health is not None:
            temp_s = f", {health.temperature_c} °C" if health.temperature_c is not None else ""
            health_note = f"\nS.M.A.R.T. Sağlık Durumu: {health.health_status}{temp_s}"
            if health.is_risky:
                health_note += "\n⚠ DİKKAT: Bu diskte S.M.A.R.T. uyarısı tespit edildi!"

        scheme = "GPT" if "GPT" in self.scheme_combo.currentText() else "MBR"
        fs = self.fs_combo.currentText().split()[0].upper()
        w_mode = self.write_mode_combo.currentData()

        unattend = None
        if self.wue_group.isEnabled() and self.chk_wue_enable.isChecked():
            unattend = UnattendConfig(
                username=self.wue_user_edit.text().strip(),
                password="",
                bypass_win11_checks=self.chk_wue_hw.isChecked(),
                bypass_msa=self.chk_wue_msa.isChecked(),
                skip_oobe=self.chk_wue_oobe.isChecked(),
                disable_bitlocker=self.chk_wue_bitlocker.isChecked(),
            )

        msg = (
            f"ISO: {Path(iso_text).name}\n"
            f"Hedef: {disk.display_label}{health_note}\n"
            f"Mod: {'DD (Ham İmaj)' if w_mode == 'dd' else f'ISO ({scheme} / {fs})'}\n\n"
            "DİKKAT: Seçili USB diskteki TÜM VERİLER SİLİNECEKTİR! Devam edilsin mi?"
        )
        if QMessageBox.question(self, "USB Medya Yazdırma Onayı", msg) != QMessageBox.StandardButton.Yes:
            return

        opts = UsbWriteOptions(
            iso_path=Path(iso_text),
            target_disk=disk,
            partition_scheme=scheme,
            filesystem=fs,
            write_mode=w_mode,
            volume_label=self.label_edit.text().strip() or "HMZ_MEDIA",
            unattend=unattend,
            allow_non_usb=self.show_all_disks_chk.isChecked(),
        )
        self._cancel_event.clear()
        self.write_btn.setEnabled(False)
        self.console.set_cancel_handler(self._cancel_event.set)
        self.console.set_progress(0, "USB kurulum medyası yazdırılıyor...")

        def _usb_task() -> None:
            write_iso_to_usb(
                opts,
                on_output=worker.log_line.emit,
                on_progress=lambda p: worker.progress.emit(p),
                cancel_event=self._cancel_event,
            )

        worker = WorkerThread(_usb_task)
        worker.log_line.connect(self.console.append_log)
        worker.progress.connect(lambda p: self.console.set_progress(p, f"USB yazdırılıyor... %{p:.1f}"))
        worker.finished_ok.connect(lambda _: (
            self.console.set_progress(100, "USB medyası hazır!"),
            QMessageBox.information(self, "Başarılı", "Önyüklenebilir USB kurulum medyası başarıyla oluşturuldu!"),
        ))
        worker.failed.connect(self._on_error)
        worker.finished.connect(self._on_write_done)
        self._worker = worker
        worker.start()

    def _on_write_done(self) -> None:
        self.console.set_cancel_handler(None)
        self.write_btn.setEnabled(True)

    def _on_error(self, msg: str) -> None:
        self.console.append_log(f"[HATA] {msg}")
        self.console.set_progress(0, "Hata oluştu")
        QMessageBox.critical(self, "Hata", msg)
