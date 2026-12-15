import logging
import time
from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, Field

from app.api.dependencies import get_chat_service
from app.core.config import Settings, get_settings
from app.schemas.chat import (
    APIErrorResponse,
    ChatModelOptionResponse,
    ChatModelsResponse,
    ChatRequest,
    ChatResponse,
    ChatSuggestion,
    ChatSuggestionsResponse,
    ConversationDetail,
    ConversationRenameRequest,
    ConversationSummary,
)
from app.services.application_database import (
    ApplicationDatabase,
    ApplicationDatabaseError,
    ConversationNotFoundError,
)
from app.rag.vectorstore import ChromaCatalogError, list_indexed_pdf_documents
from app.services.chat import ChatApplicationService
from app.services.model_catalog import default_model_id, list_chat_models

router = APIRouter(prefix="/api", tags=["chat"])
logger = logging.getLogger(__name__)


def _conversation_identifier(conversation_id: str) -> UUID:
    try:
        return UUID(conversation_id)
    except ValueError:
        raise HTTPException(404, "Không tìm thấy cuộc trò chuyện.") from None


def _natural_pdf_question(title: str, topic: str | None) -> str:
    title_text = title.casefold()
    topic_text = (topic or "").casefold()

    if topic_text == "diabetes":
        if any(term in title_text for term in ("fibre", "fiber", "whole grain", "ngũ cốc")):
            return "Chất xơ và ngũ cốc nguyên hạt có thể giúp kiểm soát đường huyết như thế nào?"
        if any(term in title_text for term in ("sugar", "sweetened beverage", "fruit juice", "nước ngọt")):
            return "Uống nước ngọt thường xuyên có thể ảnh hưởng thế nào đến nguy cơ tiểu đường type 2?"
        if any(term in title_text for term in ("prediabetes", "tiền đái tháo đường", "tiền tiểu đường")):
            return "Nếu đang ở giai đoạn tiền tiểu đường, mình nên điều chỉnh ăn uống và vận động ra sao?"
        if "who fact sheet" in title_text:
            return "WHO nêu những biện pháp nào giúp phòng ngừa và kiểm soát bệnh tiểu đường?"
        if "diabetic diet" in title_text:
            return "Người mắc tiểu đường có thể xây dựng bữa ăn hằng ngày như thế nào?"
        return "Người mắc tiểu đường nên lưu ý gì trong chế độ ăn uống hằng ngày?"

    if topic_text == "food_safety":
        if any(term in title_text for term in ("allerg", "dị ứng")):
            return "Dị ứng thực phẩm có thể gây ra dấu hiệu nào và nên tránh dị nguyên ra sao?"
        if any(term in title_text for term in ("label", "nhãn")):
            return "Trên nhãn thực phẩm, mình nên xem những thông tin nào để chọn sản phẩm phù hợp?"
        if any(term in title_text for term in ("poison", "ngộ độc")):
            return "Bảo quản và chế biến thực phẩm thế nào để giảm nguy cơ ngộ độc?"
        return "Mình cần lưu ý gì khi bảo quản và chế biến thực phẩm an toàn?"

    if topic_text == "general_nutrition":
        if "alcohol" in title_text or "drinking" in title_text:
            return "Rượu bia có thể ảnh hưởng thế nào đến sức khỏe và dinh dưỡng?"
        if "eating disorders" in title_text:
            return "Khi thay đổi trong cách ăn uống ảnh hưởng sức khỏe, lúc nào nên tìm hỗ trợ chuyên môn?"
        if "fluid and electrolyte" in title_text:
            return "Cân bằng nước và điện giải có vai trò gì và cần lưu ý điều gì?"
        if "malabsorption" in title_text:
            return "Hội chứng kém hấp thu ảnh hưởng thế nào đến việc hấp thụ dinh dưỡng?"
        if "nutritional support" in title_text:
            return "Hỗ trợ dinh dưỡng được dùng trong những hoàn cảnh nào?"
        if "reference values" in title_text:
            return "Giá trị tham chiếu dinh dưỡng giúp đánh giá nhu cầu dinh dưỡng ra sao?"
        if "bảng thành phần thực phẩm" in title_text:
            return "Bảng thành phần thực phẩm Việt Nam cung cấp những thông tin dinh dưỡng nào?"
        if any(term in title_text for term in ("about nutrition", "food and nutrition", "health topic: nutrition")):
            return "Dinh dưỡng ảnh hưởng thế nào đến sức khỏe và những yếu tố nào tạo nên chế độ ăn lành mạnh?"
        if any(term in title_text for term in ("balanced diet", "eatwell", "dietary guideline", "healthy diet", "bữa ăn cân bằng")):
            return "Một bữa ăn cân bằng nên có những nhóm thực phẩm nào và phân chia ra sao?"
        if any(term in title_text for term in ("ultra-processed", "siêu chế biến")):
            return "Ăn nhiều thực phẩm siêu chế biến có thể ảnh hưởng sức khỏe như thế nào?"
        if any(term in title_text for term in ("drinking water", "water", "nước")):
            return "Mỗi ngày mình nên uống nước thế nào để đáp ứng nhu cầu của cơ thể?"
        if any(term in title_text for term in ("caffeine", "cà phê")):
            return "Caffeine ảnh hưởng thế nào đến sức khỏe, và mình nên cân nhắc gì trong chế độ dinh dưỡng hằng ngày?"
        if any(term in title_text for term in ("vegetarian", "ăn chay")):
            return "Ăn chay thế nào để vẫn đảm bảo đủ chất dinh dưỡng?"
        return "Mình nên bắt đầu xây dựng chế độ ăn lành mạnh từ những thay đổi nào?"

    if topic_text == "hypertension_cardiovascular":
        if any(term in title_text for term in ("sodium", "salt", "natri", "muối")):
            return "Giảm muối trong bữa ăn có thể giúp huyết áp thay đổi như thế nào?"
        if any(term in title_text for term in ("dash",)):
            return "Chế độ ăn DASH gồm những gì và mình có thể áp dụng vào bữa ăn hằng ngày ra sao?"
        if any(term in title_text for term in ("cholesterol", "triglyceride", "hdl", "ldl", "vldl")):
            if "cholesterol medicines" in title_text:
                return "Tài liệu giải thích thuốc điều trị cholesterol có tác dụng gì và người bệnh nên trao đổi điều gì với bác sĩ?"
            return "Mình nên điều chỉnh chế độ ăn thế nào để hỗ trợ kiểm soát cholesterol và bảo vệ tim mạch?"
        if any(term in title_text for term in ("mediterranean", "địa trung hải")):
            return "Chế độ ăn Địa Trung Hải có những điểm gì đáng áp dụng cho sức khỏe tim mạch?"
        if any(term in title_text for term in ("fibre", "fiber", "chất xơ")):
            return "Chất xơ có vai trò gì với huyết áp và sức khỏe tim mạch?"
        return "Người bị tăng huyết áp nên lưu ý gì về ăn uống và lượng muối mỗi ngày?"

    if topic_text == "kidney_liver":
        return "Người mắc bệnh thận mạn nên lưu ý gì về chế độ ăn và lựa chọn thực phẩm?"

    if topic_text == "macronutrients":
        if any(term in title_text for term in ("protein", "đạm")):
            return "Chất lượng protein được đánh giá ra sao và nên chọn nguồn đạm nào?"
        if any(term in title_text for term in ("fat", "lipid", "chất béo")):
            return "Chất béo nào nên ưu tiên và nên hạn chế loại nào trong bữa ăn?"
        if any(term in title_text for term in ("fiber", "fibre", "chất xơ")):
            return "Mỗi ngày nên bổ sung chất xơ từ thực phẩm nào và có lợi ích gì?"
        if any(term in title_text for term in ("carbohydrate", "carbohydrate")):
            return "Carbohydrate có vai trò gì và mình nên chọn nguồn nào trong bữa ăn?"
        return "Các chất dinh dưỡng đa lượng có vai trò gì và nên cân đối trong bữa ăn ra sao?"

    if topic_text == "malnutrition_stunting":
        return "Làm sao nhận biết nguy cơ suy dinh dưỡng và hỗ trợ cải thiện dinh dưỡng an toàn?"

    if topic_text == "maternal_child_nutrition":
        if any(term in title_text for term in ("pregnan", "mang thai")):
            return "Khi mang thai, mình cần lưu ý gì để ăn uống đủ chất và an toàn?"
        if any(term in title_text for term in ("breastfeed", "cho con bú")):
            return "Nuôi con bằng sữa mẹ có những lợi ích gì và mẹ nên lưu ý gì trong giai đoạn cho con bú?"
        if "cholesterol" in title_text:
            return "Trẻ em có cholesterol cao cần lưu ý gì về sức khỏe và chế độ ăn?"
        if "obesity" in title_text:
            return "Gia đình có thể hỗ trợ trẻ thừa cân xây dựng thói quen ăn uống và vận động lành mạnh ra sao?"
        if any(term in title_text for term in ("complementary", "ăn bổ sung")):
            return "Bé từ 6 đến 23 tháng nên ăn bổ sung thế nào để đảm bảo dinh dưỡng phù hợp?"
        if any(term in title_text for term in ("infant", "newborn")):
            return "Trẻ sơ sinh cần được nuôi dưỡng thế nào trong những tháng đầu đời?"
        if any(term in title_text for term in ("toddler", "child nutrition", "trẻ em")):
            return "Mình nên xây dựng bữa ăn đủ chất cho trẻ nhỏ như thế nào?"
        return "Trẻ em cần chế độ dinh dưỡng ra sao để hỗ trợ tăng trưởng khỏe mạnh?"

    if topic_text == "micronutrients_supplements":
        if any(term in title_text for term in ("sodium", "natri")):
            return "Natri trong chế độ ăn ảnh hưởng đến huyết áp ra sao và có thể hạn chế natri thế nào?"
        if "antioxidant" in title_text:
            return "Chất chống oxy hóa là gì và thường có trong những thực phẩm nào?"
        if "b vitamins" in title_text:
            return "Vitamin nhóm B có vai trò gì và có thể nhận từ những thực phẩm nào?"
        if "dietary supplements" in title_text:
            return "Tài liệu khuyến nghị lưu ý điều gì để sử dụng thực phẩm bổ sung an toàn?"
        if "minerals" in title_text:
            return "Khoáng chất nào cần thiết cho cơ thể và có thể nhận từ những nguồn thực phẩm nào?"
        if "vitamins" in title_text and "vitamin " not in title_text:
            return "Vitamin có vai trò gì và chế độ ăn đa dạng giúp cung cấp vitamin ra sao?"
        if "vitamin d supplementation" in title_text:
            return "Nghiên cứu tổng hợp bằng chứng nào về tác động của bổ sung vitamin D ngoài sức khỏe xương?"
        nutrients = (
            (("calcium", "canxi"), "canxi"),
            (("folate", "folic acid", "folic"), "axit folic"),
            (("iron", "sắt"), "sắt"),
            (("magnesium", "magie"), "magie"),
            (("omega-3", "omega 3"), "omega-3"),
            (("potassium", "kali"), "kali"),
            (("vitamin a", "carotenoid"), "vitamin A"),
            (("vitamin b12", "b12"), "vitamin B12"),
            (("vitamin c",), "vitamin C"),
            (("vitamin d",), "vitamin D"),
            (("vitamin e",), "vitamin E"),
            (("vitamin k",), "vitamin K"),
            (("zinc", "kẽm"), "kẽm"),
            (("sodium", "natri"), "natri"),
        )
        for terms, nutrient in nutrients:
            if any(term in title_text for term in terms):
                return f"Tài liệu về {nutrient} nêu những nguồn thực phẩm nào và lưu ý an toàn gì về thực phẩm bổ sung?"
        return "Mình nên bổ sung vitamin và khoáng chất từ thực phẩm thế nào cho hợp lý?"

    if topic_text == "obesity_weight":
        if any(term in title_text for term in ("weight-loss", "weight loss", "giảm cân")):
            return "Muốn giảm cân bền vững, mình nên điều chỉnh khẩu phần và thói quen ăn uống ra sao?"
        return "Mình có thể kiểm soát cân nặng bằng cách thay đổi ăn uống và vận động thế nào?"

    if topic_text == "older_adults":
        return "Người lớn tuổi nên ăn uống thế nào để duy trì dinh dưỡng và hạn chế mất cơ?"

    if topic_text == "physical_activity":
        return "Mỗi tuần nên vận động bao nhiêu và hình thức nào có lợi cho sức khỏe?"

    return "Mình nên áp dụng thông tin dinh dưỡng này vào bữa ăn hằng ngày như thế nào?"


