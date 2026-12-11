"""선택한 날짜의 일정 목록과 생성·수정 대화상자."""

import sqlite3

from PySide6.QtCore import QDate, Qt
from PySide6.QtWidgets import (
    QDateEdit, QDialog, QDialogButtonBox, QFormLayout, QHBoxLayout, QLabel,
    QLineEdit, QListWidget, QListWidgetItem, QMessageBox, QPlainTextEdit,
    QPushButton, QVBoxLayout, QWidget,
)


class EventDialog(QDialog):
    def __init__(self, store, day, original, parent):
        super().__init__(parent)
        self.store = store
        self.original = original
        self.event_id = None
        self.setWindowTitle("일정 수정" if original else "새 일정")
        self.resize(400, 360)
        form = QFormLayout(self)
        self.title = QLineEdit()
        self.day = QDateEdit(day)
        self.day.setDateRange(QDate(1, 1, 1), QDate(9999, 12, 31))
        self.day.setDate(day)
        self.day.setCalendarPopup(True)
        self.day.setDisplayFormat("yyyy-MM-dd")
        self.start = QLineEdit()
        self.start.setPlaceholderText("예: 09:30")
        self.description = QPlainTextEdit()
        if original:
            self.title.setText(original["title"])
            self.start.setText(original["start_time"])
            self.description.setPlainText(original["description"])
        form.addRow("제목 (필수)", self.title)
        form.addRow("날짜 (필수)", self.day)
        form.addRow("시작 시각 (필수)", self.start)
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
                self.day.date().toString(Qt.DateFormat.ISODate), self.start.text().strip(),
                self.original)
        except (ValueError, sqlite3.Error) as error:
            self.error.setText(str(error))
            return
        self.accept()


class DayAgenda(QWidget):
    def __init__(self, store, calendar):
        super().__init__()
        self.store = store
        self.calendar = calendar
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
        self.list.setAccessibleName("선택 날짜의 일정")
        layout.addWidget(self.list)
        self.add.clicked.connect(lambda: self.open_dialog(None))
        self.edit.clicked.connect(self.edit_selected)
        self.list.itemActivated.connect(self.edit_selected)
        self.remove.clicked.connect(self.delete_selected)
        self.list.currentRowChanged.connect(self.update_buttons)
        calendar.selectionChanged.connect(self.refresh)
        calendar.currentPageChanged.connect(self.follow_month)

    def follow_month(self, year, month):
        selected = self.calendar.selectedDate()
        if (selected.year(), selected.month()) != (year, month):
            self.calendar.setSelectedDate(QDate(year, month, 1))

    def refresh(self, select_id=None):
        self.list.clear()
        day = self.calendar.selectedDate().toString(Qt.DateFormat.ISODate)
        try:
            events = self.store.events_on(day)
        except sqlite3.Error as error:
            self.heading.setText(f"조회 실패 · {error}")
            self.update_buttons()
            return
        self.heading.setText(f"{day} · 일정 {len(events)}개")
        for event in events:
            item = QListWidgetItem(f"{event['start_time']}    {event['title']}", self.list)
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
        dialog = EventDialog(self.store, self.calendar.selectedDate(), original, self)
        if dialog.exec() == QDialog.Accepted:
            self.calendar.setSelectedDate(dialog.day.date())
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
