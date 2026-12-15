"""개인용 SQLite 데이터베이스. 각 변경은 하나의 트랜잭션으로 저장한다."""

import os
import re
import sqlite3
from datetime import date
from pathlib import Path

from .trash import Trash


DEFAULT_EVENT_COLOR = "#17675c"


class Store:
    def __init__(self, path: Path | None = None):
        if path is None:
            path = Path(os.environ["LOCALAPPDATA"]) / "MemoCalendar" / "memo-calendar.db"
        self.path = path.resolve()
        path.parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(path, timeout=0.5)
        self.db.row_factory = sqlite3.Row
        self.db.create_function("casefold", 1, str.casefold, deterministic=True)
        try:
            self.db.execute("PRAGMA foreign_keys = ON")
            with self.db:
                self.db.execute("BEGIN IMMEDIATE")
                version = self.db.execute("PRAGMA user_version").fetchone()[0]
                if version == 0:
                    self.initialize()
                if version in (0, 1):
                    self.db.execute("""CREATE TABLE events (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        title TEXT NOT NULL CHECK(length(trim(title)) > 0),
                        description TEXT NOT NULL,
                        event_date TEXT NOT NULL,
                        legacy_start_time TEXT,
                        source_note_id INTEGER REFERENCES notes(id) ON DELETE SET NULL,
                        revision INTEGER NOT NULL DEFAULT 1)""")
                    self.db.execute("CREATE INDEX events_by_day ON events(event_date)")
                    self.db.execute("PRAGMA user_version = 3")
                elif version == 2:
                    # Preserve earlier user-entered times without requiring them on new events.
                    self.db.execute("DROP INDEX events_by_day")
                    self.db.execute("ALTER TABLE events ADD COLUMN legacy_start_time TEXT")
                    self.db.execute("UPDATE events SET legacy_start_time=start_time")
                    self.db.execute("ALTER TABLE events DROP COLUMN start_time")
                    self.db.execute("CREATE INDEX events_by_day ON events(event_date)")
                    self.db.execute("PRAGMA user_version = 3")
                elif version not in (3, 4, 5):
                    raise sqlite3.DatabaseError("지원하지 않는 데이터베이스 버전입니다.")
                if version in (1, 2, 3):
                    self.db.execute("ALTER TABLE notes DROP COLUMN category_id")
                    self.db.execute("DROP TABLE categories")
                fields = {r["name"] for r in self.db.execute("PRAGMA table_info(events)")}
                if "source_start" not in fields:
                    self.db.execute("ALTER TABLE events ADD COLUMN source_start INTEGER")
                if "source_text" not in fields:
                    self.db.execute("ALTER TABLE events ADD COLUMN source_text TEXT")
                    self.db.execute("UPDATE events SET source_text=description WHERE source_note_id IS NOT NULL")
                self.db.execute("CREATE INDEX IF NOT EXISTS events_by_source ON events(source_note_id)")
                if "color" not in fields:
                    self.db.execute(f"ALTER TABLE events ADD COLUMN color TEXT NOT NULL DEFAULT '{DEFAULT_EVENT_COLOR}'")
                if "completed" not in fields:
                    self.db.execute("""ALTER TABLE events ADD COLUMN completed
                        INTEGER NOT NULL DEFAULT 0 CHECK(completed IN (0,1))""")
                if not any(r["name"] == "rich_body" for r in self.db.execute("PRAGMA table_info(notes)")):
                    self.db.execute("ALTER TABLE notes ADD COLUMN rich_body TEXT")
                if not any(r["name"] == "ink" for r in self.db.execute("PRAGMA table_info(notes)")):
                    self.db.execute("ALTER TABLE notes ADD COLUMN ink TEXT")
                self.initialize_folders()
                for table in ("folders", "notes"):
                    fields = self.db.execute(f"PRAGMA table_info({table})")
                    if not any(field["name"] == "pinned" for field in fields):
                        self.db.execute(f"""ALTER TABLE {table} ADD COLUMN pinned
                            INTEGER NOT NULL DEFAULT 0 CHECK(pinned IN (0,1))""")
                self.db.execute("""CREATE TABLE IF NOT EXISTS recent_notes (
                    seq INTEGER PRIMARY KEY, note_id INTEGER NOT NULL UNIQUE
                    REFERENCES notes(id) ON DELETE CASCADE)""")
                self.db.execute("""CREATE TABLE IF NOT EXISTS folds (
                    note_id INTEGER NOT NULL REFERENCES notes(id) ON DELETE CASCADE,
                    revision INTEGER NOT NULL, first INTEGER NOT NULL, last INTEGER NOT NULL,
                    closed INTEGER NOT NULL, PRIMARY KEY(note_id,first))""")
                self.db.execute("PRAGMA user_version = 5")
                self.db.execute("""CREATE TABLE IF NOT EXISTS library_settings (
                    id INTEGER PRIMARY KEY CHECK(id=1),
                    sort_order TEXT NOT NULL CHECK(sort_order IN ('name','modified')))""")
                self.db.execute("""CREATE TABLE IF NOT EXISTS sort_directions (
                    field TEXT PRIMARY KEY, descending INTEGER NOT NULL CHECK(descending IN (0,1)))""")
                self.db.execute("""CREATE TABLE IF NOT EXISTS backup_settings (
                    id INTEGER PRIMARY KEY CHECK(id=1), enabled INTEGER NOT NULL CHECK(enabled IN (0,1)))""")
                self.db.execute("INSERT OR IGNORE INTO backup_settings VALUES (1,1)")
                self.trash = Trash(self)
        except Exception:
            self.db.close()
            raise

    def initialize_folders(self):
        columns = {r["name"] for r in self.db.execute("PRAGMA table_info(folders)")}
        if columns and "parent_id" not in columns:
            self.db.execute("ALTER TABLE folders RENAME TO old_folders")
            self.db.execute("ALTER TABLE placements RENAME TO old_placements")
        self.db.execute("""CREATE TABLE IF NOT EXISTS folders (
            id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL COLLATE NOCASE,
            parent_id INTEGER REFERENCES folders(id) DEFERRABLE INITIALLY DEFERRED,
            updated_at TEXT NOT NULL DEFAULT '')""")
        self.db.execute("""CREATE UNIQUE INDEX IF NOT EXISTS folder_names
            ON folders(COALESCE(parent_id,0), name COLLATE NOCASE)""")
        self.db.execute("""CREATE TABLE IF NOT EXISTS placements (
            note_id INTEGER PRIMARY KEY REFERENCES notes(id) ON DELETE CASCADE,
            folder_id INTEGER NOT NULL REFERENCES folders(id) ON DELETE CASCADE)""")
        if columns and "parent_id" not in columns:
            timestamp = "updated_at" if "updated_at" in columns else """COALESCE((
                SELECT MAX(n.updated_at) FROM old_placements p JOIN notes n ON n.id=p.note_id
                WHERE p.folder_id=old_folders.id), '')"""
            self.db.execute(f"""INSERT INTO folders(id,name,updated_at)
                SELECT id,name,{timestamp} FROM old_folders""")
            self.db.execute("INSERT INTO placements SELECT note_id,folder_id FROM old_placements")
            self.db.execute("DROP TABLE old_placements")
            self.db.execute("DROP TABLE old_folders")

    def initialize(self):
        self.db.execute("""CREATE TABLE notes (
            id INTEGER PRIMARY KEY AUTOINCREMENT, title TEXT NOT NULL, body TEXT NOT NULL,
            created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now')),
            updated_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now')),
            revision INTEGER NOT NULL DEFAULT 1)""")
        self.db.executemany("INSERT INTO notes(title,body) VALUES (?,?)", (
            ("주말에 읽을 책", "도서관에 들르면 읽고 싶은 책을 골라 두기."),
            ("발표 자료 점검", "팀 발표 전에 확인할 것\n자료 출처를 정리하고 발표 순서를 맞춰 보기."),
        ))

    def sort_order(self):
        row = self.db.execute("SELECT sort_order FROM library_settings WHERE id=1").fetchone()
        return row[0] if row else "modified"

    def sort_descending(self, field):
        row = self.db.execute("SELECT descending FROM sort_directions WHERE field=?", (field,)).fetchone()
        return bool(row[0]) if row else field == "modified"

    def set_direction(self, field, descending):
        with self.db:
            self.db.execute("INSERT OR REPLACE INTO sort_directions VALUES (?,?)", (field, descending))

    def set_pinned(self, kind, key, pinned):
        self.pin_cards([(kind, key)], pinned)

    def pin_cards(self, keys, pinned):
        with self.db:
            for kind, key in keys:
                table = {"folder": "folders", "note": "notes"}[kind]
                cursor = self.db.execute(f"UPDATE {table} SET pinned=? WHERE id=?", (pinned, key))
                if not cursor.rowcount:
                    raise sqlite3.DatabaseError("이미 삭제된 항목입니다.")

    def set_sort_order(self, order):
        with self.db:
            self.db.execute("INSERT OR REPLACE INTO library_settings VALUES (1, ?)", (order,))

    def event_source(self, event_id):
        return self.db.execute("""SELECT notes.* FROM events
            JOIN notes ON notes.id=events.source_note_id WHERE events.id=?""", (event_id,)).fetchone()

    def event_links(self, note_id):
        return self.db.execute("""SELECT id,event_date,title,source_start,COALESCE(source_text,description) AS source_text
            FROM events WHERE source_note_id=? ORDER BY id""", (note_id,)).fetchall()

    def linked_event_date(self, note_id, event_id):
        row = self.db.execute("SELECT event_date FROM events WHERE id=? AND source_note_id=?",
                              (event_id, note_id)).fetchone()
        return row["event_date"] if row else None

    def events_on(self, day):
        return self.db.execute("""SELECT * FROM events WHERE event_date=?
            ORDER BY id""", (day,)).fetchall()

    def events_in_month(self, year, month):
        prefix = f"{year:04d}-{month:02d}-"
        return self.db.execute("""SELECT * FROM events WHERE event_date BETWEEN ? AND ?
            ORDER BY event_date, id""", (prefix + "01", prefix + "31")).fetchall()

    def event_days(self):
        return {row[0] for row in self.db.execute("SELECT DISTINCT event_date FROM events")}

    def event_colors(self):
        colors = {}
        for day, color in self.db.execute("SELECT event_date,color FROM events ORDER BY event_date,id"):
            marks = colors.setdefault(day, [])
            if len(marks) < 3:
                marks.append(color)
        return colors

    def set_event_completed(self, original, completed):
        with self.db:
            cursor = self.db.execute("""UPDATE events SET completed=?,revision=revision+1
                WHERE id=? AND revision=?""", (completed, original["id"], original["revision"]))
            self.check_event_revision(cursor)

    def save_event(self, title, description, day, original=None, *, source_note_id=None, color=None,
                   source_start=None, source_text=None):
        title = title.strip()
        if not title:
            raise ValueError("일정 제목을 입력해 주세요.")
        try:
            if date.fromisoformat(day).isoformat() != day:
                raise ValueError
        except ValueError:
            raise ValueError("올바른 날짜를 선택해 주세요.") from None
        if color is None:
            color = original["color"] if original else DEFAULT_EVENT_COLOR
        if not re.fullmatch(r"#[0-9a-fA-F]{6}", color):
            raise ValueError("올바른 색상을 선택해 주세요.")
        values = (title, description, day, color)
        with self.db:
            if original is None:
                if source_note_id is not None and source_text is None:
                    source_text = description
                return self.db.execute("""INSERT INTO events(
                    title,description,event_date,color,source_note_id,source_start,source_text)
                    VALUES (?,?,?,?,?,?,?)""", (*values, source_note_id, source_start, source_text)).lastrowid
            cursor = self.db.execute("""UPDATE events SET title=?,description=?,event_date=?,color=?,
                revision=revision+1 WHERE id=? AND revision=?""",
                (*values, original["id"], original["revision"]))
            self.check_event_revision(cursor)
            return original["id"]

    def delete_event(self, original):
        with self.db:
            cursor = self.db.execute("DELETE FROM events WHERE id=? AND revision=?",
                                     (original["id"], original["revision"]))
            self.check_event_revision(cursor)

    @staticmethod
    def check_event_revision(cursor):
        if not cursor.rowcount:
            raise sqlite3.DatabaseError("다른 창에서 변경한 일정입니다. 목록을 다시 열어 확인해 주세요.")

    def folders(self, parent_id=None):
        return self.db.execute("SELECT * FROM folders WHERE parent_id IS ? ORDER BY name",
                               (parent_id,)).fetchall()

    def search_names(self, folder_id, query):
        # NULL represents the library root. Only fetch bodies for matching notes.
        scope = """WITH RECURSIVE scope(id) AS (
            SELECT ? UNION ALL
            SELECT f.id FROM folders f JOIN scope ON f.parent_id IS scope.id
        ) """
        args = (folder_id, query.casefold())
        folders = self.db.execute(scope + """
            SELECT f.* FROM folders f JOIN scope ON f.parent_id IS scope.id
            WHERE instr(casefold(f.name), ?) > 0""", args).fetchall()
        notes = self.db.execute(scope + """
            SELECT n.* FROM notes n LEFT JOIN placements p ON n.id=p.note_id
            JOIN scope ON p.folder_id IS scope.id
            WHERE instr(casefold(COALESCE(NULLIF(trim(n.title), ''), '제목 없는 메모')), ?) > 0""",
            args).fetchall()
        return folders, notes

    def folder(self, folder_id):
        return self.db.execute("SELECT * FROM folders WHERE id=?", (folder_id,)).fetchone()

    def note(self, note_id):
        return self.db.execute("SELECT * FROM notes WHERE id=?", (note_id,)).fetchone()

    def folder_path(self, folder_id):
        path = []
        while folder_id is not None:
            folder = self.folder(folder_id)
            if folder is None:
                break
            path.append((folder_id, folder["name"]))
            folder_id = folder["parent_id"]
        path.append((None, "내 메모"))
        return list(reversed(path))

    def note_folder(self, note_id):
        row = self.db.execute("SELECT folder_id FROM placements WHERE note_id=?", (note_id,)).fetchone()
        return row[0] if row else None

    def top_level_cards(self, cards):
        # A search may select both a folder and some of its descendants.
        selected = {row["id"] for kind, row in cards if kind == "folder"}
        for kind, row in cards:
            parent = row["parent_id"] if kind == "folder" else self.note_folder(row["id"])
            if not selected or selected.isdisjoint(key for key, _ in self.folder_path(parent)):
                yield kind, row

    def touch_folder(self, folder_id):
        self.db.execute("UPDATE folders SET updated_at=strftime('%Y-%m-%dT%H:%M:%fZ','now') WHERE id=?",
                        (folder_id,))

    def name_folder(self, name, folder_id=None, *, parent_id=None):
        name = name.strip()
        if not name:
            raise ValueError("폴더 이름을 입력해 주세요.")
        with self.db:
            if folder_id is None:
                self.touch_folder(parent_id)
                return self.db.execute("""INSERT INTO folders(name,parent_id,updated_at)
                    VALUES (?,?,strftime('%Y-%m-%dT%H:%M:%fZ','now'))""", (name, parent_id)).lastrowid
            cursor = self.db.execute("""UPDATE folders SET name=?, updated_at=strftime('%Y-%m-%dT%H:%M:%fZ','now')
                WHERE id=?""", (name, folder_id))
            self.check_revision(cursor)
            return folder_id

    def move_folder(self, folder_id, parent_id):
        self.move_cards([("folder", {"id": folder_id})], parent_id)

    def move_note(self, note_id, folder_id):
        self.move_cards([("note", {"id": note_id})], folder_id)

    def move_cards(self, cards, destination):
        with self.db:
            self.db.execute("BEGIN IMMEDIATE")
            ancestors = {key for key, _ in self.folder_path(destination)}
            checked = self.checked_cards(cards)
            for kind, row in self.top_level_cards(checked):
                key = row["id"]
                if kind == "folder":
                    if key in ancestors:
                        raise ValueError("자기 자신이나 하위 폴더로 이동할 수 없습니다.")
                    self.db.execute("""UPDATE folders SET parent_id=?,
                        updated_at=strftime('%Y-%m-%dT%H:%M:%fZ','now') WHERE id=?""", (destination, key))
                    self.touch_folder(row["parent_id"])
                else:
                    self.touch_folder_of(key)
                    self.place_note(key, destination)
            self.touch_folder(destination)

    def checked_cards(self, cards):
        rows = []
        for kind, original in cards:
            key = original["id"]
            row = self.folder(key) if kind == "folder" else self.note(key)
            fields = ("name", "updated_at", "parent_id") if kind == "folder" else ("revision",)
            if row is None or any(f in original.keys() and row[f] != original[f] for f in fields):
                raise sqlite3.DatabaseError("항목이 변경됐습니다. 목록을 새로 열어 주세요.")
            rows.append((kind, row))
        return rows

    def place_note(self, key, destination):
        if destination is None:
            self.db.execute("DELETE FROM placements WHERE note_id=?", (key,))
        else:
            self.db.execute("INSERT OR REPLACE INTO placements VALUES (?,?)", (key, destination))

    def delete_folder(self, folder):
        self.trash.move([("folder", folder)])

    def touch_folder_of(self, note_id):
        self.db.execute("""UPDATE folders SET updated_at=strftime('%Y-%m-%dT%H:%M:%fZ','now')
            WHERE id=(SELECT folder_id FROM placements WHERE note_id=?)""", (note_id,))

    def recent_notes(self):
        return self.db.execute("""SELECT notes.* FROM recent_notes JOIN notes ON notes.id=note_id
            ORDER BY seq DESC""").fetchall()

    def remember(self, note_id):
        with self.db:
            self._remember(note_id)

    def _remember(self, note_id):
        self.db.execute("INSERT OR REPLACE INTO recent_notes(note_id) VALUES (?)", (note_id,))
        self.db.execute("""DELETE FROM recent_notes WHERE seq NOT IN
            (SELECT seq FROM recent_notes ORDER BY seq DESC LIMIT 4)""")

    def forget(self, note_id):
        with self.db:
            self.db.execute("DELETE FROM recent_notes WHERE note_id=?", (note_id,))

    def fold_ranges(self, note_id, revision):
        return self.db.execute("""SELECT first,last,closed FROM folds
            WHERE note_id=? AND revision=? ORDER BY first""", (note_id, revision)).fetchall()

    def notes(self, folder_id=-1):
        return self.db.execute("""SELECT notes.* FROM notes LEFT JOIN placements ON note_id=notes.id
            WHERE ?=-1 OR folder_id IS ? ORDER BY updated_at DESC, notes.id DESC""",
            (folder_id, folder_id)).fetchall()

    def save(self, note_id, revision, title, body, *, folds=(), folder_id=None, rich_body=None, ink=None, links=()):
        with self.db:
            if note_id is None:
                cursor = self.db.execute(
                    "INSERT INTO notes(title,body,rich_body,ink) VALUES (?,?,?,?)",
                    (title, body, rich_body, ink))
                note_id, revision = cursor.lastrowid, 0
                if folder_id is not None:
                    self.db.execute("INSERT INTO placements VALUES (?,?)", (note_id, folder_id))
                self._remember(note_id)
            else:
                cursor = self.db.execute("""UPDATE notes SET title=?, body=?, rich_body=?, ink=?,
                    updated_at=strftime('%Y-%m-%dT%H:%M:%fZ','now'), revision=revision+1
                    WHERE id=? AND revision=?""", (title, body, rich_body, ink, note_id, revision))
                self.check_revision(cursor)
            self.touch_folder_of(note_id)
            self.db.execute("DELETE FROM folds WHERE note_id=?", (note_id,))
            self.db.executemany("INSERT INTO folds VALUES (?,?,?,?,?)",
                                [(note_id, revision+1, *region) for region in folds])
            # 본문과 연결 위치는 함께 저장한다. 일정 자체의 편집 버전은 바뀌지 않는다.
            self.db.executemany("""UPDATE events SET source_start=?,source_text=?
                WHERE id=? AND source_note_id=?""",
                [(start, text, event_id, note_id) for event_id, start, text in links])
            return note_id, revision + 1

    def delete(self, note_id, revision):
        self.trash.move([("note", {"id": note_id, "revision": revision})])

    def snapshot(self, kind, row):
        key = row["id"]
        folders = []
        if kind == "folder":
            folders = [dict(row)]
            folders.extend(dict(r) for r in self.db.execute("""WITH RECURSIVE children AS (
                SELECT * FROM folders WHERE parent_id=? UNION ALL
                SELECT f.* FROM folders f JOIN children c ON c.id=f.parent_id)
                SELECT * FROM children""", (key,)))
            notes = [dict(n, folder_id=f["id"]) for f in folders for n in self.notes(f["id"])]
        else:
            parent = self.note_folder(key)
            notes = [dict(row, folder_id=parent)]
        for note in notes:
            note["folds"] = [tuple(r) for r in self.fold_ranges(note["id"], note["revision"])]
        return folders, notes

    def available_name(self, parent, name):
        candidate = name
        suffix = 2
        while self.db.execute("SELECT 1 FROM folders WHERE parent_id IS ? AND name=?",
                              (parent, candidate)).fetchone():
            candidate = f"{name} ({suffix})"
            suffix += 1
        return candidate

    def copy_cards(self, cards):
        with self.db:
            self.db.execute("BEGIN")
            return [self.snapshot(kind, row)
                    for kind, row in self.top_level_cards(self.checked_cards(cards))]

    def paste_cards(self, snapshots, destination):
        with self.db:
            self.db.execute("BEGIN IMMEDIATE")
            for folders, notes in snapshots:
                # Each tree is frozen at copy time. Allocate new IDs from the root down.
                ids = {}
                for folder in folders:
                    parent = ids[folder["parent_id"]] if ids else destination
                    name = folder["name"] if ids else self.available_name(parent, folder["name"])
                    ids[folder["id"]] = self.db.execute("""INSERT INTO folders(name,parent_id,updated_at)
                        VALUES (?,?,strftime('%Y-%m-%dT%H:%M:%fZ','now'))""", (name, parent)).lastrowid
                for note in notes:
                    key = self.db.execute("INSERT INTO notes(title,body,rich_body,ink) VALUES (?,?,?,?)",
                                          (note["title"], note["body"], note["rich_body"], note["ink"])).lastrowid
                    self.place_note(key, ids[note["folder_id"]] if folders else destination)
                    self.db.executemany("INSERT INTO folds VALUES (?,1,?,?,?)",
                                        [(key, *region) for region in note["folds"]])
            self.touch_folder(destination)

    @staticmethod
    def check_revision(cursor):
        if not cursor.rowcount:
            raise sqlite3.DatabaseError("다른 창에서 변경한 메모입니다. 입력 내용을 복사해 보관해 주세요.")
