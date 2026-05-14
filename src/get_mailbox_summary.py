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
            FROM messages WHERE mailbox = ? AND deleted = 0
        """, [mailbox_id])[0]

        top = run_query(conn, """
            SELECT a.comment AS name, a.address AS address, COUNT(*) AS cnt
            FROM messages m
            LEFT JOIN addresses a ON m.sender = a.ROWID
            WHERE m.mailbox = ? AND m.deleted = 0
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
