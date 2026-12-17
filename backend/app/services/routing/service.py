import re
from collections.abc import Iterable

from app.services.routing.models import QueryRoute, RoutingResult
from app.services.structured.normalization import normalize_lookup_text


FOOD_CODE_PATTERN = re.compile(r"\bF\d{3,4}\b", re.IGNORECASE)
BMI_PATTERN = re.compile(
    r"\bbmi\b|chi so khoi co the|chi so bmi|phan loai bmi",
    re.IGNORECASE,
)
BMI_VALUE_PATTERN = re.compile(r"\bbmi\s+\d", re.IGNORECASE)
WEIGHT_PATTERN = re.compile(
    r"(\d{2,3}(?:[.,]\d+)?)\s*(?:kg|kilogram|can nang)",
    re.IGNORECASE,
)
HEIGHT_CM_PATTERN = re.compile(r"(\d{2,3}(?:[.,]\d+)?)\s*cm", re.IGNORECASE)
HEIGHT_M_PATTERN = re.compile(r"\b(\d[.,]\d{1,2})\s*m\b", re.IGNORECASE)

# Conceptual phrases (normalized form) that indicate a question *about* BMI
# rather than a request to compute or classify a BMI value.
BMI_CONCEPTUAL_PHRASES = (
    "cong thuc",
    "cach tinh",
    "tinh nhu the nao",
    "phan anh",
    "chinh xac",
    "han che",
    "nhuoc diem",
    "y nghia",
    "la gi",
    "khac nhau",
    "so sanh",
)

HEALTH_TOPIC_PHRASES = (
    "dinh duong",
    "khau phan",
    "chat dam",
    "protein",
    "chat beo",
    "lipid",
    "carbohydrate",
    "chat xo",
    "vitamin",
    "khoang chat",
    "nuoc uong",
    "nuoc",
    "muoi",
    "natri",
    "duong an",
    "duong tu do",
    "duong ngot",
    "tieu thu duong",
    "bao nhieu duong",
    "giam duong",
    "an toan thuc pham",
    "bao quan",
    "ngoc doc",
    "hoat dong the chat",
    "tap luyen",
    "buoi tap",
    "van dong",
    "benh man tinh",
    "tieu duong",
    "huyet ap",
    "tim mach",
    "thua can",
    "beo phi",
    "suy dinh duong",
    "mang thai",
    "tre",
    "tre em",
    "bu me",
    "sua me",
    "thang tuoi",
    "an bo sung",
    "an dam",
    "nguoi cao tuoi",
    "an chay",
    "di ung",
    "calo",
    "nang luong",
    "thuc pham",
    "thuc don",
    "bua",
    "bua an",
    "an sang",
    "an trua",
    "an toi",
    "trai cay",
    "rau cu",
    "sua",
    "thit",
    "ca",
    "trung",
    "gao",
    "ngu coc",
    "di bo",
    "nhiet do",
    "nau chin",
    "nau an",
    "the duc",
    "gout",
    "gut",
    "than",
    "thai nhi",
    "mien dich",
    "axit folic",
    "folate",
    "kem",
    "canxi",
    "iot",
    "cholesterol",
    "duong huyet",
)


