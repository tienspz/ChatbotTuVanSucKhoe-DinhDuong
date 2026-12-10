import sqlite3
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

import pytest

from app.schemas.chat import ChatResponse
from app.rag.ingest import _sync_document_catalog
from app.services.application_database import (
    ApplicationDatabase,
    ApplicationDatabaseError,
    ConversationNotFoundError,
)
from app.rag.vectorstore import list_indexed_pdf_documents
from app.services.routing.models import QueryRoute


def _response() -> ChatResponse:
    return ChatResponse(
        answer="Ăn đa dạng thực phẩm [Nguồn 1].",
        route=QueryRoute.RAG_HEALTH,
        provider="ollama",
        model="qwen3:4b-instruct",
        response_time_ms=12.5,
    )


def test_chat_log_is_local_and_expires_after_thirty_days(tmp_path):
    database = ApplicationDatabase(tmp_path / "chat.sqlite3")
    first_time = datetime(2026, 1, 1, tzinfo=UTC)
    database.record_chat(
        request_id="first-request",
        question="Câu hỏi sức khỏe",
        response=_response(),
        now=first_time,
    )
    database.record_chat(
        request_id="second-request",
        question="Câu hỏi mới",
        response=_response(),
        now=first_time + timedelta(days=31),
    )

    with sqlite3.connect(database.path) as connection:
        rows = connection.execute(
            "SELECT request_id, question, answer, route, provider, model "
            "FROM chat_logs ORDER BY request_id"
        ).fetchall()
        columns = {
            row[1] for row in connection.execute("PRAGMA table_info(chat_logs)")
        }

    assert rows == [
        (
            "second-request",
            "Câu hỏi mới",
            "Ăn đa dạng thực phẩm [Nguồn 1].",
            "RAG_HEALTH",
            "ollama",
            "qwen3:4b-instruct",
        )
    ]
    assert not {"ip_address", "user_id", "prompt", "evidence"} & columns


def test_document_catalog_sync_is_idempotent_and_marks_removed_documents_inactive(
    tmp_path,
):
    database = ApplicationDatabase(tmp_path / "chat.sqlite3")
    document = {
        "document_id": "pdf-1",
        "title": "Hướng dẫn dinh dưỡng",
        "relative_path": "vi/nutrition/guide.pdf",
        "source_url": "https://example.org/guide",
        "document_type": "nutrition",
        "language": "vi",
        "topic": "nutrition",
        "status": "ok",
        "page_count": 4,
    }

    database.sync_documents([document])
    database.sync_documents([document])
    database.sync_documents([])

    with sqlite3.connect(database.path) as connection:
        rows = connection.execute(
            "SELECT document_id, title, relative_path, is_active FROM documents"
        ).fetchall()

    assert rows == [
        ("pdf-1", "Hướng dẫn dinh dưỡng", "vi/nutrition/guide.pdf", 0)
    ]


def test_invalid_document_metadata_is_reported(tmp_path):
    database = ApplicationDatabase(tmp_path / "chat.sqlite3")

    with pytest.raises(ValueError, match="document_id"):
        database.sync_documents([{"title": "Thiếu ID"}])


def test_database_write_errors_are_not_silently_ignored(tmp_path):
    path_is_a_directory = tmp_path / "not-a-database"
    path_is_a_directory.mkdir()
    database = ApplicationDatabase(path_is_a_directory)

    with pytest.raises(ApplicationDatabaseError):
        database.record_chat(
            request_id="request",
            question="Câu hỏi",
            response=_response(),
        )


def test_conversation_rename_and_delete_remove_all_local_rows(tmp_path):
    database = ApplicationDatabase(tmp_path / "chat.sqlite3")
    conversation_id = database.save_exchange(
        conversation_id=None,
        question="Câu hỏi sức khỏe",
        response=_response(),
    )
    database.record_chat(
        request_id="conversation-request",
        question="Câu hỏi sức khỏe",
        response=_response(),
        conversation_id=conversation_id,
    )

    renamed = database.rename_conversation(
        conversation_id, "  Kế hoạch   ăn uống  "
    )

    assert renamed.title == "Kế hoạch ăn uống"
    assert renamed.message_count == 2
    assert database.get_conversation(conversation_id).title == "Kế hoạch ăn uống"

    database.delete_conversation(conversation_id)

    with sqlite3.connect(database.path) as connection:
        counts = {
            table: connection.execute(
                f"SELECT COUNT(*) FROM {table}"
            ).fetchone()[0]
            for table in ("conversations", "conversation_messages", "chat_logs")
        }

    assert counts == {
        "conversations": 0,
        "conversation_messages": 0,
        "chat_logs": 0,
    }
    with pytest.raises(ConversationNotFoundError):
        database.delete_conversation(conversation_id)
    with pytest.raises(ConversationNotFoundError):
        database.rename_conversation(conversation_id, "Tên khác")


