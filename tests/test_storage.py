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

    def test_upgrade_category_database_preserves_organizer_and_events(self):
        store = self.store
        folder = store.name_folder("과제")
        note_id, revision = store.save(None, None, "보고서", "개요\n본문", folder_id=folder,
                                       folds=[(0, 1, True)])
        store.save_event("제출", "메모 원문", "2026-12-16", source_note_id=note_id)
        original = dict(store.notes(folder)[0])
        with store.db:
            store.db.execute("CREATE TABLE categories(id INTEGER PRIMARY KEY, name, color)")
            store.db.execute("INSERT INTO categories VALUES (1, '수업', '#112233')")
            store.db.execute("ALTER TABLE notes ADD COLUMN category_id INTEGER REFERENCES categories(id)")
            store.db.execute("UPDATE notes SET category_id=1")
            store.db.execute("CREATE TEMP TABLE old_links AS SELECT * FROM placements")
            store.db.execute("DROP TABLE placements")
            store.db.execute("DROP TABLE folders")
            store.db.execute("CREATE TABLE folders(id INTEGER PRIMARY KEY, name TEXT UNIQUE)")
            store.db.execute("INSERT INTO folders VALUES (?, '과제')", (folder,))
            store.db.execute("""CREATE TABLE placements(note_id INTEGER PRIMARY KEY REFERENCES notes(id),
                folder_id INTEGER REFERENCES folders(id))""")
            store.db.execute("INSERT INTO placements SELECT * FROM old_links")
            store.db.execute("PRAGMA user_version=3")
        migrated = self.connect()
        self.assertNotIn("categories", [r[0] for r in migrated.db.execute(
            "SELECT name FROM sqlite_master WHERE type='table'")])
        self.assertEqual(dict(migrated.notes(folder)[0]), original)
        self.assertEqual(migrated.recent_notes()[0]["id"], note_id)
        self.assertEqual(tuple(migrated.fold_ranges(note_id, revision)[0]), (0, 1, 1))
        self.assertEqual(migrated.events_on("2026-12-16")[0]["source_note_id"], note_id)
        self.assertEqual(migrated.folders()[0]["updated_at"], original["updated_at"])
        self.assertEqual(migrated.db.execute("PRAGMA foreign_key_check").fetchall(), [])
        self.assertEqual(dict(self.connect().notes(folder)[0]), original)

    def test_stale_window_cannot_overwrite_or_delete_newer_version(self):
        note = self.store.notes()[0]
        other = self.connect()
        args = note["id"], note["revision"]
        other.save(*args, "최신 제목", "다른 창에서 저장")
        with self.assertRaises(sqlite3.DatabaseError):
            self.store.save(*args, "이전 제목", "")
        with self.assertRaises(sqlite3.DatabaseError):
            self.store.delete(*args)
        self.assertEqual(other.notes()[0]["body"], "다른 창에서 저장")

    def test_folder_tree_constraints_and_trash_restore(self):
        store = self.store
        top = store.name_folder("자료")
        middle = store.name_folder("주간", parent_id=top)
        leaf = store.name_folder("자료", parent_id=middle)
        note, _ = store.save(None, None, "보고서", "내용", folder_id=middle)
        for target in (top, middle, leaf):
            with self.assertRaises(ValueError):
                store.move_folder(top, target)
        store.delete_folder(store.folder(middle))
        self.assertIsNone(store.folder(leaf))
        self.assertIsNone(store.note(note))
        restored = self.connect()
        entry, = restored.trash.entries()
        restored.name_folder("주간", parent_id=top)
        restored.trash.restore([entry["id"]])
        self.assertEqual(restored.folder(middle)["name"], "주간 (2)")
        self.assertEqual(restored.folder(leaf)["parent_id"], middle)
        self.assertEqual(restored.notes(middle)[0]["id"], note)
        self.assertEqual(restored.db.execute("PRAGMA foreign_key_check").fetchall(), [])

    def test_restore_missing_parent_expire_and_empty(self):
        store = self.store
        parent = store.name_folder("부모")
        child = store.name_folder("자식", parent_id=parent)
        key, rev = store.save(None, None, "메모", "보존\n본문", folder_id=parent, folds=[(0,1,True)])
        store.save_event("일정", "", "2026-12-16", source_note_id=key)
        store.set_pinned("note", key, True)
        store.trash.move([("note", store.note(key)), ("folder", store.folder(child))])
        items = store.trash.entries()
        store.delete_folder(store.folder(parent))
        store.trash.restore([i["id"] for i in items])
        self.assertIsNone(store.note_folder(key))
        self.assertIsNone(store.folder(child)["parent_id"])
        self.assertTrue(store.note(key)["pinned"])
        self.assertEqual(tuple(store.fold_ranges(key, rev+1)[0]), (0,1,1))
        self.assertEqual(store.events_on("2026-12-16")[0]["source_note_id"], key)
        with store.db:
            store.db.execute("UPDATE trash SET deleted_at=unixepoch()-30*86400")
        store.delete(key, rev+1)
        reopened = self.connect()
        entry, = reopened.trash.entries()
        self.assertEqual(entry["name"], "메모")
        reopened.trash.empty()
        self.assertEqual(reopened.trash.entries(), [])
        self.assertIsNone(reopened.events_on("2026-12-16")[0]["source_note_id"])

    def test_trash_selected_descendants_once_and_restore_parents_first(self):
        s = self.store
        top = s.name_folder("자료")
        sub = s.name_folder("주차", parent_id=top)
        key, rev = s.save(None,None,"메모","내용",folder_id=sub)
        s.trash.move([("folder", s.folder(sub)), ("note", s.note(key)), ("folder", s.folder(top))])
        entry, = s.trash.entries()
        s.trash.restore([entry["id"]])
        s.delete(key, rev+1)
        s.delete_folder(s.folder(top))
        s.trash.restore([r["id"] for r in s.trash.entries()])
        self.assertEqual(s.note_folder(key), sub)
        self.assertEqual(s.folder(sub)["parent_id"], top)
        self.assertEqual(s.trash.entries(), [])