@router.get("/models", response_model=ChatModelsResponse)
def list_models(
    settings: Annotated[Settings, Depends(get_settings)],
) -> ChatModelsResponse:
    return ChatModelsResponse(
        models=tuple(
            ChatModelOptionResponse.model_validate(model.model_dump())
            for model in list_chat_models(settings)
        ),
        default_model_id=default_model_id(settings),
    )


SUGGESTIONS_CACHE_SECONDS = 30.0
_suggestions_cache: dict[str, Any] = {"at": 0.0, "value": None}


def _cached_indexed_pdf_documents() -> tuple[dict[str, Any], ...]:
    """Cache the document catalog briefly; reading 8k chunk rows takes seconds."""
    cached_at = float(_suggestions_cache.get("at") or 0.0)
    if (
        cached_at
        and _suggestions_cache.get("func") is list_indexed_pdf_documents
        and (time.monotonic() - cached_at) < SUGGESTIONS_CACHE_SECONDS
    ):
        return _suggestions_cache["value"]
    documents = list_indexed_pdf_documents()
    _suggestions_cache["at"] = time.monotonic()
    _suggestions_cache["func"] = list_indexed_pdf_documents
    _suggestions_cache["value"] = documents
    return documents


@router.get(
    "/chat/suggestions",
    response_model=ChatSuggestionsResponse,
    responses={503: {"model": APIErrorResponse}},
)
def list_chat_suggestions(
) -> ChatSuggestionsResponse:
    try:
        documents = _cached_indexed_pdf_documents()
    except ChromaCatalogError as exc:
        logger.error(
            "PDF suggestion lookup failed error_type=%s",
            type(exc).__name__,
        )
        raise HTTPException(
            503, "Không thể tải câu hỏi gợi ý từ danh mục PDF."
        ) from None

    return ChatSuggestionsResponse(
        suggestions=tuple(
            ChatSuggestion(
                document_id=document["document_id"],
                title=document["title"][:160],
                question=_natural_pdf_question(
                    document["title"], document["topic"]
                ),
                topic=document["topic"],
                language=document["language"],
                page_count=document["page_count"],
            )
            for document in documents
        )
    )


