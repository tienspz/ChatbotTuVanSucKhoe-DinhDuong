# Cài đặt và chạy

Hướng dẫn chạy bản phát triển cục bộ trên Windows 10/11. Các lệnh dùng PowerShell và giả định bạn đang ở thư mục gốc của repository.

## Yêu cầu

- Git, Python 3.12 và Node.js 20.19+ hoặc 22.12+ (kèm npm).
- Ollama cài cục bộ và model `qwen3:4b-instruct`, hoặc tài khoản Google AI Studio với Gemini API key.
- Internet để cài dependencies và tải các model cần thiết lần đầu.
- Repository có sẵn `data/` và `artifacts/vector_store/chroma_db/`. Kho vector hiện dùng collection `health_nutrition_kb` với embedding `intfloat/multilingual-e5-base`.

## Tải mã và cài backend

```powershell
git clone https://github.com/tienspz/ChatbotTuVanSucKhoe-DinhDuong.git
Set-Location ChatbotTuVanSucKhoe-DinhDuong
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install --upgrade pip
.\.venv\Scripts\python.exe -m pip install torch==2.15.0+cpu --index-url https://download.pytorch.org/whl/cpu
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
if (!(Test-Path .env)) { Copy-Item .env.example .env }
```

PyTorch CPU được ghim riêng trong cấu hình dự án; cài từ index PyTorch trước khi cài requirements. Giữ nguyên cấu trúc thư mục vì backend tìm PDF, policy và Chroma theo đường dẫn tương đối tới repository.

## Cấu hình model trả lời

Mặc định dùng Ollama. Cài Ollama, sau đó tải model:

```powershell
ollama pull qwen3:4b-instruct
```

Các giá trị mặc định tương ứng là `LLM_PROVIDER=ollama` và `LLM_MODEL=qwen3:4b-instruct`. Nếu dùng Gemini, mở `.env`, đặt `LLM_PROVIDER=gemini` và điền `GEMINI_API_KEY`. Không đưa `.env` hoặc API key lên Git. Truy xuất PDF vẫn chạy cục bộ; dịch câu hỏi Việt–Anh mặc định dùng Ollama, do đó cần Ollama hoạt động kể cả khi model tạo câu trả lời là Gemini. Đặt `RAG_QUERY_TRANSLATION_ENABLED=false` để tắt dịch; điều này có thể làm giảm khả năng tìm câu tiếng Việt trong tài liệu tiếng Anh.

## Kiểm tra cấu hình và dữ liệu có sẵn

Từ thư mục gốc:

```powershell
.\.venv\Scripts\python.exe scripts\demo\demo_preflight.py
```

Preflight kiểm tra dependencies, cấu hình provider, model cache, PDF và collection hiện có; nó không tải model, tạo embedding hoặc lập chỉ mục. Nếu collection chưa có, hãy xem mục **Dựng lại chỉ mục PDF** bên dưới.

## Cài frontend và chạy ứng dụng

Mở một cửa sổ PowerShell ở thư mục gốc:

```powershell
Push-Location frontend
npm ci
if (!(Test-Path .env.local)) { Copy-Item .env.example .env.local }
npm run dev
```

Lệnh Vite cũng khởi chạy backend theo cấu hình dự án. Mặc định backend dùng cổng `8000`, frontend dùng `5173`. Mở <http://127.0.0.1:5173> và giữ cửa sổ đang chạy. Nhấn `Ctrl+C` để dừng. Nếu cổng backend đã được một tiến trình khác sử dụng, dừng tiến trình đó rồi chạy lại.

## Chạy riêng backend

Khi cần backend độc lập (ví dụ để thử API hoặc chạy Playwright), từ thư mục gốc:

```powershell
.\.venv\Scripts\python.exe -m uvicorn app.main:app --app-dir backend --host 127.0.0.1 --port 8000
```

Sau đó chạy frontend trong một cửa sổ khác:

```powershell
Push-Location frontend
npm run dev
```

## Kiểm tra tự động

```powershell
.\.venv\Scripts\python.exe -m pytest
Push-Location frontend
npm test
npm run build
Pop-Location
```

## Dựng lại chỉ mục PDF (chỉ khi cần)

Không cần chạy bước này khi clone nếu repository đã có ChromaDB. Khi chủ động dựng lại, từ thư mục gốc:

```powershell
Push-Location backend
& ..\.venv\Scripts\python.exe -m app.rag.ingest
Pop-Location
```

Lệnh ingestion cập nhật các file sinh ra trong `artifacts/vector_store/` và collection Chroma. Nó không phải dry-run; sao lưu artifacts cần giữ trước khi chạy. Giữ nguyên các PDF nguồn trong `data/`. Không ghi vector bằng embedding khác `intfloat/multilingual-e5-base` vào collection `health_nutrition_kb`.

## Khắc phục nhanh

- **Preflight báo thiếu Chroma:** xác minh đã clone đủ repository và đang chạy lệnh từ thư mục gốc; chỉ ingestion khi thực sự cần tạo lại index.
- **Lỗi Ollama/model:** chạy `ollama serve` trong cửa sổ riêng và kiểm tra `ollama list`; tải `qwen3:4b-instruct` nếu đang dùng model này.
- **Gemini lỗi xác thực:** kiểm tra `LLM_PROVIDER`, `GEMINI_API_KEY` trong `.env`; không dán key vào log hoặc tài liệu.
- **Lỗi tìm kiếm đa ngôn ngữ khi dùng Gemini:** dịch câu hỏi vẫn cần Ollama và `QUERY_TRANSLATION_MODEL` đã cài.
- **Frontend không kết nối backend:** kiểm tra cổng `8000`, giá trị `VITE_API_BASE_URL` trong `frontend/.env.local` và cấu hình CORS trong `.env`.

