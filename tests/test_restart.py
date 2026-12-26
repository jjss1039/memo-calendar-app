"""Launch independent processes with a disposable Windows user-data directory."""

import os
import subprocess
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory


class RestartTests(unittest.TestCase):
    startup = """
from PySide6.QtWidgets import QApplication
from note_calendar.window import MainWindow
app = QApplication([])
window = MainWindow()
window.show()
app.processEvents()
"""

    def test_window_size_after_relaunch(self):
        self.relaunch("""
window.resize(723, 533)
assert window.close()
""", """
assert (window.width(), window.height()) == (723, 533), window.size()
assert not window.isMaximized()
assert window.close()
""")

    def test_maximized_window_keeps_normal_size(self):
        self.relaunch("""
window.resize(720, 510)
window.showMaximized()
app.processEvents()
assert window.close()
""", """
assert window.isMaximized()
window.showNormal()
app.processEvents()
assert (window.width(), window.height()) == (720, 510), window.size()
assert window.close()
""")

    def test_rich_body_and_fold_after_relaunch(self):
        write = """
from PySide6.QtCore import Qt
from PySide6.QtGui import QColor
window.create_note()
body = window.body_input
window.title_input.setText("3.0")
body.set_note("발표 전 확인\\n점검 내용\\n제출", [(0, 1, True)])
body.setTextCursor(body.document().find("확인"))
tools = window.tools.formats
tools.set_size("22")
tools.bold.click()
tools.strike.click()
tools.underline.click()
tools.change("setForeground", QColor("#146bc2"))
tools.paragraph(alignment=Qt.AlignHCenter, spacing=175)
assert window.close()
"""
        read = """
from PySide6.QtCore import Qt
window.open_recent(0)
body = window.body_input
assert body.toPlainText() == "발표 전 확인\\n점검 내용\\n제출"
assert body.fold_ranges() == [(0, 1, True)]
body.setTextCursor(body.document().find("확인"))
assert body.fontPointSize() == 22
assert body.currentFont().bold() and body.currentFont().underline() and body.currentFont().strikeOut()
assert body.textColor().name() == "#146bc2"
assert body.alignment() == Qt.AlignHCenter
assert body.textCursor().blockFormat().lineHeight() == 175
assert window.close()
"""
        self.relaunch(write, read)

    def test_ink_only_close_and_relaunch(self):
        write = """
from PySide6.QtCore import QPointF
window.create_note()
window.tools.pen_mode.click()
ink = window.body_input.ink
window.tools.pens.tools["marker"].click()
window.tools.pens.choose("#00a6cb")
ink.begin(QPointF(30, 60))
ink.extend(QPointF(260, 60))
ink.finish()
window.tools.pens.set_eraser(False)
ink.begin(QPointF(150, 60))
ink.finish()
assert window.close()
"""
        read = """
from PySide6.QtCore import QPointF
window.open_recent(0)
ink = window.body_input.ink
stroke, = ink.strokes
assert stroke.color.name() == "#00a6cb" and stroke.color.alpha() == 100
assert stroke.path.contains(QPointF(50, 60 - ink.top(stroke)))
assert not stroke.path.contains(QPointF(150, 60 - ink.top(stroke)))
assert window.body_input.zoom == 100
assert window.close()
"""
        self.relaunch(write, read)

    def test_close_before_timer_then_relaunch(self):
        write = """
window.open_editor(None)
window.title_input.setText("종료 직전")
window.body_input.setPlainText("첫 줄\\n마지막 글자 끝")
assert window.autosave.isActive()
assert window.close()
"""
        read = """
saved, = [note for note in window.drafts if note["title"] == "종료 직전"]
window.open_editor(saved)
assert window.body_input.toPlainText() == "첫 줄\\n마지막 글자 끝"
assert window.close()
"""
        self.relaunch(write, read)

    def test_moved_event_visible_only_on_new_date_after_relaunch(self):
        write = """
store = window.store
store.save_event("보고서 준비", "", "2026-12-15", color="#2049ae")
store.set_event_completed(store.events_on("2026-12-15")[0], True)
event, = store.events_on("2026-12-15")
store.save_event("보고서 제출", "표 확인\\n최종본", "2026-12-16", event)
assert window.close()
"""
        read = """
from PySide6.QtCore import QDate, Qt
window.calendar_button.click()
agenda = window.agenda
agenda.calendar.setSelectedDate(QDate(2026, 12, 15))
assert agenda.list.count() == 1
agenda.show_day()
assert agenda.list.count() == 0
agenda.calendar.setSelectedDate(QDate(2026, 12, 16))
assert agenda.calendar.marks(QDate(2026, 12, 16)) == ["#2049ae"]
assert agenda.list.count() == 1
item = agenda.list.item(0)
assert item.data(Qt.UserRole)["completed"] == 1
assert item.text() == "보고서 제출\\n표 확인\\n최종본"
assert item.data(Qt.ItemDataRole.UserRole)["description"] == "표 확인\\n최종본"
assert window.close()
"""
        self.relaunch(write, read)

    def relaunch(self, write, read):
        with TemporaryDirectory() as directory:
            env = dict(os.environ, LOCALAPPDATA=directory)
            for action in (write, read):
                subprocess.run([sys.executable, "-X", "utf8", "-c", self.startup + action],
                               env=env, cwd=Path(__file__).resolve().parents[1],
                               check=True, timeout=20)
