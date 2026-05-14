import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import mail_db
from mail_db_fixture import build_fixture
import list_accounts as list_accounts_mod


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


if __name__ == "__main__":
    unittest.main()
