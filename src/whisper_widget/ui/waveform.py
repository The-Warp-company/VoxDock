from __future__ import annotations

from collections import deque

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import QFrame


class WaveformWidget(QFrame):
    def __init__(self, parent=None, history_size: int = 48) -> None:
        super().__init__(parent)
        self.setObjectName("waveform")
        self._levels: deque[float] = deque([0.0] * history_size, maxlen=history_size)
        self.setMinimumHeight(42)
        self.setMaximumHeight(48)

    def set_level(self, level: float) -> None:
        normalized = max(0.0, min(1.0, level * 18.0))
        self._levels.append(normalized)
        self.update()

    def paintEvent(self, event) -> None:
        super().paintEvent(event)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)

        rect = self.rect().adjusted(10, 8, -10, -8)
        if rect.width() <= 0 or rect.height() <= 0:
            return

        painter.setPen(QPen(QColor("#263247"), 1))
        mid_y = rect.center().y()
        painter.drawLine(rect.left(), mid_y, rect.right(), mid_y)

        levels = list(self._levels)
        if not levels:
            return

        bar_count = len(levels)
        gap = 2
        bar_width = max(2, int((rect.width() - (bar_count - 1) * gap) / bar_count))
        x = rect.left()
        active_pen = QPen(QColor("#22c55e"), bar_width, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap)
        quiet_pen = QPen(QColor("#3b82f6"), bar_width, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap)

        for level in levels:
            height = max(2, int(rect.height() * level))
            painter.setPen(active_pen if level > 0.18 else quiet_pen)
            painter.drawLine(x, mid_y - height // 2, x, mid_y + height // 2)
            x += bar_width + gap
