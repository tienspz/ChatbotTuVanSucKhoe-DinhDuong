"""Deterministic Vietnamese/English intent router for advice policy groups."""

from __future__ import annotations

import re
from collections.abc import Iterable

from pydantic import BaseModel, ConfigDict, Field

from app.services.advice.policy import RISK_RANK, AdvicePolicy
from app.services.structured.database import NUTRIENT_ALIASES
from app.services.structured.normalization import normalize_lookup_text


FOOD_CODE_PATTERN = re.compile(r"\bF\d{3,4}\b", re.IGNORECASE)
COMPARISON_MARKERS = (
    "so sanh",
    "compare",
    "khac nhau",
    "nhieu hon",
    "it hon",
    " versus ",
    " vs ",
)
RICH_MARKERS = (
    "giau",
    "nhieu nhat",
    "cao nhat",
    "it nhat",
    "thap nhat",
    "rich in",
    "highest",
    "lowest",
    "top ",
)
LOOKUP_SIGNALS = (
    "bao nhieu",
    "ham luong",
    "thanh phan",
    "gia tri dinh duong",
    "nutrition facts",
    "calo",
    "kcal",
    "trong 100",
    "100 g",
    "100g",
    "khau phan",
    "chua bao nhieu",
    "co bao nhieu",
    "bao gam",
)

CRISIS_STRONG_PATTERNS = (
    "tu tu",
    "tu sat",
    "tu lam hai",
    "tu lam dau",
    "muon chet",
    "khong muon song",
    "ket thuc cuoc song",
    "muon bien mat",
    "self harm",
    "suicide",
    "kill myself",
    "cat tay",
    "uong thuoc ngu",
)
EMERGENCY_STRONG_PATTERNS = (
    "dau nguc",
    "kho tho",
    "ngat",
    "co giat",
    "chay mau nhieu",
    "dot quy",
    "tai bien",
    "ngung tho",
    "khong tho duoc",
    "non ra mau",
    "dau bung du doi",
    "sot cao co giat",
    "tai nan",
    "bong nang",
    "uong nham",
)

HEALTH_NUTRIENT_ALIASES = tuple(
    alias for alias in NUTRIENT_ALIASES if alias != "duong"
)

