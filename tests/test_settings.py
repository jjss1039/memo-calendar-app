"""백업 설정 화면, 양쪽 패널의 저장 대기 입력 및 복원 후 상태 초기화."""

from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from PySide6.QtCore import QPointF, QRect, Qt, QTimer
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QFileDialog, QMessageBox

from note_calendar.settings import SettingsDialog
from note_calendar.window import MainWindow


class SettingsTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "개인.db"
        self.archive = self.path.with_suffix(".ncb")
        self.start()

    def start(self):
        self.w = MainWindow(self.path)
        self.w.show()
        self.app.processEvents()

    def tearDown(self):
        if self.w.isVisible():
            self.w.close()

    def test_split_size_does_not_replace_single_width_or_trigger_backup(self):
        self.w.resize(675, 520)
        self.w.open_companion()
        self.w.resize(1000, 570)
        self.assertTrue(self.w.close())
        self.start()
        self.assertIsNone(self.w.companion)
        self.assertEqual((self.w.width(), self.w.height()), (675, 570))
        with patch.object(self.w, "screen") as screen:
            screen.return_value.availableGeometry.return_value = QRect(0, 0, 1600, 900)
            self.w.open_companion()
            self.assertEqual(self.w.width(), 1000)
            self.w.close_companion()
            self.assertEqual(self.w.width(), 675)
        self.w.resize(710, 525)
        self.assertTrue(self.w.close())
        self.start()
        self.assertEqual((self.w.width(), self.w.height()), (710, 525))
        self.assertEqual(len(self.w.backups.history()), 1)

    def test_manual_settings_and_both_panes_restore(self):
        w = self.w
        w.show_calendar()
        w.open_companion()
        right = w.companion
        right.create_note()
        right.title_input.setText("저장 전")
        body = right.body_input
        body.setPlainText("강의 일정\n시험")
        body.selectAll()
        right.tools.formats.bold.click()
        body.fold_selection()
        right.tools.pen_mode.click()
        right.tools.pens.tools["marker"].click()
        body.ink.begin(QPointF(14, 24))
        body.ink.extend(QPointF(60, 24))
        body.ink.finish()
        seen = []

        def save():
            dialog = self.app.activeModalWidget()
            dialog.auto.setChecked(False)
            dialog.save_button.click()
            seen.append(dialog.listing.topLevelItemCount())
            dialog.close()

        with patch.object(QFileDialog, "getSaveFileName", return_value=(str(self.archive), "")), \
                patch.object(QMessageBox, "information"):
            QTimer.singleShot(0, save)
            w.settings_button.click()
        self.assertEqual(seen, [1])
        self.assertFalse(right.dirty)
        self.assertTrue(self.archive.is_file())
        key = right.note_id
        right.title_input.setText("변경 후")
        w.backups.set_enabled(True)
        w.flush_editor()
        right.flush_editor()
        dialog = SettingsDialog(w)
        dialog.show()

        def accept():
            box = self.app.activeModalWidget()
            seen.extend([box.windowTitle(), box.defaultButton().text()])
            next(button for button in box.buttons() if button.text() == "복원하기").click()

        with patch.object(QFileDialog, "getOpenFileName", return_value=(str(self.archive), "")), \
                patch.object(QMessageBox, "information"):
            QTimer.singleShot(0, accept)
            dialog.restore_button.click()
        self.assertEqual(seen[1:], ["데이터 복원", "취소"])
        self.assertFalse(dialog.auto.isChecked())
        self.assertEqual(dialog.listing.topLevelItemCount(), 2)
        self.assertIsNone(w.companion)
        self.assertIs(w.pages.currentWidget(), w.library)
        self.assertEqual(len(w.history), 1)
        dialog.close()
        QTest.qWait(500)
        self.assertEqual(w.store.note(key)["title"], "저장 전")
        w.open_recent(0)
        self.assertEqual(w.note_id, key)
        self.assertTrue(w.body_input.document().begin().begin().fragment().charFormat().font().bold())
        self.assertEqual(w.body_input.fold_ranges(), [(0, 1, True)])
        self.assertEqual(w.body_input.ink.strokes[0].color.alpha(), 100)
        self.assertTrue(w.close())
        self.start()
        self.assertFalse(self.w.backups.enabled)
        self.assertEqual(len(self.w.backups.history()), 2)

    def test_auto_close_only_changed_and_reopen(self):
        self.w.create_note()
        self.w.body_input.setPlainText("종료 직전")
        self.w.close()
        self.start()
        first, = self.w.backups.history()
        self.assertEqual(first.kind, "auto")
        with self.w.backups.verified(first.path) as (_, db):
            self.assertEqual(db.execute("SELECT body FROM notes ORDER BY id DESC").fetchone()[0], "종료 직전")
        self.w.close()
        self.start()
        self.assertEqual(self.w.backups.history(), [first])
        self.w.store.save_event("추가", "일정", "2026-12-15")
        self.w.close()
        self.start()
        self.assertEqual(len(self.w.backups.history()), 2)

    def test_failure_and_cancel_keep_current_editor(self):
        w = self.w
        w.backups.manual(self.archive)
        w.create_note()
        w.body_input.setPlainText("기존 본문")
        self.assertTrue(w.flush_editor())
        dialog = SettingsDialog(w)
        with patch.object(dialog, "confirm_restore", return_value=False):
            dialog.restore_file(self.archive)
        self.assertEqual(len(w.backups.history()), 1)
        with patch.object(dialog, "confirm_restore", return_value=True), \
                patch.object(w.backups, "_create", side_effect=OSError("쓰기 실패")), \
                patch.object(QMessageBox, "warning") as warning:
            dialog.restore_file(self.archive)
            warning.assert_called_once()
        self.assertEqual(w.body_input.toPlainText(), "기존 본문")
        self.assertEqual(w.store.note(w.note_id)["body"], "기존 본문")
        self.assertIs(w.pages.currentWidget(), w.editor)
        with patch.object(w.backups, "auto", side_effect=OSError("쓰기 실패")), \
                patch.object(QMessageBox, "question", return_value=QMessageBox.No):
            self.assertFalse(w.close())
        self.assertTrue(w.isVisible())
