import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import mail_db
from mail_db_fixture import build_fixture
import list_accounts as list_accounts_mod
import list_mailboxes as list_mailboxes_mod
import search_emails as search_mod
import get_mailbox_summary as summary_mod


class InboxToolTestBase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db = Path(self.tmp.name) / "Envelope Index"
        build_fixture(self.db)
        self._orig_path = mail_db.MAIL_DB_PATH
        mail_db.MAIL_DB_PATH = self.db
        self._orig_plist = list_accounts_mod.ACCOUNTS_PLIST
        list_accounts_mod.ACCOUNTS_PLIST = Path(self.tmp.name) / "Accounts.plist"

    def tearDown(self):
        mail_db.MAIL_DB_PATH = self._orig_path
        list_accounts_mod.ACCOUNTS_PLIST = self._orig_plist
        self.tmp.cleanup()


class ListAccountsTests(InboxToolTestBase):
    def test_lists_two_accounts_with_counts(self):
        result = list_accounts_mod.list_accounts()
        self.assertTrue(result["success"])
        by_uuid = {a["account_uuid"]: a for a in result["accounts"]}
        self.assertEqual(set(by_uuid), {"ACCT-A", "ACCT-B"})
        self.assertEqual(by_uuid["ACCT-A"]["mailbox_count"], 2)
        self.assertEqual(by_uuid["ACCT-A"]["total_unread"], 1)
        self.assertEqual(by_uuid["ACCT-B"]["total_unread"], 1)

    def test_display_name_falls_back_to_uuid(self):
        result = list_accounts_mod.list_accounts()
        for acct in result["accounts"]:
            self.assertEqual(acct["display_name"], acct["account_uuid"])

    def test_missing_db_returns_error(self):
        mail_db.MAIL_DB_PATH = Path(self.tmp.name) / "gone"
        result = list_accounts_mod.list_accounts()
        self.assertFalse(result["success"])
        self.assertIn("not found", result["error"])


class ListMailboxesTests(InboxToolTestBase):
    def test_lists_all_mailboxes(self):
        result = list_mailboxes_mod.list_mailboxes()
        self.assertTrue(result["success"])
        self.assertEqual(len(result["mailboxes"]), 3)

    def test_row_shape(self):
        result = list_mailboxes_mod.list_mailboxes()
        box = next(b for b in result["mailboxes"] if b["mailbox_id"] == 1)
        self.assertEqual(box["account_uuid"], "ACCT-A")
        self.assertEqual(box["name"], "INBOX")
        self.assertEqual(box["total_count"], 2)
        self.assertEqual(box["unread_count"], 1)

    def test_scoped_to_account(self):
        result = list_mailboxes_mod.list_mailboxes(account_uuid="ACCT-A")
        self.assertTrue(result["success"])
        self.assertEqual(len(result["mailboxes"]), 2)
        self.assertTrue(
            all(b["account_uuid"] == "ACCT-A" for b in result["mailboxes"]))


class SearchEmailsTests(InboxToolTestBase):
    def test_search_no_filters(self):
        result = search_mod.search_emails()
        self.assertTrue(result["success"])
        self.assertEqual(result["total_match_count"], 4)
        self.assertEqual(result["limit"], 50)
        self.assertEqual(result["offset"], 0)
        self.assertEqual(len(result["results"]), 4)

    def test_search_subject_filter(self):
        result = search_mod.search_emails(subject="lunch")
        self.assertEqual(result["total_match_count"], 1)
        self.assertEqual(result["results"][0]["message_id"], "<m2@example.com>")

    def test_search_pagination(self):
        result = search_mod.search_emails(limit=2, offset=2)
        self.assertEqual(result["total_match_count"], 4)
        self.assertEqual(len(result["results"]), 2)
        self.assertEqual(result["limit"], 2)
        self.assertEqual(result["offset"], 2)

    def test_search_env_limit(self):
        import os
        os.environ["MAIL_SEARCH_LIMIT"] = "1"
        try:
            result = search_mod.search_emails()
            self.assertEqual(result["limit"], 1)
            self.assertEqual(len(result["results"]), 1)
        finally:
            del os.environ["MAIL_SEARCH_LIMIT"]

    def test_search_bad_date_returns_error(self):
        result = search_mod.search_emails(date_after="not-a-date")
        self.assertFalse(result["success"])
        self.assertIn("Invalid", result["error"])

    def test_list_unread(self):
        result = search_mod.list_unread()
        self.assertTrue(result["success"])
        self.assertEqual(result["total_match_count"], 2)
        self.assertTrue(all(r["read"] is False for r in result["results"]))

    def test_list_recent_days_window(self):
        result = search_mod.list_recent(days=1)
        self.assertTrue(result["success"])
        self.assertEqual(result["total_match_count"], 0)

    def test_list_recent_no_window(self):
        result = search_mod.list_recent()
        self.assertEqual(result["total_match_count"], 4)

    def test_search_excludes_deleted_by_default(self):
        result = search_mod.search_emails()
        self.assertEqual(result["total_match_count"], 4)

    def test_search_include_deleted(self):
        result = search_mod.search_emails(include_deleted=True)
        self.assertEqual(result["total_match_count"], 5)

    def test_list_recent_include_deleted(self):
        result = search_mod.list_recent(include_deleted=True)
        self.assertEqual(result["total_match_count"], 5)

    def test_list_unread_include_deleted(self):
        # m5 is unread AND deleted; include_deleted surfaces it.
        result = search_mod.list_unread(include_deleted=True)
        self.assertEqual(result["total_match_count"], 3)


class GetMailboxSummaryTests(InboxToolTestBase):
    def test_summary_counts(self):
        result = summary_mod.get_mailbox_summary(1)
        self.assertTrue(result["success"])
        self.assertEqual(result["total"], 2)
        self.assertEqual(result["unread"], 1)
        self.assertEqual(result["flagged"], 1)

    def test_summary_dates(self):
        result = summary_mod.get_mailbox_summary(1)
        self.assertTrue(result["oldest_date"] < result["newest_date"])

    def test_summary_top_senders(self):
        result = summary_mod.get_mailbox_summary(1)
        self.assertEqual(len(result["top_senders"]), 2)
        self.assertEqual(result["top_senders"][0]["count"], 1)

    def test_summary_empty_mailbox(self):
        result = summary_mod.get_mailbox_summary(999)
        self.assertTrue(result["success"])
        self.assertEqual(result["total"], 0)
        self.assertEqual(result["top_senders"], [])

    def test_summary_excludes_deleted(self):
        # mailbox 1 has m1, m2 (live) and m5 (deleted) in the fixture.
        result = summary_mod.get_mailbox_summary(1)
        self.assertEqual(result["total"], 2)


class ListFlaggedTests(InboxToolTestBase):
    def test_list_flagged(self):
        result = search_mod.list_flagged()
        self.assertTrue(result["success"])
        self.assertEqual(result["total_match_count"], 1)
        self.assertEqual(result["results"][0]["message_id"], "<m1@example.com>")
        self.assertTrue(result["results"][0]["flagged"])

    def test_list_flagged_scoped_to_account(self):
        result = search_mod.list_flagged(account_uuid="ACCT-B")
        self.assertTrue(result["success"])
        self.assertEqual(result["total_match_count"], 0)


if __name__ == "__main__":
    unittest.main()
