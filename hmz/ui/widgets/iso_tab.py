"""Scan a Windows ISO, review optional apps, and build a customized ISO."""

from __future__ import annotations

from pathlib import Path
import threading

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QFileDialog, QFormLayout, QGroupBox, QHBoxLayout, QLabel,
    QLineEdit, QListWidget, QListWidgetItem, QMessageBox, QPlainTextEdit, QPushButton, QVBoxLayout, QWidget,
)

from hmz.core.iso_manager import (
    IsoAppxScan, WimEdition, customize_iso, find_iso_builder, scan_iso_appx_packages,
)
from hmz.core.offline_editor import AppxPackageInfo
from hmz.core.unattend import UnattendConfig
from hmz.ui.assets import load_icon, make_banner_label
from hmz.ui.widgets.log_console import LogConsole, WorkerThread


class IsoTab(QWidget):
    """ISO workflow: inspect the chosen edition, select optional apps, and rebuild."""

    def __init__(self, console: LogConsole, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.console = console
        self._worker: WorkerThread | None = None
        self._source_path: Path | None = None
        self._scan: IsoAppxScan | None = None
        self._editions: list[WimEdition] = []
        self._cleanup_profile = "Güvenli"
        self._applying_profile = False
        self._cancel_event = threading.Event()
        self._update_files: list[str] = []

        root = QVBoxLayout(self)
        root.setSpacing(12)
        root.addWidget(make_banner_label("banners/iso_banner.png"))

        source_group = QGroupBox("1. Windows ISO'yu Tara")
        source_form = QFormLayout(source_group)
        source_row = QHBoxLayout()
        self.iso_edit = QLineEdit()
        self.iso_edit.setPlaceholderText("Windows .iso dosyasını seçin")
        self.iso_browse_btn = QPushButton("ISO Seç")
        self.scan_btn = QPushButton(load_icon("icons/nav_iso.png"), "ISO'yu Tara")
        self.scan_btn.setObjectName("PrimaryButton")
        source_row.addWidget(self.iso_edit, 1)
        source_row.addWidget(self.iso_browse_btn)
        source_row.addWidget(self.scan_btn)
        source_form.addRow("Kaynak ISO:", source_row)
        self.edition_combo = QComboBox()
        self.edition_combo.setEnabled(False)
        self.edition_combo.setPlaceholderText("Önce ISO'yu tarayın")
        source_form.addRow("Windows Sürümü:", self.edition_combo)
        root.addWidget(source_group)

        package_group = QGroupBox("2. ISO'daki Uygulamaları İncele")
        package_layout = QVBoxLayout(package_group)
        toolbar = QHBoxLayout()
        self.package_summary = QLabel("ISO taranmadı. Seçilen sürümün kendi paket listesi incelenir.")
        self.package_summary.setWordWrap(True)
        self.select_recommended_btn = QPushButton("Kaldırma Önerilerini Seç")
        self.select_comprehensive_btn = QPushButton("Kapsamlı Profili Seç")
        self.clear_selection_btn = QPushButton("Seçimi Temizle")
        self.select_recommended_btn.setEnabled(False)
        self.select_comprehensive_btn.setEnabled(False)
        self.clear_selection_btn.setEnabled(False)
        toolbar.addWidget(self.package_summary, 1)
        toolbar.addWidget(self.select_recommended_btn)
        toolbar.addWidget(self.select_comprehensive_btn)
        toolbar.addWidget(self.clear_selection_btn)
        package_layout.addLayout(toolbar)
        self.package_list = QListWidget()
        self.package_list.setMinimumHeight(150)
        package_layout.addWidget(self.package_list)
        note = QLabel("Yalnızca tanınan isteğe bağlı uygulamalar önerilir. Windows bileşenleri ve bilinmeyen paketler korunur.")
        note.setWordWrap(True)
        note.setStyleSheet("color: #94a3b8;")
        package_layout.addWidget(note)
        root.addWidget(package_group)

        preview_group = QGroupBox("3. Yapılacak Değişikliklerin Önizlemesi")
        preview_layout = QVBoxLayout(preview_group)
        self.preview_summary = QLabel("ISO tarandıktan sonra yapılacak değişiklikler burada listelenir.")
        self.preview_summary.setWordWrap(True)
        preview_layout.addWidget(self.preview_summary)
        self.preview_list = QListWidget()
        self.preview_list.setMinimumHeight(110)
        self.preview_list.setMaximumHeight(190)
        preview_layout.addWidget(self.preview_list)
        preview_note = QLabel("Kaynak ISO değiştirilmez. Yeni ISO yalnızca aşağıdaki önizlemeyi onayladıktan sonra üretilir.")
        preview_note.setWordWrap(True)
        preview_note.setStyleSheet("color: #94a3b8;")
        preview_layout.addWidget(preview_note)
        root.addWidget(preview_group)

        setup_group = QGroupBox("4. Kurulum Ayarları ve Yeni ISO")
        form = QFormLayout(setup_group)
        self.unattend_enabled = QCheckBox("Katılımsız kurulum ayarları ekle (autounattend.xml)")
        self.unattend_enabled.setChecked(True)
        form.addRow("", self.unattend_enabled)
        self.locale_combo = QComboBox()
        self.locale_combo.setEditable(True)
        self.locale_combo.addItems(["tr-TR", "en-US", "de-DE"])
        form.addRow("Dil / Klavye:", self.locale_combo)
        self.timezone_combo = QComboBox()
        self.timezone_combo.setEditable(True)
        self.timezone_combo.addItems([
            "Turkey Standard Time",
            "UTC",
            "W. Europe Standard Time",
            "GMT Standard Time",
            "Eastern Standard Time",
        ])
        form.addRow("Saat Dilimi:", self.timezone_combo)
        self.user_edit = QLineEdit("Admin")
        self.pass_edit = QLineEdit()
        self.pass_edit.setEchoMode(QLineEdit.EchoMode.Password)
        self.pass_edit.setPlaceholderText("Boş bırakılabilir")
        self.pc_name_edit = QLineEdit()
        self.pc_name_edit.setPlaceholderText("İsteğe bağlı bilgisayar adı")
        self.product_key_edit = QLineEdit()
        self.product_key_edit.setPlaceholderText("İsteğe bağlı (ör. XXXXX-XXXXX-XXXXX-XXXXX-XXXXX)")
        self.first_logon_edit = QPlainTextEdit()
        self.first_logon_edit.setPlaceholderText("İlk oturum açılışında çalışacak komutlar (her satıra bir komut)")
        self.first_logon_edit.setMaximumHeight(65)
        form.addRow("Yerel Kullanıcı:", self.user_edit)
        form.addRow("Şifre:", self.pass_edit)
        form.addRow("Bilgisayar Adı:", self.pc_name_edit)
        form.addRow("Ürün Anahtarı:", self.product_key_edit)
        form.addRow("İlk Açılış Komutları:", self.first_logon_edit)
        self.chk_bypass_hw = QCheckBox("TPM / Secure Boot / RAM / CPU kontrollerini atla")
        self.chk_bypass_hw.setChecked(True)
        self.chk_bypass_msa = QCheckBox("Microsoft hesabı zorunluluğunu kaldır")
        self.chk_bypass_msa.setChecked(True)
        self.chk_skip_oobe = QCheckBox("OOBE gizlilik ekranlarını atla")
        self.chk_skip_oobe.setChecked(True)
        form.addRow("", self.chk_bypass_hw)
        form.addRow("", self.chk_bypass_msa)
        form.addRow("", self.chk_skip_oobe)

        self.driver_dir_edit = QLineEdit()
        self.driver_dir_edit.setPlaceholderText("İsteğe bağlı: ISO'ya gömülecek .inf sürücü klasörü")
        self.driver_browse_btn = QPushButton("Klasör Seç")
        drv_row = QHBoxLayout()
        drv_row.addWidget(self.driver_dir_edit, 1)
        drv_row.addWidget(self.driver_browse_btn)
        form.addRow("Sürücü Klasörü:", drv_row)

        self.updates_edit = QLineEdit()
        self.updates_edit.setReadOnly(True)
        self.updates_edit.setPlaceholderText("İsteğe bağlı: ISO'ya entegre edilecek .msu / .cab paketleri")
        self.updates_browse_btn = QPushButton("Paket Seç")
        self.updates_clear_btn = QPushButton("Temizle")
        upd_row = QHBoxLayout()
        upd_row.addWidget(self.updates_edit, 1)
        upd_row.addWidget(self.updates_browse_btn)
        upd_row.addWidget(self.updates_clear_btn)
        form.addRow("Güncellemeler:", upd_row)

        self.chk_iso_reg_bypass = QCheckBox("İmaj Registry: Win11 donanım kontrolünü kapat (LabConfig)")
        self.chk_iso_reg_telemetry = QCheckBox("İmaj Registry: Telemetriyi kapat (AllowTelemetry=0)")
        self.chk_iso_reg_classic = QCheckBox("İmaj Registry: Klasik sağ tık menüsü")
        self.chk_iso_reg_ext = QCheckBox("İmaj Registry: Dosya uzantılarını göster")
        self.chk_iso_reg_bing = QCheckBox("İmaj Registry: Başlat menüsü Bing aramasını kapat")
        for chk in (
            self.chk_iso_reg_bypass,
            self.chk_iso_reg_telemetry,
            self.chk_iso_reg_classic,
            self.chk_iso_reg_ext,
            self.chk_iso_reg_bing,
        ):
            form.addRow("", chk)

        self.chk_single_edition = QCheckBox("Sadece seçili Windows sürümünü tut (diğer sürümleri çıkar)")
        self.chk_compress_esd = QCheckBox("Çıktıyı yüksek sıkıştırmalı install.esd olarak kaydet")
        form.addRow("", self.chk_single_edition)
        form.addRow("", self.chk_compress_esd)

        self.work_edit = QLineEdit()
        self.work_edit.setPlaceholderText("Boş çalışma klasörü seçin")
        self.work_browse_btn = QPushButton("Klasör Seç")
        work_row = QHBoxLayout()
        work_row.addWidget(self.work_edit, 1)
        work_row.addWidget(self.work_browse_btn)
        form.addRow("Çalışma Klasörü:", work_row)
        self.out_iso_edit = QLineEdit()
        self.out_iso_edit.setPlaceholderText("Yeni ISO için .iso yolu")
        self.out_browse_btn = QPushButton("Çıktı Seç")
        out_row = QHBoxLayout()
        out_row.addWidget(self.out_iso_edit, 1)
        out_row.addWidget(self.out_browse_btn)
        form.addRow("Yeni ISO:", out_row)
        builder = find_iso_builder()
        builder_label = QLabel(f"ISO motoru: {builder[0]}" if builder else "ISO motoru bulunamadı: oscdimg (Windows ADK) veya xorriso gerekli.")
        builder_label.setWordWrap(True)
        form.addRow("Bootable ISO:", builder_label)
        root.addWidget(setup_group)

        self.build_btn = QPushButton(load_icon("icons/nav_iso.png"), "Önizlemeyi Onayla ve Yeni ISO Oluştur")
        self.build_btn.setObjectName("PrimaryButton")
        self.build_btn.setEnabled(False)
        root.addWidget(self.build_btn)

        self.iso_browse_btn.clicked.connect(self._pick_iso)
        self.scan_btn.clicked.connect(self._scan_iso)
        self.edition_combo.currentIndexChanged.connect(self._edition_changed)
        self.select_recommended_btn.clicked.connect(self._select_recommended)
        self.select_comprehensive_btn.clicked.connect(self._select_comprehensive)
        self.clear_selection_btn.clicked.connect(self._clear_selection)
        self.package_list.itemChanged.connect(self._on_package_selection_changed)
        self.unattend_enabled.toggled.connect(self._update_preview)
        self.locale_combo.currentTextChanged.connect(self._update_preview)
        self.timezone_combo.currentTextChanged.connect(self._update_preview)
        self.user_edit.textChanged.connect(self._update_preview)
        self.pass_edit.textChanged.connect(self._update_preview)
        self.pc_name_edit.textChanged.connect(self._update_preview)
        self.product_key_edit.textChanged.connect(self._update_preview)
        self.first_logon_edit.textChanged.connect(self._update_preview)
        self.chk_bypass_hw.toggled.connect(self._update_preview)
        self.chk_bypass_msa.toggled.connect(self._update_preview)
        self.chk_skip_oobe.toggled.connect(self._update_preview)
        self.driver_dir_edit.textChanged.connect(self._update_preview)
        self.chk_single_edition.toggled.connect(self._update_preview)
        self.chk_compress_esd.toggled.connect(self._update_preview)
        self.out_iso_edit.textChanged.connect(self._update_preview)
        self.driver_browse_btn.clicked.connect(self._pick_driver_dir)
        self.updates_browse_btn.clicked.connect(self._pick_updates)
        self.updates_clear_btn.clicked.connect(self._clear_updates)
        self.work_browse_btn.clicked.connect(self._pick_work_dir)
        self.out_browse_btn.clicked.connect(self._pick_out_iso)
        self.build_btn.clicked.connect(self._build_iso)

    def _pick_iso(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "Windows ISO Seç", "", "ISO Dosyaları (*.iso)")
        if not path:
            return
        source = Path(path)
        self.iso_edit.setText(path)
        self._reset_scan()
        self.work_edit.setText(str(source.with_name(f"{source.stem}_HMZtoHDD_work")))
        self.out_iso_edit.setText(str(source.with_name(f"{source.stem}_HMZtoHDD.iso")))

    def _reset_scan(self) -> None:
        self._source_path = None
        self._scan = None
        self._editions = []
        self.package_list.clear()
        self.package_summary.setText("ISO taranmadı.")
        self.edition_combo.clear()
        self.edition_combo.setEnabled(False)
        self.build_btn.setEnabled(False)
        self.select_recommended_btn.setEnabled(False)
        self.clear_selection_btn.setEnabled(False)
        self.select_comprehensive_btn.setEnabled(False)
        self.preview_list.clear()
        self.preview_summary.setText("ISO tarandıktan sonra yapılacak değişiklikler burada listelenir.")

    def _pick_work_dir(self) -> None:
        path = QFileDialog.getExistingDirectory(self, "Boş ISO Çalışma Klasörü Seç")
        if path:
            self.work_edit.setText(path)

    def _pick_driver_dir(self) -> None:
        path = QFileDialog.getExistingDirectory(self, "ISO'ya Gömülecek Sürücü (.inf) Klasörünü Seç")
        if path:
            self.driver_dir_edit.setText(path)

    def _pick_updates(self) -> None:
        paths, _ = QFileDialog.getOpenFileNames(
            self, "ISO'ya Entegre Edilecek Güncellemeleri Seç", "", "Windows Güncellemeleri (*.msu *.cab)"
        )
        if paths:
            self._update_files = paths
            self.updates_edit.setText(f"{len(paths)} paket: " + ", ".join(Path(p).name for p in paths))
            self._update_preview()

    def _clear_updates(self) -> None:
        self._update_files = []
        self.updates_edit.clear()
        self._update_preview()

    def _pick_out_iso(self) -> None:
        initial = self.out_iso_edit.text().strip() or "HMZtoHDD_Custom_Windows.iso"
        path, _ = QFileDialog.getSaveFileName(self, "Yeni ISO Kaydet", initial, "ISO Dosyaları (*.iso)")
        if path:
            self.out_iso_edit.setText(path)

    def _scan_iso(self) -> None:
        if self._worker is not None and self._worker.isRunning():
            return
        text = self.iso_edit.text().strip()
        if not text:
            QMessageBox.warning(self, "ISO Gerekli", "Önce Windows ISO'su seçin.")
            return
        self._reset_scan()
        self._source_path = Path(text).resolve()
        self.scan_btn.setEnabled(False)
        self.package_summary.setText("Windows sürümleri ve paketleri taranıyor; işlem zaman alabilir...")
        self.console.set_progress(5, "ISO taranıyor...")
        self._start_scan(None)

    def _start_scan(self, index: int | None) -> None:
        assert self._source_path is not None

        def task() -> IsoAppxScan:
            return scan_iso_appx_packages(self._source_path, index, on_output=worker.log_line.emit)

        worker = WorkerThread(task)
        worker.log_line.connect(self.console.append_log)
        worker.finished_ok.connect(self._on_scan_complete)
        worker.failed.connect(self._on_error)
        worker.finished.connect(lambda: self.scan_btn.setEnabled(True))
        self._worker = worker
        worker.start()

    def _on_scan_complete(self, result: IsoAppxScan) -> None:
        self._scan = result
        self._editions = result.editions
        self.edition_combo.blockSignals(True)
        self.edition_combo.clear()
        selected_row = 0
        for row, edition in enumerate(result.editions):
            self.edition_combo.addItem(edition.display_label, edition.index)
            if edition.index == result.selected_index:
                selected_row = row
        self.edition_combo.setCurrentIndex(selected_row)
        self.edition_combo.setEnabled(True)
        self.edition_combo.blockSignals(False)
        self._show_packages(result.packages, result.editions[selected_row])

    def _edition_changed(self, combo_index: int) -> None:
        if combo_index < 0 or not self._editions or self._source_path is None:
            return
        index = self.edition_combo.itemData(combo_index)
        edition = next((entry for entry in self._editions if entry.index == index), None)
        if edition is None or (self._scan and self._scan.selected_index == index):
            return
        self.build_btn.setEnabled(False)
        self.scan_btn.setEnabled(False)
        self.package_summary.setText(f"{edition.name} paketleri taranıyor...")
        self._start_scan(index)

    def _show_packages(self, packages: list[AppxPackageInfo], edition: WimEdition) -> None:
        self.package_list.clear()
        safe_count = sum(package.recommend_remove for package in packages)
        comprehensive_count = sum(package.comprehensive_candidate for package in packages)
        for package in packages:
            profile = "safe" if package.recommend_remove else "comprehensive" if package.comprehensive_candidate else "keep"
            badge = "GÜVENLİ ADAY" if profile == "safe" else "KAPSAMLI ADAY" if profile == "comprehensive" else "KORU"
            item = QListWidgetItem(f"[{badge}] {package.display_name} {package.version} — {package.recommendation_reason}")
            item.setData(Qt.ItemDataRole.UserRole, package.package_name)
            item.setData(Qt.ItemDataRole.UserRole + 1, profile)
            if profile != "keep":
                item.setFlags(item.flags() | Qt.ItemFlag.ItemIsUserCheckable)
                item.setCheckState(Qt.CheckState.Checked if profile == "safe" else Qt.CheckState.Unchecked)
            else:
                item.setFlags(item.flags() & ~Qt.ItemFlag.ItemIsUserCheckable)
            self.package_list.addItem(item)
        self._cleanup_profile = "Güvenli"
        self.package_summary.setText(
            f"{edition.name}: {len(packages)} paket • {safe_count} güvenli aday • "
            f"{comprehensive_count} kapsamlı aday • {len(packages)-safe_count-comprehensive_count} korunacak"
        )
        self.select_recommended_btn.setEnabled(safe_count > 0)
        self.select_comprehensive_btn.setEnabled(safe_count + comprehensive_count > 0)
        self.clear_selection_btn.setEnabled(safe_count + comprehensive_count > 0)
        self.build_btn.setEnabled(True)
        self._update_preview()
        self.console.set_progress(100, "ISO taraması tamamlandı.")

    def _select_recommended(self) -> None:
        self._applying_profile = True
        for row in range(self.package_list.count()):
            item = self.package_list.item(row)
            if item.data(Qt.ItemDataRole.UserRole + 1) != "keep":
                item.setCheckState(Qt.CheckState.Checked if item.data(Qt.ItemDataRole.UserRole + 1) == "safe" else Qt.CheckState.Unchecked)
        self._applying_profile = False
        self._cleanup_profile = "Güvenli"
        self._update_preview()

    def _select_comprehensive(self) -> None:
        self._applying_profile = True
        for row in range(self.package_list.count()):
            item = self.package_list.item(row)
            if item.data(Qt.ItemDataRole.UserRole + 1) != "keep":
                item.setCheckState(Qt.CheckState.Checked)
        self._applying_profile = False
        self._cleanup_profile = "Kapsamlı"
        self._update_preview()

    def _clear_selection(self) -> None:
        for row in range(self.package_list.count()):
            item = self.package_list.item(row)
            if item.data(Qt.ItemDataRole.UserRole + 1) != "keep":
                item.setCheckState(Qt.CheckState.Unchecked)
        self._cleanup_profile = "Özel seçim"
        self._update_preview()

    def _on_package_selection_changed(self, _item: QListWidgetItem) -> None:
        if not self._applying_profile:
            self._cleanup_profile = "Özel seçim"
        self._update_preview()

    def _selected_package_items(self) -> list[QListWidgetItem]:
        return [
            self.package_list.item(row)
            for row in range(self.package_list.count())
            if self.package_list.item(row).checkState() == Qt.CheckState.Checked
        ]

    def _update_preview(self, *_args) -> None:
        if not hasattr(self, "preview_list"):
            return
        self.preview_list.clear()
        if self._scan is None:
            self.preview_summary.setText("ISO tarandıktan sonra yapılacak değişiklikler burada listelenir.")
            return
        edition = next((e for e in self._scan.editions if e.index == self._scan.selected_index), None)
        selected = self._selected_package_items()
        self.preview_list.addItem(f"Kaynak ISO korunacak: {self._source_path or '—'}")
        self.preview_list.addItem(f"Hedef sürüm: {edition.name if edition else '—'}")
        self.preview_list.addItem(f"Temizlik profili: {self._cleanup_profile}")
        if selected:
            for item in selected:
                self.preview_list.addItem(f"KALDIR: {item.text()}")
        else:
            self.preview_list.addItem("Kaldırılacak Appx paketi yok.")
        if self.unattend_enabled.isChecked():
            self.preview_list.addItem(f"Katılımsız kurulum dosyası eklenecek; dil: {self.locale_combo.currentText().strip() or 'tr-TR'}")
            self.preview_list.addItem(f"Yerel kullanıcı: {self.user_edit.text().strip() or 'Admin'}")
            self.preview_list.addItem("Kurulum parolası: ayarlı" if self.pass_edit.text() else "Kurulum parolası: ayarlı değil")
            if self.pc_name_edit.text().strip():
                self.preview_list.addItem(f"Bilgisayar adı: {self.pc_name_edit.text().strip()}")
            if self.chk_bypass_hw.isChecked():
                self.preview_list.addItem("Windows 11 donanım gereksinimleri atlanacak.")
            if self.chk_bypass_msa.isChecked():
                self.preview_list.addItem("Microsoft hesabı zorunluluğu kaldırılacak.")
            if self.chk_skip_oobe.isChecked():
                self.preview_list.addItem("OOBE gizlilik adımları atlanacak.")
        else:
            self.preview_list.addItem("autounattend.xml eklenmeyecek.")
        if self.driver_dir_edit.text().strip():
            self.preview_list.addItem(f"Sürücü enjeksiyonu: {self.driver_dir_edit.text().strip()}")
        if self._update_files:
            self.preview_list.addItem(f"Güncelleme entegrasyonu: {len(self._update_files)} paket (.msu/.cab)")
        if self.chk_single_edition.isChecked():
            self.preview_list.addItem("Sadece seçili Windows sürümü korunacak.")
        if self.chk_compress_esd.isChecked():
            self.preview_list.addItem("Çıktı imajı install.esd olarak sıkıştırılacak.")
        self.preview_list.addItem(f"Yeni ISO çıktısı: {self.out_iso_edit.text().strip() or 'henüz seçilmedi'}")
        self.preview_summary.setText(
            f"{len(selected)} paket kaldırılacak; {self.package_list.count()-len(selected)} paket bu işlemde korunacak. "
            "ISO üretmeden önce listedeki bütün değişiklikleri gözden geçirin."
        )

    def _build_iso(self) -> None:
        if self._worker is not None and self._worker.isRunning():
            return
        if self._source_path is None or self._scan is None:
            QMessageBox.warning(self, "Önce Tara", "Önce ISO'yu tarayın.")
            return
        if Path(self.iso_edit.text().strip()).resolve() != self._source_path:
            QMessageBox.warning(self, "ISO Değişti", "Kaynak ISO değişmiş; yeniden tarayın.")
            return
        work, output = self.work_edit.text().strip(), self.out_iso_edit.text().strip()
        if not work or not output or Path(output).suffix.lower() != ".iso":
            QMessageBox.warning(self, "Eksik Bilgi", "Çalışma klasörü ve .iso uzantılı yeni çıktı yolu seçin.")
            return
        output_path = Path(output).resolve()
        if output_path.exists():
            QMessageBox.warning(self, "Çıktı Var", "Mevcut dosyanın üzerine yazılmıyor; başka ad seçin.")
            return
        selected_items = self._selected_package_items()
        selected = [item.data(Qt.ItemDataRole.UserRole) for item in selected_items]
        edition = next((e for e in self._scan.editions if e.index == self._scan.selected_index), None)
        if edition is None or self.edition_combo.currentData() != edition.index:
            QMessageBox.warning(self, "Tarama Sürüyor", "Seçili Windows sürümü taraması tamamlanana kadar bekleyin.")
            return
        unattend = None
        if self.unattend_enabled.isChecked():
            first_cmds = tuple(
                line.strip()
                for line in self.first_logon_edit.toPlainText().splitlines()
                if line.strip()
            )
            unattend = UnattendConfig(
                locale=self.locale_combo.currentText().strip() or "tr-TR",
                timezone=self.timezone_combo.currentText().strip() or "Turkey Standard Time",
                username=self.user_edit.text().strip(),
                password=self.pass_edit.text(),
                computer_name=self.pc_name_edit.text().strip(),
                bypass_win11_checks=self.chk_bypass_hw.isChecked(),
                bypass_msa=self.chk_bypass_msa.isChecked(),
                skip_oobe=self.chk_skip_oobe.isChecked(),
                product_key=self.product_key_edit.text().strip(),
                first_logon_commands=first_cmds,
            )
        reg_tweaks = {
            "bypass_win11": self.chk_iso_reg_bypass.isChecked(),
            "disable_telemetry": self.chk_iso_reg_telemetry.isChecked(),
            "classic_context_menu": self.chk_iso_reg_classic.isChecked(),
            "show_file_extensions": self.chk_iso_reg_ext.isChecked(),
            "disable_bing_search": self.chk_iso_reg_bing.isChecked(),
        }
        if QMessageBox.question(
            self, "Yeni ISO Oluştur",
            f"Önizleme onayı\n\nWindows sürümü: {edition.name}\n"
            f"Profil: {self._cleanup_profile}\nKaldırılacak paketler ({len(selected)}):\n"
            + ("\n".join(f"• {item.text()}" for item in selected_items) if selected_items else "• Yok")
            + f"\n\nKatılımsız kurulum: {'Evet' if unattend else 'Hayır'}\n"
            f"Kaynak ISO değiştirilmeyecek. Yeni ISO:\n{output_path}\n\nÜretim başlatılsın mı?",
        ) != QMessageBox.StandardButton.Yes:
            return
        self._cancel_event.clear()
        self.build_btn.setEnabled(False)
        self.scan_btn.setEnabled(False)
        self.console.set_cancel_handler(self._cancel_event.set)
        self.console.set_busy("Yeni ISO hazırlanıyor...")

        def task() -> Path:
            return customize_iso(
                self._source_path,
                work,
                output_path,
                edition.index,
                selected,
                unattend=unattend,
                driver_dir=self.driver_dir_edit.text().strip() or None,
                update_packages=self._update_files or None,
                registry_tweaks=reg_tweaks,
                keep_only_selected_edition=self.chk_single_edition.isChecked(),
                compress_esd=self.chk_compress_esd.isChecked(),
                cancel_event=self._cancel_event,
                on_output=worker.log_line.emit,
            )

        worker = WorkerThread(task)
        worker.log_line.connect(self.console.append_log)
        worker.finished_ok.connect(lambda path: self._done(f"Yeni ISO hazır: {path}"))
        worker.failed.connect(self._on_error)
        worker.finished.connect(self._on_build_finished)
        self._worker = worker
        worker.start()

    def _on_build_finished(self) -> None:
        self.console.set_cancel_handler(None)
        self.scan_btn.setEnabled(True)
        self.build_btn.setEnabled(self._scan is not None)

    def _done(self, message: str) -> None:
        self.console.set_progress(100, message)
        QMessageBox.information(self, "Tamamlandı", message)

    def _on_error(self, message: str) -> None:
        self.console.append_log(f"[HATA] {message}")
        self.console.set_progress(0, "Hata oluştu")
        QMessageBox.critical(self, "Hata", message)
