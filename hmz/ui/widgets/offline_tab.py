"""Offline Windows editor tab (drivers, registry tweaks, Appx bloatware cleaner)."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QFileDialog,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from hmz.core.offline_editor import (
    AppxPackageInfo,
    WindowsFeatureInfo,
    add_offline_provisioned_appx,
    add_offline_windows_update,
    apply_offline_registry_tweaks,
    inject_drivers,
    list_provisioned_appx,
    list_windows_features,
    remove_provisioned_appx,
    set_windows_feature_state,
    update_running_windows_online,
)
from hmz.core.system_helpers import detect_offline_windows_drives
from hmz.core.catalog import (
    CatalogItem,
    apply_catalog_driver,
    apply_catalog_update,
    scan_offline_updates,
    scan_oem_drivers,
)
from hmz.ui.assets import load_icon, make_banner_label
from hmz.ui.widgets.log_console import LogConsole, WorkerThread


class OfflineTab(QWidget):
    """Tab for modifying an offline Windows installation on a mounted drive."""

    def __init__(self, console: LogConsole, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.console = console
        self._worker: WorkerThread | None = None

        root = QVBoxLayout(self)
        root.setSpacing(12)
        root.addWidget(make_banner_label("banners/offline_banner.png"))

        drv_group = QGroupBox("1. Hedef Offline Windows Sürücüsü")
        drv_form = QFormLayout(drv_group)
        drv_row = QHBoxLayout()
        self.drive_combo = QComboBox()
        self.drive_combo.setEditable(True)
        self.drive_combo.setPlaceholderText("Örn: W:\\ veya D:\\")
        self.drive_refresh_btn = QPushButton("Yenile")
        self.browse_drive_btn = QPushButton("Klasör/Sürücü Seç")
        drv_row.addWidget(self.drive_combo, 1)
        drv_row.addWidget(self.drive_refresh_btn)
        drv_row.addWidget(self.browse_drive_btn)
        drv_form.addRow("Windows Sürücüsü:", drv_row)
        root.addWidget(drv_group)

        inf_group = QGroupBox("2. Sürücü (Driver) Enjeksiyonu")
        inf_row = QHBoxLayout(inf_group)
        self.driver_edit = QLineEdit()
        self.driver_edit.setPlaceholderText(".inf sürücü klasörü...")
        self.driver_browse_btn = QPushButton("Klasör Seç")
        self.inject_btn = QPushButton(load_icon("icons/driver_chip.png"), "Sürücüleri Ekle")
        inf_row.addWidget(self.driver_edit, 1)
        inf_row.addWidget(self.driver_browse_btn)
        inf_row.addWidget(self.inject_btn)
        root.addWidget(inf_group)

        reg_group = QGroupBox("3. Offline Registry İnce Ayarları")
        reg_layout = QVBoxLayout(reg_group)
        self.chk_win11 = QCheckBox("Windows 11 donanım kontrollerini kaldır (TPM/RAM/SecureBoot)")
        self.chk_telemetry = QCheckBox("Telemetriyi kapat (AllowTelemetry = 0)")
        self.chk_classic_menu = QCheckBox("Klasik Windows 10 sağ tık menüsü")
        self.chk_extensions = QCheckBox("Dosya uzantılarını göster")
        self.chk_bing = QCheckBox("Başlat menüsü Bing web aramasını kapat")
        for chk in (
            self.chk_win11,
            self.chk_telemetry,
            self.chk_classic_menu,
            self.chk_extensions,
            self.chk_bing,
        ):
            reg_layout.addWidget(chk)

        self.apply_reg_btn = QPushButton(load_icon("icons/nav_offline.png"), "Registry Ayarlarını Uygula")
        self.apply_reg_btn.setObjectName("PrimaryButton")
        reg_layout.addWidget(self.apply_reg_btn)
        root.addWidget(reg_group)

        appx_group = QGroupBox("4. Windows Paket Analizi ve Temizliği")
        appx_layout = QVBoxLayout(appx_group)
        appx_btns = QHBoxLayout()
        self.scan_appx_btn = QPushButton("Windows'i Tara")
        self.select_recommended_btn = QPushButton("Kaldırma Önerilerini Seç")
        self.clear_appx_btn = QPushButton("Seçimi Temizle")
        self.remove_appx_btn = QPushButton(load_icon("icons/broom_clean.png"), "Seçilenleri Kaldır")
        appx_btns.addWidget(self.scan_appx_btn)
        appx_btns.addWidget(self.select_recommended_btn)
        appx_btns.addWidget(self.clear_appx_btn)
        appx_btns.addWidget(self.remove_appx_btn)
        appx_btns.addStretch(1)
        appx_layout.addLayout(appx_btns)

        self.appx_list = QListWidget()
        self.appx_list.setMinimumHeight(120)
        appx_layout.addWidget(self.appx_list)
        self.appx_summary = QLabel("Tanınan isteğe bağlı uygulamalar önerilir; bilinmeyen ve sistem paketleri korunur.")
        self.appx_summary.setWordWrap(True)
        appx_layout.addWidget(self.appx_summary)
        root.addWidget(appx_group)

        update_group = QGroupBox("5. Kurulu Windows'u İnternetten Güncelle")
        update_layout = QVBoxLayout(update_group)
        update_note = QLabel(
            "Bu işlem, uygulamanın şu anda çalıştığı Windows'u Windows Update Agent üzerinden tarar, "
            "güncellemeleri indirir ve kurar. HDD'deki hedef Windows'ta çalıştırmak için HMZtoHDD'yi o Windows'ta açın."
        )
        update_note.setWordWrap(True)
        update_layout.addWidget(update_note)
        self.online_update_btn = QPushButton("Bu Windows'ta Güncellemeleri Tara, İndir ve Kur")
        self.online_update_btn.setObjectName("PrimaryButton")
        update_layout.addWidget(self.online_update_btn)
        root.addWidget(update_group)

        catalog_group = QGroupBox("Microsoft Update Catalog: Çevrimdışı Güncellemeler ve OEM Sürücüleri")
        catalog_layout = QVBoxLayout(catalog_group)
        catalog_note = QLabel(
            "Önce hedef Windows sürücüsünü yukarıda seçin. HMZtoHDD sürüm ve mimariyi çevrimdışı Windows'tan okur; "
            "Microsoft Update Catalog'da uygun güncellemeleri veya üretici/model için sürücüleri arar. "
            "Sonuçları seçip hedef diske uygulayabilirsiniz."
        )
        catalog_note.setWordWrap(True)
        catalog_layout.addWidget(catalog_note)

        updates_header = QHBoxLayout()
        updates_header.addWidget(QLabel("Güncellemeler"))
        updates_header.addStretch(1)
        self.scan_catalog_updates_btn = QPushButton("Hedef Windows'u Tara")
        self.apply_catalog_updates_btn = QPushButton("Seçilen Güncellemeleri Diske Ekle")
        self.apply_catalog_updates_btn.setObjectName("PrimaryButton")
        updates_header.addWidget(self.scan_catalog_updates_btn)
        updates_header.addWidget(self.apply_catalog_updates_btn)
        catalog_layout.addLayout(updates_header)
        self.catalog_updates_list = QListWidget()
        self.catalog_updates_list.setMinimumHeight(100)
        self.catalog_updates_list.setMaximumHeight(175)
        catalog_layout.addWidget(self.catalog_updates_list)
        self.catalog_updates_summary = QLabel("Henüz tarama yapılmadı.")
        self.catalog_updates_summary.setWordWrap(True)
        catalog_layout.addWidget(self.catalog_updates_summary)

        drivers_header = QHBoxLayout()
        drivers_header.addWidget(QLabel("OEM bilgisayar sürücüleri"))
        drivers_header.addStretch(1)
        catalog_layout.addLayout(drivers_header)
        oem_form = QFormLayout()
        self.oem_manufacturer = QComboBox()
        self.oem_manufacturer.addItems(["Dell", "HP", "Lenovo", "ASUS", "Acer", "MSI", "Microsoft", "Diğer"])
        self.oem_manufacturer.setEditable(True)
        self.oem_manufacturer.setCurrentText("Dell")
        self.oem_manufacturer.lineEdit().setPlaceholderText("Diğer üreticiyi yazın")
        self.oem_model_edit = QLineEdit()
        self.oem_model_edit.setPlaceholderText("Örn: Latitude 5440 veya ThinkPad T14 Gen 4")
        oem_row = QHBoxLayout()
        oem_row.addWidget(self.oem_manufacturer)
        oem_row.addWidget(self.oem_model_edit, 1)
        self.scan_oem_drivers_btn = QPushButton("Sürücüleri İnternetten Tara")
        oem_row.addWidget(self.scan_oem_drivers_btn)
        oem_form.addRow("Üretici / model:", oem_row)
        catalog_layout.addLayout(oem_form)
        self.catalog_drivers_list = QListWidget()
        self.catalog_drivers_list.setMinimumHeight(100)
        self.catalog_drivers_list.setMaximumHeight(175)
        catalog_layout.addWidget(self.catalog_drivers_list)
        driver_actions = QHBoxLayout()
        self.apply_catalog_drivers_btn = QPushButton("Seçilen Sürücüleri Diske Ekle")
        self.apply_catalog_drivers_btn.setObjectName("PrimaryButton")
        driver_actions.addStretch(1)
        driver_actions.addWidget(self.apply_catalog_drivers_btn)
        catalog_layout.addLayout(driver_actions)
        self.catalog_drivers_summary = QLabel(
            "Sürücü araması Microsoft Update Catalog üzerinden yapılır. Modeli bilgisayarın etiketi veya üretici destek sayfasından alın."
        )
        self.catalog_drivers_summary.setWordWrap(True)
        catalog_layout.addWidget(self.catalog_drivers_summary)
        root.addWidget(catalog_group)

        package_group = QGroupBox("6. Çevrimdışı Windows'a Güncelleme Paketi Ekle")
        package_form = QFormLayout(package_group)
        update_row = QHBoxLayout()
        self.update_package_edit = QLineEdit()
        self.update_package_edit.setPlaceholderText("Windows güncellemesi (.msu / .cab)")
        self.update_package_browse_btn = QPushButton("Paket Seç")
        self.add_update_btn = QPushButton("Güncellemeyi Ekle")
        update_row.addWidget(self.update_package_edit, 1)
        update_row.addWidget(self.update_package_browse_btn)
        update_row.addWidget(self.add_update_btn)
        package_form.addRow("Güncelleme:", update_row)

        app_row = QHBoxLayout()
        self.app_package_edit = QLineEdit()
        self.app_package_edit.setPlaceholderText(".appx veya .appxbundle dosyası")
        self.app_package_browse_btn = QPushButton("Uygulama Seç")
        app_row.addWidget(self.app_package_edit, 1)
        app_row.addWidget(self.app_package_browse_btn)
        package_form.addRow("Uygulama:", app_row)
        dependency_row = QHBoxLayout()
        self.app_dependencies_edit = QLineEdit()
        self.app_dependencies_edit.setReadOnly(True)
        self.app_dependencies_edit.setPlaceholderText("İsteğe bağlı .appx bağımlılıkları")
        self.app_dependencies_btn = QPushButton("Bağımlılık Seç")
        dependency_row.addWidget(self.app_dependencies_edit, 1)
        dependency_row.addWidget(self.app_dependencies_btn)
        package_form.addRow("Bağımlılıklar:", dependency_row)
        self._app_dependency_paths: list[str] = []
        license_row = QHBoxLayout()
        self.app_license_edit = QLineEdit()
        self.app_license_edit.setPlaceholderText("Uygulama lisansı (.xml)")
        self.app_license_browse_btn = QPushButton("Lisans Seç")
        license_row.addWidget(self.app_license_edit, 1)
        license_row.addWidget(self.app_license_browse_btn)
        package_form.addRow("Lisans:", license_row)
        self.skip_license_chk = QCheckBox("Lisans gerektirmeyen kurumsal (LOB) paket; lisansı atla")
        package_form.addRow("", self.skip_license_chk)
        self.add_app_btn = QPushButton("Uygulamayı Yeni Kullanıcılar İçin Ekle")
        package_form.addRow("", self.add_app_btn)
        package_note = QLabel(
            "Çevrimdışı güncellemede paket hedef sürüm/mimariyle uyumlu olmalıdır. Appx uygulamaları yeni "
            "kullanıcılar için hazırlanır; mevcut profillere klasik EXE kurulumu yapılmaz."
        )
        package_note.setWordWrap(True)
        package_form.addRow("", package_note)
        root.addWidget(package_group)

        feat_group = QGroupBox("7. Windows İsteğe Bağlı Özellikleri (Features: .NET 3.5, WSL, Hyper-V vb.)")
        feat_layout = QVBoxLayout(feat_group)
        feat_top = QHBoxLayout()
        self.feat_online_chk = QCheckBox("Çalışan Windows'u hedefle")
        self.feat_filter_edit = QLineEdit()
        self.feat_filter_edit.setPlaceholderText("Özellik ara (ör. NetFx3, WSL, Hyper-V, Sandbox)...")
        self.feat_scan_btn = QPushButton("Özellikleri Listele")
        feat_top.addWidget(self.feat_online_chk)
        feat_top.addWidget(self.feat_filter_edit, 1)
        feat_top.addWidget(self.feat_scan_btn)
        feat_layout.addLayout(feat_top)

        self.feat_list = QListWidget()
        self.feat_list.setMinimumHeight(120)
        self.feat_list.setMaximumHeight(200)
        feat_layout.addWidget(self.feat_list)

        feat_btns = QHBoxLayout()
        self.feat_enable_btn = QPushButton("Seçili Özelliği Etkinleştir")
        self.feat_enable_btn.setObjectName("PrimaryButton")
        self.feat_disable_btn = QPushButton("Seçili Özelliği Devre Dışı Bırak")
        feat_btns.addStretch(1)
        feat_btns.addWidget(self.feat_enable_btn)
        feat_btns.addWidget(self.feat_disable_btn)
        feat_layout.addLayout(feat_btns)
        self._all_features: list[WindowsFeatureInfo] = []
        root.addWidget(feat_group)

        self.drive_refresh_btn.clicked.connect(self._refresh_offline_drives)
        self.browse_drive_btn.clicked.connect(self._pick_drive)
        self.driver_browse_btn.clicked.connect(self._pick_driver_dir)
        self.inject_btn.clicked.connect(self._run_inject)
        self.apply_reg_btn.clicked.connect(self._run_reg_tweaks)
        self.scan_appx_btn.clicked.connect(self._scan_appx)
        self.remove_appx_btn.clicked.connect(self._remove_appx)
        self.select_recommended_btn.clicked.connect(self._select_recommended)
        self.clear_appx_btn.clicked.connect(self._clear_selection)
        self.online_update_btn.clicked.connect(self._run_online_update)
        self.scan_catalog_updates_btn.clicked.connect(self._scan_catalog_updates)
        self.apply_catalog_updates_btn.clicked.connect(self._apply_catalog_updates)
        self.scan_oem_drivers_btn.clicked.connect(self._scan_catalog_drivers)
        self.apply_catalog_drivers_btn.clicked.connect(self._apply_catalog_drivers)
        self.update_package_browse_btn.clicked.connect(self._pick_update_package)
        self.add_update_btn.clicked.connect(self._add_update_package)
        self.app_package_browse_btn.clicked.connect(self._pick_app_package)
        self.app_dependencies_btn.clicked.connect(self._pick_dependencies)
        self.app_license_browse_btn.clicked.connect(self._pick_license)
        self.add_app_btn.clicked.connect(self._add_app_package)
        self.feat_scan_btn.clicked.connect(self._scan_features)
        self.feat_filter_edit.textChanged.connect(self._filter_features)
        self.feat_enable_btn.clicked.connect(lambda: self._toggle_feature(True))
        self.feat_disable_btn.clicked.connect(lambda: self._toggle_feature(False))
        self._refresh_offline_drives()

    def _scan_catalog_updates(self) -> None:
        drive = self._get_drive()
        if not drive:
            return
        self.scan_catalog_updates_btn.setEnabled(False)
        self.console.set_progress(15, "Çevrimdışı Windows ve Catalog güncellemeleri taranıyor...")

        def _task():
            return scan_offline_updates(drive, on_output=worker.log_line.emit)

        worker = WorkerThread(_task)
        worker.log_line.connect(self.console.append_log)
        worker.finished_ok.connect(self._on_catalog_updates_loaded)
        worker.failed.connect(self._on_error)
        worker.finished.connect(lambda: self.scan_catalog_updates_btn.setEnabled(True))
        self._worker = worker
        worker.start()

    def _on_catalog_updates_loaded(self, result) -> None:
        info, updates = result
        self.catalog_updates_list.clear()
        for update in updates:
            state = " [ZATEN KURULU]" if update.already_installed else ""
            detail = " • ".join(part for part in (update.last_updated, update.size) if part)
            label = f"{update.title}{state}"
            if detail:
                label += f" — {detail}"
            item = QListWidgetItem(label)
            item.setData(Qt.ItemDataRole.UserRole, update)
            item.setFlags(item.flags() | Qt.ItemFlag.ItemIsUserCheckable)
            item.setCheckState(Qt.CheckState.Unchecked)
            if update.already_installed:
                item.setForeground(Qt.GlobalColor.gray)
                item.setFlags(item.flags() & ~Qt.ItemFlag.ItemIsEnabled)
            self.catalog_updates_list.addItem(item)
        self.catalog_updates_summary.setText(
            f"{info.product_name} {info.display_version} • Build {info.build} • {info.architecture} • "
            f"{len(updates)} sonuç; hiçbir paket otomatik seçilmedi, kurulu KB'ler seçilemez."
        )
        self.console.set_progress(100, f"{len(updates)} Catalog güncellemesi listelendi.")

    def _scan_catalog_drivers(self) -> None:
        drive = self._get_drive()
        if not drive:
            return
        model = self.oem_model_edit.text().strip()
        if not model:
            QMessageBox.warning(self, "Model gerekli", "Bilgisayarın tam modelini girin.")
            return
        manufacturer = self.oem_manufacturer.currentText()
        self.scan_oem_drivers_btn.setEnabled(False)
        self.console.set_progress(15, "OEM sürücüleri Microsoft Update Catalog'da aranıyor...")

        def _task():
            return scan_oem_drivers(drive, manufacturer, model, on_output=worker.log_line.emit)

        worker = WorkerThread(_task)
        worker.log_line.connect(self.console.append_log)
        worker.finished_ok.connect(self._on_catalog_drivers_loaded)
        worker.failed.connect(self._on_error)
        worker.finished.connect(lambda: self.scan_oem_drivers_btn.setEnabled(True))
        self._worker = worker
        worker.start()

    def _on_catalog_drivers_loaded(self, result) -> None:
        info, drivers = result
        self.catalog_drivers_list.clear()
        for driver in drivers:
            detail = " • ".join(part for part in (driver.products, driver.last_updated, driver.size) if part)
            label = driver.title + (f" — {detail}" if detail else "")
            item = QListWidgetItem(label)
            item.setData(Qt.ItemDataRole.UserRole, driver)
            item.setFlags(item.flags() | Qt.ItemFlag.ItemIsUserCheckable)
            item.setCheckState(Qt.CheckState.Unchecked)
            self.catalog_drivers_list.addItem(item)
        self.catalog_drivers_summary.setText(
            f"{len(drivers)} sürücü sonucu • Hedef: {info.product_name} {info.display_version} / {info.architecture}. "
            "Catalog sonuçlarının model eşleşmesini kontrol edip yalnızca istediğiniz paketleri işaretleyin."
        )
        self.console.set_progress(100, f"{len(drivers)} OEM sürücüsü listelendi.")

    def _apply_catalog_updates(self) -> None:
        drive = self._get_drive()
        if not drive:
            return
        selected = [
            self.catalog_updates_list.item(row).data(Qt.ItemDataRole.UserRole)
            for row in range(self.catalog_updates_list.count())
            if self.catalog_updates_list.item(row).checkState() == Qt.CheckState.Checked
        ]
        if not selected:
            QMessageBox.information(self, "Güncelleme seçilmedi", "Önce listeden güncelleme seçin.")
            return
        if QMessageBox.question(
            self, "Çevrimdışı Windows'u Güncelle",
            f"{len(selected)} Microsoft Catalog paketi {drive} Windows'una indirilecek ve eklenecek. "
            "Bu işlem internet ve yönetici yetkisi gerektirir; bazı güncellemeler yeniden başlatma isteyebilir. Devam edilsin mi?",
        ) != QMessageBox.StandardButton.Yes:
            return
        self.apply_catalog_updates_btn.setEnabled(False)
        self.console.set_progress(10, "Catalog güncellemeleri indiriliyor ve uygulanıyor...")

        def _task() -> None:
            for index, update in enumerate(selected, start=1):
                worker.log_line.emit(f"[Catalog] Güncelleme {index}/{len(selected)}: {update.title}")
                apply_catalog_update(drive, update, on_output=worker.log_line.emit)

        worker = WorkerThread(_task)
        worker.log_line.connect(self.console.append_log)
        worker.finished_ok.connect(lambda _: self._done(f"{len(selected)} çevrimdışı güncelleme uygulandı."))
        worker.failed.connect(self._on_error)
        worker.finished.connect(lambda: self.apply_catalog_updates_btn.setEnabled(True))
        self._worker = worker
        worker.start()

    def _apply_catalog_drivers(self) -> None:
        drive = self._get_drive()
        if not drive:
            return
        selected = [
            self.catalog_drivers_list.item(row).data(Qt.ItemDataRole.UserRole)
            for row in range(self.catalog_drivers_list.count())
            if self.catalog_drivers_list.item(row).checkState() == Qt.CheckState.Checked
        ]
        if not selected:
            QMessageBox.information(self, "Sürücü seçilmedi", "Önce listeden sürücü seçin.")
            return
        if QMessageBox.question(
            self, "OEM Sürücülerini Çevrimdışı Windows'a Ekle",
            f"{len(selected)} Microsoft Catalog sürücü paketi {drive} Windows'una indirilecek ve DISM ile eklenecek. "
            "Model eşleşmesini kontrol ettiğinizden emin olun. Devam edilsin mi?",
        ) != QMessageBox.StandardButton.Yes:
            return
        self.apply_catalog_drivers_btn.setEnabled(False)
        self.console.set_progress(10, "OEM sürücüleri indiriliyor ve uygulanıyor...")

        def _task() -> None:
            for index, driver in enumerate(selected, start=1):
                worker.log_line.emit(f"[Catalog] Sürücü {index}/{len(selected)}: {driver.title}")
                apply_catalog_driver(drive, driver, on_output=worker.log_line.emit)

        worker = WorkerThread(_task)
        worker.log_line.connect(self.console.append_log)
        worker.finished_ok.connect(lambda _: self._done(f"{len(selected)} OEM sürücüsü eklendi."))
        worker.failed.connect(self._on_error)
        worker.finished.connect(lambda: self.apply_catalog_drivers_btn.setEnabled(True))
        self._worker = worker
        worker.start()

    def _refresh_offline_drives(self) -> None:
        current = self.drive_combo.currentText().strip()
        self.drive_combo.clear()
        for drv in detect_offline_windows_drives():
            self.drive_combo.addItem(drv)
        if current:
            self.drive_combo.setCurrentText(current)

    def _pick_drive(self) -> None:
        path = QFileDialog.getExistingDirectory(self, "Windows Sürücüsü Seç")
        if path:
            self.drive_combo.setCurrentText(path)

    def _pick_driver_dir(self) -> None:
        path = QFileDialog.getExistingDirectory(self, "Sürücü Klasörü Seç")
        if path:
            self.driver_edit.setText(path)

    def _run_online_update(self) -> None:
        answer = QMessageBox.question(
            self,
            "Windows Update",
            "HMZtoHDD'nin şu anda çalıştığı Windows, Windows Update üzerinden taranıp güncellenecek. "
            "Seçili çevrimdışı sürücü hedef alınmaz. Güncellemeler yeniden başlatma isteyebilir. Devam edilsin mi?",
        )
        if answer != QMessageBox.StandardButton.Yes:
            return
        self.online_update_btn.setEnabled(False)
        self.console.set_progress(10, "Windows Update çevrimiçi taraması başlıyor...")

        def _task() -> None:
            update_running_windows_online(on_output=worker.log_line.emit)

        worker = WorkerThread(_task)
        worker.log_line.connect(self.console.append_log)
        worker.finished_ok.connect(lambda _: self._done("Çalışan Windows için Windows Update tamamlandı."))
        worker.failed.connect(self._on_error)
        worker.finished.connect(lambda: self.online_update_btn.setEnabled(True))
        self._worker = worker
        worker.start()

    def _pick_update_package(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self, "Çevrimdışı Windows Güncellemesi Seç", "", "Windows Paketleri (*.msu *.cab)"
        )
        if path:
            self.update_package_edit.setText(path)

    def _add_update_package(self) -> None:
        drive = self._get_drive()
        package = self.update_package_edit.text().strip()
        if not drive or not package:
            QMessageBox.warning(self, "Eksik Bilgi", "Çevrimdışı Windows sürücüsü ve güncelleme paketi seçin.")
            return
        if QMessageBox.question(
            self, "Güncelleme Paketini Uygula",
            f"{Path(package).name} paketi {drive} çevrimdışı Windows'una uygulanacak. "
            "Paket hedef sürüm ve mimariyle uyumlu olmalıdır. Devam edilsin mi?",
        ) != QMessageBox.StandardButton.Yes:
            return
        self.add_update_btn.setEnabled(False)
        self.console.set_progress(15, "Güncelleme paketi uygulanıyor...")

        def _task() -> None:
            add_offline_windows_update(drive, package, on_output=worker.log_line.emit)

        worker = WorkerThread(_task)
        worker.log_line.connect(self.console.append_log)
        worker.finished_ok.connect(lambda _: self._done("Çevrimdışı güncelleme paketi eklendi."))
        worker.failed.connect(self._on_error)
        worker.finished.connect(lambda: self.add_update_btn.setEnabled(True))
        self._worker = worker
        worker.start()

    def _pick_app_package(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self, "Çevrimdışı Appx Paketi Seç", "", "Appx Paketleri (*.appx *.appxbundle)"
        )
        if path:
            self.app_package_edit.setText(path)

    def _pick_dependencies(self) -> None:
        paths, _ = QFileDialog.getOpenFileNames(
            self, "Appx Bağımlılıklarını Seç", "", "Appx Bağımlılıkları (*.appx)"
        )
        if paths:
            self._app_dependency_paths = paths
            self.app_dependencies_edit.setText(f"{len(paths)} bağımlılık seçildi")

    def _pick_license(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "Appx Lisansını Seç", "", "Lisans XML (*.xml)")
        if path:
            self.app_license_edit.setText(path)
            self.skip_license_chk.setChecked(False)

    def _add_app_package(self) -> None:
        drive = self._get_drive()
        package = self.app_package_edit.text().strip()
        license_file = self.app_license_edit.text().strip() or None
        if not drive or not package:
            QMessageBox.warning(self, "Eksik Bilgi", "Çevrimdışı Windows sürücüsü ve Appx paketi seçin.")
            return
        if QMessageBox.question(
            self, "Uygulamayı Çevrimdışı Windows'a Ekle",
            f"{Path(package).name} {drive} Windows'unda yeni kullanıcılar için hazırlanacak. Devam edilsin mi?",
        ) != QMessageBox.StandardButton.Yes:
            return
        self.add_app_btn.setEnabled(False)
        self.console.set_progress(15, "Appx paketi ekleniyor...")

        def _task() -> None:
            add_offline_provisioned_appx(
                drive, package, dependency_paths=self._app_dependency_paths,
                license_path=license_file, skip_license=self.skip_license_chk.isChecked(),
                on_output=worker.log_line.emit,
            )

        worker = WorkerThread(_task)
        worker.log_line.connect(self.console.append_log)
        worker.finished_ok.connect(lambda _: self._done("Appx uygulaması yeni kullanıcılar için eklendi."))
        worker.failed.connect(self._on_error)
        worker.finished.connect(lambda: self.add_app_btn.setEnabled(True))
        self._worker = worker
        worker.start()

    def _get_drive(self) -> str | None:
        d = self.drive_combo.currentText().strip()
        if not d:
            QMessageBox.warning(self, "Eksik Bilgi", "Lütfen hedef Windows sürücüsünü (örn: W:\\) seçin veya girin.")
            return None
        return d

    def _scan_features(self) -> None:
        drive: str | None = None
        if not self.feat_online_chk.isChecked():
            drive = self._get_drive()
            if not drive:
                return
        self.feat_scan_btn.setEnabled(False)
        self.console.set_busy("Windows özellikleri listeleniyor...")

        worker = WorkerThread(list_windows_features, drive)
        worker.finished_ok.connect(self._on_features_loaded)
        worker.failed.connect(self._on_error)
        worker.finished.connect(lambda: self.feat_scan_btn.setEnabled(True))
        self._worker = worker
        worker.start()

    def _on_features_loaded(self, features: list[WindowsFeatureInfo]) -> None:
        self._all_features = features
        self._filter_features()
        self.console.set_progress(100, f"{len(features)} Windows özelliği listelendi.")

    def _filter_features(self) -> None:
        needle = self.feat_filter_edit.text().strip().casefold()
        self.feat_list.clear()
        for feat in self._all_features:
            if needle and needle not in feat.name.casefold() and needle not in feat.state.casefold():
                continue
            item = QListWidgetItem(f"{feat.name}  [{feat.state}]")
            item.setData(Qt.ItemDataRole.UserRole, feat.name)
            self.feat_list.addItem(item)

    def _toggle_feature(self, enable: bool) -> None:
        item = self.feat_list.currentItem()
        if item is None:
            QMessageBox.information(self, "Seçim Gerekli", "Lütfen listeden bir özellik seçin.")
            return
        feature_name = item.data(Qt.ItemDataRole.UserRole)
        drive: str | None = None
        if not self.feat_online_chk.isChecked():
            drive = self._get_drive()
            if not drive:
                return
        self.feat_enable_btn.setEnabled(False)
        self.feat_disable_btn.setEnabled(False)
        self.console.set_busy(f"{feature_name} güncelleniyor...")

        def _task() -> None:
            set_windows_feature_state(drive, feature_name, enable=enable, on_output=worker.log_line.emit)

        worker = WorkerThread(_task)
        worker.log_line.connect(self.console.append_log)
        worker.finished_ok.connect(lambda _: (
            self._done(f"{feature_name} {'etkinleştirildi' if enable else 'devre dışı bırakıldı'}."),
            self._scan_features(),
        ))
        worker.failed.connect(self._on_error)
        worker.finished.connect(lambda: (
            self.feat_enable_btn.setEnabled(True),
            self.feat_disable_btn.setEnabled(True),
        ))
        self._worker = worker
        worker.start()

    def _run_inject(self) -> None:
        drive = self._get_drive()
        drv_dir = self.driver_edit.text().strip()
        if not drive or not drv_dir:
            return
        self.inject_btn.setEnabled(False)
        self.console.set_progress(15, "Sürücüler enjekte ediliyor...")

        def _task() -> None:
            inject_drivers(drive, drv_dir, on_output=worker.log_line.emit)

        worker = WorkerThread(_task)
        worker.log_line.connect(self.console.append_log)
        worker.finished_ok.connect(lambda _: self._done("Sürücüler eklendi!"))
        worker.failed.connect(self._on_error)
        worker.finished.connect(lambda: self.inject_btn.setEnabled(True))
        self._worker = worker
        worker.start()

    def _run_reg_tweaks(self) -> None:
        drive = self._get_drive()
        if not drive:
            return
        self.apply_reg_btn.setEnabled(False)
        self.console.set_progress(30, "Offline Registry uygulanıyor...")

        def _task() -> None:
            apply_offline_registry_tweaks(
                drive,
                bypass_win11=self.chk_win11.isChecked(),
                disable_telemetry=self.chk_telemetry.isChecked(),
                classic_context_menu=self.chk_classic_menu.isChecked(),
                show_file_extensions=self.chk_extensions.isChecked(),
                disable_bing_search=self.chk_bing.isChecked(),
                on_output=worker.log_line.emit,
            )

        worker = WorkerThread(_task)
        worker.log_line.connect(self.console.append_log)
        worker.finished_ok.connect(lambda _: self._done("Registry ayarları uygulandı!"))
        worker.failed.connect(self._on_error)
        worker.finished.connect(lambda: self.apply_reg_btn.setEnabled(True))
        self._worker = worker
        worker.start()

    def _scan_appx(self) -> None:
        drive = self._get_drive()
        if not drive:
            return
        self.scan_appx_btn.setEnabled(False)
        self.console.set_progress(20, "Appx paketleri taranıyor...")

        worker = WorkerThread(list_provisioned_appx, drive)
        worker.finished_ok.connect(self._on_appx_loaded)
        worker.failed.connect(self._on_error)
        worker.finished.connect(lambda: self.scan_appx_btn.setEnabled(True))
        self._worker = worker
        worker.start()

    def _on_appx_loaded(self, pkgs: list[AppxPackageInfo]) -> None:
        self.appx_list.clear()
        removable = sum(p.recommend_remove for p in pkgs)
        for p in pkgs:
            state = "KALDIRMA ADAYI" if p.recommend_remove else "KORU"
            item = QListWidgetItem(f"[{state}] {p.display_name} ({p.version}) — {p.recommendation_reason}")
            item.setData(Qt.ItemDataRole.UserRole, p.package_name)
            item.setData(Qt.ItemDataRole.UserRole + 1, p.recommend_remove)
            if p.recommend_remove:
                item.setFlags(item.flags() | Qt.ItemFlag.ItemIsUserCheckable)
                item.setCheckState(Qt.CheckState.Checked)
            else:
                item.setFlags(item.flags() & ~Qt.ItemFlag.ItemIsUserCheckable)
            self.appx_list.addItem(item)
        self.appx_summary.setText(
            f"{len(pkgs)} paket bulundu • {removable} kaldırma önerisi • {len(pkgs) - removable} korunacak"
        )
        self.select_recommended_btn.setEnabled(removable > 0)
        self.clear_appx_btn.setEnabled(removable > 0)
        self.console.set_progress(100, f"{len(pkgs)} paket sınıflandırıldı.")

    def _select_recommended(self) -> None:
        for row in range(self.appx_list.count()):
            item = self.appx_list.item(row)
            if item.data(Qt.ItemDataRole.UserRole + 1):
                item.setCheckState(Qt.CheckState.Checked)

    def _clear_selection(self) -> None:
        for row in range(self.appx_list.count()):
            item = self.appx_list.item(row)
            if item.data(Qt.ItemDataRole.UserRole + 1):
                item.setCheckState(Qt.CheckState.Unchecked)

    def _remove_appx(self) -> None:
        drive = self._get_drive()
        if not drive:
            return
        selected: list[str] = []
        for i in range(self.appx_list.count()):
            item = self.appx_list.item(i)
            if item.checkState() == Qt.CheckState.Checked:
                selected.append(item.data(Qt.ItemDataRole.UserRole))
        if not selected:
            QMessageBox.information(self, "Bilgi", "Kaldırmak için en az bir paket işaretleyin.")
            return

        self.remove_appx_btn.setEnabled(False)
        self.console.set_progress(20, f"{len(selected)} paket kaldırılıyor...")

        def _task() -> None:
            remove_provisioned_appx(drive, selected, on_output=worker.log_line.emit)

        worker = WorkerThread(_task)
        worker.log_line.connect(self.console.append_log)
        worker.finished_ok.connect(lambda _: self._done("Seçili paketler kaldırıldı!"))
        worker.failed.connect(self._on_error)
        worker.finished.connect(lambda: self.remove_appx_btn.setEnabled(True))
        self._worker = worker
        worker.start()

    def _done(self, msg: str) -> None:
        self.console.set_progress(100, msg)
        QMessageBox.information(self, "Tamamlandı", msg)

    def _on_error(self, msg: str) -> None:
        self.console.append_log(f"[HATA] {msg}")
        self.console.set_progress(0, "Hata oluştu")
        QMessageBox.critical(self, "Hata", msg)
