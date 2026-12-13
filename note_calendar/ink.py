"""메모 본문과 독립적인 벡터 필기. 좌표 단위는 확대 전 문서의 논리 픽셀이다."""

from dataclasses import dataclass, replace

from PySide6.QtCore import QByteArray, QDataStream, QIODevice, QObject, QPointF, Qt, Signal
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPainterPathStroker, QTextCursor


@dataclass(frozen=True)
class Stroke:
    anchor: QTextCursor
    color: QColor
    path: QPainterPath  # 문단의 위쪽을 기준으로 한 채워진 외곽선


def outline(line, diameter):
    if line.isEmpty():
        path = QPainterPath()
        path.addEllipse(line.currentPosition(), diameter / 2, diameter / 2)
        return path
    stroker = QPainterPathStroker()
    stroker.setWidth(diameter)
    stroker.setCapStyle(Qt.RoundCap)
    stroker.setJoinStyle(Qt.RoundJoin)
    return stroker.createStroke(line)


class Ink(QObject):
    changed = Signal()
    history_changed = Signal()

    def __init__(self, body):
        super().__init__(body)
        self.body = body
        self.tool = "pen"
        self.colors = {"pen": "#174ec5", "marker": "#ffdf29"}
        self.widths = {"pen": 3, "marker": 20, "eraser": 24}
        self.whole = False
        self.strokes = []
        self.undo_stack = []
        self.redo_stack = []
        self.paper_width = 0
        self.active = None

    @staticmethod
    def decode(encoded):
        if not encoded:
            return 0, []
        data = QByteArray.fromBase64(encoded.encode("ascii"))
        stream = QDataStream(data, QIODevice.ReadOnly)
        stream.setVersion(QDataStream.Qt_6_0)
        width = stream.readInt32()
        paths = []
        while not stream.atEnd():
            index = stream.readInt32()
            path, color = QPainterPath(), QColor()
            stream >> color >> path
            if stream.status() != QDataStream.Ok or index < 0 or not color.isValid():
                raise ValueError("필기 데이터를 읽을 수 없습니다.")
            paths.append((index, color, path))
        if width <= 0 or not paths:
            raise ValueError("필기 데이터를 읽을 수 없습니다.")
        return width, paths

    def load(self, decoded=None):
        self.strokes = []
        self.active = None
        self.undo_stack.clear()
        self.redo_stack.clear()
        self.paper_width, paths = decoded or (0, [])
        doc = self.body.document()
        for index, color, path in paths:
            # 구버전에서 본문이 짧아져 원래 문단이 없으면 마지막 문단에 표시한다.
            block = doc.findBlockByNumber(min(index, doc.blockCount() - 1))
            self.strokes.append(Stroke(self.anchor(block), color, path))
        self.history_changed.emit()

    def dump(self):
        if not self.strokes:
            return None
        data = QByteArray()
        stream = QDataStream(data, QIODevice.WriteOnly)
        stream.setVersion(QDataStream.Qt_6_0)
        stream.writeInt32(self.paper_width)
        for stroke in self.strokes:
            stream.writeInt32(stroke.anchor.blockNumber())
            stream << stroke.color << stroke.path
        return bytes(data.toBase64()).decode("ascii")

    @staticmethod
    def anchor(block):
        cursor = QTextCursor(block)
        cursor.setKeepPositionOnInsert(True)
        return cursor

    def top(self, stroke):
        layout = self.body.document().documentLayout()
        return layout.blockBoundingRect(stroke.anchor.block()).top() / self.body.scale

    def point(self, pos):
        return (QPointF(pos) + self.body.scroll_offset()) / self.body.scale

    def begin(self, pos):
        if self.active is not None:
            self.finish()
        point = self.point(pos)
        self.active = QPainterPath(point)
        self.before = self.strokes
        if self.tool == "eraser":
            self.erase(self.active)
        else:
            block = self.body.cursorForPosition(pos.toPoint()).block()
            color = QColor(self.colors[self.tool])
            if self.tool == "marker":
                color.setAlpha(100)
            self.pending = Stroke(self.anchor(block), color, QPainterPath())
        self.body.viewport().update()

    def extend(self, pos):
        if self.active is None:
            return
        point = self.point(pos)
        last = self.active.currentPosition()
        if point == last:
            return
        if self.tool == "eraser":
            segment = QPainterPath(last)
            segment.lineTo(point)
            self.erase(segment)
        self.active.lineTo(point)
        self.body.viewport().update()

    def finish(self):
        if self.active is None:
            return
        if self.tool != "eraser":
            if not self.strokes:
                self.paper_width = self.body.logical_width()
            path = outline(self.active, self.widths[self.tool])
            path.translate(0, -self.top(self.pending))
            self.strokes = self.strokes + [replace(self.pending, path=path)]
        self.active = None
        if self.strokes is not self.before:
            self.record(self.before)
        self.before = None
        self.pending = None

    def erase(self, segment):
        # 점 사이를 연결한 지우개 궤적을 빼므로 빠르게 지나가도 중간이 남지 않는다.
        mask = outline(segment, self.widths["eraser"])
        remaining = []
        changed = False
        for stroke in self.strokes:
            if not stroke.anchor.block().isVisible():
                remaining.append(stroke)
                continue
            local = mask.translated(0, -self.top(stroke))
            # 경계만 닿은 경우에는 비어 있는 틈에서 획 전체가 사라지면 안 된다.
            if (not stroke.path.controlPointRect().intersects(local.controlPointRect())
                    or stroke.path.intersected(local).isEmpty()):
                remaining.append(stroke)
                continue
            changed = True
            if not self.whole:
                path = stroke.path.subtracted(local)
                if not path.isEmpty():
                    remaining.append(replace(stroke, path=path))
        if changed:
            self.strokes = remaining

    def clear(self):
        self.finish()
        if self.strokes:
            previous, self.strokes = self.strokes, []
            self.record(previous)

    def record(self, previous):
        # 변경한 경로만 새로 만들고 한 번의 드래그를 하나의 이력으로 묶는다.
        self.undo_stack.append(previous)
        del self.undo_stack[:-100]
        self.redo_stack.clear()
        self.notify()

    def undo(self):
        self.finish()
        if self.undo_stack:
            self.redo_stack.append(self.strokes)
            self.strokes = self.undo_stack.pop()
            self.notify()

    def redo(self):
        self.finish()
        if self.redo_stack:
            self.undo_stack.append(self.strokes)
            self.strokes = self.redo_stack.pop()
            self.notify()

    def notify(self):
        self.body.viewport().update()
        self.history_changed.emit()
        self.changed.emit()

    def bounds(self):
        right = bottom = 0
        for stroke in self.strokes:
            if stroke.anchor.block().isVisible():
                rect = stroke.path.controlPointRect()
                right = max(right, rect.right())
                bottom = max(bottom, self.top(stroke) + rect.bottom())
        return right * self.body.scale, bottom * self.body.scale

    def paint(self, painter):
        painter.setRenderHint(QPainter.Antialiasing)
        painter.translate(-self.body.scroll_offset())
        painter.scale(self.body.scale, self.body.scale)
        for stroke in self.strokes:
            if stroke.anchor.block().isVisible():
                painter.save()
                painter.translate(0, self.top(stroke))
                painter.fillPath(stroke.path, stroke.color)
                painter.restore()
        if self.active is not None and self.tool != "eraser":
            painter.fillPath(outline(self.active, self.widths[self.tool]), self.pending.color)
