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


class ParseTests(unittest.TestCase):
    def test_parse_imap_url(self):
        self.assertEqual(
            mail_db.parse_mailbox_url("imap://ACCT-A/INBOX"),
            ("ACCT-A", "INBOX"),
        )

    def test_parse_url_unquotes_and_strips(self):
        self.assertEqual(
            mail_db.parse_mailbox_url("imap://ACCT-A/Sent%20Messages"),
            ("ACCT-A", "Sent Messages"),
        )

    def test_parse_nested_path(self):
        self.assertEqual(
            mail_db.parse_mailbox_url("imap://U/Work/Clients"),
            ("U", "Work/Clients"),
        )

    def test_parse_empty_url(self):
        self.assertEqual(mail_db.parse_mailbox_url(""), ("", ""))

    def test_iso_to_epoch_roundtrip(self):
        epoch = mail_db.iso_to_epoch("2023-11-14T22:13:20")
        self.assertEqual(mail_db.epoch_to_iso(epoch),
                         "2023-11-14T22:13:20")

    def test_epoch_to_iso_none(self):
        self.assertIsNone(mail_db.epoch_to_iso(None))
        self.assertIsNone(mail_db.epoch_to_iso(0))


if __name__ == "__main__":
    unittest.main()
