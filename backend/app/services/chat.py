"""Application boundary for policy-checked PDF retrieval and chat."""

import logging
import time
from threading import Lock, local
from typing import Protocol

from app.core.config import Settings
from app.schemas.chat import ChatResponse
from app.services.advisor.errors import (
    AdvisorError,
    AdvisorRetrievalUnavailableError,
    AdvisorTranslationUnavailableError,
)
from app.services.advisor.generation import AnswerGenerator
from app.services.advisor.models import AdvisorAnswer
from app.services.advisor.messages import REFUSAL_MESSAGES
from app.services.advisor.providers import build_answer_generator
from app.services.advisor.service import HealthAdvisorService
from app.services.advice import IntentRouter, PolicyEnforcer, load_policy
from app.services.model_catalog import (
    ChatModelOption,
    default_model_id,
    resolve_chat_model,
)
from app.services.retrieval.query_translation import QueryTranslationService
from app.services.retrieval.rag_search import RagKnowledgeSearchService
from app.services.retrieval.rag_search import QueryTranslationFailedError
from app.services.routing.model_router import select_auto_model
from app.services.vector_store.models import VectorSearchResult


logger = logging.getLogger(__name__)


class Advisor(Protocol):
    def answer(
        self,
        message: str,
        *,
        history: tuple[object, ...],
        include_debug: bool,
        source_document_id: str | None = None,
    ) -> AdvisorAnswer: ...


class LazyAnswerGenerator:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self._delegates: dict[str, AnswerGenerator] = {}
        self._initialization_lock = Lock()
        self._request_state = local()

    @property
    def delegate(self) -> AnswerGenerator | None:
        return self._delegates.get(default_model_id(self.settings))

    @delegate.setter
    def delegate(self, value: AnswerGenerator | None) -> None:
        key = default_model_id(self.settings)
        if value is None:
            self._delegates.pop(key, None)
        else:
            self._delegates[key] = value

    @property
    def provider(self) -> str | None:
        return getattr(self._request_state, "provider", None)

    @property
    def model(self) -> str | None:
        return getattr(self._request_state, "model", None)

    @property
    def called(self) -> bool:
        return bool(getattr(self._request_state, "called", False))

    def reset_call_state(self, model: ChatModelOption | None = None) -> None:
        self._request_state.called = False
        self._request_state.provider = None
        self._request_state.model = None
        self._request_state.model_id = (
            model.id if model is not None else default_model_id(self.settings)
        )

    def warm_up(self) -> None:
        """Load the local generation model so the first question is not cold."""
        if self.settings.llm_provider != "ollama":
            return
        self.reset_call_state()
        warmup_settings = _settings_for_model(
            self.settings, default_model_id(self.settings)
        ).model_copy(update={"llm_max_output_tokens": 8})
        build_answer_generator(warmup_settings).generate(
            question="ping",
            evidence_context="ping",
        )

    def generate(self, *, question: str, evidence_context: str) -> str:
        self._request_state.called = True
        model = self._request_state.model_id
        if model not in self._delegates:
            with self._initialization_lock:
                if model not in self._delegates:
                    self._delegates[model] = build_answer_generator(
                        _settings_for_model(self.settings, model)
                    )
        self._request_state.provider, self._request_state.model = model.split(":", 1)
        return self._delegates[model].generate(
            question=question,
            evidence_context=evidence_context,
        )


class LazyRetrievalService:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.delegate: RagKnowledgeSearchService | None = None
        self._translator: QueryTranslationService | None = None
        self._initialization_lock = Lock()

    def _translate(self, query: str) -> str:
        if self._translator is None:
            with self._initialization_lock:
                if self._translator is None:
                    self._translator = QueryTranslationService.from_settings(self.settings)
        return self._translator.translate(query)

    def search(self, query: str, **kwargs: object) -> tuple[VectorSearchResult, ...]:
        if self.delegate is None:
            with self._initialization_lock:
                if self.delegate is None:
                    self.delegate = RagKnowledgeSearchService(
                        default_top_k=self.settings.rag_top_k,
                        persist_directory=self.settings.rag_chroma_dir,
                        collection_name=self.settings.rag_collection_name,
                        translator=self._translate,
                        fail_on_translation_error=self.settings.rag_evaluation_mode,
                    )
        delegate = self.delegate
        if delegate is None:
            raise AdvisorRetrievalUnavailableError(
                "Dữ liệu tra cứu đang tạm thời không khả dụng."
            )
        try:
            return delegate.search(query, **kwargs)
        except QueryTranslationFailedError:
            if self.settings.rag_evaluation_mode:
                raise AdvisorTranslationUnavailableError(
                    "Query translation was unavailable during evaluation."
                ) from None
            raise AdvisorRetrievalUnavailableError(
                "Dữ liệu tra cứu đang tạm thời không khả dụng."
            ) from None
        except AdvisorError:
            raise
        except Exception as exc:
            logger.warning(
                "New RAG search failed (error_type=%s).",
                type(exc).__name__,
            )
            raise AdvisorRetrievalUnavailableError(
                "Dữ liệu tra cứu đang tạm thời không khả dụng."
            ) from None

    def translate_query(self, query: str) -> str | None:
        delegate = self.delegate
        return delegate.translate_query(query) if delegate is not None else None

    def warm_up(self) -> None:
        """Load the E5 model and open the new Chroma collection before traffic."""
        self.search("khởi động hệ thống tư vấn dinh dưỡng")


