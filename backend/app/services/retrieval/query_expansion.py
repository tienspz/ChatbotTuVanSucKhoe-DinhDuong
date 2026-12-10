"""Small, deterministic Vietnamese nutrition query expansion for multilingual corpora."""

from app.services.structured.normalization import normalize_lookup_text


EXPANSION_RULES: tuple[tuple[tuple[str, ...], tuple[str, ...]], ...] = (
    (
        ("khau phan an can bang", "bua an can bang", "che do an can bang", "nhom thuc pham"),
        (
            "balanced diet food groups vegetables fruits whole grains protein dairy",
            "healthy plate meal proportions vegetables grains lean protein",
        ),
    ),
    (
        ("chat xo", "fiber", "fibre"),
        ("dietary fiber fibre whole grains fruits vegetables legumes digestion",),
    ),
    (
        ("an it muoi", "giam muoi", "natri", "sodium"),
        ("sodium salt intake reduce salt healthy diet",),
    ),
    (
        ("an uong lanh manh", "dinh duong co ban", "thuc pham tot cho suc khoe"),
        ("healthy eating balanced nutrition fruits vegetables whole grains",),
    ),
    (
        (
            "nhiem cheo",
            "lay nhiem cheo",
            "thit song",
            "thuc an chin",
            "cross contamination",
            "raw meat",
            "cooked food",
        ),
        (
            "prevent cross contamination separate raw meat from cooked and ready-to-eat foods",
            "food safety raw meat cooked food separate utensils surfaces",
        ),
    ),
)


def expand_retrieval_queries(query: str) -> tuple[str, ...]:
    """Return the user query plus relevant, bounded English concept searches."""
    normalized = f" {normalize_lookup_text(query)} "
    expanded = [query.strip()]
    for triggers, alternatives in EXPANSION_RULES:
        if any(f" {trigger} " in normalized for trigger in triggers):
            expanded.extend(alternatives)
    return tuple(dict.fromkeys(item for item in expanded if item))


def retrieval_query_terms(query: str) -> set[str]:
    """Terms representing both the user's phrasing and recognized synonyms."""
    return {
        term
        for expanded_query in expand_retrieval_queries(query)
        for term in normalize_lookup_text(expanded_query).split()
        if len(term) >= 3
    }
