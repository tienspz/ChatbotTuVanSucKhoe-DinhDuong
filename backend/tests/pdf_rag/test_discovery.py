from pathlib import Path

from app.services.pdf_rag.discovery import discover_pdfs


def _touch(path: Path) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"%PDF-1.4")
    return path


def test_discover_pdfs_prefers_official_copy_over_local_text(tmp_path: Path) -> None:
    official = _touch(tmp_path / "medlineplus" / "dietaryfiber.pdf")
    local_text = _touch(tmp_path / "medlineplus" / "local_text" / "dietaryfiber.pdf")
    calcium = _touch(tmp_path / "medlineplus" / "calcium.pdf")

    discovered = discover_pdfs(tmp_path)

    assert official in discovered
    assert local_text not in discovered
    assert calcium in discovered


def test_discover_pdfs_is_sorted_and_recursive(tmp_path: Path) -> None:
    _touch(tmp_path / "b" / "zinc.pdf")
    _touch(tmp_path / "a" / "alcohol.pdf")

    discovered = discover_pdfs(tmp_path)

    assert [path.name for path in discovered] == ["alcohol.pdf", "zinc.pdf"]


def test_discover_pdfs_returns_empty_tuple_when_none_exist(tmp_path: Path) -> None:
    assert discover_pdfs(tmp_path) == ()


def test_discover_pdfs_excludes_merged_bundle(tmp_path: Path) -> None:
    merged = _touch(tmp_path / "medlineplus_food_nutrition_all.pdf")
    single = _touch(tmp_path / "alcohol.pdf")

    discovered = discover_pdfs(tmp_path)

    assert merged not in discovered
    assert single in discovered
