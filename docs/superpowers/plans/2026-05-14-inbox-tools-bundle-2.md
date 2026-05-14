# Inbox Tools Bundle 2 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Exclude trashed mail from results by default, add `conversation_id` to result rows, and add a `list_flagged` MCP tool.

**Architecture:** Extends the existing `mail_db.query_messages` query layer with an `include_deleted` flag (default off) and a `conversation_id` output field, threads the flag through the search/list tool wrappers, makes `get_mailbox_summary` exclude trashed mail, and adds one new thin tool wrapper. All changes are small and additive.

**Tech Stack:** Python 3.9+, stdlib `sqlite3`, MCP SDK, `unittest`.

---

## File Structure

**Modify:**
- `tests/mail_db_fixture.py` — add `deleted` column to the `messages` schema + one deleted message row
- `src/mail_db.py` — `query_messages` gains `include_deleted` kwarg + `conversation_id` in output row
- `src/get_mailbox_summary.py` — both queries exclude `deleted` rows
- `src/search_emails.py` — `search_emails`/`list_unread`/`list_recent` gain `include_deleted` passthrough; new `list_flagged`
- `src/mail_mcp_server.py` — `include_deleted` in 3 tool schemas; register `list_flagged`; update module docstring
- `tests/test_mail_db.py` — tests for `include_deleted` + `conversation_id`
- `tests/test_inbox_tools.py` — tests for `include_deleted` passthrough, `get_mailbox_summary` exclusion, `list_flagged`
- `TOOLS.md`, `mcp.json`, `CLAUDE.md` — docs

---

## Task 1: `deleted` filter in `query_messages` + `get_mailbox_summary`

**Files:**
- Modify: `tests/mail_db_fixture.py`
- Modify: `src/mail_db.py`
- Modify: `src/get_mailbox_summary.py`
- Test: `tests/test_mail_db.py`, `tests/test_inbox_tools.py`

- [ ] **Step 1: Add a `deleted` column + deleted row to the fixture**

In `tests/mail_db_fixture.py`, change the `messages` table definition in `SCHEMA` from:
```python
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
```
to:
```python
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
    size INTEGER,
    deleted INTEGER NOT NULL DEFAULT 0
);
```

Change the timestamps line from:
```python
# date_received values: fixed epoch seconds, ascending m1 < m2 < m3 < m4
T1, T2, T3, T4 = 1700000000, 1700100000, 1700200000, 1700300000
```
to:
```python
# date_received values: fixed epoch seconds, ascending m1 < m2 < m3 < m4 < T5
T1, T2, T3, T4, T5 = 1700000000, 1700100000, 1700200000, 1700300000, 1700400000
```

Change the `message_global_data` insert from:
```python
    conn.executemany("INSERT INTO message_global_data VALUES (?,?)", [
        (1, "<m1@example.com>"),
        (2, "<m2@example.com>"),
        (3, "<m3@example.com>"),
        (4, "<m4@example.com>"),
    ])
```
to:
```python
    conn.executemany("INSERT INTO message_global_data VALUES (?,?)", [
        (1, "<m1@example.com>"),
        (2, "<m2@example.com>"),
        (3, "<m3@example.com>"),
        (4, "<m4@example.com>"),
        (5, "<m5@example.com>"),
    ])
```

