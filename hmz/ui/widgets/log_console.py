"""Reusable live log console, progress bar, and background worker helper."""

from __future__ import annotations

from pathlib import Path
from typing import Any, Callable

from PySide6.QtCore import QThread, Signal
from PySide6.QtWidgets import (
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPlainTextEdit,
    QProgressBar,
    QPushButton,
    QVBoxLayout,
    QWidget,
)


class WorkerThread(QThread):
    """Generic QThread wrapper that emits log lines, progress, and result/error."""

    log_line = Signal(str)
    progress = Signal(float)
    status_text = Signal(str)
    finished_ok = Signal(object)
    failed = Signal(str)

    def __init__(self, fn: Callable[..., Any], *args: Any, **kwargs: Any) -> None:
        super().__init__()
        self._fn = fn
        self._args = args
        self._kwargs = kwargs

    def run(self) -> None:
        try:
            result = self._fn(*self._args, **self._kwargs)
            self.finished_ok.emit(result)
        except Exception as exc:
            self.failed.emit(str(exc))


class LogConsole(QWidget):
    """Bottom log output, progress bar, save log & cancel panel."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._cancel_cb: Callable[[], None] | None = None
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 6, 0, 0)
        layout.setSpacing(6)

        header = QHBoxLayout()
        self.status_label = QLabel("Hazır")
        self.status_label.setObjectName("StatusLabel")
        self.cancel_btn = QPushButton("İşlemi İptal Et")
        self.cancel_btn.setFixedWidth(120)
        self.cancel_btn.setVisible(False)
        self.save_btn = QPushButton("Logu Kaydet")
        self.save_btn.setFixedWidth(110)
        self.clear_btn = QPushButton("Logu Temizle")
        self.clear_btn.setFixedWidth(110)
        header.addWidget(self.status_label, 1)
        header.addWidget(self.cancel_btn)
        header.addWidget(self.save_btn)
        header.addWidget(self.clear_btn)
        layout.addLayout(header)

        self.progress_bar = QProgressBar()
        self.progress_bar.setRange(0, 100)
        self.progress_bar.setValue(0)
        self.progress_bar.setTextVisible(True)
        layout.addWidget(self.progress_bar)

        self.text_edit = QPlainTextEdit()
        self.text_edit.setReadOnly(True)
        self.text_edit.setMaximumBlockCount(4000)
        self.text_edit.setMinimumHeight(140)
        layout.addWidget(self.text_edit)

        self.clear_btn.clicked.connect(self.text_edit.clear)
        self.save_btn.clicked.connect(self._save_log)
        self.cancel_btn.clicked.connect(self._trigger_cancel)

    def append_log(self, line: str) -> None:
        self.text_edit.appendPlainText(line)

    def get_recent_text(self, max_lines: int = 180) -> str:
        lines = self.text_edit.toPlainText().splitlines()
        return "\n".join(lines[-max_lines:])

    def set_progress(self, value: float, status: str | None = None) -> None:
        if self.progress_bar.maximum() == 0:
            self.progress_bar.setRange(0, 100)
        self.progress_bar.setValue(int(round(max(0.0, min(100.0, value)))))
        if status is not None:
            self.status_label.setText(status)

    def set_busy(self, status: str | None = None) -> None:
        """Switch progress bar to indeterminate marquee mode for operations without %."""
        self.progress_bar.setRange(0, 0)
        if status is not None:
            self.status_label.setText(status)

    def set_cancel_handler(self, callback: Callable[[], None] | None) -> None:
        self._cancel_cb = callback
        self.cancel_btn.setVisible(callback is not None)
        self.cancel_btn.setEnabled(callback is not None)

    def _trigger_cancel(self) -> None:
        if self._cancel_cb is not None:
            self.cancel_btn.setEnabled(False)
            self.append_log("[!] İptal isteği gönderildi...")
            self._cancel_cb()

    def _save_log(self) -> None:
        content = self.text_edit.toPlainText()
        if not content.strip():
            QMessageBox.information(self, "Boş Log", "Kaydedilecek log içeriği yok.")
            return
        path, _ = QFileDialog.getSaveFileName(
            self,
            "Logu Kaydet",
            "HMZtoHDD_log.txt",
            "Metin Dosyaları (*.txt);;Tüm Dosyalar (*.*)",
        )
        if path:
            Path(path).write_text(content, encoding="utf-8")
            self.status_label.setText(f"Log kaydedildi: {Path(path).name}")