class ChatApplicationService:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.generator = LazyAnswerGenerator(settings)
        self.advisor: Advisor | None = None
        self.retrieval: LazyRetrievalService | None = None
        self._initialization_lock = Lock()

    def warm_up(self) -> None:
        """Build services and load local models so the first request is fast."""
        from app.rag.runtime_lock import RAG_NATIVE_LOCK

        with RAG_NATIVE_LOCK:
            self._warm_up_locked()

    def _warm_up_locked(self) -> None:
        self._get_advisor()
        try:
            self.generator.warm_up()
        except Exception as exc:
            # Ollama may be offline; retrieval must still warm up.
            logger.warning(
                "Generation warm-up skipped (error_type=%s).", type(exc).__name__
            )
        if self.retrieval is not None:
            self.retrieval.warm_up()

    def answer(
        self,
        message: str,
        *,
        history: tuple[object, ...] = (),
        model_id: str | None = None,
        source_document_id: str | None = None,
    ) -> ChatResponse:
        started = time.perf_counter()
        if model_id is None:
            selected_model = select_auto_model(self.settings, message)
        else:
            selected_model = resolve_chat_model(self.settings, model_id)
        self.generator.reset_call_state(selected_model)
        try:
            advisor = self._get_advisor()
            if source_document_id is None:
                result = advisor.answer(
                    message,
                    history=history,
                    include_debug=False,
                )
            else:
                result = advisor.answer(
                    message,
                    history=history,
                    include_debug=False,
                    source_document_id=source_document_id,
                )
        except AdvisorError:
            raise
        except Exception as exc:
            logger.error("Chat processing failed (error_type=%s).", type(exc).__name__)
            raise AdvisorError("Xử lý yêu cầu thất bại.") from None
        response_provider = self.generator.provider
        response_model = self.generator.model
        if model_id is not None and result.answer in REFUSAL_MESSAGES:
            selected_provider, _, selected_name = selected_model.id.partition(":")
            response_provider = response_provider or selected_provider
            response_model = response_model or selected_name
        return ChatResponse(
            answer=result.answer,
            route=result.route,
            sources=result.sources,
            provider=response_provider,
            model=response_model,
            generation_called=self.generator.called,
            response_time_ms=round((time.perf_counter() - started) * 1000, 3),
            policy_group=result.policy_group,
            risk_level=result.risk_level,
            disclaimer=result.disclaimer,
            tool_used=result.tool_used,
        )

    def _get_advisor(self) -> Advisor:
        if self.advisor is None:
            with self._initialization_lock:
                if self.advisor is None:
                    self.advisor = self._build_advisor()
        advisor = self.advisor
        if advisor is None:
            raise AdvisorError("Xử lý yêu cầu thất bại.")
        return advisor

    def _build_advisor(self) -> HealthAdvisorService:
        policy_enforcer = None
        policy_path = self.settings.advice_policy_path
        if policy_path.is_file():
            try:
                policy = load_policy(policy_path)
                policy_enforcer = PolicyEnforcer(
                    policy,
                    router=IntentRouter(policy),
                )
            except Exception as exc:
                logger.error(
                    "Advice policy initialization failed (error_type=%s).",
                    type(exc).__name__,
                )
                raise AdvisorError("Cấu hình tư vấn hiện không khả dụng.") from None
        else:
            logger.error("Advice policy file is missing.")
            raise AdvisorError("Cấu hình tư vấn hiện không khả dụng.")

        retrieval = LazyRetrievalService(self.settings)
        self.retrieval = retrieval
        return HealthAdvisorService(
            structured_query_service=None,
            retrieval_service=retrieval,
            answer_generator=self.generator,
            policy_enforcer=policy_enforcer,
            max_context_tokens=self.settings.max_context_tokens,
        )


def _settings_for_model(settings: Settings, model_id: str) -> Settings:
    provider, model = model_id.split(":", 1)
    if provider == "gemini":
        return settings.model_copy(
            update={"llm_provider": "gemini", "gemini_model": model}
        )
    return settings.model_copy(update={"llm_provider": "ollama", "llm_model": model})
