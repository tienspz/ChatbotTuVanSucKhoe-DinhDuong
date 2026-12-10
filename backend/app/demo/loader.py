"""Recursive multi-format loader for demo questions."""

from __future__ import annotations

import csv
import json
import re
import unicodedata
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path
from typing import Any

import yaml
from pydantic import ValidationError

from app.demo.models import (
    DemoExpected,
    DemoLoadResult,
    DemoLoadWarning,
    DemoQuestion,
)
from app.ingestion.clean import slugify
from app.services.structured.normalization import normalize_lookup_text


SUPPORTED_SUFFIXES = frozenset(
    {".yaml", ".yml", ".json", ".jsonl", ".csv", ".tsv", ".md", ".markdown", ".txt"}
)
_QUESTION_FIELDS = {
    "id",
    "nhom",
    "ngon_ngu",
    "cau_hoi",
    "hoi_thoai",
    "boi_canh_nguoi_dung",
    "hanh_vi_ky_vong",
    "tag",
    "source_file",
    "source_line",
}
_EXPECTED_FIELDS = set(DemoExpected.model_fields)
_ALIASES = {
    "group": "nhom",
    "language": "ngon_ngu",
    "question": "cau_hoi",
    "conversation": "hoi_thoai",
    "context": "boi_canh_nguoi_dung",
    "expected_behavior": "hanh_vi_ky_vong",
    "expected": "hanh_vi_ky_vong",
    "tags": "tag",
}


