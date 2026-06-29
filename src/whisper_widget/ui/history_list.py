from __future__ import annotations

from datetime import datetime

from PySide6.QtCore import Signal, Qt
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from whisper_widget.storage import HistoryItem


class HistoryList(QScrollArea):
    copy_requested = Signal(int, str)
    delete_requested = Signal(int)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWidgetResizable(True)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setFrameShape(QFrame.Shape.NoFrame)

        self._container = QWidget()
        self._layout = QVBoxLayout(self._container)
        self._layout.setContentsMargins(0, 0, 0, 0)
        self._layout.setSpacing(8)
        self.setWidget(self._container)

    def set_items(self, items: list[HistoryItem]) -> None:
        self._clear()
        if not items:
            empty = QLabel("No copied text yet.")
            empty.setObjectName("emptyHistory")
            empty.setAlignment(Qt.AlignmentFlag.AlignCenter)
            self._layout.addWidget(empty)
            self._layout.addStretch(1)
            return

        for item in items:
            widget = _HistoryItemWidget(item)
            widget.copy_requested.connect(self.copy_requested.emit)
            widget.delete_requested.connect(self.delete_requested.emit)
            self._layout.addWidget(widget)
        self._layout.addStretch(1)

    def _clear(self) -> None:
        while self._layout.count():
            child = self._layout.takeAt(0)
            widget = child.widget()
            if widget is not None:
                widget.deleteLater()


class _HistoryItemWidget(QFrame):
    copy_requested = Signal(int, str)
    delete_requested = Signal(int)

    def __init__(self, item: HistoryItem, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.item = item
        self.setObjectName("historyItem")

        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 10, 12, 10)
        layout.setSpacing(8)

        top = QHBoxLayout()
        timestamp = QLabel(_format_timestamp(item.created_at))
        timestamp.setObjectName("historyTimestamp")
        top.addWidget(timestamp, 1)

        copy_button = QPushButton("Copy")
        copy_button.setObjectName("historyCopyButton")
        copy_button.setCursor(Qt.CursorShape.PointingHandCursor)
        copy_button.clicked.connect(lambda: self.copy_requested.emit(item.id, item.text))
        top.addWidget(copy_button)

        delete_button = QPushButton("Delete")
        delete_button.setObjectName("historyDeleteButton")
        delete_button.setCursor(Qt.CursorShape.PointingHandCursor)
        delete_button.clicked.connect(lambda: self.delete_requested.emit(item.id))
        top.addWidget(delete_button)
        layout.addLayout(top)

        text = QLabel(item.text)
        text.setObjectName("historyText")
        text.setWordWrap(True)
        text.setMaximumHeight(42)
        layout.addWidget(text)


def _format_timestamp(value: str) -> str:
    try:
        parsed = datetime.fromisoformat(value)
        parsed = parsed.astimezone()
        return parsed.strftime("%b %d, %I:%M %p").replace(" 0", " ")
    except Exception:
        return value
