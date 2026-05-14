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
            self.assertEqual(rows[0][0], 5)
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


class QueryMessagesTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db = Path(self.tmp.name) / "Envelope Index"
        build_fixture(self.db)
        self.conn = mail_db.connect(self.db)

    def tearDown(self):
        self.conn.close()
        self.tmp.cleanup()

    def test_no_filters_returns_all_sorted_desc(self):
        total, rows = mail_db.query_messages(self.conn)
        self.assertEqual(total, 4)
        self.assertEqual([r["message_id"] for r in rows],
                         ["<m4@example.com>", "<m3@example.com>",
                          "<m2@example.com>", "<m1@example.com>"])

    def test_row_shape(self):
        _, rows = mail_db.query_messages(self.conn, mailbox_id=3)
        r = rows[0]
        self.assertEqual(r["message_id"], "<m4@example.com>")
        self.assertEqual(r["subject"], "Project update")
        self.assertEqual(r["from"], "Bob <bob@example.com>")
        self.assertEqual(r["read"], False)
        self.assertEqual(r["flagged"], False)
        self.assertEqual(r["conversation_id"], 103)
        self.assertEqual(r["mailbox"], "INBOX")
        self.assertEqual(r["account_uuid"], "ACCT-B")
        self.assertTrue(r["date"].startswith("20"))

    def test_subject_filter(self):
        total, rows = mail_db.query_messages(self.conn, subject="invoice")
        self.assertEqual(total, 1)
        self.assertEqual(rows[0]["message_id"], "<m1@example.com>")

    def test_from_address_filter_matches_name_or_address(self):
        total, _ = mail_db.query_messages(self.conn, from_address="bob@")
        self.assertEqual(total, 2)
        total, _ = mail_db.query_messages(self.conn, from_address="Alice")
        self.assertEqual(total, 1)

    def test_to_address_filter(self):
        total, rows = mail_db.query_messages(self.conn, to_address="alice@")
        self.assertEqual(total, 2)

    def test_mailbox_filter(self):
        total, _ = mail_db.query_messages(self.conn, mailbox_id=1)
        self.assertEqual(total, 2)

    def test_account_filter(self):
        total, _ = mail_db.query_messages(self.conn, account_uuid="ACCT-A")
        self.assertEqual(total, 3)

    def test_unread_only(self):
        total, rows = mail_db.query_messages(self.conn, unread_only=True)
        self.assertEqual(total, 2)
        self.assertTrue(all(r["read"] is False for r in rows))

    def test_flagged_only(self):
        total, rows = mail_db.query_messages(self.conn, flagged_only=True)
        self.assertEqual(total, 1)
        self.assertEqual(rows[0]["message_id"], "<m1@example.com>")

    def test_date_range(self):
        after = mail_db.epoch_to_iso(1700100000)
        before = mail_db.epoch_to_iso(1700300000)
        total, _ = mail_db.query_messages(
            self.conn, date_after=after, date_before=before)
        self.assertEqual(total, 2)  # m2 and m3 (before is exclusive)

    def test_limit_and_offset(self):
        total, rows = mail_db.query_messages(self.conn, limit=2, offset=0)
        self.assertEqual(total, 4)
        self.assertEqual(len(rows), 2)
        self.assertEqual(rows[0]["message_id"], "<m4@example.com>")
        _, page2 = mail_db.query_messages(self.conn, limit=2, offset=2)
        self.assertEqual(page2[0]["message_id"], "<m2@example.com>")

    def test_days_window(self):
        # All fixture messages are far in the past, so days=1 yields none.
        total, _ = mail_db.query_messages(self.conn, days=1)
        self.assertEqual(total, 0)

    def test_excludes_deleted_by_default(self):
        total, rows = mail_db.query_messages(self.conn)
        self.assertEqual(total, 4)
        ids = [r["message_id"] for r in rows]
        self.assertNotIn("<m5@example.com>", ids)

    def test_include_deleted_true(self):
        total, rows = mail_db.query_messages(self.conn, include_deleted=True)
        self.assertEqual(total, 5)
        self.assertEqual(rows[0]["message_id"], "<m5@example.com>")

    def test_include_deleted_with_mailbox_filter(self):
        total, _ = mail_db.query_messages(
            self.conn, mailbox_id=1, include_deleted=True)
        self.assertEqual(total, 3)
        total, _ = mail_db.query_messages(self.conn, mailbox_id=1)
        self.assertEqual(total, 2)

    def test_conversation_id_in_rows(self):
        _, rows = mail_db.query_messages(self.conn)
        by_id = {r["message_id"]: r for r in rows}
        self.assertEqual(by_id["<m1@example.com>"]["conversation_id"], 100)
        self.assertEqual(by_id["<m4@example.com>"]["conversation_id"], 103)


if __name__ == "__main__":
    unittest.main()