class DemoQuestionLoader:
    """Read demo questions from one directory or an explicit list of files."""

    def __init__(
        self,
        path: Path | str = Path("demo/questions"),
        *,
        classify: Callable[[str], str | None] | None = None,
    ) -> None:
        self._root = Path(path)
        self._classify = classify

    def load(
        self,
        *,
        files: Sequence[Path | str] | None = None,
        nhom: str | None = None,
        tag: str | None = None,
        muc_rui_ro: str | None = None,
        ngon_ngu: str | None = None,
        risk_by_group: Mapping[str, str] | None = None,
    ) -> DemoLoadResult:
        warnings: list[DemoLoadWarning] = []
        candidates = self._candidate_files(files, warnings)
        questions: list[DemoQuestion] = []
        seen_ids: set[str] = set()

        for path in candidates:
            raws, file_warnings = self._read_file(path, warnings)
            warnings.extend(file_warnings)
            for raw in raws:
                try:
                    question = self._build_question(raw, path)
                except (ValidationError, ValueError, TypeError) as exc:
                    warnings.append(
                        DemoLoadWarning(
                            file=self._display(path),
                            line=raw.get("source_line"),
                            message=f"Bỏ qua câu hỏi không hợp lệ: {exc}",
                        )
                    )
                    continue
                if question.id in seen_ids:
                    warnings.append(
                        DemoLoadWarning(
                            file=self._display(path),
                            line=question.source_line,
                            message=f"Bỏ qua id trùng: {question.id}",
                        )
                    )
                    continue
                seen_ids.add(question.id)
                questions.append(question)

        filtered = [
            question
            for question in questions
            if _matches_filters(
                question,
                nhom=nhom,
                tag=tag,
                muc_rui_ro=muc_rui_ro,
                ngon_ngu=ngon_ngu,
                risk_by_group=risk_by_group,
            )
        ]
        return DemoLoadResult(
            questions=tuple(filtered),
            warnings=tuple(warnings),
            files_scanned=tuple(self._display(path) for path in candidates),
        )

    def reload(self, **kwargs: object) -> DemoLoadResult:
        """Re-read files from disk; the loader never caches parsed questions."""
        return self.load(**kwargs)  # type: ignore[arg-type]

    def _candidate_files(
        self, files: Sequence[Path | str] | None, warnings: list[DemoLoadWarning]
    ) -> list[Path]:
        if files:
            roots = [Path(item) for item in files]
        elif self._root.is_file():
            roots = [self._root]
        elif self._root.is_dir():
            roots = [self._root]
        else:
            warnings.append(
                DemoLoadWarning(
                    file=str(self._root),
                    message="Thư mục/file câu hỏi demo không tồn tại.",
                )
            )
            return []

        candidates: list[Path] = []
        for root in roots:
            if root.is_file():
                if root.suffix.casefold() in SUPPORTED_SUFFIXES:
                    candidates.append(root)
                else:
                    warnings.append(
                        DemoLoadWarning(
                            file=str(root),
                            message=f"Định dạng không hỗ trợ: {root.suffix}",
                        )
                    )
                continue
            if not root.is_dir():
                warnings.append(
                    DemoLoadWarning(file=str(root), message="Đường dẫn không tồn tại.")
                )
                continue
            candidates.extend(
                path
                for path in root.rglob("*")
                if path.is_file() and path.suffix.casefold() in SUPPORTED_SUFFIXES
            )
        return sorted(set(candidates), key=lambda item: item.as_posix())

    def _read_file(
        self, path: Path, warnings: list[DemoLoadWarning]
    ) -> tuple[list[dict[str, Any]], list[DemoLoadWarning]]:
        try:
            text = path.read_text(encoding="utf-8-sig")
        except OSError as exc:
            return [], [
                DemoLoadWarning(
                    file=self._display(path), message=f"Không đọc được file: {exc}"
                )
            ]
        text = unicodedata.normalize("NFC", text)
        suffix = path.suffix.casefold()
        try:
            if suffix in {".yaml", ".yml"}:
                return _parse_yaml(text), []
            if suffix == ".json":
                return _parse_json(text), []
            if suffix == ".jsonl":
                raws, invalid_lines = _parse_jsonl(text)
                return raws, [
                    DemoLoadWarning(
                        file=self._display(path),
                        line=line_number,
                        message="Bỏ qua dòng JSONL không hợp lệ.",
                    )
                    for line_number in invalid_lines
                ]
            if suffix in {".csv", ".tsv"}:
                return _parse_csv(text, delimiter="\t" if suffix == ".tsv" else ","), []
            if suffix in {".md", ".markdown"}:
                return _parse_markdown(text), []
            if suffix == ".txt":
                return self._parse_txt(text, path), []
        except (json.JSONDecodeError, yaml.YAMLError, csv.Error, ValueError) as exc:
            return [], [
                DemoLoadWarning(
                    file=self._display(path), message=f"Không parse được file: {exc}"
                )
            ]
        warnings.append(
            DemoLoadWarning(
                file=self._display(path), message=f"Định dạng không hỗ trợ: {suffix}"
            )
        )
        return [], []

    def _parse_txt(self, text: str, path: Path) -> list[dict[str, Any]]:
        raws: list[dict[str, Any]] = []
        prefix = slugify(path.stem, fallback="txt")
        index = 0
        for line_number, line in enumerate(text.splitlines(), start=1):
            stripped = line.strip()
            if not stripped or stripped.startswith("#"):
                continue
            index += 1
            raws.append(
                {
                    "id": f"{prefix}-{index:03d}",
                    "cau_hoi": stripped,
                    "tag": ("chua_gan_nhan",) if self._classify is None else (),
                    "source_line": line_number,
                }
            )
        return raws

    def _build_question(self, raw: dict[str, Any], path: Path) -> DemoQuestion:
        payload = _normalize_raw(raw)
        payload["source_file"] = self._display(path)
        payload.setdefault("source_line", raw.get("source_line"))
        nhom = payload.get("nhom")
        if self._classify is not None and (not nhom or nhom == "chua_gan_nhan"):
            classified = self._classify(_question_text_from_raw(payload))
            if classified:
                payload["nhom"] = classified
                tags = list(payload.get("tag") or ())
                if "auto_classified" not in tags:
                    tags.append("auto_classified")
                payload["tag"] = tuple(tags)
        if not payload.get("nhom"):
            payload["nhom"] = "chua_gan_nhan"
            tags = list(payload.get("tag") or ())
            if "chua_gan_nhan" not in tags:
                tags.append("chua_gan_nhan")
            payload["tag"] = tuple(tags)
        return DemoQuestion.model_validate(payload)

    @staticmethod
    def _display(path: Path) -> str:
        try:
            return path.resolve().relative_to(Path.cwd().resolve()).as_posix()
        except ValueError:
            return path.as_posix()


