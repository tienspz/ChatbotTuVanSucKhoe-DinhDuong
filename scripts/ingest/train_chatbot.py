#!/usr/bin/env python3
"""
Huấn luyện / Nạp dữ liệu vào Chatbot (Train & Index Dataset).
Hỗ trợ nạp trực tiếp toàn bộ thư mục tài liệu (.pdf, .docx, .txt) hoặc qua Manifest.
"""

import argparse
import shutil
import sys
import time
from pathlib import Path

# Cấu hình UTF-8 console output cho Windows
if sys.platform == "win32":
    try:
        sys.stdout.reconfigure(encoding="utf-8")
        sys.stderr.reconfigure(encoding="utf-8")
    except AttributeError:
        pass

PROJECT_ROOT = Path(__file__).resolve().parents[2]
BACKEND_ROOT = PROJECT_ROOT / "backend"
sys.path.insert(0, str(BACKEND_ROOT))

from app.core.config import Settings, load_settings
from app.services.document.ingestion_service import DocumentIngestionService
from app.services.document.manifest import load_dataset_manifest
from app.services.document.models import DocumentChunk
from app.services.embedding.errors import (
    EmbeddingError,
    EmbeddingModelNotAvailableError,
    EmbeddingProviderError,
)
from app.services.embedding.ollama import OllamaEmbeddingService
from app.services.indexing.service import IndexingService
from app.services.indexing.structured_corpus import build_structured_chunks
from app.services.vector_store.chroma_store import ChromaVectorStore


def reset_vector_store(persist_dir: Path) -> None:
    """Xóa sạch cơ sở dữ liệu vector cũ để chuẩn bị nạp dữ liệu mới."""
    if persist_dir.is_dir():
        print(f"🗑️  Đang xóa chỉ mục vector cũ tại: {persist_dir}...")
        for item in persist_dir.iterdir():
            if item.name == ".gitkeep":
                continue
            if item.is_dir():
                shutil.rmtree(item, ignore_errors=True)
            else:
                try:
                    item.unlink()
                except OSError:
                    pass
        print("✅ Đã dọn sạch chỉ mục vector.")


def train_from_folder(
    folder_path: Path,
    settings: Settings,
    recursive: bool = True,
) -> list[DocumentChunk]:
    """Đọc và bóc tách toàn bộ tài liệu trong thư mục thành các chunks."""
    ingestion = DocumentIngestionService(settings)
    print(f"\n📂 Đang quét thư mục tài liệu: {folder_path.resolve()}...")
    started = time.perf_counter()

    ingestion_results = ingestion.ingest_folder(folder_path, recursive=recursive)
    elapsed = time.perf_counter() - started

    all_chunks: list[DocumentChunk] = []
    print(f"⏱️  Thời gian bóc tách: {elapsed:.2f}s")
    print(f"📄 Số file tài liệu nạp thành công: {len(ingestion_results)}")
    for res in ingestion_results:
        doc = res.document
        all_chunks.extend(res.chunks)
        char_count = sum(len(s.text) for s in doc.sections)
        print(
            f"   • [{doc.file_type.upper()}] {doc.document_name} "
            f"({len(doc.sections)} sections/pages, {char_count:,} ký tự) ➔ {len(res.chunks)} chunks"
        )

    print(f"🧩 Tổng số đoạn văn bản (chunks) được tạo: {len(all_chunks):,}")
    return all_chunks


