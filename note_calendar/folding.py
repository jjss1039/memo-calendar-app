"""본문을 변경하지 않고 선택한 문단을 접는 메모 편집기."""

from dataclasses import dataclass

from PySide6.QtCore import QMimeData, QPoint, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QContextMenuEvent, QPainter, QTextCharFormat, QTextCursor, QTextDocumentFragment
from PySide6.QtWidgets import QFrame, QToolButton, QWidget, QWidgetAction

from .canvas import CanvasEdit
from .event_links import EventLinks, units
from .format_bar import FormatBar


@dataclass
class Fold:
    first: QTextCursor
    last: QTextCursor
    closed: bool
    button: QToolButton
    end_mark: QFrame

    def dispose(self):
        for widget in (self.button, self.end_mark):
            widget.hide()
            widget.deleteLater()


class LineNumbers(QWidget):
    def paintEvent(self, event):
        body = self.parentWidget()
        block = body.cursorForPosition(QPoint(0, 0)).block()
        painter = QPainter(self)
        font = body.font()
        font.setPointSizeF(max(5, font.pointSizeF() * min(body.scale, 1)))
        painter.setFont(font)
        painter.setPen(QColor("#748680"))
        height = painter.fontMetrics().height()
        last_bottom = -height
        while block.isValid():
            top = body.line_top(block, height)
            if top > self.height():
                break
            if block.isVisible() and top >= last_bottom:
                last_bottom = top + height - 1
                painter.drawText(0, round(top), self.width(), height, Qt.AlignRight | Qt.AlignVCenter,
                                 str(block.blockNumber() + 1))
            block = block.next()
        painter.end()


