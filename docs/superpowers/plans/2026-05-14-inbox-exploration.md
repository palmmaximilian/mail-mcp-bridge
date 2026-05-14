# Inbox Exploration & Search Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add 6 read-only MCP tools that let an AI list mail accounts, browse mailboxes, and search/filter emails by metadata, backed by a shared SQLite query layer.

**Architecture:** A new `src/mail_db.py` opens the macOS Mail `Envelope Index` SQLite database read-only and exposes `connect()`, `parse_mailbox_url()`, and a core `query_messages()`. Thin tool modules sit on top of it. The two existing path-resolution modules are refactored onto the same layer to remove duplication.

**Tech Stack:** Python 3.9+, stdlib `sqlite3`, `plistlib`, `urllib.parse`, `datetime`; MCP SDK; `unittest` for tests.

**Note on `has_attachments`:** The design's compact result row lists `has_attachments` as best-effort. There is no confirmed, stable column/bit for it in `Envelope Index`, and the existing `read_email` tool already returns attachment metadata once an email is opened. It is therefore **omitted** from this plan's result rows. Adding it later is a separate change gated on schema confirmation.

---

## File Structure

**Create:**
- `src/mail_db.py` — shared read-only query layer: connection, URL parsing, `query_messages()`, row mapping, date helpers
- `src/list_accounts.py` — `list_accounts()` tool function
- `src/list_mailboxes.py` — `list_mailboxes()` tool function
- `src/search_emails.py` — `search_emails()`, `list_unread()`, `list_recent()` tool functions
- `src/get_mailbox_summary.py` — `get_mailbox_summary()` tool function
- `tests/mail_db_fixture.py` — builds a synthetic `Envelope Index` SQLite fixture for tests
- `tests/test_mail_db.py` — tests for `mail_db.py`
- `tests/test_inbox_tools.py` — tests for the 4 tool modules

**Modify:**
- `src/mail_mcp_server.py` — register the 6 new tools
- `src/get_email_path.py` — use `mail_db.connect()` + `mail_db.parse_mailbox_url()`
- `src/get_thread_paths.py` — use `mail_db.connect()`
- `mcp.json` — add 6 tool names + `MAIL_SEARCH_LIMIT` env entry
- `TOOLS.md` — document the 6 new tools
- `README.md` — mention exploration/search capability
- `CLAUDE.md` — note the new module + tools

---

## Task 1: Verify Envelope Index schema

**Files:** none (investigation only — no commit)

This plan assumes specific table/column names. Confirm them against the real database before writing code. The agent executing this runs locally with Full Disk Access, so it can read the DB (unlike a sandboxed environment).

- [ ] **Step 1: Dump the schema**

Run:
```bash
DB="$HOME/Library/Mail/V10/MailData/Envelope Index"
cp "$DB" /tmp/ei_verify.db
for t in messages mailboxes subjects addresses recipients message_global_data; do
  echo "=== $t ==="; sqlite3 /tmp/ei_verify.db ".schema $t"
done
```

Expected: schema text for each table.

- [ ] **Step 2: Confirm the columns this plan depends on**

Check that these exist:
- `messages`: `ROWID`, `global_message_id`, `sender`, `subject`, `date_sent`, `date_received`, `mailbox`, `conversation_id`, `read`, `flagged`, `size`
- `mailboxes`: `ROWID`, `url`, `total_count`, `unread_count`
- `subjects`: `ROWID`, `subject`
- `addresses`: `ROWID`, `address`, `comment`
- `recipients`: `message`, `type`, `address`
- `message_global_data`: `ROWID`, `message_id_header`

If any name differs (e.g. `read`/`flagged` are absent and only a `flags` bitmask exists, or `recipients` has a different name), record the actual names. Apply those names consistently in Task 2 (fixture) and Task 5 (`query_messages`).

- [ ] **Step 3: Confirm `date_received` epoch base**

Run:
```bash
sqlite3 /tmp/ei_verify.db "SELECT ROWID, datetime(date_received,'unixepoch','localtime') FROM messages ORDER BY date_received DESC LIMIT 3"
rm /tmp/ei_verify.db
```

Expected: recent, plausible dates. If dates come out near year 2001 instead, the column uses the Mac epoch — add `978307200` when converting in Task 4's `_epoch_to_iso` / `_iso_to_epoch`. Record the result.

---

## Task 2: Test fixture builder

**Files:**
- Create: `tests/mail_db_fixture.py`

- [ ] **Step 1: Write the fixture builder**

