"""Local SQLite catalog and short-lived chat audit records."""

from __future__ import annotations

import json
import sqlite3
from collections.abc import Iterable, Mapping
from datetime import UTC, datetime, timedelta
from pathlib import Path
from pathlib import PurePosixPath
from typing import Any
from uuid import UUID, uuid4

from app.schemas.chat import (
    ChatResponse,
    ConversationDetail,
    ConversationMessage,
    ConversationSummary,
)


CHAT_LOG_RETENTION = timedelta(days=30)
CONVERSATION_TITLE_MAX_LENGTH = 100
_SCHEMA_VERSION = 3


class ApplicationDatabaseError(RuntimeError):
    """Raised when the local application database cannot be read or written."""


class ConversationNotFoundError(ApplicationDatabaseError):
    """Raised when a requested local conversation does not exist."""


class ApplicationDatabase:
    def __init__(self, path: Path) -> None:
        self.path = path

    def record_chat(
        self,
        *,
        request_id: str,
        question: str,
        response: ChatResponse,
        conversation_id: UUID | None = None,
        now: datetime | None = None,
    ) -> None:
        timestamp = _timestamp(now or datetime.now(UTC))
        cutoff = _timestamp(_parse_timestamp(timestamp) - CHAT_LOG_RETENTION)
        sources = json.dumps(
            [source.model_dump(mode="json") for source in response.sources],
            ensure_ascii=False,
            separators=(",", ":"),
        )
        connection = self._connect()
        try:
            self._ensure_schema(connection)
            with connection:
                self._insert_chat_log(
                    connection,
                    request_id=request_id,
                    timestamp=timestamp,
                    question=question,
                    response=response,
                    conversation_id=conversation_id,
                    sources=sources,
                )
                connection.execute(
                    "DELETE FROM chat_logs WHERE created_at < ?", (cutoff,)
                )
        except sqlite3.Error as exc:
            raise ApplicationDatabaseError(
                "Could not persist the local chat record."
            ) from exc
        finally:
            connection.close()

    def get_conversation_history(
        self, conversation_id: UUID, *, limit: int
    ) -> tuple[dict[str, str], ...]:
        if limit <= 0:
            raise ValueError("limit must be positive")
        connection = self._connect()
        try:
            self._ensure_schema(connection)
            exists = connection.execute(
                "SELECT 1 FROM conversations WHERE id = ?", (str(conversation_id),)
            ).fetchone()
            if exists is None:
                raise ConversationNotFoundError("Conversation does not exist.")
            rows = connection.execute(
                """
                SELECT role, content FROM conversation_messages
                WHERE conversation_id = ?
                ORDER BY id DESC LIMIT ?
                """,
                (str(conversation_id), limit),
            ).fetchall()
            return tuple(
                {"role": row["role"], "content": row["content"]}
                for row in reversed(rows)
            )
        except sqlite3.Error as exc:
            raise ApplicationDatabaseError("Could not read conversation history.") from exc
        finally:
            connection.close()

    def get_raw_messages(
        self, conversation_id: UUID
    ) -> tuple[dict[str, Any], ...]:
        """Return stored turns with ``response_json`` for deterministic summaries."""
        connection = self._connect()
        try:
            self._ensure_schema(connection)
            rows = connection.execute(
                "SELECT id, role, content, response_json FROM conversation_messages "
                "WHERE conversation_id = ? ORDER BY id",
                (str(conversation_id),),
            ).fetchall()
            return tuple(dict(row) for row in rows)
        except sqlite3.Error as exc:
            raise ApplicationDatabaseError(
                "Could not read conversation messages."
            ) from exc
        finally:
            connection.close()

    def save_exchange(
        self,
        *,
        conversation_id: UUID | None,
        question: str,
        response: ChatResponse,
        now: datetime | None = None,
        request_id: str | None = None,
    ) -> UUID:
        timestamp = _timestamp(now or datetime.now(UTC))
        identifier = conversation_id or uuid4()
        serialized_response = response.model_dump_json(exclude={"conversation_id"})
        sources = json.dumps(
            [source.model_dump(mode="json") for source in response.sources],
            ensure_ascii=False,
            separators=(",", ":"),
        )
        connection = self._connect()
        try:
            self._ensure_schema(connection)
            with connection:
                existing = connection.execute(
                    "SELECT 1 FROM conversations WHERE id = ?", (str(identifier),)
                ).fetchone()
                if existing is None:
                    if conversation_id is not None:
                        raise ConversationNotFoundError("Conversation does not exist.")
                    connection.execute(
                        """
                        INSERT INTO conversations (id, title, created_at, updated_at)
                        VALUES (?, ?, ?, ?)
                        """,
                        (str(identifier), _conversation_title(question), timestamp, timestamp),
                    )
                connection.execute(
                    """
                    INSERT INTO conversation_messages
                        (conversation_id, role, content, created_at, response_json)
                    VALUES (?, 'user', ?, ?, NULL)
                    """,
                    (str(identifier), question, timestamp),
                )
                connection.execute(
                    """
                    INSERT INTO conversation_messages
                        (conversation_id, role, content, created_at, response_json)
                    VALUES (?, 'assistant', ?, ?, ?)
                    """,
                    (str(identifier), response.answer, timestamp, serialized_response),
                )
                connection.execute(
                    "UPDATE conversations SET updated_at = ? WHERE id = ?",
                    (timestamp, str(identifier)),
                )
                if request_id is not None:
                    self._insert_chat_log(
                        connection,
                        request_id=request_id,
                        timestamp=timestamp,
                        question=question,
                        response=response,
                        conversation_id=identifier,
                        sources=sources,
                    )
                    cutoff = _timestamp(
                        _parse_timestamp(timestamp) - CHAT_LOG_RETENTION
                    )
                    connection.execute(
                        "DELETE FROM chat_logs WHERE created_at < ?", (cutoff,)
                    )
            return identifier
        except ConversationNotFoundError:
            raise
        except sqlite3.Error as exc:
            raise ApplicationDatabaseError("Could not save conversation.") from exc
        finally:
            connection.close()

    @staticmethod
    def _insert_chat_log(
        connection: sqlite3.Connection,
        *,
        request_id: str,
        timestamp: str,
        question: str,
        response: ChatResponse,
        conversation_id: UUID | None,
        sources: str,
    ) -> None:
        connection.execute(
            """
            INSERT INTO chat_logs (
                request_id, created_at, question, answer, route, provider,
                model, response_time_ms, sources_json, policy_group,
                risk_level, disclaimer, tool_used, conversation_id
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                request_id,
                timestamp,
                question,
                response.answer,
                response.route.value,
                response.provider,
                response.model,
                response.response_time_ms,
                sources,
                response.policy_group,
                response.risk_level,
                response.disclaimer,
                int(response.tool_used),
                str(conversation_id) if conversation_id else None,
            ),
        )

    def create_conversation(
        self, *, now: datetime | None = None
    ) -> ConversationSummary:
        timestamp = _timestamp(now or datetime.now(UTC))
        identifier = uuid4()
        connection = self._connect()
        try:
            self._ensure_schema(connection)
            with connection:
                connection.execute(
                    """INSERT INTO conversations (id, title, created_at, updated_at)
                       VALUES (?, ?, ?, ?)""",
                    (str(identifier), "Cuộc trò chuyện mới", timestamp, timestamp),
                )
            return ConversationSummary(
                id=identifier,
                title="Cuộc trò chuyện mới",
                created_at=_parse_timestamp(timestamp),
                updated_at=_parse_timestamp(timestamp),
                message_count=0,
            )
        except sqlite3.Error as exc:
            raise ApplicationDatabaseError("Could not create conversation.") from exc
        finally:
            connection.close()

    def rename_conversation(
        self, conversation_id: UUID, title: str
    ) -> ConversationSummary:
        normalized = " ".join(title.split())
        if not normalized:
            raise ValueError("title must not be blank")
        if len(normalized) > CONVERSATION_TITLE_MAX_LENGTH:
            raise ValueError(
                "title must not exceed "
                f"{CONVERSATION_TITLE_MAX_LENGTH} characters"
            )
        connection = self._connect()
        try:
            self._ensure_schema(connection)
            with connection:
                cursor = connection.execute(
                    "UPDATE conversations SET title = ? WHERE id = ?",
                    (normalized, str(conversation_id)),
                )
                if cursor.rowcount == 0:
                    raise ConversationNotFoundError(
                        "Conversation does not exist."
                    )
                row = connection.execute(
                    """
                    SELECT c.id, c.title, c.created_at, c.updated_at,
                           COUNT(m.id) AS message_count
                    FROM conversations AS c
                    LEFT JOIN conversation_messages AS m
                        ON m.conversation_id = c.id
                    WHERE c.id = ? GROUP BY c.id
                    """,
                    (str(conversation_id),),
                ).fetchone()
            return _conversation_summary(row)
        except ConversationNotFoundError:
            raise
        except sqlite3.Error as exc:
            raise ApplicationDatabaseError(
                "Could not rename conversation."
            ) from exc
        finally:
            connection.close()

    def delete_conversation(self, conversation_id: UUID) -> None:
        connection = self._connect()
        try:
            self._ensure_schema(connection)
            with connection:
                deleted = connection.execute(
                    "DELETE FROM conversations WHERE id = ?",
                    (str(conversation_id),),
                ).rowcount
                if deleted == 0:
                    raise ConversationNotFoundError(
                        "Conversation does not exist."
                    )
                # Hard delete also removes the matching audit rows and, by
                # foreign-key cascade, every stored message.
                connection.execute(
                    "DELETE FROM chat_logs WHERE conversation_id = ?",
                    (str(conversation_id),),
                )
        except ConversationNotFoundError:
            raise
        except sqlite3.Error as exc:
            raise ApplicationDatabaseError(
                "Could not delete conversation."
            ) from exc
        finally:
            connection.close()

    def delete_all_conversations(self) -> None:
        connection = self._connect()
        try:
            self._ensure_schema(connection)
            with connection:
                connection.execute("DELETE FROM conversations")
                connection.execute("DELETE FROM chat_logs")
        except sqlite3.Error as exc:
            raise ApplicationDatabaseError(
                "Could not delete all local conversations."
            ) from exc
        finally:
            connection.close()

    def list_conversations(self, *, limit: int = 20) -> tuple[ConversationSummary, ...]:
        if limit <= 0 or limit > 100:
            raise ValueError("limit must be between 1 and 100")
        connection = self._connect()
        try:
            self._ensure_schema(connection)
            rows = connection.execute(
                """
                SELECT c.id, c.title, c.created_at, c.updated_at, COUNT(m.id) AS message_count
                FROM conversations AS c
                LEFT JOIN conversation_messages AS m ON m.conversation_id = c.id
                GROUP BY c.id
                ORDER BY c.updated_at DESC
                LIMIT ?
                """,
                (limit,),
            ).fetchall()
            return tuple(_conversation_summary(row) for row in rows)
        except sqlite3.Error as exc:
            raise ApplicationDatabaseError("Could not list conversations.") from exc
        finally:
            connection.close()

    def get_conversation(self, conversation_id: UUID) -> ConversationDetail:
        connection = self._connect()
        try:
            self._ensure_schema(connection)
            row = connection.execute(
                """
                SELECT c.id, c.title, c.created_at, c.updated_at, COUNT(m.id) AS message_count
                FROM conversations AS c LEFT JOIN conversation_messages AS m
                    ON m.conversation_id = c.id
                WHERE c.id = ? GROUP BY c.id
                """,
                (str(conversation_id),),
            ).fetchone()
            if row is None:
                raise ConversationNotFoundError("Conversation does not exist.")
            message_rows = connection.execute(
                """SELECT id, role, content, created_at, response_json
                   FROM conversation_messages WHERE conversation_id = ? ORDER BY id""",
                (str(conversation_id),),
            ).fetchall()
            return ConversationDetail(
                **_conversation_summary(row).model_dump(),
                messages=tuple(_conversation_message(message) for message in message_rows),
            )
        except ConversationNotFoundError:
            raise
        except (sqlite3.Error, ValueError) as exc:
            raise ApplicationDatabaseError("Could not read conversation.") from exc
        finally:
            connection.close()

    def sync_documents(
        self, documents: Iterable[Mapping[str, Any]]
    ) -> None:
        timestamp = _timestamp(datetime.now(UTC))
        rows = [_document_row(document, timestamp) for document in documents]
        connection = self._connect()
        try:
            self._ensure_schema(connection)
            with connection:
                connection.execute("UPDATE documents SET is_active = 0")
                connection.executemany(
                    """
                    INSERT INTO documents (
                        document_id, title, relative_path, source_url,
                        document_type, publisher, language, topic, status,
                        page_count, is_active, indexed_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    ON CONFLICT(document_id) DO UPDATE SET
                        title = excluded.title,
                        relative_path = excluded.relative_path,
                        source_url = excluded.source_url,
                        document_type = excluded.document_type,
                        publisher = excluded.publisher,
                        language = excluded.language,
                        topic = excluded.topic,
                        status = excluded.status,
                        page_count = excluded.page_count,
                        is_active = excluded.is_active,
                        indexed_at = excluded.indexed_at
                    """,
                    rows,
                )
        except sqlite3.Error as exc:
            raise ApplicationDatabaseError(
                "Could not synchronize the local document catalog."
            ) from exc
        finally:
            connection.close()

    # --- v3: conversation summary, preferences and long-term memories -----
    def get_conversation_summary(self, conversation_id: UUID) -> str | None:
        try:
            connection = self._connect()
        except sqlite3.Error as exc:
            raise ApplicationDatabaseError(
                "Could not open the local application database."
            ) from exc
        try:
            self._ensure_schema(connection)
            row = connection.execute(
                "SELECT summary FROM conversations WHERE id = ?",
                (str(conversation_id),),
            ).fetchone()
            return str(row["summary"]) if row and row["summary"] else None
        except sqlite3.Error as exc:
            raise ApplicationDatabaseError(
                "Could not read conversation summary."
            ) from exc
        finally:
            connection.close()

    def update_conversation_summary(
        self, conversation_id: UUID, summary: str, *, upto_message_id: int | None
    ) -> None:
        try:
            connection = self._connect()
        except sqlite3.Error as exc:
            raise ApplicationDatabaseError(
                "Could not open the local application database."
            ) from exc
        try:
            self._ensure_schema(connection)
            with connection:
                connection.execute(
                    "UPDATE conversations SET summary = ?, summary_upto_message_id = ? "
                    "WHERE id = ?",
                    (summary, upto_message_id, str(conversation_id)),
                )
        finally:
            connection.close()

    def list_preferences(self) -> tuple[dict[str, str], ...]:
        try:
            connection = self._connect()
        except sqlite3.Error as exc:
            raise ApplicationDatabaseError(
                "Could not open the local application database."
            ) from exc
        try:
            self._ensure_schema(connection)
            rows = connection.execute(
                "SELECT preference_key, preference_value, updated_at "
                "FROM user_preferences ORDER BY preference_key"
            ).fetchall()
            return tuple(dict(row) for row in rows)
        finally:
            connection.close()

    def set_preference(self, key: str, value: str) -> None:
        if not key.strip() or not value.strip():
            raise ValueError("preference key and value must not be blank")
        try:
            connection = self._connect()
        except sqlite3.Error as exc:
            raise ApplicationDatabaseError(
                "Could not open the local application database."
            ) from exc
        try:
            self._ensure_schema(connection)
            with connection:
                connection.execute(
                    "INSERT INTO user_preferences (preference_key, preference_value, updated_at) "
                    "VALUES (?, ?, ?) "
                    "ON CONFLICT(preference_key) DO UPDATE SET "
                    "preference_value = excluded.preference_value, "
                    "updated_at = excluded.updated_at",
                    (key.strip(), value.strip(), _timestamp(datetime.now(UTC))),
                )
        finally:
            connection.close()

    def delete_preference(self, key: str) -> bool:
        try:
            connection = self._connect()
        except sqlite3.Error as exc:
            raise ApplicationDatabaseError(
                "Could not open the local application database."
            ) from exc
        try:
            self._ensure_schema(connection)
            with connection:
                cursor = connection.execute(
                    "DELETE FROM user_preferences WHERE preference_key = ?", (key,)
                )
                return cursor.rowcount > 0
        finally:
            connection.close()

    def add_memory(
        self,
        *,
        memory_type: str,
        content: str,
        source_message_id: int | None = None,
        expires_at: datetime | None = None,
    ) -> int:
        allowed = {"dietary_restriction", "health_context", "preference", "goal"}
        if memory_type not in allowed:
            raise ValueError("unsupported memory_type")
        if not content.strip():
            raise ValueError("memory content must not be blank")
        try:
            connection = self._connect()
        except sqlite3.Error as exc:
            raise ApplicationDatabaseError(
                "Could not open the local application database."
            ) from exc
        try:
            self._ensure_schema(connection)
            with connection:
                cursor = connection.execute(
                    "INSERT INTO memories "
                    "(memory_type, content, source_message_id, created_at, expires_at) "
                    "VALUES (?, ?, ?, ?, ?)",
                    (
                        memory_type,
                        content.strip(),
                        source_message_id,
                        _timestamp(datetime.now(UTC)),
                        _timestamp(expires_at) if expires_at else None,
                    ),
                )
                return int(cursor.lastrowid or 0)
        finally:
            connection.close()

    def list_memories(
        self, *, now: datetime | None = None
    ) -> tuple[dict[str, Any], ...]:
        moment = _timestamp(now or datetime.now(UTC))
        try:
            connection = self._connect()
        except sqlite3.Error as exc:
            raise ApplicationDatabaseError(
                "Could not open the local application database."
            ) from exc
        try:
            self._ensure_schema(connection)
            rows = connection.execute(
                "SELECT id, memory_type, content, source_message_id, created_at, expires_at "
                "FROM memories WHERE expires_at IS NULL OR expires_at > ? "
                "ORDER BY id DESC",
                (moment,),
            ).fetchall()
            return tuple(dict(row) for row in rows)
        finally:
            connection.close()

    def delete_memory(self, memory_id: int) -> bool:
        try:
            connection = self._connect()
        except sqlite3.Error as exc:
            raise ApplicationDatabaseError(
                "Could not open the local application database."
            ) from exc
        try:
            self._ensure_schema(connection)
            with connection:
                cursor = connection.execute(
                    "DELETE FROM memories WHERE id = ?", (memory_id,)
                )
                return cursor.rowcount > 0
        finally:
            connection.close()

    def purge_expired_chat_logs(self, now: datetime | None = None) -> int:
        timestamp = _timestamp(now or datetime.now(UTC))
        cutoff = _timestamp(_parse_timestamp(timestamp) - CHAT_LOG_RETENTION)
        connection = self._connect()
        try:
            self._ensure_schema(connection)
            with connection:
                cursor = connection.execute(
                    "DELETE FROM chat_logs WHERE created_at < ?", (cutoff,)
                )
                return cursor.rowcount
        except sqlite3.Error as exc:
            raise ApplicationDatabaseError(
                "Could not apply local chat-log retention."
            ) from exc
        finally:
            connection.close()

    def _connect(self) -> sqlite3.Connection:
        try:
            if self.path != Path(":memory:"):
                self.path.parent.mkdir(parents=True, exist_ok=True)
            connection = sqlite3.connect(self.path, timeout=5)
            connection.row_factory = sqlite3.Row
            connection.execute("PRAGMA busy_timeout = 5000")
            connection.execute("PRAGMA foreign_keys = ON")
            if self.path != Path(":memory:"):
                connection.execute("PRAGMA journal_mode = WAL")
            return connection
        except (OSError, sqlite3.Error) as exc:
            raise ApplicationDatabaseError(
                "Could not open the local application database."
            ) from exc

    @staticmethod
    def _ensure_schema(connection: sqlite3.Connection) -> None:
        try:
            version = int(connection.execute("PRAGMA user_version").fetchone()[0])
            if version > _SCHEMA_VERSION:
                raise ApplicationDatabaseError(
                    "The local application database schema is newer than this app."
                )
            if version == _SCHEMA_VERSION:
                return
            with connection:
                if version == 0:
                    connection.execute(
                    """
                    CREATE TABLE documents (
                        document_id TEXT PRIMARY KEY NOT NULL,
                        title TEXT NOT NULL,
                        relative_path TEXT NOT NULL,
                        source_url TEXT,
                        document_type TEXT,
                        publisher TEXT,
                        language TEXT,
                        topic TEXT,
                        status TEXT NOT NULL,
                        page_count INTEGER NOT NULL CHECK (page_count >= 0),
                        is_active INTEGER NOT NULL CHECK (is_active IN (0, 1)),
                        indexed_at TEXT NOT NULL
                    )
                    """
                )
                    connection.execute(
                    """
                    CREATE TABLE chat_logs (
                        request_id TEXT PRIMARY KEY NOT NULL,
                        created_at TEXT NOT NULL,
                        question TEXT NOT NULL,
                        answer TEXT NOT NULL,
                        route TEXT NOT NULL,
                        provider TEXT,
                        model TEXT,
                        response_time_ms REAL NOT NULL
                            CHECK (response_time_ms >= 0),
                        sources_json TEXT NOT NULL,
                        policy_group TEXT,
                        risk_level TEXT,
                        disclaimer TEXT,
                        tool_used INTEGER NOT NULL CHECK (tool_used IN (0, 1)),
                        conversation_id TEXT
                    )
                    """
                )
                    connection.execute(
                    "CREATE INDEX idx_chat_logs_created_at ON chat_logs(created_at)"
                    )
                elif version == 1:
                    connection.execute("ALTER TABLE chat_logs ADD COLUMN conversation_id TEXT")
                connection.execute(
                    """CREATE TABLE IF NOT EXISTS conversations (
                        id TEXT PRIMARY KEY NOT NULL,
                        title TEXT NOT NULL,
                        created_at TEXT NOT NULL,
                        updated_at TEXT NOT NULL
                    )"""
                )
                connection.execute(
                    """CREATE TABLE IF NOT EXISTS conversation_messages (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        conversation_id TEXT NOT NULL REFERENCES conversations(id) ON DELETE CASCADE,
                        role TEXT NOT NULL CHECK (role IN ('user', 'assistant')),
                        content TEXT NOT NULL,
                        created_at TEXT NOT NULL,
                        response_json TEXT
                    )"""
                )
                connection.execute(
                    "CREATE INDEX IF NOT EXISTS idx_conversation_messages_conversation_id ON conversation_messages(conversation_id, id)"
                )
                connection.execute(
                    "CREATE INDEX IF NOT EXISTS idx_conversations_updated_at ON conversations(updated_at DESC)"
                )
                if version < 3:
                    _migrate_to_v3(connection)
                connection.execute(f"PRAGMA user_version = {_SCHEMA_VERSION}")
        except sqlite3.Error as exc:
            raise ApplicationDatabaseError(
                "Could not initialize the local application database."
            ) from exc


def _migrate_to_v3(connection: sqlite3.Connection) -> None:
    """v2 -> v3: conversation summary, user preferences, memories, VIEW messages."""
    columns = {
        str(row[1])
        for row in connection.execute("PRAGMA table_info(conversations)").fetchall()
    }
    if "summary" not in columns:
        connection.execute("ALTER TABLE conversations ADD COLUMN summary TEXT")
    if "summary_upto_message_id" not in columns:
        connection.execute(
            "ALTER TABLE conversations ADD COLUMN summary_upto_message_id INTEGER"
        )
    connection.execute(
        """CREATE TABLE IF NOT EXISTS user_preferences (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            preference_key TEXT NOT NULL UNIQUE,
            preference_value TEXT NOT NULL,
            updated_at TEXT NOT NULL
        )"""
    )
    connection.execute(
        """CREATE TABLE IF NOT EXISTS memories (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            memory_type TEXT NOT NULL CHECK (
                memory_type IN ('dietary_restriction', 'health_context', 'preference', 'goal')
            ),
            content TEXT NOT NULL,
            source_message_id INTEGER REFERENCES conversation_messages(id) ON DELETE SET NULL,
            created_at TEXT NOT NULL,
            expires_at TEXT
        )"""
    )
    connection.execute(
        "CREATE INDEX IF NOT EXISTS idx_memories_expires_at ON memories(expires_at)"
    )
    connection.execute(
        "CREATE VIEW IF NOT EXISTS messages AS SELECT * FROM conversation_messages"
    )


def _document_row(
    document: Mapping[str, Any], indexed_at: str
) -> tuple[Any, ...]:
    document_id = _required_text(document, "document_id")
    title = _required_text(document, "title")
    relative_path = _required_text(document, "relative_path")
    relative = PurePosixPath(relative_path.replace("\\", "/"))
    if relative.is_absolute() or ".." in relative.parts:
        raise ValueError("relative_path must be a safe relative path")
    relative_path = relative.as_posix()
    status = _required_text(document, "status")
    page_count = document.get("page_count")
    if isinstance(page_count, bool) or not isinstance(page_count, int) or page_count < 0:
        raise ValueError("page_count must be a non-negative integer")
    optional_fields = (
        "source_url",
        "document_type",
        "publisher",
        "language",
        "topic",
    )
    values = tuple(_optional_text(document, field) for field in optional_fields)
    return (
        document_id,
        title,
        relative_path,
        *values,
        status,
        page_count,
        int(status == "ok"),
        indexed_at,
    )


def _conversation_title(question: str) -> str:
    normalized = " ".join(question.split())
    return (
        normalized[:CONVERSATION_TITLE_MAX_LENGTH]
        or "Cuộc trò chuyện mới"
    )


def _conversation_summary(row: sqlite3.Row) -> ConversationSummary:
    return ConversationSummary(
        id=UUID(row["id"]),
        title=row["title"],
        created_at=_parse_timestamp(row["created_at"]),
        updated_at=_parse_timestamp(row["updated_at"]),
        message_count=int(row["message_count"]),
    )


def _conversation_message(row: sqlite3.Row) -> ConversationMessage:
    response = (
        ChatResponse.model_validate_json(row["response_json"])
        if row["response_json"] is not None
        else None
    )
    return ConversationMessage(
        id=int(row["id"]),
        role=row["role"],
        content=row["content"],
        created_at=_parse_timestamp(row["created_at"]),
        response=response,
    )


def _required_text(document: Mapping[str, Any], field: str) -> str:
    value = document.get(field)
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{field} must be a non-empty string")
    return value.strip()


def _optional_text(document: Mapping[str, Any], field: str) -> str | None:
    value = document.get(field)
    if value is None:
        return None
    if not isinstance(value, str):
        raise ValueError(f"{field} must be a string or null")
    return value.strip() or None


def _timestamp(value: datetime) -> str:
    if value.tzinfo is None:
        raise ValueError("Timestamps must include a timezone.")
    return value.astimezone(UTC).isoformat(timespec="microseconds")


def _parse_timestamp(value: str) -> datetime:
    return datetime.fromisoformat(value)