class MemoBody(CanvasEdit):
    schedule_requested = Signal(str)
    event_requested = Signal(object)
    folds_changed = Signal()

    def __init__(self):
        super().__init__()
        self.setAcceptRichText(False)
        self.regions = []
        self.links = EventLinks(self)
        self.numbers = LineNumbers(self)
        self.document().blockCountChanged.connect(self.update_margin)
        self.update_margin()
        self.zoom_changed.connect(self.place_buttons)
        self.verticalScrollBar().valueChanged.connect(self.place_buttons)
        self.horizontalScrollBar().valueChanged.connect(self.place_buttons)
        self.document().documentLayout().documentSizeChanged.connect(self.place_buttons)
        self.textChanged.connect(self.place_buttons)
        self.textChanged.connect(self.layout_folds)
        self.cursorPositionChanged.connect(self.check_cursor)

    def update_margin(self):
        width = self.fontMetrics().horizontalAdvance("9") * max(2, len(str(self.document().blockCount())))
        self.numbers.setFixedWidth(width)
        # 접기 버튼은 줄 번호 왼쪽의 기존 여백에 두고 본문 쪽에는 칸을 남기지 않는다.
        # 기존 오른쪽 여백 중 12px는 스크롤바 안쪽에서 끝 표시에 사용한다.
        self.setViewportMargins(0 if self.numbers.isHidden() else width + 5, 0, 12, 0)
        # QTextEdit의 기본 레이아웃은 추가한 줄 번호 여백을 즉시 반영하지 않는다.
        self.schedule_layout()
        if self.lineWrapMode() == self.LineWrapMode.WidgetWidth and self.document().textWidth() != self.viewport().width():
            self.document().setTextWidth(self.viewport().width())
        self.place_buttons()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.update_margin()

    def createMimeDataFromSelection(self):
        fragment = self.textCursor().selection()
        data = QMimeData()
        data.setText(fragment.toPlainText())
        data.setHtml(fragment.toHtml())
        data.setData("application/x-notecalendar-rich", b"1")
        return data

    def insertFromMimeData(self, source):
        # 앱에서 복사한 서식은 유지하고 외부 문서의 이미지·표 등은 들여오지 않는다.
        if source.hasFormat("application/x-notecalendar-rich") and source.hasHtml():
            self.textCursor().insertFragment(QTextDocumentFragment.fromHtml(source.html()))
        else:
            super().insertFromMimeData(source)

    def selected_lines(self):
        cursor = self.textCursor()
        doc = self.document()
        first = doc.findBlock(cursor.selectionStart()).blockNumber()
        last = doc.findBlock(max(cursor.selectionStart(), cursor.selectionEnd()-1)).blockNumber()
        return first, last

    def fold_selection(self):
        first, last = self.selected_lines()
        if not self.can_fold(first, last):
            return
        self.setTextCursor(QTextCursor(self.document().findBlockByNumber(first)))
        self.add_region(first, last, True)
        self.layout_folds()
        self.folds_changed.emit()

    def can_fold(self, first, last):
        if first >= last:
            return False
        for region in self.regions:
            start, end = region.first.blockNumber(), region.last.blockNumber()
            if last < start or end < first:
                continue
            if not (start < first <= last <= end or first < start <= end <= last):
                return False
        return True

    def add_region(self, first, last, closed):
        doc = self.document()
        button = QToolButton(self)
        button.setObjectName("FoldButton")
        # 본문 밖의 위젯이므로 우측 정렬에서도 여백에 표시할 수 있다.
        mark = QFrame(self)
        mark.setObjectName("FoldEnd")
        mark.setAttribute(Qt.WA_TransparentForMouseEvents)
        region = Fold(QTextCursor(doc.findBlockByNumber(first)), QTextCursor(doc.findBlockByNumber(last)),
                      bool(closed), button, mark)
        self.regions.append(region)
        button.clicked.connect(lambda: self.toggle(region))
        button.setContextMenuPolicy(Qt.ActionsContextMenu)
        button.addAction("접기 해제").triggered.connect(lambda: self.remove_fold(region))

    def remove_fold(self, region):
        self.regions.remove(region)
        region.dispose()
        self.layout_folds(force=True)
        self.folds_changed.emit()

    def toggle(self, region):
        region.closed = not region.closed
        if region.closed:
            self.setTextCursor(QTextCursor(region.first.block()))
        self.layout_folds()
        self.folds_changed.emit()

    def check_cursor(self):
        cursor = self.textCursor()
        if cursor.block().isVisible():
            return
        if cursor.hasSelection():
            self.reveal_cursor()  # 검색 결과는 스크롤 전에 펼친다.
        else:
            # 실행 취소 중 커서가 잠시 숨은 줄을 거쳐 원래 위치로 돌아올 수 있다.
            QTimer.singleShot(0, self.reveal_cursor)

    def reveal_cursor(self):
        block = self.textCursor().block()
        if not block.isVisible():
            for region in self.regions:
                if region.closed and region.first.blockNumber() < block.blockNumber() <= region.last.blockNumber():
                    region.closed = False
            self.layout_folds()
            self.folds_changed.emit()

    def insert_after_fold(self, cursor, region):
        last = region.last.block()
        if last.length() == 1:
            # 빈 마지막 줄은 시작점과 삽입점이 같다. 중첩 범위의 끝도 고정한다.
            for other in self.regions:
                if other.last.block() == last:
                    other.last.setKeepPositionOnInsert(True)
        # 편집 시작 위치를 기록해 실행 취소 시 커서도 접힌 제목으로 돌아오게 한다.
        cursor.beginEditBlock()
        block_format, char_format = cursor.blockFormat(), cursor.charFormat()
        cursor.setPosition(last.position() + last.length() - 1)
        cursor.insertBlock(block_format, char_format)
        cursor.endEditBlock()
        self.setTextCursor(cursor)
        self.ensureCursorVisible()

    def keyPressEvent(self, event):
        if self.pen_mode:
            return super().keyPressEvent(event)
        cursor = self.textCursor()
        if (not cursor.hasSelection() and event.key() in (Qt.Key_Return, Qt.Key_Enter)
                and event.modifiers() in (Qt.NoModifier, Qt.KeypadModifier)):
            for region in self.regions:
                if region.closed and cursor.block() == region.first.block():
                    self.insert_after_fold(cursor, region)
                    event.accept()
                    return
        if not cursor.hasSelection() and event.key() in (Qt.Key_Backspace, Qt.Key_Delete):
            current = cursor.block()
            if event.key() == Qt.Key_Delete and cursor.atBlockEnd():
                neighbor = current.next()
            elif event.key() == Qt.Key_Backspace and cursor.atBlockStart():
                neighbor = current.previous()
            else:
                neighbor = current
            if neighbor.isValid() and not neighbor.isVisible():
                for region in self.regions:
                    if region.first.blockNumber() < neighbor.blockNumber() <= region.last.blockNumber():
                        region.closed = False
                self.layout_folds()
                self.folds_changed.emit()
                return
        super().keyPressEvent(event)

    def set_note(self, body, ranges, rich_body=None, ink=None):
        self.links.sync([], reset=True)
        self.ink.load(None)
        self.set_zoom(100)
        self.wheel_delta = 0
        for region in self.regions:
            region.dispose()
        self.regions.clear()
        # 2.0에서 본문을 다시 편집한 경우 오래된 HTML로 원문을 덮지 않는다.
        if rich_body:
            self.setHtml(rich_body)
        if not rich_body or self.toPlainText() != body:
            self.clear()
            self.setCurrentCharFormat(QTextCharFormat())
            self.setPlainText(body)
        self.moveCursor(QTextCursor.Start)
        for first, last, closed in ranges:
            if 0 <= first < last < self.document().blockCount() and self.can_fold(first, last):
                self.add_region(first, last, closed)
        self.layout_folds()
        self.ink.load(ink)
        self.layout_page()
        self.horizontalScrollBar().setValue(0)
        self.verticalScrollBar().setValue(0)

    def fold_ranges(self):
        return [(r.first.blockNumber(), r.last.blockNumber(), r.closed) for r in self.regions]

    def layout_folds(self, *, force=False):
        if not self.regions and not force:
            return
        hidden = set()
        starts = set()
        for region in self.regions[:]:
            first, last = region.first.blockNumber(), region.last.blockNumber()
            if first >= last or first in starts:
                region.dispose()
                self.regions.remove(region)
                continue
            starts.add(first)
            if region.closed:
                hidden.update(range(first + 1, last + 1))
            region.button.setText("V" if region.closed else "〉")
            region.button.setAccessibleName("단락 펼치기" if region.closed else "단락 접기")
            region.button.setToolTip(f"{region.button.accessibleName()} · 우클릭으로 접기 해제")
        doc = self.document()
        block = doc.begin()
        while block.isValid():
            visible = block.blockNumber() not in hidden
            if visible != block.isVisible():
                block.setVisible(visible)
                doc.markContentsDirty(block.position(), block.length())
            block = block.next()
        doc.documentLayout().documentSize()
        self.schedule_layout()
        self.viewport().update()
        self.place_buttons()

    def line_top(self, block, height):
        # 실제 줄 높이는 글꼴과 줄 간격에 따라 다르다.
        rect = self.cursorRect(QTextCursor(block))
        return rect.center().y() - height // 2

    def place_fold_end(self, region, view):
        mark = region.end_mark
        first = region.first.block()
        if not first.isVisible():
            mark.hide()
            return
        block = first if region.closed else region.last.block()
        # 범위 끝에 빈 줄이나 닫힌 하위 단락이 있으면 마지막으로 보이는 단어를 찾는다.
        while block.blockNumber() > first.blockNumber() and (not block.isVisible() or not block.text().strip()):
            block = block.previous()
        cursor = QTextCursor(block)
        cursor.setPosition(block.position() + units(block.text().rstrip()))
        caret = self.cursorRect(cursor).translated(view.topLeft())
        if not view.contains(caret.bottomRight()):
            mark.hide()
            return
        side = min(10, max(6, round(caret.height() * 0.42)))
        mark.setGeometry(caret.right() + 3, caret.bottom() - side, side, side)
        mark.show()

    def place_buttons(self):
        view = self.viewport().geometry()
        self.numbers.move(15, view.top())
        self.numbers.setFixedHeight(view.height())
        self.numbers.update()
        height = max(12, round(self.fontMetrics().height() * min(self.scale, 1)))
        for region in self.regions:
            top = self.line_top(region.first.block(), height)
            region.button.setGeometry(1, view.top()+top, 14, height)
            region.button.setVisible(region.first.block().isVisible() and -height < top < view.height())
            self.place_fold_end(region, view)

    def paintEvent(self, event):
        super().paintEvent(event)
        if self.links.spans:
            painter = QPainter(self.viewport())
            self.links.paint(painter)
            painter.end()

    def contextMenuEvent(self, event):
        if self.pen_mode:
            event.accept()
            return
        cursor = self.textCursor()
        text = cursor.selection().toPlainText()
        point = event.pos() + QPoint(self.horizontalScrollBar().value(), self.verticalScrollBar().value())
        hit = self.document().documentLayout().hitTest(point, Qt.ExactHit)
        if event.reason() == QContextMenuEvent.Keyboard:
            linked = self.links.at(cursor.selectionStart())
        else:
            linked = self.links.at(hit, event.pos())
        if hit < 0:
            hit = self.cursorForPosition(event.pos()).position()
        inside = cursor.selectionStart() <= hit < cursor.selectionEnd()
        selected = cursor.hasSelection() and (inside or event.reason() == QContextMenuEvent.Keyboard)
        menu = self.createStandardContextMenu()
        if selected:
            first = menu.actions()[0]
            tools = QWidgetAction(menu)
            tools.setDefaultWidget(FormatBar(self, compact=True))
            menu.insertAction(first, tools)
            menu.insertSeparator(first)
        menu.addSeparator()
        fold = menu.addAction("접기")
        fold.setEnabled(selected and self.can_fold(*self.selected_lines()))
        jumps = {}
        add = None
        if len(linked) == 1:
            jumps[menu.addAction("일정으로 이동")] = linked[0]
        elif linked:
            # 이전 버전에서는 동일한 부분에 여러 일정을 등록할 수 있었다.
            choices = menu.addMenu("일정으로 이동")
            for key in linked:
                caption = self.links.labels[key].replace("&", "&&")
                jumps[choices.addAction(caption)] = key
        else:
            add = menu.addAction("캘린더 일정에 추가")
            add.setEnabled(selected and bool(text.strip()))
        chosen = menu.exec(event.globalPos())
        menu.deleteLater()
        if chosen is None:
            return
        if chosen in jumps:
            self.event_requested.emit(jumps[chosen])
        elif chosen is fold:
            self.fold_selection()
        elif chosen is add:
            self.schedule_requested.emit(text)
