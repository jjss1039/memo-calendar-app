"""Desktop navigation, note persistence tests."""

import sqlite3
import unittest
from unittest.mock import patch
from pathlib import Path
from tempfile import TemporaryDirectory

from PySide6.QtCore import QPoint, Qt
from PySide6.QtGui import QInputMethodEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import (
    QAbstractButton,
    QApplication,
    QCalendarWidget,
    QLabel, QMessageBox,
    QLineEdit,
    QListWidget,
    QTextEdit,
)

from note_calendar.window import MainWindow


class NavigationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.db_path = Path(directory.name) / "test.db"
        self.window = MainWindow(self.db_path)
        self.window.show()
        self.app.processEvents()
        self.addCleanup(self.close_window)
        self.notes = self.widget(QListWidget, "noteList")
        self.title = self.widget(QLineEdit, "editorTitle")
        self.body = self.widget(QTextEdit, "editorBody")
        self.calendar = self.widget(QCalendarWidget, "monthCalendar")

    def close_window(self):
        self.window.close()
        self.window.deleteLater()
        self.app.processEvents()

    def widget(self, widget_type, name):
        widget = self.window.findChild(widget_type, name)
        self.assertIsNotNone(widget, name)
        return widget

    def click_button(self, name):
        button = self.widget(QAbstractButton, name)
        self.assertTrue(button.isVisible() and button.isEnabled(), name)
        QTest.mouseClick(button, Qt.MouseButton.LeftButton)
        self.app.processEvents()

    def open_card(self, item):
        self.notes.scrollToItem(item)
        self.app.processEvents()
        bounds = self.notes.visualItemRect(item)
        self.assertTrue(bounds.isValid())
        viewport = self.notes.viewport()
        point = bounds.center()
        target = viewport.childAt(point) or viewport
        QTest.mouseClick(target, Qt.LeftButton, pos=target.mapFrom(viewport, point))
        self.assertIs(self.window.pages.currentWidget(), self.window.library)
        self.assertIs(self.notes.currentItem(), item)
        QTest.mouseDClick(target, Qt.LeftButton, pos=target.mapFrom(viewport, point))
        self.app.processEvents()

    def assert_page(self, visible_widget):
        visible_group = (self.title, self.body) if visible_widget is self.title else (visible_widget,)
        for widget in (self.notes, self.title, self.body, self.calendar):
            self.assertEqual(widget.isVisible(), widget in visible_group, widget.objectName())

    def commit_text(self, widget, text):
        # QtTest.keyClicks sends Latin keys. Send a committed Unicode string
        # through Qt's input-method path without touching the user's clipboard.
        widget.setFocus()
        event = QInputMethodEvent()
        event.setCommitString(text)
        QApplication.sendEvent(widget, event)

    def card_text(self, item):
        labels = [item.text()]
        card = self.notes.itemWidget(item)
        if card is not None:
            labels.extend(label.text() for label in card.findChildren(QLabel))
        return "\n".join(labels)

    def test_editor_find_replace_and_position(self):
        w = self.window
        self.click_button("newNote")
        self.body.set_note("요약\n🙂자료\n자료", [(0, 1, True)])
        self.body.setFocus()
        QTest.keyClick(self.body, Qt.Key_F, Qt.ControlModifier)
        self.assertTrue(w.tools.query.hasFocus())
        w.tools.query.setText("자료")
        QTest.keyClick(w.tools.query, Qt.Key_Return)
        self.assertEqual(self.body.textCursor().selectedText(), "자료")
        self.assertFalse(self.body.regions[0].closed)
        self.assertEqual(w.position_label.text(), "2줄   4열    ·    총 9자    ·    100%")
        QTest.keyClick(w.tools.query, Qt.Key_H, Qt.ControlModifier)
        self.assertTrue(w.tools.replace_row.isVisible())
        w.tools.replacement.setText("문서")
        w.tools.replace_one()
        self.assertEqual(self.body.toPlainText(), "요약\n🙂문서\n자료")
        w.tools.query.setText("문서")
        w.tools.replacement.setText("문서문서")
        w.tools.replace_all()
        self.assertEqual(self.body.toPlainText(), "요약\n🙂문서문서\n자료")
        self.body.undo()
        self.assertEqual(self.body.toPlainText(), "요약\n🙂문서\n자료")
        self.body.selectAll()
        QTest.mouseClick(w.editor, Qt.LeftButton, pos=QPoint(2, 2))
        self.assertFalse(self.body.textCursor().hasSelection())
        self.click_button("backToNotes")
        self.assertFalse(w.position_label.isVisible())
        self.assertEqual(w.store.note(w.note_id)["body"], "요약\n🙂문서\n자료")
        self.notes.selectAll()
        QTest.mouseClick(self.notes.viewport(), Qt.LeftButton, pos=QPoint(2, 2))
        self.assertFalse(self.notes.selectedItems())
        self.assertIsNone(self.notes.currentItem())

    def test_starts_in_notes_and_shortcuts_switch_pages(self):
        self.assert_page(self.notes)
        self.assertGreater(self.notes.count(), 0)
        self.click_button("navCalendar")
        self.assert_page(self.calendar)
        self.click_button("navNotes")
        self.assert_page(self.notes)

    def test_history_waits_for_autosave_and_skips_deleted_note(self):
        w = self.window
        self.open_card(self.notes.item(0))
        original_id = w.note_id
        self.commit_text(self.title, "저장")
        old_index = w.history_index
        lock = sqlite3.connect(self.db_path)
        try:
            lock.execute("BEGIN IMMEDIATE")
            QTest.mouseClick(self.body.viewport(), Qt.BackButton)
            self.assertEqual(w.history_index, old_index)
            self.assert_page(self.title)
            self.assertTrue(w.dirty)
        finally:
            lock.close()
        QTest.mouseClick(self.body.viewport(), Qt.BackButton)
        self.assert_page(self.notes)
        QTest.mouseClick(self.notes.viewport(), Qt.ForwardButton)
        self.assertEqual(w.note_id, original_id)
        self.click_button("navCalendar")
        w.store.delete(original_id, w.revision)
        QTest.mouseClick(self.calendar, Qt.BackButton)
        self.assert_page(self.notes)

    def test_open_existing_card_then_return_to_list(self):
        self.open_card(self.notes.item(0))
        self.assert_page(self.title)
        self.assertTrue(self.title.text().strip() or self.body.toPlainText().strip())
        self.click_button("backToNotes")
        self.assert_page(self.notes)

    def test_portrait_cards_wrap_to_window_width(self):
        w = self.window
        for index in range(5):
            w.store.save(None, None, f"메모 {index}", "첫 줄\n둘째 줄")
        w.show_library()
        def rectangles(width):
            w.resize(width, 660)
            self.app.processEvents()
            self.notes.doItemsLayout()
            return [self.notes.visualItemRect(self.notes.item(i)) for i in range(self.notes.count())]
        wide = rectangles(1000)
        narrow = rectangles(500)
        for grid in (wide, narrow):
            self.assertTrue(all(0 < r.width() < r.height() for r in grid))
            self.assertTrue(any(r.top() > grid[0].top() for r in grid))
        columns = lambda grid: sum(r.top() == grid[0].top() for r in grid)
        self.assertGreater(columns(wide), columns(narrow))
        self.assertGreaterEqual(columns(narrow), 1)
        preview = self.notes.itemWidget(self.notes.item(0)).findChild(QLabel, "CardPreview")
        self.assertGreater(preview.height(), preview.width())
        self.assertEqual(preview.text(), "첫 줄\n둘째 줄")

    def test_empty_new_draft_does_not_add_a_card(self):
        count = self.notes.count()
        self.click_button("newNote")
        self.click_button("navNotes")
        self.assertEqual(self.notes.count(), count)

    def test_edit_existing_note_with_keyboard_keeps_other_note(self):
        count = self.notes.count()
        other = self.card_text(self.notes.item(1))
        self.notes.setCurrentRow(0)
        self.notes.setFocus()
        QTest.keyClick(self.notes, Qt.Key.Key_Return)
        self.assert_page(self.title)
        self.title.selectAll()
        self.commit_text(self.title, "수정한 제목")
        self.click_button("backToNotes")
        self.assertEqual(self.notes.count(), count)
        self.assertIn("수정한 제목", self.card_text(self.notes.item(0)))
        self.assertEqual(other, self.card_text(self.notes.item(1)))

    def test_draft_survives_calendar_visit_and_updates_card(self):
        initial_count = self.notes.count()
        self.click_button("newNote")
        self.assert_page(self.title)
        self.assertEqual(self.title.text(), "")
        self.assertEqual(self.body.toPlainText(), "")
        self.commit_text(self.title, "시연 메모")
        self.commit_text(self.body, "일정 후보")
        QTest.keyClick(self.body, Qt.Key.Key_Return)
        self.commit_text(self.body, "두 번째 줄")

        self.click_button("navCalendar")
        self.assert_page(self.calendar)
        self.click_button("navNotes")
        self.assert_page(self.notes)
        self.assertEqual(self.notes.count(), initial_count + 1)
        matches = []
        for row in range(self.notes.count()):
            item = self.notes.item(row)
            if "시연 메모" in self.card_text(item):
                matches.append(item)
        self.assertEqual(len(matches), 1)
        self.assertIn("일정 후보", self.card_text(matches[0]))
        self.open_card(matches[0])
        self.assert_page(self.title)
        self.assertEqual(self.title.text(), "시연 메모")
        self.assertEqual(self.body.toPlainText(), "일정 후보\n두 번째 줄")

    def saved_rows(self, sql, args=()):
        db = sqlite3.connect(self.db_path)
        try:
            return db.execute(sql, args).fetchall()
        finally:
            db.close()

    def test_idle_autosave_then_immediate_navigation(self):
        self.click_button("newNote")
        self.commit_text(self.title, "자동 저장")
        QTest.qWait(self.window.autosave.interval() + 200)
        query = "SELECT id, body, created_at, updated_at FROM notes WHERE title=?"
        first, = self.saved_rows(query, ("자동 저장",))
        self.commit_text(self.body, "마지막 한글")
        self.click_button("navCalendar")
        second, = self.saved_rows(query, ("자동 저장",))
        self.assertEqual(second[:3], (first[0], "마지막 한글", first[2]))
        self.assertGreater(second[3], first[3])

    def test_cancel_then_confirm_delete_with_pending_edit(self):
        self.open_card(self.notes.item(0))
        note_id = self.window.note_id
        self.commit_text(self.body, "삭제 전 수정")
        with patch("note_calendar.window.QMessageBox.question", return_value=QMessageBox.No):
            self.click_button("deleteNote")
        self.assert_page(self.title)
        with patch("note_calendar.window.QMessageBox.question", return_value=QMessageBox.Yes):
            self.click_button("deleteNote")
        self.assert_page(self.notes)
        QTest.qWait(self.window.autosave.interval() + 100)
        self.assertEqual(self.saved_rows("SELECT id FROM notes WHERE id=?", (note_id,)), [])
        self.assertEqual(self.notes.count(), 1)

    def test_locked_database_preserves_editor_until_retry(self):
        self.click_button("newNote")
        self.commit_text(self.title, "재시도")
        lock = sqlite3.connect(self.db_path)
        try:
            lock.execute("BEGIN IMMEDIATE")
            self.click_button("navCalendar")
            self.assert_page(self.title)
            self.assertEqual(self.title.text(), "재시도")
            self.assertIn("저장 실패", self.window.status.text())
        finally:
            lock.close()
        self.click_button("navCalendar")
        self.assert_page(self.calendar)
        self.assertEqual(self.saved_rows("SELECT count(*) FROM notes WHERE title='재시도'"), [(1,)])


if __name__ == "__main__":
    unittest.main()