@router.post("/chat", response_model=ChatResponse, responses={
    code: {"model": APIErrorResponse} for code in (404, 422, 429, 500, 502, 503, 504)
})
def chat(
    payload: ChatRequest, request: Request,
    settings: Annotated[Settings, Depends(get_settings)],
    service: Annotated[ChatApplicationService, Depends(get_chat_service)],
) -> ChatResponse:
    """Stateless advising; sync handler is executed by FastAPI's thread pool."""
    if len(payload.message) > settings.chat_max_message_length:
        raise HTTPException(422, "Câu hỏi vượt quá độ dài cho phép.")
    if payload.model_id is not None:
        request.state.provider = payload.model_id.split(":", 1)[0]
    else:
        request.state.provider = settings.llm_provider
    database = ApplicationDatabase(settings.application_database_path)
    history: tuple[dict[str, str], ...] = ()
    if payload.conversation_id is not None:
        try:
            history = database.get_conversation_history(
                payload.conversation_id,
                limit=settings.conversation_history_limit,
            )
            summary = database.get_conversation_summary(payload.conversation_id)
            if summary:
                history = (
                    {
                        "role": "user",
                        "content": (
                            "[Tóm tắt các thông tin người dùng đã nêu trong "
                            "những lượt cũ hơn]\n" + summary
                        ),
                    },
                    *history,
                )
        except ConversationNotFoundError:
            raise HTTPException(404, "Không tìm thấy cuộc trò chuyện.") from None
        except ApplicationDatabaseError as exc:
            logger.error(
                "Conversation history read failed request_id=%s error_type=%s",
                request.state.request_id,
                type(exc).__name__,
            )
            raise HTTPException(
                503, "Không thể tải lịch sử trò chuyện cục bộ. Vui lòng thử lại sau."
            ) from None
    answer_kwargs: dict[str, object] = {
        "history": history,
        "model_id": payload.model_id,
    }
    if payload.source_document_id is not None:
        answer_kwargs["source_document_id"] = payload.source_document_id
    result = service.answer(payload.message, **answer_kwargs)
    if settings.app_env != "test":
        try:
            conversation_id = database.save_exchange(
                conversation_id=payload.conversation_id,
                question=payload.message,
                response=result,
                request_id=request.state.request_id,
            )
            result = result.model_copy(update={"conversation_id": conversation_id})
            _refresh_conversation_summary(database, conversation_id, settings)
        except ApplicationDatabaseError as exc:
            logger.error(
                "Chat log persistence failed request_id=%s error_type=%s",
                request.state.request_id,
                type(exc).__name__,
            )
            raise HTTPException(
                503,
                "Không thể lưu nhật ký hỏi–đáp cục bộ. Vui lòng thử lại sau.",
            ) from None
    request.state.route_type = result.route.value
    request.state.provider = result.provider
    return result


