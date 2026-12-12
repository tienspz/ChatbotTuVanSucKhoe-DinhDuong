import sqlite3
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest

from app.services.application_database import ApplicationDatabase


def _create_v2_database(path) -> None:
    connection = sqlite3.connect(path)
    connection.executescript(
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
        );
        CREATE TABLE chat_logs (
            request_id TEXT PRIMARY KEY NOT NULL,
            created_at TEXT NOT NULL,
            question TEXT NOT NULL,
            answer TEXT NOT NULL,
            route TEXT NOT NULL,
            provider TEXT,
            model TEXT,
            response_time_ms REAL NOT NULL CHECK (response_time_ms >= 0),
            sources_json TEXT NOT NULL,
            policy_group TEXT,
            risk_level TEXT,
            disclaimer TEXT,
            tool_used INTEGER NOT NULL CHECK (tool_used IN (0, 1)),
            conversation_id TEXT
        );
        CREATE TABLE conversations (
            id TEXT PRIMARY KEY NOT NULL,
            title TEXT NOT NULL,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );
        CREATE TABLE conversation_messages (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            conversation_id TEXT NOT NULL REFERENCES conversations(id) ON DELETE CASCADE,
            role TEXT NOT NULL CHECK (role IN ('user', 'assistant')),
            content TEXT NOT NULL,
            created_at TEXT NOT NULL,
            response_json TEXT
        );
        PRAGMA user_version = 2;
        """
    )
    conversation_id = str(uuid4())
    now = "2026-12-10T00:00:00+00:00"
    connection.execute(
        "INSERT INTO conversations (id, title, created_at, updated_at) VALUES (?, ?, ?, ?)",
        (conversation_id, "Tiểu đường", now, now),
    )
    connection.execute(
        "INSERT INTO conversation_messages (conversation_id, role, content, created_at, response_json) "
        "VALUES (?, 'user', 'Bố tôi bị tiểu đường.', ?, NULL)",
        (conversation_id, now),
    )
    connection.commit()
    connection.close()
    return conversation_id


def test_v2_database_migrates_to_v3_without_losing_history(tmp_path):
    path = tmp_path / "chatbot.sqlite3"
    conversation_id = _create_v2_database(path)

    database = ApplicationDatabase(path)
    history = database.get_conversation_history(
        __import__("uuid").UUID(conversation_id), limit=10
    )

    assert history == ({"role": "user", "content": "Bố tôi bị tiểu đường."},)
    connection = sqlite3.connect(path)
    assert connection.execute("PRAGMA user_version").fetchone()[0] == 3
    tables = {
        row[0]
        for row in connection.execute(
            "SELECT name FROM sqlite_master WHERE type IN ('table', 'view')"
        )
    }
    assert {"user_preferences", "memories", "messages"} <= tables
    columns = {
        row[1] for row in connection.execute("PRAGMA table_info(conversations)")
    }
    assert {"summary", "summary_upto_message_id"} <= columns
    connection.close()


def test_preferences_and_memories_respect_expiry(tmp_path):
    database = ApplicationDatabase(tmp_path / "chatbot.sqlite3")

    database.set_preference("diet", "vegetarian")
    database.set_preference("diet", "vegan")
    assert [(row["preference_key"], row["preference_value"]) for row in database.list_preferences()] == [
        ("diet", "vegan")
    ]
    assert database.delete_preference("diet") is True
    assert database.list_preferences() == ()

    database.add_memory(memory_type="goal", content="Giảm 3 kg trong 2 tháng")
    database.add_memory(
        memory_type="health_context",
        content="Dị ứng sữa bò",
        expires_at=datetime.now(UTC) - timedelta(days=1),
    )
    active = database.list_memories()
    assert [row["content"] for row in active] == ["Giảm 3 kg trong 2 tháng"]
    assert database.delete_memory(int(active[0]["id"])) is True
    assert database.list_memories() == ()


def test_invalid_memory_type_is_rejected(tmp_path):
    database = ApplicationDatabase(tmp_path / "chatbot.sqlite3")

    with pytest.raises(ValueError):
        database.add_memory(memory_type="forbidden", content="x")


def test_conversation_summary_round_trip(tmp_path):
    from uuid import UUID

    database = ApplicationDatabase(tmp_path / "chatbot.sqlite3")
    conversation_id = database.create_conversation().id
    database.update_conversation_summary(
        conversation_id, "Chủ đề đã hỏi: tiểu đường.", upto_message_id=4
    )

    assert database.get_conversation_summary(conversation_id) == (
        "Chủ đề đã hỏi: tiểu đường."
    )
    assert isinstance(conversation_id, UUID)
