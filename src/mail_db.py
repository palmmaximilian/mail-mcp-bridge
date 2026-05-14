#!/usr/bin/env python3
"""Shared read-only query layer for the macOS Mail Envelope Index database."""

import sqlite3
import time
from datetime import datetime
from pathlib import Path
from urllib.parse import urlparse, unquote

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
            raise MailDBError("Mail database locked — close Mail or retry") from exc
        raise MailDBError(str(exc)) from exc


def table_columns(conn, table):
    """Return the set of column names for a table."""
    if not table.isidentifier():
        raise MailDBError(f"Invalid table name: {table!r}")
    rows = conn.execute(f"PRAGMA table_info({table})").fetchall()
    return {row[1] for row in rows}


def parse_mailbox_url(url):
    """Split a mailbox URL into (account_uuid, mailbox_name).

    Scheme-agnostic: handles imap://, pop://, ews://, local:// etc.
    Returns ("", "") for empty input. A non-empty string with no
    scheme yields ("", <string>) since urlparse treats it as a path.
    """
    if not url:
        return ("", "")
    parsed = urlparse(url)
    account_uuid = parsed.netloc
    mailbox_name = unquote(parsed.path).strip("/")
    return (account_uuid, mailbox_name)


# Date helpers use local-time semantics intentionally: this is a personal
# single-machine tool and the user reasons in local time. The exact epoch
# base of the Envelope Index timestamps is confirmed by the deferred schema
# verification step (see epoch_to_iso docstring) — revisit if it differs.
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


def query_messages(conn, *, subject=None, from_address=None, to_address=None,
                   mailbox_id=None, account_uuid=None, unread_only=False,
                   flagged_only=False, date_after=None, date_before=None,
                   days=None, include_deleted=False, limit=50, offset=0):
    """Query messages by metadata filters.

    Returns (total_match_count, [row_dict, ...]). Rows are sorted by
    date_received descending. All filters are optional and combine with AND.

    Each row_dict has keys: message_id, subject, from, date, read,
    flagged, conversation_id, mailbox, account_uuid.

    `days` adds a `date_received >=` cutoff (now minus N days). It and
    `date_after` both constrain how far back results go; passing both is
    allowed but the more restrictive bound simply wins.

    Trashed mail (messages.deleted = 1) is excluded unless
    `include_deleted=True`.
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
    if not include_deleted:
        where.append("m.deleted = 0")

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
               m.conversation_id,
               mb.url AS mailbox_url
        FROM messages m {joins} {where_sql}
        ORDER BY m.date_received DESC
        LIMIT ? OFFSET ?
    """, params + [limit, offset])

    return total, [_row_to_dict(r) for r in rows]
