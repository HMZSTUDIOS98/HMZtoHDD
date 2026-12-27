"""Guided DISM and SFC repair for running or offline Windows installations."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtWidgets import (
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

from hmz.core.repair_manager import (
    RepairImage,
    inspect_repair_source,
    repair_boot_bcd,
    repair_windows,
    scan_repair_target,
    validate_repair_source,
)
from hmz.core.system_helpers import detect_offline_windows_drives
from hmz.ui.widgets.log_console import LogConsole, WorkerThread


class RepairTab(QWidget):
    """Select a Windows installation, inspect health, then repair it safely."""

    def __init__(self, console: LogConsole, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.console = console
        self._worker: WorkerThread | None = None
        self._target_info = None
        self._source_images: list[RepairImage] = []
        self._retry_after_source = False

        root = QVBoxLayout(self)
        root.setSpacing(12)
        root.addWidget(QLabel(
            "Windows bileşen deposunu DISM ile tarayın ve onarın; ardından SFC sistem dosyalarını kontrol edip onarsın. "
            "Kaynak ISO/WIM/ESD gerekiyorsa hedef Windows ile aynı sürüm ve mimaride olmalıdır."
        ))

        target_group = QGroupBox("1. Onarılacak Windows")
        target_form = QFormLayout(target_group)
        self.target_mode = QComboBox()
        self.target_mode.addItem("Bu bilgisayarda çalışan Windows", "online")
        self.target_mode.addItem("Başka diskteki çevrimdışı Windows", "offline")
        target_form.addRow("Hedef:", self.target_mode)
        drive_row = QHBoxLayout()
        self.drive_combo = QComboBox()
        self.drive_combo.setEditable(True)
        self.drive_combo.setPlaceholderText("Örn: W:\\ (Windows bölümünün sürücü harfi)")
        self.drive_refresh_btn = QPushButton("Algıla")
        self.drive_browse_btn = QPushButton("Klasör Seç")
        drive_row.addWidget(self.drive_combo, 1)
        drive_row.addWidget(self.drive_refresh_btn)
        drive_row.addWidget(self.drive_browse_btn)
        target_form.addRow("Çevrimdışı Windows:", drive_row)
        self.target_summary = QLabel("Hedef henüz taranmadı.")
        self.target_summary.setWordWrap(True)
        target_form.addRow("Sistem bilgisi:", self.target_summary)
        self.health_summary = QLabel("DISM sağlık taraması henüz yapılmadı.")
        self.health_summary.setWordWrap(True)
        target_form.addRow("Sağlık:", self.health_summary)
        root.addWidget(target_group)

        self.scan_btn = QPushButton("Windows'u Tanı ve DISM ile Tara")
        self.scan_btn.setObjectName("PrimaryButton")
        root.addWidget(self.scan_btn)

        source_group = QGroupBox("2. İsteğe Bağlı Onarım Kaynağı")
        source_form = QFormLayout(source_group)
        source_row = QHBoxLayout()
        self.source_edit = QLineEdit()
        self.source_edit.setPlaceholderText("Gerekirse Windows ISO / WIM / ESD seçin")
        self.source_browse_btn = QPushButton("Kaynak Seç")
        self.source_scan_btn = QPushButton("Kaynağı Tara")
        source_row.addWidget(self.source_edit, 1)
        source_row.addWidget(self.source_browse_btn)
        source_row.addWidget(self.source_scan_btn)
        source_form.addRow("Kaynak dosyası:", source_row)
        self.source_image_combo = QComboBox()
        self.source_image_combo.setEnabled(False)
        self.source_image_combo.setPlaceholderText("Önce uyumlu kaynak dosyasını tarayın")
        source_form.addRow("Windows imajı:", self.source_image_combo)
        self.source_summary = QLabel(
            "Kaynak seçmezseniz DISM yapılandırılmış onarım kaynağını kullanır. Dosya gerekirse Setup sizden uygun kaynak ister."
        )
        self.source_summary.setWordWrap(True)
        source_form.addRow("Uyumluluk:", self.source_summary)
        root.addWidget(source_group)

        self.repair_btn = QPushButton("DISM ile Onar, Ardından SFC Çalıştır")
        self.repair_btn.setObjectName("PrimaryButton")
        self.repair_btn.setEnabled(False)
        root.addWidget(self.repair_btn)

        bcd_group = QGroupBox("3. Hızlı Önyükleme (BCD / EFI) Onarımı")
        bcd_form = QFormLayout(bcd_group)
        bcd_row = QHBoxLayout()
        self.bcd_efi_edit = QLineEdit()
        self.bcd_efi_edit.setPlaceholderText("EFI/Boot harfi (isteğe bağlı, ör. S)")
        self.bcd_efi_edit.setMaxLength(3)
        self.bcd_fw_combo = QComboBox()
        self.bcd_fw_combo.addItems(["UEFI", "BIOS", "ALL"])
        self.bcd_repair_btn = QPushButton("Önyüklemeyi (BCD) Onar")
        bcd_row.addWidget(self.bcd_efi_edit, 1)
        bcd_row.addWidget(self.bcd_fw_combo)
        bcd_row.addWidget(self.bcd_repair_btn)
        bcd_form.addRow("EFI/Boot Hedefi:", bcd_row)
        root.addWidget(bcd_group)
        root.addStretch(1)

        self.target_mode.currentIndexChanged.connect(self._mode_changed)
        self.drive_refresh_btn.clicked.connect(self._refresh_offline_drives)
        self.drive_browse_btn.clicked.connect(self._pick_drive)
        self.source_browse_btn.clicked.connect(self._pick_source)
        self.source_scan_btn.clicked.connect(self._scan_source)
        self.scan_btn.clicked.connect(self._scan_target)
        self.repair_btn.clicked.connect(self._start_repair)
        self.bcd_repair_btn.clicked.connect(self._start_bcd_repair)
        self._refresh_offline_drives()
        self._mode_changed()

    def _refresh_offline_drives(self) -> None:
        current = self.drive_combo.currentText().strip()
        self.drive_combo.clear()
        for drv in detect_offline_windows_drives():
            self.drive_combo.addItem(drv)
        if current:
            self.drive_combo.setCurrentText(current)

    def _mode_changed(self) -> None:
        offline = self.target_mode.currentData() == "offline"
        self.drive_combo.setEnabled(offline)
        self.drive_refresh_btn.setEnabled(offline)
        self.drive_browse_btn.setEnabled(offline)
        self._target_info = None
        self.repair_btn.setEnabled(False)
        self.target_summary.setText("Hedef henüz taranmadı.")
        self.health_summary.setText("DISM sağlık taraması henüz yapılmadı.")
        if self._source_images:
            self._show_source_images(self._source_images)

    def _target_drive(self) -> str | None:
        if self.target_mode.currentData() == "online":
            return None
        drive = self.drive_combo.currentText().strip()
        if not drive:
            QMessageBox.warning(self, "Windows sürücüsü gerekli", "Çevrimdışı Windows'un sürücü harfini seçin.")
            return ""
        return drive

    def _pick_drive(self) -> None:
        path = QFileDialog.getExistingDirectory(self, "Çevrimdışı Windows'un kök klasörünü seçin")
        if path:
            self.drive_combo.setCurrentText(path)

    def _pick_source(self) -> bool:
        path, _ = QFileDialog.getOpenFileName(
            self,
            "Windows Onarım Kaynağı Seç",
            "",
            "Windows kaynakları (*.iso *.wim *.esd)",
        )
        if path:
            self.source_edit.setText(path)
            self._source_images = []
            self.source_image_combo.clear()
            self.source_image_combo.setEnabled(False)
            return True
        return False

    def _scan_target(self) -> None:
        if self._worker is not None and self._worker.isRunning():
            return
        drive = self._target_drive()
        if drive == "":
            return
        self.scan_btn.setEnabled(False)
        self.repair_btn.setEnabled(False)
        self.console.set_progress(10, "Windows sağlık taraması başlıyor...")

        def task():
            return scan_repair_target(drive or None, on_output=worker.log_line.emit)

        worker = WorkerThread(task)
        worker.log_line.connect(self.console.append_log)
        worker.finished_ok.connect(self._on_target_scanned)
        worker.failed.connect(self._on_error)
        worker.finished.connect(lambda: self.scan_btn.setEnabled(True))
        self._worker = worker
        worker.start()

    def _on_target_scanned(self, result) -> None:
        info, health_output = result
        self._target_info = info
        self.target_summary.setText(
            f"{info.product_name} {info.display_version} • Build {info.build} • {info.edition} • "
            f"{info.architecture} • {'çalışan Windows' if info.drive == 'online' else info.drive}"
        )
        self.health_summary.setText(health_output[-1400:].strip() or "DISM taraması tamamlandı; ayrıntılar logda.")
        self.repair_btn.setEnabled(True)
        self.console.set_progress(100, "Windows tanısı ve DISM sağlık taraması tamamlandı.")
        if self._source_images:
            self._show_source_images(self._source_images)

    def _scan_source(self) -> None:
        source = self.source_edit.text().strip()
        if not source:
            QMessageBox.warning(self, "Kaynak gerekli", "Önce bir Windows ISO, WIM veya ESD seçin.")
            return
        if self._target_info is None:
            QMessageBox.warning(self, "Önce Windows'u tara", "Onarım kaynağını eşleştirmek için önce hedef Windows'u tarayın.")
            return
        self.source_scan_btn.setEnabled(False)
        self.console.set_progress(10, "Onarım kaynağındaki Windows sürümleri taranıyor...")

        def task():
            return inspect_repair_source(source, on_output=worker.log_line.emit)

        worker = WorkerThread(task)
        worker.log_line.connect(self.console.append_log)
        worker.finished_ok.connect(self._on_source_scanned)
        worker.failed.connect(self._on_source_error)
        worker.finished.connect(lambda: self.source_scan_btn.setEnabled(True))
        self._worker = worker
        worker.start()

    def _on_source_scanned(self, images: list[RepairImage]) -> None:
        self._source_images = images
        self._show_source_images(images)
        compatible = sum(
            1 for image in images
            if self._target_info is not None and self._source_compatible(image)
        )
        self.source_summary.setText(
            f"{len(images)} imaj bulundu; hedefle uyumlu {compatible} seçenek. Uyumlu seçenek yoksa kaynağı kullanarak onarım başlatılamaz."
        )
        self.console.set_progress(100, f"{len(images)} onarım imajı tarandı; {compatible} uyumlu.")
        if self._retry_after_source:
            self._retry_after_source = False
            if compatible:
                self._start_repair()

    def _on_source_error(self, message: str) -> None:
        self._retry_after_source = False
        self._on_error(message)

    def _source_compatible(self, image: RepairImage) -> bool:
        if self._target_info is None:
            return False
        try:
            validate_repair_source(self._target_info, image)
        except ValueError:
            return False
        return True

    def _show_source_images(self, images: list[RepairImage]) -> None:
        self.source_image_combo.clear()
        if self._target_info is None:
            self.source_image_combo.addItems([image.label for image in images])
            self.source_image_combo.setEnabled(False)
            return
        compatible_images = [image for image in images if self._source_compatible(image)]
        for image in compatible_images:
            self.source_image_combo.addItem(image.label, image)
        self.source_image_combo.setEnabled(bool(compatible_images))

    def _start_repair(self) -> None:
        drive = self._target_drive()
        if drive == "":
            return
        if self._target_info is None:
            QMessageBox.warning(self, "Önce Windows'u tara", "Onarımdan önce hedef Windows'u tarayın.")
            return
        source_path = self.source_edit.text().strip() or None
        image = self.source_image_combo.currentData() if source_path else None
        if source_path and not isinstance(image, RepairImage):
            QMessageBox.warning(self, "Uyumlu imaj seçilmedi", "Kaynak dosyasını tarayıp hedefle uyumlu Windows sürümünü seçin.")
            return
        target_text = "çalışan Windows" if drive is None else f"{drive} çevrimdışı Windows'u"
        source_text = f"\nKaynak: {image.label}" if image else "\nKaynak belirtilmedi; DISM yapılandırılmış kaynağı kullanacak."
        if QMessageBox.question(
            self,
            "Windows'u Onar",
            f"{target_text} için DISM RestoreHealth çalışacak, başarılı olursa SFC /scannow devam edecek.{source_text}\n\nBaşlatılsın mı?",
        ) != QMessageBox.StandardButton.Yes:
            return
        self.repair_btn.setEnabled(False)
        self.scan_btn.setEnabled(False)
        self.console.set_busy("DISM ve SFC onarımı sürüyor...")

        def task() -> None:
            repair_windows(
                drive or None,
                source_path=source_path,
                source_index=image.index if image else None,
                on_output=worker.log_line.emit,
            )

        worker = WorkerThread(task)
        worker.log_line.connect(self.console.append_log)
        worker.finished_ok.connect(lambda _: self._repair_done())
        worker.failed.connect(self._on_repair_error)
        worker.finished.connect(lambda: (self.repair_btn.setEnabled(self._target_info is not None), self.scan_btn.setEnabled(True)))
        self._worker = worker
        worker.start()

    def _repair_done(self) -> None:
        self.console.set_progress(100, "DISM ve SFC onarımı tamamlandı.")
        QMessageBox.information(self, "Onarım Tamamlandı", "DISM onarımı ve ardından SFC taraması tamamlandı. Ayrıntıları log bölümünden inceleyin.")

    def _on_repair_error(self, message: str) -> None:
        if message.startswith("SOURCE_REQUIRED:"):
            self.console.append_log("[Onarım] Kaynak imaj gerekli; kullanıcıdan aynı sürüm/mimaride kaynak isteniyor.")
            self.console.set_progress(0, "Onarım kaynağı gerekiyor")
            answer = QMessageBox.question(
                self,
                "Windows onarım kaynağı gerekiyor",
                "DISM gerekli onarım dosyalarını bulamadı. Hedef Windows ile aynı sürüm ve mimaride bir ISO/WIM/ESD seçmek ister misiniz?",
            )
            if answer == QMessageBox.StandardButton.Yes:
                if self._pick_source():
                    self._retry_after_source = True
                    self._scan_source()
                else:
                    self._retry_after_source = False
            else:
                QMessageBox.warning(self, "Onarım kaynağı gerekli", message.partition("\n")[2])
            return
        self._on_error(message)

    def _start_bcd_repair(self) -> None:
        if self._worker is not None and self._worker.isRunning():
            return
        drive = self.drive_combo.currentText().strip()
        if not drive:
            QMessageBox.warning(
                self, "Çevrimdışı Sürücü Gerekli",
                "Önyükleme (BCD) onarımı için yukarıdan çevrimdışı Windows sürücüsünü seçin.",
            )
            return
        efi = self.bcd_efi_edit.text().strip() or None
        fw = self.bcd_fw_combo.currentText()
        if QMessageBox.question(
            self,
            "Önyükleme (BCD) Onarımı",
            f"{drive} Windows kurulumu için BCDBoot ({fw}) çalıştırılacak.\nDevam edilsin mi?",
        ) != QMessageBox.StandardButton.Yes:
            return
        self.bcd_repair_btn.setEnabled(False)
        self.console.set_busy("BCD önyükleme dosyaları onarılıyor...")

        def task() -> None:
            repair_boot_bcd(drive, efi_drive=efi, firmware=fw, on_output=worker.log_line.emit)

        worker = WorkerThread(task)
        worker.log_line.connect(self.console.append_log)
        worker.finished_ok.connect(lambda _: (
            self.console.set_progress(100, "BCD onarımı tamamlandı."),
            QMessageBox.information(self, "Tamamlandı", "Önyükleme (BCD) onarımı tamamlandı!"),
        ))
        worker.failed.connect(self._on_error)
        worker.finished.connect(lambda: self.bcd_repair_btn.setEnabled(True))
        self._worker = worker
        worker.start()

    def _on_error(self, message: str) -> None:
        self.console.append_log(f"[HATA] {message}")
        self.console.set_progress(0, "Hata oluştu")
        QMessageBox.critical(self, "Hata", message)