Create `tests/mail_db_fixture.py`:
```python
"""Builds a synthetic Envelope Index SQLite database for tests.

Schema is the subset of the real macOS Mail Envelope Index that the
mail_db query layer touches. If Task 1 found different column names,
update them here to match.
"""
import sqlite3

SCHEMA = """
CREATE TABLE messages (
    ROWID INTEGER PRIMARY KEY,
    global_message_id INTEGER,
    sender INTEGER,
    subject INTEGER,
    date_sent INTEGER,
    date_received INTEGER,
    mailbox INTEGER,
    conversation_id INTEGER,
    read INTEGER,
    flagged INTEGER,
    size INTEGER
);
CREATE TABLE subjects (ROWID INTEGER PRIMARY KEY, subject TEXT);
CREATE TABLE addresses (ROWID INTEGER PRIMARY KEY, address TEXT, comment TEXT);
CREATE TABLE mailboxes (
    ROWID INTEGER PRIMARY KEY, url TEXT, total_count INTEGER, unread_count INTEGER
);
CREATE TABLE recipients (
    message INTEGER, type INTEGER, address INTEGER, position INTEGER
);
CREATE TABLE message_global_data (
    ROWID INTEGER PRIMARY KEY, message_id_header TEXT
);
"""

# date_received values: fixed epoch seconds, ascending m1 < m2 < m3 < m4
T1, T2, T3, T4 = 1700000000, 1700100000, 1700200000, 1700300000


def build_fixture(path):
    """Create a fixture DB at `path`. Returns the timestamps dict for assertions."""
    conn = sqlite3.connect(str(path))
    conn.executescript(SCHEMA)
    conn.executemany("INSERT INTO addresses VALUES (?,?,?)", [
        (1, "alice@example.com", "Alice"),
        (2, "bob@example.com", "Bob"),
        (3, "carol@work.com", "Carol"),
    ])
    conn.executemany("INSERT INTO subjects VALUES (?,?)", [
        (1, "Invoice March"),
        (2, "Lunch?"),
        (3, "Project update"),
    ])
    conn.executemany("INSERT INTO mailboxes VALUES (?,?,?,?)", [
        (1, "imap://ACCT-A/INBOX", 2, 1),
        (2, "imap://ACCT-A/Sent%20Messages", 1, 0),
        (3, "imap://ACCT-B/INBOX", 1, 1),
    ])
    conn.executemany("INSERT INTO message_global_data VALUES (?,?)", [
        (1, "<m1@example.com>"),
        (2, "<m2@example.com>"),
        (3, "<m3@example.com>"),
        (4, "<m4@example.com>"),
    ])
    # ROWID, global_message_id, sender, subject, date_sent, date_received,
    # mailbox, conversation_id, read, flagged, size
    conn.executemany("INSERT INTO messages VALUES (?,?,?,?,?,?,?,?,?,?,?)", [
        (1, 1, 1, 1, T1, T1, 1, 100, 0, 1, 2048),  # ACCT-A/INBOX  unread flagged
        (2, 2, 2, 2, T2, T2, 1, 101, 1, 0, 1024),  # ACCT-A/INBOX  read
        (3, 3, 3, 3, T3, T3, 2, 102, 1, 0, 512),   # ACCT-A/Sent   read
        (4, 4, 2, 3, T4, T4, 3, 103, 0, 0, 4096),  # ACCT-B/INBOX  unread
    ])
    conn.executemany("INSERT INTO recipients VALUES (?,?,?,?)", [
        (1, 0, 2, 0),  # m1 -> bob
        (2, 0, 1, 0),  # m2 -> alice
        (3, 0, 1, 0),  # m3 -> alice
        (4, 0, 3, 0),  # m4 -> carol
    ])
    conn.commit()
    conn.close()
    return {"T1": T1, "T2": T2, "T3": T3, "T4": T4}
```

- [ ] **Step 2: Verify the builder runs**

Run:
```bash
cd /Users/max/Documents/GitHub/mail-mcp-bridge
python3 -c "import sys; sys.path.insert(0,'tests'); from mail_db_fixture import build_fixture; import tempfile,os; p=tempfile.mktemp(); build_fixture(p); import sqlite3; print(sqlite3.connect(p).execute('SELECT COUNT(*) FROM messages').fetchone()); os.remove(p)"
```
Expected: `(4,)`

- [ ] **Step 3: Commit**

```bash
git add tests/mail_db_fixture.py
git commit -m "test: add synthetic Envelope Index fixture builder"
```

---

## Task 3: `mail_db.py` — connection and query helpers

**Files:**
- Create: `src/mail_db.py`
- Test: `tests/test_mail_db.py`

- [ ] **Step 1: Write the failing test**

Create `tests/test_mail_db.py`:
```python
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


if __name__ == "__main__":
    unittest.main()
```

- [ ] **Step 2: Run test to verify it fails**

Run: `cd /Users/max/Documents/GitHub/mail-mcp-bridge && python3 -m unittest tests.test_mail_db -v`
Expected: FAIL — `ModuleNotFoundError: No module named 'mail_db'`

- [ ] **Step 3: Write minimal implementation**

Create `src/mail_db.py`:
```python
#!/usr/bin/env python3
"""Shared read-only query layer for the macOS Mail Envelope Index database."""

import sqlite3
from pathlib import Path

MAIL_DB_PATH = Path.home() / "Library/Mail/V10/MailData/Envelope Index"


class MailDBError(Exception):
    """Raised for any recoverable Mail-database access problem."""


def connect(db_path=None):
    """Open the Envelope Index read-only. Raises MailDBError if missing."""
    path = Path(db_path) if db_path is not None else MAIL_DB_PATH
    if not path.exists():
        raise MailDBError("Mail database not found")
    conn = sqlite3.connect(f"file:{path}?mode=ro", uri=True, timeout=5)
    conn.row_factory = sqlite3.Row
    return conn


def run_query(conn, sql, params=()):
    """Execute a query, translating a locked database into MailDBError."""
    try:
        return conn.execute(sql, params).fetchall()
    except sqlite3.OperationalError as exc:
        if "locked" in str(exc).lower():
            raise MailDBError("Mail database locked — close Mail or retry")
        raise MailDBError(str(exc))


def table_columns(conn, table):
    """Return the set of column names for a table."""
    rows = conn.execute(f"PRAGMA table_info({table})").fetchall()
    return {row[1] for row in rows}
```

- [ ] **Step 4: Run test to verify it passes**

Run: `cd /Users/max/Documents/GitHub/mail-mcp-bridge && python3 -m unittest tests.test_mail_db -v`
Expected: PASS (4 tests)

- [ ] **Step 5: Commit**

```bash
git add src/mail_db.py tests/test_mail_db.py
git commit -m "feat: add mail_db read-only connection layer"
```

---

## Task 4: `mail_db.py` — URL parsing and date helpers

**Files:**
- Modify: `src/mail_db.py`
- Test: `tests/test_mail_db.py`

- [ ] **Step 1: Write the failing test**

Append to `tests/test_mail_db.py` (before the `if __name__` line):
```python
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
```

- [ ] **Step 2: Run test to verify it fails**

Run: `cd /Users/max/Documents/GitHub/mail-mcp-bridge && python3 -m unittest tests.test_mail_db.ParseTests -v`
Expected: FAIL — `AttributeError: module 'mail_db' has no attribute 'parse_mailbox_url'`

- [ ] **Step 3: Write minimal implementation**

