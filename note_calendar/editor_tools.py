"""본문에서 일반 문자열을 찾아 선택하거나 한 번에 바꾼다."""

from PySide6.QtCore import Qt
from PySide6.QtGui import QKeySequence, QShortcut, QTextCursor, QTextDocument
from PySide6.QtWidgets import QBoxLayout, QButtonGroup, QHBoxLayout, QLabel, QLineEdit, QPushButton, QVBoxLayout, QWidget


from .format_bar import FormatBar, tool_icon
from .pen_bar import PenBar


class EditorTools(QWidget):
    def __init__(self, body, page):
        super().__init__(page)
        self.body = body
        self.setObjectName("EditorTools")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(4)
        self.top = QBoxLayout(QBoxLayout.LeftToRight)
        layout.addLayout(self.top)
        self.bars = QHBoxLayout()
        self.formats = FormatBar(body)
        self.pens = PenBar(body)
        self.bars.addWidget(self.formats)
        self.bars.addWidget(self.pens)
        self.pens.hide()
        self.modes = QWidget()
        self.modes.setObjectName("Modes")
        switches = QHBoxLayout(self.modes)
        switches.setContentsMargins(0, 0, 0, 0)
        switches.setSpacing(1)
        group = QButtonGroup(self.modes)
        self.text_mode = QPushButton("텍스트", checkable=True, checked=True)
        self.pen_mode = QPushButton("펜", checkable=True)
        for mode, name in ((self.text_mode, "텍스트 모드"), (self.pen_mode, "펜 모드")):
            mode.setAccessibleName(name)
            mode.setToolTip(name)
            group.addButton(mode)
            switches.addWidget(mode)
        self.pen_mode.toggled.connect(self.switch_mode)
        self.bars.addWidget(self.modes)
        self.top.addLayout(self.bars)
        self.second = QHBoxLayout()
        self.search_group = QWidget()
        top = QHBoxLayout(self.search_group)
        top.setContentsMargins(0, 0, 0, 0)
        top.setSpacing(5)
        self.second.addWidget(self.search_group)
        self.top.addLayout(self.second, 1)
        self.query = QLineEdit(placeholderText="본문 검색")
        self.query.setObjectName("bodySearch")
        self.query.setAccessibleName("본문 검색")
        self.query.setMinimumWidth(135)
        self.query.setMaximumWidth(205)
        self.query.returnPressed.connect(self.find)
        self.query.textChanged.connect(lambda: self.feedback(""))
        top.addStretch()
        top.addWidget(self.query, 1)
        for arrow, tip, backwards in (("down", "다음 결과", False), ("up", "이전 결과", True)):
            action = self.query.addAction(tool_icon(arrow), QLineEdit.TrailingPosition)
            action.setText(tip)
            action.setToolTip(tip)
            action.triggered.connect(lambda _, back=backwards: self.find(back))
        self.result = QLabel()
        self.result.hide()
        layout.addWidget(self.result)
        self.toggle = QPushButton("바꾸기", checkable=True)
        top.addWidget(self.toggle)
        numbers = QPushButton("줄 번호", checkable=True, checked=True)
        numbers.toggled.connect(body.numbers.setVisible)
        numbers.toggled.connect(body.update_margin)
        top.addWidget(numbers)
        self.replace_row = QWidget()
        row = QHBoxLayout(self.replace_row)
        row.setContentsMargins(0, 0, 0, 0)
        self.replacement = QLineEdit(placeholderText="바꿀 내용")
        self.replacement.setObjectName("replaceWith")
        self.replacement.setAccessibleName("바꿀 내용")
        self.replacement.returnPressed.connect(self.replace_one)
        row.addWidget(self.replacement, 1)
        for caption, slot in (("하나 바꾸기", self.replace_one), ("모두 바꾸기", self.replace_all)):
            button = QPushButton(caption)
            button.clicked.connect(slot)
            row.addWidget(button)
        self.toggle.toggled.connect(self.replace_row.setVisible)
        self.replace_row.hide()
        layout.addWidget(self.replace_row)
        for key, slot in ((QKeySequence.Find, self.focus_search), ("Ctrl+H", self.focus_replace),
                          ("Escape", self.dismiss), ("F3", self.find), ("Shift+F3", lambda: self.find(True))):
            shortcut = QShortcut(QKeySequence(key), page)
            shortcut.setContext(Qt.WidgetWithChildrenShortcut)
            shortcut.activated.connect(slot)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        narrow = self.width() < 530
        if narrow and self.bars.indexOf(self.modes) >= 0:
            self.second.insertWidget(0, self.modes)
        elif not narrow and self.second.indexOf(self.modes) >= 0:
            self.bars.addWidget(self.modes)
        self.top.setDirection(QBoxLayout.TopToBottom if self.width() < 805 else QBoxLayout.LeftToRight)
        self.bars.setAlignment(Qt.AlignLeft)

    def switch_mode(self, enabled):
        self.body.set_pen_mode(enabled)
        self.formats.setVisible(not enabled)
        self.pens.setVisible(enabled)
        self.search_group.setVisible(not enabled)
        self.result.setVisible(not enabled and bool(self.result.text()))
        self.replace_row.setVisible(not enabled and self.toggle.isChecked())
        self.body.setFocus()

    def reset(self):
        self.text_mode.setChecked(True)
        self.toggle.setChecked(False)
        self.query.clear()
        self.replacement.clear()
        self.feedback("")

    def focus_search(self):
        self.text_mode.setChecked(True)
        selected = self.body.textCursor().selectedText()
        if selected and "\u2029" not in selected:
            self.query.setText(selected)
        self.query.setFocus()
        self.query.selectAll()

    def focus_replace(self):
        self.toggle.setChecked(True)
        self.focus_search()

    def dismiss(self):
        self.toggle.setChecked(False)
        self.body.setFocus()

    def feedback(self, message):
        self.result.setText(message)
        self.result.setVisible(bool(message))
        self.query.setToolTip(message or "Ctrl+F · Enter로 다음 결과 찾기 · 대소문자 구분")

    def find(self, backwards=False):
        self.text_mode.setChecked(True)
        text = self.query.text()
        if not text:
            self.query.setFocus()
            return
        doc = self.body.document()
        flags = QTextDocument.FindCaseSensitively
        if backwards:
            flags |= QTextDocument.FindBackward
        current = self.body.textCursor()
        start = current.selectionStart() if backwards else current.selectionEnd()
        match = doc.find(text, start, flags)
        if match.isNull():
            match = doc.find(text, doc.characterCount() - 1 if backwards else 0, flags)
        self.feedback("검색 결과 없음" if match.isNull() else "")
        if not match.isNull():
            self.body.setTextCursor(match)
            self.body.ensureCursorVisible()

    def replace_one(self):
        cursor = self.body.textCursor()
        if not self.query.text():
            self.query.setFocus()
            return
        if cursor.selectedText() != self.query.text():
            self.find()
            cursor = self.body.textCursor()
            if cursor.selectedText() != self.query.text():
                return
        cursor.insertText(self.replacement.text())
        self.body.setTextCursor(cursor)
        self.find()

    def replace_all(self):
        text = self.query.text()
        if not text:
            self.query.setFocus()
            return
        doc = self.body.document()
        edit = QTextCursor(doc)
        edit.beginEditBlock()
        try:
            cursor = doc.find(text, 0, QTextDocument.FindCaseSensitively)
            count = 0
            while not cursor.isNull():
                count += 1
                cursor.insertText(self.replacement.text())
                cursor = doc.find(text, cursor.position(), QTextDocument.FindCaseSensitively)
        finally:
            edit.endEditBlock()
        self.feedback(f"{count}개 변경" if count else "검색 결과 없음")
