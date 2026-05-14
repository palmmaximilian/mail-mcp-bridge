import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import mail_db
from mail_db_fixture import build_fixture


class ConnectTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db = Path(self.tmp.name) / "Envelope Index"
        build_fixture(self.db)

    def tearDown(self):
        self.tmp.cleanup()

    def test_connect_opens_existing_db(self):
        conn = mail_db.connect(self.db)
        try:
            rows = mail_db.run_query(conn, "SELECT COUNT(*) FROM messages")
            self.assertEqual(rows[0][0], 4)
        finally:
            conn.close()

    def test_connect_missing_db_raises_maildberror(self):
        with self.assertRaises(mail_db.MailDBError):
            mail_db.connect(Path(self.tmp.name) / "nonexistent")

    def test_connect_is_read_only(self):
        conn = mail_db.connect(self.db)
        try:
            with self.assertRaises(Exception):
                conn.execute("INSERT INTO subjects VALUES (99, 'x')")
        finally:
            conn.close()

    def test_table_columns(self):
        conn = mail_db.connect(self.db)
        try:
            cols = mail_db.table_columns(conn, "messages")
            self.assertIn("date_received", cols)
            self.assertIn("read", cols)
        finally:
            conn.close()

    def test_table_columns_rejects_invalid_name(self):
        conn = mail_db.connect(self.db)
        try:
            with self.assertRaises(mail_db.MailDBError):
                mail_db.table_columns(conn, "messages; DROP TABLE messages")
        finally:
            conn.close()

    def test_run_query_translates_sql_error(self):
        conn = mail_db.connect(self.db)
        try:
            with self.assertRaises(mail_db.MailDBError):
                mail_db.run_query(conn, "SELECT * FROM no_such_table")
        finally:
            conn.close()


if __name__ == "__main__":
    unittest.main()
