# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## What this is

MCP server that gives AI assistants read access to macOS Mail. Input is an RFC Message-ID (copied from Mail via an Automator Quick Action); the server resolves it to `.emlx` files on disk and parses them. macOS-only, runs locally, never writes to the Mail database.

## Commands

```bash
# Install deps
pip3 install mcp

# Run the MCP server (stdio transport)
python3 src/mail_mcp_server.py

# Run tests (must run from repo root — tests import via `src.` package path)
python3 -m unittest tests.test_attachment_path_safety
python3 -m unittest tests.test_attachment_path_safety.AttachmentPathSafetyTests.test_cleanup_rejects_symlink_escape  # single test

# Most src/*.py modules have a CLI main() for manual debugging, e.g.:
python3 src/get_email_path.py "<message-id@domain.com>"
```

## Architecture

Two-stage lookup, no caching, no persistence:

1. **Locate** — query the SQLite `Envelope Index` DB (`~/Library/Mail/V10/MailData/Envelope Index`) to map Message-ID → file path. Critical detail: the `.emlx` filename is `messages.ROWID`, **not** `remote_id`. Mailbox `url` (`imap://UUID/PATH`) is parsed into a directory path; the file is found with a `find` subprocess.
2. **Parse** — `.emlx` files are: line 1 = byte count, then raw RFC 5322, then a trailing Apple plist. Parser skips line 1, reads until the plist marker, uses Python's `email` module.

Module map:
- `mail_mcp_server.py` — MCP entry point, registers 13 tools, routes calls. Each tool returns JSON with a `success` boolean.
- `get_email_path.py` / `get_thread_paths.py` — SQLite lookups. Threads grouped by `conversation_id`; may include duplicates (same email in Inbox + Archive).
- `parse_email.py` — `.emlx` → structured JSON. Extracts `text/plain` only (no HTML/RTF); decodes headers + body charsets.
- `quote_stripper.py` — removes redundant quoted reply text; used by `read_thread` (not `read_email`).
- `extract_attachments.py` / `cleanup_attachments.py` / `attachment_paths.py` — attachment handling (see Security below).
- `mail_db.py` — shared read-only SQLite query layer (`connect()`, `parse_mailbox_url()`, `query_messages()`). Used by the exploration tools and by `get_email_path.py` / `get_thread_paths.py`.
- `list_accounts.py` / `list_mailboxes.py` / `search_emails.py` / `get_mailbox_summary.py` — metadata discovery tools (search/browse without a known Message-ID).

The 13 tools (6 original + 7 exploration): `get_email_path`, `get_thread_paths`, `read_email`, `read_thread`, `extract_attachments`, `cleanup_attachments`, `list_accounts`, `list_mailboxes`, `search_emails`, `list_unread`, `list_recent`, `get_mailbox_summary`, `list_flagged`. Full API docs in `TOOLS.md`; deeper internals in `ARCHITECTURE.md`.

## Security: attachment paths

Message-IDs are **untrusted input** and must never be used directly as filesystem paths. `attachment_paths.py` is the chokepoint: it base64-encodes the Message-ID into a `mid_<...>` directory name and verifies the resolved path stays under the base dir (blocks `../`, absolute paths, symlink escapes). Any code touching attachment directories must go through `get_message_dir()`. `tests/test_attachment_path_safety.py` is the regression guard — run it after any change to attachment handling.

## Environment variables

- `MAIL_ATTACHMENT_PATH` — base temp dir for extracted attachments (default `/tmp`; a `mail-mcp-attachments` subdir is appended).
- `MAIL_SINGLE_MAX_BODY_LENGTH` — body cap for `read_email` (default 10000; 0 = unlimited).
- `MAIL_THREAD_MAX_BODY_LENGTH` — per-email body cap for `read_thread` (default 1200).
- `MAIL_KEEP_QUOTE_LINES` — quote lines kept by the quote stripper (default 10).
- `MAIL_SEARCH_LIMIT` — result cap for `search_emails` / `list_unread` / `list_recent` (default 50). Lower values reduce token usage.

## Gotchas

- **macOS Mail V10 DB only** — paths hardcoded to `~/Library/Mail/V10/`. If Apple changes the schema, update `MAIL_DB_PATH` / `MAIL_V10_PATH` in `get_email_path.py` and `get_thread_paths.py`.
- **DB locked** — if Mail is running/syncing, SQLite reads can fail with "database is locked".
- **ROWID drift** — Mail rebuilding the DB can change ROWIDs; a stale path means re-query.

## Claude Code plugins

`plugins/` contains a `mail-attachment-analyzer` plugin (commands + skills for email/thread/attachment analysis) plus a marketplace manifest. Separate from the MCP server — only touch when working on plugin behavior.
