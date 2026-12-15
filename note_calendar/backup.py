"""노트캘린더 백업 v1. 복원할 때는 검증한 데이터 행만 한 트랜잭션으로 교체한다."""

from contextlib import closing, contextmanager
from dataclasses import dataclass
from datetime import date, datetime
import hashlib
import json
import os
from pathlib import Path
import shutil
import sqlite3
from tempfile import NamedTemporaryFile, TemporaryDirectory
from uuid import uuid4
from zipfile import BadZipFile, ZIP_STORED, ZipFile


FORMAT = "note-calendar"
VERSION = 1
DATABASE = "memo-calendar.db"
MANIFEST = "manifest.json"
# 부모부터 삽입하고 자식부터 제거한다. 휴지통의 복원용 ID를 위해 자동 증가 값도 보존한다.
TABLES = ("folders", "notes", "placements", "folds", "recent_notes", "events", "trash",
          "library_settings", "sort_directions", "backup_settings", "sqlite_sequence")


class BackupError(Exception):
    pass


@dataclass(frozen=True)
class Record:
    path: Path
    created: str
    size: int
    kind: str
    fingerprint: str


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def fingerprint(db):
    """시작할 때 갱신되는 SQLite 헤더나 내부 번호가 아닌 사용자가 보는 데이터를 비교한다."""
    result = hashlib.sha256()
    for table in TABLES[:-1]:
        result.update(table.encode())
        fields = "note_id" if table == "recent_notes" else "*"
        for row in db.execute(f"SELECT {fields} FROM {table} ORDER BY rowid"):
            result.update(json.dumps(tuple(row), ensure_ascii=False).encode())
    return result.hexdigest()


def check_integrity(db):
    if db.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
        raise BackupError("데이터베이스 무결성 검사에 실패했습니다.")
    if db.execute("PRAGMA foreign_key_check").fetchone():
        raise BackupError("데이터 간 연결이 손상되었습니다.")


def columns(db, table):
    return [row[1] for row in db.execute(f"PRAGMA table_info({table})")]


def structure(db, table):
    return {(r[1], r[2].upper(), r[5]) for r in db.execute(f"PRAGMA table_info({table})")}


def validate(db, live):
    db.execute("PRAGMA trusted_schema=OFF")
    if db.execute("PRAGMA user_version").fetchone()[0] != 5:
        raise BackupError("지원하지 않는 데이터베이스 버전입니다.")
    objects = db.execute("SELECT type,name,sql FROM sqlite_schema WHERE type!='index'").fetchall()
    if any(kind != "table" or not sql.upper().startswith("CREATE TABLE ") for kind, _, sql in objects):
        raise BackupError("지원하지 않는 데이터베이스 구조입니다.")
    if {name for _, name, _ in objects if not name.startswith("sqlite_")} != set(TABLES[:-1]):
        raise BackupError("백업의 필수 테이블이 없거나 다른 형식입니다.")
    # 버전별 열 배치 차이는 허용하되 필수 열, 타입과 기본 키는 일치해야 한다.
    for table in TABLES:
        if structure(db, table) != structure(live, table):
            raise BackupError(f"호환되지 않는 테이블입니다. ({table})")
    check_integrity(db)
    # 외래 키만으로는 자기 자신 또는 하위 폴더를 부모로 둔 순환을 검출할 수 없다.
    if db.execute("""WITH RECURSIVE tree(id) AS (
            SELECT id FROM folders WHERE parent_id IS NULL UNION
            SELECT f.id FROM folders f JOIN tree ON tree.id=f.parent_id)
            SELECT id FROM folders EXCEPT SELECT id FROM tree""").fetchone():
        raise BackupError("폴더 경로가 손상되었습니다.")
    if db.execute("SELECT count(*) FROM backup_settings WHERE id=1 AND enabled IN (0,1)").fetchone()[0] != 1:
        raise BackupError("환경 설정이 누락되었습니다.")
    for day, in db.execute("SELECT event_date FROM events"):
        if date.fromisoformat(day).isoformat() != day:
            raise BackupError("일정 날짜가 올바르지 않습니다.")
    for payload, in db.execute("SELECT contents FROM trash"):
        data = json.loads(payload)
        if not isinstance(data, dict) or not all(isinstance(data.get(k), list) for k in ("notes", "folders")):
            raise BackupError("휴지통 데이터가 손상되었습니다.")


