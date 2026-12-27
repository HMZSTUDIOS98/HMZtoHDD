"""In-app Feedback & Sanitized Diagnostics Report tab (GitHub Issues integration)."""

from __future__ import annotations

import os
import platform
import re
import urllib.parse
import webbrowser
from pathlib import Path

from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QFileDialog,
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

from hmz import __app_name__, __build__, __nt_version__, __repo_url__, __version__
from hmz.core.updater import check_system_tools
from hmz.ui.widgets.log_console import LogConsole


def sanitize_diagnostic_text(text: str) -> str:
    """Redact local usernames, password values, and GitHub tokens from diagnostic logs."""
    cleaned = text
    user = os.environ.get("USERNAME", "")
    if user and len(user) >= 2:
        cleaned = re.sub(re.escape(user), "<USER>", cleaned, flags=re.IGNORECASE)
    cleaned = re.sub(r"(?i)(password|parola|token|gho_|ghp_)([^\r\n]{0,80})", r"\1=<REDACTED>", cleaned)
    return cleaned


class FeedbackTab(QWidget):
    """Compose bug reports or feature requests with automatic sanitized system diagnostics."""

    def __init__(self, console: LogConsole, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.console = console

        root = QVBoxLayout(self)
        root.setSpacing(12)

        intro = QLabel(
            "Karşılaştığınız hataları veya yeni özellik önerilerinizi HMZSTUDIOS ekibine iletin. "
            "İsterseniz kişisel verilerden arındırılmış sistem/log raporunu otomatik ekleyebilirsiniz."
        )
        intro.setWordWrap(True)
        root.addWidget(intro)

        form_group = QGroupBox("Geri Bildirim Formu")
        form = QFormLayout(form_group)

        self.category_combo = QComboBox()
        self.category_combo.addItems(["Hata Bildirimi (Bug)", "Özellik Önerisi", "Soru / Genel Geri Bildirim"])
        form.addRow("Kategori:", self.category_combo)

        self.title_edit = QLineEdit()
        self.title_edit.setPlaceholderText("Kısa özet başlık (ör. Sürücü enjeksiyonunda hata)")
        form.addRow("Başlık:", self.title_edit)

        self.desc_edit = QPlainTextEdit()
        self.desc_edit.setPlaceholderText(
            "Ne yapmaya çalışıyordunuz? Ne oldu? Mümkünse adımları kısaca yazın..."
        )
        self.desc_edit.setMinimumHeight(110)
        form.addRow("Açıklama:", self.desc_edit)

        self.include_diag_chk = QCheckBox("Anonimleştirilmiş sürüm, sistem araçları ve son log raporunu ekle")
        self.include_diag_chk.setChecked(True)
        form.addRow("", self.include_diag_chk)
        root.addWidget(form_group)

        preview_group = QGroupBox("Oluşturulan Rapor Önizlemesi")
        preview_layout = QVBoxLayout(preview_group)
        self.preview_box = QPlainTextEdit()
        self.preview_box.setReadOnly(True)
        self.preview_box.setMinimumHeight(140)
        preview_layout.addWidget(self.preview_box)
        root.addWidget(preview_group)

        btn_row = QHBoxLayout()
        self.refresh_btn = QPushButton("Önizlemeyi Güncelle")
        self.copy_btn = QPushButton("Raporu Kopyala")
        self.save_btn = QPushButton("Raporu Kaydet (.txt)")
        self.github_btn = QPushButton("GitHub Issue Olarak Aç")
        self.github_btn.setObjectName("PrimaryButton")
        btn_row.addWidget(self.refresh_btn)
        btn_row.addStretch(1)
        btn_row.addWidget(self.copy_btn)
        btn_row.addWidget(self.save_btn)
        btn_row.addWidget(self.github_btn)
        root.addLayout(btn_row)
        root.addStretch(1)

        self.category_combo.currentIndexChanged.connect(self._update_preview)
        self.title_edit.textChanged.connect(self._update_preview)
        self.desc_edit.textChanged.connect(self._update_preview)
        self.include_diag_chk.toggled.connect(self._update_preview)
        self.refresh_btn.clicked.connect(self._update_preview)
        self.copy_btn.clicked.connect(self._copy_report)
        self.save_btn.clicked.connect(self._save_report)
        self.github_btn.clicked.connect(self._open_github_issue)

        self._update_preview()

    def build_report(self) -> str:
        category = self.category_combo.currentText()
        desc = self.desc_edit.toPlainText().strip() or "(Açıklama girilmedi)"
        parts = [
            f"### Kategori\n{category}\n",
            f"### Açıklama\n{desc}\n",
        ]
        if self.include_diag_chk.isChecked():
            tools = check_system_tools()
            tools_lines = "\n".join(f"- **{k}:** {'Hazır' if not v.startswith('Bulunamadı') else 'Eksik'}" for k, v in tools.items())
            recent_log = sanitize_diagnostic_text(self.console.get_recent_text(60)).strip()
            parts.append(
                "### Ortam & Tanılama (Anonimleştirilmiş)\n"
                f"- **Uygulama:** {__app_name__} v{__version__} ({__nt_version__} Build {__build__} Alpha)\n"
                f"- **Sistem:** {platform.system()} {platform.release()} ({platform.version()}, {platform.machine()})\n"
                f"- **Python:** {platform.python_version()}\n\n"
                f"#### Sistem Araçları\n{tools_lines}\n"
            )
            if recent_log:
                parts.append(f"\n#### Son Log Özeti\n```text\n{recent_log[-1800:]}\n```\n")
        return "\n".join(parts)

    def _update_preview(self) -> None:
        self.preview_box.setPlainText(self.build_report())

    def _copy_report(self) -> None:
        report = self.build_report()
        QApplication.clipboard().setText(report)
        QMessageBox.information(self, "Kopyalandı", "Geri bildirim raporu panoya kopyalandı.")

    def _save_report(self) -> None:
        report = self.build_report()
        path, _ = QFileDialog.getSaveFileName(
            self,
            "Geri Bildirim Raporunu Kaydet",
            f"HMZtoHDD_v{__version__}_feedback.txt",
            "Metin Dosyaları (*.txt);;Markdown (*.md)",
        )
        if path:
            Path(path).write_text(report, encoding="utf-8")
            QMessageBox.information(self, "Kaydedildi", f"Rapor kaydedildi:\n{path}")

    def _open_github_issue(self) -> None:
        cat = self.category_combo.currentText()
        prefix = "[Bug]" if "Hata" in cat else ("[Öneri]" if "Özellik" in cat else "[Geri Bildirim]")
        title = self.title_edit.text().strip() or f"{prefix} HMZtoHDD v{__version__}"
        if not title.startswith("["):
            title = f"{prefix} {title}"
        body = self.build_report()
        # Keep URL comfortably within browser GET limits
        if len(body) > 3500:
            body = body[:3400] + "\n\n...(tam rapor için uygulamadan Kopyala / Kaydet kullanın)"
        query = urllib.parse.urlencode({"title": title, "body": body})
        webbrowser.open(f"{__repo_url__}/issues/new?{query}")
