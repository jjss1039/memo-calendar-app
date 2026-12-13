"""위치 연결은 메모 본문이나 일정의 표시 문구를 바꾸지 않는다."""

import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from PySide6.QtCore import QEvent, QPoint, QTimer, Qt
from PySide6.QtGui import QMouseEvent, QTextCursor
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QMessageBox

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
        with w.store.db:
            w.store.db.execute("ALTER TABLE events DROP COLUMN source_text")
            w.store.db.execute("ALTER TABLE events DROP COLUMN source_start")
        w.close()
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
