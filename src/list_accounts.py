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
