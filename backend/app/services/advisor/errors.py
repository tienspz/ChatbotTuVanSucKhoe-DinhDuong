class AdvisorError(RuntimeError):
    """Base error for the service-level advising pipeline."""


class AdvisorProviderUnavailableError(AdvisorError):
    """Raised when the configured local LLM cannot be reached or used."""


class AdvisorAuthenticationError(AdvisorProviderUnavailableError):
    """Provider credentials are missing, invalid, or lack permission."""


class AdvisorRateLimitError(AdvisorProviderUnavailableError):
    """Provider-controlled rate or quota limit was reached."""


class AdvisorModelUnavailableError(AdvisorProviderUnavailableError):
    """The explicitly configured model cannot be used; never substitute it."""


class AdvisorInvalidRequestError(AdvisorProviderUnavailableError):
    """Provider rejected a request; raw response details stay private."""


class AdvisorTimeoutError(AdvisorError):
    """Raised when local answer generation exceeds its configured timeout."""


class MalformedAdvisorResponseError(AdvisorError):
    """Raised when the LLM response is empty or exposes reasoning markers."""

    failure_code = "other_generation_failure"


class EmptyFinalContentError(MalformedAdvisorResponseError):
    """Raised when Ollama completes without final answer content."""

    failure_code = "empty_final_content"


class SelfVerificationFailedError(MalformedAdvisorResponseError):
    """Raised when the draft answer stays unsupported after one repair."""

    failure_code = "self_verification_failed"


class BlockedAdvisorResponseError(MalformedAdvisorResponseError):
    """Provider safety blocking produced no usable final answer."""

    failure_code = "blocked_response"


class ResponseCleanlinessError(MalformedAdvisorResponseError):
    """Raised when final content exposes internal or fabricated source text."""

    failure_code = "response_cleanliness_rejection"


class CitationValidationError(MalformedAdvisorResponseError):
    """Raised when a RAG answer has missing or invalid evidence markers."""

    failure_code = "citation_validation_rejection"


class ConcreteValueValidationError(MalformedAdvisorResponseError):
    """Raised when a concrete answer value is absent from supplied evidence."""

    failure_code = "concrete_value_validation_rejection"


class AdvisorRetrievalUnavailableError(AdvisorError):
    """Raised when embeddings or local vector storage cannot serve retrieval."""


class AdvisorTranslationUnavailableError(AdvisorError):
    """Raised when evaluation cannot complete its required query translation."""

    failure_code = "query_translation_failed"