Change the `messages` insert from:
```python
    # ROWID, global_message_id, sender, subject, date_sent, date_received,
    # mailbox, conversation_id, read, flagged, size
    conn.executemany("INSERT INTO messages VALUES (?,?,?,?,?,?,?,?,?,?,?)", [
        (1, 1, 1, 1, T1, T1, 1, 100, 0, 1, 2048),  # ACCT-A/INBOX  unread flagged
        (2, 2, 2, 2, T2, T2, 1, 101, 1, 0, 1024),  # ACCT-A/INBOX  read
        (3, 3, 3, 3, T3, T3, 2, 102, 1, 0, 512),   # ACCT-A/Sent   read
        (4, 4, 2, 3, T4, T4, 3, 103, 0, 0, 4096),  # ACCT-B/INBOX  unread
    ])
```
to:
```python
    # ROWID, global_message_id, sender, subject, date_sent, date_received,
    # mailbox, conversation_id, read, flagged, size, deleted
    conn.executemany("INSERT INTO messages VALUES (?,?,?,?,?,?,?,?,?,?,?,?)", [
        (1, 1, 1, 1, T1, T1, 1, 100, 0, 1, 2048, 0),  # ACCT-A/INBOX  unread flagged
        (2, 2, 2, 2, T2, T2, 1, 101, 1, 0, 1024, 0),  # ACCT-A/INBOX  read
        (3, 3, 3, 3, T3, T3, 2, 102, 1, 0, 512, 0),   # ACCT-A/Sent   read
        (4, 4, 2, 3, T4, T4, 3, 103, 0, 0, 4096, 0),  # ACCT-B/INBOX  unread
        (5, 5, 1, 1, T5, T5, 1, 104, 0, 0, 256, 1),   # ACCT-A/INBOX  deleted (trashed)
    ])
```

Change the return line from:
```python
    return {"T1": T1, "T2": T2, "T3": T3, "T4": T4}
```
to:
```python
    return {"T1": T1, "T2": T2, "T3": T3, "T4": T4, "T5": T5}
```

- [ ] **Step 2: Run the suite to see what the fixture change breaks**

Run: `cd /Users/max/Documents/GitHub/mail-mcp-bridge && python3 -m unittest discover tests -v`
Expected: FAIL — `tests.test_mail_db` and `tests.test_inbox_tools` have failures because `query_messages` and `get_mailbox_summary` now see the extra `<m5@example.com>` row (e.g. `test_no_filters_returns_all_sorted_desc` gets total 5, `test_summary_counts` gets total 3). This confirms the fixture row is live; the next steps make the code exclude it.

- [ ] **Step 3: Add `include_deleted` to `query_messages`**

In `src/mail_db.py`, change the `query_messages` signature from:
```python
def query_messages(conn, *, subject=None, from_address=None, to_address=None,
                   mailbox_id=None, account_uuid=None, unread_only=False,
                   flagged_only=False, date_after=None, date_before=None,
                   days=None, limit=50, offset=0):
```
to:
```python
def query_messages(conn, *, subject=None, from_address=None, to_address=None,
                   mailbox_id=None, account_uuid=None, unread_only=False,
                   flagged_only=False, date_after=None, date_before=None,
                   days=None, include_deleted=False, limit=50, offset=0):
```

In the same function's docstring, change:
```python
    `days` adds a `date_received >=` cutoff (now minus N days). It and
    `date_after` both constrain how far back results go; passing both is
    allowed but the more restrictive bound simply wins.
    """
```
to:
```python
    `days` adds a `date_received >=` cutoff (now minus N days). It and
    `date_after` both constrain how far back results go; passing both is
    allowed but the more restrictive bound simply wins.

    Trashed mail (messages.deleted = 1) is excluded unless
    `include_deleted=True`.
    """
```

In the same function, immediately after the `if days is not None:` block (the last filter, ending with `params.append(int(time.time()) - int(days) * 86400)`), add:
```python
    if not include_deleted:
        where.append("m.deleted = 0")
```

- [ ] **Step 4: Make `get_mailbox_summary` exclude trashed mail**

In `src/get_mailbox_summary.py`, change the stats query's `WHERE` clause from:
```python
            FROM messages WHERE mailbox = ?
```
to:
```python
            FROM messages WHERE mailbox = ? AND deleted = 0
```

And change the top-senders query's `WHERE` clause from:
```python
            WHERE m.mailbox = ?
```
to:
```python
            WHERE m.mailbox = ? AND m.deleted = 0
```

- [ ] **Step 5: Run the suite to verify existing tests pass again**

Run: `cd /Users/max/Documents/GitHub/mail-mcp-bridge && python3 -m unittest discover tests -v`
Expected: PASS (52 tests) — `query_messages` and `get_mailbox_summary` now exclude `<m5@example.com>` by default, so all pre-existing assertions hold.

- [ ] **Step 6: Add tests for the `include_deleted` behavior**

