"""메모 목록에서 폴더 목록으로 전달하는 앱 내부 드래그."""

from PySide6.QtCore import QMimeData, Qt, Signal
from PySide6.QtGui import QColor, QDrag, QIcon, QPainter, QPainterPath, QPen, QPixmap
from PySide6.QtWidgets import QListWidget


class NoteList(QListWidget):
    mime_type = "application/x-notecalendar-note-id"

    def startDrag(self, supported_actions):
        item = self.currentItem()
        if item is None:
            return
        mime = QMimeData()
        mime.setData(self.mime_type, str(item.data(Qt.UserRole)).encode("ascii"))
        drag = QDrag(self)
        drag.setMimeData(mime)
        drag.exec(Qt.MoveAction)


class FolderList(QListWidget):
    move_requested = Signal(int, object)

    def __init__(self, source):
        super().__init__()
        self.source = source
        self.setObjectName("FolderList")
        self.folder_icon = self.make_icon()
        self.setAcceptDrops(True)
        self.setAccessibleName("폴더 목록")

    @staticmethod
    def make_icon():
        pixmap = QPixmap(44, 44)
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
            painter.setRenderHint(QPainter.Antialiasing)
            painter.setPen(QPen(QColor("#686868"), 1.5))
            painter.setBrush(QColor("#dedede"))
            painter.drawPath(path)
        icon = QIcon(pixmap)
        icon.addPixmap(pixmap, QIcon.Selected)
        return icon

    def accepts(self, event):
        return event.source() is self.source and event.mimeData().hasFormat(NoteList.mime_type)

    def dragEnterEvent(self, event):
        if self.accepts(event):
            event.acceptProposedAction()

    def dragMoveEvent(self, event):
        target = self.itemAt(event.position().toPoint())
        if self.accepts(event) and target and target.data(Qt.UserRole) != -1:
            event.acceptProposedAction()
        else:
            event.ignore()

    def dropEvent(self, event):
        target = self.itemAt(event.position().toPoint())
        if self.accepts(event) and target and target.data(Qt.UserRole) != -1:
            note_id = int(bytes(event.mimeData().data(NoteList.mime_type)))
            event.acceptProposedAction()
            self.move_requested.emit(note_id, target.data(Qt.UserRole))
