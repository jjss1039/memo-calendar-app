"""펜 모드의 도구 선택과 필기 이력 제어."""

from PySide6.QtCore import QPointF, QSize, Qt
from PySide6.QtGui import QColor, QIcon, QPainter, QPen, QPixmap, QPolygonF
from PySide6.QtWidgets import (
    QButtonGroup, QColorDialog, QGridLayout, QHBoxLayout, QMenu, QMessageBox,
    QSpinBox, QToolButton, QWidget, QWidgetAction,
)


def icon(name, color="#21483f"):
    pixmap = QPixmap(48, 48)
    pixmap.setDevicePixelRatio(2)
    pixmap.fill(Qt.transparent)
    p = QPainter(pixmap)
    p.setRenderHint(QPainter.Antialiasing)
    p.setPen(QPen(QColor("#21483f"), 1.7, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
    if name == "color":
        p.setPen(QPen(QColor("#909d99"), 0.6))
        p.setBrush(QColor(color))
        p.drawEllipse(2, 2, 20, 20)
    elif name in ("undo", "redo"):
        if name == "redo":
            p.translate(24, 0)
            p.scale(-1, 1)
        p.drawPolyline(QPolygonF([QPointF(8, 4), QPointF(3, 9), QPointF(8, 14)]))
        p.drawLine(3, 9, 14, 9)
        p.drawArc(9, 9, 11, 11, 90 * 16, -180 * 16)
        p.drawLine(14, 20, 9, 20)
    elif name == "eraser":
        p.drawPolygon(QPolygonF([QPointF(x, y) for x, y in
                                 ((3, 15), (14, 4), (21, 11), (12, 20), (8, 20))]))
        p.drawLine(9, 10, 15, 16)
        p.drawLine(9, 20, 21, 20)
    else:
        p.translate(12, 12)
        p.rotate(42)
        if name == "pen":
            p.drawRect(-3, -10, 6, 13)
            p.drawLine(-3, 3, 0, 10)
            p.drawLine(0, 10, 3, 3)
            p.drawLine(-3, -6, 3, -6)
        else:
            p.drawRect(-5, -10, 10, 12)
            p.setBrush(QColor("#ffdf29"))
            p.drawPolygon(QPolygonF([QPointF(x, y) for x, y in
                                     ((-5, 2), (5, 2), (3, 7), (-3, 11), (-3, 6))]))
    p.end()
    return QIcon(pixmap)


class PenBar(QWidget):
    def __init__(self, body):
        super().__init__()
        self.body = body
        self.ink = body.ink
        self.setObjectName("PenBar")
        self.setAttribute(Qt.WA_StyledBackground)
        self.row = QHBoxLayout(self)
        self.row.setContentsMargins(5, 3, 5, 3)
        self.row.setSpacing(3)
        self.group = QButtonGroup(self)
        self.tools = {}
        for key, caption in (("pen", "펜"), ("marker", "형광펜"), ("eraser", "지우개")):
            tool = self.button(key, caption)
            tool.setCheckable(True)
            self.group.addButton(tool)
            self.tools[key] = tool
            tool.clicked.connect(lambda _, name=key: self.select(name))
        eraser = self.tools["eraser"]
        options = QMenu(eraser)
        for label in ("영역 삭제", "획 삭제"):
            options.addAction(label).setCheckable(True)
        options.triggered.connect(lambda action: self.set_eraser(action.text() == "획 삭제"))
        self.eraser_menu = options
        choice = QToolButton()
        choice.setAccessibleName("지우개 방식")
        choice.setToolTip("영역 삭제 / 획 삭제")
        choice.setArrowType(Qt.DownArrow)
        choice.setFixedSize(18, 28)
        choice.setMenu(options)
        choice.setPopupMode(QToolButton.InstantPopup)
        self.row.addWidget(choice)
        self.color = self.button("color", "색상 선택")
        self.color.setMenu(self.palette_menu())
        self.color.setPopupMode(QToolButton.InstantPopup)
        self.width_box = QSpinBox()
        self.width_box.setRange(1, 80)
        self.width_box.setSuffix(" px")
        self.width_box.setFixedWidth(48)
        self.width_box.setAlignment(Qt.AlignCenter)
        self.width_box.setButtonSymbols(QSpinBox.NoButtons)
        self.width_box.setAccessibleName("굵기")
        self.width_box.setToolTip("도구 굵기 · 1~80px")
        self.width_box.valueChanged.connect(self.set_width)
        self.width_box.editingFinished.connect(body.setFocus)
        for symbol, tip, step in (("−", "가늘게", -1), ("+", "굵게", 1)):
            button = self.button("", tip)
            button.setFixedWidth(17)
            button.setText(symbol)
            button.clicked.connect(lambda _, amount=step: self.width_box.stepBy(amount))
            if step < 0:
                self.row.addWidget(self.width_box)
        self.undo = self.button("undo", "실행 취소 (Ctrl+Z)")
        self.redo = self.button("redo", "다시 실행 (Ctrl+Y)")
        self.undo.clicked.connect(self.ink.undo)
        self.redo.clicked.connect(self.ink.redo)
        self.clear = self.button("", "전체 지우기")
        self.clear.setText("전체 지우기")
        self.clear.setFixedWidth(89)
        self.clear.clicked.connect(self.clear_all)
        self.ink.history_changed.connect(self.sync_history)
        self.sync_history()
        self.select("pen")

    def button(self, key, caption):
        button = QToolButton()
        button.setAccessibleName(caption)
        button.setToolTip(caption)
        button.setFocusPolicy(Qt.NoFocus)
        button.setFixedSize(30, 28)
        if key:
            button.setIconSize(QSize(21, 21))
            button.setIcon(icon(key))
        self.row.addWidget(button)
        return button

    def palette_menu(self):
        menu = QMenu(self.color)
        palette = QWidget()
        grid = QGridLayout(palette)
        grid.setSpacing(3)
        for i, color in enumerate(("#e74032", "#ff841b", "#ffdf29", "#69b933", "#00a6cb",
                                   "#174ec5", "#ad38d2", "#858b90", "#252525", "#ffffff")):
            swatch = QToolButton()
            swatch.setAccessibleName(color)
            swatch.setIcon(icon("color", color))
            swatch.setIconSize(QSize(26, 26))
            swatch.clicked.connect(lambda _, value=color: self.choose(value))
            grid.addWidget(swatch, i // 5, i % 5)
        action = QWidgetAction(menu)
        action.setDefaultWidget(palette)
        menu.addAction(action)
        menu.addAction("다른 색상 선택…").triggered.connect(self.custom_color)
        return menu

    def choose(self, color):
        self.color.menu().close()
        self.ink.colors[self.ink.tool] = color
        self.color.setIcon(icon("color", color))
        self.body.setFocus()

    def custom_color(self):
        color = QColorDialog.getColor(QColor(self.ink.colors[self.ink.tool]), self, "필기 색상")
        if color.isValid():
            self.choose(color.name())

    def set_width(self, width):
        self.ink.widths[self.ink.tool] = width
        self.body.update_pointer()

    def set_eraser(self, whole):
        self.ink.whole = whole
        self.select("eraser")

    def select(self, key):
        self.ink.finish()
        self.ink.tool = key
        self.tools[key].setChecked(True)
        self.width_box.setValue(self.ink.widths[key])
        self.color.setEnabled(key != "eraser")
        if key != "eraser":
            self.color.setIcon(icon("color", self.ink.colors[key]))
        eraser = self.tools["eraser"]
        for action, whole in zip(self.eraser_menu.actions(), (False, True)):
            action.setChecked(whole == self.ink.whole)
            if action.isChecked():
                eraser.setToolTip(f"지우개 · {action.text()}")
        self.body.update_pointer()
        if self.body.pen_mode:
            self.body.setFocus()

    def sync_history(self):
        self.undo.setEnabled(bool(self.ink.undo_stack))
        self.redo.setEnabled(bool(self.ink.redo_stack))
        self.clear.setEnabled(bool(self.ink.strokes))

    def clear_all(self):
        if QMessageBox.question(self, "전체 지우기", "이 메모의 필기를 모두 지울까요?",
                                QMessageBox.Yes | QMessageBox.No, QMessageBox.No) == QMessageBox.Yes:
            self.ink.clear()
        self.body.setFocus()
