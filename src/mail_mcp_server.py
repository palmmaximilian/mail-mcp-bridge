#!/usr/bin/env python3
"""
Mail MCP Server - Enable AI to access macOS Mail emails

Provides thirteen tools:
1. get_email_path - Get file path of a single email
2. get_thread_paths - Get all file paths in an email thread
3. read_email - Parse and read plain text content of a single email (includes attachment metadata)
4. read_thread - Parse and read all emails in an entire thread
5. extract_attachments - Extract specific attachments from an email
6. cleanup_attachments - Clean up temporary attachment directories
7. list_accounts - List all Mail accounts with unread counts
8. list_mailboxes - List mailboxes, optionally filtered by account
9. search_emails - Search emails by subject, sender, date, flags, and more
10. list_unread - List unread emails across all accounts or a specific mailbox
11. list_recent - List emails received within the last N days
12. get_mailbox_summary - Aggregate stats for a mailbox (counts, date range, top senders)
13. list_flagged - List flagged emails across all accounts or a specific mailbox

Run with:
    python3 mail_mcp_server.py
"""

import sys
import json
from pathlib import Path

# Add current directory to Python path
sys.path.insert(0, str(Path(__file__).parent))

from get_email_path import get_email_path as get_single_email_path
from get_thread_paths import get_thread_paths as get_all_thread_paths
from parse_email import parse_email_file
from extract_attachments import extract_attachments
from cleanup_attachments import cleanup_attachments
from list_accounts import list_accounts
from list_mailboxes import list_mailboxes
from search_emails import search_emails, list_unread, list_recent, list_flagged
from get_mailbox_summary import get_mailbox_summary

try:
    from mcp.server import Server
    from mcp.server.stdio import stdio_server
    from mcp.types import Tool, TextContent
except ImportError:
    print("Error: mcp library not installed", file=sys.stderr)
    print("Please run: pip install mcp", file=sys.stderr)
    sys.exit(1)


# Create MCP server
app = Server("mail-server")


