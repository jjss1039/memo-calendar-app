"""개인용 SQLite 데이터베이스. 각 변경은 하나의 트랜잭션으로 저장한다."""

import os
import re
import sqlite3
from datetime import date
from pathlib import Path

from .theme import CATEGORY_COLORS


class Store:
    def __init__(self, path: Path | None = None):
        if path is None:
            path = Path(os.environ["LOCALAPPDATA"]) / "MemoCalendar" / "memo-calendar.db"
        path.parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(path, timeout=0.5)
        self.db.row_factory = sqlite3.Row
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
                elif version != 3:
                    raise sqlite3.DatabaseError("지원하지 않는 데이터베이스 버전입니다.")
                # Additive tables keep the 1.0 database readable by both versions.
                self.db.execute("""CREATE TABLE IF NOT EXISTS folders (
                    id INTEGER PRIMARY KEY, name TEXT NOT NULL UNIQUE COLLATE NOCASE)""")
                self.db.execute("""CREATE TABLE IF NOT EXISTS placements (
                    note_id INTEGER PRIMARY KEY REFERENCES notes(id) ON DELETE CASCADE,
                    folder_id INTEGER NOT NULL REFERENCES folders(id) ON DELETE CASCADE)""")
                self.db.execute("""CREATE TABLE IF NOT EXISTS recent_notes (
                    seq INTEGER PRIMARY KEY, note_id INTEGER NOT NULL UNIQUE
                    REFERENCES notes(id) ON DELETE CASCADE)""")
                self.db.execute("""CREATE TABLE IF NOT EXISTS folds (
                    note_id INTEGER NOT NULL REFERENCES notes(id) ON DELETE CASCADE,
                    revision INTEGER NOT NULL, first INTEGER NOT NULL, last INTEGER NOT NULL,
                    closed INTEGER NOT NULL, PRIMARY KEY(note_id,first))""")
        except Exception:
            self.db.close()
            raise

    def initialize(self):
        self.db.execute("""CREATE TABLE categories (
            id INTEGER PRIMARY KEY, name TEXT NOT NULL UNIQUE COLLATE NOCASE,
            color TEXT NOT NULL)""")
        self.db.execute("""CREATE TABLE notes (
            id INTEGER PRIMARY KEY AUTOINCREMENT, title TEXT NOT NULL, body TEXT NOT NULL,
            category_id INTEGER NOT NULL REFERENCES categories(id),
            created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now')),
            updated_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now')),
            revision INTEGER NOT NULL DEFAULT 1)""")
        self.db.executemany("INSERT INTO categories(name,color) VALUES (?,?)",
                            CATEGORY_COLORS.items())
        for title, body, category in (
            ("주말에 읽을 책", "도서관에 들르면 읽고 싶은 책을 골라 두기.", "개인"),
            ("발표 자료 점검", "팀 발표 전에 확인할 것\n자료 출처를 정리하고 발표 순서를 맞춰 보기.", "수업"),
        ):
            self.db.execute("""INSERT INTO notes(title,body,category_id)
                SELECT ?,?,id FROM categories WHERE name=?""", (title, body, category))
        self.db.execute("PRAGMA user_version = 1")

    def categories(self):
        return self.db.execute("SELECT * FROM categories ORDER BY id").fetchall()

    def events_on(self, day):
        return self.db.execute("""SELECT * FROM events WHERE event_date=?
            ORDER BY id""", (day,)).fetchall()

    def events_in_month(self, year, month):
        prefix = f"{year:04d}-{month:02d}-"
        return self.db.execute("""SELECT * FROM events WHERE event_date BETWEEN ? AND ?
            ORDER BY event_date, id""", (prefix + "01", prefix + "31")).fetchall()

    def event_days(self):
        return {row[0] for row in self.db.execute("SELECT DISTINCT event_date FROM events")}

    def save_event(self, title, description, day, original=None, *, source_note_id=None):
        title = title.strip()
        if not title:
            raise ValueError("일정 제목을 입력해 주세요.")
        try:
            if date.fromisoformat(day).isoformat() != day:
                raise ValueError
        except ValueError:
            raise ValueError("올바른 날짜를 선택해 주세요.") from None
        values = (title, description, day)
        with self.db:
            if original is None:
                return self.db.execute("""INSERT INTO events(title,description,event_date,source_note_id)
                    VALUES (?,?,?,?)""", (*values, source_note_id)).lastrowid
            cursor = self.db.execute("""UPDATE events SET title=?,description=?,event_date=?,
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

    def add_category(self, name, color):
        name = name.strip()
        if not name or not re.fullmatch(r"#[0-9a-fA-F]{6}", color):
            raise ValueError("이름과 색상을 확인해 주세요.")
        with self.db:
            return self.db.execute("INSERT INTO categories(name,color) VALUES (?,?)",
                                   (name, color)).lastrowid

    def folders(self):
        return self.db.execute("SELECT * FROM folders ORDER BY name COLLATE NOCASE").fetchall()

    def name_folder(self, name, folder_id=None):
        name = name.strip()
        if not name:
            raise ValueError("폴더 이름을 입력해 주세요.")
        with self.db:
            if folder_id is None:
                return self.db.execute("INSERT INTO folders(name) VALUES (?)", (name,)).lastrowid
            self.db.execute("UPDATE folders SET name=? WHERE id=?", (name, folder_id))
            return folder_id

    def move_note(self, note_id, folder_id):
        with self.db:
            if folder_id is None:
                self.db.execute("DELETE FROM placements WHERE note_id=?", (note_id,))
            else:
                self.db.execute("INSERT OR REPLACE INTO placements VALUES (?,?)", (note_id, folder_id))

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

    def notes(self, category_id=None, folder_id=-1):
        return self.db.execute("""SELECT notes.*, categories.name AS category, categories.color
            FROM notes JOIN categories ON category_id=categories.id
            LEFT JOIN placements ON note_id=notes.id
            WHERE (? IS NULL OR category_id=?) AND (?=-1 OR folder_id IS ?)
            ORDER BY updated_at DESC, notes.id DESC""", (category_id, category_id, folder_id, folder_id)).fetchall()

    def save(self, note_id, revision, title, body, category_id, *, folds=(), folder_id=None):
        with self.db:
            if note_id is None:
                cursor = self.db.execute(
                    "INSERT INTO notes(title,body,category_id) VALUES (?,?,?)",
                    (title, body, category_id))
                note_id, revision = cursor.lastrowid, 0
                if folder_id is not None:
                    self.db.execute("INSERT INTO placements VALUES (?,?)", (note_id, folder_id))
                self._remember(note_id)
            else:
                cursor = self.db.execute("""UPDATE notes SET title=?, body=?, category_id=?,
                    updated_at=strftime('%Y-%m-%dT%H:%M:%fZ','now'), revision=revision+1
                    WHERE id=? AND revision=?""", (title, body, category_id, note_id, revision))
                self.check_revision(cursor)
            self.db.execute("DELETE FROM folds WHERE note_id=?", (note_id,))
            self.db.executemany("INSERT INTO folds VALUES (?,?,?,?,?)",
                                [(note_id, revision+1, *region) for region in folds])
            return note_id, revision + 1

    def delete(self, note_id, revision):
        with self.db:
            cursor = self.db.execute("DELETE FROM notes WHERE id=? AND revision=?",
                                     (note_id, revision))
            self.check_revision(cursor)

    @staticmethod
    def check_revision(cursor):
        if not cursor.rowcount:
            raise sqlite3.DatabaseError("다른 창에서 변경한 메모입니다. 입력 내용을 복사해 보관해 주세요.")
