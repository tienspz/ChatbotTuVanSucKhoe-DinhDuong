from app.core.config import Settings
from app.services.advisor.providers import build_answer_generator
from app.services.advisor.service import HealthAdvisorService
from app.services.retrieval.service import SimilaritySearchService
from app.services.structured.query_service import StructuredHealthQueryService


def build_advisor_service(
    *,
    settings: Settings,
    structured_query_service: StructuredHealthQueryService,
    retrieval_service: SimilaritySearchService,
) -> HealthAdvisorService:
    """Wire the advisor while leaving data-provider construction at the app boundary."""
    return HealthAdvisorService(
        structured_query_service=structured_query_service,
        retrieval_service=retrieval_service,
        answer_generator=build_answer_generator(settings),
    )
