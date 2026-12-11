"""같은 격자에서 메모를 폴더 또는 상위 위치로 옮긴다."""

from PySide6.QtCore import QMimeData, Qt, Signal
from PySide6.QtGui import QColor, QDrag, QIcon, QPainter, QPainterPath, QPen, QPixmap
from PySide6.QtWidgets import QListWidget


class NoteList(QListWidget):
    mime_type = "application/x-notecalendar-card"

    kind_role = Qt.UserRole + 1
    move_requested = Signal(str, int, object)
    open_requested = Signal(object)

    def mouseDoubleClickEvent(self, event):
        item = self.itemAt(event.position().toPoint())
        if event.button() == Qt.LeftButton and item is not None:
            event.accept()
            self.open_requested.emit(item)
            return
        super().mouseDoubleClickEvent(event)

    def keyPressEvent(self, event):
        if event.key() in (Qt.Key_Return, Qt.Key_Enter) and self.currentItem():
            self.open_requested.emit(self.currentItem())
            return
        super().keyPressEvent(event)

    def mousePressEvent(self, event):
        self.press_point = event.position().toPoint()
        super().mousePressEvent(event)

    def startDrag(self, supported_actions):
        item = self.currentItem()
        if item is None or item.data(self.kind_role) == "parent":
            return
        kind, key = item.data(self.kind_role), item.data(Qt.UserRole)["id"]
        mime = QMimeData()
        mime.setData(self.mime_type, f"{kind}:{key}".encode("ascii"))
        drag = QDrag(self)
        drag.setMimeData(mime)
        card = self.itemWidget(item).grab()
        ghost = QPixmap(card.size())
        ghost.setDevicePixelRatio(card.devicePixelRatio())
        ghost.fill(Qt.transparent)
        with QPainter(ghost) as painter:
            painter.setOpacity(0.55)
            painter.drawPixmap(0, 0, card)
        drag.setPixmap(ghost)
        rect = self.visualItemRect(item)
        drag.setHotSpot(getattr(self, "press_point", rect.center()) - rect.topLeft())
        drag.exec(Qt.MoveAction)
        drag.deleteLater()

    @staticmethod
    def folder_icon():
        pixmap = QPixmap(160, 160)
        pixmap.setDevicePixelRatio(2)
        pixmap.fill(Qt.transparent)
        path = QPainterPath()
        path.moveTo(2, 7)
        path.quadTo(2, 4, 5, 4)
        path.lineTo(9, 4)
        path.lineTo(12, 7)
        path.lineTo(18, 7)
        path.quadTo(20, 7, 20, 9)
        path.lineTo(20, 17)
        path.quadTo(20, 19, 18, 19)
        path.lineTo(4, 19)
        path.quadTo(2, 19, 2, 17)
        path.closeSubpath()
        with QPainter(pixmap) as painter:
            painter.scale(80 / 22, 80 / 22)
            painter.setRenderHint(QPainter.Antialiasing)
            painter.setPen(QPen(QColor("#686868"), 1.5))
            painter.setBrush(QColor("#dedede"))
            painter.drawPath(path)
        icon = QIcon(pixmap)
        icon.addPixmap(pixmap, QIcon.Selected)
        return icon

    def accepts(self, event):
        return event.source() is self and event.mimeData().hasFormat(NoteList.mime_type)

    def dragEnterEvent(self, event):
        if self.accepts(event):
            event.acceptProposedAction()
        else:
            event.ignore()

    def drop_target(self, event):
        target = self.itemAt(event.position().toPoint())
        if not self.accepts(event) or not target or target.data(self.kind_role) == "note":
            return None
        kind, key = bytes(event.mimeData().data(self.mime_type)).decode("ascii").split(":")
        destination = target.data(Qt.UserRole)["id"]
        if kind == "folder" and int(key) == destination:
            return None
        return kind, int(key), destination

    def dragMoveEvent(self, event):
        if self.drop_target(event) is None:
            event.ignore()
        else:
            event.acceptProposedAction()

    def dropEvent(self, event):
        move = self.drop_target(event)
        if move is None:
            event.ignore()
            return
        event.acceptProposedAction()
        self.move_requested.emit(*move)
