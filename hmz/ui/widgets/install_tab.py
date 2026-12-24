"""WinToHDD-style direct HDD/SSD installation tab."""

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
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from hmz.core.disk_manager import DiskInfo, list_disks
from hmz.core.installer import InstallOptions, install_windows
from hmz.core.iso_manager import WimEdition, dismount_iso, find_install_image, get_wim_editions, mount_iso
from hmz.core.unattend import UnattendConfig
from hmz.ui.assets import load_icon, make_banner_label
from hmz.ui.widgets.log_console import LogConsole, WorkerThread


class InstallTab(QWidget):
    """Tab for installing Windows directly from ISO/WIM/ESD to an HDD/SSD."""

    def __init__(self, console: LogConsole, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.console = console
        self._disks: list[DiskInfo] = []
        self._editions: list[WimEdition] = []
        self._worker: WorkerThread | None = None
        self._cancel_event = threading.Event()

        root = QVBoxLayout(self)
        root.setSpacing(12)
        root.addWidget(make_banner_label("banners/install_banner.png"))

        src_group = QGroupBox("1. Windows Kaynağı (ISO / WIM / ESD)")
        src_form = QFormLayout(src_group)

        src_row = QHBoxLayout()
        self.source_edit = QLineEdit()
        self.source_edit.setPlaceholderText("Windows .iso, install.wim veya install.esd seçin...")
        self.browse_btn = QPushButton("Gözat")
        self.inspect_btn = QPushButton("Sürümleri Oku")
        src_row.addWidget(self.source_edit, 1)
        src_row.addWidget(self.browse_btn)
        src_row.addWidget(self.inspect_btn)
        src_form.addRow("Kaynak Dosya:", src_row)

        self.edition_combo = QComboBox()
        src_form.addRow("Windows Sürümü:", self.edition_combo)
        self.edition_combo.currentIndexChanged.connect(self._update_install_options)
        root.addWidget(src_group)

        disk_group = QGroupBox("2. Hedef Disk ve Bölümleme")
        disk_form = QFormLayout(disk_group)

        disk_row = QHBoxLayout()
        self.disk_combo = QComboBox()
        self.refresh_disks_btn = QPushButton(load_icon("icons/disk_drive.png"), "Diskleri Yenile")
        disk_row.addWidget(self.disk_combo, 1)
        disk_row.addWidget(self.refresh_disks_btn)
        disk_form.addRow("Hedef Disk:", disk_row)

        self.boot_combo = QComboBox()
        self.boot_combo.addItems(["UEFI (GPT)", "Legacy (MBR)"])
        disk_form.addRow("Önyükleme Modu:", self.boot_combo)

        self.wipe_checkbox = QCheckBox("Hedef diski temizle ve otomatik bölümle (Önerilen)")
        self.wipe_checkbox.setChecked(True)
        disk_form.addRow("", self.wipe_checkbox)

        split_row = QHBoxLayout()
        self.win_size_spin = QSpinBox()
        self.win_size_spin.setRange(0, 4096)
        self.win_size_spin.setValue(0)
        self.win_size_spin.setSuffix(" GB")
        self.win_size_spin.setSpecialValueText("Tüm Disk")
        self.win_size_spin.setToolTip("0 = Tüm diski kullanır. 20+ GB girerseniz kalan alan ayrı Veri (Data) bölümü yapılır.")
        self.winre_chk = QCheckBox("Kurtarma (WinRE) bölümü oluştur")
        split_row.addWidget(self.win_size_spin)
        split_row.addWidget(self.winre_chk)
        split_row.addStretch(1)
        self.split_widget = QWidget()
        self.split_widget.setLayout(split_row)
        disk_form.addRow("Windows (C:) Boyutu:", self.split_widget)

        part_row = QHBoxLayout()
        self.win_part_combo = QComboBox()
        self.win_part_combo.setEditable(True)
        self.win_part_combo.setPlaceholderText("Örn: W")
        self.efi_part_combo = QComboBox()
        self.efi_part_combo.setEditable(True)
        self.efi_part_combo.setPlaceholderText("Örn: S")
        part_row.addWidget(QLabel("Windows Bölümü:"))
        part_row.addWidget(self.win_part_combo, 1)
        part_row.addWidget(QLabel("EFI/Boot Bölümü:"))
        part_row.addWidget(self.efi_part_combo, 1)
        self.existing_part_widget = QWidget()
        self.existing_part_widget.setLayout(part_row)
        self.existing_part_widget.setVisible(False)
        disk_form.addRow("Mevcut Bölümler:", self.existing_part_widget)

        root.addWidget(disk_group)

        opt_group = QGroupBox("3. Kurulum Seçenekleri")
        opt_layout = QVBoxLayout(opt_group)
        self.unattend_chk = QCheckBox(
            "Katılımsız kurulum: ilk açılış ekranlarını atla (isteğe bağlı)"
        )
        self.unattend_chk.setChecked(False)
        self.unattend_chk.setToolTip(
            "Kapalıyken Windows ilk açılışta bölge, klavye ve hesap kurulum ekranlarını gösterir. "
            "Açıkken autounattend.xml ile yerel kullanıcı/parola ayarlanır ve bu ekranlar atlanır."
        )
        opt_layout.addWidget(self.unattend_chk)
        self.optimize_win11_chk = QCheckBox(
            "Windows 11'i optimize et (isteğe bağlı uygulamalar + tanılama hizmetleri)"
        )
        self.optimize_win11_chk.setToolTip(
            "Yalnızca seçilen Windows 11 imajına uygulanır: tanınan isteğe bağlı tüketici uygulamalarını kaldırır, "
            "tanılama veri ilkesini ayarlar ve DiagTrack ile dmwappushservice hizmetlerini devre dışı bırakır."
        )
        self.optimize_win11_chk.setEnabled(False)
        opt_layout.addWidget(self.optimize_win11_chk)
        self.portable_os_chk = QCheckBox(
            "Windows To Go: Taşınabilir USB SSD/HDD modu (PortableOperatingSystem=1)"
        )
        opt_layout.addWidget(self.portable_os_chk)
        self.export_drivers_chk = QCheckBox(
            "Bu bilgisayardaki 3. parti sürücüleri yeni Windows'a aktar (pnputil)"
        )
        opt_layout.addWidget(self.export_drivers_chk)
        root.addWidget(opt_group)

        account_group = QGroupBox("Windows hesabı ve kurulum ekranları")
        account_form = QFormLayout(account_group)
        self.username_edit = QLineEdit("Admin")
        self.password_edit = QLineEdit()
        self.password_edit.setEchoMode(QLineEdit.EchoMode.Password)
        self.password_edit.setPlaceholderText("Windows hesabı parolası")
        self.password_confirm_edit = QLineEdit()
        self.password_confirm_edit.setEchoMode(QLineEdit.EchoMode.Password)
        self.password_confirm_edit.setPlaceholderText("Parolayı tekrar girin")
        account_form.addRow("Kullanıcı adı:", self.username_edit)
        account_form.addRow("Parola:", self.password_edit)
        account_form.addRow("Parola doğrulama:", self.password_confirm_edit)
        self.account_note = QLabel(
            "Bu seçenek kapalıyken Windows ilk açılışta bölge, klavye ve hesap kurulum ekranlarını gösterir. "
            "Katılımsız kurulum açıkken bu ekranlar atlanır ve yukarıdaki yerel yönetici hesabı oluşturulur. "
            "Parola cevap dosyasında Base64 ile kodlanır; bu şifreleme değildir. Başka yerde kullanmadığın bir parola seç."
        )
        self.account_note.setWordWrap(True)
        self.account_note.setStyleSheet("color: #94a3b8;")
        account_form.addRow("", self.account_note)
        account_group.setEnabled(self.unattend_chk.isChecked())
        self.unattend_chk.toggled.connect(account_group.setEnabled)
        root.addWidget(account_group)

        btn_row = QHBoxLayout()
        btn_row.addStretch(1)
        self.cancel_btn = QPushButton("İptal Et")
        self.cancel_btn.setEnabled(False)
        self.install_btn = QPushButton(load_icon("icons/nav_install.png"), "Kurulumu Başlat")
        self.install_btn.setObjectName("PrimaryButton")
        btn_row.addWidget(self.cancel_btn)
        btn_row.addWidget(self.install_btn)
        root.addLayout(btn_row)
        root.addStretch(1)

        self.browse_btn.clicked.connect(self._browse_source)
        self.inspect_btn.clicked.connect(self._inspect_source)
        self.refresh_disks_btn.clicked.connect(self.refresh_disks)
        self.disk_combo.currentIndexChanged.connect(self._refresh_partition_combos)
        self.wipe_checkbox.toggled.connect(self._on_wipe_toggled)
        self.install_btn.clicked.connect(self._start_install)
        self.cancel_btn.clicked.connect(self._cancel_install)

    def _on_wipe_toggled(self, checked: bool) -> None:
        self.existing_part_widget.setVisible(not checked)
        self.split_widget.setVisible(checked)

    def refresh_disks(self) -> None:
        self.refresh_disks_btn.setEnabled(False)
        self.console.set_progress(0, "Diskler taranıyor...")

        worker = WorkerThread(list_disks)
        worker.finished_ok.connect(self._on_disks_loaded)
        worker.failed.connect(self._on_error)
        worker.finished.connect(lambda: self.refresh_disks_btn.setEnabled(True))
        self._worker = worker
        worker.start()

    def _on_disks_loaded(self, disks: list[DiskInfo]) -> None:
        self._disks = disks
        self.disk_combo.clear()
        for d in disks:
            self.disk_combo.addItem(d.display_label)
        self._refresh_partition_combos()
        self.console.set_progress(0, f"{len(disks)} disk bulundu.")

    def _refresh_partition_combos(self, *_args) -> None:
        self.win_part_combo.clear()
        self.efi_part_combo.clear()
        idx = self.disk_combo.currentIndex()
        if not (0 <= idx < len(self._disks)):
            return
        disk = self._disks[idx]
        for p in disk.partitions:
            if p.drive_letter:
                letter = p.drive_letter.upper().rstrip(":")
                desc = f"{letter}: ({p.label or 'Bölüm'}, {p.filesystem or '?'}, {p.size_gb} GB)"
                self.win_part_combo.addItem(desc, letter)
                self.efi_part_combo.addItem(desc, letter)

    @staticmethod
    def _extract_drive_letter(combo: QComboBox) -> str | None:
        data = combo.currentData()
        if isinstance(data, str) and data.strip():
            return data.strip().upper().rstrip(":")
        text = combo.currentText().strip()
        if text:
            return text.split(":")[0].strip().upper()[:1] or None
        return None

    def _browse_source(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self,
            "Windows Kaynağı Seç",
            "",
            "Windows İmajları (*.iso *.wim *.esd);;Tüm Dosyalar (*.*)",
        )
        if path:
            self.source_edit.setText(path)
            self._inspect_source()

    def _inspect_source(self) -> None:
        src_text = self.source_edit.text().strip()
        if not src_text:
            return
        src = Path(src_text)
        if not src.exists():
            QMessageBox.warning(self, "Hata", f"Dosya bulunamadı:\n{src}")
            return

        self.inspect_btn.setEnabled(False)
        self.console.set_progress(0, "Windows sürümleri okunuyor...")

        def _scan() -> list[WimEdition]:
            if src.suffix.lower() == ".iso":
                iso_root = mount_iso(src)
                try:
                    wim = find_install_image(iso_root)
                    if wim is None:
                        raise FileNotFoundError("ISO içinde install.wim veya install.esd bulunamadı.")
                    return get_wim_editions(wim)
                finally:
                    dismount_iso(src)
            return get_wim_editions(src)

        worker = WorkerThread(_scan)
        worker.finished_ok.connect(self._on_editions_loaded)
        worker.failed.connect(self._on_error)
        worker.finished.connect(lambda: self.inspect_btn.setEnabled(True))
        self._worker = worker
        worker.start()

    def _on_editions_loaded(self, editions: list[WimEdition]) -> None:
        self._editions = editions
        self.edition_combo.clear()
        for ed in editions:
            self.edition_combo.addItem(ed.display_label)
        self._update_install_options()
        self.console.set_progress(0, f"{len(editions)} Windows sürümü bulundu.")

    def _update_install_options(self, *_args) -> None:
        index = self.edition_combo.currentIndex()
        is_windows_11 = (
            0 <= index < len(self._editions)
            and "windows 11" in self._editions[index].name.casefold()
        )
        if not is_windows_11:
            self.optimize_win11_chk.setChecked(False)
        self.optimize_win11_chk.setEnabled(is_windows_11)

    def _start_install(self) -> None:
        src_text = self.source_edit.text().strip()
        if not src_text or not Path(src_text).exists():
            QMessageBox.warning(self, "Eksik Bilgi", "Lütfen geçerli bir ISO/WIM/ESD dosyası seçin.")
            return
        if not self._editions or self.edition_combo.currentIndex() < 0:
            QMessageBox.warning(self, "Eksik Bilgi", "Lütfen önce Windows sürümünü okuyup seçin.")
            return
        if not self._disks or self.disk_combo.currentIndex() < 0:
            QMessageBox.warning(self, "Eksik Bilgi", "Lütfen bir hedef disk seçin.")
            return

        disk = self._disks[self.disk_combo.currentIndex()]
        edition = self._editions[self.edition_combo.currentIndex()]
        wipe = self.wipe_checkbox.isChecked()

        username = self.username_edit.text().strip()
        password = self.password_edit.text()
        if self.unattend_chk.isChecked():
            if not username or len(username) > 20 or any(char in username for char in '\\/:*?"<>|'):
                QMessageBox.warning(
                    self, "Kullanıcı adı geçersiz",
                    "Windows yerel kullanıcı adı boş olamaz, en fazla 20 karakter olabilir ve \\/:*?\"<>| karakterlerini içeremez.",
                )
                return
            if not password:
                QMessageBox.warning(self, "Parola gerekli", "Katılımsız kurulum için yerel hesabın parolasını girin.")
                return
            if password != self.password_confirm_edit.text():
                QMessageBox.warning(self, "Parolalar eşleşmiyor", "Parola ve doğrulama alanları aynı olmalı.")
                return

        if wipe and (disk.is_system or disk.is_boot):
            QMessageBox.critical(
                self,
                "Sistem Diski Koruması",
                f"Disk {disk.number} aktif sistem/boot diskidir! Güvenlik nedeniyle silinemez.",
            )
            return

        warn_msg = (
            f"Hedef: {disk.display_label}\n"
            f"Sürüm: {edition.name}\n\n"
            + (
                "DİKKAT: Seçilen disk tamamen SİLİNECEK ve yeniden bölümlendirilecektir!"
                if wipe
                else "Seçilen mevcut bölüme Windows kurulacaktır."
            )
            + "\nDevam etmek istiyor musunuz?"
        )
        if QMessageBox.question(self, "Kurulum Onayı", warn_msg) != QMessageBox.StandardButton.Yes:
            return

        win_size_gb = self.win_size_spin.value()
        if wipe and 0 < win_size_gb < 20:
            QMessageBox.warning(
                self, "Geçersiz Boyut",
                "Windows (C:) bölümü için özel boyut giriyorsanız en az 20 GB seçin veya tüm disk için 0 bırakın.",
            )
            return

        boot_mode = "UEFI" if "UEFI" in self.boot_combo.currentText() else "LEGACY"
        opts = InstallOptions(
            source_path=Path(src_text),
            edition_index=edition.index,
            target_disk=disk,
            boot_mode=boot_mode,
            wipe_disk=wipe,
            existing_windows_letter=self._extract_drive_letter(self.win_part_combo),
            existing_efi_letter=self._extract_drive_letter(self.efi_part_combo),
            unattend=(
                UnattendConfig(username=username, password=password)
                if self.unattend_chk.isChecked()
                else None
            ),
            edition_name=edition.name,
            optimize_windows11=self.optimize_win11_chk.isChecked(),
            windows_size_mb=(win_size_gb * 1024 if wipe and win_size_gb >= 20 else None),
            create_winre=(wipe and self.winre_chk.isChecked()),
            portable_os=self.portable_os_chk.isChecked(),
            export_host_drivers=self.export_drivers_chk.isChecked(),
        )

        self._cancel_event.clear()
        self.install_btn.setEnabled(False)
        self.cancel_btn.setEnabled(True)
        self.console.set_progress(0, "Kurulum başlatılıyor...")

        def _run() -> None:
            install_windows(
                opts,
                on_output=worker.log_line.emit,
                on_progress=lambda p: worker.progress.emit(p),
                cancel_event=self._cancel_event,
            )

        worker = WorkerThread(_run)
        worker.log_line.connect(self.console.append_log)
        worker.progress.connect(lambda p: self.console.set_progress(p, f"Kuruluyor... %{p:.1f}"))
        worker.finished_ok.connect(self._on_install_done)
        worker.failed.connect(self._on_error)
        worker.finished.connect(self._on_install_cleanup)
        self._worker = worker
        worker.start()

    def _cancel_install(self) -> None:
        self._cancel_event.set()
        self.console.append_log("[!] İptal isteği gönderildi...")

    def _on_install_done(self, _: object) -> None:
        self.console.set_progress(100, "Kurulum tamamlandı!")
        QMessageBox.information(self, "Başarılı", "Windows kurulumu başarıyla tamamlandı!")

    def _on_install_cleanup(self) -> None:
        self.install_btn.setEnabled(True)
        self.cancel_btn.setEnabled(False)
        self.password_edit.clear()
        self.password_confirm_edit.clear()

    def _on_error(self, msg: str) -> None:
        self.console.append_log(f"[HATA] {msg}")
        self.console.set_progress(0, "Hata oluştu")
        QMessageBox.critical(self, "Hata", msg)
