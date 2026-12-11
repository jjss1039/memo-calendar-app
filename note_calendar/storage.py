"""개인용 SQLite 데이터베이스. 각 변경은 하나의 트랜잭션으로 저장한다."""

import os
import sqlite3
from datetime import date
from pathlib import Path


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
                elif version not in (3, 4):
                    raise sqlite3.DatabaseError("지원하지 않는 데이터베이스 버전입니다.")
                if version in (1, 2, 3):
                    self.db.execute("ALTER TABLE notes DROP COLUMN category_id")
                    self.db.execute("DROP TABLE categories")
                self.db.execute("""CREATE TABLE IF NOT EXISTS folders (
                    id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL UNIQUE COLLATE NOCASE,
                    updated_at TEXT NOT NULL DEFAULT '')""")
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
                if version < 4:
                    columns = self.db.execute("PRAGMA table_info(folders)").fetchall()
                    if not any(row["name"] == "updated_at" for row in columns):
                        self.db.execute("ALTER TABLE folders ADD COLUMN updated_at TEXT NOT NULL DEFAULT ''")
                        self.db.execute("""UPDATE folders SET updated_at=COALESCE((
                            SELECT max(notes.updated_at) FROM placements JOIN notes ON notes.id=note_id
                            WHERE folder_id=folders.id), '')""")
                    self.db.execute("PRAGMA user_version = 4")
                self.db.execute("""CREATE TABLE IF NOT EXISTS library_settings (
                    id INTEGER PRIMARY KEY CHECK(id=1),
                    sort_order TEXT NOT NULL CHECK(sort_order IN ('name','modified')))""")
        except Exception:
            self.db.close()
            raise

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

    def set_sort_order(self, order):
        with self.db:
            self.db.execute("INSERT OR REPLACE INTO library_settings VALUES (1, ?)", (order,))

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

    def folders(self):
        return self.db.execute("SELECT * FROM folders ORDER BY name COLLATE NOCASE").fetchall()

    def name_folder(self, name, folder_id=None):
        name = name.strip()
        if not name:
            raise ValueError("폴더 이름을 입력해 주세요.")
        with self.db:
            if folder_id is None:
                return self.db.execute("INSERT INTO folders(name,updated_at) VALUES (?,strftime('%Y-%m-%dT%H:%M:%fZ','now'))", (name,)).lastrowid
            cursor = self.db.execute("""UPDATE folders SET name=?, updated_at=strftime('%Y-%m-%dT%H:%M:%fZ','now')
                WHERE id=?""", (name, folder_id))
            self.check_revision(cursor)
            return folder_id

    def delete_folder(self, folder):
        with self.db:
            cursor = self.db.execute("DELETE FROM folders WHERE id=? AND name=? AND updated_at=?",
                                     (folder["id"], folder["name"], folder["updated_at"]))
            self.check_revision(cursor)

    def touch_folder_of(self, note_id):
        self.db.execute("""UPDATE folders SET updated_at=strftime('%Y-%m-%dT%H:%M:%fZ','now')
            WHERE id=(SELECT folder_id FROM placements WHERE note_id=?)""", (note_id,))

    def move_note(self, note_id, folder_id):
        with self.db:
            self.touch_folder_of(note_id)
            if folder_id is None:
                self.db.execute("DELETE FROM placements WHERE note_id=?", (note_id,))
            else:
                self.db.execute("INSERT OR REPLACE INTO placements VALUES (?,?)", (note_id, folder_id))
                self.touch_folder_of(note_id)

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

    def save(self, note_id, revision, title, body, *, folds=(), folder_id=None):
        with self.db:
            if note_id is None:
                cursor = self.db.execute(
                    "INSERT INTO notes(title,body) VALUES (?,?)",
                    (title, body))
                note_id, revision = cursor.lastrowid, 0
                if folder_id is not None:
                    self.db.execute("INSERT INTO placements VALUES (?,?)", (note_id, folder_id))
                self._remember(note_id)
            else:
                cursor = self.db.execute("""UPDATE notes SET title=?, body=?,
                    updated_at=strftime('%Y-%m-%dT%H:%M:%fZ','now'), revision=revision+1
                    WHERE id=? AND revision=?""", (title, body, note_id, revision))
                self.check_revision(cursor)
            self.touch_folder_of(note_id)
            self.db.execute("DELETE FROM folds WHERE note_id=?", (note_id,))
            self.db.executemany("INSERT INTO folds VALUES (?,?,?,?,?)",
                                [(note_id, revision+1, *region) for region in folds])
            return note_id, revision + 1

    def delete(self, note_id, revision):
        with self.db:
            self.touch_folder_of(note_id)
            cursor = self.db.execute("DELETE FROM notes WHERE id=? AND revision=?",
                                     (note_id, revision))
            self.check_revision(cursor)

    @staticmethod
    def check_revision(cursor):
        if not cursor.rowcount:
            raise sqlite3.DatabaseError("다른 창에서 변경한 메모입니다. 입력 내용을 복사해 보관해 주세요.")
