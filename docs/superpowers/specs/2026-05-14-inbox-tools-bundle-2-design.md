# Inbox Tools Bundle 2 — Design

**Date:** 2026-05-14
**Status:** Approved (design phase)

## Goal

Three small improvements to the inbox-exploration tools shipped in bundle 1:
exclude trashed mail from results by default, expose `conversation_id` on
result rows so an AI can pivot from a search hit straight into `read_thread`,
and add a `list_flagged` convenience tool.

## Scope

**In scope:**
- A `deleted` filter on `mail_db.query_messages` (exclude trashed mail by default)
- `conversation_id` added to the compact result row
- A new `list_flagged` MCP tool

**Out of scope:** full-text body search, attachment awareness, `display_name`
fix — separate future work.

## Decisions

| Question | Decision |
|----------|----------|
| Deleted-mail default | Exclude by default; `include_deleted=true` opts back in |
| `get_mailbox_summary` deleted handling | Always excludes deleted (no toggle — it's a live-mail overview) |
| Result-row change | Add `conversation_id`; row goes from 8 keys to 9 |

## Part 1: `deleted` filter

The real `messages` table has a `deleted INTEGER NOT NULL DEFAULT 0` column.
Bundle 1 ignored it, so every search/list tool returns trashed mail mixed in
with live mail — surprising and wrong for "my unread" / "search".

- `mail_db.query_messages` gains a keyword argument `include_deleted=False`.
  When `False`, the WHERE clause includes `m.deleted = 0`. When `True`, no
  deleted constraint is added.
- `search_emails`, `list_unread`, `list_recent`, and the new `list_flagged`
  each gain an `include_deleted` parameter (default `False`) that is passed
  through to `query_messages`. Each tool's MCP `inputSchema` documents it as
  an optional boolean.
- `get_mailbox_summary` adds `AND deleted = 0` to both of its queries (the
  stats query and the top-senders query). No toggle — a mailbox summary
  describes live mail.

## Part 2: `conversation_id` on result rows

- `query_messages`'s rows query adds `m.conversation_id` to the SELECT list.
- `mail_db._row_to_dict` adds `"conversation_id": row["conversation_id"]` to
  the returned dict.
- The compact result row documented everywhere becomes:
  `{message_id, subject, from, date, read, flagged, conversation_id, mailbox, account_uuid}`.
- Purpose: an AI that finds an email via `search_emails` can read
  `conversation_id` and knows the hit belongs to a thread, then call
  `read_thread` with the `message_id` to pull the whole conversation.

## Part 3: `list_flagged` tool

- New thin wrapper in `src/search_emails.py`, mirroring `list_unread`:
  `list_flagged(account_uuid=None, mailbox_id=None, include_deleted=False, limit=None, offset=0)`
  → `search_emails(account_uuid=..., mailbox_id=..., flagged_only=True, include_deleted=..., limit=..., offset=...)`.
- Registered in `src/mail_mcp_server.py`: import, a `Tool(...)` entry, and a
  `call_tool` dispatch branch — following the exact pattern of `list_unread`.
- Total MCP tool count goes from 12 to 13.

## Testing

- `tests/mail_db_fixture.py`: add `deleted INTEGER NOT NULL DEFAULT 0` to the
  `messages` table schema, and add one message row with `deleted = 1` so tests
  can verify both exclusion and inclusion. Document the new row.
- `tests/test_mail_db.py`: new tests for `query_messages` — `include_deleted`
  false (default) excludes the deleted row, `include_deleted=True` includes it;
  `conversation_id` present in the row dict. Update existing row-shape
  assertions for the added key.
- `tests/test_inbox_tools.py`: a `list_flagged` test class; `include_deleted`
  passthrough tests for `search_emails` / `list_unread` / `list_recent`;
  confirm `get_mailbox_summary` excludes the deleted row from its counts.
- All existing tests updated where the row shape or fixture counts shift.

## Docs

- `TOOLS.md`: document `list_flagged`; add `include_deleted` to the param
  tables of `search_emails` / `list_unread` / `list_recent`; add
  `conversation_id` to the documented result-row shape; note that
  `get_mailbox_summary` excludes trashed mail.
- `mcp.json`: add `list_flagged` to the `tools` array.
- `CLAUDE.md`: update tool count to 13; mention `list_flagged` in the tool list.
- `src/mail_mcp_server.py` module docstring: add `list_flagged`, bump count.

## Files touched

`src/mail_db.py`, `src/search_emails.py`, `src/mail_mcp_server.py`,
`tests/mail_db_fixture.py`, `tests/test_mail_db.py`, `tests/test_inbox_tools.py`,
`TOOLS.md`, `mcp.json`, `CLAUDE.md`.
