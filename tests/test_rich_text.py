"""3.0 서식 편집과 2.0 데이터 호환성 검증."""

import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from PySide6.QtCore import QCoreApplication, QEvent, QPoint, QTimer, Qt
from PySide6.QtGui import QColor, QContextMenuEvent, QFont, QTextCursor
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QInputDialog

from note_calendar.format_bar import FormatBar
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

    def test_selection_and_future_typing_reset(self):
        b, bar = self.body, self.window.tools.formats
        b.setPlainText("기본 강조 끝")
        self.select("강조")
        for btn in (bar.bold, bar.strike, bar.underline):
            QTest.mouseClick(btn, Qt.LeftButton)
        with patch("note_calendar.format_bar.QColorDialog.getColor", return_value=QColor("#c63442")):
            bar.color.click()
        size = bar.size_box.lineEdit()
        size.setFocus()
        size.selectAll()
        QTest.keyClicks(size, "19")
        QTest.keyClick(size, Qt.Key_Return)
        self.assertEqual(b.textCursor().selectedText(), "강조")
        self.assertEqual(b.fontPointSize(), 19)
        self.assertEqual(b.textColor().name(), "#c63442")
        self.assertTrue(b.currentFont().bold() and b.currentFont().strikeOut() and b.currentFont().underline())
        self.select("기본")
        self.assertFalse(b.currentFont().bold())
        b.moveCursor(QTextCursor.End)
        bar.bold.click()
        QTest.keyClicks(b, "new")
        bar.reset.click()
        QTest.keyClicks(b, "after")
        self.select("new")
        self.assertTrue(b.currentFont().bold())
        self.select("after")
        self.assertFalse(b.currentFont().bold())
        self.select("끝")
        self.assertFalse(b.currentFont().bold())
        self.select("강조")
        bar.reset.click()
        self.assertEqual(b.currentFont().pointSize(), 12)
        self.assertFalse(b.currentFont().bold() or b.currentFont().strikeOut() or b.currentFont().underline())
        self.assertNotEqual(b.textColor().name(), "#c63442")
        self.select("new")
        self.assertTrue(b.currentFont().bold())

    def test_paragraph_scope_reset_and_restart(self):
        b, bar = self.body, self.window.tools.formats
        b.setPlainText("첫 줄\n두 번째\n셋째")
        cursor = b.textCursor()
        cursor.setPosition(b.document().findBlockByNumber(2).position(), QTextCursor.KeepAnchor)
        b.setTextCursor(cursor)
        bar.align.menu().actions()[1].trigger()
        bar.spacing.menu().actions()[3].trigger()
        self.select("두")
        bar.bold.click()
        bar.reset.click()
        self.assertEqual(b.alignment(), Qt.AlignHCenter)
        self.select("첫 줄")
        bar.reset.click()
        self.assertTrue(b.alignment() & Qt.AlignLeft)
        self.close_window()
        self.start()
        self.window.open_recent(0)
        doc = self.body.document()
        fmt = doc.findBlockByNumber(1).blockFormat()
        self.assertEqual(fmt.alignment(), Qt.AlignHCenter)
        self.assertEqual(fmt.lineHeight(), 150)
        for n in (0, 2):
            self.assertTrue(doc.findBlockByNumber(n).blockFormat().alignment() & Qt.AlignLeft)
            self.assertNotEqual(doc.findBlockByNumber(n).blockFormat().lineHeight(), 150)
        self.body.moveCursor(QTextCursor.End)
        self.window.tools.formats.paragraph(alignment=Qt.AlignRight, spacing=200)
        self.assertEqual(self.body.alignment(), Qt.AlignRight)
        self.assertEqual(self.body.textCursor().blockFormat().lineHeight(), 200)

    def test_selection_popup_and_search_buttons(self):
        b = self.body
        b.setPlainText("처음 자료 다음 자료")
        self.select("자료")
        pt = b.cursorRect().center() - QPoint(2, 0)
        seen = []

        def click_tool():
            menu = self.app.activePopupWidget()
            try:
                tool = menu.findChild(FormatBar)
                if tool:
                    seen.append(tool.spacing)
                    QTest.mouseClick(tool.bold, Qt.LeftButton)
                    seen.extend(action.text() for action in menu.actions()[-2:])
            finally:
                menu.close()

        QTimer.singleShot(30, click_tool)
        QApplication.sendEvent(b.viewport(), QContextMenuEvent(
            QContextMenuEvent.Mouse, pt, b.viewport().mapToGlobal(pt)))
        self.assertEqual(seen, [None, "접기", "캘린더 일정에 추가"])
        self.assertTrue(self.window.tools.formats.bold.isChecked())
        QTest.keyClick(b, Qt.Key_F, Qt.ControlModifier)
        query = self.window.tools.query
        self.assertEqual(query.text(), "자료")
        actions = {a.text(): a for a in query.actions()}
        actions["다음 결과"].trigger()
        self.assertFalse(b.currentFont().bold())
        actions["이전 결과"].trigger()
        self.assertTrue(b.currentFont().bold())

    def test_native_font_selection_and_format_only_autosave(self):
        w, bar = self.window, self.window.tools.formats
        self.body.setPlainText("원문")
        w.flush_editor()
        self.select("원문")
        index = bar.family.findText("굴림")
        if self.app.platformName() == "windows":
            self.assertGreaterEqual(index, 0)
            bar.family.setCurrentIndex(index)
            bar.family.textActivated.emit("굴림")
        bar.bold.click()
        QTest.qWait(w.autosave.interval() + 130)
        self.assertFalse(w.dirty)
        note = w.store.note(w.note_id)
        self.assertEqual(note["body"], "원문")
        self.assertEqual(note["revision"], 2)
        w.open_editor(note)
        self.select("원문")
        if self.app.platformName() == "windows":
            self.assertEqual(self.body.currentFont().family(), "굴림")
        self.assertTrue(self.body.currentFont().bold())

    def test_copy_formatted_text_and_paste_external_plain(self):
        b = self.body
        b.setPlainText("강조 끝")
        self.select("강조")
        self.window.tools.formats.bold.click()
        data = b.createMimeDataFromSelection()
        b.moveCursor(QTextCursor.End)
        b.insertFromMimeData(data)
        self.assertEqual(b.toPlainText(), "강조 끝강조")
        self.assertTrue(b.currentFont().bold())
        data.removeFormat("application/x-notecalendar-rich")
        self.window.tools.formats.reset.click()
        b.insertFromMimeData(data)
        self.assertEqual(b.toPlainText(), "강조 끝강조강조")
        self.assertFalse(b.currentFont().bold())