@app.list_tools()
async def list_tools() -> list[Tool]:
    """List all available tools"""
    return [
        Tool(
            name="get_email_path",
            description="Get the absolute path to an email file by RFC Message-ID. "
                       "Message-ID is the unique identifier for an email, formatted like <abc123@example.com>. "
                       "Returns the full path to the email file in the filesystem, which can be used to read email content.",
            inputSchema={
                "type": "object",
                "properties": {
                    "message_id": {
                        "type": "string",
                        "description": "RFC Message-ID, e.g. <abc123@example.com>. Can include or exclude angle brackets."
                    }
                },
                "required": ["message_id"]
            }
        ),
        Tool(
            name="get_thread_paths",
            description="Get file paths of all emails in a thread by Message-ID of any email in the thread. "
                       "An email thread is a group of related emails (such as the original email and all replies). "
                       "Returns a list of paths to all email files in the thread, sorted chronologically, "
                       "useful for analyzing complete email conversations.",
            inputSchema={
                "type": "object",
                "properties": {
                    "message_id": {
                        "type": "string",
                        "description": "RFC Message-ID of any email in the thread."
                    }
                },
                "required": ["message_id"]
            }
        ),
        Tool(
            name="read_email",
            description="Parse and read plain text content of an email by RFC Message-ID. "
                       "Returns structured information including subject, sender, recipient, date, body text, etc., "
                       "enabling AI to analyze email content directly without handling raw .emlx files. "
                       "Body text is limited by default but can be overridden for full content access.",
            inputSchema={
                "type": "object",
                "properties": {
                    "message_id": {
                        "type": "string",
                        "description": "RFC Message-ID, e.g. <abc123@example.com>. Can include or exclude angle brackets."
                    },
                    "max_body_length": {
                        "type": "number",
                        "description": "Maximum body length in characters. "
                                     "0 = unlimited. "
                                     "If not specified, uses MAIL_SINGLE_MAX_BODY_LENGTH env var (default: 10000)"
                    }
                },
                "required": ["message_id"]
            }
        ),
        Tool(
            name="read_thread",
            description="Parse and read all emails in a thread by Message-ID of any email in the thread. "
                       "An email thread is a group of related emails (such as the original email and all replies). "
                       "Returns structured content of all emails in the thread, sorted chronologically, "
                       "enabling AI to analyze complete email conversations. "
                       "Email bodies are truncated by default to prevent excessive data in long threads.",
            inputSchema={
                "type": "object",
                "properties": {
                    "message_id": {
                        "type": "string",
                        "description": "RFC Message-ID of any email in the thread."
                    },
                    "max_body_length": {
                        "type": "number",
                        "description": "Maximum body length per email in characters. "
                                     "0 = unlimited. "
                                     "If not specified, uses MAIL_THREAD_MAX_BODY_LENGTH env var (default: 1200)"
                    }
                },
                "required": ["message_id"]
            }
        ),
        Tool(
            name="extract_attachments",
            description="Extract specific attachments from an email by Message-ID and attachment filenames. "
                       "Extracts attachments to a temporary directory (configured by MAIL_ATTACHMENT_PATH env var, "
                       "defaults to /tmp/mail-mcp-attachments). Files are saved in subdirectories named by message-id "
                       "for easy organization and cleanup. Returns the extracted file paths for further processing.",
            inputSchema={
                "type": "object",
                "properties": {
                    "message_id": {
                        "type": "string",
                        "description": "RFC Message-ID, e.g. <abc123@example.com>. Can include or exclude angle brackets."
                    },
                    "filenames": {
                        "type": "array",
                        "items": {"type": "string"},
                        "description": "List of attachment filenames to extract (as shown in read_email attachments list)"
                    }
                },
                "required": ["message_id", "filenames"]
            }
        ),
        Tool(
            name="cleanup_attachments",
            description="Clean up temporary attachment directories created by extract_attachments. "
                       "Removes all files in the specified message-id directories. Use this after processing "
                       "attachments to free up disk space. Supports cleaning up multiple message-ids at once.",
            inputSchema={
                "type": "object",
                "properties": {
                    "message_ids": {
                        "type": "array",
                        "items": {"type": "string"},
                        "description": "List of RFC Message-IDs to clean up. Can include or exclude angle brackets."
                    }
                },
                "required": ["message_ids"]
            }
        )
        ,
        Tool(
            name="list_accounts",
            description="List all macOS Mail accounts. Returns each account's "
                       "UUID, best-effort display name, mailbox count, and total "
                       "unread count. Use this to discover what accounts exist "
                       "before browsing mailboxes or searching.",
            inputSchema={"type": "object", "properties": {}}
        )
        ,
        Tool(
            name="list_mailboxes",
            description="List mailboxes (INBOX, Sent, Archive, custom folders). "
                       "Optionally scope to one account with account_uuid. Each "
                       "mailbox includes its mailbox_id (used by search_emails "
                       "and get_mailbox_summary), total and unread counts.",
            inputSchema={
                "type": "object",
                "properties": {
                    "account_uuid": {
                        "type": "string",
                        "description": "Optional account UUID from list_accounts "
                                       "to scope results to one account."
                    }
                }
            }
        )
        ,
        Tool(
            name="search_emails",
            description="Search emails by metadata. All filters optional and "
                       "combine with AND: subject, from_address, to_address "
                       "(substring matches), mailbox_id, account_uuid, "
                       "unread_only, flagged_only, date_after, date_before "
                       "(ISO dates). Results are paginated (limit/offset), "
                       "sorted newest first. Each result includes a message_id "
                       "you can pass to read_email for full content.",
            inputSchema={
                "type": "object",
                "properties": {
                    "subject": {"type": "string", "description": "Substring match on subject."},
                    "from_address": {"type": "string", "description": "Substring match on sender name or address."},
                    "to_address": {"type": "string", "description": "Substring match on a recipient name or address."},
                    "mailbox_id": {"type": "number", "description": "Scope to one mailbox (from list_mailboxes)."},
                    "account_uuid": {"type": "string", "description": "Scope to one account (from list_accounts)."},
                    "unread_only": {"type": "boolean", "description": "Only unread emails."},
                    "flagged_only": {"type": "boolean", "description": "Only flagged emails."},
                    "date_after": {"type": "string", "description": "ISO date; include emails received on/after this."},
                    "date_before": {"type": "string", "description": "ISO date; include emails received before this."},
                    "limit": {"type": "number", "description": "Max results (default MAIL_SEARCH_LIMIT, 50)."},
                    "offset": {"type": "number", "description": "Pagination offset (default 0)."},
                    "include_deleted": {"type": "boolean", "description": "Include trashed mail (default false)."}
                }
            }
        ),
        Tool(
            name="list_unread",
            description="List unread emails, optionally scoped to an account or "
                       "mailbox. Paginated, newest first. Shortcut for "
                       "search_emails with unread_only=true.",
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
        ),
        Tool(
            name="list_recent",
            description="List the most recent emails, optionally scoped to an "
                       "account or mailbox and limited to the last `days` days. "
                       "Paginated, newest first.",
            inputSchema={
                "type": "object",
                "properties": {
                    "account_uuid": {"type": "string", "description": "Optional account scope."},
                    "mailbox_id": {"type": "number", "description": "Optional mailbox scope."},
                    "days": {"type": "number", "description": "Only emails from the last N days."},
                    "limit": {"type": "number", "description": "Max results (default 50)."},
                    "offset": {"type": "number", "description": "Pagination offset (default 0)."},
                    "include_deleted": {"type": "boolean", "description": "Include trashed mail (default false)."}
                }
            }
        )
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
        ,
        Tool(
            name="get_mailbox_summary",
            description="Get summary statistics for one mailbox: total / unread "
                       "/ flagged counts, oldest and newest email dates, and the "
                       "top 5 senders by volume. Use it for a quick overview "
                       "before drilling in with search_emails.",
            inputSchema={
                "type": "object",
                "properties": {
                    "mailbox_id": {
                        "type": "number",
                        "description": "Mailbox ID from list_mailboxes."
                    }
                },
                "required": ["mailbox_id"]
            }
        )
    ]