In `tests/test_mail_db.py`, inside the `QueryMessagesTests` class, after `test_days_window`, add:
```python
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
```

In `tests/test_inbox_tools.py`, inside the `GetMailboxSummaryTests` class, after `test_summary_empty_mailbox`, add:
```python
    def test_summary_excludes_deleted(self):
        # mailbox 1 has m1, m2 (live) and m5 (deleted) in the fixture.
        result = summary_mod.get_mailbox_summary(1)
        self.assertEqual(result["total"], 2)
```

- [ ] **Step 7: Run the suite to verify the new tests pass**

Run: `cd /Users/max/Documents/GitHub/mail-mcp-bridge && python3 -m unittest discover tests -v`
Expected: PASS (56 tests).

- [ ] **Step 8: Commit**

```bash
git add tests/mail_db_fixture.py src/mail_db.py src/get_mailbox_summary.py tests/test_mail_db.py tests/test_inbox_tools.py
git commit -m "feat: exclude trashed mail from query_messages and get_mailbox_summary by default"
```

---

## Task 2: `include_deleted` passthrough on the search/list tools

**Files:**
- Modify: `src/search_emails.py`
- Modify: `src/mail_mcp_server.py`
- Test: `tests/test_inbox_tools.py`

- [ ] **Step 1: Write the failing tests**

In `tests/test_inbox_tools.py`, inside the `SearchEmailsTests` class, after `test_list_recent_no_window`, add:
```python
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
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `cd /Users/max/Documents/GitHub/mail-mcp-bridge && python3 -m unittest tests.test_inbox_tools.SearchEmailsTests -v`
Expected: FAIL — `test_search_include_deleted`, `test_list_recent_include_deleted`, `test_list_unread_include_deleted` raise `TypeError: ... got an unexpected keyword argument 'include_deleted'`. (`test_search_excludes_deleted_by_default` already passes — `query_messages` excludes by default from Task 1.)

- [ ] **Step 3: Add `include_deleted` to the search/list wrappers**

In `src/search_emails.py`, change the `search_emails` signature from:
```python
def search_emails(subject=None, from_address=None, to_address=None,
                  mailbox_id=None, account_uuid=None, unread_only=False,
                  flagged_only=False, date_after=None, date_before=None,
                  days=None, limit=None, offset=0):
```
to:
```python
def search_emails(subject=None, from_address=None, to_address=None,
                  mailbox_id=None, account_uuid=None, unread_only=False,
                  flagged_only=False, date_after=None, date_before=None,
                  days=None, include_deleted=False, limit=None, offset=0):
```

In the same function, change the `query_messages` call from:
```python
        total, results = query_messages(
            conn,
            subject=subject, from_address=from_address, to_address=to_address,
            mailbox_id=mailbox_id, account_uuid=account_uuid,
            unread_only=unread_only, flagged_only=flagged_only,
            date_after=date_after, date_before=date_before, days=days,
            limit=limit, offset=offset)
```
to:
```python
        total, results = query_messages(
            conn,
            subject=subject, from_address=from_address, to_address=to_address,
            mailbox_id=mailbox_id, account_uuid=account_uuid,
            unread_only=unread_only, flagged_only=flagged_only,
            date_after=date_after, date_before=date_before, days=days,
            include_deleted=include_deleted,
            limit=limit, offset=offset)
```

Change `list_unread` from:
```python
def list_unread(account_uuid=None, mailbox_id=None, limit=None, offset=0):
    """Convenience wrapper: unread emails, optionally scoped."""
    return search_emails(account_uuid=account_uuid, mailbox_id=mailbox_id,
                         unread_only=True, limit=limit, offset=offset)
```
to:
```python
def list_unread(account_uuid=None, mailbox_id=None, include_deleted=False,
                limit=None, offset=0):
    """Convenience wrapper: unread emails, optionally scoped."""
    return search_emails(account_uuid=account_uuid, mailbox_id=mailbox_id,
                         unread_only=True, include_deleted=include_deleted,
                         limit=limit, offset=offset)
