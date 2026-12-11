import sqlite3
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from note_calendar.storage import Store


class StorageTests(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = Path(directory.name) / "notes.db"
        self.store = self.connect()

    def connect(self):
        store = Store(self.path)
        self.addCleanup(store.db.close)
        return store

    def test_deleted_examples_stay_deleted_on_reopen(self):
        for note in self.store.notes():
            self.store.delete(note["id"], note["revision"])
        self.assertEqual(self.connect().notes(), [])

    def test_duplicate_category_keeps_original_color(self):
        self.store.add_category("과제", "#112233")
        with self.assertRaises(sqlite3.IntegrityError):
            self.store.add_category(" 과제 ", "#445566")
        colors = [row["color"] for row in self.store.categories() if row["name"] == "과제"]
        self.assertEqual(colors, ["#112233"])

    def test_stale_window_cannot_overwrite_or_delete_newer_version(self):
        note = self.store.notes()[0]
        other = self.connect()
        args = note["id"], note["revision"]
        other.save(*args, "최신 제목", "다른 창에서 저장", note["category_id"])
        with self.assertRaises(sqlite3.DatabaseError):
            self.store.save(*args, "이전 제목", "", note["category_id"])
        with self.assertRaises(sqlite3.DatabaseError):
            self.store.delete(*args)
        self.assertEqual(other.notes()[0]["body"], "다른 창에서 저장")
