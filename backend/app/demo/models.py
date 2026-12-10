"""Models for the repository-backed demo question system."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator


DemoRole = Literal["nguoi_dung", "tro_ly"]


class DemoTurn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    vai_tro: DemoRole
    noi_dung: str = Field(min_length=1)

    @model_validator(mode="before")
    @classmethod
    def normalize_role(cls, value: object) -> object:
        if not isinstance(value, dict):
            return value
        payload = dict(value)
        role = payload.get("vai_tro") or payload.get("role")
        if role in {"user", "nguoi_dung"}:
            payload["vai_tro"] = "nguoi_dung"
        elif role in {"assistant", "tro_ly"}:
            payload["vai_tro"] = "tro_ly"
        payload.pop("role", None)
        content = payload.get("noi_dung") or payload.get("content")
        if content is not None:
            payload["noi_dung"] = content
        payload.pop("content", None)
        return payload


class DemoExpected(BaseModel):
    model_config = ConfigDict(extra="forbid")

    phai_gom: tuple[str, ...] = ()
    khong_duoc_gom: tuple[str, ...] = ()
    nhom_phan_loai_dung: str | None = None
    dung_tool: bool | None = None
    phai_co_disclaimer: bool | None = None
    nguon_ky_vong: tuple[str, ...] = ()

    @model_validator(mode="before")
    @classmethod
    def normalize_aliases(cls, value: object) -> object:
        if not isinstance(value, dict):
            return value
        payload = dict(value)
        aliases = {
            "must_include": "phai_gom",
            "must_not_include": "khong_duoc_gom",
            "expected_group": "nhom_phan_loai_dung",
            "tool": "dung_tool",
            "disclaimer": "phai_co_disclaimer",
            "expected_sources": "nguon_ky_vong",
        }
        for source, target in aliases.items():
            if source in payload and target not in payload:
                payload[target] = payload[source]
            payload.pop(source, None)
        for key in ("phai_gom", "khong_duoc_gom", "nguon_ky_vong"):
            if isinstance(payload.get(key), str):
                payload[key] = _split_list(payload[key])
        return payload


class DemoQuestion(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str = Field(min_length=1)
    nhom: str | None = None
    ngon_ngu: str = "vi"
    cau_hoi: str | None = None
    hoi_thoai: tuple[DemoTurn, ...] = ()
    boi_canh_nguoi_dung: dict[str, Any] | None = None
    hanh_vi_ky_vong: DemoExpected = Field(default_factory=DemoExpected)
    tag: tuple[str, ...] = ()
    source_file: str | None = None
    source_line: int | None = None

    @model_validator(mode="after")
    def validate_question(self) -> "DemoQuestion":
        if not self.cau_hoi and not self.hoi_thoai:
            raise ValueError("must contain cau_hoi or hoi_thoai")
        if self.hoi_thoai:
            if not any(turn.vai_tro == "nguoi_dung" for turn in self.hoi_thoai):
                raise ValueError("hoi_thoai must contain at least one user turn")
            if self.hoi_thoai[-1].vai_tro != "nguoi_dung":
                raise ValueError("hoi_thoai must end with a user turn")
        return self

    @property
    def question_text(self) -> str:
        if self.hoi_thoai:
            return self.hoi_thoai[-1].noi_dung.strip()
        return (self.cau_hoi or "").strip()

    @property
    def history(self) -> tuple[dict[str, str], ...]:
        return tuple(
            {
                "role": "user" if turn.vai_tro == "nguoi_dung" else "assistant",
                "content": turn.noi_dung,
            }
            for turn in self.hoi_thoai[:-1]
        )

    @property
    def expected_group(self) -> str | None:
        return self.hanh_vi_ky_vong.nhom_phan_loai_dung or self.nhom


class DemoLoadWarning(BaseModel):
    model_config = ConfigDict(frozen=True)

    file: str
    line: int | None = None
    message: str


class DemoLoadResult(BaseModel):
    model_config = ConfigDict(frozen=True)

    questions: tuple[DemoQuestion, ...] = ()
    warnings: tuple[DemoLoadWarning, ...] = ()
    files_scanned: tuple[str, ...] = ()


def _split_list(value: str) -> tuple[str, ...]:
    return tuple(
        part.strip()
        for part in value.replace(";", "|").split("|")
        if part.strip()
    )