def test_delete_all_conversations_removes_history_and_logs_but_keeps_documents(
    tmp_path,
):
    database = ApplicationDatabase(tmp_path / "chat.sqlite3")
    database.sync_documents(
        [
            {
                "document_id": "pdf-1",
                "title": "Hướng dẫn dinh dưỡng",
                "relative_path": "vi/nutrition/guide.pdf",
                "status": "ok",
                "page_count": 1,
            }
        ]
    )
    first_id = database.save_exchange(
        conversation_id=None,
        question="Câu hỏi 1",
        response=_response(),
        request_id="conversation-request-1",
    )
    database.save_exchange(
        conversation_id=None,
        question="Câu hỏi 2",
        response=_response(),
        request_id="conversation-request-2",
    )
    database.record_chat(
        request_id="legacy-request",
        question="Câu hỏi cũ",
        response=_response(),
    )

    database.delete_all_conversations()

    with sqlite3.connect(database.path) as connection:
        counts = {
            table: connection.execute(
                f"SELECT COUNT(*) FROM {table}"
            ).fetchone()[0]
            for table in (
                "conversations",
                "conversation_messages",
                "chat_logs",
                "documents",
            )
        }

    assert counts == {
        "conversations": 0,
        "conversation_messages": 0,
        "chat_logs": 0,
        "documents": 1,
    }
    assert database.list_conversations() == ()
    assert ApplicationDatabase(database.path).list_conversations() == ()
    with pytest.raises(ConversationNotFoundError):
        database.get_conversation(first_id)


def test_conversation_rename_rejects_blank_or_overlong_titles(tmp_path):
    database = ApplicationDatabase(tmp_path / "chat.sqlite3")
    conversation_id = database.create_conversation().id

    with pytest.raises(ValueError):
        database.rename_conversation(conversation_id, "   ")
    with pytest.raises(ValueError):
        database.rename_conversation(conversation_id, "x" * 101)

    assert database.get_conversation(conversation_id).title == (
        "Cuộc trò chuyện mới"
    )


def test_indexed_pdf_suggestions_read_current_chroma_metadata(tmp_path, monkeypatch):
    import chromadb
    from chromadb.config import Settings as ChromaSettings

    from app.rag import vectorstore

    chroma_dir = tmp_path / "chroma"
    monkeypatch.setattr(vectorstore, "CHROMA_DIR", chroma_dir)
    monkeypatch.setattr(vectorstore, "COLLECTION_NAME", "suggestion-test")
    client = chromadb.PersistentClient(
        path=str(chroma_dir),
        settings=ChromaSettings(anonymized_telemetry=False),
    )
    collection = client.create_collection(
        "suggestion-test", embedding_function=None
    )
    collection.add(
        ids=["pdf-1-page-1", "pdf-1-page-3", "not-a-pdf"],
        embeddings=[[1.0, 0.0], [0.0, 1.0], [0.5, 0.5]],
        metadatas=[
            {
                "doc_id": "pdf-1",
                "rel_path": "vi/food/safety.pdf",
                "title": "Hướng dẫn an toàn thực phẩm",
                "topic": "food_safety",
                "language": "vi",
                "page_end": 1,
            },
            {
                "doc_id": "pdf-1",
                "rel_path": "vi/food/safety.pdf",
                "title": "Hướng dẫn an toàn thực phẩm",
                "topic": "food_safety",
                "language": "vi",
                "page_end": 3,
            },
            {
                "doc_id": "txt-1",
                "rel_path": "vi/food/guide.txt",
                "title": "Tài liệu không phải PDF",
                "topic": "food",
                "language": "vi",
                "page_end": 1,
            },
        ],
    )

    documents = list_indexed_pdf_documents()

    assert documents == (
        {
            "document_id": "pdf-1",
            "title": "Hướng dẫn an toàn thực phẩm",
            "topic": "food_safety",
            "language": "vi",
            "page_count": 3,
        },
    )


def test_pdf_ingestion_metadata_is_copied_to_the_document_catalog(
    tmp_path, monkeypatch
):
    settings = SimpleNamespace(
        application_database_path=tmp_path / "chat.sqlite3"
    )
    monkeypatch.setattr(
        "app.core.config.Settings",
        lambda **_kwargs: settings,
    )
    document = SimpleNamespace(
        doc_id="pdf-1",
        rel_path="vi/food/guide.pdf",
        title="Hướng dẫn dinh dưỡng",
        doctype="pdf",
        language="vi",
        topic="food",
        page_count=3,
        metadata={"SourceURL": "https://example.org/guide", "Author": "VLU"},
    )

    _sync_document_catalog(
        [{"doc_id": "pdf-1", "status": "ok"}],
        {"pdf-1": document},
    )

    with sqlite3.connect(settings.application_database_path) as connection:
        row = connection.execute(
            "SELECT document_id, title, relative_path, source_url, publisher, "
            "status, page_count, is_active FROM documents"
        ).fetchone()

    assert row == (
        "pdf-1",
        "Hướng dẫn dinh dưỡng",
        "vi/food/guide.pdf",
        "https://example.org/guide",
        "VLU",
        "ok",
        3,
        1,
    )
