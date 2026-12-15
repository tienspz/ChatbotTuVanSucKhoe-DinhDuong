"""Small, deterministic Vietnamese nutrition query expansion for multilingual corpora."""

from functools import lru_cache

from app.services.structured.normalization import normalize_lookup_text

# Trans-fat questions must not inherit the general "total fat" recommendation
# branch, and the WHO salt-limit sentence only applies to quantity/limit
# questions, not to questions about sodium's effects or protein/natri targets.
_TRANS_FAT_MARKERS = ("chuyen hoa", "trans")
_SODIUM_LIMIT_CUES = (
    "toi da",
    "gioi han",
    "bao nhieu",
    "muc nao",
    "ham luong",
    "luong muoi",
    "luong natri",
    "giam natri",
    "giam muoi",
    "an it muoi",
    "it muoi",
    "han che muoi",
    "han che natri",
)
RARE_PHRASE_MAX_DF = 12
RARE_PHRASE_ANCHOR_DF = 3
RARE_PHRASE_MIN_CHARS = 5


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
        (
            "an it muoi",
            "giam muoi",
            "giam natri",
            "han che muoi",
            "han che natri",
            "it muoi hon",
            "bot muoi",
            "reduce salt",
            "lower sodium",
            "sodium reduction",
            "salt reduction",
        ),
        ("sodium salt intake reduce salt healthy diet",),
    ),
    (
        (
            "chat beo chuyen hoa",
            "chuyen hoa cong nghiep",
            "trans fat",
            "trans-fat",
            "trans fatty",
        ),
        (
            "eliminating industrially produced trans fat",
            "industrially produced trans fat healthy diet",
        ),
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


def _rule_matches(normalized: str, triggers: tuple[str, ...]) -> bool:
    if not any(f" {trigger} " in normalized for trigger in triggers):
        return False
    if "chat beo" in triggers and any(
        f" {marker} " in normalized for marker in _TRANS_FAT_MARKERS
    ):
        return False
    return True


def _sodium_limit_query(normalized: str) -> bool:
    return any(f" {cue} " in normalized for cue in _SODIUM_LIMIT_CUES)


@lru_cache(maxsize=256)
def _rare_query_phrases(query: str) -> tuple[str, ...]:
    """Exact phrases made only of rare query terms (for example a food name).

    Generic BM25 ranking can be dominated by the document title in a long
    question, hiding a small table row that matches the distinctive food term.
    """
    try:
        from app.rag.bm25_index import get_bm25_index, phrase_key, tokenize

        index = get_bm25_index()
        if len(index) == 0:
            return ()
        tokens = tokenize(query)
        if not tokens:
            return ()
        frequencies = {
            token: index.document_frequency(token) for token in set(tokens)
        }
        phrases: list[str] = []
        seen: set[str] = set()
        for width in (2, 3):
            for start in range(len(tokens) - width + 1):
                gram = tokens[start : start + width]
                if any(len(token) < 2 or not token.isalpha() for token in gram):
                    continue
                if any(frequencies[token] > RARE_PHRASE_MAX_DF for token in gram):
                    continue
                if min(frequencies[token] for token in gram) > RARE_PHRASE_ANCHOR_DF:
                    continue
                phrase = " ".join(gram)
                key = phrase_key(phrase)
                if len(key) < RARE_PHRASE_MIN_CHARS or key in seen:
                    continue
                matches = index.phrase_search(phrase, k=6)
                if not matches or len(matches) > 5:
                    continue
                seen.add(key)
                phrases.append(phrase)
                if len(phrases) >= 2:
                    return tuple(phrases)
        return tuple(phrases)
    except Exception:
        return ()


def exact_match_phrases(query: str) -> tuple[str, ...]:
    """Return canonical phrases that the query explicitly mentions."""
    normalized = f" {normalize_lookup_text(query)} "
    phrases = [
        phrase
        for triggers, phrase in EXACT_PHRASE_RULES
        if _rule_matches(normalized, triggers)
        and not (
            "keep salt intake" in phrase.casefold()
            and not _sodium_limit_query(normalized)
        )
    ]
    phrases.extend(_rare_query_phrases(query))
    return tuple(dict.fromkeys(phrases))


def expand_retrieval_queries(query: str) -> tuple[str, ...]:
    """Return the user query plus relevant, bounded English concept searches."""
    normalized = f" {normalize_lookup_text(query)} "
    expanded = [query.strip()]
    for triggers, alternatives in EXPANSION_RULES:
        if not _rule_matches(normalized, triggers):
            continue
        for alternative in alternatives:
            if (
                "keep salt intake" in alternative.casefold()
                and not _sodium_limit_query(normalized)
            ):
                continue
            expanded.append(alternative)
    return tuple(dict.fromkeys(item for item in expanded if item))


def retrieval_query_terms(query: str) -> set[str]:
    """Terms representing both the user's phrasing and recognized synonyms."""
    return {
        term
        for expanded_query in expand_retrieval_queries(query)
        for term in normalize_lookup_text(expanded_query).split()
        if len(term) >= 3
    }
