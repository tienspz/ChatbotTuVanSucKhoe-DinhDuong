from uuid import uuid4

import pytest
from httpx import ASGITransport, AsyncClient

from app.api.dependencies import get_chat_service
from app.core.config import Settings
from app.main import create_app
from app.schemas.chat import ChatResponse
from app.services.routing.models import QueryRoute


class ConversationFakeService:
    def __init__(self) -> None:
        self.calls: list[tuple[str, tuple[object, ...]]] = []

    def answer(self, message, *, history=(), model_id=None):
        self.calls.append((message, tuple(history)))
        return ChatResponse(
            answer=f"Trả lời: {message}",
            route=QueryRoute.UNKNOWN,
            response_time_ms=1,
        )


def app_with(service, database_path):
    app = create_app(
        Settings(
            _env_file=None,
            app_env="development",
            warmup_on_startup=False,
            application_database_path=database_path,
        )
    )
    app.dependency_overrides[get_chat_service] = lambda: service
    return app


def app_with_history_limit(service, database_path, history_limit):
    app = create_app(
        Settings(
            _env_file=None,
            app_env="development",
            warmup_on_startup=False,
            application_database_path=database_path,
            conversation_history_limit=history_limit,
        )
    )
    app.dependency_overrides[get_chat_service] = lambda: service
    return app


@pytest.mark.asyncio
async def test_chat_creates_and_continues_a_saved_conversation(tmp_path):
    service = ConversationFakeService()
    app = app_with(service, tmp_path / "chat.sqlite3")
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as client:
        first = await client.post("/api/chat", json={"message": "Câu hỏi đầu"})
        assert first.status_code == 200
        conversation_id = first.json()["conversation_id"]

        detail = await client.get(f"/api/conversations/{conversation_id}")
        assert detail.status_code == 200
        assert [item["content"] for item in detail.json()["messages"]] == [
            "Câu hỏi đầu",
            "Trả lời: Câu hỏi đầu",
        ]

        second = await client.post(
            "/api/chat",
            json={"message": "Câu hỏi tiếp", "conversation_id": conversation_id},
        )

    assert second.status_code == 200
    assert second.json()["conversation_id"] == conversation_id
    assert service.calls[0] == ("Câu hỏi đầu", ())
    assert service.calls[1] == (
        "Câu hỏi tiếp",
        (
            {"role": "user", "content": "Câu hỏi đầu"},
            {"role": "assistant", "content": "Trả lời: Câu hỏi đầu"},
        ),
    )


@pytest.mark.asyncio
async def test_repeated_question_is_processed_as_a_new_turn(tmp_path):
    service = ConversationFakeService()
    app = app_with(service, tmp_path / "chat.sqlite3")
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as client:
        first = await client.post("/api/chat", json={"message": "Câu hỏi lặp"})
        conversation_id = first.json()["conversation_id"]
        second = await client.post(
            "/api/chat",
            json={
                "message": "Câu hỏi lặp",
                "conversation_id": conversation_id,
            },
        )
        detail = await client.get(f"/api/conversations/{conversation_id}")

    assert first.status_code == second.status_code == 200
    assert second.json()["conversation_id"] == conversation_id
    assert [message["content"] for message in detail.json()["messages"]] == [
        "Câu hỏi lặp",
        "Trả lời: Câu hỏi lặp",
        "Câu hỏi lặp",
        "Trả lời: Câu hỏi lặp",
    ]
    assert service.calls[1] == (
        "Câu hỏi lặp",
        (
            {"role": "user", "content": "Câu hỏi lặp"},
            {"role": "assistant", "content": "Trả lời: Câu hỏi lặp"},
        ),
    )


@pytest.mark.asyncio
async def test_conversation_history_is_isolated_and_limited_in_order(tmp_path):
    service = ConversationFakeService()
    app = app_with_history_limit(service, tmp_path / "chat.sqlite3", 4)
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as client:
        first = await client.post("/api/chat", json={"message": "Câu 1"})
        first_id = first.json()["conversation_id"]
        second = await client.post("/api/chat", json={"message": "Câu 1"})
        second_id = second.json()["conversation_id"]
        await client.post(
            "/api/chat",
            json={"message": "Câu 2", "conversation_id": first_id},
        )
        await client.post(
            "/api/chat",
            json={"message": "Câu 3", "conversation_id": first_id},
        )
        final = await client.post(
            "/api/chat",
            json={"message": "Câu 4", "conversation_id": first_id},
        )
        new_chat = await client.post("/api/chat", json={"message": "Chat mới"})

    assert first_id != second_id
    assert service.calls[0] == ("Câu 1", ())
    assert service.calls[2] == (
        "Câu 2",
        (
            {"role": "user", "content": "Câu 1"},
            {"role": "assistant", "content": "Trả lời: Câu 1"},
        ),
    )
    assert service.calls[4] == (
        "Câu 4",
        (
            {"role": "user", "content": "Câu 2"},
            {"role": "assistant", "content": "Trả lời: Câu 2"},
            {"role": "user", "content": "Câu 3"},
            {"role": "assistant", "content": "Trả lời: Câu 3"},
        ),
    )
    assert final.json()["conversation_id"] == first_id
    assert new_chat.json()["conversation_id"] not in (first_id, second_id)
    assert service.calls[-1] == ("Chat mới", ())


