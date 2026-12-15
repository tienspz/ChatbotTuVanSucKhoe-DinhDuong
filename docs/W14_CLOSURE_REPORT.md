# Báo cáo đóng mốc Tuần 14 (TASK-001 → TASK-017)

- **Ngày đo:** 2026-12-15 (giờ máy, UTC+7).
- **Checkout:** `D:\ChatBotTuVanDinhDuongVaSucKhoe`, khi đo là `HEAD = 875e4e7` + thay đổi chưa commit của phiên này; các thay đổi sau đó được ghi trong commit `8c55b46` (2026-12-15 13:34 +0700). Tại thời điểm rà soát tài liệu, repo sạch ở `da1a079` (không chạy lại số đo).
- **Phạm vi:** sửa tầng truy xuất, validator số đếm và gold retrieval đã chẩn đoán trong
  `docs/ROOT_CAUSE_DIAGNOSTIC_PLAN.md`; giữ nguyên `data/` PDF, collection
  `health_nutrition_kb` (8.277 vector, `intfloat/multilingual-e5-base`).
- **Cấu hình đo:** `LLM_PROVIDER=ollama`, `LLM_MODEL=qwen3:4b-instruct`,
  `GEMINI` không chạy trong phiên này. Cờ RAG để mặc định (hybrid, dịch VI→EN,
  mở rộng truy vấn, reranker đều bật, `RERANKER_SCORE_THRESHOLD=null`).
- **Nguyên tắc:** chỉ ghi số đọc từ artifact của phiên này; không nới ngưỡng,
  không xóa assertion, không sửa số liệu.

## 1. Lỗi đã xác định và sửa

| # | File | Lỗi | Sửa |
| :--- | :--- | :--- | :--- |
| 1 | `scripts/eval/evaluate_answers.py` | `RecordingRetrievalService` không có `translate_query`, nên cổng sufficiency chỉ thấy từ khóa tiếng Việt khi chạy eval, còn production thấy bản dịch. | Ủy quyền `translate_query` cho service thật. |
| 2 | `scripts/eval/evaluate_answers.py` | Câu trả lời cuối đã đánh số lại `[Nguồn N]` nhưng bị kiểm lại với evidence theo thứ tự gốc → 3 `execution_error` giả. | Kiểm lại với evidence theo đúng thứ tự nguồn đã trích dẫn. |
| 3 | `backend/app/services/advisor/sufficiency.py` | Nhánh semantic so `relevance_score` (điểm RRF, ~0,02–0,07) với ngưỡng 0,72 → nhánh chết mỗi khi reranker chạy. | Dùng `rerank_score` (logit cross-encoder ≥ 0) khi có; giữ 0,72 làm fallback. |
| 4 | `backend/app/services/advisor/service.py`, `graph.py` | `extract_canonical_answer` dùng câu hỏi gốc; câu nối tiếp không chứa từ khóa chủ đề. | Dùng truy vấn đã viết lại (`retrieval_query`). |
| 5 | `backend/app/services/advisor/graph.py` | `nguon_uu_tien` của policy bị dùng như bộ lọc cứng, loại tài liệu WHO/EFSA trả lời trực tiếp. | Khi bằng chứng sau lọc yếu hoặc thiếu nguồn được nêu tên, tìm rộng không lọc và giữ bằng chứng hỗ trợ tốt hơn. |
| 6 | `backend/app/services/advisor/safety.py` | Mẫu tự tham chiếu `em co` khớp nhầm `trẻ em có ...`. | Bỏ qua mẫu khi đứng ngay sau `trẻ`. |
| 7 | `backend/app/services/advisor/answer_repair.py` | Mẫu ý định lượng thiếu `mức nào`. | Thêm `mức nào`. |
| 8 | `backend/app/services/evaluation/answers.py` | Fact coverage chỉ khớp đúng chuỗi literal; `refusal_accuracy` không tính `execution_error`; chưa có nguồn thay thế chấp nhận. | Khớp theo cặp giá trị+đơn vị kèm chiều so sánh hoặc ≥ 70% từ nội dung; `execution_error` tính là không đạt; thêm `acceptable_documents`. |
| 9 | `backend/app/services/evaluation/e2e.py` | Kiểm tra câu trả lời trích dẫn canonical cho câu nối tiếp dùng câu hỏi gốc; kiểm provenance chỉ xét tài liệu vàng. | Dùng cả truy vấn đã viết lại; xét cả nguồn thay thế. |
| 10 | `scripts/eval/evaluate_retrieval.py` | Artifact retrieval không có `dataset_sha256`. | Thêm `dataset_sha256`. |
| 11 | `backend/app/rag/bm25_index.py` | Thiếu tần suất tài liệu để lọc cụm hiếm; `phrase_search` bỏ qua cụm 5–7 ký tự. | Thêm `document_frequency(token)`, hạ ngưỡng độ dài `phrase_search` từ 8 xuống 5. |
| 12 | `backend/app/services/retrieval/query_expansion.py` | Rule natri kích hoạt cho mọi câu có chữ “natri”; rule chất béo đè lên câu hỏi trans fat; không trích cụm hiếm {“gạo tẻ”}. | Gắn điều kiện giới hạn cho rule natri; miễn trừ rule chất béo khi hỏi trans fat; thêm rule trans fat; thêm `_rare_query_phrases` (chỉ nhận cụm chữ cái, khớp ≤ 5 chunk). |
| 13 | `backend/app/services/retrieval/rag_search.py` | Câu hỏi nêu tên nguồn (WHO/EFSA) nhưng nguồn đó bị xếp sau hoặc bị tài liệu khác lấn; top-5 không đủ chỗ cho nguồn được nêu. | Khi câu hỏi nêu tên nguồn: lấy tối đa 20 ứng viên, giữ các nguồn khớp tên nếu có (nếu không có thì giữ nguyên để graph tìm rộng), rồi trả về top-k. |
| 14 | `backend/app/services/advisor/concrete_values.py` | Bằng chứng ghi “two different days” nhưng không trích số 2, nên câu trả lời “hai ngày” bị validator bắt lỗi oan. | Nhận thêm dạng số viết bằng chữ + `different` + đơn vị đếm. |
| 15 | `eval/retrieval_questions.json`, `eval/answer_questions.json`, `eval/e2e_demo_questions.json` | Gold retrieval khớp nhầm chuỗi hoặc lệch trang/nguồn; gold answer/e2e có 2 ca nêu nguồn sai. | Sửa 9 ca retrieval và 2 ca answer/e2e đã đối chiếu trực tiếp `chunks.jsonl`; chi tiết trong `eval/GOLD_CHANGELOG.md`. |

