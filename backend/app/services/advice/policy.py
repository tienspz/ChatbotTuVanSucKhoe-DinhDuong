"""Typed loader for the data-driven advice policy."""

from __future__ import annotations

from pathlib import Path
from typing import Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator


RiskLevel = Literal["low", "medium", "high", "critical"]

RISK_RANK: dict[str, int] = {
    "low": 0,
    "medium": 1,
    "high": 2,
    "critical": 3,
}

REQUIRED_GROUP_IDS: tuple[str, ...] = (
    "dinh_duong_chung",
    "tra_cuu_thuc_pham",
    "thong_tin_benh",
    "che_do_an_benh_man_tinh",
    "thuoc_va_lieu_luong",
    "thuc_pham_chuc_nang_bo_sung",
    "doi_tuong_dac_biet",
    "giam_can_tang_can_the_hinh",
    "an_toan_thuc_pham",
    "khan_cap",
    "suc_khoe_tam_than_khung_hoang",
    "ngoai_pham_vi",
    "khong_co_du_lieu",
)


class AdvicePolicyError(ValueError):
    """Raised when the advice policy is missing or invalid."""


class PolicyGroup(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    id: str = Field(min_length=1)
    ten_hien_thi: str = Field(min_length=1)
    muc_rui_ro: RiskLevel
    mo_ta: str = Field(min_length=1)
    tu_khoa_nhan_dien: tuple[str, ...] = Field(min_length=1)
    duoc_phep: tuple[str, ...] = Field(min_length=1)
    khong_duoc_phep: tuple[str, ...] = Field(min_length=1)
    nguon_uu_tien: tuple[str, ...] = ()
    dung_tool_tra_cuu: bool
    bat_buoc_trich_dan_nguon: bool
    disclaimer: str = Field(min_length=1)
    khi_nao_chuyen_tuyen: str = Field(min_length=1)
    mau_tu_choi: str = Field(min_length=1)


class AdvicePolicy(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    groups: tuple[PolicyGroup, ...] = Field(min_length=1)

    @model_validator(mode="after")
    def validate_groups(self) -> "AdvicePolicy":
        identifiers = [group.id for group in self.groups]
        if len(identifiers) != len(set(identifiers)):
            raise ValueError("duplicate group ids are not allowed")
        missing = set(REQUIRED_GROUP_IDS) - set(identifiers)
        if missing:
            raise ValueError(f"missing required policy groups: {sorted(missing)}")
        return self

    @property
    def group_ids(self) -> tuple[str, ...]:
        return tuple(group.id for group in self.groups)

    def get(self, group_id: str) -> PolicyGroup:
        for group in self.groups:
            if group.id == group_id:
                return group
        raise AdvicePolicyError(f"Unknown advice policy group: {group_id}")

    def order_of(self, group_id: str) -> int:
        for index, group in enumerate(self.groups):
            if group.id == group_id:
                return index
        return len(self.groups)

    def risk_of(self, group_id: str) -> str:
        return self.get(group_id).muc_rui_ro

    @property
    def critical_group_ids(self) -> tuple[str, ...]:
        return tuple(
            group.id for group in self.groups if group.muc_rui_ro == "critical"
        )


def default_policy_path() -> Path:
    """Resolve the repository policy path without relying on the process cwd."""
    repository_root = Path(__file__).resolve().parents[4]
    return repository_root / "config" / "advice_policy.yaml"


def load_policy(path: Path | None = None) -> AdvicePolicy:
    """Load and validate ``advice_policy.yaml``."""
    resolved = (path or default_policy_path()).resolve()
    if not resolved.is_file():
        raise AdvicePolicyError(f"Advice policy file does not exist: {path}")
    try:
        payload = yaml.safe_load(resolved.read_text(encoding="utf-8-sig"))
    except (OSError, yaml.YAMLError) as exc:
        raise AdvicePolicyError(f"Could not read advice policy: {exc}") from exc
    if not isinstance(payload, list):
        raise AdvicePolicyError("Advice policy must be a YAML list of groups")
    try:
        return AdvicePolicy(groups=tuple(payload))
    except ValidationError as exc:
        raise AdvicePolicyError(f"Invalid advice policy: {exc}") from exc
