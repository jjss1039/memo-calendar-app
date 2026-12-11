import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from PySide6.QtCore import QCoreApplication, QEvent, QPoint, QPointF, Qt, QTimer
from PySide6.QtGui import QContextMenuEvent, QDrag, QDragEnterEvent, QDragMoveEvent, QDropEvent, QTextCursor
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QInputDialog, QTabBar

from note_calendar.window import MainWindow


class OrganizerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path = Path(temp.name) / "notes.db"
        self.start()
        self.addCleanup(self.stop)

    def start(self):
        self.win = MainWindow(self.path)
        self.win.show()
        self.app.processEvents()

    def stop(self):
        self.assertTrue(self.win.close())
        self.win.deleteLater()
        QCoreApplication.sendPostedEvents(None, QEvent.DeferredDelete)

    def test_fold_menu_toggle_and_restore(self):
        w = self.win
        w.open_editor(None)
        body = w.body_input
        original = "도입\n제목\n접히는 첫 줄\n접히는 끝 줄\n결론"
        body.setPlainText(original)
        cursor = body.textCursor()
        cursor.setPosition(original.index("제목"))
        cursor.setPosition(original.index("결론"), QTextCursor.KeepAnchor)
        body.setTextCursor(cursor)
        point = body.cursorRect(QTextCursor(body.document().findBlockByNumber(2))).center()
        def choose():
            menu = self.app.activePopupWidget()
            action = next(a for a in menu.actions() if a.text() == "접기")
            menu.setActiveAction(action)
            QTest.keyClick(menu, Qt.Key_Return)
        QTimer.singleShot(0, choose)
        QApplication.sendEvent(body.viewport(), QContextMenuEvent(
            QContextMenuEvent.Mouse, point, body.viewport().mapToGlobal(point)))
        self.assertEqual(body.fold_ranges(), [(1, 3, True)])
        self.assertFalse(body.document().findBlockByNumber(2).isVisible())
        self.assertTrue(body.document().findBlockByNumber(4).isVisible())
        self.assertEqual(body.regions[0].button.text(), "V")
        QTest.mouseClick(body.regions[0].button, Qt.LeftButton)
        self.assertEqual(body.regions[0].button.text(), "〉")
        self.assertTrue(body.document().findBlockByNumber(2).isVisible())
        QTest.mouseClick(body.regions[0].button, Qt.LeftButton)
        body.moveCursor(QTextCursor.Start)
        body.insertPlainText("추가\n")
        self.assertEqual(body.fold_ranges(), [(2, 4, True)])
        self.stop()
        self.start()
        self.win.open_recent(0)
        self.assertEqual(self.win.body_input.toPlainText(), "추가\n" + original)
        self.assertEqual(self.win.body_input.fold_ranges(), [(2, 4, True)])

    def test_remove_closed_and_open_folds_from_marker_menu(self):
        self.win.open_editor(None)
        body = self.win.body_input
        original = "바깥 제목\n안쪽 제목\n안쪽 본문\n바깥 끝\n다음 문단"
        body.set_note(original, [(0, 3, True), (1, 2, True)])

        def remove_first():
            marker = body.regions[0].button
            point = marker.rect().center()
            def select_remove():
                menu = self.app.activePopupWidget()
                for action in menu.actions():
                    if action.text() == "접기 해제":
                        menu.setActiveAction(action)
                        QTest.keyClick(menu, Qt.Key_Return)
                        return
                menu.close()
            QTimer.singleShot(0, select_remove)
            QApplication.sendEvent(marker, QContextMenuEvent(
                QContextMenuEvent.Mouse, point, marker.mapToGlobal(point)))

        remove_first()
        self.assertEqual(body.fold_ranges(), [(1, 2, True)])
        doc = body.document()
        self.assertEqual([doc.findBlockByNumber(i).isVisible() for i in range(5)],
                         [True, True, False, True, True])
        QTest.mouseClick(body.regions[0].button, Qt.LeftButton)
        remove_first()
        self.assertEqual(body.fold_ranges(), [])
        # Removing the last *closed* range must also restore hidden lines.
        body.set_note(original, [(1, 2, True)])
        self.win.flush_editor()
        remove_first()
        self.assertTrue(all(doc.findBlockByNumber(i).isVisible() for i in range(5)))
        self.stop()
        self.start()
        self.win.open_recent(0)
        self.assertEqual(self.win.body_input.toPlainText(), original)
        self.assertEqual(self.win.body_input.fold_ranges(), [])

    def test_recent_four_close_and_reopen(self):
        w = self.win
        for number in range(5):
            w.open_editor(None)
            w.title_input.setText(str(number))
            w.show_library()
        self.assertEqual([w.recent.tabText(i) for i in range(w.recent.count())], ["4","3","2","1"])
        x = w.recent.tabButton(1, QTabBar.RightSide) or w.recent.tabButton(1, QTabBar.LeftSide)
        QTest.mouseClick(x, Qt.LeftButton)
        self.stop()
        self.start()
        w = self.win
        self.assertEqual([w.recent.tabText(i) for i in range(w.recent.count())], ["4","2","1"])
        note = next(n for n in w.drafts if n["title"] == "3")
        w.open_editor(note)
        w.show_library()
        QTest.mouseClick(w.recent, Qt.LeftButton, pos=w.recent.tabRect(0).center())
        self.assertIs(w.pages.currentWidget(), w.editor)
        self.assertEqual(w.title_input.text(), "3")

    def test_open_version_one_database_keeps_linked_event(self):
        store = self.win.store
        note = store.notes()[0]
        store.save_event("이전 일정", "원문", "2026-12-12", source_note_id=note["id"])
        with store.db:
            for table in ("placements", "folders", "recent_notes", "folds"):
                store.db.execute(f"DROP TABLE {table}")
        self.stop()
        self.start()
        store = self.win.store
        self.assertEqual(store.notes()[0]["body"], note["body"])
        self.assertEqual(store.events_on("2026-12-12")[0]["source_note_id"], note["id"])
        self.assertEqual(len(store.notes(folder_id=None)), 2)
        self.assertEqual(store.recent_notes(), [])

    def test_nested_fold_and_delete_at_hidden_boundary(self):
        self.win.open_editor(None)
        body = self.win.body_input
        original = "제목\n안쪽 제목\n안쪽 본문\n마무리\n다음 문단"
        body.setPlainText(original)
        for first, last in ((1, 2), (0, 3)):
            cursor = QTextCursor(body.document().findBlockByNumber(first))
            cursor.setPosition(body.document().findBlockByNumber(last+1).position(),
                               QTextCursor.KeepAnchor)
            body.setTextCursor(cursor)
            body.fold_selection()
        self.assertFalse(body.document().findBlockByNumber(1).isVisible())
        QTest.mouseClick(body.regions[1].button, Qt.LeftButton)
        self.assertTrue(body.document().findBlockByNumber(1).isVisible())
        self.assertFalse(body.document().findBlockByNumber(2).isVisible())
        cursor = QTextCursor(body.document().findBlockByNumber(1))
        cursor.movePosition(QTextCursor.EndOfBlock)
        body.setTextCursor(cursor)
        QTest.keyClick(body, Qt.Key_Delete)
        self.assertEqual(body.toPlainText(), original)
        self.assertTrue(body.document().findBlockByNumber(2).isVisible())

    def test_folder_create_rename_drop_and_move_out(self):
        w = self.win
        original = w.drafts[0]
        with patch.object(QInputDialog, "getText", return_value=("과제", True)):
            w.folder_dialog(None)
        folder = w.folder_id
        self.assertEqual(w.note_list.count(), 0)
        with patch.object(QInputDialog, "getText", return_value=("프로젝트", True)):
            w.folder_dialog(folder)
        w.folder_list.setCurrentRow(0)
        target = w.folder_list.item(2)
        self.assertEqual(target.text(), "프로젝트")
        # Replace the OS drag loop. Deliver the card's actual MIME payload through
        # the folder viewport just as a same-process Qt drag backend would.
        accepted = []
        def deliver(drag, actions):
            for kind in (QDragEnterEvent, QDragMoveEvent, QDropEvent):
                class InternalEvent(kind):
                    def source(self):
                        return drag.source()
                e = InternalEvent(QPointF(w.folder_list.visualItemRect(target).center()), actions,
                                  drag.mimeData(), Qt.LeftButton, Qt.NoModifier)
                QApplication.sendEvent(w.folder_list.viewport(), e)
                accepted.append(e.isAccepted())
            return Qt.MoveAction
        source = w.note_list.viewport()
        start = w.note_list.visualItemRect(w.note_list.item(0)).center()
        with patch.object(QDrag, "exec", new=deliver):
            QTest.mousePress(source, Qt.LeftButton, pos=start)
            QTest.mouseMove(source, start + QPoint(32, 0))
            QTest.mouseRelease(source, Qt.LeftButton, pos=start + QPoint(32, 0))
        self.assertEqual(accepted, [True, True, True])
        w.folder_list.setCurrentRow(2)
        self.assertEqual([n["id"] for n in w.drafts], [original["id"]])
        w.open_editor(None)
        w.title_input.setText("폴더 안에서 생성")
        w.show_library()
        self.stop()
        self.start()
        w = self.win
        w.folder_list.setCurrentRow(2)
        self.assertEqual(w.note_list.count(), 2)
        def choose_unfiled():
            menu = self.app.activePopupWidget()
            dest = menu.actions()[0].menu()
            menu.setActiveAction(menu.actions()[0])
            QTest.keyClick(menu, Qt.Key_Right)
            dest.setActiveAction(dest.actions()[0])
            QTest.keyClick(dest, Qt.Key_Return)
        QTimer.singleShot(0, choose_unfiled)
        w.card_menu(w.note_list.visualItemRect(w.note_list.item(0)).center())
        self.assertEqual(w.note_list.count(), 1)
        w.folder_list.setCurrentRow(1)
        self.assertTrue(any(n["title"] == "폴더 안에서 생성" for n in w.drafts))
