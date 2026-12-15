"""실제 사용자의 저장소를 건드리지 않고 실패 시 원본 보존까지 확인한다."""

import hashlib
import json
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, patch
from zipfile import ZipFile

from note_calendar.backup import BackupError, Backups, DATABASE, MANIFEST, fingerprint
from note_calendar.storage import Store


class BackupTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)
        self.path = self.folder / "수동.ncb"
        self.store = Store(self.folder / "테스트.db")
        self.addCleanup(self.store.db.close)
        self.backups = Backups(self.store)

    def test_snapshot_roundtrip_with_pre_restore_recovery(self):
        s, b = self.store, self.backups
        parent = s.name_folder("대학교")
        child = s.name_folder("시험", parent_id=parent)
        key, _ = s.save(None, None, "강의", "시험\n세부", folder_id=child,
                        folds=[(0, 1, True)], rich_body="<b>시험</b><br>세부")
        s.pin_cards([("note", key), ("folder", parent)], True)
        s.set_sort_order("name")
        s.set_direction("name", True)
        s.save_event("시험", "설명", "2026-12-15", source_note_id=key, source_start=0,
                     source_text="시험", color="#002233")
        s.set_event_completed(s.events_on("2026-12-15")[0], True)
        b.set_enabled(False)
        before = fingerprint(s.db)
        manual = b.manual(self.path)
        self.assertEqual(manual.size, self.path.stat().st_size)
        s.delete(key, 1)
        b.set_enabled(True)
        altered = fingerprint(s.db)
        safety = b.restore(self.path, lambda _: True)
        self.assertEqual(safety.kind, "before")
        self.assertEqual(fingerprint(s.db), before)
        self.assertFalse(b.enabled)
        self.assertEqual(s.event_source(1)["id"], key)
        self.assertEqual(s.note_folder(key), child)
        self.assertTrue(s.events_on("2026-12-15")[0]["completed"])
        b.restore(safety.path, lambda _: True)
        self.assertEqual(fingerprint(s.db), altered)
        s.trash.restore([s.trash.entries()[0]["id"]])
        self.assertEqual(s.event_source(1)["id"], key)
        self.assertTrue(self.path.is_file())

    def test_moving_manual_file_does_not_count_as_a_data_change(self):
        self.backups.manual(self.path)
        self.path.rename(self.folder / "보관.ncb")
        self.assertIsNone(self.backups.auto())
        self.assertEqual(len(self.backups.history()), 1)

    def test_only_changed_and_max_ten_across_restart(self):
        b, s = self.backups, self.store
        b.manual(self.path)
        self.assertIsNone(b.auto())
        s.save(None, None, "변경", "1")
        safety = b.restore(self.path, lambda _: True)
        copies = []
        for i in range(12):
            s.save(None, None, str(i), "본문")
            copies.append(b.auto())
            self.assertIsNone(b.auto())
        self.assertEqual([r.path.exists() for r in copies], [False]*2 + [True]*10)
        self.assertEqual(len(b.history()), 12)
        self.assertTrue(safety.path.is_file() and self.path.is_file())
        reopened = Store(s.path)
        self.addCleanup(reopened.db.close)
        again = Backups(reopened)
        self.assertIsNone(again.auto())
        again.set_enabled(False)
        reopened.save(None, None, "추가", "2")
        self.assertIsNone(again.auto())
        self.assertEqual(len(again.history()), 12)

    def test_cancel_failed_prebackup_and_midway_rollback(self):
        b, s = self.backups, self.store
        b.manual(self.path)
        s.save(None, None, "중요", "취소")
        original = fingerprint(s.db)
        self.assertIsNone(b.restore(self.path, lambda _: False))
        self.assertEqual(len(b.history()), 1)
        with patch.object(b, "_create", side_effect=OSError("디스크 공간 부족")):
            with self.assertRaisesRegex(BackupError, "복원 전 백업"):
                b.restore(self.path, lambda _: True)
        self.assertEqual(fingerprint(s.db), original)
        # 잘못된 기존 사본을 새 보호 사본으로 돌려주는 상황도 교체 전에 중단한다.
        with patch.object(b, "_create", return_value=b.history()[0]):
            with self.assertRaisesRegex(BackupError, "일치하지 않습니다"):
                b.restore(self.path, lambda _: True)
        self.assertEqual(fingerprint(s.db), original)

        def fail(db, source):
            db.execute("DELETE FROM notes")
            raise sqlite3.OperationalError("복원 중 오류")
        with patch.object(b, "_replace_rows", side_effect=fail):
            with self.assertRaises(sqlite3.Error):
                b.restore(self.path, lambda _: True)
        self.assertFalse(s.db.in_transaction)
        self.assertEqual(fingerprint(s.db), original)
        self.assertEqual(b.history()[0].kind, "before")
        self.assertEqual(b.history()[0].fingerprint, original)

    def test_invalid_file_does_not_reach_confirmation_or_modify_data(self):
        b = self.backups
        b.manual(self.path)
        with ZipFile(self.path) as archive:
            original = archive.read(DATABASE)
            meta = json.loads(archive.read(MANIFEST))
        self.store.save(None, None, "보존", "데이터")
        expected = fingerprint(self.store.db)
        confirm = Mock(return_value=True)
        scratch = self.folder / "bad.db"
        cases = [b"wrong", None, "version", "checksum", "bad database", "PRAGMA user_version=99",
                 "DROP TABLE folds", "UPDATE folders SET parent_id=id",
                 "INSERT INTO placements VALUES(99999,99999)"]
        for case in cases:
            with self.subTest(case=case):
                path = self.folder / "잘못된.ncb"
                if isinstance(case, bytes):
                    path.write_bytes(case)
                else:
                    info = meta.copy()
                    data = original
                    if case == "version":
                        info["version"] = 42
                    elif case == "checksum":
                        info["sha256"] = "0000"
                    elif case == "bad database":
                        data = b"not sqlite"
                        info["sha256"] = hashlib.sha256(data).hexdigest()
                    elif case:
                        scratch.write_bytes(original)
                        db = sqlite3.connect(scratch)
                        db.execute("INSERT INTO folders(name) VALUES('폴더')")
                        db.execute(case)
                        db.commit()
                        db.close()
                        data = scratch.read_bytes()
                        info["sha256"] = hashlib.sha256(data).hexdigest()
                    with ZipFile(path, "w") as archive:
                        archive.writestr(MANIFEST, json.dumps(info))
                        if case is not None:
                            archive.writestr(DATABASE, data)
                with self.assertRaises(BackupError):
                    b.restore(path, confirm)
                confirm.assert_not_called()
                self.assertEqual(fingerprint(self.store.db), expected)
                self.assertEqual(len(b.history()), 1)

    def test_manual_write_failure_keeps_previous_file(self):
        b = self.backups
        b.manual(self.path)
        previous = self.path.read_bytes()
        with patch("note_calendar.backup.os.replace", side_effect=PermissionError):
            with self.assertRaises(PermissionError):
                b.manual(self.path)
        self.assertEqual(self.path.read_bytes(), previous)
        self.assertEqual(len(b.history()), 1)