Add to `src/mail_db.py` (after the imports add `from datetime import datetime` and `from urllib.parse import urlparse, unquote`; append these functions):
```python
def parse_mailbox_url(url):
    """Split a mailbox URL into (account_uuid, mailbox_name).

    Scheme-agnostic: handles imap://, pop://, ews://, local:// etc.
    Returns ("", "") for empty/invalid input.
    """
    if not url:
        return ("", "")
    parsed = urlparse(url)
    account_uuid = parsed.netloc
    mailbox_name = unquote(parsed.path).strip("/")
    return (account_uuid, mailbox_name)


def iso_to_epoch(iso_str):
    """Convert an ISO date/datetime string to Unix epoch seconds."""
    return int(datetime.fromisoformat(iso_str).timestamp())


def epoch_to_iso(epoch):
    """Convert Unix epoch seconds to an ISO datetime string. None/0 -> None.

    If Task 1 found the DB uses the Mac epoch (year-2001 base), add the
    978307200 offset before converting here and subtract it in iso_to_epoch.
    """
    if not epoch:
        return None
    return datetime.fromtimestamp(epoch).isoformat()
```

- [ ] **Step 4: Run test to verify it passes**

Run: `cd /Users/max/Documents/GitHub/mail-mcp-bridge && python3 -m unittest tests.test_mail_db -v`
Expected: PASS (all tests)

- [ ] **Step 5: Commit**

```bash
git add src/mail_db.py tests/test_mail_db.py
git commit -m "feat: add mailbox URL parsing and date helpers to mail_db"
```

---

## Task 5: `mail_db.py` — `query_messages` core

**Files:**
- Modify: `src/mail_db.py`
- Test: `tests/test_mail_db.py`

- [ ] **Step 1: Write the failing test**

Append to `tests/test_mail_db.py` (before the `if __name__` line):
```python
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
        self.assertEqual(r["mailbox"], "INBOX")
        self.assertEqual(r["account_uuid"], "ACCT-B")
        self.assertTrue(r["date"].startswith("20"))

    def test_subject_filter(self):
        total, rows = mail_db.query_messages(self.conn, subject="invoice")
        self.assertEqual(total, 1)
        self.assertEqual(rows[0]["message_id"], "<m1@example.com>")

    def test_from_address_filter_matches_name_or_address(self):
        total, _ = mail_db.query_messages(self.conn, from_address="bob@")
        self.assertEqual(total, 1)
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
```

- [ ] **Step 2: Run test to verify it fails**

Run: `cd /Users/max/Documents/GitHub/mail-mcp-bridge && python3 -m unittest tests.test_mail_db.QueryMessagesTests -v`
Expected: FAIL — `AttributeError: module 'mail_db' has no attribute 'query_messages'`

- [ ] **Step 3: Write minimal implementation**

Add to `src/mail_db.py` (add `import time` to imports; append these functions):
```python
def _row_to_dict(row):
    account_uuid, mailbox_name = parse_mailbox_url(row["mailbox_url"] or "")
    address = row["sender_address"] or ""
    name = row["sender_name"]
    sender = f"{name} <{address}>" if name else address
    return {
        "message_id": row["message_id_header"],
        "subject": row["subject"],
        "from": sender,
        "date": epoch_to_iso(row["date_received"]),
        "read": bool(row["read"]),
        "flagged": bool(row["flagged"]),
        "mailbox": mailbox_name,
        "account_uuid": account_uuid,
    }


def query_messages(conn, *, subject=None, from_address=None, to_address=None,
                   mailbox_id=None, account_uuid=None, unread_only=False,
                   flagged_only=False, date_after=None, date_before=None,
                   days=None, limit=50, offset=0):
    """Query messages by metadata filters.

    Returns (total_match_count, [row_dict, ...]). Rows are sorted by
    date_received descending. All filters are optional and combine with AND.
    """
    where = []
    params = []
    if subject:
        where.append("s.subject LIKE ?")
        params.append(f"%{subject}%")
    if from_address:
        where.append("(a.address LIKE ? OR a.comment LIKE ?)")
        params.extend([f"%{from_address}%", f"%{from_address}%"])
    if to_address:
        where.append(
            "m.ROWID IN (SELECT r.message FROM recipients r "
            "LEFT JOIN addresses ra ON r.address = ra.ROWID "
            "WHERE ra.address LIKE ? OR ra.comment LIKE ?)")
        params.extend([f"%{to_address}%", f"%{to_address}%"])
    if mailbox_id is not None:
        where.append("m.mailbox = ?")
        params.append(mailbox_id)
    if account_uuid:
        where.append("mb.url LIKE ?")
        params.append(f"%://{account_uuid}/%")
    if unread_only:
        where.append("m.read = 0")
    if flagged_only:
        where.append("m.flagged = 1")
    if date_after:
        where.append("m.date_received >= ?")
        params.append(iso_to_epoch(date_after))
    if date_before:
        where.append("m.date_received < ?")
        params.append(iso_to_epoch(date_before))
    if days is not None:
        where.append("m.date_received >= ?")
        params.append(int(time.time()) - int(days) * 86400)

    joins = (
        "LEFT JOIN subjects s ON m.subject = s.ROWID "
        "LEFT JOIN addresses a ON m.sender = a.ROWID "
        "LEFT JOIN mailboxes mb ON m.mailbox = mb.ROWID "
        "LEFT JOIN message_global_data mgd "
        "ON m.global_message_id = mgd.ROWID"
    )
    where_sql = ("WHERE " + " AND ".join(where)) if where else ""

    total = run_query(
        conn, f"SELECT COUNT(*) FROM messages m {joins} {where_sql}", params
    )[0][0]

    rows = run_query(conn, f"""
        SELECT m.ROWID,
               mgd.message_id_header,
               s.subject,
               a.address AS sender_address,
               a.comment AS sender_name,
               m.date_received,
               m.read,
               m.flagged,
               mb.url AS mailbox_url
        FROM messages m {joins} {where_sql}
        ORDER BY m.date_received DESC
        LIMIT ? OFFSET ?
    """, params + [limit, offset])

    return total, [_row_to_dict(r) for r in rows]
```

- [ ] **Step 4: Run test to verify it passes**

Run: `cd /Users/max/Documents/GitHub/mail-mcp-bridge && python3 -m unittest tests.test_mail_db -v`
Expected: PASS (all tests)

- [ ] **Step 5: Commit**

```bash
git add src/mail_db.py tests/test_mail_db.py
git commit -m "feat: add query_messages core to mail_db"
```

---

