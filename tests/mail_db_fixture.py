"""Builds a synthetic Envelope Index SQLite database for tests.

Schema is the subset of the real macOS Mail Envelope Index that the
mail_db query layer touches. If Task 1 found different column names,
update them here to match.
"""
import sqlite3

SCHEMA = """
CREATE TABLE messages (
    ROWID INTEGER PRIMARY KEY,
    global_message_id INTEGER,
    sender INTEGER,
    subject INTEGER,
    date_sent INTEGER,
    date_received INTEGER,
    mailbox INTEGER,
    conversation_id INTEGER,
    read INTEGER,
    flagged INTEGER,
    size INTEGER,
    deleted INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE subjects (ROWID INTEGER PRIMARY KEY, subject TEXT);
CREATE TABLE addresses (ROWID INTEGER PRIMARY KEY, address TEXT, comment TEXT);
CREATE TABLE mailboxes (
    ROWID INTEGER PRIMARY KEY, url TEXT, total_count INTEGER, unread_count INTEGER
);
CREATE TABLE recipients (
    message INTEGER, type INTEGER, address INTEGER, position INTEGER
);
CREATE TABLE message_global_data (
    ROWID INTEGER PRIMARY KEY, message_id_header TEXT
);
"""

# date_received values: fixed epoch seconds, ascending m1 < m2 < m3 < m4 < T5
T1, T2, T3, T4, T5 = 1700000000, 1700100000, 1700200000, 1700300000, 1700400000


def build_fixture(path):
    """Create a fixture DB at `path`. Returns the timestamps dict for assertions."""
    conn = sqlite3.connect(str(path))
    conn.executescript(SCHEMA)
    conn.executemany("INSERT INTO addresses VALUES (?,?,?)", [
        (1, "alice@example.com", "Alice"),
        (2, "bob@example.com", "Bob"),
        (3, "carol@work.com", "Carol"),
    ])
    conn.executemany("INSERT INTO subjects VALUES (?,?)", [
        (1, "Invoice March"),
        (2, "Lunch?"),
        (3, "Project update"),
    ])
    conn.executemany("INSERT INTO mailboxes VALUES (?,?,?,?)", [
        (1, "imap://ACCT-A/INBOX", 2, 1),
        (2, "imap://ACCT-A/Sent%20Messages", 1, 0),
        (3, "imap://ACCT-B/INBOX", 1, 1),
    ])
    conn.executemany("INSERT INTO message_global_data VALUES (?,?)", [
        (1, "<m1@example.com>"),
        (2, "<m2@example.com>"),
        (3, "<m3@example.com>"),
        (4, "<m4@example.com>"),
        (5, "<m5@example.com>"),
    ])
    # ROWID, global_message_id, sender, subject, date_sent, date_received,
    # mailbox, conversation_id, read, flagged, size, deleted
    conn.executemany("INSERT INTO messages VALUES (?,?,?,?,?,?,?,?,?,?,?,?)", [
        (1, 1, 1, 1, T1, T1, 1, 100, 0, 1, 2048, 0),  # ACCT-A/INBOX  unread flagged
        (2, 2, 2, 2, T2, T2, 1, 101, 1, 0, 1024, 0),  # ACCT-A/INBOX  read
        (3, 3, 3, 3, T3, T3, 2, 102, 1, 0, 512, 0),   # ACCT-A/Sent   read
        (4, 4, 2, 3, T4, T4, 3, 103, 0, 0, 4096, 0),  # ACCT-B/INBOX  unread
        (5, 5, 1, 1, T5, T5, 1, 104, 0, 0, 256, 1),   # ACCT-A/INBOX  deleted (trashed)
    ])
    conn.executemany("INSERT INTO recipients VALUES (?,?,?,?)", [
        (1, 0, 2, 0),  # m1 -> bob
        (2, 0, 1, 0),  # m2 -> alice
        (3, 0, 1, 0),  # m3 -> alice
        (4, 0, 3, 0),  # m4 -> carol
    ])
    conn.commit()
    conn.close()
    return {"T1": T1, "T2": T2, "T3": T3, "T4": T4, "T5": T5}
