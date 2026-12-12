# Báo cáo KPI — Giai đoạn 1

## Thông tin lần chạy

- **Giai đoạn:** 1 — sửa phép đo/trích dẫn và đo lại trên đáp án chuẩn cũ.
- **Nhánh:** `fix/kpi-task16-17`; **commit nền:** `44d231b`. Commit trên nhánh được tạo dưới danh tính chủ repository `tienspz`.
- **Môi trường:** Python 3.12.13; Ollama 0.40.21 với `qwen3:4b-instruct`; Gemini cấu hình thực tế `gemini-3.5-flash-lite`.
- **Khác biệt phiên bản:** `docs/TASKS.md` nêu `gemini-3.1-flash-lite`, trong khi `.env` và artifact cũ cho biết cấu hình đang dùng là `gemini-3.5-flash-lite`. Đo lần này dùng model cấu hình thực tế 3.5, không tự đổi phiên bản. API Gemini bị giới hạn tốc độ ở ba ca E2E cuối.
- **Phạm vi dữ liệu:** dùng nguyên `eval/answer_questions.json` (40 câu), `eval/retrieval_questions.json` (70 câu) và `eval/e2e_demo_questions.json` (30 ca); không sửa gold answer. `data/`, ChromaDB và `eval/` không có thay đổi.
- **Port:** API đánh giá chỉ chạy trên `127.0.0.1:8001`; không đụng tiến trình cổng 8000.

## Thay đổi và kiểm thử tái hiện

| File | Sửa lỗi | Test hồi quy |
|---|---|---|
| `backend/app/services/advisor/answer_repair.py` | Canonical answer đánh số bằng `evidence_groups_by_source`; chỉ dùng template khi có ý định hỏi định lượng và không phải so sánh; bỏ `natri` khỏi template muối; chặn khớp con số như `1400 g` với `400 g`. | `backend/tests/advisor/test_answer_repair.py`: nhóm citation, câu hỏi định tính/so sánh, natri và biên số. |
| `scripts/eval/evaluate_e2e.py` | Gửi cùng `model_id` tường minh trong câu hỏi chính và từng lượt history, tránh tự định tuyến trộn provider. | `backend/tests/evaluation/test_e2e.py`: payload câu hỏi và history mang cùng model ID. |
| `backend/app/services/evaluation/e2e.py` | Chấp nhận provider `null` duy nhất khi câu trả lời là canonical extractive, khớp mẫu chính xác và có bằng chứng/citation phù hợp; các trường hợp `null` chung vẫn trượt. | `backend/tests/evaluation/test_e2e.py`: extractive hợp lệ được nhận; câu RAG `null` tổng quát vẫn bị từ chối. |
| `scripts/eval/evaluate_ragas_deepeval.py` | Gỡ disclaimer đúng theo `config/advice_policy.yaml` trước khi chấm; tăng giới hạn evidence lên 16.000 ký tự, `num_ctx` judge lên 16.384; ghi số ký tự và số ca bị cắt vào artifact. | `backend/tests/evaluation/test_ragas_deepeval.py`: disclaimer, context >4.000 ký tự, và cờ/trường hợp bị cắt. |
| `scripts/eval/compare_qwen_vs_gemini.py` | Báo retrieval riêng theo provider để không gộp kết quả khi provider dịch truy vấn khác nhau. | `backend/tests/evaluation/test_compare_qwen_vs_gemini.py`. |

Các test hồi quy ban đầu tái hiện **12 lỗi**; sau sửa, focused tests pass. Chạy full backend sau cùng: **851 passed, 10 skipped, 0 failed**. Trước thay đổi: **839 passed, 10 skipped, 0 failed**. Frontend: `npm test` **32 passed**; `npm run build` thành công (445 modules).

## KPI TASK-016 — đo lại, không đổi gold

Các số “trước” lấy từ `task16_compare_after.json` và artifact judge/answer tương ứng. Judge dùng Qwen local; disclaimer được loại khỏi nội dung chấm ở P1. Tỷ lệ Citation Accuracy tính trên câu answerable thực sự được trả lời; Refusal Accuracy có mẫu số 40. Recall@5 có mẫu số 54 câu có đáp án trong 70 câu.

