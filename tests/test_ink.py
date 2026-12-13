"""펜 제스처, 문서 좌표, 파일 저장 및 편집 모드 통합 검사."""

import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from PySide6.QtCore import QCoreApplication, QEvent, QPoint, QPointF, Qt
from PySide6.QtGui import QWheelEvent, QTextCursor
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QMessageBox

from note_calendar.window import MainWindow


class PenTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "ink.db"
        self.start()
        self.addCleanup(self.stop)

    def start(self):
        self.w = MainWindow(self.path)
        self.w.show()
        self.w.create_note()
        self.b = self.w.body_input
        self.ink = self.b.ink
        self.tools = self.w.tools
        self.bar = self.tools.pens
        self.view = self.b.viewport()
        self.app.processEvents()

    def stop(self):
        self.assertTrue(self.w.close())
        self.w.deleteLater()
        QCoreApplication.sendPostedEvents(None, QEvent.DeferredDelete)

    def draw(self, *points):
        QTest.mousePress(self.view, Qt.LeftButton, pos=QPoint(*points[0]))
        for pair in points[1:]:
            QTest.mouseMove(self.view, QPoint(*pair))
        QTest.mouseRelease(self.view, Qt.LeftButton, pos=QPoint(*points[-1]))
        self.app.processEvents()

    def wheel(self, delta):
        point = QPoint(80, 80)
        event = QWheelEvent(QPointF(point), QPointF(self.view.mapToGlobal(point)), QPoint(),
                            QPoint(0, delta), Qt.NoButton, Qt.ControlModifier,
                            Qt.NoScrollPhase, False)
        QApplication.sendEvent(self.view, event)
        self.app.processEvents()

    def covers(self, stroke, x, y):
        return stroke.path.contains(QPointF(x, y - self.ink.top(stroke)))

    def test_modes_colors_width_and_history(self):
        b = self.b
        b.setPlainText("본문 유지")
        self.assertTrue(self.tools.formats.isVisible())
        self.assertFalse(self.bar.isVisible())
        self.tools.pen_mode.click()
        self.assertTrue(self.bar.isVisible())
        self.assertGreater(self.bar.width_box.lineEdit().width(), 30)
        self.assertFalse(self.tools.formats.isVisible())
        QTest.keyClicks(b, "typing")
        self.assertEqual(b.toPlainText(), "본문 유지")
        self.bar.choose("#aa1111")
        self.bar.width_box.setValue(7)
        self.draw((120, 90), (185, 90), (270, 90))
        first, = self.ink.strokes
        self.assertEqual(first.color.name(), "#aa1111")
        self.assertEqual(first.color.alpha(), 255)
        self.assertAlmostEqual(first.path.boundingRect().height(), 7)
        self.bar.tools["marker"].click()
        self.bar.choose("#00a6cb")
        self.bar.width_box.setValue(21)
        self.draw((75, 65))
        marker = self.ink.strokes[-1]
        self.assertEqual(marker.color.name(), "#00a6cb")
        self.assertEqual(marker.color.alpha(), 100)
        self.assertAlmostEqual(marker.path.boundingRect().width(), 21)
        self.bar.tools["pen"].click()
        self.assertEqual(self.bar.width_box.value(), 7)
        QTest.keyClick(b, Qt.Key_Z, Qt.ControlModifier)
        self.assertEqual(self.ink.strokes, [first])
        QTest.keyClick(b, Qt.Key_Y, Qt.ControlModifier)
        self.assertEqual(len(self.ink.strokes), 2)
        with patch.object(QMessageBox, "question", return_value=QMessageBox.No):
            self.bar.clear.click()
        self.assertEqual(len(self.ink.strokes), 2)
        with patch.object(QMessageBox, "question", return_value=QMessageBox.Yes):
            self.bar.clear.click()
        self.assertFalse(self.ink.strokes)
        self.bar.undo.click()
        self.assertEqual(len(self.ink.strokes), 2)
        self.bar.undo.click()
        self.draw((75, 65))
        self.assertFalse(self.bar.redo.isEnabled())
        self.tools.text_mode.click()
        self.assertFalse(b.isReadOnly())
        self.assertEqual(b.toPlainText(), "본문 유지")
        QTest.keyClicks(b, "AB")
        self.assertIn("AB", b.toPlainText())

    def test_partial_erase_across_fast_swipe_and_stroke_erase(self):
        self.tools.pen_mode.click()
        self.draw((40, 80), (340, 80))
        self.draw((40, 180), (340, 180))
        self.bar.eraser_menu.actions()[0].trigger()
        self.draw((150, 20), (150, 120))
        first, second = self.ink.strokes
        self.assertFalse(self.covers(first, 150, 80))
        self.assertTrue(self.covers(first, 120, 80))
        self.assertTrue(self.covers(first, 190, 80))
        self.bar.eraser_menu.actions()[1].trigger()
        self.draw((150, 80))
        self.assertEqual(len(self.ink.strokes), 2)
        self.draw((260, 80))
        self.assertEqual(self.ink.strokes, [second])
        self.bar.undo.click()
        self.assertFalse(self.covers(self.ink.strokes[0], 150, 80))
        self.bar.undo.click()
        self.assertTrue(self.covers(self.ink.strokes[0], 150, 80))

    def test_ink_only_autosave_copy_trash_and_reopen(self):
        self.tools.pen_mode.click()
        self.draw((20, 120), (100, 120), (180, 80))
        QTest.qWait(self.w.autosave.interval() + 120)
        self.assertFalse(self.w.dirty)
        key = self.w.note_id
        store = self.w.store
        note = store.note(key)
        saved = self.ink.dump()
        self.assertEqual(note["ink"], saved)
        self.assertEqual((note["title"], note["body"]), ("", ""))
        folder = store.name_folder("사본")
        store.paste_cards(store.copy_cards([("note", note)]), folder)
        clone, = store.notes(folder)
        store.delete_folder(store.folder(folder))
        store.trash.restore([store.trash.entries()[0]["id"]])
        self.stop()
        self.start()
        for ident in (key, clone["id"]):
            self.w.open_editor(self.w.store.note(ident))
            self.assertFalse(self.b.pen_mode)
            self.assertEqual(self.ink.dump(), saved)
            self.assertTrue(self.covers(self.ink.strokes[0], 60, 120))
            self.assertFalse(self.ink.undo_stack)
        self.ink.clear()
        self.w.show_library()
        self.assertIsNone(self.w.store.note(clone["id"])["ink"])
        self.assertEqual(self.w.store.note(key)["ink"], saved)

    def test_zoom_preserves_rich_text_and_ink_and_scroll(self):
        b = self.b
        b.setPlainText("제목\n본문")
        b.selectAll()
        b.setFontPointSize(20)
        b.moveCursor(QTextCursor.Start)
        self.tools.pen_mode.click()
        self.draw((220, 330), (340, 330))
        self.w.flush_editor()
        original = b.toHtml(), self.ink.dump(), b.cursorRect().height()
        self.assertEqual(b.zoom, 100)
        self.wheel(120)
        self.assertEqual(b.zoom, 110)
        self.wheel(-120)
        self.assertEqual(b.zoom, 100)
        self.tools.text_mode.click()
        self.wheel(60)
        self.wheel(60)
        self.assertEqual(b.zoom, 110)
        self.wheel(1080)
        self.assertEqual(b.zoom, 200)
        self.assertGreater(b.cursorRect().height(), original[2] * 1.8)
        self.assertIn("200%", self.w.position_label.text())
        self.assertFalse(self.w.dirty)
        self.assertEqual((b.toHtml(), self.ink.dump()), original[:2])
        self.assertGreater(b.verticalScrollBar().maximum(), 100)
        self.tools.pen_mode.click()
        self.bar.set_eraser(True)
        b.verticalScrollBar().setValue(b.verticalScrollBar().maximum())
        b.horizontalScrollBar().setValue(200)
        self.app.processEvents()
        stroke = self.ink.strokes[0]
        pos = (stroke.path.boundingRect().center() + QPointF(0, self.ink.top(stroke))) * 2 - b.scroll_offset()
        self.assertTrue(self.view.rect().contains(pos.toPoint()))
        self.draw((round(pos.x()), round(pos.y())))
        self.assertFalse(self.ink.strokes)
        self.w.create_note()
        self.assertEqual(b.zoom, 100)
        self.assertFalse(self.ink.strokes)
        self.assertFalse(self.bar.undo.isEnabled())

    def test_switch_at_end_of_gesture_and_fold_anchor(self):
        self.b.setPlainText("첫 줄\n둘째 줄\n셋째 줄")
        self.tools.pen_mode.click()
        block = self.b.document().findBlockByNumber(1)
        pos = self.b.cursorRect(QTextCursor(block)).center()
        QTest.mousePress(self.view, Qt.LeftButton, pos=pos)
        QTest.mouseMove(self.view, pos + QPoint(85, 0))
        self.w.show_calendar()
        self.assertTrue(self.w.store.note(self.w.note_id)["ink"])
        self.w.open_recent(0)
        self.assertEqual(self.ink.strokes[0].anchor.blockNumber(), 1)
        self.b.add_region(0, 1, True)
        self.b.layout_folds()
        self.assertEqual(self.ink.bounds(), (0, 0))
        self.b.toggle(self.b.regions[0])
        self.assertGreater(self.ink.bounds()[1], 0)