```

Change `list_recent` from:
```python
def list_recent(account_uuid=None, mailbox_id=None, days=None,
                limit=None, offset=0):
    """Convenience wrapper: most recent emails, optionally within `days`."""
    return search_emails(account_uuid=account_uuid, mailbox_id=mailbox_id,
                         days=days, limit=limit, offset=offset)
```
to:
```python
def list_recent(account_uuid=None, mailbox_id=None, days=None,
                include_deleted=False, limit=None, offset=0):
    """Convenience wrapper: most recent emails, optionally within `days`."""
    return search_emails(account_uuid=account_uuid, mailbox_id=mailbox_id,
                         days=days, include_deleted=include_deleted,
                         limit=limit, offset=offset)
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `cd /Users/max/Documents/GitHub/mail-mcp-bridge && python3 -m unittest tests.test_inbox_tools.SearchEmailsTests -v`
Expected: PASS.

- [ ] **Step 5: Wire `include_deleted` into the MCP server schemas and dispatch**

In `src/mail_mcp_server.py`, in `list_tools()`, the `search_emails` Tool's `inputSchema` `properties` currently ends with:
```python
                    "limit": {"type": "number", "description": "Max results (default MAIL_SEARCH_LIMIT, 50)."},
                    "offset": {"type": "number", "description": "Pagination offset (default 0)."}
```
Change it to:
```python
                    "limit": {"type": "number", "description": "Max results (default MAIL_SEARCH_LIMIT, 50)."},
                    "offset": {"type": "number", "description": "Pagination offset (default 0)."},
                    "include_deleted": {"type": "boolean", "description": "Include trashed mail (default false)."}
```

In the `list_unread` Tool's `inputSchema` `properties`, change:
```python
                    "limit": {"type": "number", "description": "Max results (default 50)."},
                    "offset": {"type": "number", "description": "Pagination offset (default 0)."}
                }
            }
        ),
        Tool(
            name="list_recent",
```
to:
```python
                    "limit": {"type": "number", "description": "Max results (default 50)."},
                    "offset": {"type": "number", "description": "Pagination offset (default 0)."},
                    "include_deleted": {"type": "boolean", "description": "Include trashed mail (default false)."}
                }
            }
        ),
        Tool(
            name="list_recent",
```

