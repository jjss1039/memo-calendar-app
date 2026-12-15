"""위치 연결은 메모 본문이나 일정의 표시 문구를 바꾸지 않는다."""

from contextlib import closing
import sqlite3
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from PySide6.QtCore import QDate, QEvent, QPoint, QTimer, Qt
from PySide6.QtGui import QContextMenuEvent, QMouseEvent, QTextCursor
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QMessageBox, QTableView

from note_calendar.window import MainWindow


class EventLinksTests(unittest.TestCase):
    day = "2026-12-16"

    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.tmp = TemporaryDirectory()
        self.path = Path(self.tmp.name) / "markers.db"
        self.start()

    def start(self):
        self.w = MainWindow(self.path)
        self.w.show()
        self.body = self.w.body_input
        self.app.processEvents()

    def tearDown(self):
        self.w.close()
        self.tmp.cleanup()

    def register(self, text, start):
        cursor = self.body.textCursor()
        cursor.setPosition(start)
        cursor.setPosition(start + len(text.encode("utf-16-le")) // 2, QTextCursor.KeepAnchor)
        self.body.setTextCursor(cursor)

        def submit():
            dialog = self.app.activeModalWidget()
            dialog.day.setText(self.day)
            dialog.description.setPlainText("별도로 편집한 설명")
            dialog.save()

        QTimer.singleShot(0, submit)
        self.w.schedule_selection(text)
        return self.w.store.events_on(self.day)[-1]["id"]

    def menu(self, body, where, choose=False):
        self.app.processEvents()
        if isinstance(where, int):
            cursor = body.textCursor()
            cursor.setPosition(where)
            where = body.cursorRect(cursor).center()
        labels = []

        def inspect():
            menu = self.app.activePopupWidget()
            for action in menu.actions():
                labels.append(action.text())
                if choose and action.text() == "일정으로 이동":
                    menu.setActiveAction(action)
                    QTest.keyClick(menu, Qt.Key_Return)
                    return
            menu.close()

        QTimer.singleShot(0, inspect)
        viewport = body.viewport()
        QApplication.sendEvent(viewport, QContextMenuEvent(
            QContextMenuEvent.Mouse, where, viewport.mapToGlobal(where)))
        self.app.processEvents()
        return labels

    def test_jump_from_text_uses_new_date_and_exact_event_in_single_pane(self):
        w, b = self.w, self.body
        w.create_note()
        b.setPlainText("회의 준비\n회의 준비")
        key = self.register("회의 준비", 6)
        self.assertIn("캘린더 일정에 추가", self.menu(b, 1))
        self.assertNotIn("일정으로 이동", self.menu(b, 1))
        w.store.save_event("회의", "", "2031-01-02")
        row, = w.store.events_on(self.day)
        w.store.save_event("회의", "변경", "2031-01-02", row)
        b.moveCursor(QTextCursor.Start)
        b.insertPlainText("앞 ")
        labels = self.menu(b, 9, choose=True)
        self.assertIn("일정으로 이동", labels)
        self.assertNotIn("캘린더 일정에 추가", labels)
        self.assertIs(w.pages.currentWidget(), w.calendar_page)
        self.assertEqual(w.agenda.calendar.selectedDate(), QDate(2031, 1, 2))
        self.assertTrue(w.agenda.day_detail)
        self.assertEqual(w.agenda.list.currentItem().data(Qt.UserRole)["id"], key)
        self.assertTrue(w.store.note(w.note_id)["body"].startswith("앞 "))
        w.visit_history(-1)
        self.assertIs(w.pages.currentWidget(), w.editor)

    def test_marker_and_selected_text_jump_in_both_split_directions(self):
        w, b = self.w, self.body
        w.create_note()
        b.setPlainText("발표 준비\n자료 확인")
        key = self.register(b.toPlainText(), 0)
        w.open_companion()
        right = w.companion
        b.selectAll()
        self.assertIn("일정으로 이동", self.menu(b, 7, choose=True))
        self.assertIs(w.pages.currentWidget(), w.editor)
        self.assertTrue(b.textCursor().hasSelection())
        self.assertIs(right.pages.currentWidget(), right.calendar_page)
        self.assertEqual(right.agenda.list.currentItem().data(Qt.UserRole)["id"], key)
        grid = right.agenda.calendar.findChild(QTableView)
        grid.clearSelection()
        b.moveCursor(QTextCursor.Start)
        b.insertPlainText("새 문장 ")
        self.menu(b, next(b.links.markers())[1].center(), choose=True)
        self.assertTrue(grid.selectedIndexes())
        self.assertTrue(b.document().isUndoAvailable())
        self.assertTrue(b.toPlainText().startswith("새 문장 "))
        w.companion_button.click()
        w.show_calendar()
        w.open_companion()
        w.open_event_source(key)
        right = w.companion
        self.menu(right.body_input, 5, choose=True)
        self.assertIs(right.pages.currentWidget(), right.editor)
        self.assertEqual(w.agenda.list.currentItem().data(Qt.UserRole)["id"], key)

    def test_existing_multiple_events_on_one_phrase_offer_each_date(self):
        w, b = self.w, self.body
        w.create_note()
        b.setPlainText("발표")
        self.register("발표", 0)
        w.store.save_event("발표 연습", "", "2026-12-14", source_note_id=w.note_id, source_text="발표")
        w.refresh_links()
        labels = []

        def inspect():
            menu = self.app.activePopupWidget()
            action = menu.actions()[-1]
            labels.append(action.text())
            if action.menu():
                labels.extend(item.text() for item in action.menu().actions())
            menu.close()

        QTimer.singleShot(0, inspect)
        where = b.cursorRect(b.document().find("발표")).center() - QPoint(5, 0)
        QApplication.sendEvent(b.viewport(), QContextMenuEvent(
            QContextMenuEvent.Mouse, where, b.viewport().mapToGlobal(where)))
        self.assertEqual(labels, ["일정으로 이동", "2026-12-16    발표", "2026-12-14    발표 연습"])

    def test_stale_event_and_save_failure_do_not_lose_edit(self):
        w, b = self.w, self.body
        w.create_note()
        b.setPlainText("발표")
        key = self.register("발표", 0)
        b.insertPlainText(" 준비")
        with patch.object(w, "save_editor", return_value=False):
            w.open_linked_event(key)
        self.assertIs(w.pages.currentWidget(), w.editor)
        w.store.delete_event(w.store.events_on(self.day)[0])
        w.open_linked_event(key)
        self.assertIs(w.pages.currentWidget(), w.editor)
        self.assertEqual(b.toPlainText(), "발표 준비")
        self.assertEqual(b.links.dump(), [])
        self.assertIn("캘린더 일정에 추가", self.menu(b, 1))

    def highlighted(self):
        return [entry.cursor.selection().toPlainText() for entry in self.body.extraSelections()]

    def test_identical_multiline_text_after_emoji_edit_and_restart(self):
        w, b = self.w, self.body
        w.create_note()
        text = "자료 📚 확인\n다음 줄"
        before = text + "\n" + "기록\n" * 100 + "🌿 "
        b.setPlainText(before + text + "\n끝")
        key = self.register(text, len(before.encode("utf-16-le")) // 2)
        b.moveCursor(QTextCursor.Start)
        b.insertPlainText("수정 😀\n")
        row, = w.store.events_on(self.day)
        self.assertEqual(row["description"], "별도로 편집한 설명")
        w.store.save_event("바꾼 제목", "변경", self.day, row)
        w.close()
        self.start()
        self.w.show_calendar()
        self.w.open_event_source(key)
        self.app.processEvents()
        self.assertEqual(self.highlighted(), [text])
        self.assertFalse(self.body.textCursor().hasSelection())
        self.assertEqual(self.body.textCursor().blockNumber(), 103)
        self.assertGreater(self.body.verticalScrollBar().value(), 0)
        self.assertTrue(self.body.viewport().rect().contains(self.body.cursorRect().center()))
        self.assertFalse(self.w.dirty)
        self.assertEqual(self.body.toPlainText(), "수정 😀\n" + before + text + "\n끝")

    def test_hover_zoom_delete_and_live_edits(self):
        w, b = self.w, self.body
        w.create_note()
        b.setPlainText("사전 회의\n발표 준비  \n")
        w.open_companion()
        other = w.companion
        key = self.register("발표 준비  \n", 6)
        b.moveCursor(QTextCursor.Start)
        b.insertPlainText("첫 줄\n")
        other.open_event_source(key)
        self.assertEqual(self.highlighted(), ["발표 준비  \n"])
        b.set_zoom(150)
        self.app.processEvents()
        QTest.qWait(100)
        before = b.toHtml()
        b.links.end_jump()
        (mark_key, rect), = b.links.markers()
        self.assertEqual(mark_key, key)
        def hover(point):
            view = b.viewport()
            QApplication.sendEvent(view, QMouseEvent(QEvent.MouseMove, point, view.mapToGlobal(point),
                                                     Qt.NoButton, Qt.NoButton, Qt.NoModifier))

        hover(rect.center())
        self.assertEqual(self.highlighted(), ["발표 준비  \n"])
        hover(QPoint(30, 10))
        self.assertEqual(self.highlighted(), [])
        self.assertEqual(b.toHtml(), before)
        self.assertTrue(b.document().isUndoAvailable())
        with patch.object(QMessageBox, "question", return_value=QMessageBox.Yes):
            other.agenda.delete_selected()
        self.assertEqual(b.links.dump(), [])
        self.assertTrue(w.flush_editor())
        self.assertEqual(w.store.event_links(w.note_id), [])

    def test_folded_legacy_and_ambiguous_sources(self):
        w = self.w
        note, _ = w.store.save(None, None, "기존", "반복\n회의 자료\n반복\n끝", folds=[(0, 3, True)])
        key, duplicate = [w.store.save_event(t, t, self.day, source_note_id=note)
                          for t in ("회의 자료", "반복")]
        w.close()
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("ALTER TABLE events DROP COLUMN source_text")
            db.execute("ALTER TABLE events DROP COLUMN source_start")
        self.start()
        self.w.show_calendar()
        self.w.open_event_source(key)
        self.assertTrue(self.body.document().findBlockByNumber(1).isVisible())
        self.assertEqual(self.highlighted(), ["회의 자료"])
        self.w.show_calendar()
        self.w.open_event_source(duplicate)
        self.assertEqual(self.highlighted(), [])
        self.assertIn("위치", self.w.status.text())

    def test_edit_remove_undo_and_no_wrong_fallback(self):
        w, b = self.w, self.body
        w.create_note()
        b.setPlainText("제출\n제출")
        key = self.register("제출", 3)
        b.setTextCursor(b.links.spans[key].cursor())
        b.insertPlainText("발표")
        self.assertEqual(b.links.dump(), [(key, 3, "발표")])
        b.undo()
        b.links.spans[key].cursor().removeSelectedText()
        self.assertFalse(list(b.links.markers()))
        b.undo()
        self.assertEqual(b.links.dump(), [(key, 3, "제출")])
        b.links.spans[key].cursor().removeSelectedText()
        w.show_calendar()
        w.open_event_source(key)
        self.assertEqual(self.highlighted(), [])
        self.assertIn("위치", w.status.text())
        self.assertEqual(b.toPlainText(), "제출\n")
