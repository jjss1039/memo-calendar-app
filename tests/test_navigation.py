"""Button, card and draft interactions for the first-stage desktop UI."""

import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from PySide6.QtCore import Qt
from PySide6.QtGui import QInputMethodEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import (
    QAbstractButton,
    QApplication,
    QCalendarWidget,
    QLabel,
    QLineEdit,
    QListWidget,
    QPlainTextEdit,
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
        self.body = self.widget(QPlainTextEdit, "editorBody")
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
        QTest.mouseClick(target, Qt.MouseButton.LeftButton, pos=target.mapFrom(viewport, point))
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

    def test_starts_in_notes_and_shortcuts_switch_pages(self):
        self.assert_page(self.notes)
        self.assertGreater(self.notes.count(), 0)
        self.click_button("navCalendar")
        self.assert_page(self.calendar)
        self.click_button("navNotes")
        self.assert_page(self.notes)

    def test_open_existing_card_then_return_to_list(self):
        self.open_card(self.notes.item(0))
        self.assert_page(self.title)
        self.assertTrue(self.title.text().strip() or self.body.toPlainText().strip())
        self.click_button("backToNotes")
        self.assert_page(self.notes)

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


if __name__ == "__main__":
    unittest.main()
