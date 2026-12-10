"""Static registry of authoritative sources and their acquisition rules."""

from __future__ import annotations

from app.ingestion.models import SourceBranch, SourcePriority, SourceSpec


SOURCES: tuple[SourceSpec, ...] = (
    SourceSpec(
        source_id="who_healthy_diet",
        name="WHO — Healthy diet fact sheet",
        url_goc="https://www.who.int/news-room/fact-sheets/detail/healthy-diet",
        license="CC BY-NC-SA 3.0 IGO",
        language="en",
        priority=SourcePriority.P1,
        branches=(SourceBranch.RAG,),
        doc_type="factsheet",
        audience="consumer",
        notes="WHO fact sheet; non-commercial share-alike license.",
    ),
    SourceSpec(
        source_id="medlineplus",
        name="MedlinePlus health topics (XML)",
        url_goc="https://medlineplus.gov/xml.html",
        license="U.S. NLM MedlinePlus content (public domain unless otherwise noted)",
        language="en",
        priority=SourcePriority.P1,
        branches=(SourceBranch.RAG,),
        doc_type="health_topic",
        audience="consumer",
        notes="Bulk XML; only English topics; keep source URL per topic.",
    ),
    SourceSpec(
        source_id="usda_fdc",
        name="USDA FoodData Central",
        url_goc="https://fdc.nal.usda.gov",
        license="CC0 1.0",
        language="en",
        priority=SourcePriority.P1,
        branches=(SourceBranch.DB,),
        doc_type="food_composition_table",
        audience="professional",
        notes="API queries with FDC_API_KEY or DEMO_KEY; no bulk dump.",
    ),
    SourceSpec(
        source_id="vien_dinh_duong",
        name="Viện Dinh dưỡng Quốc gia",
        url_goc="https://viendinhduong.vn",
        license="Public web content; non-commercial research use with attribution",
        language="vi",
        priority=SourcePriority.P1,
        branches=(SourceBranch.RAG,),
        doc_type="nutrition_guideline",
        audience="consumer",
        notes="Only publicly reachable article/guidance pages discovered from the homepage.",
    ),
    SourceSpec(
        source_id="nih_ods",
        name="NIH Office of Dietary Supplements",
        url_goc="https://ods.od.nih.gov/factsheets/list-all/",
        license="U.S. federal government work (public domain unless noted)",
        language="en",
        priority=SourcePriority.P1,
        branches=(SourceBranch.RAG,),
        doc_type="factsheet",
        audience="consumer",
        notes="May be blocked by bot protection; record FAILED rather than bypass.",
    ),
    SourceSpec(
        source_id="moh",
        name="Bộ Y tế Việt Nam",
        url_goc="https://moh.gov.vn",
        license="Vietnamese government public information",
        language="vi",
        priority=SourcePriority.P1,
        branches=(SourceBranch.RAG,),
        doc_type="health_guideline",
        audience="consumer",
        notes="TLS legacy handshake may fail; never disable certificate verification.",
    ),
    SourceSpec(
        source_id="vfa",
        name="Cục An toàn thực phẩm",
        url_goc="https://vfa.gov.vn",
        license="Vietnamese government public information",
        language="vi",
        priority=SourcePriority.P1,
        branches=(SourceBranch.RAG,),
        doc_type="food_safety_guideline",
        audience="consumer",
        notes="Use legacy TLS context if required by the server; no certificate bypass.",
    ),
    SourceSpec(
        source_id="pubmed",
        name="PubMed E-utilities abstracts",
        url_goc="https://pubmed.ncbi.nlm.nih.gov",
        license="NCBI E-utilities terms; individual abstracts retain article copyright",
        language="en",
        priority=SourcePriority.P2,
        branches=(SourceBranch.RAG,),
        doc_type="paper",
        audience="professional",
        notes=(
            "Not ingested in this run: publisher copyright on abstracts. "
            "E-utilities are reachable; a metadata-only adapter can be added later."
        ),
        enabled=False,
    ),
    SourceSpec(
        source_id="openfoodfacts_vn",
        name="Open Food Facts — Vietnam filter",
        url_goc="https://world.openfoodfacts.org/data",
        license="ODbL 1.0",
        language="vi",
        priority=SourcePriority.P3,
        branches=(SourceBranch.DB,),
        doc_type="food_product_table",
        audience="consumer",
        notes="Small filtered API sample only; share-alike terms apply.",
        enabled=False,
    ),
    SourceSpec(
        source_id="vbpl",
        name="Cơ sở dữ liệu văn bản pháp luật",
        url_goc="https://vbpl.vn",
        license="Vietnamese legal documents (public)",
        language="vi",
        priority=SourcePriority.P2,
        branches=(SourceBranch.RAG,),
        doc_type="legal",
        audience="professional",
        notes="Discovery/parser not implemented in this iteration; marked SKIPPED.",
        enabled=False,
    ),
    SourceSpec(
        source_id="eval_public_qa",
        name="Public medical QA evaluation datasets",
        url_goc="https://huggingface.co/datasets/qiaojin/PubMedQA",
        license="See each dataset card",
        language="en",
        priority=SourcePriority.P3,
        branches=(SourceBranch.EVAL,),
        doc_type="evaluation",
        audience="professional",
        notes="Not loaded into the knowledge base; not fetched in this iteration.",
        enabled=False,
    ),
)


def get_source(source_id: str) -> SourceSpec:
    for source in SOURCES:
        if source.source_id == source_id:
            return source
    raise KeyError(f"Unknown source_id: {source_id}")


def enabled_sources() -> tuple[SourceSpec, ...]:
    return tuple(source for source in SOURCES if source.enabled)
