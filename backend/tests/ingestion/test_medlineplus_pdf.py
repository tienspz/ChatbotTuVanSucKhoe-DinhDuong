from pathlib import Path

import pytest

from scripts.ingest.medlineplus_pdf import (
    _extract_local_summary,
    _summary_fragment,
    _topic_from_url,
    discover_topics,
    read_topics_csv,
)
from lxml import html as lxml_html


def test_discover_topics_keeps_unique_english_topic_pages() -> None:
    page = b"""<!doctype html>
    <html><body><div id="mplus-content"><h1>Food and Nutrition</h1>
      <ul>
        <li class="item"><a href="alcohol.html">Alcohol</a></li>
        <li class="item"><a href="/alcohol.html">Alcohol</a></li>
        <li class="item"><a href="/spanish/alcohol.html">Alcohol</a></li>
        <li class="item"><a href="https://example.com/outside.html">Outside</a></li>
      </ul></div></body></html>"""

    topics = discover_topics(page)

    assert topics == [
        _topic_from_url("Alcohol", "https://medlineplus.gov/alcohol.html")
    ]


def test_topic_urls_reject_non_medlineplus_hosts_and_paths() -> None:
    with pytest.raises(ValueError, match="canonical MedlinePlus"):
        _topic_from_url("Example", "https://example.com/example.html")
    with pytest.raises(ValueError, match="canonical MedlinePlus"):
        _topic_from_url("Unsafe", "https://medlineplus.gov/../unsafe.html")


def test_read_topics_csv_rejects_mismatched_filename(tmp_path: Path) -> None:
    csv_path = tmp_path / "topics.csv"
    csv_path.write_text(
        "title,url,filename\n"
        "Alcohol,https://medlineplus.gov/alcohol.html,wrong.pdf\n",
        encoding="utf-8",
    )

    with pytest.raises(ValueError, match="filename must be alcohol.pdf"):
        read_topics_csv(csv_path)


def test_summary_fragment_removes_images_scripts_and_links() -> None:
    page = lxml_html.fromstring(
        """<html><body><h1>Food topic</h1>
        <div id="topic-summary"><p>Public summary <a href="https://example.org">source</a>.</p>
        <img src="licensed.jpg"><script>alert('no')</script></div></body></html>"""
    )

    title, fragment = _summary_fragment(page)

    assert title == "Food topic"
    assert "Public summary source." in lxml_html.fragment_fromstring(
        fragment
    ).text_content()
    assert "licensed.jpg" not in fragment
    assert "script" not in fragment
    assert "href" not in fragment


def test_extract_local_summary_stops_at_next_section() -> None:
    summary = _extract_local_summary(
        "# Vitamin C\n\n## Summary\nVitamin C supports healing.\n\n## Learn More\n"
        "External link titles should not be included.\n"
    )

    assert summary == "Vitamin C supports healing."


def test_extract_local_summary_requires_explicit_section() -> None:
    with pytest.raises(ValueError, match="topic summary"):
        _extract_local_summary("# Vitamin C\nNo section heading.\n")


def test_extract_local_summary_skips_topic_navigation() -> None:
    summary = _extract_local_summary(
        "## Calcium\n\n## Basics\n- Summary\n\n## Learn More\n- Specifics\n\n"
        "## For You\n- Children\n\n## What is calcium?\n"
        "Calcium supports bones.\n\n## Start Here\n- External resource\n"
    )

    assert summary == "Calcium supports bones."


def test_extract_local_summary_supports_unlabelled_question_sections() -> None:
    summary = _extract_local_summary(
        "## What is cholesterol?\nCholesterol is a waxy substance.\n\n"
        "## How is it measured?\nA blood test measures cholesterol.\n\n"
        "## Learn More\nExternal resource titles are not summary content.\n"
    )

    assert "waxy substance" in summary
    assert "blood test measures cholesterol" in summary
    assert "External resource" not in summary
