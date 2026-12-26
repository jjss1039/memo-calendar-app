from contextlib import closing
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from PySide6.QtCore import QCoreApplication, QEvent, QPoint, QPointF, Qt, QTimer
from PySide6.QtGui import QContextMenuEvent, QDrag, QDragEnterEvent, QDragMoveEvent, QDropEvent, QTextCursor
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QInputDialog, QMessageBox, QPushButton, QTabBar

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

    def choose_library_action(self, point, caption):
        grid = self.win.note_list
        chosen = []

        def choose():
            menu = self.app.activePopupWidget()
            for action in menu.actions():
                if action.text() == caption:
                    chosen.append(action.text())
                    menu.setActiveAction(action)
                    QTest.keyClick(menu, Qt.Key_Return)
                    return
            menu.close()

        QTimer.singleShot(0, choose)
        QApplication.sendEvent(grid.viewport(), QContextMenuEvent(
            QContextMenuEvent.Mouse, point, grid.viewport().mapToGlobal(point)))
        self.assertEqual(chosen, [caption])

    def test_pin_priority_per_kind_and_persistence(self):
        w = self.win
        for note in w.drafts:
            w.store.delete(note["id"], note["revision"])
        for title in ("B", "C", "A"):
            w.store.name_folder(title)
            w.store.save(None, None, title, "")
        w.change_sort("name")

        def pin_at(index, caption):
            grid = self.win.note_list
            item = grid.item(index)
            grid.scrollToItem(item)
            self.app.processEvents()
            self.choose_library_action(grid.visualItemRect(item).center(), caption)

        def order():
            grid = self.win.note_list
            rows = [grid.item(i).data(Qt.UserRole) for i in range(grid.count())]
            return [row.get("name", row.get("title")) for row in rows]

        before = [(n["revision"], n["updated_at"]) for n in w.store.notes()]
        for index in (2, 2, 5, 5):
            pin_at(index, "상단 고정")
        self.assertEqual(order(), ["B", "C", "A", "B", "C", "A"])
        self.assertEqual(before, [(n["revision"], n["updated_at"]) for n in w.store.notes()])
        w.change_sort("modified")
        self.assertEqual(order(), ["C", "B", "A", "C", "B", "A"])
        self.stop()
        self.start()
        self.assertEqual(order(), ["C", "B", "A", "C", "B", "A"])
        pin_at(0, "상단 고정 해제")
        pin_at(3, "상단 고정 해제")
        self.assertEqual(order(), ["B", "A", "C", "B", "A", "C"])

    def test_name_search_descendants_history_and_literal_characters(self):
        w = self.win
        folder = w.store.name_folder("자료")
        child = w.store.name_folder("수업 ABC", parent_id=folder)
        w.store.save(None, None, "수업 abC_100%", "", folder_id=child)
        w.store.save(None, None, "본문만", "수업 ABC", folder_id=child)
        w.store.save(None, None, "수업 abc 바깥", "")
        w.show_library()
        w.search.setText("수업 abc")
        self.assertEqual(w.note_list.count(), 3)
        self.assertFalse(w.recent.isVisible())
        self.assertEqual(w.note_list.item(0).data(Qt.UserRole)["id"], child)
        w.open_card(w.note_list.item(0))
        self.assertEqual(w.folder_id, child)
        self.assertEqual(w.search.text(), "")
        w.visit_history(-1)
        self.assertIsNone(w.folder_id)
        self.assertEqual(w.search.text(), "수업 abc")
        self.assertEqual(w.note_list.count(), 3)
        w.search.clear()
        w.open_card(w.note_list.item(0))
        w.search.setText("abc")
        self.assertEqual(w.note_list.count(), 2)
        self.assertEqual([n["title"] for n in w.drafts], ["수업 abC_100%"])
        w.search.setText("_100%")
        self.assertEqual(w.note_list.count(), 1)
        w.open_card(w.note_list.item(0))
        w.show_library()
        self.assertEqual(w.search.text(), "_100%")
        w.search.setText("없음123")
        self.assertEqual(w.note_list.count(), 0)
        w.search.clear()
        self.assertEqual(w.note_list.item(0).data(w.note_list.kind_role), "parent")

    def test_background_menu_creates_in_current_folder(self):
        w = self.win
        w.store.name_folder("수업")
        w.show_library()
        w.open_card(w.note_list.item(0))
        folder = w.folder_id
        w.search.setText("검색 결과 없음")
        blank = QPoint(2, 2)
        with patch.object(QInputDialog, "getText", return_value=("시험", True)):
            self.choose_library_action(blank, "새 폴더")
        self.assertEqual(w.folder_id, folder)
        self.assertEqual(w.search.text(), "")
        self.assertEqual(w.store.folders(folder)[0]["name"], "시험")
        self.assertIsNone(w.note_list.itemAt(blank))
        self.choose_library_action(blank, "새 메모")
        self.assertIs(w.pages.currentWidget(), w.editor)
        w.title_input.setText("기말 범위")
        w.show_library()
        self.assertEqual(w.store.notes(folder)[0]["title"], "기말 범위")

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
        self.stop()
        # 정상 종료 시에는 현재 스키마를 백업한다. 종료 후 구버전 파일을 구성한다.
        with closing(sqlite3.connect(self.path)) as db, db:
            for table in ("placements", "folders", "recent_notes", "folds"):
                db.execute(f"DROP TABLE {table}")
        self.start()
        store = self.win.store
        self.assertEqual(store.notes()[0]["body"], note["body"])
        self.assertEqual(store.events_on("2026-12-12")[0]["source_note_id"], note["id"])
        self.assertEqual(len(store.notes(folder_id=None)), 2)
        self.assertEqual(store.recent_notes(), [])

    def test_compact_fold_margin_keeps_number_column(self):
        self.win.create_note()
        body = self.win.body_input
        body.set_note("제목\n내용\n다음", [(0, 1, True)])
        self.app.processEvents()
        numbers = body.numbers.geometry()
        marker = body.regions[0].button
        self.assertEqual(numbers.left(), 15)
        self.assertLess(marker.geometry().right(), numbers.left())
        def text_left():
            return body.viewport().x() + body.cursorRect(QTextCursor(body.document())).x()
        self.assertEqual(text_left(), numbers.right() + 8)
        toggle = next(b for b in self.win.tools.findChildren(QPushButton) if b.text() == "줄 번호")
        toggle.click()
        self.assertEqual(text_left(), 17)
        self.assertLess(marker.geometry().right(), text_left())
        QTest.mouseClick(marker, Qt.LeftButton)
        self.assertFalse(body.regions[0].closed)
        toggle.click()
        self.assertEqual(text_left(), numbers.right() + 8)
        self.assertEqual(body.numbers.geometry(), numbers)

    def test_fold_end_tracks_last_word_without_changing_content(self):
        self.win.create_note()
        body = self.win.body_input
        text = "접은 제목\n내용 마지막🙂   \n  \n밖의 줄"
        body.set_note(text, [(0, 2, False)])
        region, = body.regions
        mark = region.end_mark
        original_html = body.toHtml()

        def check_end(word):
            self.app.processEvents()
            caret = body.cursorRect(body.document().find(word)).translated(body.viewport().pos())
            self.assertTrue(mark.isVisible())
            self.assertEqual(mark.x(), caret.right() + 3)
            self.assertEqual(mark.geometry().bottom(), caret.bottom() - 1)

        check_end("마지막🙂")
        body.toggle(region)
        check_end("제목")
        body.toggle(region)
        check_end("마지막🙂")
        self.assertEqual(body.toHtml(), original_html)
        body.selectAll()
        self.assertEqual(body.createMimeDataFromSelection().text(), text)
        self.assertTrue(body.document().find("┘").isNull())
        body.remove_fold(region)
        self.assertTrue(mark.isHidden())
        self.assertEqual(body.toPlainText(), text)

    def test_fold_end_nested_visibility_and_restoration(self):
        self.win.create_note()
        body = self.win.body_input
        body.set_note("제목\n소제목\n안쪽\n마지막\n외부", [(0, 3, False), (1, 2, True)])
        outer, inner = body.regions
        self.assertTrue(outer.end_mark.isVisible())
        self.assertTrue(inner.end_mark.isVisible())
        body.toggle(outer)
        self.assertTrue(inner.end_mark.isHidden())
        self.stop()
        self.start()
        self.win.open_recent(0)
        body = self.win.body_input
        outer, inner = body.regions
        self.assertTrue(outer.end_mark.isVisible())
        self.assertTrue(inner.end_mark.isHidden())
        body.toggle(outer)
        self.assertTrue(inner.end_mark.isVisible())
        self.assertLess(inner.end_mark.y(), outer.end_mark.y())

    def test_fold_end_wrap_scroll_and_zoom(self):
        self.win.create_note()
        body = self.win.body_input
        body.set_note("제목\n" + "긴 문장 " * 32 + "마침\n" + "바깥\n" * 60, [(0, 1, False)])
        mark = body.regions[0].end_mark
        cursor = body.document().find("마침")
        body.setTextCursor(cursor)
        body.setAlignment(Qt.AlignRight)
        body.moveCursor(QTextCursor.Start)
        self.app.processEvents()
        self.assertTrue(mark.isVisible())
        self.assertLess(mark.geometry().right(), body.verticalScrollBar().mapTo(body, QPoint()).x())
        body.set_zoom(150)
        self.app.processEvents()
        self.assertTrue(mark.isHidden())
        body.horizontalScrollBar().setValue(body.horizontalScrollBar().maximum())
        self.assertTrue(mark.isVisible())
        self.assertEqual(mark.x(), body.viewport().x() + body.cursorRect(cursor).right() + 3)
        body.verticalScrollBar().setValue(body.verticalScrollBar().maximum())
        self.assertTrue(mark.isHidden())

    def test_enter_after_fold_preserves_hidden_lines_on_restart(self):
        self.win.create_note()
        body = self.win.body_input
        body.set_note("접은 줄\n안의 문장🙂\n밖의 줄", [(0, 1, True)])
        body.moveCursor(QTextCursor.EndOfBlock)
        QTest.keyClick(body, Qt.Key_Return)
        self.assertEqual(body.textCursor().blockNumber(), 2)
        self.assertTrue(body.textCursor().block().isVisible())
        body.insertPlainText("새 문장")
        self.stop()
        self.start()
        self.win.open_recent(0)
        body = self.win.body_input
        self.assertEqual(body.toPlainText(), "접은 줄\n안의 문장🙂\n새 문장\n밖의 줄")
        self.assertEqual(body.fold_ranges(), [(0, 1, True)])

    def test_keypad_enter_at_nested_fold_end_undo_redo(self):
        self.win.create_note()
        body = self.win.body_input
        ranges = [(0, 2, True), (1, 2, True)]
        for last in ("끝", ""):
            original = "제목\n하위 제목\n" + last
            body.set_note(original, ranges)
            QTest.keyClick(body, Qt.Key_Enter, Qt.KeypadModifier)
            self.assertEqual(body.toPlainText(), original + "\n")
            self.assertEqual(body.fold_ranges(), ranges)
            body.undo()
            self.app.processEvents()
            self.assertEqual(body.toPlainText(), original)
            self.assertEqual(body.fold_ranges(), ranges)
            body.redo()
            self.app.processEvents()
            self.assertEqual(body.fold_ranges(), ranges)
            self.assertEqual(body.textCursor().blockNumber(), 3)
            self.assertTrue(body.textCursor().block().isVisible())

    def test_enter_on_expanded_heading_still_splits_text(self):
        self.win.create_note()
        body = self.win.body_input
        body.set_note("가나\n내용", [(0, 1, False)])
        body.moveCursor(QTextCursor.NextCharacter)
        QTest.keyClick(body, Qt.Key_Return)
        self.assertEqual(body.toPlainText(), "가\n나\n내용")
        self.assertEqual(body.fold_ranges(), [(0, 2, False)])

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
        self.assertIsNone(w.folder_id)
        self.assertEqual(len(w.drafts), 2)
        folder = w.note_list.item(0).data(Qt.UserRole)
        with patch.object(QInputDialog, "getText", return_value=("프로젝트", True)):
            w.folder_dialog(folder)
        target = w.note_list.item(0)
        self.assertEqual(target.data(Qt.UserRole)["name"], "프로젝트")
        # Replace the OS drag loop. Deliver the card's actual MIME payload through
        # the folder viewport just as a same-process Qt drag backend would.
        accepted = []
        def deliver(drag, actions):
            for kind in (QDragEnterEvent, QDragMoveEvent, QDropEvent):
                class InternalEvent(kind):
                    def source(self):
                        return drag.source()
                e = InternalEvent(QPointF(w.note_list.visualItemRect(target).center()), actions,
                                  drag.mimeData(), Qt.LeftButton, Qt.NoModifier)
                QApplication.sendEvent(w.note_list.viewport(), e)
                accepted.append(e.isAccepted())
            return Qt.MoveAction
        source = w.note_list.viewport()
        start = w.note_list.visualItemRect(w.note_list.item(1)).center()
        with patch.object(QDrag, "exec", new=deliver):
            QTest.mousePress(source, Qt.LeftButton, pos=start)
            QTest.mouseMove(source, start + QPoint(32, 0))
            QTest.mouseRelease(source, Qt.LeftButton, pos=start + QPoint(32, 0))
        self.assertEqual(accepted, [True, True, True])
        w.open_card(w.note_list.item(0))
        self.assertEqual([n["id"] for n in w.drafts], [original["id"]])
        w.open_editor(None)
        w.title_input.setText("폴더 안에서 생성")
        w.show_library()
        self.stop()
        self.start()
        w = self.win
        w.open_card(w.note_list.item(0))
        self.assertEqual(len(w.drafts), 2)
        target = w.note_list.item(0)  # 상위 위치 카드로 드래그해서 꺼내기
        start = w.note_list.visualItemRect(w.note_list.item(1)).center()
        source = w.note_list.viewport()
        with patch.object(QDrag, "exec", new=deliver):
            QTest.mousePress(source, Qt.LeftButton, pos=start)
            QTest.mouseMove(source, start + QPoint(32, 0))
            QTest.mouseRelease(source, Qt.LeftButton, pos=start + QPoint(32, 0))
        self.assertEqual(len(w.drafts), 1)
        w.open_card(w.note_list.item(0))
        self.assertTrue(any(n["title"] == "폴더 안에서 생성" for n in w.drafts))

    def test_delete_cards_with_matching_ids_preserves_folder_contents(self):
        w = self.win
        folder = w.store.name_folder("과제")
        note = next(n for n in w.drafts if n["id"] == folder)
        w.store.move_note(note["id"], folder)
        w.store.save_event("발표", "", "2026-12-16", source_note_id=note["id"])
        w.show_library()
        def delete_at(index, answer):
            item = w.note_list.item(index)
            menus = []
            def choose():
                menu = self.app.activePopupWidget()
                menus.extend(a.text() for a in menu.actions())
                menu.setActiveAction(menu.actions()[-1])
                QTest.keyClick(menu, Qt.Key_Return)
            QTimer.singleShot(0, choose)
            with patch.object(QMessageBox, "question", return_value=answer):
                w.card_menu(w.note_list.visualItemRect(item).center())
            self.assertNotIn("붙여넣기", menus)
            self.assertEqual(menus[-1], "삭제")
        delete_at(0, QMessageBox.No)
        self.assertEqual(len(w.store.folders()), 1)
        delete_at(0, QMessageBox.Yes)
        self.assertEqual(w.store.folders(), [])
        self.assertEqual(len(w.drafts), 1)
        w.trash_button.click()
        listing = w.trash_page.listing
        listing.setCurrentItem(listing.topLevelItem(0))
        w.trash_page.restore_button.click()
        w.notes_button.click()
        w.open_card(w.note_list.item(0))
        self.assertEqual(w.drafts[0]["id"], note["id"])
        index = 1
        delete_at(index, QMessageBox.No)
        delete_at(index, QMessageBox.Yes)
        self.assertEqual(len(w.drafts), 0)
        self.assertIsNone(w.store.events_on("2026-12-16")[0]["source_note_id"])

    def test_sort_menu_orders_folders_then_notes_and_restores_choice(self):
        w = self.win
        for n in w.store.notes():
            w.store.delete(n["id"], n["revision"])
        names = ["하늘", "Zoo", "10", "가방", "apple", "2", "나무"]
        for name in names:
            w.store.name_folder(name)
            w.store.save(None, None, name, "")
        w.show_library()
        def groups():
            return [(w.note_list.item(i).data(w.note_list.kind_role),
                     w.note_list.item(i).data(Qt.UserRole)) for i in range(w.note_list.count())]
        def verify(expected):
            items = groups()
            self.assertEqual([kind for kind, _ in items], ["folder"]*7 + ["note"]*7)
            for key, rows in (("name", items[:7]), ("title", items[7:])):
                self.assertEqual([row[key] for _, row in rows], expected)
        actions = w.sort_button.menu().actions()
        actions[0].trigger()
        items = groups()
        ordered = [row["name"] for _, row in items[:7]]
        for sequence in (("가방", "나무", "하늘"), ("apple", "Zoo"), ("2", "10")):
            indices = [ordered.index(n) for n in sequence]
            self.assertEqual(indices, sorted(indices))
        verify(ordered)
        actions[1].trigger()
        verify(list(reversed(names)))
        # Updating an existing item must move it ahead of more recently created items.
        old = w.store.notes()[-1]
        QTest.qWait(15)
        w.store.save(old["id"], old["revision"], old["title"], "수정됨")
        w.store.name_folder("수정한 폴더", w.store.folders()[0]["id"])
        w.show_library()
        self.assertEqual(groups()[0][1]["name"], "수정한 폴더")
        self.assertEqual(w.drafts[0]["id"], old["id"])
        actions[0].trigger()
        self.stop()
        self.start()
        self.assertTrue(self.win.sort_button.menu().actions()[0].isChecked())

    def test_nested_folder_drag_ghost_rename_and_up(self):
        w = self.win
        parent = w.store.name_folder("상위")
        source_id = w.store.name_folder("옮길 폴더")
        child_id = w.store.name_folder("하위", parent_id=source_id)
        w.store.save(None, None, "폴더 속 메모", "본문", folder_id=source_id)
        w.show_library()
        grid = w.note_list

        def find(kind, key):
            return next(grid.item(i) for i in range(grid.count())
                        if grid.item(i).data(grid.kind_role) == kind
                        and grid.item(i).data(Qt.UserRole)["id"] == key)

        def drag_to(destination):
            source = find("folder", source_id)
            start = grid.visualItemRect(source).center()
            end = grid.visualItemRect(destination).center()
            received = []
            def deliver(drag, actions):
                image = drag.pixmap().toImage()
                self.assertFalse(image.isNull())
                # Even opaque icon pixels must become translucent in the drag image.
                maximum = max(image.pixelColor(x, y).alpha() for x in range(0, image.width(), 4)
                              for y in range(0, image.height(), 4))
                self.assertTrue(100 <= maximum <= 150)
                self.assertTrue(grid.visualItemRect(source).translated(-grid.visualItemRect(source).topLeft())
                                .contains(drag.hotSpot()))
                for event_type in (QDragEnterEvent, QDragMoveEvent, QDropEvent):
                    class LocalEvent(event_type):
                        def source(self):
                            return grid
                    event = LocalEvent(QPointF(end), actions, drag.mimeData(), Qt.LeftButton, Qt.NoModifier)
                    QApplication.sendEvent(grid.viewport(), event)
                    received.append(event.isAccepted())
                return Qt.MoveAction
            with patch.object(QDrag, "exec", new=deliver):
                QTest.mousePress(grid.viewport(), Qt.LeftButton, pos=start)
                QTest.mouseMove(grid.viewport(), start + QPoint(32, 0))
                QTest.mouseRelease(grid.viewport(), Qt.LeftButton, pos=start + QPoint(32, 0))
            self.assertEqual(received, [True, True, True])

        drag_to(find("folder", parent))
        self.assertEqual(w.store.folder(source_id)["parent_id"], parent)
        w.open_card(find("folder", parent))
        w.open_card(find("folder", source_id))
        with patch.object(QInputDialog, "getText", return_value=("추가", True)):
            w.new_folder.click()
        self.assertEqual(w.folder_id, source_id)
        self.assertEqual([grid.item(i).data(grid.kind_role) for i in range(grid.count())],
                         ["parent", "folder", "folder", "note"])
        target = find("folder", child_id)
        def rename():
            menu = self.app.activePopupWidget()
            menu.setActiveAction(next(action for action in menu.actions() if action.text() == "이름 변경"))
            QTest.keyClick(menu, Qt.Key_Return)
        QTimer.singleShot(0, rename)
        with patch.object(QInputDialog, "getText", return_value=("새 이름", True)):
            w.card_menu(grid.visualItemRect(target).center())
        self.assertEqual(w.store.folder(child_id)["name"], "새 이름")
        w.open_card(find("parent", parent))
        drag_to(find("parent", None))
        self.assertIsNone(w.store.folder(source_id)["parent_id"])
        self.assertEqual(w.store.folder(child_id)["parent_id"], source_id)
        self.assertEqual(w.store.notes(source_id)[0]["body"], "본문")

    def test_side_buttons_replay_history_and_discard_forward_branch(self):
        w = self.win
        folder = w.store.name_folder("수업")
        w.show_library()
        w.open_card(w.note_list.item(0))
        w.open_editor(None)
        w.body_input.setPlainText("저장 직전")
        QTest.mouseClick(w.body_input.viewport(), Qt.BackButton)
        self.assertIs(w.pages.currentWidget(), w.library)
        self.assertEqual(w.folder_id, folder)
        note_id = w.drafts[0]["id"]
        QTest.mouseClick(w.note_list.viewport(), Qt.ForwardButton)
        self.assertIs(w.pages.currentWidget(), w.editor)
        self.assertEqual(w.note_id, note_id)
        self.assertEqual(w.body_input.toPlainText(), "저장 직전")
        w.calendar_button.click()
        QTest.mouseClick(w.calendar_page, Qt.BackButton)
        self.assertIs(w.pages.currentWidget(), w.editor)
        QTest.mouseClick(w.body_input.viewport(), Qt.BackButton)
        QTest.mouseClick(w.note_list.viewport(), Qt.BackButton)
        self.assertIsNone(w.folder_id)
        QTest.mouseClick(w.note_list.viewport(), Qt.ForwardButton)
        self.assertEqual(w.folder_id, folder)
        w.calendar_button.click()
        QTest.mouseClick(w.calendar_page, Qt.ForwardButton)
        self.assertIs(w.pages.currentWidget(), w.calendar_page)
        QTest.mouseClick(w.calendar_page, Qt.BackButton)
        self.assertIs(w.pages.currentWidget(), w.library)
        self.assertEqual(w.folder_id, folder)

    def test_rename_note_from_menu_keeps_body_and_folds(self):
        w = self.win
        key, revision = w.store.save(None, None, "처음", "한 줄\n다음 줄", folds=[(0, 1, True)])
        w.show_library()
        item = w.note_list.item(0)
        def choose():
            menu = self.app.activePopupWidget()
            menu.setActiveAction(next(a for a in menu.actions() if a.text() == "이름 변경"))
            QTest.keyClick(menu, Qt.Key_Return)
        QTimer.singleShot(0, choose)
        with patch.object(QInputDialog, "getText", return_value=("바꾼 제목", True)):
            w.card_menu(w.note_list.visualItemRect(item).center())
        saved = w.store.note(key)
        self.assertEqual((saved["title"], saved["body"]), ("바꾼 제목", "한 줄\n다음 줄"))
        self.assertEqual(tuple(w.store.fold_ranges(key, revision + 1)[0]), (0, 1, 1))

    def click_grid(self, index, modifier=Qt.NoModifier):
        grid = self.win.note_list
        item = grid.item(index)
        grid.scrollToItem(item)
        self.app.processEvents()
        QTest.mouseClick(grid.viewport(), Qt.LeftButton, modifier, grid.visualItemRect(item).center())

    def test_breadcrumb_jump_and_sort_direction_per_field(self):
        w = self.win
        top = w.store.name_folder("대학교")
        year = w.store.name_folder("2학년", parent_id=top)
        term = w.store.name_folder("기말고사", parent_id=year)
        w.go_folder(term)
        self.app.processEvents()
        links = w.breadcrumbs.findChildren(QPushButton)
        self.assertEqual([button.text() for button in links if button.isVisible()],
                         ["내 메모", "대학교", "2학년", "기말고사"])
        QTest.mouseClick(next(b for b in links if b.text() == "대학교"), Qt.LeftButton)
        self.assertEqual(w.folder_id, top)
        w.go_folder(None)
        for name in ("M", "A", "Z"):
            w.store.name_folder(name)
        w.store.set_pinned("folder", top, True)
        w.change_sort("name")
        menu = w.sort_button.menu()
        next(a for a in menu.actions() if a.text() == "내림차순").trigger()
        grid = w.note_list
        self.assertEqual([grid.item(i).data(Qt.UserRole)["name"] for i in range(4)],
                         ["대학교", "Z", "M", "A"])
        w.change_sort("modified")
        next(a for a in menu.actions() if a.text() == "오름차순").trigger()
        self.assertFalse(w.descending)
        self.stop()
        self.start()
        self.assertFalse(self.win.descending)
        self.win.change_sort("name")
        self.assertTrue(self.win.descending)

    def test_ctrl_and_shift_select_delete_restore_empty(self):
        w = self.win
        w.store.name_folder("선택 폴더")
        for i in range(6):
            w.store.save(None, None, str(i), "")
        w.show_library()
        grid = w.note_list
        self.click_grid(0)
        self.click_grid(2, Qt.ControlModifier)
        self.assertEqual([grid.row(i) for i in grid.selectedItems()], [0, 2])
        self.click_grid(2, Qt.ControlModifier)
        self.assertEqual(len(grid.selectedItems()), 1)
        self.click_grid(0)
        self.click_grid(5, Qt.ShiftModifier)
        self.assertEqual(sorted(grid.row(i) for i in grid.selectedItems()), list(range(6)))
        QTest.keyClick(grid, Qt.Key_Delete)
        self.assertEqual(grid.count(), 3)
        w.trash_button.click()
        view = w.trash_page
        self.assertEqual(view.listing.topLevelItemCount(), 6)
        view.listing.selectAll()
        view.restore_button.click()
        self.assertEqual(view.listing.topLevelItemCount(), 0)
        w.notes_button.click()
        self.assertEqual(grid.count(), 9)
        self.click_grid(0)
        QTest.keyClick(grid, Qt.Key_Delete)
        w.trash_button.click()
        with patch.object(QMessageBox,"question",return_value=QMessageBox.No):
            view.empty_button.click()
        self.assertEqual(len(w.store.trash.entries()), 1)
        with patch.object(QMessageBox,"question",return_value=QMessageBox.Yes):
            view.empty_button.click()
        self.assertEqual(w.store.trash.entries(), [])

    def test_copy_paste_shortcuts_menu_and_fold_snapshot(self):
        w = self.win
        folder = w.store.name_folder("붙여넣기")
        key, rev = w.store.save(None,None,"접기","처음\n내용",folds=[(0,1,True)])
        w.show_library()
        grid = w.note_list
        self.click_grid(1)
        self.click_grid(2, Qt.ControlModifier)
        QTest.keyClick(grid, Qt.Key_C, Qt.ControlModifier)
        w.store.save(key,rev,"편집","수정한 내용")
        w.go_folder(folder)
        QTest.keyClick(grid, Qt.Key_V, Qt.ControlModifier)
        self.assertEqual(len(w.drafts), 2)
        saved = next(n for n in w.drafts if n["title"] == "접기")
        self.assertNotEqual(saved["id"], key)
        self.assertEqual(saved["body"], "처음\n내용")
        self.assertEqual(tuple(w.store.fold_ranges(saved["id"], saved["revision"])[0]), (0,1,1))
        self.choose_library_action(grid.visualItemRect(grid.item(1)).center(), "복사")
        self.choose_library_action(QPoint(2,2), "붙여넣기")
        self.assertEqual(len(w.drafts), 3)

    def test_copy_folder_tree_and_cut(self):
        w, grid, store = self.win, self.win.note_list, self.win.store
        root = store.name_folder("자료")
        child = store.name_folder("강의", parent_id=root)
        store.name_folder("빈 폴더", parent_id=child)
        key, _ = store.save(None, None, "필기", "A\nB", folder_id=child, folds=[(0, 1, True)])
        store.save_event("시험", "", "2026-12-14", source_note_id=key)
        w.show_library()
        self.choose_library_action(grid.visualItemRect(grid.item(0)).center(), "복사")
        QTest.keyClick(grid, Qt.Key_V, Qt.ControlModifier)
        clone = next(f["id"] for f in store.folders() if f["name"] == "자료 (2)")
        sub = store.folders(clone)[0]["id"]
        self.assertEqual(store.folders(sub)[0]["name"], "빈 폴더")
        copy = store.notes(sub)[0]
        self.assertNotEqual(copy["id"], key)
        self.assertEqual(tuple(store.fold_ranges(copy["id"], 1)[0]), (0, 1, 1))
        self.assertEqual(len(store.events_on("2026-12-14")), 1)
        w.change_sort("name")
        self.click_grid(0)
        QTest.keyClick(grid, Qt.Key_X, Qt.ControlModifier)
        w.go_folder(child)
        QTest.keyClick(grid, Qt.Key_V, Qt.ControlModifier)
        self.assertIsNone(store.folder(root)["parent_id"])
        self.assertIn("하위", w.status.text())
        w.go_folder(clone)
        QTest.keyClick(grid, Qt.Key_V, Qt.ControlModifier)
        self.assertEqual(store.folder(root)["parent_id"], clone)
        self.assertFalse(w.clipboard_cards)
        w.go_folder(child)
        self.choose_library_action(grid.visualItemRect(grid.item(2)).center(), "잘라내기")
        w.go_folder(None)
        self.choose_library_action(QPoint(2, 2), "붙여넣기")
        self.assertIsNone(store.note_folder(key))
        self.assertEqual(store.events_on("2026-12-14")[0]["source_note_id"], key)

    def test_cut_conflict_rolls_back_all_and_can_retry(self):
        w = self.win
        store = w.store
        a = store.name_folder("A")
        b = store.name_folder("B")
        destination = store.name_folder("대상")
        conflict = store.name_folder("B", parent_id=destination)
        w.clipboard_cards = [("folder", dict(store.folder(k))) for k in (a, b)]
        w.cutting = True
        w.go_folder(destination)
        w.paste_cards()
        self.assertIsNone(store.folder(a)["parent_id"])
        self.assertIsNone(store.folder(b)["parent_id"])
        self.assertTrue(w.cutting)
        store.name_folder("이전 B", conflict)
        w.paste_cards()
        self.assertEqual(store.folder(a)["parent_id"], destination)
        self.assertEqual(store.folder(b)["parent_id"], destination)
        self.assertFalse(w.clipboard_cards)
