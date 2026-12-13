"""같은 격자에서 메모를 폴더 또는 상위 위치로 옮긴다."""

from PySide6.QtCore import QItemSelection, QItemSelectionModel, QMimeData, Qt, Signal
from PySide6.QtGui import QColor, QDrag, QIcon, QKeySequence, QPainter, QPainterPath, QPen, QPixmap
from PySide6.QtWidgets import QListWidget


class NoteList(QListWidget):
    mime_type = "application/x-notecalendar-card"

    kind_role = Qt.UserRole + 1
    move_requested = Signal(object, object)
    open_requested = Signal(object)
    delete_requested = Signal()
    cut_requested = Signal()
    copy_requested = Signal()
    paste_requested = Signal()

    def __init__(self):
        super().__init__()
        self.anchor_row = -1
        self.drag_cards = []

    def clear(self):
        self.anchor_row = -1
        super().clear()

    def selected_cards(self):
        return [(item.data(self.kind_role), item.data(Qt.UserRole))
                for item in sorted(self.selectedItems(), key=self.row)
                if item.data(self.kind_role) != "parent"]

    def refresh_preserving_selection(self, refresh):
        # 다른 창의 자동 저장으로 정렬 순서가 바뀌어도 선택한 카드는 유지한다.
        def key(item):
            return (item.data(self.kind_role), item.data(Qt.UserRole)["id"]) if item else None

        selected = {key(item) for item in self.selectedItems()}
        current = key(self.currentItem())
        anchor = key(self.item(self.anchor_row))
        offset = self.verticalScrollBar().value()
        if not refresh():
            return
        self.setCurrentRow(-1)
        self.clearSelection()
        for i in range(self.count()):
            item = self.item(i)
            identity = key(item)
            if identity == current:
                self.setCurrentItem(item, QItemSelectionModel.NoUpdate)
            if identity == anchor:
                self.anchor_row = i
            if identity in selected:
                item.setSelected(True)
        self.verticalScrollBar().setValue(offset)

    def mouseDoubleClickEvent(self, event):
        item = self.itemAt(event.position().toPoint())
        if event.button() == Qt.LeftButton and item is not None:
            event.accept()
            self.open_requested.emit(item)
            return
        super().mouseDoubleClickEvent(event)

    def keyPressEvent(self, event):
        if event.matches(QKeySequence.Cut):
            self.cut_requested.emit()
            return
        if event.matches(QKeySequence.Copy):
            self.copy_requested.emit()
            return
        if event.matches(QKeySequence.Paste):
            self.paste_requested.emit()
            return
        if event.key() == Qt.Key_Delete:
            self.delete_requested.emit()
            return
        if event.key() in (Qt.Key_Return, Qt.Key_Enter) and self.currentItem():
            self.open_requested.emit(self.currentItem())
            return
        super().keyPressEvent(event)

    def mousePressEvent(self, event):
        self.press_point = event.position().toPoint()
        item = self.itemAt(self.press_point)
        if not item and event.button() == Qt.LeftButton:
            self.clearSelection()
            self.setCurrentRow(-1)
            self.anchor_row = -1
        if item and event.button() == Qt.LeftButton:
            if event.modifiers() & Qt.ShiftModifier and self.currentItem():
                anchor = self.anchor_row if self.anchor_row >= 0 else self.currentRow()
                first, last = sorted((anchor, self.row(item)))
                selection = QItemSelection(self.model().index(first, 0), self.model().index(last, 0))
                mode = QItemSelectionModel.ClearAndSelect
                if event.modifiers() & Qt.ControlModifier:
                    mode = QItemSelectionModel.Select
                self.selectionModel().select(selection, mode)
                self.setCurrentItem(item, QItemSelectionModel.NoUpdate)
                event.accept()
                return
            self.anchor_row = self.row(item)
        super().mousePressEvent(event)

    def startDrag(self, supported_actions):
        item = self.currentItem()
        if item is None or item.data(self.kind_role) == "parent":
            return
        kind, key = item.data(self.kind_role), item.data(Qt.UserRole)["id"]
        self.drag_cards = self.selected_cards()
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
        self.drag_cards = []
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
        destination = target.data(Qt.UserRole)["id"]
        if not self.drag_cards or any(kind == "folder" and row["id"] == destination
                                      for kind, row in self.drag_cards):
            return None
        return self.drag_cards, destination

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
