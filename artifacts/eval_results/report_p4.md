# Báo cáo Giai đoạn 4 — Gold v2 và translator pin

## Branch và phạm vi

- Nhánh: `main`
- Tag: `gold-v1 = e493f6e`, `gold-v2 = b3d9119`
- Dataset gold v2: answer 33, E2E 29, retrieval 70
- Embedding: `intfloat/multilingual-e5-base`
- Collection: `health_nutrition_kb`, 8277 vectors
- Query translator: provider/model `ollama/qwen3:4b-instruct`, prompt `query-translation-v1`, cache SQLite
- Answer providers: `ollama/qwen3:4b-instruct` và `gemini/gemini-3.5-flash-lite`
- Reranker: bật; `RERANKER_SCORE_THRESHOLD = null`
- API E2E: `127.0.0.1:8001`; cổng 8000 không dùng
- Python: 3.12.13
- Ollama: `qwen3:4b-instruct`, `qwen3-embedding:0.6b`

## Gold v2 và truy vết

- `eval/answer_questions.json`: 33 ca, 7 ca archived trong `eval/gold_removed.json`
- `eval/e2e_demo_questions.json`: 29 ca, 1 ca archived
- `eval/retrieval_questions.json`: 70 ca
- `scripts/data/validate_eval_dataset.py`: PASS
- Changelog: `eval/GOLD_CHANGELOG.md`
- Removed: `eval/gold_removed.json`
- Mỗi ca gold được truy vết tới doc_id, page và text trong `chunks.jsonl`.

## Baseline KPI gold v1 vs gold v2

Gold v1 lấy từ artifact P1/P2 đã lưu. Gold v2 là đo P4 sau khi áp dụng translator.

| Chỉ số | Provider | Gold v1 | Gold v2 P4 | Mẫu |
|---|---|---:|---:|---|
| Recall@5 | Qwen | 85.1852% (46/54) | **82.3529% (42/51)** | 51 answerable / 70 |
| Recall@5 | Gemini | 53.7037% (29/54) | **82.3529% (42/51)** | 51 answerable / 70 |
| Faithfulness | Qwen | 74.7619%; 12/34 = 35.29% | **91.4815%** (độ phủ 9/27 = 33.33%) | Judge `qwen3:4b-instruct` |
| Faithfulness | Gemini | 85.0000%; 20/34 = 58.82% | **93.5714%** (độ phủ 14/27 = 51.85%) | Judge `qwen3:4b-instruct` |
| Citation Accuracy | Qwen | 44.4444% (4/9) | **88.8889%** | 32/33 measured |
| Citation Accuracy | Gemini | 58.3333% (7/12) | **92.8571%** | 33/33 measured |
| Refusal Accuracy | Qwen | 40.0000% (16/40) | **59.3750%** | 32/33 measured |
| Refusal Accuracy | Gemini | 60.0000% (24/40) | **66.6667%** | 33/33 measured |
| E2E passed | Qwen | 10/30 | **8/29** | 23/29 HTTP complete |
| E2E passed | Gemini | 14/30 | **12/29** | 29/29 HTTP complete |
| E2E citation validity | Qwen | 70.0000% (21/30) | **65.5172%** | 29 ca gold v2 |
| E2E citation validity | Gemini | 63.3333% (19/30) | **89.6552%** | 29 ca gold v2 |
| E2E refusal accuracy | Qwen | 63.3333% | **65.5172%** | 29 ca gold v2 |
| E2E refusal accuracy | Gemini | 73.3333% | **82.7586%** | 29 ca gold v2 |
| Provider mismatch | Qwen/Gemini | 0 | **0** | P4 E2E |

Kết quả gold v1 sang v2 không được sử dụng để thay đổi gold cho khớp model.

Faithfulness P4: mẫu số là 27 ca answerable. Điểm chỉ tính trên các ca có câu trả lời thật và không phải refusal/recovery. Vì vậy độ phủ thấp (Qwen 9/27, Gemini 14/27). Số còn lại bị loại: refusal/recovery (Qwen 13, Gemini 11), lỗi dịch (Qwen 1, Gemini 0), không có câu trả lời hoặc lỗi thực thi (Qwen 4, Gemini 2). Điểm 91.48% và 93.57% chỉ đúng cho phần đã chấm, không đại diện cho toàn mẫu. Judge là model local `ollama/qwen3:4b-instruct`, không phải judge độc lập.

## Lát đạt dịch trước/sau

Baseline trước translator pin:

- Gemini retrieval dev: 0/30 measured, 30 CHƯA ĐO vì HTTP 429 khi dịch.
- Một diagnostic override Gemini 3.1 đã bị đánh dấu discarded và không dùng làm baseline.

Sau translator pin:

