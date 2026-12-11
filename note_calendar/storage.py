"""개인용 SQLite 데이터베이스. 각 변경은 하나의 트랜잭션으로 저장한다."""

import os
import re
import sqlite3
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
                elif version != 1:
                    raise sqlite3.DatabaseError("지원하지 않는 데이터베이스 버전입니다.")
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

    def add_category(self, name, color):
        name = name.strip()
        if not name or not re.fullmatch(r"#[0-9a-fA-F]{6}", color):
            raise ValueError("이름과 색상을 확인해 주세요.")
        with self.db:
            return self.db.execute("INSERT INTO categories(name,color) VALUES (?,?)",
                                   (name, color)).lastrowid

    def notes(self, category_id=None):
        return self.db.execute("""SELECT notes.*, categories.name AS category, categories.color
            FROM notes JOIN categories ON category_id=categories.id
            WHERE (? IS NULL OR category_id=?)
            ORDER BY updated_at DESC, notes.id DESC""", (category_id, category_id)).fetchall()

    def save(self, note_id, revision, title, body, category_id):
        with self.db:
            if note_id is None:
                cursor = self.db.execute(
                    "INSERT INTO notes(title,body,category_id) VALUES (?,?,?)",
                    (title, body, category_id))
                return cursor.lastrowid, 1
            cursor = self.db.execute("""UPDATE notes SET title=?, body=?, category_id=?,
                updated_at=strftime('%Y-%m-%dT%H:%M:%fZ','now'), revision=revision+1
                WHERE id=? AND revision=?""", (title, body, category_id, note_id, revision))
            self.check_revision(cursor)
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
