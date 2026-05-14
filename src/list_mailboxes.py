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