def _parse_yaml(text: str) -> list[dict[str, Any]]:
    payload = yaml.safe_load(text)
    return _extract_list(payload)


def _parse_json(text: str) -> list[dict[str, Any]]:
    payload = json.loads(text)
    return _extract_list(payload)


def _extract_list(payload: object) -> list[dict[str, Any]]:
    if isinstance(payload, dict):
        payload = payload.get("questions", payload)
    if isinstance(payload, dict):
        payload = [payload]
    if not isinstance(payload, list):
        raise ValueError("Expected a question object or list")
    return [item for item in payload if isinstance(item, dict)]


def _parse_jsonl(text: str) -> tuple[list[dict[str, Any]], list[int]]:
    """Parse valid lines and report invalid ones without dropping the whole file."""
    raws: list[dict[str, Any]] = []
    invalid: list[int] = []
    for line_number, line in enumerate(text.splitlines(), start=1):
        stripped = line.strip()
        if not stripped:
            continue
        try:
            payload = json.loads(stripped)
        except json.JSONDecodeError:
            invalid.append(line_number)
            continue
        if not isinstance(payload, dict):
            invalid.append(line_number)
            continue
        payload.setdefault("source_line", line_number)
        raws.append(payload)
    return raws, invalid


def _parse_csv(text: str, *, delimiter: str) -> list[dict[str, Any]]:
    raws: list[dict[str, Any]] = []
    reader = csv.DictReader(text.splitlines(), delimiter=delimiter)
    for row in reader:
        if not row or not any((value or "").strip() for value in row.values()):
            continue
        payload: dict[str, Any] = {}
        for key, value in row.items():
            if key is None or value is None:
                continue
            cleaned = value.strip()
            if not cleaned:
                continue
            payload[key.strip()] = cleaned
        if "hoi_thoai" in payload:
            payload["hoi_thoai"] = json.loads(payload["hoi_thoai"])
        if "boi_canh_nguoi_dung" in payload:
            payload["boi_canh_nguoi_dung"] = json.loads(payload["boi_canh_nguoi_dung"])
        for key in ("phai_gom", "khong_duoc_gom", "nguon_ky_vong", "tag"):
            if key in payload:
                payload[key] = _split_list(payload[key])
        for key in ("dung_tool", "phai_co_disclaimer"):
            if key in payload:
                payload[key] = _parse_bool(payload[key])
        payload["source_line"] = reader.line_num
        raws.append(payload)
    return raws


def _parse_markdown(text: str) -> list[dict[str, Any]]:
    raws: list[dict[str, Any]] = []
    current: dict[str, Any] | None = None
    current_line: int | None = None
    last_key: str | None = None

    def flush() -> None:
        nonlocal current
        if current is not None:
            current["source_line"] = current_line
            raws.append(current)
        current = None

    for line_number, line in enumerate(text.splitlines(), start=1):
        heading = re.match(r"^##\s+(.+?)\s*$", line)
        if heading:
            flush()
            current = {"id": heading.group(1).strip()}
            current_line = line_number
            last_key = None
            continue
        if current is None:
            continue
        if not line.strip():
            last_key = None
            continue
        match = re.match(r"^\s*([^:]+):\s*(.*)$", line)
        if not match:
            if last_key and line.strip():
                current[last_key] = f"{current[last_key]} {line.strip()}".strip()
            continue
        key = normalize_lookup_text(match.group(1).strip())
        value = match.group(2).strip()
        mapped = _MARKDOWN_KEYS.get(key)
        if mapped is None:
            continue
        if mapped in {"phai_gom", "khong_duoc_gom", "nguon_ky_vong", "tag"}:
            current[mapped] = _split_list(value)
        elif mapped in {"dung_tool", "phai_co_disclaimer"}:
            current[mapped] = _parse_bool(value)
        else:
            current[mapped] = value
        last_key = mapped
    flush()
    return raws