def train_from_manifest(
    manifest_path: Path,
    settings: Settings,
) -> list[DocumentChunk]:
    """Nạp tài liệu thông qua file manifest JSON."""
    ingestion = DocumentIngestionService(settings)
    print(f"\n📋 Đang nạp dataset theo manifest: {manifest_path.resolve()}...")
    loaded_manifest = load_dataset_manifest(manifest_path)
    all_chunks: list[DocumentChunk] = []

    for entry in loaded_manifest.manifest.documents:
        if entry.document_type in {"food_composition_table", "bmi_classification_table"}:
            continue
        print(f"   • Đang xử lý: {entry.document_id} ({entry.file})...")
        result = ingestion.ingest_manifest_document(loaded_manifest, entry.document_id)
        all_chunks.extend(result.chunks)
        print(f"     ➔ {len(result.chunks)} chunks")

    # Bảng structured được index theo dòng để nhánh RAG cũng truy xuất được cùng dữ liệu.
    structured_corpus = build_structured_chunks(
        loaded_manifest,
        database_path=settings.structured_database_path,
    )
    all_chunks.extend(structured_corpus.chunks)
    for document_id in structured_corpus.document_ids:
        document_chunks = sum(
            1
            for chunk in structured_corpus.chunks
            if chunk.metadata.document_id == document_id
        )
        print(f"   • Bảng structured {document_id} ➔ {document_chunks} chunks")

    print(f"🧩 Tổng số chunks từ manifest: {len(all_chunks):,}")
    return all_chunks


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Huấn luyện / Nạp tài liệu mới vào Chatbot (Vector Indexing)."
    )
    group = parser.add_mutually_exclusive_group()
    group.add_argument(
        "--folder",
        type=Path,
        default=None,
        help="Đường dẫn thư mục chứa tài liệu PDF. Mặc định là data/raw/medlineplus/pdf nếu không truyền gì.",
    )
    group.add_argument(
        "--manifest",
        type=Path,
        default=None,
        help="Đường dẫn file manifest JSON nếu muốn nạp theo cấu trúc manifest.",
    )
    parser.add_argument(
        "--reset",
        action="store_true",
        help="Xóa sạch dữ liệu vector store cũ trước khi nạp mới.",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Chỉ quét, bóc tách và tạo chunks để kiểm tra mà không ghi vào vector DB.",
    )
    parser.add_argument(
        "--chunk-size",
        type=int,
        default=None,
        help="Độ dài tối đa mỗi chunk (mặc định theo cấu hình: 800 ký tự).",
    )
    parser.add_argument(
        "--chunk-overlap",
        type=int,
        default=None,
        help="Độ gối đầu giữa các chunks (mặc định theo cấu hình: 100 ký tự).",
    )

    args = parser.parse_args()
    settings = load_settings()

    # Override chunk settings nếu có
    if args.chunk_size:
        settings.chunk_size = args.chunk_size
    if args.chunk_overlap:
        settings.chunk_overlap = args.chunk_overlap

    print("=" * 65)
    print("🤖 CHƯƠNG TRÌNH NẠP DỮ LIỆU & HUẤN LUYỆN CHATBOT (TRAIN BOT)")
    print("=" * 65)

    target_folder = args.folder
    if not args.manifest and not args.folder:
        target_folder = Path("data/raw/medlineplus/pdf")

    if args.reset and not args.dry_run:
        reset_vector_store(settings.chroma_persist_directory)

    # 1. Bóc tách tài liệu và tạo chunks
    if args.manifest:
        if not args.manifest.is_file():
            print(f"❌ File manifest không tồn tại: {args.manifest}", file=sys.stderr)
            return 1
        chunks = train_from_manifest(args.manifest, settings)
    else:
        if not target_folder.is_dir():
            print(f"❌ Thư mục không tồn tại: {target_folder}", file=sys.stderr)
            return 1
        chunks = train_from_folder(target_folder, settings)

    if not chunks:
        print("⚠️  Không tìm thấy đoạn văn bản hợp lệ nào để lập chỉ mục!")
        return 0

    if args.dry_run:
        print(f"\n🔍 [DRY-RUN] Hoàn tất kiểm thử bóc tách: Tạo thành công {len(chunks)} chunks.")
        return 0

    # 2. Tạo embeddings và ghi vào ChromaDB
    print(f"\n🧠 Đang khởi tạo mô hình Embedding ({settings.embedding_model})...")
    try:
        embeddings = OllamaEmbeddingService.from_settings(settings)
        embeddings.validate_local_model()
    except (EmbeddingProviderError, EmbeddingModelNotAvailableError, EmbeddingError) as exc:
        print(f"\n❌ LỖI KẾT NỐI MÔ HÌNH EMBEDDING: {exc}")
        print("\n💡 HƯỚNG DẪN KHẮC PHỤC:")
        print("   1. Hãy chắc chắn Ollama đang chạy: gõ lệnh `ollama serve` trong cửa sổ dòng lệnh.")
        print(f"   2. Tải mô hình embedding về máy: gõ lệnh `ollama pull {settings.embedding_model}`.")
        print("   (Bạn có thể chạy thử nghiệm trước với cờ `--dry-run` mà không cần bật Ollama).\n")
        return 1
    except Exception as exc:
        print(f"❌ Lỗi khởi tạo embedding: {exc}")
        return 1

    print("💾 Đang kết nối Chroma Vector Store...")
    store = ChromaVectorStore.from_settings(settings)
    current_count = store.count()
    print(f"   • Số vector hiện có trong DB: {current_count:,}")

    print(f"\n🚀 Đang vector hóa và lập chỉ mục {len(chunks):,} chunks...")
    indexer = IndexingService(
        embedding_service=embeddings,
        vector_store=store,
        embedding_batch_size=settings.embedding_batch_size,
    )
    started = time.perf_counter()
    stats = indexer.index(chunks)
    elapsed = time.perf_counter() - started

    print("\n" + "=" * 65)
    print("🎉 KẾT QUẢ HUẤN LUYỆN / LẬP CHỈ MỤC:")
    print("=" * 65)
    print(f"• Tổng số chunks xử lý : {stats.total_chunks}")
    print(f"• Chunks đã lập chỉ mục: {stats.indexed_chunks}")
    print(f"• Chunks bỏ qua (trùng): {stats.skipped_chunks}")
    print(f"• Chunks lỗi           : {stats.failed_chunks}")
    print(f"• Thời gian hoàn thành : {elapsed:.2f}s")
    print(f"• Tổng số vector trong kho: {store.count():,}")

    if stats.errors:
        print("\n⚠️ Một số lỗi xảy ra:")
        for err in stats.errors:
            print(f"   - {err}")

    print("\n✅ Huấn luyện hoàn tất! Chatbot đã sẵn sàng trả lời các câu hỏi về dữ liệu mới này.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