@pytest.mark.asyncio
async def test_conversation_list_and_missing_id_are_safe(tmp_path):
    service = ConversationFakeService()
    app = app_with(service, tmp_path / "chat.sqlite3")
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test") as client:
        created = await client.post("/api/chat", json={"message": "Một câu hỏi"})
        assert created.status_code == 200

        listed = await client.get("/api/conversations")
        missing = await client.get(f"/api/conversations/{uuid4()}")
        rejected = await client.post(
            "/api/chat",
            json={"message": "Không được gọi service", "conversation_id": str(uuid4())},
        )

    assert listed.status_code == 200
    assert listed.json()[0]["id"] == created.json()["conversation_id"]
    assert listed.json()[0]["message_count"] == 2
    assert missing.status_code == 404
    assert rejected.status_code == 404
    assert len(service.calls) == 1


@pytest.mark.asyncio
async def test_create_empty_conversation_is_listed(tmp_path):
    service = ConversationFakeService()
    app = app_with(service, tmp_path / "chat.sqlite3")
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as client:
        created = await client.post("/api/conversations")
        listed = await client.get("/api/conversations")

    assert created.status_code == 201
    assert created.json()["message_count"] == 0
    assert listed.status_code == 200
    assert listed.json()[0]["id"] == created.json()["id"]
    assert service.calls == []


@pytest.mark.asyncio
async def test_conversation_can_be_renamed_and_hard_deleted(tmp_path):
    service = ConversationFakeService()
    app = app_with(service, tmp_path / "chat.sqlite3")
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as client:
        created = await client.post("/api/chat", json={"message": "Câu hỏi đầu"})
        conversation_id = created.json()["conversation_id"]

        renamed = await client.patch(
            f"/api/conversations/{conversation_id}",
            json={"title": "  Kế hoạch   ăn uống  "},
        )
        listed = await client.get("/api/conversations")
        deleted = await client.delete(f"/api/conversations/{conversation_id}")
        missing_detail = await client.get(
            f"/api/conversations/{conversation_id}"
        )
        missing_delete = await client.delete(
            f"/api/conversations/{conversation_id}"
        )
        missing_chat = await client.post(
            "/api/chat",
            json={
                "message": "Không được gọi service",
                "conversation_id": conversation_id,
            },
        )
        empty_list = await client.get("/api/conversations")

    assert renamed.status_code == 200
    assert renamed.json()["title"] == "Kế hoạch ăn uống"
    assert renamed.json()["message_count"] == 2
    assert listed.json()[0]["title"] == "Kế hoạch ăn uống"
    assert deleted.status_code == 204
    assert deleted.content == b""
    assert missing_detail.status_code == 404
    assert missing_delete.status_code == 404
    assert missing_chat.status_code == 404
    assert empty_list.json() == []
    assert len(service.calls) == 1


@pytest.mark.asyncio
async def test_delete_all_conversations_clears_history_and_allows_new_chat(tmp_path):
    service = ConversationFakeService()
    app = app_with(service, tmp_path / "chat.sqlite3")
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as client:
        first = await client.post("/api/chat", json={"message": "Câu hỏi 1"})
        second = await client.post("/api/chat", json={"message": "Câu hỏi 2"})
        deleted = await client.delete("/api/conversations")
        repeated_delete = await client.delete("/api/conversations")
        empty_list = await client.get("/api/conversations")
        missing_first = await client.get(
            f"/api/conversations/{first.json()['conversation_id']}"
        )
        new_chat = await client.post(
            "/api/chat", json={"message": "Cuộc trò chuyện mới"}
        )

    assert first.status_code == second.status_code == 200
    assert deleted.status_code == repeated_delete.status_code == 204
    assert empty_list.json() == []
    assert missing_first.status_code == 404
    assert new_chat.status_code == 200
    assert new_chat.json()["conversation_id"] not in {
        first.json()["conversation_id"],
        second.json()["conversation_id"],
    }


@pytest.mark.asyncio
@pytest.mark.parametrize("title", ["", "   ", "x" * 101])
async def test_rename_rejects_invalid_titles(tmp_path, title):
    service = ConversationFakeService()
    app = app_with(service, tmp_path / "chat.sqlite3")
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as client:
        created = await client.post("/api/chat", json={"message": "Câu hỏi"})
        conversation_id = created.json()["conversation_id"]
        rejected = await client.patch(
            f"/api/conversations/{conversation_id}", json={"title": title}
        )
        unknown = await client.patch(
            f"/api/conversations/{uuid4()}", json={"title": "Tên hợp lệ"}
        )
        extra = await client.patch(
            f"/api/conversations/{conversation_id}",
            json={"title": "Tên hợp lệ", "id": conversation_id},
        )

    assert rejected.status_code == 422
    assert unknown.status_code == 404
    assert extra.status_code == 422
