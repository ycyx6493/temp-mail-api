from __future__ import annotations

from contextlib import contextmanager
from datetime import datetime, timezone
import json
from pathlib import Path
import re
import secrets
import sqlite3
import string
from threading import RLock
from typing import Any, Iterator
from uuid import uuid4

LOCAL_PART_ALPHABET = string.ascii_lowercase + string.digits
LOCAL_PART_LENGTH = 10
TOKEN_BYTES = 24
MAX_LOCAL_PART_ATTEMPTS = 30
DEFAULT_LIST_LIMIT = 20
MAX_LIST_LIMIT = 200
LOCAL_PART_PATTERN = re.compile(r"^[a-z0-9][a-z0-9._-]{0,63}$")


class Database:
    def __init__(self, database_path: Path):
        self._conn = sqlite3.connect(str(database_path), check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._lock = RLock()
        self._conn.execute("PRAGMA foreign_keys = ON")

    @contextmanager
    def _transaction(self) -> Iterator[sqlite3.Connection]:
        with self._lock:
            try:
                yield self._conn
                self._conn.commit()
            except Exception:
                self._conn.rollback()
                raise

    def initialize(self) -> None:
        schema = """
        CREATE TABLE IF NOT EXISTS mailboxes (
            id TEXT PRIMARY KEY,
            local_part TEXT NOT NULL,
            domain TEXT NOT NULL,
            token TEXT NOT NULL,
            created_at TEXT NOT NULL,
            UNIQUE(local_part, domain)
        );
        CREATE TABLE IF NOT EXISTS messages (
            id TEXT PRIMARY KEY,
            mailbox_id TEXT NOT NULL,
            sender TEXT NOT NULL,
            recipients_json TEXT NOT NULL,
            subject TEXT NOT NULL,
            text_body TEXT,
            html_body TEXT,
            raw_source BLOB NOT NULL,
            created_at TEXT NOT NULL,
            FOREIGN KEY(mailbox_id) REFERENCES mailboxes(id) ON DELETE CASCADE
        );
        CREATE INDEX IF NOT EXISTS idx_messages_mailbox_created
        ON messages(mailbox_id, created_at DESC);
        """
        with self._transaction() as conn:
            conn.executescript(schema)

    def close(self) -> None:
        with self._lock:
            self._conn.close()

    def _normalize_local_part(self, local_part: str) -> str:
        value = local_part.strip().lower()
        if not LOCAL_PART_PATTERN.fullmatch(value):
            raise ValueError("Invalid local_part. Allowed: a-z, 0-9, dot, dash, underscore")
        return value

    def _find_mailbox_by_local(self, conn: sqlite3.Connection, local_part: str, domain: str) -> sqlite3.Row | None:
        row = conn.execute(
            "SELECT id, local_part, domain, token, created_at FROM mailboxes WHERE local_part = ? AND domain = ?",
            (local_part, domain),
        ).fetchone()
        return row

    def _generate_unique_local_part(self, conn: sqlite3.Connection, domain: str) -> str:
        for _ in range(MAX_LOCAL_PART_ATTEMPTS):
            candidate = "".join(secrets.choice(LOCAL_PART_ALPHABET) for _ in range(LOCAL_PART_LENGTH))
            if not self._find_mailbox_by_local(conn, candidate, domain):
                return candidate
        raise RuntimeError("Failed to generate unique mailbox local_part")

    def create_mailbox(self, local_part: str | None, domain: str) -> dict[str, Any]:
        mailbox_id = str(uuid4())
        token = secrets.token_urlsafe(TOKEN_BYTES)
        created_at = _utc_now_iso()

        with self._transaction() as conn:
            chosen_local = self._normalize_local_part(local_part) if local_part else self._generate_unique_local_part(conn, domain)
            conn.execute(
                "INSERT INTO mailboxes (id, local_part, domain, token, created_at) VALUES (?, ?, ?, ?, ?)",
                (mailbox_id, chosen_local, domain, token, created_at),
            )
            row = self._find_mailbox_by_local(conn, chosen_local, domain)
        if row is None:
            raise RuntimeError("Mailbox was not persisted")
        return _mailbox_row_to_dict(row)

    def get_mailbox(self, mailbox_id: str) -> dict[str, Any] | None:
        query = "SELECT id, local_part, domain, token, created_at FROM mailboxes WHERE id = ?"
        with self._transaction() as conn:
            row = conn.execute(query, (mailbox_id,)).fetchone()
        return _mailbox_row_to_dict(row) if row else None

    def get_mailbox_by_local_part(self, local_part: str, domain: str) -> dict[str, Any] | None:
        with self._transaction() as conn:
            row = self._find_mailbox_by_local(conn, local_part, domain)
        return _mailbox_row_to_dict(row) if row else None

    def insert_message(
        self,
        mailbox_id: str,
        sender: str,
        recipients: list[str],
        subject: str,
        text_body: str | None,
        html_body: str | None,
        raw_source: bytes,
    ) -> dict[str, Any]:
        message_id = str(uuid4())
        created_at = _utc_now_iso()
        recipients_json = json.dumps(recipients, ensure_ascii=False)

        with self._transaction() as conn:
            conn.execute(
                """
                INSERT INTO messages
                (id, mailbox_id, sender, recipients_json, subject, text_body, html_body, raw_source, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (message_id, mailbox_id, sender, recipients_json, subject, text_body, html_body, raw_source, created_at),
            )
            row = conn.execute(
                """
                SELECT id, mailbox_id, sender, recipients_json, subject, text_body, html_body, raw_source, created_at
                FROM messages WHERE id = ?
                """,
                (message_id,),
            ).fetchone()
        if row is None:
            raise RuntimeError("Message was not persisted")
        return _message_row_to_dict(row)

    def list_messages(self, mailbox_id: str, limit: int = DEFAULT_LIST_LIMIT) -> list[dict[str, Any]]:
        safe_limit = max(1, min(limit, MAX_LIST_LIMIT))
        query = """
            SELECT id, mailbox_id, sender, recipients_json, subject, text_body, html_body, raw_source, created_at
            FROM messages WHERE mailbox_id = ? ORDER BY created_at DESC LIMIT ?
        """
        with self._transaction() as conn:
            rows = conn.execute(query, (mailbox_id, safe_limit)).fetchall()
        return [_message_row_to_dict(row) for row in rows]

    def get_message(self, mailbox_id: str, message_id: str) -> dict[str, Any] | None:
        query = """
            SELECT id, mailbox_id, sender, recipients_json, subject, text_body, html_body, raw_source, created_at
            FROM messages WHERE mailbox_id = ? AND id = ?
        """
        with self._transaction() as conn:
            row = conn.execute(query, (mailbox_id, message_id)).fetchone()
        return _message_row_to_dict(row) if row else None

    def cleanup_expired_data(self, cutoff_iso: str) -> dict[str, int]:
        with self._transaction() as conn:
            deleted_mailboxes = conn.execute(
                "DELETE FROM mailboxes WHERE created_at < ?",
                (cutoff_iso,),
            ).rowcount
            deleted_messages = conn.execute(
                "DELETE FROM messages WHERE created_at < ?",
                (cutoff_iso,),
            ).rowcount
        return {
            "deleted_mailboxes": max(0, deleted_mailboxes),
            "deleted_messages": max(0, deleted_messages),
        }


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _mailbox_row_to_dict(row: sqlite3.Row) -> dict[str, Any]:
    return {
        "id": row["id"],
        "local_part": row["local_part"],
        "domain": row["domain"],
        "token": row["token"],
        "created_at": row["created_at"],
    }


def _message_row_to_dict(row: sqlite3.Row) -> dict[str, Any]:
    raw_bytes = row["raw_source"]
    raw_source = raw_bytes.decode("utf-8", errors="replace") if isinstance(raw_bytes, bytes) else str(raw_bytes)
    return {
        "id": row["id"],
        "mailbox_id": row["mailbox_id"],
        "sender": row["sender"],
        "recipients": json.loads(row["recipients_json"]),
        "subject": row["subject"],
        "text_body": row["text_body"],
        "html_body": row["html_body"],
        "raw_source": raw_source,
        "created_at": row["created_at"],
    }
