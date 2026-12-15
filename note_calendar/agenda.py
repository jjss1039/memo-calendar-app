"""선택한 날짜의 일정 목록과 생성·수정 대화상자."""

import re
import sqlite3

from PySide6.QtCore import QDate, QEvent, Qt, Signal
from PySide6.QtGui import QColor, QIcon, QPainter, QPen, QPixmap
from PySide6.QtWidgets import (
    QColorDialog, QStyle, QTableView,
    QCalendarWidget, QMenu, QWidgetAction, QDialog, QDialogButtonBox, QFormLayout, QHBoxLayout, QLabel,
    QLineEdit, QListView, QListWidget, QListWidgetItem, QMessageBox, QPlainTextEdit,
    QPushButton, QStyledItemDelegate, QStyleOptionViewItem, QVBoxLayout, QWidget,
)

from .storage import DEFAULT_EVENT_COLOR


class EventCalendar(QCalendarWidget):
    def __init__(self):
        super().__init__()
        self.colors = {}

    def marks(self, date):
        return self.colors.get(date.toString(Qt.ISODate), [])

    def paintCell(self, painter, rect, date):
        super().paintCell(painter, rect, date)
        colors = self.marks(date)
        if not colors:
            return
        painter.save()
        painter.setRenderHint(QPainter.Antialiasing)
        painter.setClipRect(rect)
        # 모든 선은 같은 높이에 둔다. 뒤에 만든 일정의 둥근 시작점이 앞선 끝을 덮는다.
        count = len(colors)
        length = min(18, max(1, rect.width() - 8))
        step = min(13, max(1, (rect.width() - 8 - length) // max(1, count - 1)))
        span = length + step * (count - 1)
        left = rect.center().x() - span // 2
        y = min(rect.bottom() - 2, rect.center().y() + 11)
        for i, color in enumerate(colors):
            x = left + step * i
            outline = "#88938f" if QColor(color).lightness() > 228 else "white"
            for ink, width in ((QColor(outline), 6), (QColor(color), 4)):
                painter.setPen(QPen(ink, width, Qt.SolidLine, Qt.RoundCap))
                painter.drawLine(x, y, x + length, y)
        painter.restore()


MONTH_DAY = re.compile(
    r"(?<!\d)(?<!\d[./])(\d{1,2})(?:월[ \t]*(\d{1,2})일|[./](\d{1,2}))(?!\d|[./]\d)"
)


def selection_defaults(text, year):
    """선택한 원문은 그대로 두고 첫 유효 날짜만 제목 후보에서 뺀다."""
    day = QDate()
    for match in MONTH_DAY.finditer(text):
        candidate = QDate(year, int(match[1]), int(match[2] or match[3]))
        if candidate.isValid():
            day = candidate
            left = text[:match.start()].rstrip(" \t")
            right = text[match.end():].lstrip(" \t")
            text = left + " " + right
            break
    title = next((line.strip() for line in text.splitlines() if line.strip()), "")
    return title, day


class EventDialog(QDialog):
    def __init__(self, store, day, original, parent, *, source_note_id=None, selection="", source_start=None):
        super().__init__(parent)
        self.store = store
        self.original = original
        self.source_note_id = source_note_id
        self.source_start = source_start
        self.source_text = selection if source_note_id is not None else None
        self.event_id = None
        self.setWindowTitle("일정 수정" if original else "새 일정")
        self.resize(400, 360)
        form = QFormLayout(self)
        self.title = QLineEdit()
        self.day = QLineEdit()
        self.day.setAccessibleName("일정 날짜")
        self.day.setPlaceholderText("YYYY-MM-DD")
        if source_note_id is None:
            self.day.setText(day.toString(Qt.DateFormat.ISODate))
        elif selection and not original:
            title, detected = selection_defaults(selection, QDate.currentDate().year())
            self.title.setText(title)
            if detected.isValid():
                day = detected
                self.day.setText(day.toString("yyyy/MM/dd"))
        dates = QHBoxLayout()
        dates.addWidget(self.day)
        pick = QPushButton("날짜 선택")
        dates.addWidget(pick)
        picker = QCalendarWidget()
        picker.setDateRange(QDate(1, 1, 1), QDate(9999, 12, 31))
        picker.setSelectedDate(day)
        menu = QMenu(pick)
        action = QWidgetAction(menu)
        action.setDefaultWidget(picker)
        menu.addAction(action)
        pick.setMenu(menu)

        def choose_date(chosen):
            self.day.setText(chosen.toString(Qt.DateFormat.ISODate))
            menu.close()

        picker.clicked.connect(choose_date)
        picker.activated.connect(choose_date)
        self.description = QPlainTextEdit()
        if original:
            self.title.setText(original["title"])
            self.description.setPlainText(original["description"])
        elif selection:
            self.description.setPlainText(selection)
        form.addRow("제목 (필수)", self.title)
        form.addRow("날짜 (필수)", dates)
        self.color_button = QPushButton("색상 선택")
        self.set_color(original["color"] if original else DEFAULT_EVENT_COLOR)
        self.color_button.clicked.connect(self.choose_color)
        form.addRow("일정 색상", self.color_button)
        form.addRow("설명", self.description)
        self.error = QLabel()
        self.error.setWordWrap(True)
        form.addRow(self.error)
        buttons = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel)
        buttons.button(QDialogButtonBox.Save).setText("저장")
        buttons.button(QDialogButtonBox.Cancel).setText("취소")
        buttons.accepted.connect(self.save)
        buttons.rejected.connect(self.reject)
        form.addRow(buttons)

    def set_color(self, color):
        self.color = color
        swatch = QPixmap(16, 16)
        swatch.fill(QColor(color))
        self.color_button.setIcon(QIcon(swatch))
        self.color_button.setToolTip(color)

    def choose_color(self):
        chosen = QColorDialog.getColor(QColor(self.color), self, "일정 색상 선택")
        if chosen.isValid():
            self.set_color(chosen.name())

    def iso_day(self):
        return self.day.text().strip().replace("/", "-")

    def save(self):
        try:
            self.event_id = self.store.save_event(
                self.title.text(), self.description.toPlainText(),
                self.iso_day(), self.original, source_note_id=self.source_note_id, color=self.color,
                source_start=self.source_start, source_text=self.source_text)
        except (ValueError, sqlite3.Error) as error:
            self.error.setText(str(error))
            return
        self.accept()


class AgendaRowDelegate(QStyledItemDelegate):
    """Measure rows against the viewport so Qt can elide or wrap their text."""

    def paint(self, painter, option, index):
        event = index.data(Qt.UserRole)
        text = QStyleOptionViewItem(option)
        text.rect.adjust(22, 0, -30, 0)
        selected = bool(option.state & QStyle.State_Selected)
        painter.fillRect(option.rect, QColor("#E3F2EB" if selected else "#FFFFFF"))
        super().paint(painter, text, index)
        rect = option.rect
        painter.save()
        painter.setRenderHint(QPainter.Antialiasing)
        y = rect.top() + 11 + option.fontMetrics.height() // 2 if self.parent().wordWrap() else rect.center().y()
        painter.setPen(QPen(QColor("#000000"), 0.25))
        painter.setBrush(QColor(event["color"]))
        painter.drawEllipse(rect.left() + 9, y - 5, 10, 10)
        if event["completed"]:
            x = rect.right() - 23
            painter.setPen(QPen(QColor("#d52c39"), 3, Qt.SolidLine, Qt.RoundCap))
            painter.drawLine(x, y, x + 4, y + 4)
            painter.drawLine(x + 4, y + 4, x + 13, y - 5)
        painter.restore()

    def sizeHint(self, option, index):
        measured = QStyleOptionViewItem(option)
        width = self.parent().viewport().width()
        measured.rect.setWidth(max(1, width - 52))
        size = super().sizeHint(measured, index)
        if not self.parent().wordWrap():
            size.setHeight(option.fontMetrics.height() + 16)
        size.setWidth(width)
        return size


class DayAgenda(QWidget):
    source_requested = Signal(object)
    events_changed = Signal()

    def __init__(self, store, calendar):
        super().__init__()
        self.store = store
        self.calendar = calendar
        self.day_detail = False
        calendar.setDateRange(QDate(1, 1, 1), QDate(9999, 12, 31))
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        header = QHBoxLayout()
        self.heading = QLabel()
        self.heading.setObjectName("SectionTitle")
        self.heading.installEventFilter(self)
        header.addWidget(self.heading, 1)
        self.add = QPushButton("+ 일정")
        self.edit = QPushButton("수정")
        self.remove = QPushButton("삭제")
        for button in (self.add, self.edit, self.remove):
            header.addWidget(button)
        layout.addLayout(header)
        self.list = QListWidget()
        self.list.setObjectName("AgendaList")
        self.list.setContextMenuPolicy(Qt.CustomContextMenu)
        self.list.customContextMenuRequested.connect(self.event_menu)
        self.list.setItemDelegate(AgendaRowDelegate(self.list))
        self.list.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.list.setVerticalScrollMode(QListView.ScrollPerPixel)
        self.list.setResizeMode(QListView.Adjust)
        self.list.viewport().installEventFilter(self)
        self.installEventFilter(self)
        layout.addWidget(self.list)
        self.add.clicked.connect(lambda: self.open_dialog(None))
        self.edit.clicked.connect(self.edit_selected)
        self.list.itemActivated.connect(self.edit_selected)
        self.remove.clicked.connect(self.delete_selected)
        self.list.currentRowChanged.connect(self.update_buttons)
        calendar.selectionChanged.connect(self.refresh)
        calendar.clicked.connect(self.show_day)
        calendar.activated.connect(self.show_day)
        calendar.currentPageChanged.connect(self.follow_month)

    def follow_month(self, year, month):
        self.day_detail = False
        selected = self.calendar.selectedDate()
        if (selected.year(), selected.month()) != (year, month):
            self.calendar.setSelectedDate(QDate(year, month, 1))
        self.refresh()

    def show_month(self):
        self.day_detail = False
        self.refresh()

    def show_day(self):
        self.day_detail = True
        self.refresh()

    def eventFilter(self, watched, event):
        if (event.type() == QEvent.MouseButtonPress and event.button() == Qt.LeftButton
                and self.isVisible()):
            point = event.position().toPoint()
            if watched is self.list.viewport():
                blank = self.list.itemAt(point) is None
            else:
                blank = watched.childAt(point) is None
            if blank:
                if self.day_detail:
                    self.show_month()
                self.list.clearSelection()
                self.list.setCurrentRow(-1)
                self.calendar.findChild(QTableView).clearSelection()
                return True
        return super().eventFilter(watched, event)

    def refresh(self, select_id=None):
        self.list.clear()
        day = self.calendar.selectedDate().toString(Qt.DateFormat.ISODate)
        year, month = self.calendar.yearShown(), self.calendar.monthShown()
        try:
            events = (self.store.events_on(day) if self.day_detail
                      else self.store.events_in_month(year, month))
            self.calendar.colors = self.store.event_colors()
            self.calendar.updateCells()
        except sqlite3.Error as error:
            self.heading.setText(f"조회 실패 · {error}")
            self.update_buttons()
            return
        period = day if self.day_detail else f"{year}년 {month}월"
        self.heading.setText(f"{period} · 일정 {len(events)}개")
        self.list.setAccessibleName(self.heading.text())
        self.list.setWordWrap(self.day_detail)
        self.list.setTextElideMode(Qt.ElideNone if self.day_detail else Qt.ElideRight)
        for event in events:
            title, description = event["title"], event["description"]
            if self.day_detail:
                text = f"{title}\n{description}" if description else title
            else:
                preview = " ".join(description.splitlines())
                text = f"{event['event_date']}    {title}    {preview}".rstrip()
            item = QListWidgetItem(text, self.list)
            item.setData(Qt.ItemDataRole.UserRole, dict(event))
            item.setData(Qt.AccessibleTextRole, ("완료 · " if event["completed"] else "") + text)
            if event["id"] == select_id:
                self.list.setCurrentItem(item)
        self.update_buttons()

    def event_menu(self, point):
        item = self.list.itemAt(point)
        if not item:
            return
        self.list.setCurrentItem(item)
        original = item.data(Qt.UserRole)
        menu = QMenu(self)
        toggle = menu.addAction("완료 해제" if original["completed"] else "완료 표시")
        source = None
        if original["source_note_id"] is not None:
            source = menu.addAction("메모장으로 이동")
        menu.addSeparator()
        edit = menu.addAction("수정")
        delete = menu.addAction("삭제")
        chosen = menu.exec(self.list.viewport().mapToGlobal(point))
        menu.deleteLater()
        if chosen is None:
            return
        if chosen is source:
            self.source_requested.emit(original["id"])
        elif chosen is edit:
            self.open_dialog(original)
        elif chosen is delete:
            self.confirm_delete(original)
        elif chosen is toggle:
            try:
                self.store.set_event_completed(original, not original["completed"])
                self.events_changed.emit()
            except sqlite3.Error as error:
                QMessageBox.warning(self, "완료 상태 변경 실패", str(error))
            self.refresh(original["id"])

    def refresh_selection(self):
        current = self.list.currentItem()
        self.refresh(current.data(Qt.UserRole)["id"] if current else None)

    def reveal_event(self, date, event_id, *, detail=None):
        if detail is None:
            detail = self.day_detail
        self.calendar.setSelectedDate(date)
        # 빈 공간 클릭으로 선택 표시만 해제된 같은 날짜도 다시 강조한다.
        grid = self.calendar.findChild(QTableView)
        if not grid.selectedIndexes():
            grid.setCurrentIndex(grid.currentIndex())
        self.day_detail = detail
        self.refresh(event_id)
        if self.list.currentItem():
            self.list.scrollToItem(self.list.currentItem())

    def update_buttons(self):
        selected = self.list.currentItem() is not None
        self.edit.setEnabled(selected)
        self.remove.setEnabled(selected)

    def edit_selected(self):
        item = self.list.currentItem()
        if item:
            self.open_dialog(item.data(Qt.ItemDataRole.UserRole))

    def open_dialog(self, original):
        day = (QDate.fromString(original["event_date"], Qt.ISODate) if original
               else self.calendar.selectedDate())
        dialog = EventDialog(self.store, day, original, self)
        if dialog.exec() == QDialog.Accepted:
            self.reveal_event(QDate.fromString(dialog.iso_day(), Qt.ISODate), dialog.event_id)
            self.events_changed.emit()
        else:
            self.refresh(original["id"] if original else None)
        dialog.deleteLater()

    def delete_selected(self):
        item = self.list.currentItem()
        if not item:
            return
        self.confirm_delete(item.data(Qt.ItemDataRole.UserRole))

    def confirm_delete(self, event):
        if QMessageBox.question(self, "일정 삭제", "선택한 일정을 삭제할까요?",
                                QMessageBox.Yes | QMessageBox.No, QMessageBox.No) != QMessageBox.Yes:
            return
        try:
            self.store.delete_event(event)
            self.events_changed.emit()
        except sqlite3.Error as error:
            QMessageBox.warning(self, "일정 삭제 실패", str(error))
        self.refresh()
