"""본창의 오른쪽 패널을 열고 닫는 아이콘."""

from PySide6.QtCore import QPointF, Qt
from PySide6.QtGui import QColor, QIcon, QPainter, QPixmap, QPolygonF


def companion_icon(opened=False):
    image = QPixmap(64, 64)
    image.setDevicePixelRatio(2)
    image.fill(Qt.transparent)
    painter = QPainter(image)
    painter.setRenderHint(QPainter.Antialiasing)
    painter.setPen(Qt.NoPen)
    painter.setBrush(QColor("#17675C"))
    painter.drawEllipse(2, 2, 28, 28)
    painter.setBrush(Qt.white)
    if opened:
        painter.translate(32, 0)
        painter.scale(-1, 1)
    painter.drawPolygon(QPolygonF([QPointF(13, 9), QPointF(23, 16), QPointF(13, 23)]))
    painter.end()
    return QIcon(image)
