"""Launch independent processes with a disposable Windows user-data directory."""

import os
import subprocess
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory


class RestartTests(unittest.TestCase):
    def test_close_before_timer_then_relaunch(self):
        startup = """
from PySide6.QtWidgets import QApplication
from note_calendar.window import MainWindow
app = QApplication([])
window = MainWindow()
window.show()
app.processEvents()
"""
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
        with TemporaryDirectory() as directory:
            env = dict(os.environ, LOCALAPPDATA=directory)
            for action in (write, read):
                subprocess.run([sys.executable, "-X", "utf8", "-c", startup + action],
                               env=env, cwd=Path(__file__).resolve().parents[1],
                               check=True, timeout=20)
