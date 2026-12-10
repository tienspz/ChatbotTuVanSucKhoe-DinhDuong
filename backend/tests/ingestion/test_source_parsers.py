import io
import zipfile

import pytest

from app.ingestion.registry import SOURCES, enabled_sources, get_source
from app.ingestion.sources.medlineplus_xml import (
    discover_html_topics,
    discover_latest_zip,
    extract_xml_from_zip,
    parse_html_topic,
    select_topics,
)
from app.ingestion.sources.usda_fdc import parse_food_item
from app.ingestion.sources.vien_dinh_duong import candidate_pages, parse_article
from app.ingestion.sources.who_healthy_diet import parse_who_html


WHO_HTML = """
<html><head><title>Healthy diet</title></head><body>
<nav>Global navigation</nav>
<main>
  <h1>Healthy diet</h1>
  <p>Key facts about a healthy diet for adults and children.</p>
  <h2>Overview</h2>
  <p>Consuming a healthy diet throughout the life-course helps to prevent malnutrition in all its forms
  as well as a range of noncommunicable diseases and conditions. However, increased production of
  processed foods, rapid urbanization and changing lifestyles have led to a shift in dietary patterns.</p>
  <p>People are now consuming more foods high in energy, fats, free sugars and salt/sodium, and many
  people do not eat enough fruit, vegetables and other dietary fibre such as whole grains.</p>
  <h2>Recommendations</h2>
  <ul>
    <li>Eat at least five portions of fruit and vegetables every day.</li>
    <li>Limit free sugars to less than ten percent of total energy intake.</li>
    <li>Keep salt intake to less than five grams per day.</li>
  </ul>
</main>
<footer>Copyright notice</footer>
</body></html>
"""

MEDLINEPLUS_XML = """<?xml version="1.0" encoding="UTF-8"?>
<health-topics total="2" date-generated="10/27/2026">
  <health-topic title="Vitamin A" url="https://medlineplus.gov/vitamina.html" id="1"
      language="English" meta-desc="Vitamin A helps your vision and immune system.">
    <also-called>Retinol</also-called>
    <full-summary>&lt;p&gt;Vitamin A is a nutrient that is important for vision, growth, and a healthy
    immune system. It also helps your heart, lungs, and kidneys work properly.&lt;/p&gt;
    &lt;p&gt;You can get vitamin A from foods such as liver, fish, eggs, and orange vegetables.&lt;/p&gt;</full-summary>
  </health-topic>
  <health-topic title="Acne" url="https://medlineplus.gov/acne.html" id="2"
      language="English" meta-desc="Acne is a common skin condition.">
    <full-summary>&lt;p&gt;Acne is a common skin condition that causes pimples and spots on the face,
    chest, and back. It is not dangerous but can affect confidence.&lt;/p&gt;</full-summary>
  </health-topic>
</health-topics>
"""

USDA_ITEM = {
    "fdcId": 168878,
    "description": "Rice, white, long-grain, regular, cooked",
    "foodCategory": "Cereal Grains and Pasta",
    "dataType": "SR Legacy",
    "foodNutrients": [
        {"nutrientNumber": "208", "value": 130.0},
        {"nutrientNumber": "203", "value": 2.69},
        {"nutrientNumber": "205", "value": 28.17},
        {"nutrientNumber": "204", "value": 0.28},
        {"nutrientNumber": "291", "value": 0.4},
        {"nutrientNumber": "307", "value": 1.0},
        {"nutrientNumber": "301", "value": 10.0},
        {"nutrientNumber": "303", "value": 0.2},
        {"nutrientNumber": "401", "value": 0.0},
    ],
}

VDD_HOME = """
<html><body>
<a href="/vi/proper-nutrition-and-health/muoi-loi-khuyen-dinh-duong">Những lời khuyên dinh dưỡng</a>
<a href="/vi/proper-nutrition-and-health">Dinh dưỡng hợp lý và sức khỏe</a>
<a href="/vi/gioi-thieu">Giới thiệu chung</a>
<a href="https://tapchidinhduongthucpham.org.vn/index.php/jfns">Tạp chí Dinh dưỡng</a>
</body></html>
"""

VDD_ARTICLE = """<html><head><title>Mười lời khuyên dinh dưỡng | Viện Dinh dưỡng</title></head><body>
<main>
<h1>Mười lời khuyên dinh dưỡng hợp lý</h1>
<p>Ăn đa dạng và phối hợp nhiều loại thực phẩm từ bốn nhóm chất dinh dưỡng để cung cấp đầy đủ
năng lượng và các chất dinh dưỡng cần thiết cho cơ thể mỗi ngày.</p>
<p>Ăn phối hợp cá, thịt, trứng, sữa và các loại đậu đỗ để bổ sung protein với tỷ lệ cân đối.
Nên ăn cá ít nhất ba lần mỗi tuần và hạn chế thịt đỏ.</p>
<p>Ăn nhiều rau xanh và trái cây chín theo mùa, sử dụng dầu thực vật thay cho mỡ động vật ở mức hợp lý.
Uống đủ nước và hạn chế đồ uống có đường.</p>
<p>Giảm muối trong khẩu phần ăn hằng ngày, không ăn quá mặn và hạn chế các loại gia vị có nhiều muối.
Đọc nhãn thực phẩm để kiểm soát lượng muối và đường.</p>
<p>Duy trì cân nặng hợp lý, tăng cường hoạt động thể chất và ngủ đủ giấc. Không hút thuốc lá và
hạn chế sử dụng rượu bia để bảo vệ sức khỏe lâu dài.</p>
</main>
</body></html>
"""


