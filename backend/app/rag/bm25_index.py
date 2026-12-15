"""Pure-Python BM25 index over ``chunks.jsonl`` (no extra dependency).

The index is built lazily from the same chunk file Chroma is populated from, so
the lexical branch and the dense branch always describe the same corpus.
"""

from __future__ import annotations

import json
import math
import re
import unicodedata
from collections import Counter
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Any, Iterable

from app.rag.config import CHUNKS_PATH

_TOKEN = re.compile(r"[\w%µ/.\-]+", re.UNICODE)
_PHRASE_SEPARATOR = re.compile(r"[^\w%]+", re.UNICODE)
STOPWORDS = frozenset(
    "và của là có cho với những các một khi thì để trong trên về từ này đó những "
    "the a an of to in for and or is are be with on by as at that this "
    "bao nhiêu như thế nào gì nào".split()
)


def phrase_key(text: str) -> str:
    """Normalize a phrase for an exact (whitespace/punctuation-insensitive) match."""
    normalized = unicodedata.normalize("NFKC", text or "").casefold()
    return " ".join(_PHRASE_SEPARATOR.sub(" ", normalized).split())


def tokenize(text: str) -> list[str]:
    """NFC-normalized, case-folded tokens that keep Vietnamese diacritics."""
    normalized = unicodedata.normalize("NFC", text or "").casefold()
    return [
        token
        for token in (match.group(0) for match in _TOKEN.finditer(normalized))
        if token and token not in STOPWORDS
    ]


@dataclass(frozen=True)
class Bm25Hit:
    chunk_id: str
    score: float
    chunk: dict[str, Any]


class Bm25Index:
    """Okapi BM25 over chunk texts with metadata filtering."""

    def __init__(
        self,
        chunks: list[dict[str, Any]],
        *,
        k1: float = 1.5,
        b: float = 0.75,
    ) -> None:
        self._chunks = chunks
        self._k1 = k1
        self._b = b
        self._phrase_texts = [
            phrase_key(str(chunk.get("text", ""))) for chunk in chunks
        ]
        self._tokens = [tokenize(str(chunk.get("text", ""))) for chunk in chunks]
        self._lengths = [len(tokens) for tokens in self._tokens]
        self._average_length = (
            sum(self._lengths) / len(self._lengths) if self._lengths else 0.0
        )
        self._frequencies = [Counter(tokens) for tokens in self._tokens]
        document_frequency: Counter[str] = Counter()
        for frequency in self._frequencies:
            document_frequency.update(frequency.keys())
        total = len(chunks)
        self._idf = {
            token: math.log(1 + (total - df + 0.5) / (df + 0.5))
            for token, df in document_frequency.items()
        }

    def __len__(self) -> int:
        return len(self._chunks)

    def search(
        self,
        query: str,
        k: int = 20,
        *,
        where: dict[str, Any] | None = None,
    ) -> list[Bm25Hit]:
        tokens = tokenize(query)
        if not tokens or k <= 0:
            return []
        allowed = _allowed_indices(self._chunks, where)
        scores: list[tuple[float, int]] = []
        for index, frequency in enumerate(self._frequencies):
            if allowed is not None and index not in allowed:
                continue
            score = 0.0
            length = self._lengths[index] or 1
            for token in tokens:
                count = frequency.get(token)
                if not count:
                    continue
                idf = self._idf.get(token, 0.0)
                denominator = count + self._k1 * (
                    1 - self._b + self._b * length / (self._average_length or 1)
                )
                score += idf * count * (self._k1 + 1) / denominator
            if score > 0:
                scores.append((score, index))
        scores.sort(key=lambda item: (-item[0], item[1]))
        return [
            Bm25Hit(
                chunk_id=str(self._chunks[index].get("chunk_id", "")),
                score=round(score, 6),
                chunk=self._chunks[index],
            )
            for score, index in scores[:k]
        ]

    def document_frequency(self, token: str) -> int:
        """Number of chunks that contain ``token`` at least once."""
        return sum(1 for frequency in self._frequencies if token in frequency)

    def phrase_search(
        self,
        phrase: str,
        k: int = 20,
        *,
        where: dict[str, Any] | None = None,
    ) -> list[Bm25Hit]:
        """Find chunks containing the normalized phrase verbatim.

        This is the high-precision lexical path used for canonical guideline
        wording (for example a WHO recommendation), where token-level BM25 can
        be diluted by many topically similar passages.
        """
        key = phrase_key(phrase)
        if len(key) < 5 or k <= 0:
            return []
        allowed = _allowed_indices(self._chunks, where)
        matches: list[tuple[int, int]] = []
        for index, chunk in enumerate(self._chunks):
            if allowed is not None and index not in allowed:
                continue
            position = self._phrase_texts[index].find(key)
            if position >= 0:
                matches.append((position, index))
        matches.sort(key=lambda item: (item[0], item[1]))
        return [
            Bm25Hit(
                chunk_id=str(self._chunks[index].get("chunk_id", "")),
                score=1.0,
                chunk=self._chunks[index],
            )
            for _, index in matches[:k]
        ]

    def page_chunks(self, doc_id: str, page: int) -> list[dict[str, Any]]:
        """Return every chunk that intersects ``page`` in ``doc_id``."""
        rows = [
            chunk
            for chunk in self._chunks
            if chunk.get("doc_id") == doc_id
            and int(chunk.get("page_start") or 0) <= page <= int(chunk.get("page_end") or 0)
        ]
        return sorted(rows, key=lambda chunk: int(chunk.get("chunk_index") or 0))


def _matches_where(chunk: dict[str, Any], where: dict[str, Any]) -> bool:
    for key, condition in where.items():
        if key.startswith("$"):
            continue
        value = chunk.get(key)
        if isinstance(condition, dict):
            if "$in" in condition:
                if value not in condition["$in"]:
                    return False
                continue
            if "$eq" in condition:
                if value != condition["$eq"]:
                    return False
                continue
            return False
        if value != condition:
            return False
    return True


def _allowed_indices(
    chunks: Iterable[dict[str, Any]], where: dict[str, Any] | None
) -> set[int] | None:
    if not where:
        return None
    clauses = where.get("$and") if isinstance(where.get("$and"), list) else [where]
    allowed: set[int] = set()
    for index, chunk in enumerate(chunks):
        if all(_matches_where(chunk, clause) for clause in clauses):
            allowed.add(index)
    return allowed


def _load_chunks(chunks_path: Path) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for line in chunks_path.read_text(encoding="utf-8-sig").splitlines():
        if line.strip():
            rows.append(json.loads(line))
    return rows


@lru_cache(maxsize=4)
def _cached_index(path: str, modified: float) -> Bm25Index:
    return Bm25Index(_load_chunks(Path(path)))


def get_bm25_index(chunks_path: Path = CHUNKS_PATH) -> Bm25Index:
    """Return the process-wide BM25 index, rebuilt when the file changes."""
    if not chunks_path.is_file():
        return Bm25Index([])
    return _cached_index(str(chunks_path), chunks_path.stat().st_mtime)
