"""본문에서 일반 문자열을 찾아 선택하거나 한 번에 바꾼다."""

from PySide6.QtCore import Qt
from PySide6.QtGui import QKeySequence, QShortcut, QTextCursor, QTextDocument
from PySide6.QtWidgets import QBoxLayout, QHBoxLayout, QLabel, QLineEdit, QPushButton, QVBoxLayout, QWidget


from .format_bar import FormatBar, tool_icon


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
        self.formats = FormatBar(body)
        self.top.addWidget(self.formats, 0, Qt.AlignLeft)
        top = QHBoxLayout()
        top.setSpacing(5)
        self.top.addLayout(top, 1)
        self.query = QLineEdit(placeholderText="본문 검색")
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
        direction = QBoxLayout.TopToBottom if self.width() < 710 else QBoxLayout.LeftToRight
        self.top.setDirection(direction)

    def reset(self):
        self.toggle.setChecked(False)
        self.query.clear()
        self.replacement.clear()
        self.feedback("")

    def focus_search(self):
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