def unpack(path, target):
    # 파일명은 직접 지정하고, 외부 파일의 경로는 추출에 사용하지 않는다.
    with ZipFile(path) as archive:
        if sorted(archive.namelist()) != sorted([MANIFEST, DATABASE]):
            raise BackupError("백업에 필수 파일이 없거나 파일 구성이 다릅니다.")
        if archive.getinfo(MANIFEST).file_size > 8192 or any(
                item.compress_type != ZIP_STORED or item.flag_bits & 1 for item in archive.infolist()):
            raise BackupError("지원하지 않는 백업 형식입니다.")
        meta = json.loads(archive.read(MANIFEST))
        if (not isinstance(meta, dict) or meta.get("format") != FORMAT
                or type(meta.get("version")) is not int or meta["version"] != VERSION):
            raise BackupError("노트캘린더 백업 형식 또는 버전이 호환되지 않습니다.")
        created = datetime.fromisoformat(meta["created"])
        if created.tzinfo is None:
            raise BackupError("백업 생성 시각이 잘못되었습니다.")
        with archive.open(DATABASE) as source, target.open("wb") as out:
            shutil.copyfileobj(source, out)
        if meta["sha256"] != digest(target):
            raise BackupError("백업 데이터의 체크섬이 일치하지 않습니다.")
        return created.astimezone()


