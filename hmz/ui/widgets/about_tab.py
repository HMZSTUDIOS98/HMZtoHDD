"""Redesigned modern NT 6.0 About tab with Hero Card, 2-column dashboard, HMZSTUDIOS card, and Markdown Changelog."""

from __future__ import annotations

import platform
import sys
import webbrowser
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import (
    QApplication,
    QDialog,
    QFormLayout,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QTextBrowser,
    QVBoxLayout,
    QWidget,
)

from hmz import (
    __app_name__,
    __build__,
    __nt_version__,
    __repo_url__,
    __studio_name__,
    __version__,
    __website_url__,
)
from hmz.core.updater import fetch_github_release_notes
from hmz.ui.assets import asset_path
from hmz.ui.widgets.log_console import WorkerThread


def _make_pill(text: str, object_name: str) -> QLabel:
    pill = QLabel(text)
    pill.setObjectName(object_name)
    pill.setAlignment(Qt.AlignmentFlag.AlignCenter)
    return pill


class AboutTab(QWidget):
    """Modern 2-column About dashboard for HMZtoHDD NT 6.0."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        root = QVBoxLayout(self)
        root.setContentsMargins(4, 4, 4, 4)
        root.setSpacing(14)

        # ── 1. HERO CARD ───────────────────────────────────────────────
        hero = QFrame()
        hero.setObjectName("AboutHeroCard")
        hero_layout = QHBoxLayout(hero)
        hero_layout.setContentsMargins(20, 18, 20, 18)
        hero_layout.setSpacing(18)

        png_path = asset_path("logo.png")
        if png_path.exists():
            logo_wrap = QFrame()
            logo_wrap.setObjectName("HeroIconWrap")
            logo_wrap.setFixedSize(88, 88)
            lw_lay = QVBoxLayout(logo_wrap)
            lw_lay.setContentsMargins(6, 6, 6, 6)
            logo_lbl = QLabel()
            logo_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
            logo_lbl.setPixmap(
                QPixmap(str(png_path)).scaled(
                    72, 72, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation
                )
            )
            lw_lay.addWidget(logo_lbl)
            hero_layout.addWidget(logo_wrap, 0, Qt.AlignmentFlag.AlignTop)

        hero_mid = QVBoxLayout()
        hero_mid.setSpacing(8)

        title_row = QHBoxLayout()
        title_row.setSpacing(8)
        app_title = QLabel(__app_name__)
        app_title.setObjectName("AboutHeroTitle")
        title_row.addWidget(app_title)
        title_row.addWidget(_make_pill(f"v{__version__}", "BadgeBlue"))
        title_row.addWidget(_make_pill(f"{__nt_version__} • Build {__build__}", "BadgePurple"))
        title_row.addWidget(_make_pill("GNU GPL v3.0", "BadgeGreen"))
        title_row.addStretch(1)
        hero_mid.addLayout(title_row)

        tagline = QLabel(
            "Ücretsiz ve açık kaynaklı Windows kurulum, Rufus tarzı USB/CD/DVD medya yazdırıcı, "
            "CrystalDiskInfo tarzı S.M.A.R.T. disk sağlık izleme ve çevrimiçi/çevrimdışı sistem bakım paketi."
        )
        tagline.setObjectName("AboutMuted")
        tagline.setWordWrap(True)
        hero_mid.addWidget(tagline)

        hero_actions = QHBoxLayout()
        hero_actions.setSpacing(8)
        self.changelog_btn = QPushButton("Sürüm Notlarını Oku (GitHub)")
        self.changelog_btn.setObjectName("PrimaryButton")
        self.hero_github_btn = QPushButton("GitHub Deposu")
        self.hero_web_btn = QPushButton("Resmi Web Sitesi")
        hero_actions.addWidget(self.changelog_btn)
        hero_actions.addWidget(self.hero_web_btn)
        hero_actions.addWidget(self.hero_github_btn)
        hero_actions.addStretch(1)
        hero_mid.addLayout(hero_actions)

        hero_layout.addLayout(hero_mid, 1)
        root.addWidget(hero)

        # ── 2. TWO-COLUMN BODY GRID ────────────────────────────────────
        body_row = QHBoxLayout()
        body_row.setSpacing(14)

        # LEFT COLUMN (60%): 2x3 Capability Mini-Cards
        left_card = QFrame()
        left_card.setObjectName("AboutCard")
        left_lay = QVBoxLayout(left_card)
        left_lay.setContentsMargins(16, 14, 16, 16)
        left_lay.setSpacing(12)

        feat_hdr = QLabel(f"{__nt_version__} Temel Modüller & Yetenekler")
        feat_hdr.setObjectName("AboutSectionTitle")
        left_lay.addWidget(feat_hdr)

        feat_grid = QGridLayout()
        feat_grid.setSpacing(10)
        capabilities = [
            (
                "Klasik & Direkt Kurulum",
                "USB/DVD gibi önyüklenebilir WinPE Setup veya hızlı DISM /Apply-Image, harfsiz EFI desteği ve Windows To Go.",
            ),
            (
                "USB & CD/DVD Yazdırıcı",
                "Windows ve Linux ISO'ları için ISO/DD modları, 4 GB+ FAT32 otomatik .swm bölme ve Windows IMAPI2 disk yakma.",
            ),
            (
                "S.M.A.R.T. Disk Sağlığı",
                "CrystalDiskInfo tarzı sağlık/sıcaklık kartları, Hex öznitelik tablosu, CHKDSK onarımı ve SSD TRIM.",
            ),
            (
                "Online & Offline Bakım",
                "Çalışan (/Online) ve çevrimdışı (/Image) Windows'ta sürücü yedekleme/enjeksiyon, Appx, WUA, Catalog ve Registry.",
            ),
            (
                "ISO Düzenleyici Stüdyo",
                "Güvenli/kapsamlı Appx temizliği, sürücü ve .msu/.cab entegrasyonu, ESD sıkıştırma ve autounattend.xml.",
            ),
            (
                "Güvenlik Kalkanı",
                "Sistem diski silme engeli, SMART ön kontrolü, depo kilitli SHA-256 doğrulamalı güncelleme ve ADK imza kontrolü.",
            ),
        ]
        for idx, (cap_title, cap_desc) in enumerate(capabilities):
            mini = QFrame()
            mini.setObjectName("FeatureMiniCard")
            m_lay = QVBoxLayout(mini)
            m_lay.setContentsMargins(12, 10, 12, 10)
            m_lay.setSpacing(4)
            t_lbl = QLabel(cap_title)
            t_lbl.setObjectName("FeatureMiniTitle")
            d_lbl = QLabel(cap_desc)
            d_lbl.setObjectName("AboutMuted")
            d_lbl.setWordWrap(True)
            m_lay.addWidget(t_lbl)
            m_lay.addWidget(d_lbl, 1)
            feat_grid.addWidget(mini, idx // 2, idx % 2)

        left_lay.addLayout(feat_grid, 1)
        body_row.addWidget(left_card, 3)

        # RIGHT COLUMN (40%): HMZSTUDIOS Card + Environment Card
        right_col = QVBoxLayout()
        right_col.setSpacing(14)

        # HMZSTUDIOS Studio Card
        studio_card = QFrame()
        studio_card.setObjectName("AboutCard")
        studio_lay = QVBoxLayout(studio_card)
        studio_lay.setContentsMargins(16, 14, 16, 16)
        studio_lay.setSpacing(10)

        studio_hdr = QLabel(f"Geliştirici — {__studio_name__}")
        studio_hdr.setObjectName("AboutSectionTitle")
        studio_lay.addWidget(studio_hdr)

        studio_logo_path = asset_path("hmzstudios_logo.png")
        if studio_logo_path.exists():
            logo_box = QFrame()
            logo_box.setObjectName("StudioLogoBox")
            lb_lay = QVBoxLayout(logo_box)
            lb_lay.setContentsMargins(12, 10, 12, 10)
            studio_logo = QLabel()
            studio_logo.setAlignment(Qt.AlignmentFlag.AlignCenter)
            studio_logo.setPixmap(
                QPixmap(str(studio_logo_path)).scaled(
                    180, 74, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation
                )
            )
            lb_lay.addWidget(studio_logo)
            studio_lay.addWidget(logo_box)

        studio_desc = QLabel(
            f"{__app_name__}, {__studio_name__} tarafından açık kaynak topluluğu için geliştirilmektedir."
        )
        studio_desc.setObjectName("AboutMuted")
        studio_desc.setWordWrap(True)
        studio_lay.addWidget(studio_desc)

        website_lbl = QLabel(
            f'Web: <a href="{__website_url__}" style="color: #60a5fa; text-decoration: none;">{__website_url__}</a>'
        )
        website_lbl.setOpenExternalLinks(True)
        website_lbl.setTextInteractionFlags(Qt.TextInteractionFlag.TextBrowserInteraction)
        studio_lay.addWidget(website_lbl)

        studio_btns = QHBoxLayout()
        studio_btns.setSpacing(8)
        self.website_btn = QPushButton("hmzstudios98.github.io")
        self.website_btn.setObjectName("PrimaryButton")
        self.github_btn = QPushButton("GitHub")
        studio_btns.addWidget(self.website_btn, 1)
        studio_btns.addWidget(self.github_btn)
        studio_lay.addLayout(studio_btns)
        right_col.addWidget(studio_card)

        # Environment & Runtime Card
        env_card = QFrame()
        env_card.setObjectName("AboutCard")
        env_lay = QVBoxLayout(env_card)
        env_lay.setContentsMargins(16, 14, 16, 16)
        env_lay.setSpacing(10)

        env_hdr_row = QHBoxLayout()
        env_hdr = QLabel("Çalışma Ortamı")
        env_hdr.setObjectName("AboutSectionTitle")
        self.copy_env_btn = QPushButton("Bilgiyi Kopyala")
        env_hdr_row.addWidget(env_hdr, 1)
        env_hdr_row.addWidget(self.copy_env_btn)
        env_lay.addLayout(env_hdr_row)

        self._env_values = {
            "Sürüm": f"v{__version__} ({__nt_version__} Build {__build__})",
            "Python": platform.python_version(),
            "İşletim Sistemi": f"{platform.system()} {platform.release()} ({platform.machine()})",
            "Çalışma Modu": "Derlenmiş EXE" if getattr(sys, "frozen", False) else "Python Kaynak Kodu",
            "Lisans": "GNU GPL v3.0",
        }
        env_form = QFormLayout()
        env_form.setSpacing(6)
        for k, v in self._env_values.items():
            val_lbl = QLabel(v)
            val_lbl.setWordWrap(True)
            val_lbl.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
            env_form.addRow(f"{k}:", val_lbl)
        env_lay.addLayout(env_form)
        right_col.addWidget(env_card)

        body_row.addLayout(right_col, 2)
        root.addLayout(body_row)

        # ── 3. FOOTER LEGAL & DOCS BAR ─────────────────────────────────
        footer = QFrame()
        footer.setObjectName("AboutCard")
        foot_lay = QHBoxLayout(footer)
        foot_lay.setContentsMargins(16, 10, 16, 10)
        foot_lay.setSpacing(10)

        legal_lbl = QLabel("Yasal Belgeler & Sürüm Geçmişi:")
        legal_lbl.setObjectName("AboutMuted")
        self.eula_btn = QPushButton("Kullanıcı Sözleşmesi (EULA)")
        self.gpl_btn = QPushButton("GNU GPL v3.0 Lisansı")
        self.foot_changelog_btn = QPushButton("GitHub Sürüm Notları")
        foot_lay.addWidget(legal_lbl)
        foot_lay.addStretch(1)
        foot_lay.addWidget(self.eula_btn)
        foot_lay.addWidget(self.gpl_btn)
        foot_lay.addWidget(self.foot_changelog_btn)
        root.addWidget(footer)
        root.addStretch(1)

        # Wire actions
        self.hero_web_btn.clicked.connect(lambda: webbrowser.open(__website_url__))
        self.website_btn.clicked.connect(lambda: webbrowser.open(__website_url__))
        self.hero_github_btn.clicked.connect(lambda: webbrowser.open(__repo_url__))
        self.github_btn.clicked.connect(lambda: webbrowser.open(__repo_url__))
        self.copy_env_btn.clicked.connect(self._copy_env_info)
        self.changelog_btn.clicked.connect(self._show_github_release_notes)
        self.foot_changelog_btn.clicked.connect(self._show_github_release_notes)
        self.eula_btn.clicked.connect(lambda: self._show_doc("Kullanıcı Sözleşmesi (EULA)", "EULA.txt"))
        self.gpl_btn.clicked.connect(lambda: self._show_doc("GNU GPL v3.0 Lisansı", "LICENSE"))

    def _copy_env_info(self) -> None:
        text = "\n".join(f"{k}: {v}" for k, v in self._env_values.items())
        QApplication.clipboard().setText(text)
        QMessageBox.information(self, "Kopyalandı", "Uygulama ve sistem bilgileri panoya kopyalandı.")

    def _read_local_doc(self, filename: str) -> str:
        base = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parents[3]))
        candidates = [
            base / filename,
            Path(sys.executable).resolve().parent / filename,
            Path(__file__).resolve().parents[3] / filename,
        ]
        target = next((p for p in candidates if p.exists()), None)
        return target.read_text(encoding="utf-8", errors="replace") if target else f"{filename} dosyası bulunamadı."

    def _show_github_release_notes(self) -> None:
        """Open a live Markdown dialog that fetches Release Notes directly from GitHub."""
        dlg = QDialog(self)
        dlg.setWindowTitle("Sürüm Notları — GitHub Releases")
        dlg.resize(740, 540)
        lay = QVBoxLayout(dlg)

        status_lbl = QLabel("GitHub Releases üzerinden sürüm notları çekiliyor...")
        status_lbl.setWordWrap(True)
        lay.addWidget(status_lbl)

        view = QTextBrowser()
        view.setOpenExternalLinks(True)
        view.setMarkdown("*GitHub'dan sürüm notları yükleniyor...*")
        lay.addWidget(view, 1)

        btn_row = QHBoxLayout()
        refresh_btn = QPushButton("GitHub'dan Yenile")
        open_gh_btn = QPushButton("GitHub Releases'te Aç")
        close_btn = QPushButton("Kapat")
        btn_row.addWidget(refresh_btn)
        btn_row.addWidget(open_gh_btn)
        btn_row.addStretch(1)
        btn_row.addWidget(close_btn)
        lay.addLayout(btn_row)

        release_url_holder = [f"{__repo_url__}/releases"]
        worker_holder: list[WorkerThread | None] = [None]

        def _load() -> None:
            if worker_holder[0] is not None and worker_holder[0].isRunning():
                return
            refresh_btn.setEnabled(False)
            status_lbl.setText("GitHub Releases üzerinden sürüm notları çekiliyor...")

            w = WorkerThread(fetch_github_release_notes)

            def _on_ok(res: tuple[str, str]) -> None:
                md_text, url = res
                release_url_holder[0] = url
                status_lbl.setText("Kaynak: GitHub Releases (canlı)")
                view.setMarkdown(md_text)

            def _on_err(err: str) -> None:
                status_lbl.setText(f"GitHub'a ulaşılamadı ({err}) — yerel CHANGELOG.md gösteriliyor.")
                view.setMarkdown(self._read_local_doc("CHANGELOG.md"))

            w.finished_ok.connect(_on_ok)
            w.failed.connect(_on_err)
            w.finished.connect(lambda: refresh_btn.setEnabled(True))
            worker_holder[0] = w
            w.start()

        refresh_btn.clicked.connect(_load)
        open_gh_btn.clicked.connect(lambda: webbrowser.open(release_url_holder[0]))
        close_btn.clicked.connect(dlg.accept)
        _load()
        dlg.exec()
        if worker_holder[0] is not None and worker_holder[0].isRunning():
            worker_holder[0].wait(3000)

    def _show_doc(self, title: str, filename: str, *, markdown: bool = False) -> None:
        text = self._read_local_doc(filename)

        dlg = QDialog(self)
        dlg.setWindowTitle(title)
        dlg.resize(700, 500)
        lay = QVBoxLayout(dlg)
        if markdown:
            view = QTextBrowser()
            view.setOpenExternalLinks(True)
            view.setMarkdown(text)
        else:
            view = QPlainTextEdit(text)
            view.setReadOnly(True)
        close_btn = QPushButton("Kapat")
        close_btn.clicked.connect(dlg.accept)
        lay.addWidget(view, 1)
        lay.addWidget(close_btn)
        dlg.exec()
