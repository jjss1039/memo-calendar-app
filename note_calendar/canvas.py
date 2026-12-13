"""리치 텍스트와 필기가 같은 스크롤과 배율을 쓰는 편집 화면."""

from math import ceil

from PySide6.QtCore import QPointF, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QCursor, QImage, QKeySequence, QPainter, QPen, QPixmap
from PySide6.QtWidgets import QTextEdit

from .ink import Ink


class CanvasEdit(QTextEdit):
    zoom_changed = Signal(int)

    def __init__(self):
        super().__init__()
        self.ink = Ink(self)
        self.pen_mode = False
        self.zoom = 100
        self.wheel_delta = 0
        self.zoom_width = 0
        self.device = None
        self.layout_timer = QTimer(self, singleShot=True, interval=0)
        self.layout_timer.timeout.connect(self.layout_page)
        self.ink.history_changed.connect(self.layout_timer.start)
        self.ink.history_changed.connect(self.update_hint)
        self.document().documentLayout().documentSizeChanged.connect(self.schedule_layout)
        self.textChanged.connect(self.schedule_layout)

    @property
    def scale(self):
        return self.zoom / 100

    def scroll_offset(self):
        return QPointF(self.horizontalScrollBar().value(), self.verticalScrollBar().value())

    def logical_width(self):
        return self.zoom_width or self.viewport().width()

    def schedule_layout(self):
        if self.zoom != 100 or self.ink.strokes:
            self.layout_timer.start()

    def layout_page(self):
        # 첫 필기 당시의 줄바꿈 폭을 유지하고, 본문 아래 빈 곳의 필기도 스크롤에 포함한다.
        fixed = self.ink.paper_width if self.ink.strokes else self.zoom_width
        mode = self.LineWrapMode.FixedPixelWidth if fixed else self.LineWrapMode.WidgetWidth
        if self.lineWrapMode() != mode:
            self.setLineWrapMode(mode)
        width = round(fixed * self.scale) if fixed else self.viewport().width()
        if fixed and self.lineWrapColumnOrWidth() != width:
            self.setLineWrapColumnOrWidth(width)
        doc = self.document()
        if doc.textWidth() != width:
            doc.setTextWidth(width)
        right, bottom = self.ink.bounds()
        size = doc.size()
        for bar, extent, visible, policy, setter in (
            (self.verticalScrollBar(), max(bottom, size.height()), self.viewport().height(),
             self.verticalScrollBarPolicy(), self.setVerticalScrollBarPolicy),
            (self.horizontalScrollBar(), max(right, size.width()), self.viewport().width(),
             self.horizontalScrollBarPolicy(), self.setHorizontalScrollBarPolicy),
        ):
            maximum = max(0, ceil(extent) - visible)
            desired = Qt.ScrollBarAlwaysOn if maximum and self.ink.strokes else Qt.ScrollBarAsNeeded
            if policy != desired:
                setter(desired)
                self.layout_timer.start()
            bar.setPageStep(visible)
            bar.setRange(0, maximum)
        self.viewport().update()

    def set_zoom(self, percent, focus=None):
        percent = max(30, min(300, percent))
        if percent == self.zoom:
            return
        if focus is None:
            focus = QPointF(0, 0)
        anchor = (focus + self.scroll_offset()) / self.scale
        if self.zoom == 100:
            self.zoom_width = self.viewport().width()
        self.zoom = percent
        if percent == 100:
            self.zoom_width = 0
        # 글자 크기 자체를 수정하면 자동 저장과 텍스트 실행 취소 이력이 바뀐다.
        # 레이아웃의 측정 장치만 바꿔 명시적인 pt 서식도 같은 비율로 표시한다.
        device = QImage(1, 1, QImage.Format_ARGB32)
        device.setDotsPerMeterX(round(self.logicalDpiX() * self.scale / 0.0254))
        device.setDotsPerMeterY(round(self.logicalDpiY() * self.scale / 0.0254))
        doc = self.document()
        doc.documentLayout().setPaintDevice(device if percent != 100 else self.viewport())
        self.device = device
        doc.markContentsDirty(0, doc.characterCount())
        self.layout_page()
        offset = anchor * self.scale - focus
        self.horizontalScrollBar().setValue(round(offset.x()))
        self.verticalScrollBar().setValue(round(offset.y()))
        self.update_pointer()
        self.zoom_changed.emit(percent)

    def wheelEvent(self, event):
        if event.modifiers() & Qt.ControlModifier:
            self.ink.finish()
            self.wheel_delta += event.angleDelta().y()
            steps = int(self.wheel_delta / 120)
            self.wheel_delta -= steps * 120
            if steps:
                self.set_zoom(self.zoom + 10 * steps, event.position())
            event.accept()
            return
        super().wheelEvent(event)

    def set_pen_mode(self, enabled):
        self.ink.finish()
        self.pen_mode = enabled
        self.setReadOnly(enabled)
        self.update_hint()
        self.update_pointer()
        self.viewport().update()

    def update_pointer(self):
        if not self.pen_mode or self.ink.tool != "eraser":
            self.viewport().setCursor(Qt.CrossCursor if self.pen_mode else Qt.IBeamCursor)
            return
        diameter = max(2, round(self.ink.widths["eraser"] * self.scale))
        pointer = QPixmap(diameter + 4, diameter + 4)
        pointer.fill(Qt.transparent)
        painter = QPainter(pointer)
        painter.setRenderHint(QPainter.Antialiasing)
        for color, width in (("white", 3), ("#384844", 1)):
            painter.setPen(QPen(QColor(color), width))
            painter.drawEllipse(2, 2, diameter, diameter)
        painter.end()
        self.viewport().setCursor(QCursor(pointer))

    def update_hint(self):
        self.setPlaceholderText("" if self.pen_mode or self.ink.strokes else "내용을 입력하세요")

    def mousePressEvent(self, event):
        if self.pen_mode:
            if event.button() == Qt.LeftButton:
                self.setFocus()
                self.ink.begin(event.position())
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseDoubleClickEvent(self, event):
        if self.pen_mode:
            self.mousePressEvent(event)
            return
        super().mouseDoubleClickEvent(event)

    def mouseMoveEvent(self, event):
        if self.pen_mode:
            self.ink.extend(event.position())
            event.accept()
            return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event):
        if self.pen_mode:
            if event.button() == Qt.LeftButton:
                self.ink.extend(event.position())
                self.ink.finish()
            event.accept()
            return
        super().mouseReleaseEvent(event)

    def keyPressEvent(self, event):
        if self.pen_mode and event.matches(QKeySequence.Undo):
            self.ink.undo()
        elif self.pen_mode and event.matches(QKeySequence.Redo):
            self.ink.redo()
        else:
            super().keyPressEvent(event)

    def paintEvent(self, event):
        super().paintEvent(event)
        if self.ink.strokes or self.ink.active is not None:
            painter = QPainter(self.viewport())
            self.ink.paint(painter)
            painter.end()
