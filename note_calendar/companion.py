"""두 독립 창의 첫 배치와 전환 버튼 모양."""

from PySide6.QtCore import QPointF, Qt
from PySide6.QtGui import QColor, QIcon, QPainter, QPixmap, QPolygonF


def companion_icon():
    image = QPixmap(64, 64)
    image.setDevicePixelRatio(2)
    image.fill(Qt.transparent)
    painter = QPainter(image)
    painter.setRenderHint(QPainter.Antialiasing)
    painter.setPen(Qt.NoPen)
    painter.setBrush(QColor("#17675C"))
    painter.drawEllipse(2, 2, 28, 28)
    painter.setBrush(Qt.white)
    painter.drawPolygon(QPolygonF([QPointF(13, 9), QPointF(23, 16), QPointF(13, 23)]))
    painter.end()
    return QIcon(image)


def bring_forward(window):
    if window.isMinimized():
        window.setWindowState(window.windowState() & ~Qt.WindowMinimized)
    window.raise_()
    window.activateWindow()


def place_beside(left, right):
    """최초 한 번만 작업 표시줄과 창 테두리를 제외한 공간에 맞춘다."""
    area = left.screen().availableGeometry()
    gap = 6
    maximized = left.isMaximized()
    if maximized:
        left.showNormal()
    frame = left.frameGeometry()
    border = right.frameGeometry().size() - right.size()
    minimum = right.minimumWidth() + border.width()
    min_left = left.minimumWidth() + frame.width() - left.width()
    room = area.width() - gap
    if maximized or frame.width() + minimum > room:
        # 최대화 창 또는 오른쪽 창의 최소 폭조차 부족한 경우에만 원래 폭을 줄인다.
        width = max(min_left, room // 2)
        height = area.height() if maximized else min(frame.height(), area.height())
        left.resize(width - (frame.width() - left.width()), height - (frame.height() - left.height()))
        frame = left.frameGeometry()
    width = max(minimum, min(frame.width(), room - frame.width()))
    right.resize(width - border.width(), min(frame.height(), area.height()) - border.height())
    x = max(area.left(), min(frame.left(), area.right() + 1 - frame.width() - gap - width))
    y = max(area.top(), min(frame.top(), area.bottom() + 1 - frame.height()))
    left.move(x, y)
    # 두 최소 폭의 합보다 좁은 화면에서는 양쪽 제목 표시줄이 보이도록 일부 겹친다.
    right.move(max(area.left(), min(x + frame.width() + gap, area.right() + 1 - width)), y)
