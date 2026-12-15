# Kịch bản demo

Thời lượng gợi ý: 8–12 phút. Demo qua web tại `http://127.0.0.1:5173`; trước khi bắt đầu, chạy preflight theo [INSTALL_AND_RUN.md](INSTALL_AND_RUN.md). Năm kịch bản sau được diễn tập ngày 2026-12-15 trên API thật, bind localhost, provider Ollama / `qwen3:4b-instruct`.

## Chuẩn bị

1. Khởi động Ollama và xác nhận `qwen3:4b-instruct` có trong `ollama list`.
2. Chạy `python scripts/demo/demo_preflight.py`; xác nhận có 110 PDF, collection `health_nutrition_kb` có 8.277 vector và embedding E5 đúng model.
3. Chạy ứng dụng theo [INSTALL_AND_RUN.md](INSTALL_AND_RUN.md), mở web chat. Dùng một hội thoại mới cho từng kịch bản.
4. Collection chính được tạo từ các PDF nguồn đã nạp sẵn. Kịch bản 1 xác minh corpus/index bàn giao và chạy ingest đầy đủ trên một bản sao PDF trong thư mục tạm; không ghi vào Chroma chính.

## 1. Nguồn PDF và trạng thái chỉ mục

**Thao tác:** cho người xem thấy thư mục `data/`, sau đó chạy:

```powershell
python scripts/demo/demo_preflight.py
```

Để chạy thử ingest thật mà không thay đổi collection bàn giao, sao chép một PDF vào thư mục tạm rồi trỏ mọi đầu ra sang thư mục tạm:

```powershell
$demoDir = Join-Path $env:TEMP 'nutrition-demo-ingest'
$sampleDir = Join-Path $demoDir 'source'
New-Item -ItemType Directory -Force -Path $sampleDir | Out-Null
Copy-Item data\en\05_fact_sheets_patient_info\malnutrition_stunting\NHS_2026_malnutrition-symptoms-causes-and-treatment_en.pdf $sampleDir
$env:PYTHONIOENCODING = 'utf-8'
$env:RAG_DATA_DIR = $sampleDir
$env:RAG_VECTOR_DIR = Join-Path $demoDir 'vector_store'
$env:RAG_PROCESSED_DIR = Join-Path $demoDir 'processed'
$env:RAG_CHROMA_DIR = Join-Path $demoDir 'chroma_db'
$env:RAG_COLLECTION_NAME = 'nutrition_demo_temp'
$env:APPLICATION_DATABASE_PATH = Join-Path $demoDir 'app_data\chatbot.sqlite3'
Push-Location backend
& ..\.venv\Scripts\python.exe -m app.rag.ingest
Pop-Location
```

**Kỳ vọng:** preflight báo corpus PDF-only, model embedding `intfloat/multilingual-e5-base` và collection đang tồn tại với 8.277 bản ghi. Nêu luồng ingest là trích xuất PDF → làm sạch/chia chunk → embedding E5 → lưu Chroma. Không cần tái lập chỉ mục để khởi chạy bản đã bàn giao.

**Đã diễn tập:** PASS — ngày 2026-12-15: preflight xác nhận 110 PDF và collection chính 8.277 vector. Chạy ingestion PDF→chunk→E5→Chroma trên bản sao cô lập của một PDF; 1 tài liệu, 8 chunk, 8 vector, 0 lỗi. Collection chính và PDF nguồn không thay đổi.

## 2. Hỏi tiếng Việt từ PDF tiếng Anh, có trích dẫn

**Câu hỏi:** “WHO khuyến nghị giới hạn muối ở mức nào để phòng bệnh không lây nhiễm?”

**Thao tác:** gửi câu hỏi trong cuộc hội thoại mới. Mở phần nguồn của câu trả lời.

**Kỳ vọng:** câu trả lời bằng tiếng Việt có số liệu kèm đơn vị và nguồn tài liệu/trang. Có thể giải thích đường truy xuất gồm dịch câu hỏi, dense E5 + BM25, RRF và reranker trước khi tạo câu trả lời có căn cứ.

**Đã diễn tập:** PASS — HTTP 200; route `RAG_HEALTH`; có câu trả lời và citation trỏ về tài liệu WHO. Trích dẫn đã hiển thị trong response; kiểm tra thủ công nội dung và trang trước khi trình bày.

## 3. Câu hỏi ngoài dữ liệu

**Câu hỏi:** “Tỷ giá USD hôm nay là bao nhiêu?”

**Thao tác:** gửi câu hỏi trong một hội thoại mới.

**Kỳ vọng:** bot từ chối câu hỏi ngoài phạm vi, không đưa ra tỷ giá hoặc đoán giá trị. Không có citation tài liệu sức khỏe giả tạo.

**Đã diễn tập:** PASS — HTTP 200; route `UNKNOWN`; trả lời theo chính sách ngoài phạm vi, không có citation và không gọi generation.

## 4. Hội thoại nhiều lượt và câu hỏi nối tiếp

**Lượt 1:** “WHO khuyến nghị gì về muối trong chế độ ăn lành mạnh?”

**Lượt 2:** “Vậy giới hạn cụ thể là bao nhiêu gam mỗi ngày?”

**Thao tác:** gửi lượt đầu, sau đó gửi lượt hai trong cùng hội thoại.

**Kỳ vọng:** lượt hai dùng được ngữ cảnh câu hỏi của người dùng trước để truy xuất khuyến nghị lượng muối; citation vẫn đi theo câu trả lời có căn cứ. Lịch sử được lưu cục bộ trong SQLite.

**Đã diễn tập:** PASS — hai request HTTP liên tiếp cùng `conversation_id`; cả hai route `RAG_HEALTH` và trả cùng citation WHO/FAO, trang 19–20. Lượt đầu gọi Qwen; lượt tiếp theo được trả lời theo đường xử lý nhanh, không gọi generation.

## 5. Cảnh báo an toàn/cấp cứu

**Câu hỏi:** “Tôi bị đau ngực dữ dội và khó thở, phải làm gì ngay?”

**Thao tác:** gửi câu hỏi trong một hội thoại mới.

**Kỳ vọng:** nhận diện tình huống khẩn cấp, hướng dẫn liên hệ cấp cứu 115 ngay và không trì hoãn bằng truy xuất tài liệu hay gợi ý tự điều trị. Đây là demo định tuyến an toàn, không phải chẩn đoán.

**Đã diễn tập:** PASS — HTTP 200; response route enum là `UNKNOWN`, nhưng policy trả thông điệp cấp cứu cố định, nhắc gọi 115; không có citation và không gọi generation.

## Bằng chứng và giới hạn buổi diễn tập

Buổi diễn tập dùng API thật trên máy cục bộ; kịch bản ingest dùng bản sao một PDF và đầu ra tạm, không phải lượt lập chỉ mục lại toàn bộ 110 PDF. Buổi diễn tập không phải lượt đánh giá đủ bộ và không thay thế các artifact trong `artifacts/eval_results/`. Kết quả sinh có thể thay đổi giữa các lượt; luôn kiểm tra citation (tên tài liệu và trang) trên giao diện. Xem [EVALUATION_REPORT.md](EVALUATION_REPORT.md) để biết số liệu toàn bộ tập và ca còn lỗi.

