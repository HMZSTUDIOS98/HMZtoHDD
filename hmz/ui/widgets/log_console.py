"""Reusable live log console, progress bar, and background worker helper."""

from __future__ import annotations

from typing import Any, Callable

from PySide6.QtCore import QThread, Signal
from PySide6.QtWidgets import (
    QHBoxLayout,
    QLabel,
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
    """Bottom log output & progress bar panel."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 6, 0, 0)
        layout.setSpacing(6)

        header = QHBoxLayout()
        self.status_label = QLabel("Hazır")
        self.status_label.setObjectName("StatusLabel")
        self.clear_btn = QPushButton("Logu Temizle")
        self.clear_btn.setFixedWidth(110)
        header.addWidget(self.status_label, 1)
        header.addWidget(self.clear_btn)
        layout.addLayout(header)

        self.progress_bar = QProgressBar()
        self.progress_bar.setRange(0, 100)
        self.progress_bar.setValue(0)
        self.progress_bar.setTextVisible(True)
        layout.addWidget(self.progress_bar)

        self.text_edit = QPlainTextEdit()
        self.text_edit.setReadOnly(True)
        self.text_edit.setMaximumBlockCount(3000)
        self.text_edit.setMinimumHeight(150)
        layout.addWidget(self.text_edit)

        self.clear_btn.clicked.connect(self.text_edit.clear)

    def append_log(self, line: str) -> None:
        self.text_edit.appendPlainText(line)

    def set_progress(self, value: float, status: str | None = None) -> None:
        self.progress_bar.setValue(int(round(value)))
        if status is not None:
            self.status_label.setText(status)