| Chỉ số | Trước — Qwen | P1 — Qwen | Độ phủ trả lời Qwen (trước → P1) | Trước — Gemini | P1 — Gemini | Độ phủ trả lời Gemini (trước → P1) |
|---|---:|---:|---:|---:|---:|---:|
| Recall@5 | 85,185% (46/54; dùng chung) | 85,185% (46/54) | — | 85,185% (46/54; dùng chung) | 53,704% (29/54) | — |
| Faithfulness | 39,1667% (15 ca được chấm / 34 answerable) | 74,7619% | 15/34 → 12/34 (44,12% → 35,29%) | 46,1364% (22/34) | 85,0000% | 22/34 → 20/34 (64,71% → 58,82%) |
| Citation Accuracy | 33,3333% (4/12 câu trả lời) | 44,4444% (4/9) | — | 43,7500% (7/16) | 58,3333% (7/12) | — |
| Refusal Accuracy | 47,5000% (19/40) | 40,0000% (16/40) | — | 65,0000% (26/40) | 60,0000% (24/40) | — |

Artifact P1: retrieval [`task16_retrieval_qwen_p1.json`](./task16_retrieval_qwen_p1.json), [`task16_retrieval_gemini_p1.json`](./task16_retrieval_gemini_p1.json); answer [`task16_answer_qwen_p1.json`](./task16_answer_qwen_p1.json), [`task16_answer_gemini_p1.json`](./task16_answer_gemini_p1.json); judge [`task16_judge_qwen_p1.json`](./task16_judge_qwen_p1.json), [`task16_judge_gemini_p1.json`](./task16_judge_gemini_p1.json); combined [`task16_compare_p1.json`](./task16_compare_p1.json).

**KPI chưa đạt:** faithfulness/citation/refusal đều dưới 90% ở cả hai provider; Gemini Recall@5 cũng dưới 85%. P1 Faithfulness chỉ chấm câu trả lời thực tế: Qwen 12/34 (độ phủ 35,29%) và Gemini 20/34 (độ phủ 58,82%); 22/14 ca còn lại bị loại vì refusal/recovery, không được coi là có căn cứ. Disclaimer được gỡ ở cả 12/12 Qwen và 20/20 Gemini câu được chấm. Judge evidence bị cắt ở 0 Qwen và 2 Gemini cases; hai ca được ghi trong artifact, không bị xóa khỏi kết quả.

## KPI TASK-017 — HTTP E2E (30 ca, gồm cả lỗi)

Citation validity trên toàn mẫu dùng mẫu số 30; `citation_validity_on_answered` chỉ gồm câu trả lời HTTP thành công không phải refusal. Refusal Accuracy dùng đủ 30 ca. Ca lỗi HTTP không bị loại.

| Chỉ số | Trước — Qwen | P1 — Qwen | Trước — Gemini | P1 — Gemini |
|---|---:|---:|---:|---:|
| Ca đạt toàn bộ | 10/30 | 10/30 | 7/30 | 14/30 |
| HTTP hoàn tất | 30/30 | 30/30 | 30/30 | 27/30 |
| Citation validity / toàn mẫu | 63,3333% (19/30) | 70,0000% (21/30) | 70,0000% (21/30) | 63,3333% (19/30; 3 lỗi HTTP vẫn nằm trong mẫu) |
| Citation validity / câu đã trả lời | 35,2941% (6/17) | 30,7692% (4/13) | 40,0000% (6/15) | 50,0000% (8/16) |
| Refusal Accuracy | 76,6667% (23/30) | 63,3333% (19/30) | 70,0000% (21/30) | 73,3333% (22/30; mẫu gồm 3 lỗi HTTP) |
| `provider_mismatch_count` | 2 | **0** | 19 | **0** |