## Task 6: `list_accounts` tool

**Files:**
- Create: `src/list_accounts.py`
- Modify: `src/mail_mcp_server.py`
- Test: `tests/test_inbox_tools.py`

- [ ] **Step 1: Write the failing test**

Create `tests/test_inbox_tools.py`:
```python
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

    def tearDown(self):
        mail_db.MAIL_DB_PATH = self._orig_path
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
            self.assertTrue(acct["display_name"])

    def test_missing_db_returns_error(self):
        mail_db.MAIL_DB_PATH = Path(self.tmp.name) / "gone"
        result = list_accounts_mod.list_accounts()
        self.assertFalse(result["success"])
        self.assertIn("not found", result["error"])


if __name__ == "__main__":
    unittest.main()
```

- [ ] **Step 2: Run test to verify it fails**

Run: `cd /Users/max/Documents/GitHub/mail-mcp-bridge && python3 -m unittest tests.test_inbox_tools -v`
Expected: FAIL — `ModuleNotFoundError: No module named 'list_accounts'`

- [ ] **Step 3: Write minimal implementation**

Create `src/list_accounts.py`:
```python
#!/usr/bin/env python3
"""MCP tool: list mail accounts derived from the Envelope Index."""

import plistlib
from pathlib import Path

from mail_db import connect, run_query, parse_mailbox_url, MailDBError

ACCOUNTS_PLIST = Path.home() / "Library/Mail/V10/MailData/Accounts.plist"


def _iter_dicts(obj):
    if isinstance(obj, dict):
        yield obj
        for value in obj.values():
            yield from _iter_dicts(value)
    elif isinstance(obj, list):
        for value in obj:
            yield from _iter_dicts(value)


def _account_display_name(uuid):
    """Best-effort lookup of an account's display name. Falls back to uuid.

    Accounts.plist layout varies across macOS versions, so this searches
    defensively and never raises.
    """
    try:
        with open(ACCOUNTS_PLIST, "rb") as handle:
            data = plistlib.load(handle)
    except Exception:
        return uuid
    for entry in _iter_dicts(data):
        identifier = str(entry.get("Identifier") or entry.get("AccountPath") or "")
        if uuid and uuid in identifier:
            name = entry.get("AccountName") or entry.get("DisplayName")
            if name:
                return str(name)
    return uuid


def list_accounts():
    """Return all mail accounts with mailbox counts and total unread."""
    try:
        conn = connect()
    except MailDBError as exc:
        return {"success": False, "error": str(exc)}
    try:
        rows = run_query(conn, "SELECT url, unread_count FROM mailboxes")
    except MailDBError as exc:
        return {"success": False, "error": str(exc)}
    finally:
        conn.close()

    accounts = {}
    for row in rows:
        uuid, _ = parse_mailbox_url(row["url"] or "")
        if not uuid:
            continue
        acct = accounts.setdefault(
            uuid, {"account_uuid": uuid, "mailbox_count": 0, "total_unread": 0})
        acct["mailbox_count"] += 1
        acct["total_unread"] += row["unread_count"] or 0

    result = list(accounts.values())
    for acct in result:
        acct["display_name"] = _account_display_name(acct["account_uuid"])
    return {"success": True, "accounts": result}
```

- [ ] **Step 4: Run test to verify it passes**

Run: `cd /Users/max/Documents/GitHub/mail-mcp-bridge && python3 -m unittest tests.test_inbox_tools.ListAccountsTests -v`
Expected: PASS (3 tests)

- [ ] **Step 5: Register the tool in the MCP server**

In `src/mail_mcp_server.py`, add to the import block (after line 28, `from cleanup_attachments import cleanup_attachments`):
```python
from list_accounts import list_accounts
```

In `list_tools()`, add this `Tool(...)` entry to the returned list (after the `cleanup_attachments` Tool, before the closing `]`):
```python
        ,
        Tool(
            name="list_accounts",
            description="List all macOS Mail accounts. Returns each account's "
                       "UUID, best-effort display name, mailbox count, and total "
                       "unread count. Use this to discover what accounts exist "
                       "before browsing mailboxes or searching.",
            inputSchema={"type": "object", "properties": {}}
        )
```

In `call_tool()`, add this branch immediately before the final `else:` block:
```python
    elif name == "list_accounts":
        result = list_accounts()
        return [TextContent(
            type="text",
            text=json.dumps(result, ensure_ascii=False, indent=2)
        )]
```

- [ ] **Step 6: Verify the server still imports**

Run: `cd /Users/max/Documents/GitHub/mail-mcp-bridge && python3 -c "import sys; sys.path.insert(0,'src'); import mail_mcp_server; print('ok')"`
Expected: `ok`

- [ ] **Step 7: Commit**

```bash
git add src/list_accounts.py src/mail_mcp_server.py tests/test_inbox_tools.py
git commit -m "feat: add list_accounts MCP tool"
```

---

## Task 7: `list_mailboxes` tool

**Files:**
- Create: `src/list_mailboxes.py`
- Modify: `src/mail_mcp_server.py`
- Test: `tests/test_inbox_tools.py`

- [ ] **Step 1: Write the failing test**

Append to `tests/test_inbox_tools.py` (before the `if __name__` line; add `import list_mailboxes as list_mailboxes_mod` to the imports at the top):
```python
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
```

- [ ] **Step 2: Run test to verify it fails**

Run: `cd /Users/max/Documents/GitHub/mail-mcp-bridge && python3 -m unittest tests.test_inbox_tools.ListMailboxesTests -v`
Expected: FAIL — `ModuleNotFoundError: No module named 'list_mailboxes'`

- [ ] **Step 3: Write minimal implementation**

