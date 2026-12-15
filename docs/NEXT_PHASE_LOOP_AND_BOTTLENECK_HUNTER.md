# Kế hoạch Đóng mốc Tuần 14 (Rework Loop & Bottleneck Hunter)

> [!IMPORTANT]
> **Tài liệu kế hoạch/checkpoint lịch sử (2026-12-11 → 2026-12-14).** Các trạng thái "chưa đạt", "chưa có artifact", "chưa nghiệm thu" và số liệu bên dưới phản ánh từng thời điểm lập/checkpoint, **không phải trạng thái hiện hành**. Kết quả sau cùng ngày 2026-12-15 (Qwen `qwen3:4b-instruct`, gold đã sửa 9 ca retrieval + 2 ca answer/e2e theo `eval/GOLD_CHANGELOG.md`, repo sạch tại `da1a079`) nằm ở [W14_CLOSURE_REPORT.md](file:///d:/ChatBotTuVanDinhDuongVaSucKhoe/docs/W14_CLOSURE_REPORT.md): Recall@5 **100,00% (51/51)**, Faithfulness **1,0 (26/27, phủ 96,30%)**, Citation Accuracy **96,15% (25/26)**, Refusal Accuracy **96,97% (32/33)**, E2E HTTP **27/29**, pytest backend **910 passed, 10 skipped**, Playwright `w15_playwright_e2e.json` **13/13** (đo 2026-12-15T03:17:25Z trước fix6). Còn mở: Gemini chưa đo lại sau 2026-12-12; 3 tài liệu Tuần 15 chưa tạo; chưa diễn tập demo; còn 3 ca answer và 2 ca E2E chưa hoàn hảo.

## Định nghĩa nhãn `evidence_sufficiency`

Trong kết quả `evaluate_answers.py`, `failure_causes` là phân loại sau khi
advisor đã trả lời; nhãn **không phải log xác nhận cổng runtime sufficiency đã
chặn**. Evaluator gắn `evidence_sufficiency` khi câu answerable bị từ chối ở
đúng route kỳ vọng, hoặc khi câu unanswerable không bị từ chối ở đúng route kỳ
vọng. Muốn kết luận cổng runtime nào chặn, phải đọc `sufficiency_reason` của
advisor (`insufficient_evidence_support`, `below_reranker_threshold`, v.v.) từ
trace chẩn đoán; không suy ra điều đó chỉ từ nhãn evaluator.

## Quy ước telemetry P3

- `diagnose_case.py --retrieval-only` chạy retrieval/sufficiency không gọi
  answer generator; `--output` lưu checkpoint nguyên tử, `--resume` chỉ chấp nhận
  đúng dataset hash/provider/model/run mode, bỏ qua ca đã đo thành công và thử
  lại ca chưa đo thành công (`CHUA DO` hoặc `ERROR`).
  HTTP 429 khi dịch được ghi cờ riêng, không được tính là phép đo đầy đủ.
- `retrieval.branches` lưu rank/score theo nhánh dense/BM25; `rrf_ranked` lưu
  RRF score và thành phần đóng góp; `final_top_k` lưu doc/page, RRF score và
  rerank score sau hợp nhất. Trace còn lưu truy vấn đã rewrite, bản dịch,
  expansion thực tế, embedding, collection và cờ cấu hình.
- `sufficiency` lưu lý do runtime, `EvidenceItem.relevance_score` được so với
  `MIN_SEMANTIC_SUPPORT_SCORE` (0.72), rerank score và ngưỡng nếu được bật.
  Relevance thường là RRF nhưng exact-phrase hits được gán score `1.0` và
  `rerank_score=10.0` (điểm ưu tiên cố định, không phải điểm cross-encoder);
  kiểm tra reason để biết nhánh semantic có thực sự được xét hay không.
  `RERANKER_SCORE_THRESHOLD = null` nghĩa là cổng reranker threshold không áp
  dụng; không có nghĩa reranker bị tắt.
- `provider_model_attestation` của E2E tách provider/model được chọn trong
  `model_id` request khỏi provider/model trả về bởi generation. Từ chối cố định
  lưu lựa chọn request, nhưng actual generation provider/model vẫn null và
  không được tính là đã attested.
- Chế độ trace là opt-in; regression tests so sánh nguyên kết quả retrieval khi
  bật/tắt trace để bảo đảm không đổi ranking hoặc đầu ra.

## Bổ sung xác nhận P1 và chẩn đoán P2 — 2026-12-13

- Môi trường đo: Python 3.12.13; Ollama 0.40.21 / `qwen3:4b-instruct`; Gemini `gemini-3.5-flash-lite`. TASKS trước đây ghi Gemini 3.1; đã đồng bộ tài liệu, không đổi runtime model.
- Artifact retrieval P1 cho thấy Qwen `46/54 = 85,19%`, Gemini `29/54 = 53,70%`. Có **19** câu Gemini miss/Qwen hit và **2** câu theo chiều ngược lại; mức chênh tổng là 17 câu. Vì vậy “17 câu Gemini miss/Qwen hit” là sai nếu hiểu là số ca bất đồng thô.
- Faithfulness P1 chấm 12/34 câu trả lời Qwen (**độ phủ 35,29%**) và 20/34 Gemini (**độ phủ 58,82%**); điểm lần lượt 74,76% và 85,00%. Refusal Accuracy lần lượt 16/40 (40%) và 24/40 (60%).
- `task16_retrieval_*_p1.json` lưu truy vấn trước dịch (sau rewrite), kết quả top-5 và cấu hình model embedding/collection, nhưng **không lưu bản dịch truy vấn, nhánh expansion thực tế hoặc cờ reranker theo từng run**. Không thể quy nguyên nhân 19 ca cho dịch/BM25/E5 hay cấu hình chỉ từ artifact hiện có.
- `diagnose_case.py` chạy đủ 22 ca Qwen. Trong lần tái hiện P2, 21 ca vượt sufficiency bằng hỗ trợ từ vựng/ngữ nghĩa; `ans-025` vẫn bị `insufficient_evidence_support` dù trang gold có trong top-5. Đây là tái hiện hiện tại, không thay thế kết quả P1. Gemini bị HTTP 429 ngay ca đầu; per-case diagnostic Gemini **CHƯA ĐO**.
- Đo lại riêng `e2e-019`, `e2e-025`, `e2e-027` lưu tại `artifacts/eval_results/task17_e2e_gemini_retry3_p2.json`: `e2e-019` vẫn 429 sau 2 retry/120 giây; `e2e-025` và `e2e-027` HTTP 200 nhưng đều false refusal; chỉ `e2e-027` attested provider/model. Không gộp vào artifact 30 ca P1.
- Gold review đề xuất 40 answer + 30 E2E nằm ở `gold_review.md`; chưa sửa `eval/`. Đề xuất loại/sửa chỉ được áp dụng sau khi người dùng duyệt.

## Checkpoint P3 telemetry — 2026-12-13

- Không có lựa chọn duyệt gold cụ thể; answer/E2E/retrieval datasets vẫn là gold v1. Không tạo gold-v2 KPI hoặc sửa bất kỳ file nào trong `eval/`.
- Qwen trace đo đủ 19/19 ca Gemini-miss/Qwen-hit. `expanded_lexical_support` cho qua 19/19; semantic threshold 0.72 được xét 0/19 và `RERANKER_SCORE_THRESHOLD=null` vô hiệu hóa riêng cổng reranker threshold.
- Gemini trace chạy tuần tự; sau pause/retry 60 giây, chỉ 6/19 ca có bản dịch và retrieval đầy đủ; 13/19 giữ `CHUA DO` vì `AdvisorRateLimitError`/HTTP 429. Trên 6 ca đủ đo, semantic threshold được xét 0/6 và cả 6 qua lexical support.
- Cấu hình embedding/collection và retrieval flags khớp giữa hai trace; provider/model dịch khác theo pin. Các 429 không phải bằng chứng rằng embedding hoặc ranking bị cấu hình sai.
- Phân loại có bằng chứng hiện tại: 3 ca P1 miss không tái hiện trong Gemini P3 (`ret-004`, `ret-005`, `ret-006`); 3 ca có mismatch gold trực tiếp (`ret-017`, `ret-020`, `ret-029`); 13 ca còn lại chưa gán nguyên nhân vì translation quota. Chi tiết từng ca ở `artifacts/eval_results/report_p3.md`; đề xuất rà gold ở `retrieval_gold_review.md`.
- Thay đổi telemetry không can thiệp ranking/answer; regression tests so kết quả retrieval bật/tắt diagnostics. Lỗi instrumentation phân loại typed `AdvisorRateLimitError` thành `ERROR` đã được sửa và tái hiện bằng test trước/sau.
- Lát đề xuất duy nhất cho P4: tách query translator dùng chung, được pin độc lập với provider sinh đáp án; chỉ thử trên `eval/retrieval_questions_dev.json` trước khi dùng retrieval eval làm holdout. Chưa thực hiện.

## Checkpoint 2026-12-12 sau TASK-016/TASK-017 implementation

### TASK-016 — trí triển khai và số đo cuối hiện trạng

- Đã thêm canonical extractive answer cho 5 nhóm fact có cú pháp nguồn rõ: muối, đường tự do, rau/trái cây, chất béo, carbohydrate.
- Đã thêm attestation provider/model cho E2E HTTP.
- Qwen 40 ca: routing `0.95`, fact coverage `0.117647`, citation `0.333333`, refusal `0.475`, Faithfulness `0.391667`, 0 hallucination.
- Gemini 40 ca: routing `0.95`, fact coverage `0.264706`, citation `0.4375`, refusal `0.65`, Faithfulness `0.461364`, 0 hallucination, 4 execution_error do 429/provider.
- Artifact: `artifacts/eval_results/task16_answer_qwen_after.json`, `task16_answer_gemini_after.json`, `task16_judge_qwen_after.json`, `task16_judge_gemini_after.json`, `task16_compare_after.json`.
- **Verdict:** implementation/script/comparator tồn tại; các cổng `Faithfulness/Citation/Refusal ≥ 90%` chưa đạt.

### TASK-017 — triển khai và số đo cuối hiện trạng

- Formal E2E Ollama 30 ca: `http_completion=1.0`, routing=`1.0`, citation=`0.633333`, refusal=`0.766667`, false_refusals=`7`, pass=`10/30`.
- Formal E2E Gemini 30 ca: `http_completion=1.0`, routing=`1.0`, citation=`0.700000`, refusal=`0.700000`, false_refusals=`9`, pass=`7/30`, 0 HTTP/provider error.
- Artifact: `artifacts/eval_results/task17_e2e_qwen_30_after.json`, `task17_e2e_gemini_30_after.json`.
- Regressions: backend `839 passed, 10 skipped, 0 failed`; frontend `32 passed`; Vite build thành công.
- **Verdict:** không được gắn PASS/ĐẠT KPI cho TASK-017 khi citation/refusal và passed_cases còn dưới ngưỡng yêu cầu.

## Checkpoint 2026-12-12 sau patch feedback cụ thể

### Mục tiêu của lát sửa vừa hoàn thành

- Xử lý một nguyên nhân tại LangGraph: khi `validate_rag_answer()` từ chối giá trị cụ thể hoặc đơn vị sai, vòng retry phải nhận thông điệp có tên giá trị/đơn vị bị bác bỏ thay vì chỉ nhận feedback chung.
- Không nới `ConcreteValueValidationError`, không tăng số lần retry và không thay trần chất lượng.

### Files đã sửa trong lát này

| File | Thay đổi | Trạng thái |
| :--- | :--- | :--- |
| `backend/app/services/advisor/validation.py` | Ngoại lệ từ chối giá trị cụ thể giờ kèm danh sách giá trị/cặp số–đơn vị không có trong evidence. | Đã implement |
| `backend/app/services/advisor/graph.py` | Tại `MalformedAdvisorResponseError`, retry feedback dùng `str(exc)` cộng hướng dẫn sửa có kiểm soát. | Đã implement |
| `backend/tests/advisor/test_langgraph_workflow.py` | Thêm test graph: lần retry thứ hai phải chứa `500 mcg` trong evidence context sau khi validator chặn. | Đã pass |

### Xác minh đã chạy

- Test riêng: `1 passed`.
- Advisor/validation: `30 passed`.
- Evaluation refusal/citation: `21 passed`.
- Hồi quy backend toàn bộ: `836 passed, 10 skipped, 0 failed` trong `141.42 s`.
- Frontend: `32 passed, 0 failed`; `npm run build` thành công, 445 modules.
- HTTP 10 ca trên backend cổng 8001: `0 HTTP errors`, `provider_failures = 0`, `passed_cases = 1/10`.
- Số liệu HTTP mới: `routing_accuracy = 1.00`, `citation_validity = 0.80`, `citation_validity_on_answered = 0.60`, `citation_document_match = 1.00`, `citation_page_match = 0.60`, `refusal_accuracy = 0.50`, `false_refusals = 5`, `rag_required_fact_coverage = 0.30`.
- Artifact: `artifacts/eval_results/w14_checkpoint_feedback_e2e.json`.
- Server 8001 đã dừng; cổng 8000 không bị đụng; 8000 và Ollama 11434 vẫn có tiến trình riêng.

### Kết luận lát hiện tại

- Patch xác nhận hoạt động ở unit test và không làm hỏng hồi quy backend/frontend.
- Patch **không đạt endpoint E2E**: vẫn còn 9/10 ca fail, 5 false refusals và citation page match chỉ `0.60`.
- Artifact đo thực tế cho `provider = ollama` trên các case, dù cấu hình evaluator ghi `expected_provider = gemini` và `expected_model = gemini-3.5-flash-lite`. Vì vậy số HTTP này chỉ là cấu hình Ollama thực tế trên checkout; không được ghi là “Gemini đạt X”.
- Không có bằng chứng mới cho thấy feedback cụ thể đã cải thiện cổng tuần 14. Không nên lặp lại chỉ sửa prompt/retry; điểm ngẽn tiếp theo là retrieval/trang/câu nối tiếp và cơ chế false refusal.

### Việc agent tiếp theo nên làm

1. Mở `artifacts/eval_results/w14_checkpoint_feedback_e2e.json` và phân loại từng ca theo `actual provider`, `sources`, `failure_causes`, `citation_*`, `refused`.
2. Ưu tiên chẩn đoán 5 ca `fixed_message` trong artifact; xác nhận `e2e-038`, `e2e-005`, `e2e-031` và các ca còn lại là retrieval/sufficiency hay model behavior.
3. Trước khi edit retrieval, chạy một test chẩn đoán tái lập từng câu với output trang truy xuất/selected sources. Dùng `scripts/eval/diagnose_case.py` nếu phù hợp.
4. Chỉ sửa một lát retrieval/citation gate sau khi có câu lỗi cụ thể; giữ `dev` để tune, giữ `eval` làm holdout.
5. Chỉ chạy lại 10 ca HTTP trong một session riêng sau khi provider thực tế đã được cố định rõ, rồi mới mở rộng tới ≥40 ca.

### Tiến độ endpoint sau checkpoint

| Chỉ tiêu | Before gần nhất | Sau lát hiện tại | Trạng thái |
| :--- | ---: | ---: | :--- |
| Hồi quy backend | `835 passed` | `836 passed` | Đạt |
| Frontend | `32 passed` | `32 passed` | Đạt |
| Recall@5 | `0.851852` với Ollama chạy | Chưa chạy lại | Chưa final |
| Faithfulness | `~0.51–0.63` | Chưa chấm lại | Chưa đạt |
| Citation Accuracy | `0.40` trên answered trước W2d | HTTP mới `0.60` trên answered | Chưa đạt |
| Refusal Accuracy | `0.50` | `0.50` | Chưa đạt |
| E2E pass | `1/10` | `1/10` | Chưa đạt |


**Ngày cập nhật:** 2026-12-12  
**Phạm vi:** Chỉ hoàn tất 3 hạng mục còn dang dở của Tuần 14 (`TASK-008`, `TASK-016`, `TASK-017` trong [TASKS.md](file:///d:/ChatBotTuVanDinhDuongVaSucKhoe/docs/TASKS.md) & [planRoute.md](file:///d:/ChatBotTuVanDinhDuongVaSucKhoe/planRoute.md)), **không thực hiện `TASK-018` (Tuần 15)**.

## Checkpoint 2026-12-12

- **TASK-008:** đạt endpoint retrieval. `Recall@5 = 87.037%` (47/54), `MRR = 0.665741`, `nDCG@5 = 0.723149` trong `artifacts/eval_results/retrieval_eval_w14_curated.json`.
- **Kiểm thử tự động:** backend `809 passed, 10 skipped, 0 failed`; frontend `32/32 passed`; `npm run build` thành công.
- **TASK-017:** chạy lại 10 case Gemini qua HTTP thực. Kết quả trong `artifacts/eval_results/e2e_gemini_w14_verify2.json`: `routing_accuracy = 80%`, `citation_validity = 20%`, `refusal_accuracy = 60%`, `rag_required_fact_coverage = 30%`, `2` lỗi HTTP 429, `1/10` case pass. Provider/schema đúng; chưa đạt endpoint citation/refusal.
- **TASK-016:** artifact so sánh mới xác nhận cả 2 provider còn ở mức Faithfulness thấp; chưa đủ bằng chứng để tuyên bố đạt 90%.

**Kết luận checkpoint:** chưa nghiệm thu 100% Tuần 14. Chặn còn lại là chất lượng citation/refusal E2E, quota provider 429, và Faithfulness ≥ 90%; không áp dụng nới trần validation hoặc làm giả số liệu.

---

## 1. Hiện trạng đã kiểm chứng (2026-12-11)

### Đã hoàn thành (14/17 tasks + kiểm thử phần mềm xanh)
- **Tasks hoàn thành:** `TASK-001` → `TASK-007`, `TASK-009` → `TASK-015` (PDF table extract + `<= 512` token, metadata v2, Hybrid E5 + BM25 + Query Translation + RRF, Contextual Rewriter, Prompt Injection guard, `ollama_num_ctx` + unit validation, Self-Verification, SQLite v3, UI citations/badges, LangGraph 8-node workflow).
- **Kiểm thử tự động hiện tại:**
  - Backend `.\.venv\Scripts\python.exe -m pytest -q`: **808 passed, 10 skipped, 0 failed**.
  - Frontend `node --test tests/*.test.js`: **32 passed, 0 failed**; `npm run build`: **thành công**.
  - Playwright UI (`scripts/verification/e2e_chat_ui.py`): **13/13 PASS, 0 console error**.

### Chưa hoàn tất hoàn toàn (3/17 tasks — Điểm nghẽn chặn sang Tuần 15)

| Task | Hiện trạng thực đo | Endpoint mong ước (Tuần 14) | Điểm nghẽn gốc rễ đã xác định |
| :--- | :--- | :--- | :--- |
| **`TASK-008`** | `Recall@5 = 83.3%` (`45/54`), MRR `0.6503`, nDCG@5 `0.7014` ([retrieval_eval_exact.json](file:///d:/ChatBotTuVanDinhDuongVaSucKhoe/artifacts/eval_results/retrieval_eval_exact.json)) | **`Recall@5 ≥ 85%`** | Thiếu `9` ca (`ret-011/012/013/022/028/031/032/035/066`), chủ yếu do ground truth hẹp (1 tài liệu vàng trong khi nhiều tài liệu WHO/FAO cùng trả lời) hoặc thiếu query expansion / chunk anchor. |
| **`TASK-016`** | `faithfulness = 0.387`, `answer_relevance = 0.116` trên Qwen ([ragas_deepeval_qwen.json](file:///d:/ChatBotTuVanDinhDuongVaSucKhoe/artifacts/eval_results/ragas_deepeval_qwen.json)); **chưa có artifact so sánh Qwen vs Gemini** | **`Faithfulness ≥ 90%`** & có artifact [qwen_vs_gemini.json](file:///d:/ChatBotTuVanDinhDuongVaSucKhoe/artifacts/eval_results/qwen_vs_gemini.json) (đủ 40 câu cho cả 2 model) | (1) Chưa chạy `evaluate_answers.py` & `evaluate_ragas_deepeval.py` cho Gemini rồi chạy `compare_qwen_vs_gemini.py`. (2) Faithfulness thấp do 25/34 ca dùng tài liệu khác tài liệu vàng, câu recovery hoặc judge/entailment bị lệch nguồn. |
| **`TASK-017`** | `e2e_qwen_answerable_full.json`: `http_completion_rate = 1.0`, `routing_accuracy = 1.0`, `refusal_accuracy = 1.0`, `false_refusals = 0`, **nhưng** `citation_validity = 0.30`, `rag_required_fact_coverage = 0.125` | **`Citation Accuracy ≥ 90%`**, **`Refusal Accuracy ≥ 90%`**, `0` lỗi transport/leakage | (1) **10/13 ca ground truth sai** (`002/037/038/005/010/014/017/018/025/031` trong `eval/answer_questions.json` & `eval/e2e_demo_questions.json`) chưa curate lại. (2) Generation tự quy đổi đơn vị (`5 g → 2000 mg`) hoặc thêm năm metadata (`2020–2025`) ngoài chunk `content`, bị validator chặn thành `GENERATION_RECOVERY_MESSAGE`. (3) Lệch cấu hình `expected_provider` khi đo HTTP (`e2e-007`). |

---

## 2. Vòng lặp Rework Chuẩn (Diagnose → Fix → Test & Eval → Check Endpoint)

Mỗi vòng lặp thực hiện tuần tự; **nếu chưa đạt ngưỡng ở bước Check Endpoint thì quay lại bước Diagnose tìm điểm nghẽn tiếp theo, tuyệt đối không hạ tiêu chí validator hoặc làm giả số liệu**.

### Vòng 1 — Curate Dataset `eval/` & Sửa Generation/Citation (`TASK-017`)
1. **Diagnose & Curate:**
   - Kiểm tra 10 ca lỗi ground truth (`002/037/038/005/010/014/017/018/025/031`) trong `eval/answer_questions.json` và `eval/e2e_demo_questions.json` (đối chiếu trực tiếp với `artifacts/vector_store/processed/chunks.jsonl`).
   - Sửa lại `expected_fact`, `expected_document`, `expected_page` sao cho có **trích dẫn nguyên văn (quote) và đúng trang** trong `chunks.jsonl`.
   - Chạy `.\.venv\Scripts\python.exe scripts/data/validate_eval_dataset.py` đảm bảo pass 100%.
2. **Fix Generation & Citation (giữ nguyên độ chặt của validator số liệu):**
   - Trong `backend/app/services/advisor/prompts.py` (và/hoặc bước citation/draft repair): cấm LLM tự quy đổi đơn vị ngoài văn bản (vd `5 g` sang `2000 mg`) và cấm chèn năm xuất bản từ metadata nếu năm đó không có trong `content` của chunk (hoặc đưa dòng header nguồn nhất quán vào phạm vi đối chiếu hợp lệ nếu đúng là metadata của chunk được trích dẫn).
   - Xử lý trường hợp `e2e-025` (bị false refusal dù chunk nguồn có so sánh protein động vật/đậu nành/ngũ cốc).
   - Đảm bảo `evaluate_e2e.py` truyền/đọc đúng `provider` đang chạy trên server để không lệch `expected_provider`.
3. **Test & Eval:**
   - Chạy `pytest backend/tests/advisor/ backend/tests/evaluation/ -q`.
   - Khởi động server thật và chạy `evaluate_e2e.py` (lưu artifact mới vào `artifacts/eval_results/`).
4. **Check Endpoint:** `citation_validity ≥ 0.90`, `refusal_accuracy ≥ 0.90`, `routing_accuracy == 1.0`, `false_refusals == 0`. Nếu chưa đạt → đọc các ca fail trong artifact mới → quay lại bước 1.

### Vòng 2 — Nâng `Recall@5` từ `83.3%` lên `≥ 85%` (`TASK-008`)
1. **Diagnose:**
   - Đọc chi tiết `9` ca trượt (`ret-011/012/013/022/028/031/032/035/066`) trong `artifacts/eval_results/retrieval_eval_exact.json` và `eval/retrieval_questions.json`.
   - Phân loại: (a) ground truth chỉ ghi 1 `doc_id` nhưng có tài liệu WHO/FAO khác cũng trả lời chính xác (cập nhật `acceptable_documents` nếu hợp lệ dựa trên `chunks.jsonl`), hay (b) thiếu từ khóa/cụm chính xác trong `query_expansion.py` hoặc bị reranker đẩy xuống.
2. **Fix & Tune trên `dev`:**
   - Mọi tinh chỉnh `query_expansion.py` / `reranker` / `hybrid_search` phải kiểm chứng trên `eval/retrieval_questions_dev.json` trước (không leak tập `eval`).
3. **Test & Eval:**
   - Chạy `.\.venv\Scripts\python.exe scripts/eval/evaluate_retrieval.py --output artifacts/eval_results/retrieval_eval_final.json`.
4. **Check Endpoint:** `recall_at_5 >= 0.85`. Nếu chưa đạt → phân tích lại các ca miss còn lại và lặp.

### Vòng 3 — Đạt `Faithfulness ≥ 90%` & So sánh Qwen vs Gemini (`TASK-016`)
1. **Diagnose:**
   - Kiểm tra nguyên nhân `faithfulness = 0.387` và `answer_relevance = 0.116` trong `artifacts/eval_results/ragas_deepeval_qwen.json`: tách tỷ lệ lỗi do retrieval sai tài liệu, do câu trả lời `GENERATION_RECOVERY_MESSAGE`, hay do prompt judge của `evaluate_ragas_deepeval.py`.
2. **Fix & Run Both Providers:**
   - Sau khi Vòng 1 & Vòng 2 ổn định, chạy `evaluate_answers.py` cho **Qwen** (`$env:LLM_PROVIDER="ollama"` → `artifacts/eval_results/answer_qwen_final.json`) và **Gemini** (`$env:LLM_PROVIDER="gemini"` → `artifacts/eval_results/answer_gemini_final.json`) — lưu ý `evaluate_answers.py` nhận provider qua biến môi trường `LLM_PROVIDER`, không có cờ `--provider`.
   - Chạy `evaluate_ragas_deepeval.py` cho cả Qwen và Gemini.
   - Chạy `.\.venv\Scripts\python.exe scripts/eval/compare_qwen_vs_gemini.py --qwen-answers artifacts/eval_results/answer_qwen_final.json --gemini-answers artifacts/eval_results/answer_gemini_final.json --retrieval artifacts/eval_results/retrieval_eval_final.json --output artifacts/eval_results/qwen_vs_gemini.json`.
3. **Check Endpoint:** `Faithfulness ≥ 0.90`, có đủ artifact so sánh Qwen vs Gemini và kiểm tra thủ công mẫu thuật ngữ/đơn vị. Nếu chưa đạt → quay lại phân tích ca fail và sửa.

### Vòng 4 — Cổng Nghiệm thu Toàn hệ thống (Final Gate)
1. Chạy `.\.venv\Scripts\python.exe -m pytest -q` → `0 failed`.
2. Chạy `.\.venv\Scripts\python.exe scripts/data/validate_eval_dataset.py` và `check_data_policy.py`.
3. Chạy trong `frontend/`: `node --test tests/*.test.js` (`0 failed`) và `npm run build`.
4. Chạy Playwright `scripts/verification/e2e_chat_ui.py` trên server thật → `13/13 PASS`, `0 console error`.
5. Cập nhật lại bảng trạng thái trong [docs/TASKS.md](file:///d:/ChatBotTuVanDinhDuongVaSucKhoe/docs/TASKS.md) khớp **100%** với các artifact mới nhất.

---

## 3. Prompt chuẩn để giao cho AI thực hiện Rework Loop

```text
Hãy đọc `AGENTS.md`, `planRoute.md`, `docs/TASKS.md` và `docs/NEXT_PHASE_LOOP_AND_BOTTLENECK_HUNTER.md`.
Nhiệm vụ của bạn là hoàn tất 100% các hạng mục còn dang dở của Tuần 14 (`TASK-008`, `TASK-016`, `TASK-017` — KHÔNG làm `TASK-018` của Tuần 15) theo đúng cơ chế Rework Loop:

[Chẩn đoán điểm nghẽn từ artifact/log -> Sửa code/curate dataset -> Chạy test & eval thật -> Kiểm tra ngưỡng Endpoint]
Nếu chưa đạt ngưỡng Endpoint thì TIẾP TỤC LẶP (tìm điểm nghẽn mới, khắc phục, chạy lại test/eval) cho đến khi đạt hoặc xác minh được giới hạn không thể vượt qua mà không làm giả số liệu.

Quy tắc bắt buộc:
1. Chỉ dùng pipeline active `backend/app/rag/` và collection `health_nutrition_kb` (`intfloat/multilingual-e5-base`). Không sửa/xóa PDF trong `data/`.
2. Không nới lỏng validator số liệu/đơn vị, không xóa assertion test, không làm giả hoặc làm tròn số liệu eval.
3. Thực hiện tuần tự 4 vòng:
   - Vòng 1 (`TASK-017`): Curate 10 ca ground truth sai (`002/037/038/005/010/014/017/018/025/031`) trong `eval/answer_questions.json` & `eval/e2e_demo_questions.json` khớp `chunks.jsonl`; sửa lỗi generation tự thêm năm metadata/quy đổi đơn vị ngoài chunk và xử lý false refusal `e2e-025`; chạy `evaluate_e2e.py` đạt `citation_validity >= 0.90`, `refusal_accuracy >= 0.90`, `routing_accuracy == 1.0`.
   - Vòng 2 (`TASK-008`): Phân tích 9 ca miss (`ret-011/012/013/022/028/031/032/035/066`), tinh chỉnh trên `eval/retrieval_questions_dev.json` rồi chạy `evaluate_retrieval.py` trên `eval/retrieval_questions.json` để đạt `Recall@5 >= 85%`.
   - Vòng 3 (`TASK-016`): Chẩn đoán điểm nghẽn `faithfulness = 0.387` trong `ragas_deepeval_qwen.json`, khắc phục, sau đó chạy `evaluate_answers.py` + `evaluate_ragas_deepeval.py` cho cả Qwen và Gemini, rồi chạy `scripts/eval/compare_qwen_vs_gemini.py` xuất `artifacts/eval_results/qwen_vs_gemini.json` (đạt `Faithfulness >= 90%`).
   - Vòng 4 (Final Gate): Chạy `pytest -q`, `validate_eval_dataset.py`, `frontend` tests + `npm run build`, và Playwright `e2e_chat_ui.py` trên server thật; cập nhật `docs/TASKS.md` khớp 100% artifact thực tế.

Ở CUỐI CÙNG câu trả lời, BẮT BUỘC có mục **"Tóm tắt Đánh giá Endpoint Tuần 14"** gồm:
- Bảng đối chiếu từng chỉ tiêu (Recall@5 >= 85%, Faithfulness >= 90%, Citation Accuracy >= 90%, Refusal Accuracy >= 90%, Qwen vs Gemini artifact, Pytest/Frontend/Playwright E2E) kèm số liệu Before -> After và đường dẫn artifact thật.
- Kết luận rõ ràng: **ĐÃ ĐẠT ENDPOINT MONG ƯỚC ĐỂ SANG TUẦN 15** hay **CHƯA ĐẠT** (nếu chưa đạt, ghi rõ điểm nghẽn cuối cùng còn lại).
```
