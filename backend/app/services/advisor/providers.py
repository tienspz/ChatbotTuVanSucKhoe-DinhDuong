"""Small configuration-selected generation factory; no automatic failover."""

from app.core.config import Settings
from app.services.advisor.generation import AnswerGenerator, LangChainOllamaAnswerGenerator


def build_answer_generator(settings: Settings) -> AnswerGenerator:
    if settings.llm_provider == "ollama":
        return LangChainOllamaAnswerGenerator.from_settings(settings)
    if settings.llm_provider == "gemini":
        from app.services.advisor.gemini import LangChainGeminiAnswerGenerator

        return LangChainGeminiAnswerGenerator.from_settings(settings)
    raise ValueError("Unsupported generation provider")