Create `src/list_mailboxes.py`:
```python
#!/usr/bin/env python3
"""MCP tool: list mailboxes from the Envelope Index."""

from mail_db import connect, run_query, parse_mailbox_url, MailDBError


def list_mailboxes(account_uuid=None):
    """Return all mailboxes, optionally scoped to one account UUID."""
    try:
        conn = connect()
    except MailDBError as exc:
        return {"success": False, "error": str(exc)}
    try:
        sql = "SELECT ROWID, url, total_count, unread_count FROM mailboxes"
        params = []
        if account_uuid:
            sql += " WHERE url LIKE ?"
            params.append(f"%://{account_uuid}/%")
        rows = run_query(conn, sql, params)
    except MailDBError as exc:
        return {"success": False, "error": str(exc)}
    finally:
        conn.close()

    mailboxes = []
    for row in rows:
        uuid, name = parse_mailbox_url(row["url"] or "")
        mailboxes.append({
            "mailbox_id": row["ROWID"],
            "account_uuid": uuid,
            "name": name,
            "url": row["url"],
            "total_count": row["total_count"],
            "unread_count": row["unread_count"],
        })
    return {"success": True, "mailboxes": mailboxes}
```

- [ ] **Step 4: Run test to verify it passes**

Run: `cd /Users/max/Documents/GitHub/mail-mcp-bridge && python3 -m unittest tests.test_inbox_tools.ListMailboxesTests -v`
Expected: PASS (3 tests)

- [ ] **Step 5: Register the tool in the MCP server**

In `src/mail_mcp_server.py`, add to the import block:
```python
from list_mailboxes import list_mailboxes
```

In `list_tools()`, add after the `list_accounts` Tool entry:
```python
        ,
        Tool(
            name="list_mailboxes",
            description="List mailboxes (INBOX, Sent, Archive, custom folders). "
                       "Optionally scope to one account with account_uuid. Each "
                       "mailbox includes its mailbox_id (used by search_emails "
                       "and get_mailbox_summary), total and unread counts.",
            inputSchema={
                "type": "object",
                "properties": {
                    "account_uuid": {
                        "type": "string",
                        "description": "Optional account UUID from list_accounts "
                                       "to scope results to one account."
                    }
                }
            }
        )
```

In `call_tool()`, add before the final `else:`:
```python
    elif name == "list_mailboxes":
        result = list_mailboxes(account_uuid=arguments.get("account_uuid"))
        return [TextContent(
            type="text",
            text=json.dumps(result, ensure_ascii=False, indent=2)
        )]
```

- [ ] **Step 6: Verify the server still imports**

Run: `cd /Users/max/Documents/GitHub/mail-mcp-bridge && python3 -c "import sys; sys.path.insert(0,'src'); import mail_mcp_server; print('ok')"`
Expected: `ok`

- [ ] **Step 7: Commit**

```bash
git add src/list_mailboxes.py src/mail_mcp_server.py tests/test_inbox_tools.py
git commit -m "feat: add list_mailboxes MCP tool"
```

---

## Task 8: `search_emails`, `list_unread`, `list_recent` tools

**Files:**
- Create: `src/search_emails.py`
- Modify: `src/mail_mcp_server.py`
- Test: `tests/test_inbox_tools.py`

- [ ] **Step 1: Write the failing test**

Append to `tests/test_inbox_tools.py` (before the `if __name__` line; add `import search_emails as search_mod` to the top imports):
```python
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
```

- [ ] **Step 2: Run test to verify it fails**

Run: `cd /Users/max/Documents/GitHub/mail-mcp-bridge && python3 -m unittest tests.test_inbox_tools.SearchEmailsTests -v`
Expected: FAIL — `ModuleNotFoundError: No module named 'search_emails'`

- [ ] **Step 3: Write minimal implementation**

Create `src/search_emails.py`:
```python
#!/usr/bin/env python3
"""MCP tools: search_emails, list_unread, list_recent."""

import os

from mail_db import connect, query_messages, MailDBError


def _default_limit():
    try:
        return int(os.environ.get("MAIL_SEARCH_LIMIT", "50"))
    except ValueError:
        return 50


def search_emails(subject=None, from_address=None, to_address=None,
                  mailbox_id=None, account_uuid=None, unread_only=False,
                  flagged_only=False, date_after=None, date_before=None,
                  days=None, limit=None, offset=0):
    """Search emails by metadata filters. Returns a paginated result envelope."""
    limit = limit if limit else _default_limit()
    offset = offset or 0
    try:
        conn = connect()
    except MailDBError as exc:
        return {"success": False, "error": str(exc)}
    try:
        total, results = query_messages(
            conn,
            subject=subject, from_address=from_address, to_address=to_address,
            mailbox_id=mailbox_id, account_uuid=account_uuid,
            unread_only=unread_only, flagged_only=flagged_only,
            date_after=date_after, date_before=date_before, days=days,
            limit=limit, offset=offset)
        return {
            "success": True,
            "total_match_count": total,
            "limit": limit,
            "offset": offset,
            "results": results,
        }
    except MailDBError as exc:
        return {"success": False, "error": str(exc)}
    except ValueError as exc:
        return {"success": False, "error": f"Invalid filter value: {exc}"}
    finally:
        conn.close()


def list_unread(account_uuid=None, mailbox_id=None, limit=None, offset=0):
    """Convenience wrapper: unread emails, optionally scoped."""
    return search_emails(account_uuid=account_uuid, mailbox_id=mailbox_id,
                         unread_only=True, limit=limit, offset=offset)


def list_recent(account_uuid=None, mailbox_id=None, days=None,
                limit=None, offset=0):
    """Convenience wrapper: most recent emails, optionally within `days`."""
    return search_emails(account_uuid=account_uuid, mailbox_id=mailbox_id,
                         days=days, limit=limit, offset=offset)
```

- [ ] **Step 4: Run test to verify it passes**

Run: `cd /Users/max/Documents/GitHub/mail-mcp-bridge && python3 -m unittest tests.test_inbox_tools.SearchEmailsTests -v`
Expected: PASS (8 tests)

- [ ] **Step 5: Register the tools in the MCP server**

In `src/mail_mcp_server.py`, add to the import block:
```python
from search_emails import search_emails, list_unread, list_recent
```

