# Gói mã nguồn

Thư mục này chứa mã nguồn trợ lý tư vấn, các tệp PDF làm nguồn tri thức và chỉ mục ChromaDB đã dựng sẵn. Gói không kèm môi trường Python, `node_modules`, bản dựng giao diện, thông tin đăng nhập cá nhân hay bộ nhớ đệm mô hình E5.

## Thành phần dự án

- `backend/`, `frontend/`: mã nguồn và kiểm thử cho phần máy chủ và giao diện ứng dụng.
- `data/`: các tệp PDF nguồn, được giữ theo thư mục ngôn ngữ và chủ đề ban đầu.
- `artifacts/vector_store/chroma_db/`: cơ sở dữ liệu ChromaDB dùng cho quy trình RAG từ PDF.
- `artifacts/ingestion_data/`: dữ liệu sinh ra từ quy trình nhập riêng dành cho nguồn web/tài liệu.
- `config/`: chính sách tư vấn và an toàn.
- `scripts/`: công cụ bảo trì, nhập dữ liệu, đánh giá và xác minh.
- `requirements.txt`, `frontend/package-lock.json`: danh sách thư viện cần cài cho phần máy chủ và giao diện.
- `.env.example`: tệp mẫu cấu hình; hãy tạo `.env` riêng trên máy và không đưa khóa bí mật lên GitHub.

## Quy trình truy xuất PDF

1. `backend/app/rag/ingest.py` tìm các tệp PDF trong `data/`.
2. `backend/app/rag/pdf_extract.py` dùng PyMuPDF (`pymupdf`) để trích xuất văn bản theo từng trang và `pypdf` để đọc thông tin trong PDF.
3. `backend/app/rag/chunker.py` chia văn bản thành các đoạn, đồng thời giữ lại số trang và thông tin nguồn.
4. `backend/app/rag/vectorstore.py` dùng Sentence Transformers với mô hình `intfloat/multilingual-e5-base` trên CPU để tạo véc-tơ đa ngôn ngữ đã chuẩn hóa. Văn bản tài liệu được thêm tiền tố `passage: `; câu truy vấn được thêm tiền tố `query: `.
5. ChromaDB lưu véc-tơ, nội dung đoạn và siêu dữ liệu tại `artifacts/vector_store/chroma_db/`, trong bộ sưu tập `health_nutrition_kb`. Chỉ mục được tạo từ PDF trong `data/`. Khi chạy ứng dụng, mô hình E5 tương ứng cũng cần có sẵn để mã hóa câu hỏi trước khi tìm kiếm.

Chỉ mục ChromaDB được đưa kèm nên không cần dựng lại khi cài đặt lần đầu. Mô hình E5 không được đóng gói; Sentence Transformers sẽ tải mô hình khi dùng lần đầu nếu máy chưa có bản lưu cục bộ. Bộ sưu tập `health_nutrition_kb` đã được xác minh có 8.277 vector từ các PDF trong `data/`, khớp 8.277 chunk trong `artifacts/vector_store/processed/chunks.jsonl`, với siêu dữ liệu xác nhận mô hình `intfloat/multilingual-e5-base`. Bộ sưu tập cũ không được dùng trong chỉ mục này.

## Luồng xử lý câu hỏi

Yêu cầu `POST /api/chat` đi vào ứng dụng qua `backend/app/api/`. Các dịch vụ trò chuyện và tư vấn thực hiện kiểm tra chính sách, sức khỏe và an toàn trước khi tìm kiếm PDF trong ChromaDB. Ứng dụng chỉ trả lời khi bằng chứng truy xuất được đủ tin cậy; câu hỏi không được tài liệu hỗ trợ sẽ nhận phản hồi an toàn. Câu trả lời được đối chiếu với bằng chứng và kèm trích dẫn từ siêu dữ liệu PDF. Khi người dùng chọn gợi ý Cấp độ 2, phạm vi truy xuất được giới hạn vào PDF gắn với gợi ý đó.

## Lịch sử hội thoại

Lần gọi `POST /api/chat` thành công đầu tiên tạo một hội thoại trong SQLite cục bộ và trả về `conversation_id`. Gửi mã này trong các yêu cầu tiếp theo để tiếp tục hội thoại; ứng dụng nạp số tin nhắn gần nhất theo cấu hình `CONVERSATION_HISTORY_LIMIT` cùng tóm tắt các lượt cũ hơn. Tóm tắt có thể giữ nguyên trích đoạn hồ sơ do người dùng nêu rõ (ví dụ chế độ ăn hoặc dị ứng), không biến câu trả lời của trợ lý thành dữ kiện người dùng.

