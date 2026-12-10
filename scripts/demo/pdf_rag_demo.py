"""PDF-only RAG demo: extract, clean, chunk, embed, index and search.

Usage (from the project root, Windows PowerShell):

    .\\.venv\\Scripts\\python.exe scripts/demo/pdf_rag_demo.py --rebuild
    .\\.venv\\Scripts\\python.exe scripts/demo/pdf_rag_demo.py --ask "Chất xơ có ở đâu?"

The default question below is hardcoded on purpose so the demo can be run with
one command after the index is built.
"""

import argparse
import json
import sys
from datetime import UTC, datetime
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[2]
BACKEND_ROOT = PROJECT_ROOT / "backend"
sys.path.insert(0, str(BACKEND_ROOT))

from app.core.config import Settings  # noqa: E402
from app.services.embedding.errors import EmbeddingError  # noqa: E402
from app.services.embedding.ollama import OllamaEmbeddingService  # noqa: E402
from app.services.pdf_rag.errors import PdfRagError  # noqa: E402
from app.services.pdf_rag.models import SearchHit  # noqa: E402
from app.services.pdf_rag.pipeline import PdfRagPipeline  # noqa: E402


DEMO_QUESTION = "Chất xơ có trong những thực phẩm nào và có lợi ích gì cho sức khỏe?"
DEFAULT_PDF_ROOT = PROJECT_ROOT / "data"
DEFAULT_PERSIST_DIRECTORY = PROJECT_ROOT / "artifacts" / "pdf_vector_store"
DEFAULT_COLLECTION = "pdf_health_nutrition"
DEFAULT_REPORT_PATH = PROJECT_ROOT / "artifacts" / "reports" / "pdf_rag_demo.json"


def _parse_args() -> argparse.Namespace:
    settings = Settings(_env_file=PROJECT_ROOT / ".env")
    parser = argparse.ArgumentParser(
        description="Build a ChromaDB index from PDF files only and run one similarity-search question."
    )
    parser.add_argument("--pdf-root", type=Path, default=DEFAULT_PDF_ROOT)
    parser.add_argument("--persist-dir", type=Path, default=DEFAULT_PERSIST_DIRECTORY)
    parser.add_argument("--collection", default=DEFAULT_COLLECTION)
    parser.add_argument("--ask", default=DEMO_QUESTION, help="Question to search for.")
    parser.add_argument("--top-k", type=int, default=settings.retrieval_top_k)
    parser.add_argument("--chunk-size", type=int, default=settings.chunk_size)
    parser.add_argument("--chunk-overlap", type=int, default=settings.chunk_overlap)
    parser.add_argument("--batch-size", type=int, default=settings.embedding_batch_size)
    parser.add_argument("--model", default=settings.embedding_model)
    parser.add_argument("--ollama-base-url", default=settings.ollama_base_url)
    parser.add_argument(
        "--rebuild",
        action="store_true",
        help="Delete the collection and rebuild it from PDFs.",
    )
    parser.add_argument(
        "--report",
        type=Path,
        default=DEFAULT_REPORT_PATH,
        help="Where to write the JSON evidence report.",
    )
    return parser.parse_args()


def _build_pipeline(args: argparse.Namespace) -> PdfRagPipeline:
    embedding_service = OllamaEmbeddingService(
        base_url=args.ollama_base_url,
        model=args.model,
        timeout_seconds=120,
        batch_size=args.batch_size,
        keep_alive="30m",
    )
    embedding_service.validate_local_model()
    return PdfRagPipeline(
        pdf_root=args.pdf_root,
        persist_directory=args.persist_dir,
        collection_name=args.collection,
        embedding_service=embedding_service,
        chunk_size=args.chunk_size,
        chunk_overlap=args.chunk_overlap,
        embedding_batch_size=args.batch_size,
    )


def _print_hits(question: str, hits: tuple[SearchHit, ...]) -> None:
    print()
    print("=" * 78)
    print(f"CÂU HỎI: {question}")
    print("=" * 78)
    if not hits:
        print("Không tìm thấy đoạn văn bản liên quan. Hãy kiểm tra lại index.")
        return
    for rank, hit in enumerate(hits, start=1):
        metadata = hit.metadata
        print()
        print(f"[{rank}] score={hit.score:.4f}  distance={hit.distance:.4f}")
        print(
            f"    Nguồn : {metadata.get('source_path')} "
            f"(trang {metadata.get('page_start')}-{metadata.get('page_end')})"
        )
        print(f"    Tiêu đề: {metadata.get('title')}")
        preview = " ".join(hit.text.split())
        print(f"    Trích  : {preview[:500]}{'…' if len(preview) > 500 else ''}")


def _write_report(
    path: Path,
    *,
    question: str,
    model: str,
    collection: str,
    total_vectors: int,
    build_summary: dict[str, object] | None,
    hits: tuple[SearchHit, ...],
) -> None:
    report = {
        "generated_at": datetime.now(UTC).isoformat(),
        "pipeline": "pdf_only_rag",
        "embedding_model": model,
        "collection": collection,
        "total_vectors": total_vectors,
        "build": build_summary,
        "question": question,
        "results": [
            {
                "rank": rank,
                "score": hit.score,
                "distance": hit.distance,
                "source_path": hit.metadata.get("source_path"),
                "page_start": hit.metadata.get("page_start"),
                "page_end": hit.metadata.get("page_end"),
                "title": hit.metadata.get("title"),
                "chunk_id": hit.chunk_id,
                "text": hit.text,
            }
            for rank, hit in enumerate(hits, start=1)
        ],
    }
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(report, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    print(f"\nĐã ghi báo cáo: {path}")


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    args = _parse_args()

    try:
        pipeline = _build_pipeline(args)
        build_summary = None
        if args.rebuild or pipeline.count() == 0:
            print("Đang xây index PDF → ChromaDB …")
            report = pipeline.build(reset=args.rebuild, progress=print)
            build_summary = report.model_dump(mode="json")
            print(
                f"Hoàn tất: {report.documents_indexed} tài liệu, "
                f"{report.chunks_indexed} chunk, {report.total_vectors} vector."
            )
            if report.errors:
                print("Cảnh báo:")
                for error in report.errors:
                    print(f"  - {error}")
        else:
            print(
                f"Dùng index sẵn có: {pipeline.count()} vector "
                f"(collection '{pipeline.collection_name}')."
            )

        hits = pipeline.ask(args.ask, top_k=args.top_k)
        _print_hits(args.ask, hits)
        _write_report(
            args.report,
            question=args.ask,
            model=args.model,
            collection=pipeline.collection_name,
            total_vectors=pipeline.count(),
            build_summary=build_summary,
            hits=hits,
        )
        return 0 if hits else 1
    except (EmbeddingError, PdfRagError) as exc:
        print(f"LỖI: {exc}", file=sys.stderr)
        print(
            "Kiểm tra Ollama đang chạy và model embedding đã được tải "
            f"({args.model}).",
            file=sys.stderr,
        )
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