@router.get(
    "/conversations",
    response_model=tuple[ConversationSummary, ...],
    responses={503: {"model": APIErrorResponse}},
)
def list_conversations(
    settings: Annotated[Settings, Depends(get_settings)],
) -> tuple[ConversationSummary, ...]:
    try:
        return ApplicationDatabase(settings.application_database_path).list_conversations()
    except ApplicationDatabaseError as exc:
        logger.error("Conversation list failed error_type=%s", type(exc).__name__)
        raise HTTPException(
            503, "Không thể tải lịch sử trò chuyện cục bộ. Vui lòng thử lại sau."
        ) from None


@router.delete(
    "/conversations",
    status_code=204,
    response_class=Response,
    responses={503: {"model": APIErrorResponse}},
)
def delete_all_conversations(
    settings: Annotated[Settings, Depends(get_settings)],
) -> Response:
    try:
        ApplicationDatabase(
            settings.application_database_path
        ).delete_all_conversations()
    except ApplicationDatabaseError as exc:
        logger.error(
            "Conversation history clear failed error_type=%s",
            type(exc).__name__,
        )
        raise HTTPException(
            503, "Không thể xóa lịch sử trò chuyện. Vui lòng thử lại sau."
        ) from None
    return Response(status_code=204)


@router.post(
    "/conversations",
    response_model=ConversationSummary,
    status_code=201,
    responses={503: {"model": APIErrorResponse}},
)
def create_conversation(
    settings: Annotated[Settings, Depends(get_settings)],
) -> ConversationSummary:
    try:
        return ApplicationDatabase(settings.application_database_path).create_conversation()
    except ApplicationDatabaseError as exc:
        logger.error("Conversation create failed error_type=%s", type(exc).__name__)
        raise HTTPException(
            503, "Không thể tạo cuộc trò chuyện cục bộ. Vui lòng thử lại sau."
        ) from None


