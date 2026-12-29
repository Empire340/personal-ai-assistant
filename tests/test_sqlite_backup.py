import sqlite3
import tempfile
import unittest
from pathlib import Path

from scripts.sqlite_backup import create_backup, restore_backup


def write_db(path: Path, value: str):
    path.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(path)
    try:
        connection.execute("create table if not exists sample(value text)")
        connection.execute("delete from sample")
        connection.execute("insert into sample(value) values (?)", (value,))
        connection.commit()
    finally:
        connection.close()


def read_db(path: Path):
    connection = sqlite3.connect(path)
    try:
        return connection.execute("select value from sample").fetchone()[0]
    finally:
        connection.close()


class SQLiteBackupTests(unittest.TestCase):
    def test_snapshot_restores_user_db_set_and_keeps_pre_restore_copy(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            data_dir = Path(temp_dir) / "data"
            main_db = data_dir / "personal_ai.db"
            alice_db = data_dir / "personal_ai.db.users" / ("a" * 64 + ".db")
            bob_db = data_dir / "personal_ai.db.users" / ("b" * 64 + ".db")
            write_db(main_db, "legacy snapshot")
            write_db(alice_db, "alice snapshot")
            snapshot = create_backup(data_dir)

            write_db(main_db, "changed")
            alice_db.unlink()
            write_db(bob_db, "created later")
            safety_snapshot = restore_backup(data_dir, snapshot)

            self.assertEqual(read_db(main_db), "legacy snapshot")
            self.assertEqual(read_db(alice_db), "alice snapshot")
            self.assertFalse(bob_db.exists())
            self.assertTrue((safety_snapshot / "manifest.json").is_file())


if __name__ == "__main__":
    unittest.main()
