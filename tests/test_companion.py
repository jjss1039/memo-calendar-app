"""종속 패널의 배치·생명주기와 양방향 메모 연결을 검사한다."""

import sqlite3
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from PySide6.QtCore import QCoreApplication, QDate, QEvent, QPointF, Qt, QTimer
from PySide6.QtGui import QContextMenuEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QMessageBox, QWidget

from note_calendar.storage import Store
from note_calendar.window import MainWindow


class CompanionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = Path(directory.name) / "twin.db"
        self.left = MainWindow(self.path)
        self.left.show()
        self.app.processEvents()
        self.addCleanup(self.close_windows)

    def close_windows(self):
        if self.left.isVisible():
            self.left.close()
        self.left.deleteLater()
        QCoreApplication.sendPostedEvents(None, QEvent.DeferredDelete)

    def pair(self):
        QTest.mouseClick(self.left.companion_button, Qt.LeftButton)
        self.app.processEvents()
        right = self.left.companion
        self.assertIsNotNone(right)
        self.assertIs(right.companion, self.left)
        self.assertFalse(right.isWindow())
        self.assertTrue(right.isVisible())
        self.assertIs(right.window(), self.left)
        self.assertIs(right.store, self.left.store)
        self.assertIsNone(right.companion_button)
        for name in ("TopBar", "navNotes", "navCalendar", "navTrash", "Brand", "openCompanion"):
            self.assertIsNone(right.findChild(QWidget, name))
        self.assertTrue(right.close_button.isVisible())
        return right

    def click_menu(self, listing, caption):
        self.app.processEvents()
        seen = []

        def choose():
            menu = self.app.activePopupWidget()
            for action in menu.actions():
                seen.append(action.text())
                if action.text() == caption:
                    menu.setActiveAction(action)
                    QTest.keyClick(menu, Qt.Key_Return)
                    return
            menu.close()

        QTimer.singleShot(0, choose)
        viewport = listing.viewport()
        point = listing.visualItemRect(listing.item(0)).center()
        QApplication.sendEvent(viewport, QContextMenuEvent(
            QContextMenuEvent.Mouse, point, viewport.mapToGlobal(point)))
        self.assertIn(caption, seen)

    def test_notes_to_calendar_resize_toggle_and_reopen(self):
        w = self.left
        w.create_note()
        w.body_input.setPlainText("열기 직전")
        right = self.pair()
        self.assertEqual(right.store.note(w.note_id)["body"], "열기 직전")
        self.assertIs(w.pages.currentWidget(), w.editor)
        self.assertIs(right.pages.currentWidget(), right.calendar_page)
        self.assertGreater(right.x(), w.root.width())
        w.resize(1100, 660)
        self.app.processEvents()
        w.splitter.setSizes([560, 533])
        self.app.processEvents()
        self.assertEqual(right.width(), 533)
        self.assertEqual(w.width(), 1100)
        w.move(20, 20)
        self.app.processEvents()
        self.assertIs(w.pages.currentWidget(), w.editor)
        self.assertEqual(right.width(), 533)
        self.assertEqual(right.mapToGlobal(right.rect().topLeft()), w.mapToGlobal(right.pos()))
        w.hide()
        self.assertFalse(right.isVisible())
        w.show()
        self.assertTrue(right.isVisible())
        w.companion_button.click()
        self.assertIsNone(w.companion)
        self.assertTrue(w.isVisible())
        self.assertEqual(w.width(), 880)
        self.assertIsNot(self.pair(), right)

    def test_auxiliary_close_and_side_buttons_keep_main_editor(self):
        w = self.left
        w.create_note()
        w.body_input.setPlainText("메모 편집 유지")
        right = self.pair()
        for side in (Qt.BackButton, Qt.ForwardButton):
            QTest.mouseClick(right.calendar_title, side)
            self.assertIs(right.pages.currentWidget(), right.calendar_page)
            self.assertIs(w.pages.currentWidget(), w.editor)
        QTest.mouseClick(right.close_button, Qt.LeftButton)
        self.app.processEvents()
        self.assertIsNone(w.companion)
        self.assertEqual(w.body_input.toPlainText(), "메모 편집 유지")
        self.assertTrue(w.body_input.isVisible())

    def test_calendar_to_notes_pending_ink_and_close_left_first(self):
        w = self.left
        w.show_calendar()
        right = self.pair()
        self.assertIs(right.pages.currentWidget(), right.library)
        self.assertIs(w.pages.currentWidget(), w.calendar_page)
        right.create_note()
        right.title_input.setText("남은 창")
        right.tools.pen_mode.click()
        right.body_input.ink.begin(QPointF(15, 20))
        right.body_input.ink.extend(QPointF(65, 20))
        self.assertTrue(w.close())
        self.assertIsNone(w.companion)
        self.assertFalse(right.isVisible())
        store = Store(self.path)
        self.addCleanup(store.db.close)
        self.assertTrue(next(row for row in store.notes() if row["title"] == "남은 창")["ink"])

    def test_failed_save_keeps_both_panes_open(self):
        w = self.left
        right = self.pair()
        right.create_note()
        right.body_input.setPlainText("대기 중")
        with patch.object(right, "save_editor", return_value=False), patch.object(
                QMessageBox, "question", return_value=QMessageBox.No):
            self.assertFalse(w.close())
            right.close_button.click()
            self.assertTrue(right.isVisible())
        right.close_button.click()
        self.assertIsNone(w.companion)
        self.assertEqual(w.store.notes()[0]["body"], "대기 중")

    def test_linked_event_refreshes_other_month_and_returns_to_live_note(self):
        w = self.left
        w.create_note()
        w.body_input.setPlainText("보고서 작성")
        right = self.pair()
        agenda = right.agenda
        agenda.show_day()

        def submit():
            dialog = self.app.activeModalWidget()
            dialog.day.setText("2032-03-02")
            dialog.save()

        QTimer.singleShot(0, submit)
        w.schedule_selection("보고서 작성")
        self.assertIs(w.pages.currentWidget(), w.editor)
        self.assertTrue(agenda.day_detail)
        self.assertEqual(agenda.calendar.selectedDate(), QDate(2032, 3, 2))
        self.assertEqual(agenda.list.currentItem().data(Qt.UserRole)["source_note_id"], w.note_id)
        w.body_input.insertPlainText("보존 ")
        self.click_menu(agenda.list, "메모장으로 이동")
        self.assertEqual(w.body_input.toPlainText(), "보존 보고서 작성")
        self.assertTrue(w.body_input.document().isUndoAvailable())
        self.assertIs(right.pages.currentWidget(), right.calendar_page)
        with patch.object(QMessageBox, "question", return_value=QMessageBox.Yes):
            w.delete_note()
        self.assertIsNone(agenda.list.item(0).data(Qt.UserRole)["source_note_id"])
        w.show_trash()
        w.trash_page.listing.selectAll()
        w.trash_page.restore_button.click()
        self.assertIsNotNone(agenda.list.item(0).data(Qt.UserRole)["source_note_id"])
        self.click_menu(agenda.list, "메모장으로 이동")
        self.assertEqual(w.body_input.toPlainText(), "보존 보고서 작성")

    def test_source_switch_saves_draft_to_its_folder_and_handles_failure(self):
        w = self.left
        folder = w.store.name_folder("원본 위치")
        draft_folder = w.store.name_folder("작성 위치")
        key, _ = w.store.save(None, None, "원본", "내용", folder_id=folder)
        event = w.store.save_event("연결", "", "2026-12-13", source_note_id=key)
        w.show_calendar()
        right = self.pair()
        right.go_folder(draft_folder)
        right.create_note()
        right.body_input.setPlainText("미저장 내용")
        lock = sqlite3.connect(self.path)
        try:
            lock.execute("BEGIN IMMEDIATE")
            w.open_event_source(event)
            self.assertTrue(right.dirty)
            self.assertEqual(right.body_input.toPlainText(), "미저장 내용")
            self.assertEqual(right.folder_id, draft_folder)
        finally:
            lock.close()
        w.open_event_source(event)
        self.assertEqual(right.note_id, key)
        self.assertEqual(right.folder_id, folder)
        self.assertEqual(w.store.notes(draft_folder)[0]["body"], "미저장 내용")
        self.assertIs(w.pages.currentWidget(), w.calendar_page)

    def test_two_calendars_keep_filters_and_same_note_has_one_editor(self):
        w = self.left
        w.store.save_event("항목", "", "2026-12-16")
        right = self.pair()
        w.show_calendar()
        for win in (w, right):
            win.agenda.calendar.setSelectedDate(QDate(2026, 12, 16))
        right.agenda.show_day()
        self.click_menu(w.agenda.list, "완료 표시")
        self.assertTrue(right.agenda.list.item(0).data(Qt.UserRole)["completed"])
        self.assertTrue(right.agenda.day_detail)
        with patch.object(QMessageBox, "question", return_value=QMessageBox.Yes):
            self.click_menu(right.agenda.list, "삭제")
        self.assertEqual(w.agenda.list.count(), 0)
        w.show_library()
        right.show_library()
        right.note_list.setCurrentRow(0)
        selected_id = right.note_list.currentItem().data(Qt.UserRole)["id"]
        w.create_note()
        w.title_input.setText("같은 메모")
        w.flush_editor()
        self.assertEqual(right.note_list.currentItem().data(Qt.UserRole)["id"], selected_id)
        note = next(n for n in right.drafts if n["id"] == w.note_id)
        self.assertFalse(right.open_editor(note))
        self.assertIs(right.pages.currentWidget(), right.library)
        self.assertIs(w.pages.currentWidget(), w.editor)
