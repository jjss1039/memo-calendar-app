"""3.0 서식 편집과 2.0 데이터 호환성 검증."""

import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from PySide6.QtCore import QCoreApplication, QEvent, Qt
from PySide6.QtGui import QFont, QTextCursor
from PySide6.QtWidgets import QApplication, QInputDialog

from note_calendar.window import MainWindow


class RichTextTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = Path(directory.name) / "rich.db"
        self.start()
        self.addCleanup(self.close_window)

    def start(self):
        self.window = MainWindow(self.path)
        self.window.show()
        self.window.create_note()
        self.body = self.window.body_input
        self.body.setFocus()
        self.app.processEvents()

    def close_window(self):
        self.window.close()
        self.window.deleteLater()
        QCoreApplication.sendPostedEvents(None, QEvent.DeferredDelete)

    def select(self, text):
        cursor = self.body.document().find(text)
        self.assertFalse(cursor.isNull())
        self.body.setTextCursor(cursor)
        return cursor

    def test_save_reopen_rename_copy_and_restore(self):
        w = self.window
        original = "  제목 🙂\n접힌 본문\t\n\n<b>원문</b>\n"
        self.body.set_note(original, [(0, 1, True)])
        self.select("제목")
        self.body.setFontWeight(QFont.Bold)
        self.body.setFontPointSize(24)
        self.assertTrue(w.show_library())
        key = w.note_id
        with patch.object(QInputDialog, "getText", return_value=("새 제목", True)):
            w.rename_note(w.store.note(key))
        note = w.store.note(key)
        self.assertEqual(note["body"], original)
        folder = w.store.name_folder("복사")
        w.store.paste_cards(w.store.copy_cards([("note", note)]), folder)
        clone, = w.store.notes(folder)
        self.assertEqual(clone["rich_body"], note["rich_body"])
        w.store.delete_folder(w.store.folder(folder))
        w.store.trash.restore([w.store.trash.entries()[0]["id"]])
        self.close_window()
        self.start()
        for note_id in (key, clone["id"]):
            self.window.open_editor(self.window.store.note(note_id))
            self.assertEqual(self.body.toPlainText(), original)
            self.assertEqual(self.body.fold_ranges(), [(0, 1, True)])
            self.select("제목")
            self.assertEqual(self.body.fontWeight(), QFont.Bold)
            self.assertEqual(self.body.fontPointSize(), 24)
        self.window.create_note()
        self.assertEqual(self.body.fontWeight(), QFont.Normal)
        self.assertNotEqual(self.body.fontPointSize(), 24)

    def test_legacy_text_wins_over_stale_formatting(self):
        self.body.set_note("이전", [])
        self.body.selectAll()
        self.body.setFontWeight(QFont.Bold)
        self.body.set_note("<b>직접 수정</b>", [], self.body.toHtml())
        self.assertEqual(self.body.toPlainText(), "<b>직접 수정</b>")
        self.assertEqual(self.body.fontWeight(), QFont.Normal)