In `list_tools()`, add after the `list_mailboxes` Tool entry:
```python
        ,
        Tool(
            name="search_emails",
            description="Search emails by metadata. All filters optional and "
                       "combine with AND: subject, from_address, to_address "
                       "(substring matches), mailbox_id, account_uuid, "
                       "unread_only, flagged_only, date_after, date_before "
                       "(ISO dates). Results are paginated (limit/offset), "
                       "sorted newest first. Each result includes a message_id "
                       "you can pass to read_email for full content.",
            inputSchema={
                "type": "object",
                "properties": {
                    "subject": {"type": "string", "description": "Substring match on subject."},
                    "from_address": {"type": "string", "description": "Substring match on sender name or address."},
                    "to_address": {"type": "string", "description": "Substring match on a recipient name or address."},
                    "mailbox_id": {"type": "number", "description": "Scope to one mailbox (from list_mailboxes)."},
                    "account_uuid": {"type": "string", "description": "Scope to one account (from list_accounts)."},
                    "unread_only": {"type": "boolean", "description": "Only unread emails."},
                    "flagged_only": {"type": "boolean", "description": "Only flagged emails."},
                    "date_after": {"type": "string", "description": "ISO date; include emails received on/after this."},
                    "date_before": {"type": "string", "description": "ISO date; include emails received before this."},
                    "limit": {"type": "number", "description": "Max results (default MAIL_SEARCH_LIMIT, 50)."},
                    "offset": {"type": "number", "description": "Pagination offset (default 0)."}
                }
            }
        ),
        Tool(
            name="list_unread",
            description="List unread emails, optionally scoped to an account or "
                       "mailbox. Paginated, newest first. Shortcut for "
                       "search_emails with unread_only=true.",
            inputSchema={
                "type": "object",
                "properties": {
                    "account_uuid": {"type": "string", "description": "Optional account scope."},
                    "mailbox_id": {"type": "number", "description": "Optional mailbox scope."},
                    "limit": {"type": "number", "description": "Max results (default 50)."},
                    "offset": {"type": "number", "description": "Pagination offset (default 0)."}
                }
            }
        ),
        Tool(
            name="list_recent",
            description="List the most recent emails, optionally scoped to an "
                       "account or mailbox and limited to the last `days` days. "
                       "Paginated, newest first.",
            inputSchema={
                "type": "object",
                "properties": {
                    "account_uuid": {"type": "string", "description": "Optional account scope."},
                    "mailbox_id": {"type": "number", "description": "Optional mailbox scope."},
                    "days": {"type": "number", "description": "Only emails from the last N days."},
                    "limit": {"type": "number", "description": "Max results (default 50)."},
                    "offset": {"type": "number", "description": "Pagination offset (default 0)."}
                }
            }
        )
```

In `call_tool()`, add before the final `else:`:
```python
    elif name == "search_emails":
        result = search_emails(
            subject=arguments.get("subject"),
            from_address=arguments.get("from_address"),
            to_address=arguments.get("to_address"),
            mailbox_id=arguments.get("mailbox_id"),
            account_uuid=arguments.get("account_uuid"),
            unread_only=arguments.get("unread_only", False),
            flagged_only=arguments.get("flagged_only", False),
            date_after=arguments.get("date_after"),
            date_before=arguments.get("date_before"),
            limit=arguments.get("limit"),
            offset=arguments.get("offset", 0),
        )
        return [TextContent(
            type="text",
            text=json.dumps(result, ensure_ascii=False, indent=2)
        )]

    elif name == "list_unread":
        result = list_unread(
            account_uuid=arguments.get("account_uuid"),
            mailbox_id=arguments.get("mailbox_id"),
            limit=arguments.get("limit"),
            offset=arguments.get("offset", 0),
        )
        return [TextContent(
            type="text",
            text=json.dumps(result, ensure_ascii=False, indent=2)
        )]

    elif name == "list_recent":
        result = list_recent(
            account_uuid=arguments.get("account_uuid"),
            mailbox_id=arguments.get("mailbox_id"),
            days=arguments.get("days"),
            limit=arguments.get("limit"),
            offset=arguments.get("offset", 0),
        )
        return [TextContent(
            type="text",
            text=json.dumps(result, ensure_ascii=False, indent=2)
        )]
```

- [ ] **Step 6: Verify the server still imports**

Run: `cd /Users/max/Documents/GitHub/mail-mcp-bridge && python3 -c "import sys; sys.path.insert(0,'src'); import mail_mcp_server; print('ok')"`
Expected: `ok`

- [ ] **Step 7: Commit**

```bash
git add src/search_emails.py src/mail_mcp_server.py tests/test_inbox_tools.py
git commit -m "feat: add search_emails, list_unread, list_recent MCP tools"
```

---

## Task 9: `get_mailbox_summary` tool

**Files:**
- Create: `src/get_mailbox_summary.py`
- Modify: `src/mail_mcp_server.py`
- Test: `tests/test_inbox_tools.py`

- [ ] **Step 1: Write the failing test**

Append to `tests/test_inbox_tools.py` (before the `if __name__` line; add `import get_mailbox_summary as summary_mod` to the top imports):
```python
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
```

- [ ] **Step 2: Run test to verify it fails**

Run: `cd /Users/max/Documents/GitHub/mail-mcp-bridge && python3 -m unittest tests.test_inbox_tools.GetMailboxSummaryTests -v`
Expected: FAIL — `ModuleNotFoundError: No module named 'get_mailbox_summary'`

- [ ] **Step 3: Write minimal implementation**

Create `src/get_mailbox_summary.py`:
```python
#!/usr/bin/env python3
"""MCP tool: summary statistics for a single mailbox."""

from mail_db import connect, run_query, epoch_to_iso, MailDBError


def get_mailbox_summary(mailbox_id):
    """Return counts, date range, and top senders for one mailbox."""
    try:
        conn = connect()
    except MailDBError as exc:
        return {"success": False, "error": str(exc)}
    try:
        stats = run_query(conn, """
            SELECT COUNT(*) AS total,
                   SUM(CASE WHEN read = 0 THEN 1 ELSE 0 END) AS unread,
                   SUM(CASE WHEN flagged = 1 THEN 1 ELSE 0 END) AS flagged,
                   MIN(date_received) AS oldest,
                   MAX(date_received) AS newest
            FROM messages WHERE mailbox = ?
        """, [mailbox_id])[0]

        top = run_query(conn, """
            SELECT a.comment AS name, a.address AS address, COUNT(*) AS cnt
            FROM messages m
            LEFT JOIN addresses a ON m.sender = a.ROWID
            WHERE m.mailbox = ?
            GROUP BY m.sender
            ORDER BY cnt DESC
            LIMIT 5
        """, [mailbox_id])
    except MailDBError as exc:
        return {"success": False, "error": str(exc)}
    finally:
        conn.close()

    top_senders = []
    for row in top:
        address = row["address"] or ""
        name = row["name"]
        top_senders.append({
            "from": f"{name} <{address}>" if name else address,
            "count": row["cnt"],
        })

    return {
        "success": True,
        "mailbox_id": mailbox_id,
        "total": stats["total"] or 0,
        "unread": stats["unread"] or 0,
        "flagged": stats["flagged"] or 0,
        "oldest_date": epoch_to_iso(stats["oldest"]),
        "newest_date": epoch_to_iso(stats["newest"]),
        "top_senders": top_senders,
    }
```