| Tập | Provider | Recall@5 | CHƯA ĐO | Ghi chú |
|---|---|---:|---:|---|
| Dev 30 | Qwen | 21/23 = 91.3043% | 0 | 30/30 measured |
| Dev 30 | Gemini | 21/23 = 91.3043% | 0 | Provider sinh câu trả lời chỉ là context; translator là Ollama |
| Eval 70 (toàn bộ retrieval gold v2) | Qwen | 42/51 = 82.3529% | 0 | 70/70 measured |
| Eval 70 (toàn bộ retrieval gold v2) | Gemini | 42/51 = 82.3529% | 0 | 70/70 measured |

Cách tính tập: `eval/retrieval_questions_dev.json` có 30 ca `dev-*`; `eval/retrieval_questions.json` có 70 ca `ret-*`. Hai tệp rời nhau: giao theo id là 0, giao theo nội dung câu hỏi cũng là 0. Do đó 70 ca KHÔNG phải "holdout" của dev và không có tập con 40 ca ngoài dev. Đây là hai tập riêng: dev 30 ca và eval 70 ca, đo độc lập.

Caveat của phép đo: bản dịch được lấy từ cache SQLite. Cache có thể làm kết quả lạc quan hơn so với lần dịch đầu, vì câu đã dịch thành công được dùng lại. Ngoài ra pipeline Gemini phụ thuộc translator Ollama: nếu Ollama hoặc translator lỗi thì Gemini không chạy được, nên "Gemini 82.35%" là kết quả của Gemini kèm translator Ollama.

Độ phủ dịch 30/30 trên dev và Recall@5 không giảm, false retrieval không tăng, nên lát dịch đạt gate dev và được chạy một lần trên eval 70. Không thay ranking, sufficiency, validator, prompt hay embedding.

## Nhãn evidence_sufficiency

Nhãn evidence_sufficiency trong metric evaluator được tính từ fail cause của answer evaluator; nó không phải nhãn riêng của Qwen/Gemini provider và không là nhãn API.

Qwen gold v2 có 12 ca đạt label:

- 7 ca reason `insufficient_evidence_support` hoặc `expanded_lexical_support` được chấm là cổng sufficiency sau khi retrieval/evaluator chạy.
- 5 ca còn lại cần được đọc vũ telemetry và evaluator; retrieval có gold doc/page ở một số ca.
- Runtime Qwen: cổng sufficiency cần actual reason `insufficient_evidence_support`; một số ca chỉ là post-validator/evaluator label.

Gemini answer artifact có 10 ca `evidence_sufficiency`. Cần xác minh per-case như sau:

1. Cổng runtime: `advisor_debug.sufficiency_reason`
2. Validator: `execution_error`
3. Gold: expected_source_document/expected_page và evidence
4. Retrieval: expected gold doc/page không xuất hiện trong top-k

Phần này P4 chỉ ghi cách xác minh. Kết quả chẩn đoán từng ca theo đúng 4 bước trên nằm ở `artifacts/eval_results/report_p5.md`.

## CHƯA ĐO và lỗi

- Qwen answer: 1/33 unmeasured: `ans-016`, timeout khi sinh câu trả lời (`provider_unavailable=true`). Cấu hình app đặt `llm_request_timeout_seconds = 120`; "600 giây" ghi ở bản P4 là giới hạn của shell chạy lệnh, không phải tham số của app. P5 chạy lại riêng ca này và vẫn timeout, nên giữ CHƯA ĐO.
- Qwen E2E: 5 provider/transport failures, 1 transport timeout; HTTP completion 23/29.
- Gemini answer: 33/33 measured.
- Gemini E2E: 29/29 measured, 0 HTTP/provider failures.
- Gemini retrieval: 70/70 measured sau khi translator shared.

## Artifact và pin

- [Answer Qwen](./answer_qwen_gold_v2_p4_baseline.json)
- [Answer Gemini](./answer_gemini_gold_v2_p4_baseline.json)
- [Judge Qwen](./judge_qwen_gold_v2_p4_baseline.json)
- [Judge Gemini](./judge_gemini_gold_v2_p4_baseline.json)
- [Retrieval Qwen](./retrieval_qwen_gold_v2_p4_after_translation.json)
- [Retrieval Gemini](./retrieval_gemini_gold_v2_p4_after_translation.json)
- [E2E Qwen](./task17_e2e_qwen_30_p4_gold_v2.json)
- [E2E Gemini](./task17_e2e_gemini_29_p4_gold_v2.json)
- [Comparator](./compare_qwen_vs_gemini_gold_v2_p4.json)

## Nghiệm thu

**FAIL TASK-016/TASK-017**: Recall@5 Qwen/Gemini đạt 82.35%, dưới 85%; Citation Gemini 92.86 đạt 90, Qwen 88.89 dưới 90; Refusal hai provider dưới 90; Faithfulness cả hai đạt trên 90 ở phần claims đã chấm nhưng độ phủ thấp (Qwen 33.33%, Gemini 51.85%), nên không có bằng chứng để tuyên bố đạt ngưỡng trên toàn mẫu.

Lý do chính còn lại: retrieval fact, false refusal/llm generation, timeout provider và từng loại citation. Không có bằng chứng để tuyên bố đạt các chỉ số KPI.