Artifact P1: [`task17_e2e_qwen_30_p1.json`](./task17_e2e_qwen_30_p1.json) và [`task17_e2e_gemini_30_p1.json`](./task17_e2e_gemini_30_p1.json). Qwen hoàn tất 30/30. Gemini gặp HTTP 429 tại `e2e-019`, `e2e-025`, `e2e-027` sau retry; vì giới hạn tốc độ, kết quả E2E Gemini **CHƯA ĐO đầy đủ 30 phản hồi thành công**. Artifact giữ nguyên cả 30 ca và ghi ba lỗi; không ước lượng hoặc bỏ mẫu.

## Lỗi còn lại theo nhóm

- **Answer Qwen:** evidence sufficiency (22), generation (7), citation formatting (3), citation page (2), routing (2).
- **Answer Gemini:** evidence sufficiency (14), generation (13), citation formatting (4), citation page (4), routing (2); có 6 execution errors.
- **E2E Qwen:** retrieval/evidence sufficiency (11 ca có từng nhãn), citation formatting (7), generation (6), citation page (1).
- **E2E Gemini:** retrieval/evidence sufficiency (5 ca có từng nhãn), generation (6), citation page (5), citation formatting (3), và 3 HTTP 429. Các nhóm có thể chồng lấp trên cùng ca.

## Lệnh và bằng chứng chạy

Đã xem `--help` cho cả năm script trước khi chạy. Đã chạy lần lượt retrieval, answers, judge và compare cho từng provider; E2E dùng HTTP thật tại cổng 8001.

- Baseline: `.\.venv\Scripts\python.exe -m pytest -q`; `Set-Location frontend; npm test; npm run build`.
- Retrieval: `scripts/eval/evaluate_retrieval.py --dataset eval/retrieval_questions.json --output ..._p1.json`.
- Answers: `scripts/eval/evaluate_answers.py --dataset eval/answer_questions.json --output ..._p1.json`; Gemini dùng `--pause-seconds 4`.
- Judge: `scripts/eval/evaluate_ragas_deepeval.py --dataset eval/answer_questions.json --answers ..._p1.json --judge ollama --output ..._p1.json`.
- Compare: `scripts/eval/compare_qwen_vs_gemini.py` với artifacts riêng mỗi provider, output `task16_compare_p1.json`.
- E2E: `scripts/eval/evaluate_e2e.py --dataset eval/e2e_demo_questions.json --api-origin http://127.0.0.1:8001 --output ..._p1.json --retry-429 2 --retry-base-seconds 20`.

## Khác biệt so với mô tả đầu vào và phạm vi dừng

1. Không có `kpi_fixes.patch`; thực hiện sửa theo mô tả sau khi test tái hiện lỗi.
2. Artifact cũ ghi Recall@5 dùng chung. Khi chạy tách provider, Qwen đạt 46/54 nhưng Gemini 29/54; không thể báo một số chung cho hai cấu hình.
3. E2E cũ trộn provider: mismatch là 2 Qwen và 19 Gemini. P1 gửi model ID cho câu hỏi lẫn history và mismatch giảm còn 0 ở cả hai.
4. Model Gemini được dùng là `gemini-3.5-flash-lite`, không phải `gemini-3.1-flash-lite` ghi trong TASKS; không đổi cấu hình.
5. Hoàn tất báo cáo và dừng tại Giai đoạn 1 theo yêu cầu. Chưa rà soát gold 40+30 ca, chưa sửa `eval/`, chưa bắt đầu giảm false refusal hay faithfulness theo các giai đoạn sau.
6. Baseline pytest chạy thật trên nhánh mới là 839 passed/10 skipped; `W14_ACCEPTANCE_AUDIT.md` ghi 835/10 cho checkout khác. Báo cáo này dùng kết quả chạy từ `44d231b`, không thay số theo biên bản checkout cũ.

**Cần người dùng quyết định:** duyệt kết quả P1 rồi mới bắt đầu Giai đoạn 2; mọi chỉnh sửa gold dataset vẫn chờ duyệt `gold_review.md`.