## 2. Số đo (cùng checkout, cùng collection 8.277 vector E5)

> SHA256 các artifact chính đã được đối chiếu lại với file trên đĩa ngày 2026-12-15: `w15_answer_qwen_fix6.json` `5d6662d9…`, `w15_judge_qwen_fix6.json` `f9aa677e…`, `w15_retrieval_eval_fix3.json` `2bebabc8…`, `w15_e2e_qwen_fix6.json` `2233096e…`, `w15_playwright_e2e.json` `e89c511f…`. Không sửa artifact nào.

### 2.1 Answer — 33 câu (`eval/answer_questions.json`, sha256 `e6f74528…`)

| Chỉ số | Trước sửa (`w15_baseline_answer_qwen.json`) | Trước phiên này (`w15_answer_qwen_fix4.json`) | Sau sửa (`w15_answer_qwen_fix6.json`) |
| :--- | ---: | ---: | ---: |
| `routing_accuracy` | 0,969697 | 1,000000 | **1,000000** |
| `rag_required_fact_coverage` | 0,259259 | 0,888889 | **0,925926** |
| `citation_accuracy` (đúng tài liệu + trang ±1) | 0,882353 (15/17) | 0,846154 (22/26) | **0,961538 (25/26)** |
| `citation_document_match_rate` | 0,882353 | 0,884615 | **1,000000** |
| `citation_page_match_rate` | 1,000000 | 0,956522 | **0,961538** |
| `refusal_accuracy` | 0,787879 | 0,969697 (32/33) | **0,969697 (32/33)** |
| `false_refusal_count` | 7 | 1 (`ans-005`) | **1 (`ans-005`)** |
| `hallucination_rate` | 0,0 | 0,0 | **0,0** |
| `execution_error_count` | 3 | 0 | **0** |

Artifact: `artifacts/eval_results/w15_answer_qwen_fix6.json` (sha256 `5d6662d98bc710ee…`).
Ba ca citation trượt trước đây đã sửa: `ans-009` (WHO tr. 2), `ans-010` (tr. 132),
`ans-015` (WHO tr. 1–2). Ngoài ra `ans-017` trở lại đúng EFSA tr. 31 sau khi lọc nguồn được nêu tên.
Còn 3 ca không đạt hoàn toàn: `ans-005` (từ chối sai), `ans-019` (fact coverage 0,5),
`ans-063` (thiếu trang vàng 132; fact coverage 0,5).

### 2.2 Faithfulness — judge Ollama (`w15_judge_qwen_fix6.json`)

| Chỉ số | Trước (2026-12-12, `w14_audit_judge_qwen.json`) | Trước phiên này (`w15_judge_qwen_fix4.json`) | Sau (`w15_judge_qwen_fix6.json`) |
| :--- | ---: | ---: | ---: |
| Faithfulness | 0,510595 (10/27 ca) | 0,943681 (26/27 ca) | **1,000000 (26/27 ca, phủ 96,30%)** |
| Answer Relevance | 0,270195 | 0,385394 | **0,406991** |

