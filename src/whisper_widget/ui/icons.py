from __future__ import annotations

from collections.abc import Callable

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QIcon, QPainter, QPainterPath, QPen, QPixmap


def copy_icon(size: int = 22) -> QIcon:
    pixmap = QPixmap(size, size)
    pixmap.fill(Qt.GlobalColor.transparent)

    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    pen = QPen(QColor("#052e16"), max(1, size // 12))
    painter.setPen(pen)
    painter.setBrush(QColor("#bbf7d0"))

    back = QRectF(size * 0.25, size * 0.16, size * 0.44, size * 0.56)
    front = QRectF(size * 0.34, size * 0.28, size * 0.44, size * 0.56)
    painter.drawRoundedRect(back, 2.5, 2.5)
    painter.drawRoundedRect(front, 2.5, 2.5)
    painter.end()

    return QIcon(pixmap)


def minimize_icon(size: int = 20, color: str = "#dbeafe") -> QIcon:
    return _line_icon(size, color, lambda painter, unit: painter.drawLine(_point(0.28, 0.5, unit), _point(0.72, 0.5, unit)))


def medium_icon(size: int = 20, color: str = "#dbeafe") -> QIcon:
    def draw(painter: QPainter, unit: float) -> None:
        rect = QRectF(unit * 0.24, unit * 0.25, unit * 0.52, unit * 0.5)
        painter.drawRoundedRect(rect, unit * 0.09, unit * 0.09)
        painter.drawLine(_point(0.38, 0.38, unit), _point(0.62, 0.38, unit))
        painter.drawLine(_point(0.38, 0.52, unit), _point(0.55, 0.52, unit))

    return _line_icon(size, color, draw)


def full_icon(size: int = 20, color: str = "#dbeafe") -> QIcon:
    def draw(painter: QPainter, unit: float) -> None:
        rect = QRectF(unit * 0.24, unit * 0.24, unit * 0.52, unit * 0.52)
        painter.drawRoundedRect(rect, unit * 0.1, unit * 0.1)

    return _line_icon(size, color, draw)


def close_icon(size: int = 20, color: str = "#dbeafe") -> QIcon:
    def draw(painter: QPainter, unit: float) -> None:
        painter.drawLine(_point(0.32, 0.32, unit), _point(0.68, 0.68, unit))
        painter.drawLine(_point(0.68, 0.32, unit), _point(0.32, 0.68, unit))

    return _line_icon(size, color, draw)


def delete_icon(size: int = 20, color: str = "#fecdd3") -> QIcon:
    def draw(painter: QPainter, unit: float) -> None:
        painter.drawLine(_point(0.3, 0.38, unit), _point(0.7, 0.38, unit))
        painter.drawLine(_point(0.42, 0.28, unit), _point(0.58, 0.28, unit))
        painter.drawRoundedRect(QRectF(unit * 0.34, unit * 0.42, unit * 0.32, unit * 0.34), unit * 0.05, unit * 0.05)
        painter.drawLine(_point(0.44, 0.5, unit), _point(0.44, 0.67, unit))
        painter.drawLine(_point(0.56, 0.5, unit), _point(0.56, 0.67, unit))

    return _line_icon(size, color, draw)


def clear_all_icon(size: int = 20, color: str = "#fecdd3") -> QIcon:
    return delete_icon(size, color)


def tag_icon(size: int = 20, color: str = "#dbeafe") -> QIcon:
    def draw(painter: QPainter, unit: float) -> None:
        path = QPainterPath()
        path.moveTo(unit * 0.28, unit * 0.3)
        path.lineTo(unit * 0.56, unit * 0.3)
        path.lineTo(unit * 0.74, unit * 0.48)
        path.lineTo(unit * 0.48, unit * 0.74)
        path.lineTo(unit * 0.22, unit * 0.48)
        path.closeSubpath()
        painter.drawPath(path)
        painter.drawEllipse(QPointF(unit * 0.42, unit * 0.42), unit * 0.035, unit * 0.035)

    return _line_icon(size, color, draw)


def _line_icon(size: int, color: str, draw: Callable[[QPainter, float], None]) -> QIcon:
    pixmap = QPixmap(size, size)
    pixmap.fill(Qt.GlobalColor.transparent)

    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    pen = QPen(QColor(color), max(1.6, size / 10.5))
    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
    painter.setPen(pen)
    painter.setBrush(Qt.BrushStyle.NoBrush)
    draw(painter, float(size))
    painter.end()
    return QIcon(pixmap)


def _point(x: float, y: float, unit: float) -> QPointF:
    return QPointF(unit * x, unit * y)
