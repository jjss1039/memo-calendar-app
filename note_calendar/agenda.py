"""선택한 날짜의 일정 목록과 생성·수정 대화상자."""

import sqlite3

from PySide6.QtCore import QDate, QEvent, Qt
from PySide6.QtWidgets import (
    QCalendarWidget, QMenu, QWidgetAction, QDialog, QDialogButtonBox, QFormLayout, QHBoxLayout, QLabel,
    QLineEdit, QListView, QListWidget, QListWidgetItem, QMessageBox, QPlainTextEdit,
    QPushButton, QStyledItemDelegate, QStyleOptionViewItem, QVBoxLayout, QWidget,
)


class EventDialog(QDialog):
    def __init__(self, store, day, original, parent, *, source_note_id=None, selection=""):
        super().__init__(parent)
        self.store = store
        self.original = original
        self.source_note_id = source_note_id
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
            self.title.setText(next(line.strip() for line in selection.splitlines() if line.strip()))
            self.description.setPlainText(selection)
        form.addRow("제목 (필수)", self.title)
        form.addRow("날짜 (필수)", dates)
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

    def save(self):
        try:
            self.event_id = self.store.save_event(
                self.title.text(), self.description.toPlainText(),
                self.day.text().strip(), self.original, source_note_id=self.source_note_id)
        except (ValueError, sqlite3.Error) as error:
            self.error.setText(str(error))
            return
        self.accept()


class AgendaRowDelegate(QStyledItemDelegate):
    """Measure rows against the viewport so Qt can elide or wrap their text."""

    def sizeHint(self, option, index):
        measured = QStyleOptionViewItem(option)
        width = self.parent().viewport().width()
        measured.rect.setWidth(width)
        size = super().sizeHint(measured, index)
        size.setWidth(width)
        return size


class DayAgenda(QWidget):
    def __init__(self, store, calendar):
        super().__init__()
        self.store = store
        self.calendar = calendar
        self.marked_days = set()
        self.day_detail = False
        calendar.setDateRange(QDate(1, 1, 1), QDate(9999, 12, 31))
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        header = QHBoxLayout()
        self.heading = QLabel()
        self.heading.setObjectName("SectionTitle")
        header.addWidget(self.heading, 1)
        self.add = QPushButton("+ 일정")
        self.edit = QPushButton("수정")
        self.remove = QPushButton("삭제")
        for button in (self.add, self.edit, self.remove):
            header.addWidget(button)
        layout.addLayout(header)
        self.list = QListWidget()
        self.list.setObjectName("AgendaList")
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
                and self.day_detail and self.isVisible()):
            point = event.position().toPoint()
            if watched is self.list.viewport():
                blank = self.list.itemAt(point) is None
            else:
                blank = watched.childAt(point) is None
            if blank:
                self.show_month()
                return True
        return super().eventFilter(watched, event)

    def refresh(self, select_id=None):
        self.list.clear()
        day = self.calendar.selectedDate().toString(Qt.DateFormat.ISODate)
        year, month = self.calendar.yearShown(), self.calendar.monthShown()
        try:
            events = (self.store.events_on(day) if self.day_detail
                      else self.store.events_in_month(year, month))
            days = self.store.event_days()
            for changed in self.marked_days ^ days:
                date = QDate.fromString(changed, Qt.DateFormat.ISODate)
                style = self.calendar.dateTextFormat(date)
                style.setFontUnderline(changed in days)
                self.calendar.setDateTextFormat(date, style)
            self.marked_days = days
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
            if event["id"] == select_id:
                self.list.setCurrentItem(item)
        self.update_buttons()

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
            detail = self.day_detail
            self.calendar.setSelectedDate(QDate.fromString(dialog.day.text().strip(), Qt.DateFormat.ISODate))
            self.day_detail = detail
            self.refresh(dialog.event_id)
        else:
            self.refresh(original["id"] if original else None)
        dialog.deleteLater()

    def delete_selected(self):
        item = self.list.currentItem()
        if not item:
            return
        event = item.data(Qt.ItemDataRole.UserRole)
        if QMessageBox.question(self, "일정 삭제", "선택한 일정을 삭제할까요?",
                                QMessageBox.Yes | QMessageBox.No, QMessageBox.No) != QMessageBox.Yes:
            return
        try:
            self.store.delete_event(event)
        except sqlite3.Error as error:
            QMessageBox.warning(self, "일정 삭제 실패", str(error))
        self.refresh()