@router.patch(
    "/conversations/{conversation_id}",
    response_model=ConversationSummary,
    responses={
        404: {"model": APIErrorResponse},
        422: {"model": APIErrorResponse},
        503: {"model": APIErrorResponse},
    },
)
def rename_conversation(
    conversation_id: str,
    payload: ConversationRenameRequest,
    settings: Annotated[Settings, Depends(get_settings)],
) -> ConversationSummary:
    identifier = _conversation_identifier(conversation_id)
    try:
        return ApplicationDatabase(
            settings.application_database_path
        ).rename_conversation(identifier, payload.title)
    except ConversationNotFoundError:
        raise HTTPException(404, "Không tìm thấy cuộc trò chuyện.") from None
    except ValueError:
        raise HTTPException(
            422, "Tên cuộc trò chuyện không hợp lệ."
        ) from None
    except ApplicationDatabaseError as exc:
        logger.error(
            "Conversation rename failed error_type=%s", type(exc).__name__
        )
        raise HTTPException(
            503, "Không thể đổi tên cuộc trò chuyện. Vui lòng thử lại sau."
        ) from None


@router.delete(
    "/conversations/{conversation_id}",
    status_code=204,
    response_class=Response,
    responses={
        404: {"model": APIErrorResponse},
        503: {"model": APIErrorResponse},
    },
)
def delete_conversation(
    conversation_id: str,
    settings: Annotated[Settings, Depends(get_settings)],
) -> Response:
    identifier = _conversation_identifier(conversation_id)
    try:
        ApplicationDatabase(
            settings.application_database_path
        ).delete_conversation(identifier)
    except ConversationNotFoundError:
        raise HTTPException(404, "Không tìm thấy cuộc trò chuyện.") from None
    except ApplicationDatabaseError as exc:
        logger.error(
            "Conversation delete failed error_type=%s", type(exc).__name__
        )
        raise HTTPException(
            503, "Không thể xóa cuộc trò chuyện. Vui lòng thử lại sau."
        ) from None
    return Response(status_code=204)


