"""편집 중인 일정 범위와 화면 표시. 본문의 서식과 실행 취소 기록은 건드리지 않는다."""

from PySide6.QtCore import QEvent, QObject, QPoint, QRect, Qt, QTimer
from PySide6.QtGui import QColor, QPainter, QPen, QTextCursor
from PySide6.QtWidgets import QTextEdit


def units(text):
    # QTextCursor 위치는 Python 문자 수가 아니라 UTF-16 코드 단위다.
    return len(text.encode("utf-16-le")) // 2


def locate(body, text, start):
    if not text.strip():
        return None
    if start is not None and start >= 0 and start + units(text) < body.document().characterCount():
        cursor = body.textCursor()
        cursor.setPosition(start)
        cursor.setPosition(start + units(text), QTextCursor.KeepAnchor)
        if cursor.selection().toPlainText() == text:
            return start
    # 위치를 기록하지 않던 버전의 일정은 동일한 문장이 여러 곳에 있으면 추측하지 않는다.
    content = body.toPlainText()
    index = content.find(text)
    if index < 0 or content.find(text, index + 1) >= 0:
        return None
    return units(content[:index])


class Span:
    def __init__(self, doc, start, text):
        self.first = QTextCursor(doc)
        self.first.setPosition(start)
        self.last = QTextCursor(doc)
        self.last.setPosition(start + units(text))
        # 양끝 경계에서 바로 앞/뒤에 입력한 문자는 기존 일정에 포함하지 않는다.
        self.last.setKeepPositionOnInsert(True)
        self.text = text
        self.removed = ""

    def cursor(self):
        cursor = QTextCursor(self.first)
        cursor.setPosition(self.last.position(), QTextCursor.KeepAnchor)
        return cursor

    def update(self):
        cursor = self.cursor()
        text = cursor.selectedText().replace("\u2029", "\n").replace("\u2028", "\n").replace("\xa0", " ")
        if self.first.position() > self.last.position():
            # 선택 전체를 대체하거나 삭제를 실행 취소하면 양쪽 커서 순서가 바뀐다.
            if not self.text and text != self.removed:
                self.last.setPosition(self.first.position())
                return
            self.first.setPosition(cursor.selectionStart())
            self.last.setPosition(cursor.selectionEnd())
        if self.text and not text:
            self.removed = self.text
        self.text = text


class EventLinks(QObject):
    def __init__(self, body):
        super().__init__(body)
        self.body = body
        self.spans = {}
        self.labels = {}
        self.hovered = ()
        self.jumped = None
        self.timer = QTimer(self, singleShot=True, interval=5000)
        self.timer.timeout.connect(self.end_jump)
        body.viewport().setMouseTracking(True)
        body.viewport().installEventFilter(self)
        body.textChanged.connect(self.edited)
        body.verticalScrollBar().valueChanged.connect(self.leave)
        body.horizontalScrollBar().valueChanged.connect(self.leave)
        body.zoom_changed.connect(self.leave)

    def sync(self, rows, *, reset=False):
        # 캘린더를 수정하더라도 저장 전인 메모의 현재 커서는 그대로 유지한다.
        spans = {}
        self.labels = {}
        for row in rows:
            key = row["id"]
            self.labels[key] = f"{row['event_date']}    {row['title']}"
            if not reset and key in self.spans:
                spans[key] = self.spans[key]
                continue
            text = row["source_text"]
            start = locate(self.body, text, row["source_start"])
            if start is not None:
                spans[key] = Span(self.body.document(), start, text)
        self.spans = spans
        self.hovered = ()
        if reset or self.jumped not in spans:
            self.end_jump()
        else:
            self.highlight()
        self.body.viewport().update()

    def at(self, position, point=None):
        if point is not None:
            marks = [key for key, rect in self.markers() if rect.contains(point)]
            if marks:
                return marks
        return [key for key, span in self.spans.items()
                if span.first.position() <= position < span.last.position() and span.text.strip()]

    def dump(self):
        return [(key, span.first.position(), span.text) for key, span in self.spans.items()]

    def edited(self):
        for span in self.spans.values():
            span.update()
        if self.hovered or self.jumped:
            self.hovered = ()
            self.end_jump()

    def reveal(self, key):
        span = self.spans.get(key)
        body = self.body
        body.setFocus()
        self.hovered = ()
        self.end_jump()
        if not span or not span.text.strip():
            return False
        cursor = QTextCursor(span.first)
        end = body.document().findBlock(span.last.position() - 1).blockNumber()
        start = cursor.blockNumber()
        changed = False
        for fold in body.regions:
            if fold.closed and fold.first.blockNumber() < end and fold.last.blockNumber() >= start:
                fold.closed = False
                changed = True
        if changed:
            body.layout_folds()
            body.folds_changed.emit()
        # 실제 선택으로 만들면 다음 키 입력이 원문을 덮어쓰므로 별도 강조만 한다.
        body.setTextCursor(cursor)
        body.ensureCursorVisible()
        bar = body.verticalScrollBar()
        bar.setValue(bar.value() + body.cursorRect().top() - body.viewport().height() // 3)
        self.jumped = key
        self.highlight()
        self.timer.start()
        return True

    def highlight(self):
        selections = []
        for key in self.hovered or (self.jumped,):
            span = self.spans.get(key)
            if span:
                selection = QTextEdit.ExtraSelection()
                selection.cursor = span.cursor()
                selection.format.setBackground(QColor("#ffe394"))
                selection.format.setForeground(QColor("#30230d"))
                selections.append(selection)
        self.body.setExtraSelections(selections)

    def end_jump(self):
        self.timer.stop()
        self.jumped = None
        self.highlight()

    def leave(self):
        if self.hovered:
            self.hovered = ()
            self.highlight()

    def markers(self):
        viewport = self.body.viewport().rect()
        for key, span in self.spans.items():
            trimmed = span.text.rstrip()
            if not trimmed:
                continue
            cursor = QTextCursor(span.last)
            cursor.setPosition(cursor.position() - units(span.text[len(trimmed):]))
            cursor.movePosition(QTextCursor.PreviousCharacter)
            if not cursor.block().isVisible():
                continue
            rect = self.body.cursorRect(cursor)
            if not viewport.intersects(rect):
                continue
            # 줄 끝이 다음 행으로 넘어갈 때도 마지막 글자 위에 표시한다.
            x = min(viewport.right() - 13, rect.x() + min(9, rect.height() // 3))
            yield key, QRect(max(0, x), max(0, rect.y() - 6), 14, 12)

    def paint(self, painter):
        painter.setRenderHint(QPainter.Antialiasing)
        for _, rect in self.markers():
            origin = rect.topLeft()
            for color, width in (("#ffffff", 4), ("#de263b", 2)):
                painter.setPen(QPen(QColor(color), width, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
                painter.drawPolyline([origin + QPoint(x, y) for x, y in ((2, 6), (5, 9), (12, 2))])

    def eventFilter(self, watched, event):
        if event.type() in (QEvent.Leave, QEvent.Resize):
            self.leave()
        elif event.type() == QEvent.MouseButtonPress:
            self.leave()
            self.end_jump()
        elif event.type() == QEvent.MouseMove and not event.buttons() and self.spans:
            keys = tuple(k for k, rect in self.markers() if rect.contains(event.position().toPoint()))
            if keys != self.hovered:
                self.hovered = keys
                if keys:
                    self.end_jump()
                else:
                    self.highlight()
        return False