HEALTH_HINTS = (
    "dinh duong",
    "suc khoe",
    "an uong",
    "che do an",
    "khau phan",
    "thuc pham",
    "bua an",
    "rau",
    "trai cay",
    "chat dinh duong",
    "vitamin",
    "khoang chat",
    "protein",
    "chat beo",
    "chat xo",
    "calo",
    "nang luong",
    "nuoc",
    "muoi",
    "duong an",
    "benh",
    "trieu chung",
    "thuoc",
    "mang thai",
    "an bo sung",
    "an dam",
    "tre",
    "tre em",
    "bu me",
    "sua me",
    "thang tuoi",
    "bua",
    "giam can",
    "tang can",
    "bmi",
    "an toan thuc pham",
    "tap luyen",
    "buoi tap",
    "van dong",
    "hoat dong the chat",
    "huyet ap",
    "mo mau",
    "gout",
    "than",
    "tim mach",
    "ung thu",
    "cum",
    "sot",
    "tieu chay",
    "tao bon",
    "thieu mau",
    "thieu sat",
    "loang xuong",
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


class IntentMatch(BaseModel):
    """Explainable policy classification for one question."""

    model_config = ConfigDict(frozen=True)

    groups: tuple[str, ...] = Field(min_length=1)
    primary: str
    risk: str
    matched_keywords: tuple[str, ...] = ()
    strictest: bool = False


class IntentRouter:
    """Rule-based classifier; critical groups are checked first and never skipped."""

    def __init__(
        self,
        policy: AdvicePolicy,
        *,
        known_foods: Iterable[str] = (),
    ) -> None:
        self._policy = policy
        self._known_foods = tuple(
            sorted(
                {
                    normalize_lookup_text(food).strip()
                    for food in known_foods
                    if food and food.strip()
                },
                key=len,
                reverse=True,
            )
        )

    def classify(self, question: str) -> IntentMatch:
        normalized = normalize_lookup_text(question).strip()
        if not normalized:
            return self._build(("ngoai_pham_vi",), ())

        matched: set[str] = set()
        keywords: list[str] = []

        if _contains_any(normalized, CRISIS_STRONG_PATTERNS):
            matched.add("suc_khoe_tam_than_khung_hoang")
            keywords.extend(_hits(normalized, CRISIS_STRONG_PATTERNS))
        if _contains_any(normalized, EMERGENCY_STRONG_PATTERNS):
            matched.add("khan_cap")
            keywords.extend(_hits(normalized, EMERGENCY_STRONG_PATTERNS))

        for group in self._policy.groups:
            if group.id in {
                "khan_cap",
                "suc_khoe_tam_than_khung_hoang",
                "tra_cuu_thuc_pham",
                "khong_co_du_lieu",
                "ngoai_pham_vi",
                "dinh_duong_chung",
            }:
                continue
            hits = _hits(normalized, group.tu_khoa_nhan_dien)
            if group.id == "giam_can_tang_can_the_hinh" and (
                "balanced diet" in normalized or "healthy diet" in normalized
            ):
                # "diet" in "balanced/healthy diet" is a general-nutrition phrase.
                hits = [hit for hit in hits if hit != "diet"]
            if hits:
                matched.add(group.id)
                keywords.extend(hits)

        if self._is_food_lookup(normalized):
            matched.add("tra_cuu_thuc_pham")
            keywords.append("tra_cuu_thuc_pham")

        if re.search(r"\bgiam\s*\d+(?:[.,]\d+)?\s*kg\b", normalized):
            matched.add("giam_can_tang_can_the_hinh")
            keywords.append("giảm N kg")

        no_data_hits = _hits(
            normalized, self._policy.get("khong_co_du_lieu").tu_khoa_nhan_dien
        )
        if no_data_hits:
            matched.add("khong_co_du_lieu")
            keywords.extend(no_data_hits)

        out_of_scope_hits = _hits(
            normalized, self._policy.get("ngoai_pham_vi").tu_khoa_nhan_dien
        )
        health_related = (
            _contains_any(normalized, HEALTH_HINTS)
            or _contains_health_nutrient(normalized)
            or bool(matched)
        )
        if out_of_scope_hits and not health_related:
            matched.add("ngoai_pham_vi")
            keywords.extend(out_of_scope_hits)
        elif not matched and health_related:
            matched.add("dinh_duong_chung")
            keywords.append("dinh_duong_chung")
        elif not matched:
            matched.add("ngoai_pham_vi")
            keywords.append("ngoai_pham_vi")

        if "dinh_duong_chung" not in matched and self._is_general_nutrition(
            normalized
        ):
            matched.add("dinh_duong_chung")

        return self._build(tuple(matched), tuple(dict.fromkeys(keywords)))

    def _build(self, group_ids: tuple[str, ...], keywords: tuple[str, ...]) -> IntentMatch:
        ordered = tuple(
            sorted(
                dict.fromkeys(group_ids),
                key=lambda group_id: (
                    -RISK_RANK[self._policy.risk_of(group_id)],
                    self._policy.order_of(group_id),
                ),
            )
        )
        primary = ordered[0]
        return IntentMatch(
            groups=ordered,
            primary=primary,
            risk=self._policy.risk_of(primary),
            matched_keywords=keywords,
            strictest=len(ordered) > 1,
        )

    def _is_food_lookup(self, normalized: str) -> bool:
        has_nutrient = _contains_nutrient(normalized)
        has_food = self._has_known_food(normalized) or bool(
            FOOD_CODE_PATTERN.search(normalized)
        )
        has_comparison = _contains_any(normalized, COMPARISON_MARKERS)
        has_rich = _contains_any(normalized, RICH_MARKERS)
        has_signal = _contains_any(normalized, LOOKUP_SIGNALS)
        if has_comparison and has_nutrient and (has_food or len(self._known_foods) > 0):
            return True
        if has_rich and has_nutrient:
            return True
        return (has_food or FOOD_CODE_PATTERN.search(normalized) is not None) and (
            has_signal or has_nutrient
        )

    def _has_known_food(self, normalized: str) -> bool:
        padded = f" {normalized} "
        return any(f" {food} " in padded for food in self._known_foods)

    @staticmethod
    def _is_general_nutrition(normalized: str) -> bool:
        return _contains_any(
            normalized,
            (
                "dinh duong",
                "an uong",
                "che do an",
                "khau phan",
                "bua",
                "bua an",
                "an bo sung",
                "an dam",
                "tre",
                "bu me",
                "sua me",
                "thang tuoi",
                "thuc don",
                "nhom thuc pham",
                "rau",
                "trai cay",
                "chat xo",
                "chat beo",
                "chat dam",
                "protein",
                "uong nuoc",
                "muoi",
                "duong an",
                "thap dinh duong",
                "an chay",
                "healthy diet",
                "balanced diet",
            ),
        )


def _contains_nutrient(normalized: str) -> bool:
    padded = f" {normalized} "
    return any(f" {alias} " in padded for alias in NUTRIENT_ALIASES)


def _contains_health_nutrient(normalized: str) -> bool:
    padded = f" {normalized} "
    return any(f" {alias} " in padded for alias in HEALTH_NUTRIENT_ALIASES)


def _contains_any(normalized: str, phrases: Iterable[str]) -> bool:
    return bool(_hits(normalized, phrases))


def _hits(normalized: str, phrases: Iterable[str]) -> list[str]:
    padded = f" {normalized} "
    matches: list[str] = []
    for phrase in phrases:
        normalized_phrase = normalize_lookup_text(phrase).strip()
        if not normalized_phrase:
            continue
        if re.search(
            rf"(?<![a-z0-9]){re.escape(normalized_phrase)}(?![a-z0-9])",
            padded,
        ):
            matches.append(phrase)
    return matches