MPLUS_TOPIC = """
<html><head><title>Vitamin A: MedlinePlus</title></head><body>
<main>
<h1>Vitamin A</h1>
<h2>Summary</h2>
<p>Vitamins are substances that your body needs to grow and develop normally. Vitamin A plays a role
in vision, bone growth, reproduction, cell functions, and the immune system.</p>
<p>Vitamin A is an antioxidant. It can come from plant or animal sources. Plant sources include
colorful fruits and vegetables, while animal sources include liver and whole milk.</p>
<p>Some people may need extra vitamin A, including vegetarians, young children, and people with
certain health conditions. Talk with a health care provider before taking supplements.</p>
</main>
</body></html>
"""


def test_who_parser_extracts_title_sections_and_license() -> None:
    document = parse_who_html(WHO_HTML)

    assert document.title == "Healthy diet"
    assert document.document_id.startswith("ing-who_healthy_diet-")
    assert document.license == "CC BY-NC-SA 3.0 IGO"
    assert any(section.heading == "Recommendations" for section in document.sections)
    assert "Copyright notice" not in document.plain_text()
    assert "five portions" in document.plain_text()


def test_who_parser_rejects_short_pages() -> None:
    with pytest.raises(ValueError):
        parse_who_html("<html><body><main><h1>Empty</h1><p>Too short</p></main></body></html>")


def test_medlineplus_selects_relevant_topics_only() -> None:
    documents = select_topics(MEDLINEPLUS_XML.encode("utf-8"))

    assert len(documents) == 1
    assert documents[0].title == "Vitamin A"
    assert documents[0].url == "https://medlineplus.gov/vitamina.html"
    assert "Retinol" in documents[0].plain_text()
    assert "vision" in documents[0].plain_text()


def test_medlineplus_discovers_latest_zip() -> None:
    html = (
        '<a href="https://medlineplus.gov/xml/mplus_topics_compressed_2026-10-20.zip">old</a>'
        '<a href="https://medlineplus.gov/xml/mplus_topics_compressed_2026-10-27.zip">new</a>'
    )

    assert discover_latest_zip(html).endswith("2026-10-27.zip")


def test_medlineplus_zip_extraction_round_trip() -> None:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr("topics.xml", MEDLINEPLUS_XML)

    assert extract_xml_from_zip(buffer.getvalue()) == MEDLINEPLUS_XML.encode("utf-8")


def test_medlineplus_html_fallback_discovers_allowed_topics() -> None:
    html = (
        '<a href="/vitamina.html">Vitamin A</a>'
        '<a href="/acne.html">Acne</a>'
        '<a href="/xml/mplus_topics_compressed_2026-10-27.zip">XML archive</a>'
        '<a href="/spanish/vitamina.html">Vitamin A en español</a>'
        '<a href="/ency/article/002400.htm">Vitamin A</a>'
    )

    topics = discover_html_topics(html)

    assert topics == (("https://medlineplus.gov/vitamina.html", "Vitamin A"),)


def test_medlineplus_html_topic_parser() -> None:
    document = parse_html_topic(
        MPLUS_TOPIC,
        url="https://medlineplus.gov/vitamina.html",
        index=1,
    )

    assert document.title == "Vitamin A"
    assert document.document_id == "ing-medlineplus-html-vitamin-a-1"
    assert "immune system" in document.plain_text()
    assert document.metadata["acquisition"] == "html_fallback"


def test_usda_food_item_maps_known_nutrients() -> None:
    row = parse_food_item(USDA_ITEM)

    assert row is not None
    assert row["food_code"] == "USDA-168878"
    assert row["energy_kcal"] == 130.0
    assert row["protein_g"] == 2.69
    assert row["fiber_g"] == 0.4
    assert row["sugar_g"] is None
    assert row["source_id"] == "usda_fdc"


def test_usda_food_item_without_nutrients_is_skipped() -> None:
    assert parse_food_item({"fdcId": 1, "description": "Unknown", "foodNutrients": []}) is None
    assert parse_food_item({"description": "No id", "foodNutrients": []}) is None


def test_vdd_discovers_only_same_host_guidance_pages() -> None:
    pages = candidate_pages(VDD_HOME)

    assert len(pages) == 2
    assert all(url.startswith("https://viendinhduong.vn/") for url in pages)
    assert not any("tapchidinhduongthucpham" in url for url in pages)


def test_vdd_article_parser_keeps_vietnamese_text() -> None:
    document = parse_article(
        VDD_ARTICLE,
        url="https://viendinhduong.vn/vi/proper-nutrition-and-health/muoi-loi-khuyen-dinh-duong",
        index=1,
    )

    assert "Mười lời khuyên" in document.title
    assert document.language == "vi"
    assert "rau xanh" in document.plain_text()


def test_registry_is_unique_and_has_p1_sources() -> None:
    ids = [source.source_id for source in SOURCES]

    assert len(ids) == len(set(ids))
    assert all(source.url_goc.startswith("https://") for source in SOURCES)
    assert all(source.license.strip() for source in SOURCES)
    assert get_source("who_healthy_diet").priority == "P1"
    assert {source.source_id for source in enabled_sources()} >= {
        "who_healthy_diet",
        "medlineplus",
        "usda_fdc",
        "vien_dinh_duong",
    }