class DeterministicQueryRouter:
    """Route Vietnamese nutrition and health queries using explicit rules."""

    def __init__(self, *, food_names: Iterable[str] = ()) -> None:
        self._normalized_food_names = tuple(
            sorted(
                {
                    normalize_lookup_text(food_name)
                    for food_name in food_names
                    if food_name.strip()
                },
                key=len,
                reverse=True,
            )
        )

    def route(self, query: str) -> RoutingResult:
        normalized_query = normalize_lookup_text(query)
        if not normalized_query:
            return self._result(
                QueryRoute.UNKNOWN,
                "blank_query",
                normalized_query,
            )
        if self._is_bmi_query(query, normalized_query):
            return self._result(
                QueryRoute.STRUCTURED_BMI,
                "bmi_measurement_or_classification_rule",
                normalized_query,
            )
        if FOOD_CODE_PATTERN.search(query) or self._contains_known_food(
            normalized_query
        ):
            return self._result(
                QueryRoute.STRUCTURED_NUTRITION,
                "known_food_code_or_name_rule",
                normalized_query,
            )
        if self._is_health_topic(normalized_query):
            return self._result(
                QueryRoute.RAG_HEALTH,
                "nutrition_or_health_topic_rule",
                normalized_query,
            )
        return self._result(QueryRoute.UNKNOWN, "no_supported_rule", normalized_query)

    @staticmethod
    def _is_bmi_query(query: str, normalized_query: str) -> bool:
        has_weight = bool(WEIGHT_PATTERN.search(query))
        has_height = bool(
            HEIGHT_CM_PATTERN.search(query) or HEIGHT_M_PATTERN.search(query)
        )
        # Weight + height together → always a BMI computation request.
        if has_weight and has_height:
            return True

        if BMI_PATTERN.search(normalized_query):
            # Direct BMI numeric value (e.g. "BMI 22.5") → structured lookup.
            if BMI_VALUE_PATTERN.search(normalized_query):
                return True

            # "phan loai bmi" → structured table lookup.
            if "phan loai bmi" in normalized_query:
                return True

            # Conceptual questions *about* BMI → route to RAG_HEALTH instead.
            padded_query = f" {normalized_query} "
            if any(
                f" {phrase} " in padded_query
                for phrase in BMI_CONCEPTUAL_PHRASES
            ):
                return False

            # Default: "bmi" keyword without conceptual indicator → structured.
            return True

        return False

    @staticmethod
    def _is_health_topic(normalized_query: str) -> bool:
        padded_query = f" {normalized_query} "
        return any(
            f" {phrase} " in padded_query for phrase in HEALTH_TOPIC_PHRASES
        )

    def _contains_known_food(self, normalized_query: str) -> bool:
        padded_query = f" {normalized_query} "
        return any(
            f" {food_name} " in padded_query
            for food_name in self._normalized_food_names
        )

    @staticmethod
    def _result(
        route: QueryRoute,
        reason: str,
        normalized_query: str,
    ) -> RoutingResult:
        return RoutingResult(
            route=route,
            reason=reason,
            normalized_query=normalized_query,
        )


CONTEXTUAL_PRONOUNS = (
    "thuc pham nay",
    "thuc pham do",
    "mon nay",
    "mon do",
    "no co bao nhieu",
    "no thuoc nhom nao",
)
NUTRITION_INTENTS = (
    "bao nhieu kcal",
    "bao nhieu calo",
    "bao nhieu dam",
    "bao nhieu duong",
    "bao nhieu natri",
    "thuoc nhom nao",
)


def has_contextual_food_reference(query: str) -> bool:
    """Return True when the question points back to an earlier food."""
    normalized = normalize_lookup_text(query)
    return any(pronoun in normalized for pronoun in CONTEXTUAL_PRONOUNS)


def resolve_contextual_query(
    query: str,
    history: Iterable[object] = (),
    *,
    known_foods: Iterable[str] = (),
) -> str:
    """Resolve a follow-up question from the nearest food mention in history."""
    history_list = list(history)
    if not history_list:
        return query

    normalized = normalize_lookup_text(query)
    has_pronoun = has_contextual_food_reference(query)
    needs_subject = has_pronoun or (
        any(intent in normalized for intent in NUTRITION_INTENTS)
        and not any(normalize_lookup_text(food) in normalized for food in known_foods)
        and not FOOD_CODE_PATTERN.search(query)
    )

    if not needs_subject:
        return query

    sorted_foods = sorted(
        [food for food in known_foods if food.strip()],
        key=len,
        reverse=True,
    )
    for item in reversed(history_list):
        content = getattr(item, "content", None) or (
            item.get("content") if isinstance(item, dict) else ""
        )
        if not content:
            continue
        code_match = FOOD_CODE_PATTERN.search(content)
        if code_match:
            return f"{code_match.group(0)} {query}"

        normalized_content = normalize_lookup_text(content)
        for food in sorted_foods:
            if normalize_lookup_text(food) in normalized_content:
                return f"{food} {query}"

    return query
