"""삭제한 카드 단위로 원래 위치와 하위 항목을 SQLite에 보관한다."""

import json
import sqlite3


class Trash:
    days = 30

    def __init__(self, store):
        self.store = store
        self.db = store.db
        self.db.execute("""CREATE TABLE IF NOT EXISTS trash (
            id INTEGER PRIMARY KEY AUTOINCREMENT, kind TEXT NOT NULL, name TEXT NOT NULL,
            original_path TEXT NOT NULL, parent_id INTEGER, contents TEXT NOT NULL,
            deleted_at INTEGER NOT NULL DEFAULT (unixepoch()))""")
        self._expire()

    def _expire(self):
        self.db.execute("DELETE FROM trash WHERE deleted_at <= unixepoch() - ?", (self.days * 86400,))

    def entries(self):
        with self.db:
            self._expire()
            return self.db.execute("""SELECT id,kind,name,original_path,deleted_at
                FROM trash ORDER BY id DESC""").fetchall()

    def empty(self):
        with self.db:
            self.db.execute("DELETE FROM trash")

    def move(self, cards):
        with self.db:
            self.db.execute("BEGIN IMMEDIATE")
            checked = self.store.checked_cards(cards)
            for kind, row in list(self.store.top_level_cards(checked)):
                self._archive(kind, row)

    def _archive(self, kind, row):
        key = row["id"]
        folders = []
        if kind == "folder":
            parent = row["parent_id"]
            name = row["name"]
            folders = [dict(row)]
            folders.extend(dict(r) for r in self.db.execute("""WITH RECURSIVE children AS (
                SELECT * FROM folders WHERE parent_id=? UNION ALL
                SELECT f.* FROM folders f JOIN children c ON c.id=f.parent_id)
                SELECT * FROM children""", (key,)))
            notes = [dict(n, folder_id=f["id"]) for f in folders for n in self.store.notes(f["id"])]
        else:
            parent = self.store.note_folder(key)
            name = row["title"].strip() or "제목 없는 메모"
            notes = [dict(row, folder_id=parent)]
        for note in notes:
            note["folds"] = [tuple(r) for r in self.store.fold_ranges(note["id"], note["revision"])]
            note["events"] = [r[0] for r in self.db.execute(
                "SELECT id FROM events WHERE source_note_id=?", (note["id"],))]
        path = " > ".join(title for _, title in self.store.folder_path(parent))
        data = json.dumps({"folders": folders, "notes": notes}, ensure_ascii=False)
        self.db.execute("""INSERT INTO trash(kind,name,original_path,parent_id,contents)
            VALUES (?,?,?,?,?)""", (kind, name, path, parent, data))
        self.db.executemany("DELETE FROM notes WHERE id=?", [(n["id"],) for n in notes])
        self.db.executemany("DELETE FROM folders WHERE id=?", [(f["id"],) for f in reversed(folders)])
        self.store.touch_folder(parent)

    def restore(self, ids):
        # Parents deleted after their children should be available before restoring the children.
        with self.db:
            self.db.execute("BEGIN IMMEDIATE")
            self._expire()
            for key in sorted(set(ids), reverse=True):
                entry = self.db.execute("SELECT * FROM trash WHERE id=?", (key,)).fetchone()
                if entry is None:
                    raise sqlite3.DatabaseError("휴지통이 변경됐습니다. 목록을 다시 열어 주세요.")
                parent = entry["parent_id"]
                if self.store.folder(parent) is None:
                    parent = None
                data = json.loads(entry["contents"])
                if data["folders"]:
                    root = data["folders"][0]
                    root["parent_id"] = parent
                    root["name"] = self._available_name(parent, root["name"])
                else:
                    data["notes"][0]["folder_id"] = parent
                self.db.executemany("""INSERT INTO folders(id,name,parent_id,updated_at,pinned)
                    VALUES (:id,:name,:parent_id,:updated_at,:pinned)""", data["folders"])
                for note in data["notes"]:
                    self._restore_note(note)
                self.store.touch_folder(parent)
                self.db.execute("DELETE FROM trash WHERE id=?", (key,))

    def _available_name(self, parent, name):
        candidate = name
        suffix = 2
        while self.db.execute("SELECT 1 FROM folders WHERE parent_id IS ? AND name=?",
                              (parent, candidate)).fetchone():
            candidate = f"{name} ({suffix})"
            suffix += 1
        return candidate

    def _restore_note(self, note):
        # Advance the revision so an editor open before deletion cannot overwrite the restored note.
        note["revision"] += 1
        self.db.execute("""INSERT INTO notes(id,title,body,created_at,updated_at,revision,pinned)
            VALUES (:id,:title,:body,:created_at,:updated_at,:revision,:pinned)""", note)
        self.store.place_note(note["id"], note["folder_id"])
        self.db.executemany("INSERT INTO folds VALUES (?,?,?,?,?)",
                            [(note["id"], note["revision"], *r) for r in note["folds"]])
        self.db.executemany("UPDATE events SET source_note_id=? WHERE id=? AND source_note_id IS NULL",
                            [(note["id"], event_id) for event_id in note["events"]])