@app.call_tool()
async def call_tool(name: str, arguments: dict) -> list[TextContent]:
    """Handle tool calls"""

    if name == "get_email_path":
        # Tool 1: Get single email path
        message_id = arguments.get("message_id")

        if not message_id:
            return [TextContent(
                type="text",
                text="Error: Missing message_id parameter"
            )]

        try:
            file_path = get_single_email_path(message_id)

            if file_path:
                result = {
                    "success": True,
                    "message_id": message_id,
                    "file_path": file_path
                }
                return [TextContent(
                    type="text",
                    text=json.dumps(result, ensure_ascii=False, indent=2)
                )]
            else:
                result = {
                    "success": False,
                    "message_id": message_id,
                    "error": "Email file not found",
                    "possible_reasons": [
                        "Message-ID does not exist",
                        "Email file has been deleted",
                        "Email is in a different Mail database version"
                    ]
                }
                return [TextContent(
                    type="text",
                    text=json.dumps(result, ensure_ascii=False, indent=2)
                )]

        except Exception as e:
            result = {
                "success": False,
                "message_id": message_id,
                "error": str(e)
            }
            return [TextContent(
                type="text",
                text=json.dumps(result, ensure_ascii=False, indent=2)
            )]

    elif name == "get_thread_paths":
        # Tool 2: Get all paths in thread
        message_id = arguments.get("message_id")

        if not message_id:
            return [TextContent(
                type="text",
                text="Error: Missing message_id parameter"
            )]

        try:
            paths = get_all_thread_paths(message_id, include_not_found=False)

            if paths:
                result = {
                    "success": True,
                    "message_id": message_id,
                    "thread_size": len(paths),
                    "file_paths": paths
                }
                return [TextContent(
                    type="text",
                    text=json.dumps(result, ensure_ascii=False, indent=2)
                )]
            else:
                result = {
                    "success": False,
                    "message_id": message_id,
                    "error": "Email thread not found or thread has no email files"
                }
                return [TextContent(
                    type="text",
                    text=json.dumps(result, ensure_ascii=False, indent=2)
                )]

        except Exception as e:
            result = {
                "success": False,
                "message_id": message_id,
                "error": str(e)
            }
            return [TextContent(
                type="text",
                text=json.dumps(result, ensure_ascii=False, indent=2)
            )]

    elif name == "read_email":
        # Tool 3: Parse and read email content
        message_id = arguments.get("message_id")
        max_body_length = arguments.get("max_body_length")

        if not message_id:
            return [TextContent(
                type="text",
                text="Error: Missing message_id parameter"
            )]

        try:
            # First get file path
            file_path = get_single_email_path(message_id)

            if not file_path:
                result = {
                    "success": False,
                    "message_id": message_id,
                    "error": "Email file not found"
                }
                return [TextContent(
                    type="text",
                    text=json.dumps(result, ensure_ascii=False, indent=2)
                )]

            # Parse email file with optional body length limit
            email_data = parse_email_file(file_path, max_body_length=max_body_length)

            return [TextContent(
                type="text",
                text=json.dumps(email_data, ensure_ascii=False, indent=2)
            )]

        except Exception as e:
            result = {
                "success": False,
                "message_id": message_id,
                "error": str(e)
            }
            return [TextContent(
                type="text",
                text=json.dumps(result, ensure_ascii=False, indent=2)
            )]

    elif name == "read_thread":
        # Tool 4: Parse and read entire email thread
        message_id = arguments.get("message_id")
        max_body_length = arguments.get("max_body_length")

        if not message_id:
            return [TextContent(
                type="text",
                text="Error: Missing message_id parameter"
            )]

        try:
            # Get max_body_length from environment if not specified
            if max_body_length is None:
                import os
                max_body_length = int(os.environ.get('MAIL_THREAD_MAX_BODY_LENGTH', '1200'))

            # Get all email paths in thread
            paths = get_all_thread_paths(message_id, include_not_found=False)

            if not paths:
                result = {
                    "success": False,
                    "message_id": message_id,
                    "error": "Email thread not found or thread has no email files"
                }
                return [TextContent(
                    type="text",
                    text=json.dumps(result, ensure_ascii=False, indent=2)
                )]

            # Parse all emails with smart quote stripping
            # For threads, we enable quote stripping to remove redundant quoted content
            emails = []
            for path in paths:
                email_data = parse_email_file(
                    path,
                    max_body_length=max_body_length,
                    strip_quotes=True  # Enable smart quote removal for threads
                )
                emails.append(email_data)

            result = {
                "success": True,
                "message_id": message_id,
                "thread_size": len(emails),
                "emails": emails
            }
            return [TextContent(
                type="text",
                text=json.dumps(result, ensure_ascii=False, indent=2)
            )]

        except Exception as e:
            result = {
                "success": False,
                "message_id": message_id,
                "error": str(e)
            }
            return [TextContent(
                type="text",
                text=json.dumps(result, ensure_ascii=False, indent=2)
            )]

    elif name == "extract_attachments":
        # Tool 5: Extract attachments from email
        message_id = arguments.get("message_id")
        filenames = arguments.get("filenames")

        if not message_id:
            return [TextContent(
                type="text",
                text="Error: Missing message_id parameter"
            )]

        if not filenames:
            return [TextContent(
                type="text",
                text="Error: Missing filenames parameter"
            )]

        try:
            # First get file path
            file_path = get_single_email_path(message_id)

            if not file_path:
                result = {
                    "success": False,
                    "message_id": message_id,
                    "error": "Email file not found"
                }
                return [TextContent(
                    type="text",
                    text=json.dumps(result, ensure_ascii=False, indent=2)
                )]

            # Extract attachments
            extract_result = extract_attachments(file_path, message_id, filenames)

            return [TextContent(
                type="text",
                text=json.dumps(extract_result, ensure_ascii=False, indent=2)
            )]

        except Exception as e:
            result = {
                "success": False,
                "message_id": message_id,
                "error": str(e)
            }
            return [TextContent(
                type="text",
                text=json.dumps(result, ensure_ascii=False, indent=2)
            )]

    elif name == "cleanup_attachments":
        # Tool 6: Clean up attachment directories
        message_ids = arguments.get("message_ids")

        if not message_ids:
            return [TextContent(
                type="text",
                text="Error: Missing message_ids parameter"
            )]

        try:
            cleanup_result = cleanup_attachments(message_ids)

            return [TextContent(
                type="text",
                text=json.dumps(cleanup_result, ensure_ascii=False, indent=2)
            )]

        except Exception as e:
            result = {
                "success": False,
                "error": str(e)
            }
            return [TextContent(
                type="text",
                text=json.dumps(result, ensure_ascii=False, indent=2)
            )]

    elif name == "list_accounts":
        result = list_accounts()
        return [TextContent(
            type="text",
            text=json.dumps(result, ensure_ascii=False, indent=2)
        )]

    elif name == "list_mailboxes":
        result = list_mailboxes(account_uuid=arguments.get("account_uuid"))
        return [TextContent(
            type="text",
            text=json.dumps(result, ensure_ascii=False, indent=2)
        )]

    elif name == "search_emails":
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
        return [TextContent(
            type="text",
            text=json.dumps(result, ensure_ascii=False, indent=2)
        )]

    elif name == "list_unread":
        result = list_unread(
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

    elif name == "list_recent":
        result = list_recent(
            account_uuid=arguments.get("account_uuid"),
            mailbox_id=arguments.get("mailbox_id"),
            days=arguments.get("days"),
            include_deleted=arguments.get("include_deleted", False),
            limit=arguments.get("limit"),
            offset=arguments.get("offset", 0),
        )
        return [TextContent(
            type="text",
            text=json.dumps(result, ensure_ascii=False, indent=2)
        )]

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

    elif name == "get_mailbox_summary":
        mailbox_id = arguments.get("mailbox_id")
        if mailbox_id is None:
            return [TextContent(
                type="text",
                text="Error: Missing mailbox_id parameter"
            )]
        result = get_mailbox_summary(mailbox_id)
        return [TextContent(
            type="text",
            text=json.dumps(result, ensure_ascii=False, indent=2)
        )]

    else:
        return [TextContent(
            type="text",
            text=f"Error: Unknown tool '{name}'"
        )]


async def main():
    """Start MCP server"""
    async with stdio_server() as (read_stream, write_stream):
        await app.run(
            read_stream,
            write_stream,
            app.create_initialization_options()
        )


if __name__ == "__main__":
    import asyncio
    asyncio.run(main())
