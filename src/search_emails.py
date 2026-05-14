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
                  days=None, include_deleted=False, limit=None, offset=0):
    """Search emails by metadata filters. Returns a paginated result envelope."""
    limit = limit if limit is not None else _default_limit()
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
            include_deleted=include_deleted,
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


def list_unread(account_uuid=None, mailbox_id=None, include_deleted=False,
                limit=None, offset=0):
    """Convenience wrapper: unread emails, optionally scoped."""
    return search_emails(account_uuid=account_uuid, mailbox_id=mailbox_id,
                         unread_only=True, include_deleted=include_deleted,
                         limit=limit, offset=offset)


def list_recent(account_uuid=None, mailbox_id=None, days=None,
                include_deleted=False, limit=None, offset=0):
    """Convenience wrapper: most recent emails, optionally within `days`."""
    return search_emails(account_uuid=account_uuid, mailbox_id=mailbox_id,
                         days=days, include_deleted=include_deleted,
                         limit=limit, offset=offset)


def list_flagged(account_uuid=None, mailbox_id=None, include_deleted=False,
                 limit=None, offset=0):
    """Convenience wrapper: flagged emails, optionally scoped."""
    return search_emails(account_uuid=account_uuid, mailbox_id=mailbox_id,
                         flagged_only=True, include_deleted=include_deleted,
                         limit=limit, offset=offset)