- [ ] **Step 4: Run test to verify it passes**

Run: `cd /Users/max/Documents/GitHub/mail-mcp-bridge && python3 -m unittest tests.test_inbox_tools.GetMailboxSummaryTests -v`
Expected: PASS (4 tests)

- [ ] **Step 5: Register the tool in the MCP server**

In `src/mail_mcp_server.py`, add to the import block:
```python
from get_mailbox_summary import get_mailbox_summary
```

In `list_tools()`, add after the `list_recent` Tool entry:
```python
        ,
        Tool(
            name="get_mailbox_summary",
            description="Get summary statistics for one mailbox: total / unread "
                       "/ flagged counts, oldest and newest email dates, and the "
                       "top 5 senders by volume. Use it for a quick overview "
                       "before drilling in with search_emails.",
            inputSchema={
                "type": "object",
                "properties": {
                    "mailbox_id": {
                        "type": "number",
                        "description": "Mailbox ID from list_mailboxes."
                    }
                },
                "required": ["mailbox_id"]
            }
        )
```

In `call_tool()`, add before the final `else:`:
```python
    elif name == "get_mailbox_summary":
        mailbox_id = arguments.get("mailbox_id")
        if mailbox_id is None:
            return [TextContent(
                type="text",
                text="Error: Missing mailbox_id parameter"
            )]
        result = get_mailbox_summary(mailbox_id)
        return [TextContent(
            type="text",
            text=json.dumps(result, ensure_ascii=False, indent=2)
        )]
```

- [ ] **Step 6: Verify the server still imports**

Run: `cd /Users/max/Documents/GitHub/mail-mcp-bridge && python3 -c "import sys; sys.path.insert(0,'src'); import mail_mcp_server; print('ok')"`
Expected: `ok`

- [ ] **Step 7: Commit**

```bash
git add src/get_mailbox_summary.py src/mail_mcp_server.py tests/test_inbox_tools.py
git commit -m "feat: add get_mailbox_summary MCP tool"
```

---

## Task 10: Refactor `get_email_path.py` onto `mail_db`

**Files:**
- Modify: `src/get_email_path.py`

This removes duplicated SQLite-connect and mailbox-URL-parse logic. Behaviour is unchanged.

- [ ] **Step 1: Confirm current behaviour passes**

Run: `cd /Users/max/Documents/GitHub/mail-mcp-bridge && python3 -m unittest discover tests -v`
Expected: PASS (existing attachment + mail_db + inbox tool tests)

- [ ] **Step 2: Replace the connection and URL-parsing logic**

In `src/get_email_path.py`:

Replace the imports block (lines 13-20, from `import sqlite3` through `MAIL_V10_PATH = ...`) with:
```python
import sys
import subprocess
from pathlib import Path

from mail_db import connect, parse_mailbox_url, MailDBError

MAIL_V10_PATH = Path.home() / "Library/Mail/V10"
```

Replace the body of `get_email_path()` from the `if not MAIL_DB_PATH.exists():` check through the `conn = sqlite3.connect(...)` / `cursor = conn.cursor()` lines with:
```python
    try:
        conn = connect()
    except MailDBError as exc:
        raise FileNotFoundError(str(exc))
    cursor = conn.cursor()
```

Replace the mailbox-URL parsing block (the `if not mailbox_url.startswith('imap://'):` check, the `import urllib.parse`, and the manual `parts = ...` / `account_uuid = ...` / `mailbox_path = ...` lines) with:
```python
        account_uuid, mailbox_path = parse_mailbox_url(mailbox_url)
        if not account_uuid:
            return None
```

Leave the rest of the function (building `mbox_path`, the `find` subprocess, the `finally: conn.close()`) unchanged.

- [ ] **Step 3: Verify behaviour still works**

Run: `cd /Users/max/Documents/GitHub/mail-mcp-bridge && python3 -c "import sys; sys.path.insert(0,'src'); import get_email_path; print('import ok')" && python3 -m unittest discover tests -v`
Expected: `import ok` then PASS for all tests

- [ ] **Step 4: Smoke test against the real database**

Run (replace with a real Message-ID from your Mail, e.g. via the Copy Message-ID quick action):
```bash
cd /Users/max/Documents/GitHub/mail-mcp-bridge
python3 src/get_email_path.py "<some-real-message-id@example.com>"
```
Expected: prints a real `.emlx` path, same as before the refactor.

- [ ] **Step 5: Commit**

```bash
git add src/get_email_path.py
git commit -m "refactor: use mail_db layer in get_email_path"
```

---

## Task 11: Refactor `get_thread_paths.py` onto `mail_db`

**Files:**
- Modify: `src/get_thread_paths.py`

- [ ] **Step 1: Inspect the current connection logic**

Run: `cd /Users/max/Documents/GitHub/mail-mcp-bridge && sed -n '1,40p' src/get_thread_paths.py`
Expected: shows the imports and the `MAIL_DB_PATH` / `sqlite3.connect(...)` usage.

- [ ] **Step 2: Replace the connection logic**

In `src/get_thread_paths.py`:

Add to the imports near the top:
```python
from mail_db import connect, MailDBError
```

