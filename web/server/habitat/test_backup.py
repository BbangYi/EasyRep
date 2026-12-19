from contextlib import closing
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
from tempfile import TemporaryDirectory
import time
from django.test import SimpleTestCase
from ops.testing import assert_private_file

SCRIPT = Path(__file__).resolve().parents[1] / "ops/backup_database.py"

class BackupTests(SimpleTestCase):
    def run_backup(self, database, directory, *args):
        return subprocess.run([sys.executable, str(SCRIPT), "--database", str(database), "--directory", str(directory), *args], capture_output=True, text=True)

    def test_online_backup_restores_wal_and_preserves_unrelated_files(self):
        with TemporaryDirectory() as temp:
            root = Path(temp); database = root / "source.sqlite3"; directory = root / "backups"
            directory.mkdir()
            old = directory / "habitatos-20000101T000000000000Z.sqlite3"; old.write_text("expired backup")
            os.utime(old, (1, 1))
            unrelated = directory / "manual.sqlite3"; unrelated.write_text("keep")
            os.utime(unrelated, (1, 1))
            with closing(sqlite3.connect(database)) as live:
                live.execute("PRAGMA journal_mode=WAL")
                live.execute("CREATE TABLE measurement (value real)")
                live.execute("INSERT INTO measurement VALUES (23.75)"); live.commit()
                result = self.run_backup(database, directory)
                self.assertEqual(result.returncode, 0, result.stderr)
                backups = list(directory.glob("habitatos-*.sqlite3"))
                self.assertEqual(len(backups), 1)
                self.assertFalse(old.exists())
                self.assertTrue(unrelated.exists())
                assert_private_file(self, backups[0])
                with closing(sqlite3.connect(backups[0])) as restored:
                    self.assertEqual(restored.execute("PRAGMA journal_mode").fetchone(), ("delete",))
                    self.assertEqual(restored.execute("select value from measurement").fetchone(), (23.75,))
                self.assertCountEqual(directory.iterdir(), [backups[0], unrelated])

    def test_retention_protects_source_recent_files_and_lookalikes(self):
        with TemporaryDirectory() as temp:
            directory = Path(temp)
            source = directory / "habitatos-20000101T000000000000Z.sqlite3"
            with closing(sqlite3.connect(source)) as live:
                live.execute("CREATE TABLE measurement (value real)")
            os.utime(source, (1, 1))
            invalid = directory / "habitatos-20009999T000000000000Z.sqlite3"
            invalid.write_text("keep")
            os.utime(invalid, (1, 1))
            recent = directory / "habitatos-20000102T000000000000Z.sqlite3"
            recent.touch()
            expired = directory / "habitatos-20000103T000000000000Z.sqlite3"
            expired.touch()
            two_days_ago = time.time() - 2 * 86400
            os.utime(expired, (two_days_ago, two_days_ago))

            result = self.run_backup(source, directory, "--keep-days", "1")
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertTrue(source.is_file())
            self.assertTrue(recent.is_file())
            self.assertEqual(invalid.read_text(), "keep")
            self.assertFalse(expired.exists())

    def test_failed_backup_does_not_prune_previous_backup(self):
        with TemporaryDirectory() as temp:
            root = Path(temp); database = root / "broken.sqlite3"; database.write_text("not sqlite")
            directory = root / "backups"; directory.mkdir()
            old = directory / "habitatos-20000101T000000000000Z.sqlite3"; old.write_text("keep on failure")
            os.utime(old, (1, 1))
            result = self.run_backup(database, directory)
            self.assertEqual(result.returncode, 1, result.stderr)
            self.assertIn("Backup error", result.stderr)
            self.assertEqual(list(directory.iterdir()), [old])
            self.assertEqual(old.read_text(), "keep on failure")

    def test_missing_database_and_invalid_retention_fail_closed(self):
        with TemporaryDirectory() as temp:
            root = Path(temp); database = root / "missing.sqlite3"
            directory = root / "backups"
            result = self.run_backup(database, directory)
            self.assertEqual(result.returncode, 1, result.stderr)
            self.assertIn("missing or empty", result.stderr)
            self.assertFalse(database.exists())
            database.touch()
            self.assertEqual(self.run_backup(database, directory).returncode, 1)
            with closing(sqlite3.connect(database)) as source:
                source.execute("CREATE TABLE measurement (value real)")
            for days in ("0", "-1"):
                result = self.run_backup(database, directory, "--keep-days", days)
                self.assertEqual(result.returncode, 1, result.stderr)
                self.assertIn("--keep-days must be positive", result.stderr)
            self.assertFalse(directory.exists())
