import sqlite3
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from PySide6.QtCore import QCoreApplication, QDate, QEvent, QPoint, QRect, QTimer, Qt
from PySide6.QtGui import QColor, QContextMenuEvent, QImage, QPainter
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QDialogButtonBox, QMessageBox, QTableView

from note_calendar.storage import Store
from note_calendar.agenda import EventDialog, selection_defaults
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

    def menu_for(self, row, caption=None, after=None):
        listing = self.agenda.list
        self.app.processEvents()
        labels = []

        def choose():
            menu = self.app.activePopupWidget()
            labels.extend(a.text() for a in menu.actions())
            for action in menu.actions():
                if action.text() == caption:
                    menu.setActiveAction(action)
                    if after:
                        QTimer.singleShot(0, after)
                    QTest.keyClick(menu, Qt.Key_Return)
                    return
            menu.close()

        QTimer.singleShot(0, choose)
        point = listing.visualItemRect(listing.item(row)).center()
        QApplication.sendEvent(listing.viewport(), QContextMenuEvent(
            QContextMenuEvent.Mouse, point, listing.viewport().mapToGlobal(point)))
        if caption:
            self.assertIn(caption, labels)
        return labels

    def test_source_menu_tracks_note_id_folder_and_trash(self):
        w, store = self.window, self.window.store
        key, revision = store.save(None, None, "원본", "첫 줄\n둘째 줄")
        store.save_event("직접 추가", "", "2026-12-16")
        store.save_event("첫 줄", "첫 줄", "2026-12-16", source_note_id=key)
        folder = store.name_folder("이동한 위치")
        store.move_note(key, folder)
        store.save(key, revision, "바뀐 제목", "변경된 원문")
        self.agenda.show_month()
        self.assertNotIn("메모장으로 이동", self.menu_for(0))
        self.menu_for(1, "메모장으로 이동")
        self.assertIs(w.pages.currentWidget(), w.editor)
        self.assertEqual((w.folder_id, w.note_id, w.title_input.text()), (folder, key, "바뀐 제목"))
        self.assertEqual(w.body_input.toPlainText(), "변경된 원문")
        w.show_calendar()
        store.delete(key, w.revision)
        self.menu_for(1, "메모장으로 이동")
        self.assertIs(w.pages.currentWidget(), w.calendar_page)
        self.assertNotIn("메모장으로 이동", self.menu_for(1))
        store.trash.restore([store.trash.entries()[0]["id"]])
        self.agenda.show_day()
        self.menu_for(1, "메모장으로 이동")
        self.assertEqual(w.note_id, key)

    def test_context_edit_and_delete_act_on_clicked_event(self):
        store = self.window.store
        for title in ("첫 일정", "둘째 일정"):
            store.save_event(title, "", "2026-12-16")
        self.agenda.show_day()
        self.agenda.list.setCurrentRow(0)

        def edit():
            dialog = self.app.activeModalWidget()
            dialog.title.setText("수정된 일정")
            dialog.save()

        self.menu_for(1, "수정", edit)
        self.assertEqual([r["title"] for r in store.events_on("2026-12-16")], ["첫 일정", "수정된 일정"])
        with patch.object(QMessageBox, "question", return_value=QMessageBox.No):
            self.menu_for(1, "삭제")
        self.assertEqual(self.agenda.list.count(), 2)
        with patch.object(QMessageBox, "question", return_value=QMessageBox.Yes):
            self.menu_for(1, "삭제")
        self.assertEqual([r["title"] for r in store.events_on("2026-12-16")], ["첫 일정"])

    def test_colors_completion_and_deselection(self):
        store = self.window.store

        def create(dialog):
            dialog.title.setText("첫 일정")
            with patch("note_calendar.agenda.QColorDialog.getColor", return_value=QColor("#123abc")):
                dialog.color_button.click()

        self.submit(self.agenda.add, create)
        colors = ["#123abc", "#c09011", "#853dad", "#987654"]
        for color in colors[1:]:
            store.save_event("추가", "", "2026-12-16", color=color)
        self.agenda.show_month()
        listing = self.agenda.list
        self.assertEqual(self.calendar.marks(self.day), colors[:3])
        self.assertEqual([listing.item(i).data(Qt.UserRole)["color"] for i in range(4)], colors)
        for completed in (True, False):
            actions = []
            def choose():
                menu = self.app.activePopupWidget()
                action = menu.actions()[0]
                actions.append(action.text())
                menu.setActiveAction(action)
                QTest.keyClick(menu, Qt.Key_Return)
            QTimer.singleShot(0, choose)
            point = listing.visualItemRect(listing.item(1)).center()
            QApplication.sendEvent(listing.viewport(), QContextMenuEvent(
                QContextMenuEvent.Mouse, point, listing.viewport().mapToGlobal(point)))
            self.assertEqual(actions, ["완료 표시" if completed else "완료 해제"])
            self.assertEqual(listing.item(1).data(Qt.UserRole)["completed"], completed)
            self.assertEqual(store.events_on("2026-12-16")[1]["completed"], completed)
            QTest.mouseClick(self.window.calendar_page, Qt.LeftButton, pos=QPoint(3, 3))
            self.assertIsNone(listing.currentItem())
            self.assertFalse(self.agenda.edit.isEnabled())
            self.assertFalse(self.calendar.findChild(QTableView).selectedIndexes())
        store.delete_event(store.events_on("2026-12-16")[0])
        self.agenda.refresh()
        self.assertEqual(self.calendar.marks(self.day), colors[1:])
        self.window.resize(450, 420)
        self.app.processEvents()
        self.assertLess(self.calendar.geometry().bottom(), self.agenda.geometry().top())

    def test_move_edit_cancel_delete(self):
        self.click_date(self.day)
        target = QDate(2027, 1, 23)

        def create(dialog):
            dialog.title.setText("발표")
            dialog.description.setPlainText("자료\n검토")
        self.submit(self.agenda.add, create)
        self.assertEqual(self.agenda.list.currentItem().text(), "발표\n자료\n검토")

        self.assertTrue(bool(self.calendar.marks(self.day)))

        def move(dialog):
            dialog.day.setText("2027-01-23")
            dialog.title.setText("변경된 발표")
        self.submit(self.agenda.edit, move)
        self.assertFalse(bool(self.calendar.marks(self.day)))
        self.assertTrue(bool(self.calendar.marks(target)))
        self.assertEqual(self.calendar.selectedDate(), target)
        self.assertEqual(self.agenda.list.currentItem().text(), "변경된 발표\n자료\n검토")
        self.click_date(self.day)
        self.assertEqual(self.agenda.list.count(), 0)
        self.click_date(target)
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
        self.assertFalse(bool(self.calendar.marks(target)))

    def test_required_fields_and_invalid_dates(self):
        store = self.window.store
        for title, day in [(" ", "2028-02-29"), ("일정", ""), ("일정", "2027-02-29")]:
            with self.subTest(title=title, day=day), self.assertRaises(ValueError):
                store.save_event(title, "", day)
        ids = [store.save_event("같은 제목", "", "2028-02-29") for _ in range(2)]
        self.assertEqual([r["id"] for r in store.events_on("2028-02-29")], ids)

    def test_invalid_input_stays_in_dialog_and_cancel_writes_nothing(self):
        dialog = EventDialog(self.window.store, self.day, None, self.agenda)
        dialog.show()
        save = dialog.findChild(QDialogButtonBox).button(QDialogButtonBox.Save)
        save.click()
        self.assertIn("제목", dialog.error.text())
        dialog.title.setText("초안")
        dialog.day.clear()
        save.click()
        self.assertIn("날짜", dialog.error.text())
        self.assertTrue(dialog.isVisible())
        self.assertEqual(dialog.title.text(), "초안")
        dialog.reject()
        self.assertEqual(self.window.store.events_on("2026-12-16"), [])

    def test_month_navigation_updates_day_list(self):
        self.window.store.save_event("새해", "", "2027-01-01")
        self.calendar.showNextMonth()
        self.assertEqual(self.calendar.selectedDate(), QDate(2027, 1, 1))
        self.assertEqual(self.agenda.list.item(0).text(), "2027-01-01    새해")

    def click_date(self, date):
        self.calendar.setSelectedDate(date)
        self.app.processEvents()
        grid = self.calendar.findChild(QTableView)
        QTest.mouseClick(grid.viewport(), Qt.LeftButton,
                         pos=grid.visualRect(grid.currentIndex()).center())
        self.app.processEvents()

    def test_month_preview_day_detail_and_blank_click(self):
        body = "첫째 줄\n" + "아주 긴 설명 " * 100
        for day, title, description in [("2026-12-30", "연말", ""),
                                        ("2026-12-16", "발표", body),
                                        ("2027-01-01", "다음 달", "")]:
            self.window.store.save_event(title, description, day)
        self.window.calendar_button.click()
        self.app.processEvents()
        listing = self.agenda.list
        self.assertEqual(listing.count(), 2)
        self.assertTrue(listing.item(0).text().startswith("2026-12-16    발표    첫째 줄 아주 긴"))
        self.assertNotIn("\n", listing.item(0).text())
        self.assertEqual(listing.textElideMode(), Qt.ElideRight)
        self.assertLessEqual(listing.visualItemRect(listing.item(0)).width(), listing.viewport().width())
        preview_height = listing.visualItemRect(listing.item(0)).height()
        self.window.resize(500, 600)
        self.app.processEvents()
        self.assertLessEqual(listing.visualItemRect(listing.item(0)).width(), listing.viewport().width())
        self.assertEqual(listing.visualItemRect(listing.item(0)).height(), preview_height)
        self.click_date(self.day)
        self.assertEqual(listing.count(), 1)
        self.assertEqual(listing.item(0).text(), "발표\n" + body)
        self.assertGreater(listing.visualItemRect(listing.item(0)).height(), preview_height * 4)
        QTest.mouseClick(self.window.calendar_page, Qt.LeftButton, pos=QPoint(3, 3))
        self.assertEqual(listing.count(), 2)
        self.click_date(QDate(2026,12,20))
        self.assertEqual(listing.count(), 0)
        QTest.mouseClick(listing.viewport(), Qt.LeftButton, pos=QPoint(10, 10))
        self.assertEqual(listing.count(), 2)

    def test_month_edit_uses_row_date_and_keeps_month(self):
        self.window.store.save_event("마감", "본문", "2026-12-31")
        self.agenda.show_month()
        self.agenda.list.setCurrentRow(0)
        dates = []
        def edit(dialog):
            dates.append(dialog.day.text())
            dialog.day.setText("2027-01-05")
        self.submit(self.agenda.edit, edit)
        self.assertEqual(dates, ["2026-12-31"])
        self.assertFalse(self.agenda.day_detail)
        self.assertEqual(self.agenda.list.currentItem().text(), "2027-01-05    마감    본문")

    def test_selected_month_day_defaults_and_validation(self):
        for text in ("12월 15일 기말고사", "기말고사 12/15", "12.15\n기말고사"):
            self.assertEqual(selection_defaults(text, 2026), ("기말고사", QDate(2026, 12, 15)))
        self.assertEqual(selection_defaults("2/29", 2024), ("", QDate(2024, 2, 29)))
        self.assertEqual(selection_defaults("오전 3.4 회의 4/5", 2026), ("오전 회의 4/5", QDate(2026, 3, 4)))
        for text in ("2월 29일", "13/31 회의", "1.234", "2025/12/15", "4월 31일"):
            self.assertEqual(selection_defaults(text, 2026), (text, QDate()))

    def test_auto_date_dialog_preserves_source_and_allows_override(self):
        store = self.window.store
        text = "12월 15일 기말고사\n제출"
        key, _ = store.save(None, None, "시험", text)
        year = QDate.currentDate().year()
        dialog = EventDialog(store, self.day, None, self.window, source_note_id=key,
                             selection=text, source_start=0)
        self.assertEqual(dialog.day.text(), f"{year}/12/15")
        self.assertEqual(dialog.title.text(), "기말고사")
        dialog.save()
        row, = store.events_on(f"{year}-12-15")
        self.assertEqual((row["description"], row["source_text"]), (text, text))
        dialog = EventDialog(store, self.day, None, self.window, source_note_id=key, selection="1/2")
        self.assertEqual(dialog.title.text(), "")
        dialog.title.setText("수정")
        dialog.day.setText("2031/02/03")
        dialog.save()
        self.assertEqual(store.events_on("2031-02-03")[0]["title"], "수정")

    def test_selection_context_menu_cancel_save_and_unlink(self):
        self.window.notes_button.click()
        self.window.open_editor(None)
        body = self.window.body_input
        body.setFocus()
        selection = "\n  발표 준비  \n 장소 확인\n"
        content = "앞" + selection + "뒤"
        body.setPlainText(content)
        self.app.processEvents()
        def point(position):
            cursor = body.textCursor()
            cursor.setPosition(position)
            return body.cursorRect(cursor).center()
        viewport = body.viewport()
        QTest.mousePress(viewport, Qt.LeftButton, pos=point(1))
        QTest.mouseMove(viewport, point(len(content)-1))
        QTest.mouseRelease(viewport, Qt.LeftButton, pos=point(len(content)-1))
        self.assertEqual(body.textCursor().selectedText().replace("\u2029", "\n"), selection)

        def open_menu(where, dialog_action=None):
            seen = []
            def choose():
                menu = self.app.activePopupWidget()
                action = menu.actions()[-1]
                seen.extend((action.text(), action.isEnabled()))
                if action.isEnabled() and dialog_action:
                    menu.setActiveAction(action)
                    QTimer.singleShot(0, dialog_action)
                    QTest.keyClick(menu, Qt.Key_Return)
                else:
                    menu.close()
            QTimer.singleShot(0, choose)
            event = QContextMenuEvent(QContextMenuEvent.Mouse, where, viewport.mapToGlobal(where))
            QApplication.sendEvent(viewport, event)
            return seen

        self.assertEqual(open_menu(point(0)), ["캘린더 일정에 추가", False])
        seen = []
        def cancel():
            dialog = self.app.activeModalWidget()
            seen.extend((dialog.title.text(), dialog.description.toPlainText(), dialog.day.text()))
            dialog.reject()
        self.assertEqual(open_menu(point(4), cancel), ["캘린더 일정에 추가", True])
        self.assertEqual(seen, ["발표 준비", selection, ""])
        self.assertEqual(self.window.store.event_days(), set())
        self.assertIs(self.window.pages.currentWidget(), self.window.editor)

        def save():
            dialog = self.app.activeModalWidget()
            dialog.day.setText("2028-02-29")
            dialog.save()
        open_menu(point(4), save)
        self.assertIs(self.window.pages.currentWidget(), self.window.editor)
        self.assertEqual(body.toPlainText(), content)
        event, = self.window.store.events_on("2028-02-29")
        self.assertEqual(event["description"], selection)
        self.assertEqual(event["source_note_id"], self.window.note_id)
        with patch.object(QMessageBox, "question", return_value=QMessageBox.Yes):
            self.window.delete_note()
        restored, = self.window.store.events_on("2028-02-29")
        self.assertIsNone(restored["source_note_id"])
        self.assertEqual(restored["title"], "발표 준비")
        self.assertTrue(bool(self.calendar.marks(QDate(2028, 2, 29))))

    def test_two_and_three_underlines_share_one_row_in_creation_order(self):
        for count in (2, 3):
            for width, height in ((48, 24), (110, 32)):
                with self.subTest(count=count, width=width):
                    self.check_horizontal_marks(count, width, height)

    def check_horizontal_marks(self, count, width, height):
        colors = ["#d12649", "#1677bb", "#47a235"][:count]
        self.calendar.colors = {"2026-12-16": colors}
        image = QImage(width, height, QImage.Format_RGB32)
        image.fill(Qt.white)
        painter = QPainter(image)
        self.calendar.paintCell(painter, QRect(0, 0, width, height), self.day)
        painter.end()
        rows = [[image.pixelColor(x, y).name() for x in range(width)] for y in range(height)]
        bands = [[y for y, line in enumerate(rows) if color in line] for color in colors]
        self.assertTrue(bands[0])
        for band in bands[1:]:
            self.assertEqual(band, bands[0])
        line = rows[bands[0][0]]
        positions = [line.index(color) for color in colors]
        self.assertEqual(positions, sorted(positions))
        for left, right in zip(positions, positions[1:]):
            self.assertLess(right - left, 18)

    def test_underline_stays_until_last_event_removed(self):
        store = self.window.store
        for name in ("하나", "둘"):
            store.save_event(name, "", "2026-12-16")
        for remaining in (True, False):
            store.delete_event(store.events_on("2026-12-16")[0])
            self.agenda.refresh()
            self.assertEqual(bool(self.calendar.marks(self.day)), remaining)

    def test_version_two_migration_preserves_old_event(self):
        db = self.window.store.db
        with db:
            db.execute("DROP TABLE events")
            db.execute("""CREATE TABLE events(id INTEGER PRIMARY KEY AUTOINCREMENT,
                title TEXT NOT NULL, description TEXT NOT NULL, event_date TEXT NOT NULL,
                start_time TEXT NOT NULL, source_note_id INTEGER REFERENCES notes(id) ON DELETE SET NULL,
                revision INTEGER NOT NULL DEFAULT 1)""")
            db.execute("CREATE INDEX events_by_day ON events(event_date,start_time)")
            db.execute("INSERT INTO events VALUES(42,'이전 일정','원문','2026-12-16','15:30',1,4)")
            db.execute("CREATE TABLE categories(id INTEGER PRIMARY KEY)")
            db.execute("ALTER TABLE notes ADD COLUMN category_id INTEGER REFERENCES categories(id)")
            db.execute("PRAGMA user_version=2")
        upgraded = Store(self.path)
        self.addCleanup(upgraded.db.close)
        row, = upgraded.events_on("2026-12-16")
        self.assertEqual((row["id"], row["title"], row["description"], row["source_note_id"],
                          row["revision"], row["legacy_start_time"]), (42,"이전 일정","원문",1,4,"15:30"))
        self.assertEqual((row["color"], row["completed"]), ("#17675c", 0))
        upgraded.save_event("새 일정", "", "2026-12-16")

    def test_version_one_upgrade_preserves_notes(self):
        store = self.window.store
        note_id, _ = store.save(None, None, "기존 메모", "이전 본문")
        with store.db:
            store.db.execute("DROP TABLE events")
            store.db.execute("CREATE TABLE categories(id INTEGER PRIMARY KEY)")
            store.db.execute("ALTER TABLE notes ADD COLUMN category_id INTEGER REFERENCES categories(id)")
            store.db.execute("PRAGMA user_version=1")
        upgraded = Store(self.path)
        self.addCleanup(upgraded.db.close)
        self.assertEqual(upgraded.notes()[0]["id"], note_id)
        self.assertEqual(upgraded.notes()[0]["body"], "이전 본문")
        self.assertEqual(upgraded.events_on("2026-12-16"), [])
        self.assertEqual(upgraded.db.execute("PRAGMA user_version").fetchone()[0], 5)

    def test_stale_edits_cannot_overwrite_event(self):
        store = self.window.store
        store.save_event("이전", "", "2026-12-16")
        original, = store.events_on("2026-12-16")
        store.save_event("최신", "", "2026-12-17", original)
        with self.assertRaises(sqlite3.DatabaseError):
            store.delete_event(original)
        with self.assertRaises(sqlite3.DatabaseError):
            store.save_event("충돌", "", "2026-12-16", original)