@router.get(
    "/conversations/{conversation_id}",
    response_model=ConversationDetail,
    responses={404: {"model": APIErrorResponse}, 503: {"model": APIErrorResponse}},
)
def get_conversation(
    conversation_id: str,
    settings: Annotated[Settings, Depends(get_settings)],
) -> ConversationDetail:
    identifier = _conversation_identifier(conversation_id)
    try:
        return ApplicationDatabase(settings.application_database_path).get_conversation(identifier)
    except ConversationNotFoundError:
        raise HTTPException(404, "Không tìm thấy cuộc trò chuyện.") from None
    except ApplicationDatabaseError as exc:
        logger.error("Conversation read failed error_type=%s", type(exc).__name__)
        raise HTTPException(
            503, "Không thể tải lịch sử trò chuyện cục bộ. Vui lòng thử lại sau."
        ) from None


class PreferenceRequest(BaseModel):
    value: str = Field(min_length=1, max_length=500)


def _memory_database(settings: Settings) -> ApplicationDatabase:
    if not settings.enable_long_term_memory:
        raise HTTPException(404, "Tính năng bộ nhớ dài hạn đang tắt.")
    return ApplicationDatabase(settings.application_database_path)


@router.get("/preferences")
def list_preferences(
    settings: Annotated[Settings, Depends(get_settings)],
) -> dict[str, object]:
    database = _memory_database(settings)
    return {"preferences": [dict(item) for item in database.list_preferences()]}


@router.put("/preferences/{key}")
def set_preference(
    key: str,
    payload: PreferenceRequest,
    settings: Annotated[Settings, Depends(get_settings)],
) -> dict[str, str]:
    database = _memory_database(settings)
    database.set_preference(key, payload.value)
    return {"preference_key": key, "preference_value": payload.value}


@router.delete("/preferences/{key}", status_code=204)
def delete_preference(
    key: str,
    settings: Annotated[Settings, Depends(get_settings)],
) -> Response:
    database = _memory_database(settings)
    if not database.delete_preference(key):
        raise HTTPException(404, "Không tìm thấy tùy chọn này.")
    return Response(status_code=204)


@router.get("/memories")
def list_memories(
    settings: Annotated[Settings, Depends(get_settings)],
) -> dict[str, object]:
    database = _memory_database(settings)
    return {"memories": [dict(item) for item in database.list_memories()]}


@router.delete("/memories/{memory_id}", status_code=204)
def delete_memory(
    memory_id: int,
    settings: Annotated[Settings, Depends(get_settings)],
) -> Response:
    database = _memory_database(settings)
    if not database.delete_memory(memory_id):
        raise HTTPException(404, "Không tìm thấy ghi nhớ này.")
    return Response(status_code=204)



def _refresh_conversation_summary(
    database: ApplicationDatabase, conversation_id: UUID, settings: Settings
) -> None:
    """Summarise older turns once the window grows past the keep-recent limit."""
    from app.services.advisor.summary import summarize_messages

    messages = database.get_raw_messages(conversation_id)
    keep_recent = max(0, settings.conversation_summary_keep_recent)
    if len(messages) <= keep_recent * 2:
        return
    older = messages[:-keep_recent] if keep_recent else messages
    summary = summarize_messages(older)
    if summary:
        database.update_conversation_summary(
            conversation_id, summary, upto_message_id=older[-1].get("id")
        )
