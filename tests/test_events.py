import sqlite3
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from PySide6.QtCore import QCoreApplication, QDate, QEvent, QTimer
from PySide6.QtWidgets import QApplication, QDialogButtonBox, QMessageBox

from note_calendar.storage import Store
from note_calendar.agenda import EventDialog
from note_calendar.window import MainWindow


class CalendarTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = Path(directory.name) / "calendar.db"
        self.window = MainWindow(self.path)
        self.addCleanup(self.close_window)
        self.window.show()
        self.window.calendar_button.click()
        self.agenda = self.window.agenda
        self.calendar = self.agenda.calendar
        self.day = QDate(2026, 12, 16)
        self.calendar.setSelectedDate(self.day)

    def close_window(self):
        self.window.close()
        self.window.deleteLater()
        QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)

    def submit(self, button, fill):
        def interact():
            dialog = self.app.activeModalWidget()
            try:
                fill(dialog)
                dialog.findChild(QDialogButtonBox).button(QDialogButtonBox.Save).click()
            finally:
                if dialog.isVisible():
                    dialog.reject()
        QTimer.singleShot(0, interact)
        button.click()

    def test_move_edit_cancel_delete(self):
        target = QDate(2027, 1, 23)

        def create(dialog):
            dialog.title.setText("발표")
            dialog.start.setText("09:00")
            dialog.description.setPlainText("자료\n검토")
        self.submit(self.agenda.add, create)
        self.assertEqual(self.agenda.list.currentItem().text(), "09:00    발표")

        def move(dialog):
            dialog.day.setDate(target)
            dialog.start.setText("00:00")
            dialog.title.setText("변경된 발표")
        self.submit(self.agenda.edit, move)
        self.assertEqual(self.calendar.selectedDate(), target)
        self.assertEqual(self.agenda.list.currentItem().text(), "00:00    변경된 발표")
        self.calendar.setSelectedDate(self.day)
        self.assertEqual(self.agenda.list.count(), 0)
        self.calendar.setSelectedDate(target)
        self.agenda.list.setCurrentRow(0)
        QTimer.singleShot(0, lambda: self.app.activeModalWidget().reject())
        self.agenda.edit.click()
        with patch.object(QMessageBox, "question", return_value=QMessageBox.No):
            self.agenda.remove.click()
        self.assertEqual(self.agenda.list.count(), 1)
        with patch.object(QMessageBox, "question", return_value=QMessageBox.Yes):
            self.agenda.remove.click()
        self.assertEqual(self.agenda.list.count(), 0)
        self.assertEqual(self.window.store.events_on("2027-01-23"), [])

    def test_required_fields_and_invalid_dates(self):
        store = self.window.store
        for title, day, start in [(" ", "2028-02-29", "09:00"), ("일정", "", "09:00"),
                                  ("일정", "2027-02-29", "09:00"), ("일정", "2028-02-29", ""),
                                  ("일정", "2028-02-29", "24:00"), ("일정", "2028-02-29", "12:60")]:
            with self.subTest(title=title, day=day, start=start), self.assertRaises(ValueError):
                store.save_event(title, "", day, start)
        for start in ("23:59", "00:00", "12:00"):
            store.save_event("같은 제목", "", "2028-02-29", start)
        self.assertEqual([r["start_time"] for r in store.events_on("2028-02-29")],
                         ["00:00", "12:00", "23:59"])

    def test_invalid_input_stays_in_dialog_and_cancel_writes_nothing(self):
        dialog = EventDialog(self.window.store, self.day, None, self.agenda)
        dialog.show()
        save = dialog.findChild(QDialogButtonBox).button(QDialogButtonBox.Save)
        save.click()
        self.assertIn("제목", dialog.error.text())
        dialog.title.setText("초안")
        save.click()
        self.assertIn("시작 시각", dialog.error.text())
        self.assertTrue(dialog.isVisible())
        self.assertEqual(dialog.title.text(), "초안")
        dialog.reject()
        self.assertEqual(self.window.store.events_on("2026-12-16"), [])

    def test_month_navigation_updates_day_list(self):
        self.window.store.save_event("새해", "", "2027-01-01", "08:00")
        self.calendar.showNextMonth()
        self.assertEqual(self.calendar.selectedDate(), QDate(2027, 1, 1))
        self.assertEqual(self.agenda.list.item(0).text(), "08:00    새해")

    def test_upgrade_preserves_notes_and_categories(self):
        store = self.window.store
        category = store.add_category("기존 분류", "#123456")
        note_id, _ = store.save(None, None, "기존 메모", "이전 본문", category)
        with store.db:
            store.db.execute("DROP TABLE events")
            store.db.execute("PRAGMA user_version=1")
        upgraded = Store(self.path)
        self.addCleanup(upgraded.db.close)
        self.assertEqual(upgraded.notes(category)[0]["id"], note_id)
        self.assertEqual(upgraded.notes(category)[0]["body"], "이전 본문")
        self.assertEqual(upgraded.events_on("2026-12-16"), [])
        self.assertEqual(upgraded.db.execute("PRAGMA user_version").fetchone()[0], 2)

    def test_stale_edits_cannot_overwrite_event(self):
        store = self.window.store
        store.save_event("이전", "", "2026-12-16", "10:00")
        original, = store.events_on("2026-12-16")
        store.save_event("최신", "", "2026-12-17", "14:30", original)
        with self.assertRaises(sqlite3.DatabaseError):
            store.delete_event(original)
        with self.assertRaises(sqlite3.DatabaseError):
            store.save_event("충돌", "", "2026-12-16", "10:00", original)