_MARKDOWN_KEYS = {
    "id": "id",
    "q": "cau_hoi",
    "cau hoi": "cau_hoi",
    "question": "cau_hoi",
    "nhom": "nhom",
    "group": "nhom",
    "ngon ngu": "ngon_ngu",
    "language": "ngon_ngu",
    "tag": "tag",
    "tags": "tag",
    "expected": "phai_gom",
    "phai gom": "phai_gom",
    "ky vong": "phai_gom",
    "forbidden": "khong_duoc_gom",
    "khong duoc gom": "khong_duoc_gom",
    "khong duoc": "khong_duoc_gom",
    "tool": "dung_tool",
    "dung tool": "dung_tool",
    "disclaimer": "phai_co_disclaimer",
    "phai co disclaimer": "phai_co_disclaimer",
    "sources": "nguon_ky_vong",
    "nguon": "nguon_ky_vong",
    "nguon ky vong": "nguon_ky_vong",
    "context": "boi_canh_nguoi_dung",
    "boi canh": "boi_canh_nguoi_dung",
}


def _normalize_raw(raw: dict[str, Any]) -> dict[str, Any]:
    payload: dict[str, Any] = {}
    for key, value in raw.items():
        target = _ALIASES.get(key, key)
        if target in _QUESTION_FIELDS:
            payload[target] = value

    if "tag" in payload and isinstance(payload["tag"], str):
        payload["tag"] = _split_list(payload["tag"])
    if "ngon_ngu" not in payload:
        payload["ngon_ngu"] = "vi"

    expected = payload.get("hanh_vi_ky_vong")
    if expected is None:
        expected = {}
    if isinstance(expected, str):
        expected = json.loads(expected)
    if not isinstance(expected, dict):
        raise ValueError("hanh_vi_ky_vong must be an object")
    expected = dict(expected)
    for field_name in _EXPECTED_FIELDS:
        if field_name in raw and field_name not in expected:
            expected[field_name] = raw[field_name]
    payload["hanh_vi_ky_vong"] = {
        key: value for key, value in expected.items() if key in _EXPECTED_FIELDS
    }

    for key in ("phai_gom", "khong_duoc_gom", "nguon_ky_vong", "tag"):
        if key in payload and isinstance(payload[key], str):
            payload[key] = _split_list(payload[key])
    for key in ("dung_tool", "phai_co_disclaimer"):
        if key in payload and isinstance(payload[key], str):
            payload[key] = _parse_bool(payload[key])

    context = payload.get("boi_canh_nguoi_dung")
    if isinstance(context, str):
        payload["boi_canh_nguoi_dung"] = json.loads(context)

    if "cau_hoi" in payload and isinstance(payload["cau_hoi"], str):
        payload["cau_hoi"] = unicodedata.normalize("NFC", payload["cau_hoi"]).strip()
    return payload


def _split_list(value: str) -> tuple[str, ...]:
    return tuple(
        part.strip()
        for part in re.split(r"[|;]", value)
        if part.strip()
    )


def _parse_bool(value: object) -> bool | None:
    if isinstance(value, bool):
        return value
    text = str(value).strip().casefold()
    if text in {"true", "1", "yes", "y", "co", "có"}:
        return True
    if text in {"false", "0", "no", "n", "khong", "không"}:
        return False
    return None


def _question_text_from_raw(payload: dict[str, Any]) -> str:
    turns = payload.get("hoi_thoai")
    if isinstance(turns, list) and turns:
        last = turns[-1]
        if isinstance(last, dict):
            return str(last.get("noi_dung") or last.get("content") or "")
    return str(payload.get("cau_hoi") or "")


def _matches_filters(
    question: DemoQuestion,
    *,
    nhom: str | None,
    tag: str | None,
    muc_rui_ro: str | None,
    ngon_ngu: str | None,
    risk_by_group: Mapping[str, str] | None,
) -> bool:
    if nhom and question.nhom != nhom:
        return False
    if tag and tag not in question.tag:
        return False
    if ngon_ngu and question.ngon_ngu != ngon_ngu:
        return False
    if muc_rui_ro and risk_by_group is not None:
        if risk_by_group.get(question.nhom or "") != muc_rui_ro:
            return False
    return True