Yêu cầu ghi nhớ hồ sơ sẽ được xác nhận là ngữ cảnh của cuộc trò chuyện hiện tại. Một số câu hỏi hẹp để nhắc lại dữ kiện người dùng đã nêu (dị ứng, chế độ ăn chay, tuổi, lịch tập gym hoặc lịch đi bộ) được trả lời từ lịch sử/tóm tắt hội thoại, không gọi RAG và không gắn citation tài liệu. Bot không suy rộng dị ứng sang thực phẩm khác, cũng không suy ra người ăn chay có hoặc không dùng trứng/sữa. Các câu hỏi cần kiến thức hoặc lời khuyên sức khỏe vẫn phải qua chính sách an toàn, truy xuất PDF, kiểm tra độ đầy đủ của bằng chứng và trích dẫn. Bộ nhớ dài hạn trong bảng `memories` chưa tự động thu thập hay nạp vào hội thoại; tùy chọn này mặc định tắt.

Câu hỏi nối tiếp về bữa ăn, khẩu phần hoặc hoạt động sau ăn có thể giữ lại ngữ cảnh liên quan đã nêu. Câu hỏi không liên quan không nên kế thừa tình trạng sức khỏe cũ. Nội dung trả lời trước đó của trợ lý không được xem là bằng chứng do người dùng cung cấp.

Tin nhắn hội thoại và nhật ký trò chuyện được lưu trong cùng một giao dịch để tránh lưu dở dang nếu có lỗi. Phần máy chủ cung cấp các API `POST /api/conversations`, `GET /api/conversations`, `GET /api/conversations/{conversation_id}`, `PATCH /api/conversations/{conversation_id}` (đổi tên), `DELETE /api/conversations/{conversation_id}` (xóa vĩnh viễn) và `DELETE /api/conversations` (xóa toàn bộ). Thao tác xóa không thể hoàn tác; xóa toàn bộ vẫn giữ danh mục tài liệu cục bộ. Dữ liệu hội thoại chỉ nằm trên máy đang chạy ứng dụng.

Ứng dụng giữ ID hội thoại đang mở trong `sessionStorage` của tab và khôi phục lịch sử SQLite khi tải lại trang hoặc khởi động lại giao diện trong cùng tab. Đóng tab sẽ kết thúc trạng thái đang mở; hội thoại đã lưu vẫn có thể tiếp tục từ danh sách lịch sử. Chọn **Cuộc trò chuyện mới** mở một phiên trống mà không xóa lịch sử SQLite. Chọn **Xóa toàn bộ lịch sử** trong menu lịch sử để xóa các hội thoại đã lưu; ứng dụng sẽ yêu cầu xác nhận trước khi thực hiện.

## Cài đặt trên Windows

### Yêu cầu

- Windows 10 hoặc Windows 11 và Git.
- Python 3.12; đây là phiên bản đã được kiểm tra với dự án.
- Node.js 20.19 trở lên hoặc 22.12 trở lên, kèm npm.
- Một trong hai nhà cung cấp tạo câu trả lời: Ollama chạy cục bộ (mặc định) hoặc khóa API Gemini.
- Kết nối Internet để cài thư viện và tải các mô hình E5, xếp hạng lại khi dùng lần đầu.

### Tải mã nguồn và cài phần máy chủ

Mở PowerShell, chạy các lệnh sau. Nếu đã có thư mục mã nguồn, bỏ qua bước sao chép kho mã và chuyển vào thư mục dự án.

```powershell
git clone https://github.com/tienspz/ChatbotTuVanSucKhoe-DinhDuong.git
Set-Location ChatbotTuVanSucKhoe-DinhDuong
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install --upgrade pip
.\.venv\Scripts\python.exe -m pip install torch==2.15.0+cpu --index-url https://download.pytorch.org/whl/cpu
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
if (!(Test-Path .env)) { Copy-Item .env.example .env }
```

PyTorch CPU phải được cài từ kho gói cài đặt chính thức trước các thư viện còn lại; chỉ dùng PyPI sẽ không tìm thấy bản `torch==2.15.0+cpu` mà dự án ghim. Giữ nguyên cấu trúc thư mục vì phần máy chủ tìm `data/`, `config/` và ChromaDB theo đường dẫn tương đối với thư mục gốc dự án.

### Cấu hình mô hình trả lời

