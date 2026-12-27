"""Online (/Online) & Offline (/Image) Windows editor tab: drivers, backup, registry, Appx, WUA/Catalog updates, and features."""

from __future__ import annotations

import threading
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

from hmz.core.catalog import (
    CatalogItem,
    apply_catalog_driver,
    apply_catalog_update,
    scan_offline_updates,
    scan_oem_drivers,
)
from hmz.core.offline_editor import (
    AppxPackageInfo,
    OnlineUpdateItem,
    WindowsFeatureInfo,
    add_offline_provisioned_appx,
    add_offline_windows_update,
    apply_offline_registry_tweaks,
    export_host_drivers,
    inject_drivers,
    install_running_windows_updates,
    list_provisioned_appx,
    list_windows_features,
    remove_provisioned_appx,
    scan_running_windows_updates,
    set_windows_feature_state,
)
from hmz.core.system_helpers import detect_offline_windows_drives, format_mb
from hmz.ui.assets import load_icon, make_banner_label
from hmz.ui.widgets.log_console import LogConsole, WorkerThread


class OfflineTab(QWidget):
    """Tab for servicing BOTH the running Windows (/Online) and an offline Windows installation (/Image)."""

    def __init__(self, console: LogConsole, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.console = console
        self._worker: WorkerThread | None = None
        self._cancel_event = threading.Event()
        self._app_dependency_paths: list[str] = []
        self._all_features: list[WindowsFeatureInfo] = []

        root = QVBoxLayout(self)
        root.setSpacing(12)
        root.addWidget(make_banner_label("banners/offline_banner.png"))

        # 1. Target Windows selector (Online OR Offline)
        drv_group = QGroupBox("1. Hedef Windows (Çalışan /Online veya Çevrimdışı /Image)")
        drv_form = QFormLayout(drv_group)

        self.target_mode_combo = QComboBox()
        self.target_mode_combo.addItem("Bu bilgisayarda çalışan Windows (/Online — Error 87 yok)", "online")
        self.target_mode_combo.addItem("Başka diskteki çevrimdışı Windows (/Image:W:\\)", "offline")
        drv_form.addRow("Hedef Modu:", self.target_mode_combo)

        drv_row = QHBoxLayout()
        self.drive_combo = QComboBox()
        self.drive_combo.setEditable(True)
        self.drive_combo.setPlaceholderText("Örn: W:\\ veya D:\\")
        self.drive_refresh_btn = QPushButton("Yenile")
        self.browse_drive_btn = QPushButton("Klasör/Sürücü Seç")
        drv_row.addWidget(self.drive_combo, 1)
        drv_row.addWidget(self.drive_refresh_btn)
        drv_row.addWidget(self.browse_drive_btn)
        drv_form.addRow("Çevrimdışı Sürücü:", drv_row)
        root.addWidget(drv_group)

        # 2. Drivers (Injection + Host Backup)
        inf_group = QGroupBox("2. Sürücü (Driver) Enjeksiyonu & Sürücü Yedekleme")
        inf_layout = QVBoxLayout(inf_group)
        inf_row = QHBoxLayout()
        self.driver_edit = QLineEdit()
        self.driver_edit.setPlaceholderText(".inf sürücü klasörü...")
        self.driver_browse_btn = QPushButton("Klasör Seç")
        self.inject_btn = QPushButton(load_icon("icons/driver_chip.png"), "Sürücüleri Ekle (Hata Toleranslı)")
        self.backup_drivers_btn = QPushButton("Bu PC'nin Sürücülerini Yedekle")
        inf_row.addWidget(self.driver_edit, 1)
        inf_row.addWidget(self.driver_browse_btn)
        inf_row.addWidget(self.inject_btn)
        inf_row.addWidget(self.backup_drivers_btn)
        inf_layout.addLayout(inf_row)
        inf_note = QLabel(
            "Çalışan Windows'ta pnputil, çevrimdışı Windows'ta DISM kullanılır. Tek bir uyumsuz .inf dosyası diğer sürücüleri iptal etmez."
        )
        inf_note.setWordWrap(True)
        inf_note.setStyleSheet("color: #94a3b8;")
        inf_layout.addWidget(inf_note)
        root.addWidget(inf_group)

        # 3. Registry Tweaks (Online & Offline)
        reg_group = QGroupBox("3. Registry İnce Ayarları (Çalışan & Çevrimdışı)")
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

        # 4. Provisioned Appx Bloatware Cleaner (Online & Offline)
        appx_group = QGroupBox("4. Kurulu Appx Uygulamaları (Çalışan /Online & Çevrimdışı)")
        appx_layout = QVBoxLayout(appx_group)
        appx_btns = QHBoxLayout()
        self.scan_appx_btn = QPushButton("Appx Paketlerini Tara")
        self.select_recommended_btn = QPushButton("Güvenli Adayları Seç")
        self.select_comprehensive_btn = QPushButton("Kapsamlı Adayları Seç")
        self.clear_appx_btn = QPushButton("Seçimi Temizle")
        self.remove_appx_btn = QPushButton("Seçili Paketleri Kaldır")
        self.select_recommended_btn.setEnabled(False)
        self.select_comprehensive_btn.setEnabled(False)
        self.clear_appx_btn.setEnabled(False)
        for b in (
            self.scan_appx_btn,
            self.select_recommended_btn,
            self.select_comprehensive_btn,
            self.clear_appx_btn,
            self.remove_appx_btn,
        ):
            appx_btns.addWidget(b)
        appx_layout.addLayout(appx_btns)
        self.appx_summary = QLabel("Paketler taranmadı.")
        self.appx_summary.setWordWrap(True)
        appx_layout.addWidget(self.appx_summary)
        self.appx_list = QListWidget()
        self.appx_list.setMinimumHeight(130)
        self.appx_list.setMaximumHeight(200)
        appx_layout.addWidget(self.appx_list)
        root.addWidget(appx_group)

        # 5. Windows Update (Online WUA Selective + Microsoft Update Catalog Online/Offline + OEM Drivers)
        catalog_group = QGroupBox("5. Windows Update (Çalışan WUA) & Microsoft Update Catalog")
        catalog_layout = QVBoxLayout(catalog_group)

        wua_header = QHBoxLayout()
        wua_header.addWidget(QLabel("Çalışan Windows — Windows Update Agent (WUA):"))
        wua_header.addStretch(1)
        self.wua_scan_btn = QPushButton("Çalışan Windows'u Tara (WUA)")
        self.wua_install_btn = QPushButton("Seçili WUA Güncellemelerini Kur")
        self.wua_install_btn.setObjectName("PrimaryButton")
        self.wua_install_btn.setEnabled(False)
        wua_header.addWidget(self.wua_scan_btn)
        wua_header.addWidget(self.wua_install_btn)
        catalog_layout.addLayout(wua_header)

        self.wua_list = QListWidget()
        self.wua_list.setMinimumHeight(85)
        self.wua_list.setMaximumHeight(150)
        catalog_layout.addWidget(self.wua_list)
        self.wua_summary = QLabel("Çalışan Windows güncellemeleri henüz taranmadı.")
        self.wua_summary.setWordWrap(True)
        catalog_layout.addWidget(self.wua_summary)

        updates_header = QHBoxLayout()
        updates_header.addWidget(QLabel("Microsoft Update Catalog — Toplu Güncellemeler (Çalışan & Çevrimdışı):"))
        updates_header.addStretch(1)
        self.scan_catalog_updates_btn = QPushButton("Hedef Windows'u Catalog'da Tara")
        self.apply_catalog_updates_btn = QPushButton("Seçilen Catalog Güncellemelerini Uygula")
        self.apply_catalog_updates_btn.setObjectName("PrimaryButton")
        updates_header.addWidget(self.scan_catalog_updates_btn)
        updates_header.addWidget(self.apply_catalog_updates_btn)
        catalog_layout.addLayout(updates_header)
        self.catalog_updates_list = QListWidget()
        self.catalog_updates_list.setMinimumHeight(95)
        self.catalog_updates_list.setMaximumHeight(165)
        catalog_layout.addWidget(self.catalog_updates_list)
        self.catalog_updates_summary = QLabel("Henüz Catalog taraması yapılmadı.")
        self.catalog_updates_summary.setWordWrap(True)
        catalog_layout.addWidget(self.catalog_updates_summary)

        oem_form = QFormLayout()
        self.oem_manufacturer = QComboBox()
        self.oem_manufacturer.addItems(["Dell", "HP", "Lenovo", "ASUS", "Acer", "MSI", "Microsoft", "Diğer"])
        self.oem_manufacturer.setEditable(True)
        self.oem_manufacturer.setCurrentText("Dell")
        self.oem_model_edit = QLineEdit()
        self.oem_model_edit.setPlaceholderText("Örn: Latitude 5440 veya ThinkPad T14 Gen 4")
        oem_row = QHBoxLayout()
        oem_row.addWidget(self.oem_manufacturer)
        oem_row.addWidget(self.oem_model_edit, 1)
        self.scan_oem_drivers_btn = QPushButton("OEM Sürücüleri Tara")
        oem_row.addWidget(self.scan_oem_drivers_btn)
        oem_form.addRow("Catalog OEM Sürücü:", oem_row)
        catalog_layout.addLayout(oem_form)

        self.catalog_drivers_list = QListWidget()
        self.catalog_drivers_list.setMinimumHeight(90)
        self.catalog_drivers_list.setMaximumHeight(160)
        catalog_layout.addWidget(self.catalog_drivers_list)
        driver_actions = QHBoxLayout()
        self.apply_catalog_drivers_btn = QPushButton("Seçilen OEM Sürücülerini Uygula")
        self.apply_catalog_drivers_btn.setObjectName("PrimaryButton")
        driver_actions.addStretch(1)
        driver_actions.addWidget(self.apply_catalog_drivers_btn)
        catalog_layout.addLayout(driver_actions)
        self.catalog_drivers_summary = QLabel(
            "POST tabanlı Catalog çözücü + yönlendirme/SHA-256 doğrulaması ile hem çalışan hem çevrimdışı Windows'a uygulanır."
        )
        self.catalog_drivers_summary.setWordWrap(True)
        catalog_layout.addWidget(self.catalog_drivers_summary)
        root.addWidget(catalog_group)

        # 6. Local Update (.msu/.cab) & Provisioned Appx Installer
        package_group = QGroupBox("6. Yerel Güncelleme (.msu / .cab) ve Appx Paketi Ekle")
        package_form = QFormLayout(package_group)
        update_row = QHBoxLayout()
        self.update_package_edit = QLineEdit()
        self.update_package_edit.setPlaceholderText("Windows güncellemesi (.msu / .cab)")
        self.update_package_browse_btn = QPushButton("Paket Seç")
        self.add_update_btn = QPushButton("Güncellemeyi Uygula")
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
        root.addWidget(package_group)

        # 7. Windows Optional Features (Online & Offline)
        feat_group = QGroupBox("7. Windows İsteğe Bağlı Özellikleri (.NET 3.5, WSL, Hyper-V, Sandbox vb.)")
        feat_layout = QVBoxLayout(feat_group)
        feat_top = QHBoxLayout()
        self.feat_filter_edit = QLineEdit()
        self.feat_filter_edit.setPlaceholderText("Özellik ara (ör. NetFx3, WSL, Hyper-V, Sandbox)...")
        self.feat_scan_btn = QPushButton("Özellikleri Listele")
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
        root.addWidget(feat_group)

        self._action_buttons = [
            self.inject_btn,
            self.backup_drivers_btn,
            self.apply_reg_btn,
            self.scan_appx_btn,
            self.remove_appx_btn,
            self.wua_scan_btn,
            self.wua_install_btn,
            self.scan_catalog_updates_btn,
            self.apply_catalog_updates_btn,
            self.scan_oem_drivers_btn,
            self.apply_catalog_drivers_btn,
            self.add_update_btn,
            self.add_app_btn,
            self.feat_scan_btn,
            self.feat_enable_btn,
            self.feat_disable_btn,
        ]

        # Wire events
        self.target_mode_combo.currentIndexChanged.connect(self._on_target_mode_changed)
        self.drive_refresh_btn.clicked.connect(self._refresh_offline_drives)
        self.browse_drive_btn.clicked.connect(self._pick_drive)
        self.driver_browse_btn.clicked.connect(self._pick_driver_dir)
        self.inject_btn.clicked.connect(self._run_inject)
        self.backup_drivers_btn.clicked.connect(self._backup_host_drivers)
        self.apply_reg_btn.clicked.connect(self._run_reg_tweaks)
        self.scan_appx_btn.clicked.connect(self._scan_appx)
        self.select_recommended_btn.clicked.connect(self._select_recommended)
        self.select_comprehensive_btn.clicked.connect(self._select_comprehensive)
        self.clear_appx_btn.clicked.connect(self._clear_selection)
        self.remove_appx_btn.clicked.connect(self._remove_appx)
        self.wua_scan_btn.clicked.connect(self._scan_wua_updates)
        self.wua_install_btn.clicked.connect(self._install_wua_updates)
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
        self._on_target_mode_changed()

    def _is_busy(self) -> bool:
        return self._worker is not None and self._worker.isRunning()

    def _set_busy_ui(self, busy: bool, status: str = "") -> None:
        for btn in self._action_buttons:
            btn.setEnabled(not busy)
        if not busy:
            self.wua_install_btn.setEnabled(self.wua_list.count() > 0)
            self.console.set_cancel_handler(None)
        elif status:
            self.console.set_busy(status)

    def _on_target_mode_changed(self) -> None:
        offline = self.target_mode_combo.currentData() == "offline"
        self.drive_combo.setEnabled(offline)
        self.drive_refresh_btn.setEnabled(offline)
        self.browse_drive_btn.setEnabled(offline)

    def _get_target(self) -> str | None:
        """Return `'online'` or offline drive string; return `None` if offline drive is missing."""
        if self.target_mode_combo.currentData() == "online":
            return "online"
        d = self.drive_combo.currentText().strip()
        if not d:
            QMessageBox.warning(self, "Eksik Bilgi", "Lütfen hedef çevrimdışı Windows sürücüsünü (örn: W:\\) seçin.")
            return None
        return d

    def _run_worker(self, task_fn, on_ok, status: str, *, cancellable: bool = True) -> None:
        if self._is_busy():
            QMessageBox.information(self, "İşlem Sürüyor", "Bu sekmede zaten devam eden bir işlem var.")
            return
        self._cancel_event.clear()
        self._set_busy_ui(True, status)
        if cancellable:
            self.console.set_cancel_handler(self._cancel_event.set)

        worker = WorkerThread(task_fn)
        worker.log_line.connect(self.console.append_log)
        worker.finished_ok.connect(on_ok)
        worker.failed.connect(self._on_error)
        worker.finished.connect(lambda: self._set_busy_ui(False))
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

    def _run_inject(self) -> None:
        target = self._get_target()
        drv_dir = self.driver_edit.text().strip()
        if not target or not drv_dir:
            QMessageBox.warning(self, "Eksik Bilgi", "Hedef Windows ve .inf sürücü klasörü seçin.")
            return

        def _task():
            return inject_drivers(
                target,
                drv_dir,
                tolerant=True,
                on_output=self._worker.log_line.emit,
                cancel_event=self._cancel_event,
            )

        self._run_worker(
            _task,
            lambda res: self._done(f"Sürücü işlemi tamamlandı: {res[0]} başarılı, {res[1]} atlandı."),
            "Sürücüler ekleniyor...",
        )

    def _backup_host_drivers(self) -> None:
        dest = QFileDialog.getExistingDirectory(self, "Sürücü Yedeği İçin Klasör Seç")
        if not dest:
            return

        def _task():
            return export_host_drivers(dest, on_output=self._worker.log_line.emit, cancel_event=self._cancel_event)

        self._run_worker(
            _task,
            lambda p: self._done(f"Bu bilgisayarın 3. parti sürücüleri yedeklendi:\n{p}"),
            "Sürücüler yedekleniyor (pnputil)...",
        )

    def _run_reg_tweaks(self) -> None:
        target = self._get_target()
        if not target:
            return

        def _task():
            apply_offline_registry_tweaks(
                target,
                bypass_win11=self.chk_win11.isChecked(),
                disable_telemetry=self.chk_telemetry.isChecked(),
                classic_context_menu=self.chk_classic_menu.isChecked(),
                show_file_extensions=self.chk_extensions.isChecked(),
                disable_bing_search=self.chk_bing.isChecked(),
                on_output=self._worker.log_line.emit,
            )

        self._run_worker(_task, lambda _: self._done("Registry ayarları uygulandı!"), "Registry ayarları uygulanıyor...", cancellable=False)

    def _scan_appx(self) -> None:
        target = self._get_target()
        if not target:
            return
        self._run_worker(lambda: list_provisioned_appx(target), self._on_appx_loaded, "Appx paketleri taranıyor...", cancellable=False)

    def _on_appx_loaded(self, pkgs: list[AppxPackageInfo]) -> None:
        self.appx_list.clear()
        safe = sum(p.recommend_remove for p in pkgs)
        comp = sum(p.comprehensive_candidate for p in pkgs)
        for p in pkgs:
            profile = "safe" if p.recommend_remove else ("comprehensive" if p.comprehensive_candidate else "keep")
            badge = "GÜVENLİ ADAY" if profile == "safe" else ("KAPSAMLI ADAY" if profile == "comprehensive" else "KORU")
            item = QListWidgetItem(f"[{badge}] {p.display_name} ({p.version}) — {p.recommendation_reason}")
            item.setData(Qt.ItemDataRole.UserRole, p.package_name)
            item.setData(Qt.ItemDataRole.UserRole + 1, profile)
            if profile != "keep":
                item.setFlags(item.flags() | Qt.ItemFlag.ItemIsUserCheckable)
                item.setCheckState(Qt.CheckState.Checked if profile == "safe" else Qt.CheckState.Unchecked)
            else:
                item.setFlags(item.flags() & ~Qt.ItemFlag.ItemIsUserCheckable)
            self.appx_list.addItem(item)
        self.appx_summary.setText(
            f"{len(pkgs)} paket • {safe} güvenli aday • {comp} kapsamlı aday • {len(pkgs) - safe - comp} korunacak"
        )
        self.select_recommended_btn.setEnabled(safe > 0)
        self.select_comprehensive_btn.setEnabled(safe + comp > 0)
        self.clear_appx_btn.setEnabled(safe + comp > 0)
        self.console.set_progress(100, f"{len(pkgs)} Appx paketi listelendi.")

    def _select_recommended(self) -> None:
        for row in range(self.appx_list.count()):
            item = self.appx_list.item(row)
            prof = item.data(Qt.ItemDataRole.UserRole + 1)
            if prof != "keep":
                item.setCheckState(Qt.CheckState.Checked if prof == "safe" else Qt.CheckState.Unchecked)

    def _select_comprehensive(self) -> None:
        for row in range(self.appx_list.count()):
            item = self.appx_list.item(row)
            if item.data(Qt.ItemDataRole.UserRole + 1) != "keep":
                item.setCheckState(Qt.CheckState.Checked)

    def _clear_selection(self) -> None:
        for row in range(self.appx_list.count()):
            item = self.appx_list.item(row)
            if item.data(Qt.ItemDataRole.UserRole + 1) != "keep":
                item.setCheckState(Qt.CheckState.Unchecked)

    def _remove_appx(self) -> None:
        target = self._get_target()
        if not target:
            return
        selected = [
            self.appx_list.item(i).data(Qt.ItemDataRole.UserRole)
            for i in range(self.appx_list.count())
            if self.appx_list.item(i).checkState() == Qt.CheckState.Checked
        ]
        if not selected:
            QMessageBox.information(self, "Bilgi", "Kaldırmak için en az bir paket işaretleyin.")
            return

        def _task():
            remove_provisioned_appx(target, selected, allow_comprehensive=True, on_output=self._worker.log_line.emit)

        self._run_worker(_task, lambda _: self._done(f"{len(selected)} paket kaldırıldı!"), f"{len(selected)} Appx kaldırılıyor...", cancellable=False)

    def _scan_wua_updates(self) -> None:
        def _task():
            return scan_running_windows_updates(on_output=self._worker.log_line.emit, cancel_event=self._cancel_event)

        self._run_worker(_task, self._on_wua_loaded, "Çalışan Windows güncellemeleri taranıyor (WUA)...")

    def _on_wua_loaded(self, updates: list[OnlineUpdateItem]) -> None:
        self.wua_list.clear()
        for upd in updates:
            kb_str = f" [{', '.join(upd.kb_articles)}]" if upd.kb_articles else ""
            sz_str = f" — {format_mb(upd.size_bytes)}" if upd.size_bytes > 0 else ""
            item = QListWidgetItem(f"{upd.title}{kb_str}{sz_str}")
            item.setData(Qt.ItemDataRole.UserRole, upd.update_id)
            item.setFlags(item.flags() | Qt.ItemFlag.ItemIsUserCheckable)
            item.setCheckState(Qt.CheckState.Checked)
            self.wua_list.addItem(item)
        self.wua_install_btn.setEnabled(len(updates) > 0)
        self.wua_summary.setText(
            f"{len(updates)} uygulanabilir güncelleme bulundu. İstediklerinizi seçip 'Seçili WUA Güncellemelerini Kur' butonuna basın."
            if updates
            else "Çalışan Windows güncel! Uygulanabilir güncelleme bulunamadı."
        )
        self.console.set_progress(100, f"WUA taraması tamamlandı ({len(updates)} sonuç).")

    def _install_wua_updates(self) -> None:
        selected_ids = [
            self.wua_list.item(i).data(Qt.ItemDataRole.UserRole)
            for i in range(self.wua_list.count())
            if self.wua_list.item(i).checkState() == Qt.CheckState.Checked
        ]
        if not selected_ids:
            QMessageBox.information(self, "Seçim Gerekli", "Lütfen kurmak için en az bir WUA güncellemesi seçin.")
            return
        if QMessageBox.question(
            self,
            "Windows Update Onayı",
            f"Seçilen {len(selected_ids)} güncelleme çalışan Windows'a indirilip kurulacak. Devam edilsin mi?",
        ) != QMessageBox.StandardButton.Yes:
            return

        def _task():
            return install_running_windows_updates(
                selected_ids,
                on_output=self._worker.log_line.emit,
                cancel_event=self._cancel_event,
            )

        self._run_worker(
            _task,
            lambda reboot: self._done(
                "Seçili Windows güncellemeleri kuruldu!"
                + (" (Yeniden başlatma gerekiyor)" if reboot else "")
            ),
            "Seçili WUA güncellemeleri indiriliyor ve kuruluyor...",
        )

    def _scan_catalog_updates(self) -> None:
        target = self._get_target()
        if not target:
            return

        def _task():
            return scan_offline_updates(target, on_output=self._worker.log_line.emit)

        self._run_worker(_task, self._on_catalog_updates_loaded, "Hedef Windows ve Catalog güncellemeleri taranıyor...", cancellable=False)

    def _on_catalog_updates_loaded(self, result) -> None:
        info, updates = result
        self.catalog_updates_list.clear()
        for update in updates:
            state = " [ZATEN KURULU]" if update.already_installed else ""
            detail = " • ".join(part for part in (update.last_updated, update.size) if part)
            label = f"{update.title}{state}" + (f" — {detail}" if detail else "")
            item = QListWidgetItem(label)
            item.setData(Qt.ItemDataRole.UserRole, update)
            item.setFlags(item.flags() | Qt.ItemFlag.ItemIsUserCheckable)
            item.setCheckState(Qt.CheckState.Unchecked)
            if update.already_installed:
                item.setForeground(Qt.GlobalColor.gray)
                item.setFlags(item.flags() & ~Qt.ItemFlag.ItemIsEnabled)
            self.catalog_updates_list.addItem(item)
        self.catalog_updates_summary.setText(
            f"{info.product_name} {info.display_version} • Build {info.build} • {info.architecture} ({info.drive}) • "
            f"{len(updates)} sonuç bulundu."
        )
        self.console.set_progress(100, f"{len(updates)} Catalog güncellemesi listelendi.")

    def _apply_catalog_updates(self) -> None:
        target = self._get_target()
        if not target:
            return
        selected: list[CatalogItem] = [
            self.catalog_updates_list.item(row).data(Qt.ItemDataRole.UserRole)
            for row in range(self.catalog_updates_list.count())
            if self.catalog_updates_list.item(row).checkState() == Qt.CheckState.Checked
        ]
        if not selected:
            QMessageBox.information(self, "Güncelleme seçilmedi", "Önce listeden güncelleme seçin.")
            return
        if QMessageBox.question(
            self,
            "Catalog Güncelleme Onayı",
            f"{len(selected)} Microsoft Catalog paketi indirilecek, SHA-256 ile doğrulanacak ve hedef Windows'a ({target}) uygulanacak.\nDevam edilsin mi?",
        ) != QMessageBox.StandardButton.Yes:
            return

        def _task() -> None:
            for idx, update in enumerate(selected, start=1):
                self._worker.log_line.emit(f"[Catalog] Güncelleme {idx}/{len(selected)}: {update.title}")
                apply_catalog_update(target, update, on_output=self._worker.log_line.emit, cancel_event=self._cancel_event)

        self._run_worker(_task, lambda _: self._done(f"{len(selected)} Catalog güncellemesi uygulandı."), "Catalog güncellemeleri uygulanıyor...")

    def _scan_catalog_drivers(self) -> None:
        target = self._get_target()
        if not target:
            return
        model = self.oem_model_edit.text().strip()
        if not model:
            QMessageBox.warning(self, "Model gerekli", "Bilgisayarın tam modelini girin.")
            return
        manufacturer = self.oem_manufacturer.currentText()

        def _task():
            return scan_oem_drivers(target, manufacturer, model, on_output=self._worker.log_line.emit)

        self._run_worker(_task, self._on_catalog_drivers_loaded, "OEM sürücüleri Microsoft Update Catalog'da aranıyor...", cancellable=False)

    def _on_catalog_drivers_loaded(self, result) -> None:
        info, drivers = result
        self.catalog_drivers_list.clear()
        for driver in drivers:
            detail = " • ".join(part for part in (driver.products, driver.last_updated, driver.size) if part)
            item = QListWidgetItem(driver.title + (f" — {detail}" if detail else ""))
            item.setData(Qt.ItemDataRole.UserRole, driver)
            item.setFlags(item.flags() | Qt.ItemFlag.ItemIsUserCheckable)
            item.setCheckState(Qt.CheckState.Unchecked)
            self.catalog_drivers_list.addItem(item)
        self.catalog_drivers_summary.setText(
            f"{len(drivers)} OEM sürücü sonucu • Hedef: {info.product_name} {info.display_version} / {info.architecture}."
        )
        self.console.set_progress(100, f"{len(drivers)} OEM sürücüsü listelendi.")

    def _apply_catalog_drivers(self) -> None:
        target = self._get_target()
        if not target:
            return
        selected: list[CatalogItem] = [
            self.catalog_drivers_list.item(row).data(Qt.ItemDataRole.UserRole)
            for row in range(self.catalog_drivers_list.count())
            if self.catalog_drivers_list.item(row).checkState() == Qt.CheckState.Checked
        ]
        if not selected:
            QMessageBox.information(self, "Sürücü seçilmedi", "Önce listeden sürücü seçin.")
            return
        if QMessageBox.question(
            self,
            "OEM Sürücü Onayı",
            f"{len(selected)} Microsoft Catalog sürücü paketi indirilecek ve hedef Windows'a ({target}) eklenecek.\nDevam edilsin mi?",
        ) != QMessageBox.StandardButton.Yes:
            return

        def _task() -> None:
            for idx, driver in enumerate(selected, start=1):
                self._worker.log_line.emit(f"[Catalog] Sürücü {idx}/{len(selected)}: {driver.title}")
                apply_catalog_driver(target, driver, on_output=self._worker.log_line.emit, cancel_event=self._cancel_event)

        self._run_worker(_task, lambda _: self._done(f"{len(selected)} OEM sürücüsü uygulandı."), "OEM sürücüleri uygulanıyor...")

    def _pick_update_package(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "Windows Güncellemesi Seç", "", "Windows Paketleri (*.msu *.cab)")
        if path:
            self.update_package_edit.setText(path)

    def _add_update_package(self) -> None:
        target = self._get_target()
        package = self.update_package_edit.text().strip()
        if not target or not package:
            QMessageBox.warning(self, "Eksik Bilgi", "Hedef Windows ve .msu/.cab güncelleme paketi seçin.")
            return
        if QMessageBox.question(
            self, "Güncelleme Paketini Uygula", f"{Path(package).name} paketi hedef Windows'a ({target}) uygulanacak. Devam edilsin mi?",
        ) != QMessageBox.StandardButton.Yes:
            return

        def _task() -> None:
            add_offline_windows_update(target, package, on_output=self._worker.log_line.emit, cancel_event=self._cancel_event)

        self._run_worker(_task, lambda _: self._done("Güncelleme paketi uygulandı."), "Güncelleme paketi uygulanıyor...")

    def _pick_app_package(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "Appx Paketi Seç", "", "Appx Paketleri (*.appx *.appxbundle)")
        if path:
            self.app_package_edit.setText(path)

    def _pick_dependencies(self) -> None:
        paths, _ = QFileDialog.getOpenFileNames(self, "Appx Bağımlılıkları Seç", "", "Appx (*.appx)")
        if paths:
            self._app_dependency_paths = paths
            self.app_dependencies_edit.setText(", ".join(Path(p).name for p in paths))

    def _pick_license(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "Lisans XML Seç", "", "XML (*.xml)")
        if path:
            self.app_license_edit.setText(path)

    def _add_app_package(self) -> None:
        target = self._get_target()
        package = self.app_package_edit.text().strip()
        if not target or not package:
            QMessageBox.warning(self, "Eksik Bilgi", "Hedef Windows ve .appx/.appxbundle paketi seçin.")
            return
        license_file = self.app_license_edit.text().strip() or None

        def _task() -> None:
            add_offline_provisioned_appx(
                target,
                package,
                dependency_paths=self._app_dependency_paths,
                license_path=license_file,
                skip_license=self.skip_license_chk.isChecked(),
                on_output=self._worker.log_line.emit,
            )

        self._run_worker(_task, lambda _: self._done("Appx uygulaması yeni kullanıcılar için eklendi."), "Appx ekleniyor...", cancellable=False)

    def _scan_features(self) -> None:
        target = self._get_target()
        if not target:
            return
        drive_arg = None if target == "online" else target
        self._run_worker(lambda: list_windows_features(drive_arg), self._on_features_loaded, "Windows özellikleri listeleniyor...", cancellable=False)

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
        target = self._get_target()
        if not target:
            return
        drive_arg = None if target == "online" else target

        def _task() -> None:
            set_windows_feature_state(drive_arg, feature_name, enable=enable, on_output=self._worker.log_line.emit)

        self._run_worker(
            _task,
            lambda _: self._done(f"{feature_name} {'etkinleştirildi' if enable else 'devre dışı bırakıldı'}."),
            f"{feature_name} güncelleniyor...",
            cancellable=False,
        )

    def _done(self, msg: str) -> None:
        self.console.set_progress(100, msg)
        QMessageBox.information(self, "Tamamlandı", msg)

    def _on_error(self, msg: str) -> None:
        self.console.append_log(f"[HATA] {msg}")
        self.console.set_progress(0, "Hata oluştu")
        QMessageBox.critical(self, "Hata", msg)
