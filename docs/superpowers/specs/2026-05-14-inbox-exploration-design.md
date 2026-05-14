# Inbox Exploration & Search — Design

**Date:** 2026-05-14
**Status:** Approved (design phase)

## Goal

Extend Mail MCP Bridge from "open a known Message-ID" to "explore and discover."
Give AI assistants read-only tools to list mail accounts, browse mailboxes, and
search/filter emails by metadata. Discovery is metadata-only; once an email is
found, the AI uses the existing `read_email` / `read_thread` tools to open it
fully.

## Scope

**In scope:**
- 6 new MCP tools for account/mailbox listing and metadata search
- A shared read-only SQLite query layer (`mail_db.py`)
- Refactor of existing `get_email_path.py` / `get_thread_paths.py` onto that layer

**Out of scope (explicitly deferred):**
- Full-text search inside email bodies (future phase)
- Any write access to the Mail database (read-only only)
- New attachment functionality

## Decisions

| Question | Decision |
|----------|----------|
| Search depth | Metadata-only discovery; full-body read via existing `read_email` |
| Tool surface | Many specific tools (6), not one mega-tool |
| Large result sets | `limit` + `offset` paging, compact result rows, rich filters |
| Code structure | Shared `mail_db.py` query layer + thin tool modules (refactors existing duplication) |

## Architecture

### New module: `src/mail_db.py`

Shared read-only query layer used by all new tools and the two refactored ones.

- `connect()` — opens `~/Library/Mail/V10/MailData/Envelope Index` in read-only
  URI mode (`file:...?mode=ro`). Catches `sqlite3.OperationalError` and surfaces
  a clean "database locked" error. Read-only connection cannot corrupt Mail data.
- `parse_mailbox_url(url)` → `(account_uuid, mailbox_name)`. Extracted from logic
  currently duplicated in `get_email_path.py`.
- `query_messages(filters, limit, offset)` — core parameterised SELECT joining
  `messages` + `subjects` + `addresses` + `recipients` + `mailboxes` +
  `message_global_data`. Returns `(total_match_count, rows)`. All four
  list/search tools call this.
- Row → dict mapper producing the compact result row (below).

### Tool modules (thin, on top of `mail_db.py`)

- `src/list_accounts.py`
- `src/list_mailboxes.py`
- `src/search_emails.py` — also hosts the `list_unread` / `list_recent` wrappers
  (same `query_messages` call with preset filters)
- `src/get_mailbox_summary.py`

### Refactor (debt cleanup, part of this work)

`get_email_path.py` and `get_thread_paths.py` currently duplicate SQLite connect
and mailbox-URL parsing. Both move onto `mail_db.connect()` and
`mail_db.parse_mailbox_url()`.

### Server

`mail_mcp_server.py` registers the 6 new tools. Total tool count: 12.

### Accounts caveat

`Envelope Index` stores no account *names* — only account UUIDs embedded in
mailbox URLs. `list_accounts` derives the account list from distinct UUIDs and
makes a best-effort attempt to read display names from `Accounts.plist`. If that
read fails (e.g. sandbox restriction), it falls back to the UUID as the name.

## Tools

### `list_accounts`
- Args: none
- Returns: `[{account_uuid, display_name, mailbox_count, total_unread}]`

### `list_mailboxes`
- Args: `account_uuid` (optional — scopes to one account)
- Returns: `[{mailbox_id, account_uuid, name, url, total_count, unread_count}]`
- Counts come straight from the cached columns in the `mailboxes` table.

### `search_emails`
- Args (all optional): `subject`, `from_address`, `to_address` (substring
  matches), `mailbox_id`, `account_uuid`, `unread_only`, `flagged_only`,
  `date_after`, `date_before` (ISO date strings), `limit` (default 50, override
  via env `MAIL_SEARCH_LIMIT`), `offset` (default 0)
- Sort: `date_received` DESC
- Returns: `{success, total_match_count, limit, offset, results: [row, ...]}`

### `list_unread`
- Args: `account_uuid` / `mailbox_id` (optional scope), `limit`, `offset`
- Equivalent to `search_emails` with `unread_only=true`.

### `list_recent`
- Args: optional scope (`account_uuid` / `mailbox_id`), `days` (optional time
  window), `limit`, `offset`
- Most recent messages by `date_received`.

### `get_mailbox_summary`
- Args: `mailbox_id`
- Returns: `{total, unread, flagged, oldest_date, newest_date, top_senders: [...]}`

## Compact result row

```
{
  message_id: "<abc@example.com>",   // feeds directly into existing read_email
  subject: "...",
  from: "Name <addr>",
  date: "2026-05-14T10:30:00",
  read: true,
  flagged: false,
  has_attachments: true,             // best-effort from flags bit; omitted if not derivable
  mailbox: "INBOX",
  account_uuid: "..."
}
```

Discovery flow: search/list tool → `message_id` → existing `read_email` or
`read_thread` to open the full content.

## Error handling

- Mail DB missing → `{success: false, error: "Mail database not found"}`
  (matches existing pattern)
- Mail DB locked → `{success: false, error: "Mail database locked — close Mail or retry"}`
- Invalid `mailbox_id` / `account_uuid` → empty results, no crash
- Read-only connection — cannot corrupt Mail data
- All tools return the existing `{success: bool, ...}` JSON envelope

## Testing

New `tests/test_mail_db.py` (unittest, consistent with existing
`test_attachment_path_safety.py` style). Builds a synthetic SQLite fixture
matching the relevant subset of the `Envelope Index` schema — no dependency on a
real Mail database.

Coverage:
- Filter combinations in `query_messages`
- `limit` / `offset` pagination correctness and `total_match_count`
- `parse_mailbox_url` across URL shapes
- Locked-database handling
- Smoke test: refactored `get_email_path` / `get_thread_paths` still resolve
  correctly against the fixture

## Env vars (new)

- `MAIL_SEARCH_LIMIT` — default result limit for `search_emails` / `list_unread`
  / `list_recent` (default: 50)
