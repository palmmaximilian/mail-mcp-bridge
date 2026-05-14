# MCP Tools API Reference

Complete documentation for all 13 MCP tools provided by Mail MCP Bridge.

## Table of Contents

- [get_email_path](#1-get_email_path)
- [get_thread_paths](#2-get_thread_paths)
- [read_email](#3-read_email)
- [read_thread](#4-read_thread)
- [extract_attachments](#5-extract_attachments)
- [cleanup_attachments](#6-cleanup_attachments)
- [Inbox Exploration Tools](#inbox-exploration-tools)
- [list_accounts](#7-list_accounts)
- [list_mailboxes](#8-list_mailboxes)
- [search_emails](#9-search_emails)
- [list_unread](#10-list_unread)
- [list_recent](#11-list_recent)
- [get_mailbox_summary](#12-get_mailbox_summary)
- [list_flagged](#13-list_flagged)
- [Error Handling](#error-handling)
- [Performance](#performance)

---

## 1. `get_email_path`

Get the absolute file path of a single email by Message-ID.

### Parameters

| Parameter | Type | Required | Description |
|-----------|------|----------|-------------|
| `message_id` | string | ✅ | RFC Message-ID, e.g. `<abc@example.com>` |

**Note**: Angle brackets are optional - the tool will auto-add them if missing.

### Returns

**Success**:

```json
{
  "success": true,
  "message_id": "<abc@example.com>",
  "file_path": "/Users/xxx/Library/Mail/V10/UUID/INBOX.mbox/12345.emlx"
}
```

**Error**:

```json
{
  "success": false,
  "message_id": "<abc@example.com>",
  "error": "Email file not found",
  "possible_reasons": [
    "Message-ID does not exist",
    "Email file has been deleted",
    "Email is in a different Mail database version"
  ]
}
```

### Use Cases

- Debug email file location
- Custom email processing scripts
- Verify email existence

### Implementation Details

**Query Flow**:

```
Message-ID → SQLite: SELECT ROWID, mailbox_url
           WHERE message_id_header = '<...>'
         ↓
Parse mailbox URL → Build directory path
         ↓
find {mbox_path} -name {ROWID}*.emlx
         ↓
Return file path
```

**Database Tables Used**:

- `messages` - For ROWID and mailbox reference
- `message_global_data` - For Message-ID lookup
- `mailboxes` - For mailbox URL

---

## 2. `get_thread_paths`

Get file paths of all emails in a conversation thread.

### Parameters

| Parameter | Type | Required | Description |
|-----------|------|----------|-------------|
| `message_id` | string | ✅ | Any Message-ID from the thread |

### Returns

**Success**:

```json
{
  "success": true,
  "message_id": "<abc@example.com>",
  "thread_size": 3,
  "file_paths": [
    "/path/to/email1.emlx",
    "/path/to/email2.emlx",
    "/path/to/email3.emlx"
  ]
}
```

**Error**:

```json
{
  "success": false,
  "message_id": "<abc@example.com>",
  "error": "Email thread not found or thread has no email files"
}
```

### Use Cases

- Analyze complete conversation history
- Thread-level email operations
- Email thread backup

### Implementation Details

**How it works**:

1. Query `conversation_id` from Message-ID
2. Find all emails with same `conversation_id`
3. Sort by `date_sent` ASC (chronological order)
4. Get file path for each email
5. Return sorted file paths

**SQL Query**:

```sql
-- Step 1: Get conversation_id
SELECT m.conversation_id
FROM messages m
LEFT JOIN message_global_data mgd ON m.global_message_id = mgd.ROWID
WHERE mgd.message_id_header = '<message-id@example.com>'

-- Step 2: Get all emails in thread
SELECT mgd.message_id_header
FROM messages m
LEFT JOIN message_global_data mgd ON m.global_message_id = mgd.ROWID
WHERE m.conversation_id = 12345
ORDER BY m.date_sent ASC
```

**What is a Thread?**

Mail groups related emails into conversations using `conversation_id`:

- Same subject (Re:, Fwd:)
- Same participants (From, To, Cc)
- Reply/forward relationships

---

## 3. `read_email`

Parse and read plain text content of a single email.

### Parameters

| Parameter          | Type   | Required | Description                                                                                          |
|--------------------|--------|----------|------------------------------------------------------------------------------------------------------|
| `message_id`       | string | ✅       | RFC Message-ID                                                                                       |
| `max_body_length`  | number | ❌       | Max body length in chars. 0 = unlimited. Default: `MAIL_SINGLE_MAX_BODY_LENGTH` env var (10000)     |

### Returns

**Success**:

```json
{
  "success": true,
  "message_id": "<abc@example.com>",
  "subject": "Project Update",
  "from": "Sender Name <sender@example.com>",
  "to": "Recipient Name <recipient@example.com>",
  "cc": "cc@example.com",
  "date": "Wed, 25 Dec 2024 10:30:00 +0800",
  "references": "<original@example.com> <prev@example.com>",
  "in_reply_to": "<prev@example.com>",
  "body_text": "Plain text email body...",
  "truncated": false,
  "attachments": [
    {
      "filename": "report.pdf",
      "mime_type": "application/pdf",
      "size_bytes": 1234567
    },
    {
      "filename": "data.xlsx",
      "mime_type": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
      "size_bytes": 23456
    }
  ]
}
```

**Error**:

```json
{
  "success": false,
  "error": "Parse failed: ..."
}
```

### Use Cases

- AI email analysis
- Email content extraction
- Email summarization
- Content indexing

### Implementation Details

**What gets extracted**:

- ✅ Plain text body (`text/plain` parts only)
- ✅ Key headers (Subject, From, To, Cc, Date)
- ✅ Threading headers (References, In-Reply-To)
- ✅ Decoded header values (e.g. `=?UTF-8?B?...?=`)
- ✅ **Attachment metadata** (filename, MIME type, size)
- ❌ Attachment files (use `extract_attachments` to get actual files)
- ❌ HTML content (skipped)
- ❌ Embedded images (skipped)
- ❌ Rich text/RTF (skipped)
- ❌ Full raw headers (not included)

**Email Parsing Process**:

```
1. Read .emlx file
2. Skip first line (file size)
3. Extract email content (before plist XML)
4. Parse RFC 5322 format
5. Decode headers (charset detection)
6. Extract text/plain body
7. Decode body using charset from Content-Type
```

**Character Encoding**:

- Headers: Auto-detect and decode (UTF-8, GBK, ISO-8859-1, etc.)
- Body: Use charset from `Content-Type` header
- Fallback: UTF-8 with error replacement (�)

**Multipart Email Handling**:

- Walk through all MIME parts
- Skip attachments (`Content-Disposition: attachment`)
- Find first `text/plain` part
- Decode and return
- Ignore `text/html`, `image/*`, etc.

---

## 4. `read_thread`

Parse and read entire email thread. Email bodies are truncated by default to prevent excessive data in long threads.

### Parameters

| Parameter          | Type   | Required | Description                                                                                         |
|--------------------|--------|----------|-----------------------------------------------------------------------------------------------------|
| `message_id`       | string | ✅       | Any Message-ID from the thread                                                                      |
| `max_body_length`  | number | ❌       | Max body length per email in chars. 0 = unlimited. Default: `MAIL_THREAD_MAX_BODY_LENGTH` env var (1200) |

### Returns

**Success**:

```json
{
  "success": true,
  "message_id": "<abc@example.com>",
  "thread_size": 3,
  "emails": [
    {
      "success": true,
      "message_id": "<msg1@example.com>",
      "subject": "Re: Project Update",
      "from": "Alice <alice@example.com>",
      "to": "Bob <bob@example.com>",
      "cc": "",
      "date": "Mon, 23 Dec 2024 09:00:00 +0800",
      "references": "<original@example.com>",
      "in_reply_to": "",
      "body_text": "Hi Bob, how's the project going?",
      "truncated": false
    },
    {
      "success": true,
      "message_id": "<msg2@example.com>",
      "subject": "Re: Project Update",
      "from": "Bob <bob@example.com>",
      "to": "Alice <alice@example.com>",
      "cc": "",
      "date": "Tue, 24 Dec 2024 10:30:00 +0800",
      "references": "<original@example.com> <msg1@example.com>",
      "in_reply_to": "<msg1@example.com>",
      "body_text": "Making good progress...",
      "truncated": false
    },
    {
      "success": true,
      "message_id": "<msg3@example.com>",
      "subject": "Re: Project Update",
      "from": "Alice <alice@example.com>",
      "to": "Bob <bob@example.com>",
      "cc": "",
      "date": "Wed, 25 Dec 2024 15:45:00 +0800",
      "references": "<original@example.com> <msg1@example.com> <msg2@example.com>",
      "in_reply_to": "<msg2@example.com>",
      "body_text": "Great to hear!"
    }
  ]
}
```

**Error**:

```json
{
  "success": false,
  "message_id": "<abc@example.com>",
  "error": "Email thread not found or thread has no email files"
}
```

### Use Cases

- Conversation analysis
- Thread summarization
- Progress tracking across multiple emails
- Email thread visualization

### Implementation Details

**Process**:

1. Get all Message-IDs in thread (using `get_thread_paths` logic)
2. For each Message-ID:
   - Get file path
   - Parse email file
   - Extract structured data
3. Sort all emails by `date_sent` (already sorted from step 1)
4. Return array of email objects

**Each email object** has the same structure as `read_email` return value.

**Sorting**: Emails are returned in chronological order (oldest first).

---

## 5. `extract_attachments`

Extract specific attachments from an email to a temporary directory.

### Parameters

| Parameter | Type | Required | Description |
|-----------|------|----------|-------------|
| `message_id` | string | ✅ | RFC Message-ID |
| `filenames` | array of string | ✅ | List of attachment filenames to extract |

**Note**: Filenames should match the names returned in `read_email`'s `attachments` field.

### Returns

**Success**:

```json
{
  "success": true,
  "base_dir": "/tmp/mail-mcp-attachments",
  "message_dir": "/tmp/mail-mcp-attachments/msg@example.com",
  "extracted": [
    {
      "filename": "Report 2024/12/25.pdf",
      "safe_filename": "Report 2024_12_25.pdf",
      "path": "/tmp/mail-mcp-attachments/msg@example.com/Report 2024_12_25.pdf",
      "mime_type": "application/pdf",
      "size_bytes": 1234567
    }
  ],
  "not_found": []
}
```

**Partial Success** (some attachments not found):

```json
{
  "success": true,
  "base_dir": "/tmp/mail-mcp-attachments",
  "message_dir": "/tmp/mail-mcp-attachments/msg@example.com",
  "extracted": [
    {
      "filename": "report.pdf",
      "safe_filename": "report.pdf",
      "path": "/tmp/mail-mcp-attachments/msg@example.com/report.pdf",
      "mime_type": "application/pdf",
      "size_bytes": 1234567
    }
  ],
  "not_found": ["missing_file.docx"]
}
```

**Error**:

```json
{
  "success": false,
  "message_id": "<abc@example.com>",
  "error": "Email file not found"
}
```

### Use Cases

- Extract PDFs, documents, images for AI analysis
- Process invoice attachments
- Analyze spreadsheets or reports
- Save attachments to specific locations

### Implementation Details

**Directory Structure**:

```
{MAIL_ATTACHMENT_PATH}/mail-mcp-attachments/{message-id}/
├── attachment1.pdf
├── attachment2.docx
└── ...
```

- Environment variable `MAIL_ATTACHMENT_PATH`: Base temp directory (default: `/tmp`)
- Actual attachment directory: `{MAIL_ATTACHMENT_PATH}/mail-mcp-attachments/`
- Each message-id gets its own subdirectory
- Filenames are sanitized (special chars like `/` → `_`)

**Attachment Sources** (in order of priority):

1. **MIME payload** - For small attachments embedded in .emlx
2. **File system** - For large attachments stored separately by Mail.app

   Mail.app stores large attachments in:
   ```
   .../Data/{X}/{Y}/{Z}/Attachments/{message_num}/{att_id}/{filename}
   ```

**Filename Matching**:

- Exact match first
- Fuzzy match fallback (e.g., `Report 12/25/2024.pdf` → `Report 12_25_2024.pdf`)
- Handles Mail.app's filename sanitization

**Special Character Handling**:

| Original | Saved As | Notes |
|----------|----------|-------|
| `Report 2024/12/25.pdf` | `Report 2024_12_25.pdf` | Slashes converted |
| `File:Name.pdf` | `File_Name.pdf` | Colons converted |
| `Path\\File.pdf` | `Path__File.pdf` | Backslashes converted |

---

## 6. `cleanup_attachments`

Clean up temporary attachment directories created by `extract_attachments`.

### Parameters

| Parameter | Type | Required | Description |
|-----------|------|----------|-------------|
| `message_ids` | array of string | ✅ | List of RFC Message-IDs to clean up |

### Returns

**Success**:

```json
{
  "success": true,
  "base_dir": "/tmp/mail-mcp-attachments",
  "cleaned": [
    {
      "message_id": "<msg1@example.com>",
      "path": "/tmp/mail-mcp-attachments/msg1@example.com",
      "files_removed": 3,
      "size_freed": 12345678
    },
    {
      "message_id": "<msg2@example.com>",
      "path": "/tmp/mail-mcp-attachments/msg2@example.com",
      "files_removed": 1,
      "size_freed": 234567
    }
  ],
  "not_found": []
}
```

**Partial Success** (some directories not found):

```json
{
  "success": true,
  "base_dir": "/tmp/mail-mcp-attachments",
  "cleaned": [
    {
      "message_id": "<msg1@example.com>",
      "path": "/tmp/mail-mcp-attachments/msg1@example.com",
      "files_removed": 2,
      "size_freed": 500000
    }
  ],
  "not_found": ["<nonexistent@example.com>"]
}
```

**Note**: Returns success even if some directories are not found.

### Use Cases

- Free up disk space after processing attachments
- Clean up temporary files
- Batch cleanup for multiple emails

### Implementation Details

**Cleanup Process**:

1. For each message-id:
   - Sanitize message-id (remove angle brackets)
   - Construct directory path: `{base_dir}/{message-id}/`
   - If directory exists:
     - Count files and total size
     - Recursively delete directory
     - Report stats
   - If not found, add to `not_found` list

**Safety**:

- Only removes directories under `{MAIL_ATTACHMENT_PATH}`
- Will not affect other directories
- Recursive deletion includes all subdirectories

**Batch Operations**:

```json
// Clean up multiple emails at once
{
  "message_ids": [
    "<msg1@example.com>",
    "<msg2@example.com>",
    "<msg3@example.com>"
  ]
}
```

---

## Inbox Exploration Tools

The following six tools provide metadata-only discovery of your mailboxes and emails — no Message-ID is required to start. Each result row includes a `message_id` field; pass that value to `read_email` or `read_thread` to retrieve full email content.

---

## 7. `list_accounts`

List all Mail accounts with unread counts.

### Parameters

None.

### Returns

```json
{
  "accounts": [
    {
      "account_uuid": "A1B2C3D4-1234-5678-ABCD-000000000001",
      "display_name": "Work",
      "mailbox_count": 12,
      "total_unread": 5
    },
    {
      "account_uuid": "A1B2C3D4-1234-5678-ABCD-000000000002",
      "display_name": "Personal",
      "mailbox_count": 4,
      "total_unread": 0
    }
  ]
}
```

### Use Cases

- Discover which accounts are configured in Mail
- Pick an `account_uuid` to pass to `list_mailboxes` or the filter tools

---

## 8. `list_mailboxes`

List mailboxes, optionally filtered by account.

### Parameters

| Parameter | Type | Required | Description |
|-----------|------|----------|-------------|
| `account_uuid` | string | ❌ | Restrict to this account's mailboxes |

### Returns

```json
{
  "mailboxes": [
    {
      "mailbox_id": 3,
      "account_uuid": "A1B2C3D4-1234-5678-ABCD-000000000001",
      "name": "INBOX",
      "url": "imap://A1B2C3D4-1234-5678-ABCD-000000000001/INBOX",
      "total_count": 210,
      "unread_count": 5
    }
  ]
}
```

### Use Cases

- Browse available mailboxes
- Get a `mailbox_id` to pass to `search_emails`, `list_unread`, `list_recent`, or `get_mailbox_summary`

---

## 9. `search_emails`

Search and filter emails by subject, sender, recipient, mailbox, date range, or flags.

### Parameters

| Parameter | Type | Required | Description |
|-----------|------|----------|-------------|
| `subject` | string | ❌ | Substring match on subject |
| `from_address` | string | ❌ | Substring match on sender address/name |
| `to_address` | string | ❌ | Substring match on recipient address/name |
| `mailbox_id` | integer | ❌ | Restrict to this mailbox |
| `account_uuid` | string | ❌ | Restrict to this account |
| `unread_only` | boolean | ❌ | Only return unread messages |
| `flagged_only` | boolean | ❌ | Only return flagged messages |
| `date_after` | string | ❌ | ISO date (`YYYY-MM-DD`) — only messages on or after this date |
| `date_before` | string | ❌ | ISO date (`YYYY-MM-DD`) — only messages received strictly before this date (exclusive) |
| `limit` | integer | ❌ | Max results (default: `MAIL_SEARCH_LIMIT` env var, 50) |
| `offset` | integer | ❌ | Pagination offset (default: 0) |
| `include_deleted` | boolean | ❌ | Include trashed mail. Trashed mail is excluded by default. |

### Returns

```json
{
  "success": true,
  "total_match_count": 120,
  "limit": 50,
  "offset": 0,
  "results": [
    {
      "message_id": "<abc@example.com>",
      "subject": "Project Update",
      "from": "Alice <alice@example.com>",
      "date": "2024-12-25T10:30:00",
      "read": false,
      "flagged": false,
      "conversation_id": 98765,
      "mailbox": "INBOX",
      "account_uuid": "A1B2C3D4-1234-5678-ABCD-000000000001"
    }
  ]
}
```

### Use Cases

- Find emails from a specific sender without knowing a Message-ID
- Filter unread or flagged mail
- Paginate over large result sets using `limit` / `offset`

`conversation_id` groups emails in the same thread — useful for deciding when to call `read_thread`.

---

## 10. `list_unread`

List unread emails, optionally filtered by account or mailbox.

### Parameters

| Parameter | Type | Required | Description |
|-----------|------|----------|-------------|
| `account_uuid` | string | ❌ | Restrict to this account |
| `mailbox_id` | integer | ❌ | Restrict to this mailbox |
| `limit` | integer | ❌ | Max results (default: `MAIL_SEARCH_LIMIT` env var, 50) |
| `offset` | integer | ❌ | Pagination offset (default: 0) |
| `include_deleted` | boolean | ❌ | Include trashed mail. Trashed mail is excluded by default. |

### Returns

Same envelope as `search_emails`:

```json
{
  "success": true,
  "total_match_count": 8,
  "limit": 50,
  "offset": 0,
  "results": [
    {
      "message_id": "<abc@example.com>",
      "subject": "Unread message",
      "from": "Bob <bob@example.com>",
      "date": "2024-12-26T08:00:00",
      "read": false,
      "flagged": false,
      "conversation_id": 98765,
      "mailbox": "INBOX",
      "account_uuid": "A1B2C3D4-1234-5678-ABCD-000000000001"
    }
  ]
}
```

### Use Cases

- Triage unread mail across all accounts or a specific mailbox

---

## 11. `list_recent`

List recently received emails within a given number of days.

### Parameters

| Parameter | Type | Required | Description |
|-----------|------|----------|-------------|
| `account_uuid` | string | ❌ | Restrict to this account |
| `mailbox_id` | integer | ❌ | Restrict to this mailbox |
| `days` | integer | ❌ | How many days back to look; if omitted, no time limit is applied and all emails are returned |
| `limit` | integer | ❌ | Max results (default: `MAIL_SEARCH_LIMIT` env var, 50) |
| `offset` | integer | ❌ | Pagination offset (default: 0) |
| `include_deleted` | boolean | ❌ | Include trashed mail. Trashed mail is excluded by default. |

### Returns

Same envelope as `search_emails`:

```json
{
  "success": true,
  "total_match_count": 15,
  "limit": 50,
  "offset": 0,
  "results": [
    {
      "message_id": "<abc@example.com>",
      "subject": "Weekly report",
      "from": "Charlie <charlie@example.com>",
      "date": "2024-12-24T14:00:00",
      "read": true,
      "flagged": false,
      "conversation_id": 11234,
      "mailbox": "INBOX",
      "account_uuid": "A1B2C3D4-1234-5678-ABCD-000000000001"
    }
  ]
}
```

### Use Cases

- Summarize recent activity across a mailbox
- Check what arrived in the last N days without needing a Message-ID

---

## 12. `get_mailbox_summary`

Get aggregate statistics for a single mailbox: counts, date range, and top senders.

### Parameters

| Parameter | Type | Required | Description |
|-----------|------|----------|-------------|
| `mailbox_id` | integer | ✅ | ID from `list_mailboxes` |

### Returns

```json
{
  "success": true,
  "mailbox_id": 3,
  "total": 210,
  "unread": 5,
  "flagged": 2,
  "oldest_date": "2023-01-15T09:12:00",
  "newest_date": "2024-12-25T10:30:00",
  "top_senders": [
    { "from": "Alice <alice@example.com>", "count": 34 },
    { "from": "Bob <bob@example.com>", "count": 21 }
  ]
}
```

**Unknown or empty mailbox**: An unknown or empty `mailbox_id` returns `success: true` with all counts set to 0, an empty `top_senders` list, and `oldest_date`/`newest_date` as `null`.

**Note**: All counts (`total`, `unread`, `flagged`) exclude trashed (deleted) mail.

### Use Cases

- Quick overview of a mailbox before diving into individual emails
- Identify top senders for follow-up

---

## 13. `list_flagged`

List flagged emails, optionally filtered by account or mailbox. Shortcut for `search_emails` with `flagged_only=true`.

### Parameters

| Parameter | Type | Required | Description |
|-----------|------|----------|-------------|
| `account_uuid` | string | ❌ | Restrict to this account |
| `mailbox_id` | integer | ❌ | Restrict to this mailbox |
| `limit` | integer | ❌ | Max results (default: `MAIL_SEARCH_LIMIT` env var, 50) |
| `offset` | integer | ❌ | Pagination offset (default: 0) |
| `include_deleted` | boolean | ❌ | Include trashed mail. Trashed mail is excluded by default. |

### Returns

Same envelope as `search_emails` / `list_unread`:

```json
{
  "success": true,
  "total_match_count": 3,
  "limit": 50,
  "offset": 0,
  "results": [
    {
      "message_id": "<abc@example.com>",
      "subject": "Important: contract review",
      "from": "Alice <alice@example.com>",
      "date": "2024-12-20T09:00:00",
      "read": true,
      "flagged": true,
      "conversation_id": 55321,
      "mailbox": "INBOX",
      "account_uuid": "A1B2C3D4-1234-5678-ABCD-000000000001"
    }
  ]
}
```

`conversation_id` groups emails in the same thread — useful for deciding when to call `read_thread`.

### Use Cases

- Quickly surface all flagged emails for follow-up without needing a Message-ID
- Scope flagged mail to a specific account or mailbox

---

## Error Handling

All tools follow this error response format:

```json
{
  "success": false,
  "error": "Human-readable error message"
}
```

Additional fields may be included depending on the error:

- `message_id` - When Message-ID is provided
- `possible_reasons` - Array of likely causes (for `get_email_path`)

### Common Errors

| Error | Cause | Solution |
|-------|-------|----------|
| "Email file not found" | Message-ID doesn't exist or email deleted | Verify Message-ID format (`<...>`) |
| "Mail database not found" | Mail V10 database missing | Check Mail app version (requires macOS 12+) |
| "Parse failed" | Corrupted .emlx file | Open email in Mail app to verify |
| "Thread not found" | Message-ID invalid or not in a thread | Use single email tools instead |

---

## Performance

| Operation | Typical Time | Notes |
|-----------|--------------|-------|
| `get_email_path` | 5-20ms | SQLite query + file system lookup |
| `get_thread_paths` | 10-50ms | Depends on thread size |
| `read_email` | 10-30ms | File I/O + parsing |
| `read_thread` | 50-200ms | Depends on thread size and email content |

**Optimizations**:

- SQLite indexes on `message_id_header` and `conversation_id`
- File system cache (macOS)
- Direct property access in AppleScript (no email source parsing)

**Performance Tips**:

- Use `get_thread_paths` first if you need both paths and content
- Cache results if repeatedly accessing the same emails
- Large threads (>50 emails) may take longer

---

## See Also

- [ARCHITECTURE.md](ARCHITECTURE.md) - Technical architecture and database structure
- [README.md](README.md) - Quick start guide and usage examples
