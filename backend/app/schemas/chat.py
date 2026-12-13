from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.services.advisor.models import SourceCitation
from app.services.routing.models import QueryRoute


class ChatRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    message: str = Field(strict=True, min_length=1, description="Câu hỏi dinh dưỡng hoặc sức khỏe bằng tiếng Việt.")
    model_id: str | None = Field(
        default=None,
        min_length=1,
        max_length=300,
        description="Mã mô hình được chọn từ GET /api/models.",
    )
    conversation_id: UUID | None = Field(
        default=None,
        description="Cuộc trò chuyện đang tiếp tục; bỏ trống để tạo cuộc trò chuyện mới.",
    )
    source_document_id: str | None = Field(
        default=None,
        min_length=1,
        max_length=200,
        description="Giới hạn truy xuất vào PDF đã chọn từ danh sách ChromaDB.",
    )

    @field_validator("message")
    @classmethod
    def trim_message(cls, value: str) -> str:
        value = value.strip()
        if not value or any(0xD800 <= ord(character) <= 0xDFFF for character in value):
            raise ValueError("Câu hỏi phải chứa văn bản Unicode hợp lệ.")
        return value


class ChatResponse(BaseModel):
    answer: str
    route: QueryRoute
    sources: tuple[SourceCitation, ...] = ()
    provider: Literal["gemini", "ollama"] | None = Field(
        default=None,
        description="Provider được gọi hoặc được chọn cho phản hồi từ chối cố định.",
    )
    model: str | None = Field(
        default=None,
        description="Mô hình được dùng hoặc được chọn cho một phản hồi từ chối cố định.",
    )
    generation_called: bool = Field(
        default=False,
        description="True nếu provider sinh câu trả lời đã thực sự được gọi.",
    )
    response_time_ms: float = Field(ge=0)
    policy_group: str | None = Field(
        default=None, description="Nhóm quy định lời khuyên đã áp dụng."
    )
    risk_level: str | None = Field(
        default=None, description="Mức rủi ro low/medium/high/critical."
    )
    disclaimer: str | None = Field(
        default=None, description="Disclaimer do code gắn theo nhóm policy."
    )
    tool_used: bool = Field(
        default=False, description="True nếu câu trả lời dùng công cụ dữ liệu."
    )
    conversation_id: UUID | None = Field(
        default=None, description="ID cuộc trò chuyện đã lưu cục bộ."
    )


class ConversationRenameRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: str = Field(
        strict=True,
        min_length=1,
        max_length=100,
        description="Tên mới của cuộc trò chuyện.",
    )

    @field_validator("title")
    @classmethod
    def normalize_title(cls, value: str) -> str:
        value = " ".join(value.split())
        if not value:
            raise ValueError("Tên cuộc trò chuyện không được để trống.")
        if any(0xD800 <= ord(character) <= 0xDFFF for character in value):
            raise ValueError("Tên cuộc trò chuyện phải chứa văn bản Unicode hợp lệ.")
        return value


class ConversationSummary(BaseModel):
    id: UUID
    title: str
    created_at: datetime
    updated_at: datetime
    message_count: int = Field(ge=0)


class ConversationMessage(BaseModel):
    id: int = Field(ge=1)
    role: Literal["user", "assistant"]
    content: str
    created_at: datetime
    response: ChatResponse | None = None


class ConversationDetail(ConversationSummary):
    messages: tuple[ConversationMessage, ...]


class APIErrorResponse(BaseModel):
    detail: str


class ChatModelOptionResponse(BaseModel):
    id: str
    name: str
    provider: Literal["gemini", "ollama"]
    available: bool
    reason: str | None = None


class ChatModelsResponse(BaseModel):
    models: tuple[ChatModelOptionResponse, ...]
    default_model_id: str


class ChatSuggestion(BaseModel):
    document_id: str
    title: str
    question: str
    topic: str | None = None
    language: str | None = None
    page_count: int = Field(ge=0)


class ChatSuggestionsResponse(BaseModel):
    suggestions: tuple[ChatSuggestion, ...]
