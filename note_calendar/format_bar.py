"""메모 상단과 선택 영역 메뉴가 공유하는 글자·문단 서식 도구."""

from PySide6.QtCore import QSize, Qt, QSignalBlocker
from PySide6.QtGui import (
    QColor, QFont, QFontDatabase, QIcon, QIntValidator, QPainter, QPen, QPixmap,
    QTextBlockFormat, QTextCharFormat, QTextCursor,
)
from PySide6.QtWidgets import (
    QColorDialog, QComboBox, QHBoxLayout, QMenu, QToolButton, QWidget,
)


ALIGNMENTS = (
    ("left", "왼쪽 정렬", Qt.AlignLeft), ("center", "가운데 정렬", Qt.AlignHCenter),
    ("right", "오른쪽 정렬", Qt.AlignRight), ("justify", "양쪽 정렬", Qt.AlignJustify),
)
SIZES = (8, 9, 10, 11, 12, 14, 16, 18, 20, 22, 24, 28, 32, 36, 48, 60, 72)


def tool_icon(name, color=None):
    pixmap = QPixmap(48, 48)
    pixmap.setDevicePixelRatio(2)
    pixmap.fill(Qt.transparent)
    p = QPainter(pixmap)
    p.setRenderHint(QPainter.Antialiasing)
    p.setPen(QPen(QColor("#233f3b"), 1.8, Qt.SolidLine, Qt.RoundCap))
    if name in ("up", "down"):
        y, end = (15, 9) if name == "up" else (9, 15)
        p.drawLine(6, y, 12, end)
        p.drawLine(12, end, 18, y)
    elif name == "spacing":
        for y in (5, 12, 19):
            p.drawLine(11, y, 21, y)
        p.drawLine(5, 4, 5, 20)
        for x in (2, 8):
            p.drawLine(5, 4, x, 7)
            p.drawLine(5, 20, x, 17)
    elif name in ("left", "center", "right", "justify"):
        for i, y in enumerate((5, 10, 15, 20)):
            width = 18 if i % 2 == 0 or name == "justify" else 12
            x = {"center": 12 - width // 2, "right": 21 - width}.get(name, 3)
            p.drawLine(x, y, x + width, y)
    else:
        font = QFont("Segoe UI")
        font.setPixelSize(16 if name == "reset" else 18)
        font.setBold(name == "bold")
        font.setStrikeOut(name == "strike")
        font.setUnderline(name == "underline")
        p.setFont(font)
        text = {"bold": "B", "underline": "U", "strike": "S", "color": "A", "reset": "Tₓ"}
        p.drawText(0, -2 if name == "color" else 0, 24, 24, Qt.AlignCenter, text[name])
        if name == "color":
            p.fillRect(3, 20, 18, 4, color)
    p.end()
    return QIcon(pixmap)


class FormatCombo(QComboBox):
    def paintEvent(self, event):
        super().paintEvent(event)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        painter.setPen(QPen(QColor("#52645f"), 1.4, Qt.SolidLine, Qt.RoundCap))
        x, y = self.width() - 10, self.height() // 2
        painter.drawLine(x - 4, y - 2, x, y + 2)
        painter.drawLine(x, y + 2, x + 4, y - 2)
        painter.end()


class FormatBar(QWidget):
    def __init__(self, body, *, compact=False):
        super().__init__()
        self.body = body
        self.setObjectName("FormatBar")
        self.setAttribute(Qt.WA_StyledBackground)
        self.row = QHBoxLayout(self)
        self.row.setContentsMargins(5, 3, 5, 3)
        self.row.setSpacing(2)
        self.family = self.combo("글꼴", 112)
        families = QFontDatabase.families()
        priority = [name for name in ("맑은 고딕", "굴림", "돋움", "바탕", "궁서") if name in families]
        self.family.addItems(priority + [f for f in families if f not in priority])
        self.family.view().setMinimumWidth(225)
        self.family.textActivated.connect(self.set_family)
        self.size_box = self.combo("글자 크기 (pt)", 56)
        self.size_box.addItems([str(n) for n in SIZES])
        self.size_box.setValidator(QIntValidator(6, 144, self.size_box))
        self.size_box.lineEdit().setMaxLength(3)
        self.size_box.textActivated.connect(self.set_size)
        self.size_box.lineEdit().editingFinished.connect(self.commit_size)
        self.bold = self.button("bold", "굵게", checkable=True)
        self.bold.clicked.connect(lambda on: self.change("setFontWeight", QFont.Bold if on else QFont.Normal))
        self.underline = self.button("underline", "밑줄", checkable=True)
        self.underline.clicked.connect(lambda on: self.change("setFontUnderline", on))
        self.strike = self.button("strike", "취소선", checkable=True)
        self.strike.clicked.connect(lambda on: self.change("setFontStrikeOut", on))
        self.color = self.button("color", "글자 색상")
        self.color.clicked.connect(self.choose_color)
        self.reset = self.button("reset", "서식 초기화")
        self.reset.clicked.connect(self.clear_format)
        self.align = self.button("left", "문단 정렬")
        menu = QMenu(self.align)
        for icon, title, alignment in ALIGNMENTS:
            action = menu.addAction(tool_icon(icon), title)
            action.setData(alignment.value)
            action.setCheckable(True)
        menu.triggered.connect(lambda action: self.paragraph(alignment=Qt.AlignmentFlag(action.data())))
        self.align.setMenu(menu)
        self.spacing = None
        if not compact:
            self.spacing = self.button("spacing", "줄 간격")
            menu = QMenu(self.spacing)
            for percent in (100, 115, 130, 150, 175, 200, 250, 300):
                action = menu.addAction(f"{percent / 100:g}배")
                action.setData(percent)
                action.setCheckable(True)
            menu.triggered.connect(lambda action: self.paragraph(spacing=action.data()))
            self.spacing.setMenu(menu)
        self.sync()
        body.currentCharFormatChanged.connect(self.sync)
        body.cursorPositionChanged.connect(self.sync)
        body.textChanged.connect(self.sync)

    def combo(self, title, width):
        box = FormatCombo()
        box.setEditable(True)
        box.setInsertPolicy(QComboBox.NoInsert)
        box.setFixedWidth(width)
        box.setToolTip(title)
        box.setAccessibleName(title)
        self.row.addWidget(box)
        return box

    def button(self, icon, title, checkable=False):
        button = QToolButton()
        button.setAutoRaise(True)
        button.setCheckable(checkable)
        button.setFocusPolicy(Qt.NoFocus)
        button.setFixedSize(28, 28)
        button.setToolTip(title)
        button.setAccessibleName(title)
        button.setIconSize(QSize(21, 21))
        if icon != "color":
            button.setIcon(tool_icon(icon))
        button.setPopupMode(QToolButton.InstantPopup)
        self.row.addWidget(button)
        return button

    def sync(self):
        font = self.body.currentFont()
        family = font.family()
        if family == "Malgun Gothic" and self.family.findText("맑은 고딕") >= 0:
            family = "맑은 고딕"
        size = round(font.pointSizeF()) if font.pointSizeF() > 0 else 12
        for box, value in ((self.family, family), (self.size_box, str(size))):
            with QSignalBlocker(box):
                box.setCurrentText(value)
                box.lineEdit().setModified(False)
        self.bold.setChecked(font.bold())
        self.underline.setChecked(font.underline())
        self.strike.setChecked(font.strikeOut())
        color = self.body.textColor()
        if not self.body.currentCharFormat().hasProperty(QTextCharFormat.ForegroundBrush):
            color = QColor("#1c302e")
        if self.color.property("ink") != color.name():
            self.color.setIcon(tool_icon("color", color))
            self.color.setProperty("ink", color.name())
        block = self.body.textCursor().blockFormat()
        for action, (icon, title, value) in zip(self.align.menu().actions(), ALIGNMENTS):
            action.setChecked(bool(block.alignment() & value))
            if action.isChecked():
                self.align.setIcon(action.icon())
                self.align.setToolTip(f"문단 정렬 · {title}")
        if self.spacing:
            height = round(block.lineHeight()) or 100
            for action in self.spacing.menu().actions():
                action.setChecked(action.data() == height)
            self.spacing.setToolTip(f"줄 간격 · {height / 100:g}배")

    def finish(self):
        self.sync()
        if not isinstance(self.window(), QMenu):
            self.body.setFocus()

    def change(self, property_name, value):
        # 부분 서식만 병합해 선택 구간의 기존 색상, 크기 등을 유지한다.
        fmt = QTextCharFormat()
        getattr(fmt, property_name)(value)
        self.body.mergeCurrentCharFormat(fmt)
        self.finish()

    def set_family(self, name):
        if self.family.findText(name) >= 0:
            self.change("setFontFamilies", [name])

    def commit_size(self):
        edit = self.size_box.lineEdit()
        if edit.isModified():
            edit.setModified(False)
            self.set_size(edit.text())

    def set_size(self, text):
        if text.isdecimal() and 6 <= int(text) <= 144:
            self.change("setFontPointSize", int(text))
        else:
            self.sync()

    def choose_color(self):
        color = QColorDialog.getColor(QColor(self.color.property("ink")), self, "글자 색상 선택")
        if color.isValid():
            self.change("setForeground", color)

    def paragraph(self, *, alignment=None, spacing=None):
        fmt = QTextBlockFormat()
        if alignment is not None:
            fmt.setAlignment(alignment)
        if spacing is not None:
            fmt.setLineHeight(spacing, QTextBlockFormat.ProportionalHeight.value)
        cursor = self.body.textCursor()
        if cursor.hasSelection():
            # 다음 줄 맨 앞에서 끝난 드래그는 그 문단을 포함하지 않는다.
            first, last = self.body.selected_lines()
            cursor.setPosition(self.body.document().findBlockByNumber(first).position())
            cursor.setPosition(self.body.document().findBlockByNumber(last).position(), QTextCursor.KeepAnchor)
        cursor.mergeBlockFormat(fmt)
        self.finish()

    def clear_format(self):
        cursor = self.body.textCursor()
        start, end = cursor.selectionStart(), cursor.selectionEnd()
        cursor.beginEditBlock()
        self.body.setCurrentCharFormat(QTextCharFormat())
        if cursor.hasSelection():
            block = self.body.document().findBlock(start)
            while block.isValid() and block.position() < end:
                if start <= block.position() and block.position() + block.length() - 1 <= end:
                    QTextCursor(block).setBlockFormat(QTextBlockFormat())
                block = block.next()
        cursor.endEditBlock()
        self.finish()
