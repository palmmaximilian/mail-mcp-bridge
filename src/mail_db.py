#!/usr/bin/env python3
"""Shared read-only query layer for the macOS Mail Envelope Index database."""

import sqlite3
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