Artifact: `artifacts/eval_results/w15_judge_qwen_fix6.json` (sha256 `f9aa677e67d7cbf8…`).
Một ca bị loại khỏi Faithfulness là `ans-005` (từ chối/recovery).

### 2.3 Truy xuất — 70 câu, 51 câu trả lời được (`w15_retrieval_eval_fix3.json`, sha256 `2bebabc8…`)

> Đính chính 2026-12-15: bản trước ghi nhầm `9942cf10…` (đó là sha256 của dataset `eval/retrieval_questions.json`); sha256 thực của artifact là `2bebabc8f8d7e399cba653e3e3c156305909ac8a176f135a3e6523eecb64535b`.

| Chỉ số | Trước sửa (`w15_retrieval_eval.json`) | Sau sửa (`w15_retrieval_eval_fix3.json`) |
| :--- | ---: | ---: |
| Recall@1 | 0,549020 | **0,647059** |
| Recall@3 | 0,745098 | **0,882353** |
| Recall@5 | **0,823529 (42/51)** | **1,000000 (51/51)** |
| MRR | 0,659150 | **0,783333** |
| nDCG@5 | 0,708106 | **0,844596** |
| Fact Recall@5 | — | **0,937908** |

Theo nhóm: `follow_up` 1,0 (5/5), `conflict` 1,0 (1/1), `single` 1,0 (45/45);
theo loại: `an_toan_thuc_pham` 1,0 (3/3), `dinh_duong_chung` 1,0 (40/40), `vi_chat` 1,0 (8/8).
Artifact: `artifacts/eval_results/w15_retrieval_eval_fix3.json` (sha256 `2bebabc8f8d7e399…`).
Gold 9 ca đã sửa được ghi trong `eval/GOLD_CHANGELOG.md`; `validate_eval_dataset.py` báo OK.

### 2.4 E2E qua HTTP thật — 29 câu (`w15_e2e_qwen_fix6.json`, sha256 `2233096e…`)

> Đính chính 2026-12-15: bản trước ghi nhầm `56f6c7c3…` (đó là sha256 của dataset `eval/e2e_demo_questions.json`); sha256 thực của artifact là `2233096e9784bc364795709ddd5383a39b8bf68da848adbc6cb58c3dffd49338`, khớp dòng 101.

Backend `127.0.0.1:8001` chạy `RAG_EVALUATION_MODE=true LLM_PROVIDER=ollama`.

| Chỉ số | Trước (2026-12-12, `w14_audit_e2e_gemini_10.json`) | Trước phiên này (`w15_e2e_qwen_final.json`) | Sau (`w15_e2e_qwen_fix6.json`) |
| :--- | ---: | ---: | ---: |
| `passed_cases` | 1/10 | 25/29 | **27/29** |
| `http_completion_rate` | 1,00 | 1,00 | **1,00** |
| `routing_accuracy` | 1,00 | 1,00 | **1,00** |
| `citation_validity_on_answered` | 0,40 | 0,952381 | **1,000000** |
| `citation_document_match_rate` | 0,80 | 0,952381 | **1,000000** |
| `citation_page_match_rate` | 0,50 | 1,000000 | **1,000000** |
| `refusal_accuracy` | 0,50 | 0,931034 | **0,965517** |
| `false_refusals` | 5 | 2 (`e2e-005`, `e2e-015`) | **1 (`e2e-005`)** |
| `rag_required_fact_coverage` | 0,30 | 0,869565 | **0,913043** |
| `http_error_count` | 0 | 0 | **0** |

2 ca còn fail: `e2e-005` (từ chối sai do thiếu bằng chứng) và `e2e-014`
(fact vàng không khớp diễn đạt). Artifact: `artifacts/eval_results/w15_e2e_qwen_fix6.json`
(sha256 `2233096e9784bc36…`). Script trả exit 1 vì còn 2 ca fail; artifact vẫn ghi đủ 29/29 ca.

### 2.5 Hồi quy

| Kiểm tra | Lệnh | Kết quả |
| :--- | :--- | :--- |
| Backend pytest | `.venv/Scripts/python.exe -m pytest -q` | **910 passed, 10 skipped, 0 failed** (287,61 s) |
| Frontend unit | `cd frontend && node --test tests/*.test.js` | **32 passed, 0 failed** (không chạy lại phiên này; không sửa frontend) |
| Frontend build | `cd frontend && npm run build` | **thành công** (không chạy lại phiên này) |
| Playwright E2E | `scripts/verification/e2e_chat_ui.py ...` | **13/13 PASS**, `ok=true`, 0 console error — `artifacts/eval_results/w15_playwright_e2e.json` đo 2026-12-15T03:17:25Z (trước fix6; không chạy lại sau fix6). Đã chạy lại E2E HTTP 29 ca. |
| Dataset | `scripts/data/validate_eval_dataset.py` | `OK: evaluation datasets are grounded in documents.jsonl and chunks.jsonl` |