Ollama là lựa chọn mặc định. Cài Ollama từ [trang tải Ollama](https://ollama.com/download), sau đó tải mô hình được cấu hình trong `.env.example`:

```powershell
ollama pull qwen3:4b-instruct
```

Lệnh chạy ứng dụng sẽ tự khởi động `ollama serve` nếu Ollama chưa chạy và `.env` đang chọn Ollama. Nếu muốn dùng Gemini thay cho Ollama để tạo câu trả lời, mở `.env`, đặt `LLM_PROVIDER=gemini` và điền khóa vào `GEMINI_API_KEY`. Có thể tạo khóa trong [Google AI Studio](https://aistudio.google.com/apikey). Giữ khóa API trong `.env` riêng tư; không đưa khóa lên GitHub. Truy xuất tài liệu và các mô hình tạo véc-tơ vẫn chạy cục bộ.

Tính năng dịch câu hỏi sang ngôn ngữ còn lại được bật mặc định và vẫn dùng Ollama, kể cả khi `LLM_PROVIDER=gemini`. Mô hình dịch được chọn bằng `QUERY_TRANSLATION_MODEL` (mặc định `qwen3:4b-instruct`); bản dịch được lưu đệm trong SQLite tại `_kb_workspace/cache/`. Khi dùng Gemini, hãy khởi động Ollama trong một cửa sổ PowerShell riêng bằng lệnh `ollama serve` trước khi chạy ứng dụng. Nếu không muốn dùng Ollama cho dịch câu hỏi, đặt `RAG_QUERY_TRANSLATION_ENABLED=false` trong `.env`; việc tắt dịch có thể làm giảm chất lượng tìm kiếm với câu hỏi khác ngôn ngữ tài liệu. Chỉ đặt `RAG_EVALUATION_MODE=true` khi chạy đánh giá cần ghi nhận lỗi dịch là trường hợp chưa đo được, thay vì tìm kiếm bằng câu chưa dịch.

### Cài giao diện và khởi chạy

Từ thư mục gốc dự án, cài thư viện giao diện và khởi động ứng dụng:

```powershell
Push-Location frontend
npm ci
if (!(Test-Path .env.local)) { Copy-Item .env.example .env.local }
npm run dev
```

Lệnh `npm run dev` khởi chạy phần máy chủ và giao diện; mặc định phần máy chủ dùng cổng `8000`, giao diện dùng cổng `5173`. Mở ứng dụng tại <http://127.0.0.1:5173>. Giữ cửa sổ PowerShell đang chạy để ứng dụng hoạt động; nhấn `Ctrl+C` để dừng.

Nếu cổng `8000` đang có phần máy chủ cũ hoặc không tương thích, chương trình khởi chạy sẽ dừng và yêu cầu bạn tắt tiến trình đó trước khi chạy lại. Đường dẫn đến cơ sở dữ liệu hội thoại cục bộ không phụ thuộc thư mục hiện hành trong PowerShell, tránh tải nhầm lịch sử từ một bản phần mềm khác.

### Kiểm thử

Chạy các lệnh sau từ thư mục gốc dự án; các lệnh kiểm thử và dựng giao diện được chạy trong thư mục `frontend/`:

```powershell
.\.venv\Scripts\python.exe -m pytest
Push-Location frontend
npm test
npm run build
Pop-Location
```

## Dựng lại chỉ mục PDF

Chỉ cần làm bước này nếu muốn tạo lại chỉ mục từ các PDF. Sau khi cài thư viện và có kết nối Internet để tải mô hình E5, chạy từ thư mục gốc:

```powershell
Push-Location backend
& ..\.venv\Scripts\python.exe -m app.rag.ingest
Pop-Location
```

Việc lập chỉ mục lại sẽ thay đổi ChromaDB đã bàn giao và các tệp sinh ra trong `artifacts/vector_store/`; hãy sao lưu trước nếu cần giữ bản chỉ mục hiện tại. Chatbot không dùng CSV hay cơ sở dữ liệu dinh dưỡng có cấu trúc. Lịch sử ứng dụng và trò chuyện trên máy cá nhân không được chuyển giao.

## Trạng thái kiểm chứng gần nhất (2026-12-15)

- Dữ liệu và chỉ mục: 110 PDF trong `data/`, 8.277 chunk (`artifacts/vector_store/processed/chunks.jsonl`), 8.277 vector trong `health_nutrition_kb`; `token_count` lớn nhất 480, không có chunk vượt 512 token; 0 trường metadata bắt buộc bị thiếu (xem `docs/W14_CLOSURE_REPORT.md` mục 2 và `artifacts/audit/week14_data_audit.json` lịch sử 2026-12-12).
- Các số đo dưới đây chạy trên nhánh Ollama/Qwen (`qwen3:4b-instruct`) ngày 2026-12-15: checkout làm việc dựa trên `875e4e7`, sau đó được commit trong `8c55b46` (13:34 +0700); trạng thái sạch được ghi nhận tại `da1a079`.
  - Truy xuất 70 câu (51 câu trả lời được): Recall@5 100,00% (51/51), MRR 0,783333, nDCG@5 0,844596, Fact Recall@5 0,937908 — `artifacts/eval_results/w15_retrieval_eval_fix3.json`.
  - Answer 33 câu: routing 1,0; fact coverage 0,925926; citation accuracy 96,15% (25/26); refusal accuracy 96,97% (32/33); 0 hallucination, 0 execution error; 1 false refusal (`ans-005`) — `artifacts/eval_results/w15_answer_qwen_fix6.json`.
  - Judge Ollama: Faithfulness 1,0 trên 26/27 ca (độ phủ 96,30%); Answer Relevance 0,406991 — `artifacts/eval_results/w15_judge_qwen_fix6.json`.
  - E2E HTTP 29 câu: 27/29 pass; citation đúng trên ca có trả lời 100%; refusal 96,55%; 0 lỗi HTTP; còn `e2e-005` và `e2e-014` fail — `artifacts/eval_results/w15_e2e_qwen_fix6.json` (script trả exit 1 vì còn 2 ca fail; artifact vẫn ghi đủ 29 ca).
- Hồi quy: pytest backend 910 passed, 10 skipped, 0 failed (2026-12-15); frontend 32 passed và `npm run build` thành công (đo 2026-12-12, không chạy lại trong phiên chốt 2026-12-15); Playwright 13/13 PASS, `ok=true`, 0 console error — `artifacts/eval_results/w15_playwright_e2e.json` (đo 2026-12-15T03:17:25Z, trước lần sửa fix6 và không chạy lại sau fix6).
- Điểm còn mở: Gemini chưa được đo lại sau 2026-12-12; số truy xuất đo khi nhánh dịch VI→EN qua Ollama bật và chưa đo lại nhánh tắt dịch; `RERANKER_SCORE_THRESHOLD` trong các artifact ngày 2026-12-15 là `null` (`.env.example` hiện ghi `-3.834312`, chưa có artifact đo lại); còn 3 ca answer chưa hoàn hảo (`ans-005`, `ans-019`, `ans-063`); gold đã sửa 9 ca retrieval và 2 ca answer/e2e theo `eval/GOLD_CHANGELOG.md`.
- Tài liệu và demo Tuần 15: xem [hướng dẫn cài đặt](docs/INSTALL_AND_RUN.md), [kịch bản demo](docs/DEMO_SCRIPT.md) và [báo cáo đánh giá](docs/EVALUATION_REPORT.md). Năm luồng được diễn tập trên backend thật tại localhost ngày 2026-12-15; luồng ingest lập chỉ mục một bản sao PDF vào Chroma tạm, không ghi vào collection bàn giao. Chi tiết số đo và điểm mở xem `docs/W14_CLOSURE_REPORT.md`; biên bản `docs/W14_ACCEPTANCE_AUDIT.md` giữ số đo lịch sử ngày 2026-12-12.

## Tài liệu dành cho tác nhân lập trình

Trước khi sửa mã RAG, định tuyến yêu cầu hoặc quy trình tác nhân, hãy đọc `AGENTS.md`, thư mục `.agents/skills/` và các tài liệu kế hoạch, thiết kế trong `docs/`, gồm `docs/AUDIT.md`, `docs/REQ.md`, `docs/SPEC.md` và `docs/TASKS.md`.

## Hybrid Retrieval, Agent Workflow và đánh giá

Pipeline RAG đang dùng nằm trong `backend/app/rag/`. Câu hỏi được tìm bằng dense retrieval trên embedding E5 và BM25, sau đó trộn thứ hạng bằng Reciprocal Rank Fusion (RRF, `k=60`) và xếp hạng lại bằng `cross-encoder/mmarco-mMiniLMv2-L12-H384-v1`. Với câu hỏi tiếng Việt và tài liệu tiếng Anh, hệ thống dịch câu hỏi qua Ollama trước khi tìm; embedding của kho vẫn là `intfloat/multilingual-e5-base`. Không trộn vector từ model khác vào collection `health_nutrition_kb`.

`backend/app/services/advisor/graph.py` điều phối luồng LangGraph: phân loại/rà soát an toàn, viết lại câu hỏi nối tiếp, truy xuất, tạo câu trả lời và kiểm chứng. Tool truy xuất được giới hạn theo allowlist; các câu ngoài phạm vi, yêu cầu kê thuốc hoặc tình huống khẩn cấp được chuyển theo chính sách thay vì đi thẳng tới sinh câu trả lời.

Các bộ dữ liệu đánh giá nằm trong `eval/`; lệnh tái lập và cách đọc chỉ số được ghi tại [docs/EVALUATION_REPORT.md](docs/EVALUATION_REPORT.md). Hướng dẫn cài đặt, chạy ứng dụng và diễn tập demo: [docs/INSTALL_AND_RUN.md](docs/INSTALL_AND_RUN.md), [docs/DEMO_SCRIPT.md](docs/DEMO_SCRIPT.md). Artifact là bằng chứng cho một lần chạy cụ thể; khi đối chiếu, luôn xem model, ngày đo, số ca và cấu hình đi kèm.