In the `list_recent` Tool's `inputSchema` `properties`, change:
```python
                    "limit": {"type": "number", "description": "Max results (default 50)."},
                    "offset": {"type": "number", "description": "Pagination offset (default 0)."}
                }
            }
        )
```
to:
```python
                    "limit": {"type": "number", "description": "Max results (default 50)."},
                    "offset": {"type": "number", "description": "Pagination offset (default 0)."},
                    "include_deleted": {"type": "boolean", "description": "Include trashed mail (default false)."}
                }
            }
        )
```
(Note: the `list_recent` Tool entry is followed by the `get_mailbox_summary` Tool entry — the closing `)` above is `list_recent`'s. Read the file to confirm exact placement.)

In `call_tool()`, change the `search_emails` branch from:
```python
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
```
to:
```python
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
            include_deleted=arguments.get("include_deleted", False),
            limit=arguments.get("limit"),
            offset=arguments.get("offset", 0),
        )
```

Change the `list_unread` branch from:
```python
        result = list_unread(
            account_uuid=arguments.get("account_uuid"),
            mailbox_id=arguments.get("mailbox_id"),
            limit=arguments.get("limit"),
            offset=arguments.get("offset", 0),
        )
```
to:
```python
        result = list_unread(
            account_uuid=arguments.get("account_uuid"),
            mailbox_id=arguments.get("mailbox_id"),
            include_deleted=arguments.get("include_deleted", False),
            limit=arguments.get("limit"),
            offset=arguments.get("offset", 0),
        )
```

Change the `list_recent` branch from:
```python
        result = list_recent(
            account_uuid=arguments.get("account_uuid"),
            mailbox_id=arguments.get("mailbox_id"),
            days=arguments.get("days"),
            limit=arguments.get("limit"),
            offset=arguments.get("offset", 0),
        )
```
to:
```python
        result = list_recent(
            account_uuid=arguments.get("account_uuid"),
            mailbox_id=arguments.get("mailbox_id"),
            days=arguments.get("days"),
            include_deleted=arguments.get("include_deleted", False),
            limit=arguments.get("limit"),
            offset=arguments.get("offset", 0),
        )
```

- [ ] **Step 6: Verify the server still imports and the suite passes**

Run: `cd /Users/max/Documents/GitHub/mail-mcp-bridge && python3 -c "import sys; sys.path.insert(0,'src'); import mail_mcp_server; print('ok')" && python3 -m unittest discover tests -v`
Expected: `ok` then PASS (60 tests).

- [ ] **Step 7: Commit**

```bash
git add src/search_emails.py src/mail_mcp_server.py tests/test_inbox_tools.py
git commit -m "feat: add include_deleted passthrough to search/list MCP tools"
```

---

## Task 3: `conversation_id` on result rows

**Files:**
- Modify: `src/mail_db.py`
- Test: `tests/test_mail_db.py`

- [ ] **Step 1: Update the failing test**

In `tests/test_mail_db.py`, in the `QueryMessagesTests` class, change `test_row_shape` from:
```python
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
```
to:
```python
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
```

- [ ] **Step 2: Run the test to verify it fails**

Run: `cd /Users/max/Documents/GitHub/mail-mcp-bridge && python3 -m unittest tests.test_mail_db.QueryMessagesTests.test_row_shape -v`
Expected: FAIL — `KeyError: 'conversation_id'`.

- [ ] **Step 3: Add `conversation_id` to the query and the row dict**

In `src/mail_db.py`, change `_row_to_dict` from:
```python
def _row_to_dict(row):
    account_uuid, mailbox_name = parse_mailbox_url(row["mailbox_url"] or "")
    address = row["sender_address"] or ""
    name = (row["sender_name"] or "").strip()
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
```
to:
```python
def _row_to_dict(row):
    account_uuid, mailbox_name = parse_mailbox_url(row["mailbox_url"] or "")
    address = row["sender_address"] or ""
    name = (row["sender_name"] or "").strip()
    sender = f"{name} <{address}>" if name else address
    return {
        "message_id": row["message_id_header"],
        "subject": row["subject"],
        "from": sender,
        "date": epoch_to_iso(row["date_received"]),
        "read": bool(row["read"]),
        "flagged": bool(row["flagged"]),
        "conversation_id": row["conversation_id"],
        "mailbox": mailbox_name,
        "account_uuid": account_uuid,
    }
```

In `query_messages`, change the rows `SELECT` from:
```python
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
```
to:
```python
    rows = run_query(conn, f"""
        SELECT m.ROWID,
               mgd.message_id_header,
               s.subject,
               a.address AS sender_address,
               a.comment AS sender_name,
               m.date_received,
               m.read,
               m.flagged,
               m.conversation_id,
               mb.url AS mailbox_url
        FROM messages m {joins} {where_sql}
        ORDER BY m.date_received DESC
        LIMIT ? OFFSET ?
    """, params + [limit, offset])
```

In the `query_messages` docstring, change:
```python
    Each row_dict has keys: message_id, subject, from, date, read,
    flagged, mailbox, account_uuid.
```
to:
```python
    Each row_dict has keys: message_id, subject, from, date, read,
    flagged, conversation_id, mailbox, account_uuid.
```

- [ ] **Step 4: Run the suite to verify it passes**

Run: `cd /Users/max/Documents/GitHub/mail-mcp-bridge && python3 -m unittest discover tests -v`
Expected: PASS (60 tests).

- [ ] **Step 5: Add a dedicated test for `conversation_id`**

In `tests/test_mail_db.py`, in the `QueryMessagesTests` class, after `test_include_deleted_with_mailbox_filter`, add:
```python
    def test_conversation_id_in_rows(self):
        _, rows = mail_db.query_messages(self.conn)
        by_id = {r["message_id"]: r for r in rows}
        self.assertEqual(by_id["<m1@example.com>"]["conversation_id"], 100)
        self.assertEqual(by_id["<m4@example.com>"]["conversation_id"], 103)
```

- [ ] **Step 6: Run the suite to verify the new test passes**

Run: `cd /Users/max/Documents/GitHub/mail-mcp-bridge && python3 -m unittest discover tests -v`
Expected: PASS (61 tests).

- [ ] **Step 7: Commit**

```bash
git add src/mail_db.py tests/test_mail_db.py
git commit -m "feat: add conversation_id to query_messages result rows"
```

---

## Task 4: `list_flagged` tool

**Files:**
- Modify: `src/search_emails.py`
- Modify: `src/mail_mcp_server.py`
- Test: `tests/test_inbox_tools.py`

- [ ] **Step 1: Write the failing test**

In `tests/test_inbox_tools.py`, before the `if __name__` line, add a new test class:
```python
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
```

- [ ] **Step 2: Run the test to verify it fails**

Run: `cd /Users/max/Documents/GitHub/mail-mcp-bridge && python3 -m unittest tests.test_inbox_tools.ListFlaggedTests -v`
Expected: FAIL — `AttributeError: module 'search_emails' has no attribute 'list_flagged'`.

- [ ] **Step 3: Add the `list_flagged` wrapper**

In `src/search_emails.py`, after the `list_recent` function (at the end of the file), add:
```python


def list_flagged(account_uuid=None, mailbox_id=None, include_deleted=False,
                 limit=None, offset=0):
    """Convenience wrapper: flagged emails, optionally scoped."""
    return search_emails(account_uuid=account_uuid, mailbox_id=mailbox_id,
                         flagged_only=True, include_deleted=include_deleted,
                         limit=limit, offset=offset)
```

- [ ] **Step 4: Run the test to verify it passes**

Run: `cd /Users/max/Documents/GitHub/mail-mcp-bridge && python3 -m unittest tests.test_inbox_tools.ListFlaggedTests -v`
Expected: PASS (2 tests).

- [ ] **Step 5: Register `list_flagged` in the MCP server**

In `src/mail_mcp_server.py`, change the import line:
```python
from search_emails import search_emails, list_unread, list_recent
```
to:
```python
from search_emails import search_emails, list_unread, list_recent, list_flagged
```

In `list_tools()`, immediately after the `list_recent` Tool entry (and before the `get_mailbox_summary` Tool entry — read the file to confirm placement), add:
```python
        ,
        Tool(
            name="list_flagged",
            description="List flagged emails, optionally scoped to an account "
                       "or mailbox. Paginated, newest first. Shortcut for "
                       "search_emails with flagged_only=true.",
            inputSchema={
                "type": "object",
                "properties": {
                    "account_uuid": {"type": "string", "description": "Optional account scope."},
                    "mailbox_id": {"type": "number", "description": "Optional mailbox scope."},
                    "limit": {"type": "number", "description": "Max results (default 50)."},
                    "offset": {"type": "number", "description": "Pagination offset (default 0)."},
                    "include_deleted": {"type": "boolean", "description": "Include trashed mail (default false)."}
                }
            }
        )
```

In `call_tool()`, immediately after the `list_recent` branch (and before the `get_mailbox_summary` branch), add:
```python
    elif name == "list_flagged":
        result = list_flagged(
            account_uuid=arguments.get("account_uuid"),
            mailbox_id=arguments.get("mailbox_id"),
            include_deleted=arguments.get("include_deleted", False),
            limit=arguments.get("limit"),
            offset=arguments.get("offset", 0),
        )
        return [TextContent(
            type="text",
            text=json.dumps(result, ensure_ascii=False, indent=2)
        )]
```

- [ ] **Step 6: Verify the server still imports and the suite passes**

Run: `cd /Users/max/Documents/GitHub/mail-mcp-bridge && python3 -c "import sys; sys.path.insert(0,'src'); import mail_mcp_server; print('ok')" && python3 -m unittest discover tests -v`
Expected: `ok` then PASS (63 tests).

- [ ] **Step 7: Commit**

```bash
git add src/search_emails.py src/mail_mcp_server.py tests/test_inbox_tools.py
git commit -m "feat: add list_flagged MCP tool"
```

---

## Task 5: Documentation and manifest

**Files:**
- Modify: `mcp.json`
- Modify: `TOOLS.md`
- Modify: `CLAUDE.md`
- Modify: `src/mail_mcp_server.py` (module docstring only)

- [ ] **Step 1: Update `mcp.json`**

In `mcp.json`, the `"tools"` array currently ends with `"get_mailbox_summary"`. Add `"list_flagged"` to it. Read the file to confirm exact formatting, then make the array read (order: keep the existing 12, append `list_flagged`):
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
    "get_mailbox_summary",
    "list_flagged"
  ],