class Backups:
    def __init__(self, store):
        self.store = store
        self.folder = store.path.parent / "Backups" / store.path.stem
        self.catalog = self.folder / "history.sqlite3"

    @property
    def enabled(self):
        return bool(self.store.db.execute("SELECT enabled FROM backup_settings WHERE id=1").fetchone()[0])

    def set_enabled(self, enabled):
        with self.store.db:
            self.store.db.execute("UPDATE backup_settings SET enabled=? WHERE id=1", (bool(enabled),))

    def history(self):
        if not self.catalog.exists():
            return []
        with closing(sqlite3.connect(self.catalog)) as db:
            return [Record(Path(path), *fields) for path, *fields in db.execute(
                "SELECT path,created,size,kind,fingerprint FROM backups ORDER BY rowid DESC")]

    def _record(self, record):
        self.folder.mkdir(parents=True, exist_ok=True)
        with closing(sqlite3.connect(self.catalog)) as db, db:
            db.execute("""CREATE TABLE IF NOT EXISTS backups (
                path TEXT PRIMARY KEY COLLATE NOCASE, created TEXT, size INTEGER, kind TEXT,
                fingerprint TEXT)""")
            db.execute("INSERT OR REPLACE INTO backups VALUES (?,?,?,?,?)",
                       (str(record.path), record.created, record.size, record.kind, record.fingerprint))

    def _prune(self):
        automatic = [r for r in self.history() if r.kind == "auto" and r.path.parent == self.folder
                     and r.path.match("auto-*.ncb") and r.path.is_file()]
        for record in reversed(automatic[10:]):
            record.path.unlink()
            with closing(sqlite3.connect(self.catalog)) as db, db:
                db.execute("DELETE FROM backups WHERE path=?", (str(record.path),))

    def auto(self):
        if not self.enabled:
            return None
        history = self.history()
        if history and history[0].path.is_file() and history[0].fingerprint == fingerprint(self.store.db):
            self._prune()
            return None
        record = self._create("auto")
        self._prune()
        return record

    def manual(self, path):
        path = Path(path).absolute()
        if path.suffix.lower() != ".ncb" or path.is_symlink() or path.resolve() == self.store.path:
            raise BackupError("다른 이름으로 .ncb 백업 파일을 선택하세요.")
        if path.parent.resolve() == self.folder and path.name.lower().startswith(("auto-", "before-")):
            raise BackupError("자동 백업과 복원 전 백업에는 덮어쓸 수 없습니다.")
        return self._create("manual", path)

    @staticmethod
    def _progress(status, remaining, total):
        if status in (sqlite3.SQLITE_BUSY, sqlite3.SQLITE_LOCKED):
            raise BackupError("데이터베이스가 사용 중이라 백업할 수 없습니다.")

    def _create(self, kind, path=None):
        now = datetime.now().astimezone()
        if path is None:
            self.folder.mkdir(parents=True, exist_ok=True)
            path = self.folder / f"{kind}-{now:%Y%m%d-%H%M%S}-{uuid4().hex[:8]}.ncb"
        with TemporaryDirectory(ignore_cleanup_errors=True) as work:
            snapshot = Path(work) / DATABASE
            # 복원 전에는 본 연결로 쓰기 잠금을 잡고 별도의 읽기 전용 연결로 직전 상태를 복제한다.
            uri = self.store.path.as_uri() + "?mode=ro"
            with closing(sqlite3.connect(uri, uri=True, timeout=0.5)) as source, \
                    closing(sqlite3.connect(snapshot)) as copy:
                source.backup(copy, progress=self._progress)
                validate(copy, self.store.db)
                stamp = fingerprint(copy)
            meta = dict(format=FORMAT, version=VERSION, created=now.isoformat(), sha256=digest(snapshot))
            with NamedTemporaryFile(dir=path.parent, suffix=".tmp", delete=False) as output:
                staging = Path(output.name)
            try:
                with staging.open("wb") as out:
                    with ZipFile(out, "w") as archive:
                        archive.writestr(MANIFEST, json.dumps(meta))
                        archive.write(snapshot, DATABASE)
                    out.flush()
                    os.fsync(out.fileno())
                unpack(staging, Path(work) / "verify.db")
                os.replace(staging, path)
            finally:
                staging.unlink(missing_ok=True)
        record = Record(path, meta["created"], path.stat().st_size, kind, stamp)
        self._record(record)
        return record

    @contextmanager
    def verified(self, path):
        """대화상자에 표시한 시점과 실제 적용 시점에 같은 검증본을 사용한다."""
        with TemporaryDirectory(ignore_cleanup_errors=True) as work:
            snapshot = Path(work) / DATABASE
            try:
                created = unpack(path, snapshot)
                db = sqlite3.connect(snapshot.as_uri() + "?mode=ro&immutable=1", uri=True)
            except (BadZipFile, TypeError, KeyError, ValueError, RuntimeError, EOFError, OverflowError) as exc:
                raise BackupError("백업 파일이 손상되었거나 올바른 형식이 아닙니다.") from exc
            with closing(db):
                try:
                    validate(db, self.store.db)
                except (ValueError, TypeError, sqlite3.Error) as exc:
                    raise BackupError("백업 데이터베이스를 검증하지 못했습니다.") from exc
                yield created, db

    def restore(self, path, confirm):
        with self.verified(path) as (created, source):
            if not confirm(created):
                return None
            db = self.store.db
            with db:
                db.execute("BEGIN IMMEDIATE")
                try:
                    safety = self._create("before")
                    if not safety:
                        raise BackupError("보호 사본이 없습니다.")
                    # 최종 경로에서 다시 읽어 실제로 복원 가능한 현재 데이터인지 확인한다.
                    with self.verified(safety.path) as (_, saved):
                        if fingerprint(saved) != fingerprint(db):
                            raise BackupError("보호 사본이 현재 데이터와 일치하지 않습니다.")
                except (OSError, sqlite3.Error, BadZipFile, ValueError, BackupError) as exc:
                    raise BackupError(f"복원 전 백업을 만들거나 검증하지 못했습니다. {exc}") from exc
                self._replace_rows(db, source)
                check_integrity(db)
            return safety

    @staticmethod
    def _replace_rows(db, source):
        # 외부 스키마나 SQL 스크립트를 실행하지 않고 현재 앱의 제약 조건을 다시 적용한다.
        for table in reversed(TABLES):
            db.execute(f"DELETE FROM {table}")
        for table in TABLES:
            if table == "sqlite_sequence":
                db.execute("DELETE FROM sqlite_sequence")
            names = columns(db, table)
            fields = ",".join(f'"{name}"' for name in names)
            params = ",".join("?" for _ in names)
            db.executemany(f"INSERT INTO {table} ({fields}) VALUES ({params})",
                           source.execute(f"SELECT {fields} FROM {table}"))
