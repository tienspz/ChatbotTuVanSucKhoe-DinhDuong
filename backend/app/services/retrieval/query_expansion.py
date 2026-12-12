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
        # WHO population-level recommendations. The exact English wording is
        # deliberate: the source PDFs use these phrases, so the lexical branch
        # can match them even when the user's question is Vietnamese.
        ("muoi", "salt", "natri", "sodium"),
        ("Keep salt intake to less than 5 g/day.",),
    ),
    (
        ("duong tu do", "free sugar", "free sugars", "added sugar", "duong them"),
        (
            "Limit intake of free sugars to less than 10 percent of total energy intake.",
        ),
    ),
    (
        ("rau", "trai cay", "fruit", "fruits", "vegetable", "vegetables"),
        ("Eat at least 400g of fruits and vegetables a day.",),
    ),
    (
        ("chat beo", "total fat", "fat intake"),
        (
            "Keep total fat intake to less than 30% of total energy intake.",
        ),
    ),
    (
        (
            "che do an lanh manh",
            "an uong lanh manh",
            "dinh duong lanh manh",
            "healthy diet",
        ),
        (
            "WHO recommendations for a healthy diet salt free sugars fruits vegetables.",
        ),
    ),
    (
        ("carbohydrate", "carbohydrates", "tinh bot", "chat bot duong"),
        ("45 75 percent of total daily energy from carbohydrates.",),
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


# Canonical source phrases used for a high-precision exact-match branch. They
# are deliberately short enough to survive line breaks and parentheticals in
# the PDFs (e.g. "less than 10 percent (or even less than 5 percent)").
EXACT_PHRASE_RULES: tuple[tuple[tuple[str, ...], str], ...] = (
    (("muoi", "salt", "natri", "sodium"), "Keep salt intake to less than 5 g/day"),
    (
        ("duong tu do", "free sugar", "free sugars", "added sugar", "duong them"),
        "Limit intake of free sugars to less than 10 percent",
    ),
    (
        ("rau", "trai cay", "fruit", "fruits", "vegetable", "vegetables"),
        "Eat at least 400g of fruits and vegetables a day",
    ),
    (("chat beo", "total fat", "fat intake"), "Keep total fat intake to less than 30%"),
    (
        ("che do an lanh manh", "an uong lanh manh", "dinh duong lanh manh", "healthy diet"),
        "WHO recommendations for a healthy diet",
    ),
    (
        ("carbohydrate", "carbohydrates", "tinh bot", "chat bot duong"),
        "45–75% of total daily energy",
    ),
)


def exact_match_phrases(query: str) -> tuple[str, ...]:
    """Return canonical phrases that the query explicitly mentions."""
    normalized = f" {normalize_lookup_text(query)} "
    phrases = [
        phrase
        for triggers, phrase in EXACT_PHRASE_RULES
        if any(f" {trigger} " in normalized for trigger in triggers)
    ]
    return tuple(dict.fromkeys(phrases))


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
