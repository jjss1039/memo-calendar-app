"""메모 목록에서 폴더 목록으로 전달하는 앱 내부 드래그."""

from PySide6.QtCore import QMimeData, Qt, Signal
from PySide6.QtGui import QDrag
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
        self.setAcceptDrops(True)
        self.setAccessibleName("폴더 목록")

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
