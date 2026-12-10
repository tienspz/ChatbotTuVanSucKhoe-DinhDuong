"""Discover PDF files while keeping one canonical copy per topic."""

from collections import defaultdict
from pathlib import Path


MERGED_BUNDLE_SUFFIXES = ("_all.pdf",)


def discover_pdfs(root: Path) -> tuple[Path, ...]:
    """Return PDF paths below ``root``, excluding duplicate local-text copies.

    The corpus contains PDFs built from local text under ``local_text/`` that
    duplicate the official web snapshots with the same filename. The official
    copy is preferred; only topics without an official copy fall back to the
    local-text version.

    Multi-document bundles such as ``*_all.pdf`` are also skipped: their
    content duplicates the individual PDFs and would otherwise dominate the
    vector index.
    """
    resolved_root = root.resolve()
    grouped: dict[str, list[Path]] = defaultdict(list)
    for path in resolved_root.rglob("*.pdf"):
        if not path.is_file():
            continue
        if path.name.casefold().endswith(MERGED_BUNDLE_SUFFIXES):
            continue
        grouped[path.name.casefold()].append(path)

    selected: list[Path] = []
    for candidates in grouped.values():
        candidates.sort(key=_canonical_priority)
        selected.append(candidates[0])
    return tuple(sorted(selected, key=lambda path: str(path).casefold()))


def _canonical_priority(path: Path) -> tuple[int, int, str]:
    is_local_text = any(part.casefold() == "local_text" for part in path.parts)
    return (1 if is_local_text else 0, len(path.parts), str(path).casefold())
