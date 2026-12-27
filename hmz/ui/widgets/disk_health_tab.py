"""CrystalDiskInfo-parity S.M.A.R.T. Disk Health & Disk Repair tab."""

from __future__ import annotations

import threading

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QApplication,
    QComboBox,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QMessageBox,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from hmz.core.disk_health import (
    DiskHealthInfo,
    format_crystaldiskinfo_report,
    run_chkdsk,
    run_ssd_trim,
    scan_disks_health,
)
from hmz.core.privileges import is_admin
from hmz.ui.assets import load_icon
from hmz.ui.widgets.log_console import LogConsole, WorkerThread

# CrystalDiskInfo signature status palette: Blue (Good), Yellow (Caution), Red (Bad), Gray (Unknown)
_STATUS_COLORS = {
    "İyi": ("#1d4ed8", "#dbeafe", "#38bdf8"),
    "Dikkat": ("#a16207", "#fef08a", "#facc15"),
    "Kötü": ("#b91c1c", "#fecaca", "#ef4444"),
    "Bilinmiyor": ("#475569", "#e2e8f0", "#94a3b8"),
}


class DiskHealthTab(QWidget):
    """CrystalDiskInfo-parity S.M.A.R.T. monitoring (NVMe/ATA/SAT IOCTL) and volume repair panel."""

    def __init__(self, console: LogConsole, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.console = console
        self._disks: list[DiskHealthInfo] = []
        self._selected_index: int = -1
        self._raw_decimal_mode: bool = False
        self._worker: WorkerThread | None = None
        self._cancel_event = threading.Event()

        root = QVBoxLayout(self)
        root.setSpacing(12)

        top_bar = QHBoxLayout()
        title = QLabel("Disk Sağlığı (CrystalDiskInfo Tarzı S.M.A.R.T.) & Onarım")
        title.setStyleSheet("font-size: 16px; font-weight: 700; color: #60a5fa;")
        self.copy_report_btn = QPushButton("Raporu Kopyala")
        self.copy_report_btn.setEnabled(False)
        self.refresh_btn = QPushButton(load_icon("icons/disk_drive.png"), "S.M.A.R.T. Yeniden Tara")
        self.refresh_btn.setObjectName("PrimaryButton")
        top_bar.addWidget(title, 1)
        top_bar.addWidget(self.copy_report_btn)
        top_bar.addWidget(self.refresh_btn)
        root.addLayout(top_bar)

        # Horizontal CrystalDiskInfo-style disk selector strip
        self.cards_container = QWidget()
        self.cards_layout = QHBoxLayout(self.cards_container)
        self.cards_layout.setContentsMargins(0, 0, 0, 0)
        self.cards_layout.setSpacing(8)
        self._card_buttons: list[QPushButton] = []
        root.addWidget(self.cards_container)

        # Warning banner (shown when disk is Dikkat or Kötü)
        self.warning_banner = QLabel()
        self.warning_banner.setWordWrap(True)
        self.warning_banner.setVisible(False)
        root.addWidget(self.warning_banner)

        # Main CrystalDiskInfo header panel
        summary_group = QGroupBox("Seçili Disk Bilgileri")
        summary_outer = QVBoxLayout(summary_group)
        summary_outer.setSpacing(10)

        self.model_banner = QLabel("Henüz disk taranmadı — 'S.M.A.R.T. Yeniden Tara' butonuna basın.")
        self.model_banner.setStyleSheet("font-size: 16px; font-weight: 700; color: #93c5fd;")
        summary_outer.addWidget(self.model_banner)

        summary_row = QHBoxLayout()
        summary_row.setSpacing(18)

        # Left Dual Status Tiles (exact CrystalDiskInfo Health Status + Temperature layout)
        left_badges = QVBoxLayout()
        left_badges.setSpacing(8)
        self.health_badge = QLabel("Sağlık Durumu\n—")
        self.health_badge.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.health_badge.setFixedSize(144, 82)
        self.health_badge.setStyleSheet(
            "border-radius: 8px; font-size: 14px; font-weight: 700; background-color: #334155; color: #e2e8f0;"
        )
        self.temp_badge = QLabel("Sıcaklık\n— °C")
        self.temp_badge.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.temp_badge.setFixedSize(144, 68)
        self.temp_badge.setStyleSheet(
            "border-radius: 8px; font-size: 15px; font-weight: 700; background-color: #1e293b; color: #93c5fd;"
        )
        left_badges.addWidget(self.health_badge)
        left_badges.addWidget(self.temp_badge)
        left_badges.addStretch(1)
        summary_row.addLayout(left_badges)

        # Right 2-column CrystalDiskInfo exact metadata fields
        info_left = QFormLayout()
        info_left.setSpacing(6)
        self.lbl_firmware = QLabel("—")
        self.lbl_serial = QLabel("—")
        self.lbl_interface = QLabel("—")
        self.lbl_transfer = QLabel("—")
        self.lbl_volumes = QLabel("—")
        self.lbl_standard = QLabel("—")
        self.lbl_features = QLabel("—")
        self.lbl_features.setWordWrap(True)
        info_left.addRow("Firmware:", self.lbl_firmware)
        info_left.addRow("Seri Numarası:", self.lbl_serial)
        info_left.addRow("Arayüz:", self.lbl_interface)
        info_left.addRow("Aktarım Modu:", self.lbl_transfer)
        info_left.addRow("Sürücü Harfi:", self.lbl_volumes)
        info_left.addRow("Standart:", self.lbl_standard)
        info_left.addRow("Özellikler:", self.lbl_features)
        summary_row.addLayout(info_left, 1)

        info_right = QFormLayout()
        info_right.setSpacing(6)
        self.lbl_reads = QLabel("—")
        self.lbl_writes = QLabel("—")
        self.lbl_rpm = QLabel("—")
        self.lbl_cycles = QLabel("—")
        self.lbl_poh = QLabel("—")
        self.lbl_errors = QLabel("—")
        self.lbl_probe = QLabel("—")
        info_right.addRow("Toplam Okuma (Host):", self.lbl_reads)
        info_right.addRow("Toplam Yazma (Host):", self.lbl_writes)
        info_right.addRow("Dönüş Hızı:", self.lbl_rpm)
        info_right.addRow("Açılma Sayısı:", self.lbl_cycles)
        info_right.addRow("Çalışma Saati:", self.lbl_poh)
        info_right.addRow("Okuma / Yazma Hata:", self.lbl_errors)
        info_right.addRow("Okuma Yöntemi:", self.lbl_probe)
        summary_row.addLayout(info_right, 1)

        summary_outer.addLayout(summary_row)
        root.addWidget(summary_group)

        # Detailed S.M.A.R.T. table + HEX/DEC toggle
        smart_group = QGroupBox("S.M.A.R.T. Öznitelik Tablosu")
        smart_layout = QVBoxLayout(smart_group)
        smart_bar = QHBoxLayout()
        self.smart_info_lbl = QLabel(
            "CrystalDiskInfo eşikleri: 05 / C5 / C6 >= 1 → Dikkat • SSD Ömür <= %10 → Dikkat, %0 → Kötü • Eşik Altı / NVMe Kritik Uyarı → Kötü"
        )
        self.smart_info_lbl.setWordWrap(True)
        self.smart_info_lbl.setStyleSheet("color: #94a3b8; font-size: 12px;")
        self.raw_fmt_btn = QPushButton("Ham Değer: 16'lık (HEX)")
        smart_bar.addWidget(self.smart_info_lbl, 1)
        smart_bar.addWidget(self.raw_fmt_btn)
        smart_layout.addLayout(smart_bar)

        self.smart_table = QTableWidget(0, 7)
        self.smart_table.setHorizontalHeaderLabels([
            "Durum", "ID", "Öznitelik Adı", "Güncel", "En Kötü", "Eşik", "Ham Değer"
        ])
        self.smart_table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.smart_table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.smart_table.verticalHeader().setVisible(False)
        self.smart_table.setMinimumHeight(230)
        hdr = self.smart_table.horizontalHeader()
        hdr.setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        hdr.setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        hdr.setSectionResizeMode(2, QHeaderView.ResizeMode.Stretch)
        for col in (3, 4, 5, 6):
            hdr.setSectionResizeMode(col, QHeaderView.ResizeMode.ResizeToContents)
        smart_layout.addWidget(self.smart_table)
        root.addWidget(smart_group)

        # Disk Repair & Maintenance panel
        repair_group = QGroupBox("Disk & Birim Onarım Araçları (CHKDSK / SSD TRIM)")
        repair_layout = QVBoxLayout(repair_group)
        vol_row = QHBoxLayout()
        vol_row.addWidget(QLabel("Hedef Birim:"))
        self.vol_combo = QComboBox()
        self.vol_combo.setEditable(True)
        self.vol_combo.setPlaceholderText("Örn: D:\\")
        vol_row.addWidget(self.vol_combo, 1)
        self.btn_chkdsk_scan = QPushButton("Salt Okunur Tara (/scan)")
        self.btn_chkdsk_fix = QPushButton("Dosya Sistemi Onar (/f)")
        self.btn_chkdsk_recover = QPushButton("Bozuk Sektör Kurtar (/f /r)")
        self.btn_trim = QPushButton("SSD TRIM Çalıştır")
        for b in (self.btn_chkdsk_scan, self.btn_chkdsk_fix, self.btn_chkdsk_recover, self.btn_trim):
            vol_row.addWidget(b)
        repair_layout.addLayout(vol_row)
        repair_note = QLabel(
            "Not: S.M.A.R.T. durumu 'Dikkat' veya 'Kötü' olan disklerde fiziksel sektör hasarı olabilir; "
            "yazılımla düzeltilemeyen fiziksel hatalar için önce kritik verilerinizi farklı bir diske yedekleyin."
        )
        repair_note.setWordWrap(True)
        repair_note.setStyleSheet("color: #94a3b8;")
        repair_layout.addWidget(repair_note)
        root.addWidget(repair_group)
        root.addStretch(1)

        self.refresh_btn.clicked.connect(self.refresh_health)
        self.copy_report_btn.clicked.connect(self._copy_report)
        self.raw_fmt_btn.clicked.connect(self._toggle_raw_format)
        self.btn_chkdsk_scan.clicked.connect(lambda: self._run_chkdsk("scan"))
        self.btn_chkdsk_fix.clicked.connect(lambda: self._run_chkdsk("fix"))
        self.btn_chkdsk_recover.clicked.connect(lambda: self._run_chkdsk("recover"))
        self.btn_trim.clicked.connect(self._run_trim)

    def _is_busy(self) -> bool:
        return self._worker is not None and self._worker.isRunning()

    def _set_controls_enabled(self, enabled: bool) -> None:
        for w in (
            self.refresh_btn,
            self.btn_chkdsk_scan,
            self.btn_chkdsk_fix,
            self.btn_chkdsk_recover,
            self.btn_trim,
        ):
            w.setEnabled(enabled)

    def _toggle_raw_format(self) -> None:
        self._raw_decimal_mode = not self._raw_decimal_mode
        self.raw_fmt_btn.setText(
            "Ham Değer: 10'luk (DEC)" if self._raw_decimal_mode else "Ham Değer: 16'lık (HEX)"
        )
        if 0 <= self._selected_index < len(self._disks):
            self._populate_smart_table(self._disks[self._selected_index])

    def _copy_report(self) -> None:
        if not (0 <= self._selected_index < len(self._disks)):
            return
        report = format_crystaldiskinfo_report(self._disks[self._selected_index])
        QApplication.clipboard().setText(report)
        QMessageBox.information(self, "Rapor Kopyalandı", "CrystalDiskInfo formatındaki disk sağlık raporu panoya kopyalandı.")

    def refresh_health(self) -> None:
        if self._is_busy():
            return
        self._set_controls_enabled(False)
        self.console.set_busy("Disklerin donanım S.M.A.R.T. verileri (NVMe / ATA / SAT IOCTL) okunuyor...")

        worker = WorkerThread(scan_disks_health)
        worker.finished_ok.connect(self._on_health_loaded)
        worker.failed.connect(self._on_error)
        worker.finished.connect(lambda: self._set_controls_enabled(True))
        self._worker = worker
        worker.start()

    def _on_health_loaded(self, disks: list[DiskHealthInfo]) -> None:
        self._disks = disks
        while self.cards_layout.count():
            item = self.cards_layout.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        self._card_buttons.clear()

        for idx, d in enumerate(disks):
            bg, fg, border_c = _STATUS_COLORS.get(d.health_status, _STATUS_COLORS["Bilinmiyor"])
            temp_txt = f"{d.temperature_c} °C" if d.temperature_c is not None else "— °C"
            pct_txt = f" {d.health_percent}%" if d.health_percent is not None else ""
            vol_txt = " ".join(v.rstrip("\\") for v in d.volumes[:3]) or f"Disk {d.disk_number}"
            btn = QPushButton(f"{d.health_status}{pct_txt}  •  {temp_txt}\n{vol_txt}  ({d.size_gb} GB)")
            btn.setCheckable(True)
            btn.setMinimumHeight(54)
            btn.setStyleSheet(
                f"QPushButton {{ text-align: left; padding: 6px 12px; border: 2px solid {border_c}; border-radius: 6px; "
                f"background-color: {bg}; color: {fg}; font-weight: 700; }}"
                f"QPushButton:checked {{ border: 3px solid #ffffff; }}"
            )
            btn.clicked.connect(lambda _checked, i=idx: self._select_disk(i))
            self.cards_layout.addWidget(btn)
            self._card_buttons.append(btn)
        self.cards_layout.addStretch(1)

        self.copy_report_btn.setEnabled(bool(disks))
        risky = [d for d in disks if d.is_risky]
        if disks:
            self._select_disk(0)
            msg = f"{len(disks)} disk tarandı"
            if risky:
                msg += f" — DİKKAT: {len(risky)} diskte S.M.A.R.T. uyarısı var!"
            self.console.set_progress(100, msg)
        else:
            self.console.set_progress(0, "Fiziksel disk bulunamadı.")

    def _select_disk(self, index: int) -> None:
        if not (0 <= index < len(self._disks)):
            return
        self._selected_index = index
        for i, btn in enumerate(self._card_buttons):
            btn.setChecked(i == index)
        d = self._disks[index]

        self.model_banner.setText(f"{d.model} : {d.size_gb} GB  (Disk {d.disk_number})")

        bg, fg, _dot = _STATUS_COLORS.get(d.health_status, _STATUS_COLORS["Bilinmiyor"])
        pct_line = f"\n%{d.health_percent}" if d.health_percent is not None else ""
        self.health_badge.setText(f"Sağlık Durumu\n{d.health_status}{pct_line}")
        self.health_badge.setStyleSheet(
            f"border-radius: 8px; font-size: 14px; font-weight: 700; background-color: {bg}; color: {fg}; padding: 4px;"
        )

        if d.temperature_c is not None:
            # CrystalDiskInfo exact temperature colors: <50 Blue, 50-59 Yellow, >=60 Red
            t_bg = "#b91c1c" if d.temperature_c >= 60 else ("#a16207" if d.temperature_c >= 50 else "#1d4ed8")
            self.temp_badge.setText(f"Sıcaklık\n{d.temperature_c} °C")
            self.temp_badge.setStyleSheet(
                f"border-radius: 8px; font-size: 15px; font-weight: 700; background-color: {t_bg}; color: #ffffff;"
            )
        else:
            self.temp_badge.setText("Sıcaklık\n— °C")
            self.temp_badge.setStyleSheet(
                "border-radius: 8px; font-size: 15px; font-weight: 700; background-color: #334155; color: #cbd5e1;"
            )

        self.lbl_firmware.setText(d.firmware)
        self.lbl_serial.setText(d.serial_number)
        self.lbl_interface.setText(d.interface)
        self.lbl_transfer.setText(d.transfer_mode)
        self.lbl_volumes.setText(", ".join(d.volumes) if d.volumes else "Harf atanmamış")
        self.lbl_standard.setText(d.standard)
        self.lbl_features.setText(", ".join(d.features) if d.features else "—")

        self.lbl_reads.setText(f"{d.total_host_reads_gb:,} GB" if d.total_host_reads_gb is not None else "—")
        self.lbl_writes.setText(f"{d.total_host_writes_gb:,} GB" if d.total_host_writes_gb is not None else "—")
        self.lbl_rpm.setText(d.rotation_rate)
        self.lbl_cycles.setText(f"{d.power_on_count:,} kez" if d.power_on_count is not None else "—")
        self.lbl_poh.setText(f"{d.power_on_hours:,} saat" if d.power_on_hours is not None else "—")
        err_r = d.read_errors if d.read_errors is not None else "—"
        err_w = d.write_errors if d.write_errors is not None else "—"
        self.lbl_errors.setText(f"Okuma: {err_r} / Yazma: {err_w}")
        self.lbl_probe.setText(d.probe_method)

        if d.warnings:
            self.warning_banner.setText("S.M.A.R.T. UYARISI:\n• " + "\n• ".join(d.warnings))
            is_bad = d.health_status == "Kötü" or d.predict_failure
            self.warning_banner.setStyleSheet(
                "padding: 10px 12px; border-radius: 6px; font-weight: 600; "
                + (
                    "background-color: #7f1d1d; color: #fecaca; border: 1px solid #ef4444;"
                    if is_bad
                    else "background-color: #713f12; color: #fef08a; border: 1px solid #eab308;"
                )
            )
            self.warning_banner.setVisible(True)
        else:
            self.warning_banner.setVisible(False)

        self.vol_combo.clear()
        for v in d.volumes:
            self.vol_combo.addItem(v)

        self._populate_smart_table(d)

    def _populate_smart_table(self, d: DiskHealthInfo) -> None:
        self.smart_table.setRowCount(len(d.attributes))
        if not d.attributes and not is_admin():
            self.smart_table.setRowCount(1)
            note_item = QTableWidgetItem(
                "Doğrudan donanım S.M.A.R.T. (NVMe / ATA / SAT IOCTL) okuması için uygulamayı Yönetici olarak çalıştırın."
            )
            self.smart_table.setItem(0, 2, note_item)
            return

        for row, attr in enumerate(d.attributes):
            st_item = QTableWidgetItem("● " + attr.status)
            if attr.status == "Kötü":
                st_item.setForeground(QColor("#f87171"))
            elif attr.status == "Dikkat":
                st_item.setForeground(QColor("#facc15"))
            else:
                st_item.setForeground(QColor("#38bdf8"))

            cur_txt = str(attr.current) if attr.current is not None else "—"
            wst_txt = str(attr.worst) if attr.worst is not None else "—"
            thr_txt = str(attr.threshold) if attr.threshold is not None else "—"
            raw_txt = f"{attr.raw_value:,}" if self._raw_decimal_mode else attr.raw_hex

            vals = [
                st_item,
                QTableWidgetItem(attr.hex_id),
                QTableWidgetItem(attr.name),
                QTableWidgetItem(cur_txt),
                QTableWidgetItem(wst_txt),
                QTableWidgetItem(thr_txt),
                QTableWidgetItem(raw_txt),
            ]
            for col, item in enumerate(vals):
                if col in (1, 3, 4, 5):
                    item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                self.smart_table.setItem(row, col, item)

    def _run_chkdsk(self, mode: str) -> None:
        if self._is_busy():
            return
        vol = self.vol_combo.currentText().strip()
        if not vol:
            QMessageBox.warning(self, "Birim Gerekli", "Lütfen taranacak/onarılacak sürücü harfini seçin.")
            return
        if 0 <= self._selected_index < len(self._disks) and self._disks[self._selected_index].is_risky and mode == "recover":
            if QMessageBox.warning(
                self,
                "S.M.A.R.T. Uyarı Koruması",
                "Bu diskte S.M.A.R.T. uyarısı algılandı! '/f /r' bozuk sektör kurtarma işlemi yoğun okuma/yazma yapar.\n"
                "Önemli verilerinizi başka bir diske yedeklediğinizden emin misiniz?",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            ) != QMessageBox.StandardButton.Yes:
                return
        if mode != "scan":
            if QMessageBox.question(
                self,
                "Disk Onarım Onayı",
                f"{vol} birimi üzerinde CHKDSK ({mode}) çalıştırılacak. Devam edilsin mi?",
            ) != QMessageBox.StandardButton.Yes:
                return

        self._cancel_event.clear()
        self._set_controls_enabled(False)
        self.console.set_cancel_handler(self._cancel_event.set)
        self.console.set_busy(f"CHKDSK ({mode}) çalışıyor: {vol}...")

        def _task() -> int:
            return run_chkdsk(vol, mode=mode, on_output=worker.log_line.emit, cancel_event=self._cancel_event)

        worker = WorkerThread(_task)
        worker.log_line.connect(self.console.append_log)
        worker.finished_ok.connect(lambda code: (
            self.console.set_progress(100, f"CHKDSK tamamlandı (kod {code})."),
            QMessageBox.information(self, "Tamamlandı", f"{vol} üzerinde CHKDSK tamamlandı (çıkış kodu {code})."),
        ))
        worker.failed.connect(self._on_error)
        worker.finished.connect(self._on_op_done)
        self._worker = worker
        worker.start()

    def _run_trim(self) -> None:
        if self._is_busy():
            return
        vol = self.vol_combo.currentText().strip()
        if not vol:
            QMessageBox.warning(self, "Birim Gerekli", "Lütfen TRIM uygulanacak sürücü harfini seçin.")
            return
        self._cancel_event.clear()
        self._set_controls_enabled(False)
        self.console.set_cancel_handler(self._cancel_event.set)
        self.console.set_busy(f"SSD TRIM uygulanıyor: {vol}...")

        def _task() -> None:
            run_ssd_trim(vol, on_output=worker.log_line.emit, cancel_event=self._cancel_event)

        worker = WorkerThread(_task)
        worker.log_line.connect(self.console.append_log)
        worker.finished_ok.connect(lambda _: (
            self.console.set_progress(100, f"{vol} SSD TRIM tamamlandı."),
            QMessageBox.information(self, "Tamamlandı", f"{vol} üzerinde SSD TRIM başarıyla tamamlandı."),
        ))
        worker.failed.connect(self._on_error)
        worker.finished.connect(self._on_op_done)
        self._worker = worker
        worker.start()

    def _on_op_done(self) -> None:
        self.console.set_cancel_handler(None)
        self._set_controls_enabled(True)

    def _on_error(self, msg: str) -> None:
        self.console.append_log(f"[HATA] {msg}")
        self.console.set_progress(0, "Hata oluştu")
        QMessageBox.critical(self, "Hata", msg)