Replace every `sqlite3.connect(str(MAIL_DB_PATH))` call with `connect()`. Where the code currently checks `if not MAIL_DB_PATH.exists():` and raises `FileNotFoundError`, remove that explicit check — `connect()` raises `MailDBError` for a missing database. Wrap each `connect()` call site:
```python
    try:
        conn = connect()
    except MailDBError as exc:
        raise FileNotFoundError(str(exc))
```
Remove the now-unused `import sqlite3` and the `MAIL_DB_PATH` constant if nothing else references them. Keep `MAIL_V10_PATH` if it is still used for path building.

- [ ] **Step 3: Verify behaviour still works**

Run: `cd /Users/max/Documents/GitHub/mail-mcp-bridge && python3 -c "import sys; sys.path.insert(0,'src'); import get_thread_paths; print('import ok')" && python3 -m unittest discover tests -v`
Expected: `import ok` then PASS for all tests

- [ ] **Step 4: Smoke test against the real database**

Run (with a real Message-ID that belongs to a thread):
```bash
cd /Users/max/Documents/GitHub/mail-mcp-bridge
python3 src/get_thread_paths.py "<some-real-message-id@example.com>"
```
Expected: prints the thread's `.emlx` paths, same as before the refactor.

- [ ] **Step 5: Commit**

```bash
git add src/get_thread_paths.py
git commit -m "refactor: use mail_db layer in get_thread_paths"
```

---

## Task 12: Update documentation and manifest

**Files:**
- Modify: `mcp.json`
- Modify: `TOOLS.md`
- Modify: `README.md`
- Modify: `CLAUDE.md`

- [ ] **Step 1: Update `mcp.json`**

In `mcp.json`, extend the `"tools"` array to include the 6 new tool names:
```json
  "tools": [
    "get_email_path",
    "get_thread_paths",
    "read_email",
    "read_thread",
    "extract_attachments",
    "cleanup_attachments",
    "list_accounts",
    "list_mailboxes",
    "search_emails",
    "list_unread",
    "list_recent",
    "get_mailbox_summary"
  ],
```

Add to the `"env_schema"` array:
```json
    {
      "name": "MAIL_SEARCH_LIMIT",
      "description": "Default maximum results for search_emails / list_unread / list_recent (default: 50). Lower values reduce token usage.",
      "required": false,
      "default": "50"
    }
```

- [ ] **Step 2: Update `TOOLS.md`**

Add a documentation section for each of the 6 new tools, matching the existing format in `TOOLS.md` (tool name, purpose, parameters, example response). Use these summaries:
- `list_accounts` — no params; returns accounts with `account_uuid`, `display_name`, `mailbox_count`, `total_unread`.
- `list_mailboxes` — optional `account_uuid`; returns mailboxes with `mailbox_id`, `account_uuid`, `name`, `url`, `total_count`, `unread_count`.
- `search_emails` — optional `subject`, `from_address`, `to_address`, `mailbox_id`, `account_uuid`, `unread_only`, `flagged_only`, `date_after`, `date_before`, `limit`, `offset`; returns `{success, total_match_count, limit, offset, results[]}` where each result row is `{message_id, subject, from, date, read, flagged, mailbox, account_uuid}`.
- `list_unread` — optional `account_uuid`, `mailbox_id`, `limit`, `offset`; same envelope as `search_emails`.
- `list_recent` — optional `account_uuid`, `mailbox_id`, `days`, `limit`, `offset`; same envelope.
- `get_mailbox_summary` — required `mailbox_id`; returns `{success, mailbox_id, total, unread, flagged, oldest_date, newest_date, top_senders[]}`.

Note in the section intro that these tools do metadata-only discovery: take a `message_id` from any result row and pass it to `read_email` / `read_thread` for full content.

- [ ] **Step 3: Update `README.md`**

In the Features list, add a bullet:
```markdown
- 🔍 **Inbox Exploration** - List accounts and mailboxes, search and filter emails by sender, subject, date, read/flagged status — no Message-ID needed to start
```

- [ ] **Step 4: Update `CLAUDE.md`**

In the "Architecture" → "Module map" section, add:
```markdown
- `mail_db.py` — shared read-only SQLite query layer (`connect()`, `parse_mailbox_url()`, `query_messages()`). Used by the exploration tools and by `get_email_path.py` / `get_thread_paths.py`.
- `list_accounts.py` / `list_mailboxes.py` / `search_emails.py` / `get_mailbox_summary.py` — metadata discovery tools (search/browse without a known Message-ID).
```

Update the tool count line: there are now 12 tools (6 original + 6 exploration). Update the env-var list to include `MAIL_SEARCH_LIMIT` (default 50 — result cap for `search_emails` / `list_unread` / `list_recent`).

- [ ] **Step 5: Run the full test suite**

Run: `cd /Users/max/Documents/GitHub/mail-mcp-bridge && python3 -m unittest discover tests -v`
Expected: PASS (all tests across `test_attachment_path_safety`, `test_mail_db`, `test_inbox_tools`)

- [ ] **Step 6: Commit**

```bash
git add mcp.json TOOLS.md README.md CLAUDE.md
git commit -m "docs: document inbox exploration tools and MAIL_SEARCH_LIMIT"
```

---

## Self-Review Notes

- **Spec coverage:** All 6 tools (Tasks 6-9), shared `mail_db.py` layer (Tasks 3-5), refactor of both existing modules (Tasks 10-11), `MAIL_SEARCH_LIMIT` env var (Task 8 + 12), error handling for missing/locked DB and bad input (covered in `connect`/`run_query` Task 3, tool wrappers Tasks 6-9), synthetic-fixture testing (Task 2 + tests throughout). `has_attachments` intentionally omitted — documented in the header.
- **Schema risk:** Task 1 verifies column names and the date epoch base before any code is written; contingency instructions are inline in Tasks 2 and 4.
- **Type consistency:** `connect()`, `run_query()`, `parse_mailbox_url()`, `query_messages()`, `epoch_to_iso()`, `iso_to_epoch()`, `MailDBError` are defined in Tasks 3-5 and used with those exact names in Tasks 6-11. The compact result row keys (`message_id`, `subject`, `from`, `date`, `read`, `flagged`, `mailbox`, `account_uuid`) are produced by `_row_to_dict` (Task 5) and asserted identically in tool tests (Tasks 6-9).