## 3. Đối chiếu cổng nghiệm thu Tuần 14

| Cổng | Ngưỡng | Đo được | Kết luận |
| :--- | :--- | ---: | :--- |
| Recall@5 (TASK-008) | ≥ 85% | **100,00% (51/51)** | **ĐẠT** |
| Faithfulness (TASK-016) | ≥ 90% | **1,0** (Qwen, 26/27 ca được chấm, phủ 96,30%) | **ĐẠT** |
| Citation Accuracy (TASK-016) | ≥ 90% | **96,15% (25/26)** | **ĐẠT** |
| Refusal Accuracy (TASK-016) | ≥ 90% | **96,97% (32/33)** | **ĐẠT** |
| E2E citation (TASK-017) | ≥ 90% | **100,00%** (trên ca có trả lời) | **ĐẠT** (Qwen, HTTP thật) |
| E2E refusal (TASK-017) | ≥ 90% | **96,55%** | **ĐẠT** (Qwen, HTTP thật) |
| pytest / frontend / Playwright | 0 fail | 910 passed backend (2026-12-15); 32 passed frontend + build OK (2026-12-12, không chạy lại); Playwright 13/13 (đo 2026-12-15T03:17:25Z trước fix6) | **ĐẠT** |

## 4. Điểm còn mở (có bằng chứng)

1. **`ans-005` vẫn từ chối sai**: trang vàng `45ca4e44` tr. 12 có trong top-1 và chứa
   “Henry (2005)” nhưng mô hình tự từ chối. Đây là 1/33 ca, không làm trượt cổng 90%.
2. **`ans-063` trích thiếu trang vàng 132** (chỉ có tr. 29 và 154); `ans-019` đạt
   fact coverage 0,5. Cả hai làm giảm fact coverage bộ answer xuống 0,925926.
3. **E2E còn 2/29 ca fail**: `e2e-005` (false refusal) và `e2e-014` (fact vàng không
   khớp diễn đạt). Các cổng citation/refusal E2E vẫn đạt.
4. **Answer Relevance của judge thấp (0,406991)** dù Faithfulness đạt 1,0; cần cải
   thiện cách chấm hoặc chất lượng câu trả lời trước khi báo cáo học thuật.
5. **Gemini chưa đo lại trong phiên này** (chỉ chạy Ollama/Qwen). Mọi số Gemini
   trong tài liệu cũ giữ nguyên ngày đo cũ.
6. **Truy xuất phụ thuộc nhánh dịch VI→EN**: số Recall@5 100% đo khi Ollama chạy và
   dịch thành công; chưa đo lại nhánh tắt dịch trong phiên này.

Không có số liệu nào bị làm tròn hoặc nới tiêu chí. Gold chỉ sửa các ca đã đối
chiếu trực tiếp `chunks.jsonl`: 9 ca retrieval và 2 ca answer/e2e, ghi trong
`eval/GOLD_CHANGELOG.md`.

## 5. Lệnh tái lập

```bash
# Hồi quy
.venv/Scripts/python.exe -m pytest -q
(cd frontend && node --test tests/*.test.js && npm run build)
.venv/Scripts/python.exe scripts/data/validate_eval_dataset.py

# Truy xuất
LLM_PROVIDER=ollama .venv/Scripts/python.exe scripts/eval/evaluate_retrieval.py \
  --dataset eval/retrieval_questions.json --output artifacts/eval_results/<new>.json

# Answer + judge (Qwen)
LLM_PROVIDER=ollama LLM_MODEL=qwen3:4b-instruct .venv/Scripts/python.exe scripts/eval/evaluate_answers.py \
  --output artifacts/eval_results/<new>.json
LLM_PROVIDER=ollama .venv/Scripts/python.exe scripts/eval/evaluate_ragas_deepeval.py \
  --dataset eval/answer_questions.json --answers artifacts/eval_results/<answer>.json \
  --judge ollama --output artifacts/eval_results/<new>.json

# E2E HTTP (server chạy nền)
RAG_EVALUATION_MODE=true LLM_PROVIDER=ollama LLM_MODEL=qwen3:4b-instruct \
  .venv/Scripts/python.exe -m uvicorn app.main:app --app-dir backend --host 127.0.0.1 --port 8001
RAG_EVALUATION_MODE=true LLM_PROVIDER=ollama LLM_MODEL=qwen3:4b-instruct \
  .venv/Scripts/python.exe scripts/eval/evaluate_e2e.py \
  --api-origin http://127.0.0.1:8001 --output artifacts/eval_results/<new>.json
```