```

- [ ] **Step 2: Update `TOOLS.md`**

Read `TOOLS.md` first. Make these edits, matching the existing format:
1. Update the header tool count from "12" to "13 MCP tools".
2. Add a table-of-contents entry and a full documentation section for `list_flagged` — params: `account_uuid` (optional), `mailbox_id` (optional), `include_deleted` (optional boolean, default false), `limit` (optional), `offset` (optional); returns the same paginated envelope as `search_emails`/`list_unread`. Describe it as "shortcut for `search_emails` with `flagged_only=true`". Place it next to `list_unread` / `list_recent`.
3. In the parameter tables for `search_emails`, `list_unread`, and `list_recent`, add an `include_deleted` row: optional boolean, default false — "Include trashed mail. Trashed mail is excluded by default."
4. In the documented result-row shape (the `{message_id, subject, from, date, read, flagged, mailbox, account_uuid}` JSON shown for `search_emails`/`list_unread`/`list_recent`/`list_flagged`), add `conversation_id` between `flagged` and `mailbox`. Add a sentence: "`conversation_id` groups emails in the same thread — useful for deciding when to call `read_thread`."
5. In the `get_mailbox_summary` section, add a sentence noting its counts exclude trashed (deleted) mail.

- [ ] **Step 3: Update `CLAUDE.md`**

Read `CLAUDE.md` first. Make these edits:
1. In the `mail_mcp_server.py` module-map line, change "registers 12 tools" to "registers 13 tools".
2. In the line listing the tools / "12 tools (6 original + 6 exploration)", update to "13 tools (6 original + 7 exploration)" and add `list_flagged` to the listed tool names.
3. In the `list_accounts.py / list_mailboxes.py / ...` module-map line, no change needed (search_emails.py already listed).

- [ ] **Step 4: Update the `src/mail_mcp_server.py` module docstring**

In `src/mail_mcp_server.py`, the module docstring currently lists twelve tools. Add `list_flagged` to the numbered list (as item 13) and change the count word from "twelve" to "thirteen". ONLY edit the docstring — no code changes in this step.

- [ ] **Step 5: Verify**

Run: `cd /Users/max/Documents/GitHub/mail-mcp-bridge && python3 -c "import json; json.load(open('mcp.json')); print('mcp.json valid')" && python3 -m unittest discover tests -v`
Expected: `mcp.json valid` then PASS (63 tests).

- [ ] **Step 6: Commit**

```bash
git add mcp.json TOOLS.md CLAUDE.md src/mail_mcp_server.py
git commit -m "docs: document list_flagged, include_deleted, and conversation_id"
```

---

## Self-Review Notes

- **Spec coverage:** `deleted` filter on `query_messages` (Task 1) + tool passthrough (Task 2); `get_mailbox_summary` always-exclude (Task 1); `conversation_id` on rows (Task 3); `list_flagged` tool (Task 4); fixture `deleted` column + row (Task 1); docs (Task 5). All spec sections covered.
- **Sequencing:** Task 1 bundles the fixture change with the `query_messages` + `get_mailbox_summary` changes because the shared fixture forces them atomic — adding the deleted row without the exclusion logic would break the suite. Tasks 2-5 each leave the suite green.
- **Type consistency:** `include_deleted` keyword (default `False`) is used identically in `query_messages` (Task 1), `search_emails`/`list_unread`/`list_recent` (Task 2), and `list_flagged` (Task 4). The result-row key `conversation_id` defined in `_row_to_dict` (Task 3) matches the test assertions and the docs (Task 5). Test counts: 52 → 56 (Task 1) → 60 (Task 2) → 61 (Task 3) → 63 (Task 4) → 63 (Task 5).
