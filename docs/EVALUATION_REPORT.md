# Báo cáo đánh giá

## Phạm vi và cách đọc

Báo cáo tổng hợp artifact được lưu trong `artifacts/eval_results/`; số liệu mới nhất dưới đây là lượt Ollama/Qwen ngày 2026-12-15. Đây là kết quả trên các tập câu hỏi và cấu hình ghi trong từng artifact, không phải cam kết hệ thống đúng cho mọi câu hỏi. Không gộp số đo Gemini cũ vào kết quả Qwen mới vì thời điểm, gold set và tập ca khác nhau.

## Pipeline được đo

- 110 PDF nguồn tại `data/`; collection Chroma `health_nutrition_kb` có 8.277 vector với `intfloat/multilingual-e5-base`.
- Retrieval dùng dense E5, BM25, RRF (`k=60`), dịch câu hỏi Việt–Anh qua Ollama và cross-encoder `cross-encoder/mmarco-mMiniLMv2-L12-H384-v1`.
- Agent workflow LangGraph có các node phân loại/chính sách, viết lại câu nối tiếp, truy xuất, sinh và kiểm chứng; tool được giới hạn allowlist.
- Model sinh của lượt đo mới nhất: Ollama `qwen3:4b-instruct`. Judge faithfulness cũng là Ollama.

## Retrieval: baseline, ablation và kết quả hiện hành

| Phép đo | Tập / cấu hình | Recall@5 | MRR | Ghi chú |
| --- | --- | ---: | ---: | --- |
| Dense baseline | 70 câu, 54 câu trả lời được; `baseline_retrieval_eval.json` (2026-12-10) | 29,63% (16/54) | 0,254630 | Chưa có hybrid/translation/reranker |
| Ablation `hybrid_rerank` | Cùng tập cũ, `ablation_eval.json` (2026-12-10) | 70,37% (38/54) | 0,550000 | Artifact cũng có nhánh `hybrid_trans` đạt Recall@5 68,52%, MRR 0,560185 |
| Retrieval hiện hành | 70 câu, 51 câu trả lời được; `w15_retrieval_eval_fix3.json` (2026-12-15) | **100,00% (51/51)** | **0,783333** | Gold đã sửa 9 ca; nDCG@5 0,844596; Fact Recall@5 0,937908 |

Các phép đo ở hai tập khác gold/denominator sau khi sửa dữ liệu nên không được hiểu là so sánh trực tiếp cùng một benchmark. Hai nhánh ablation được ghi riêng như trong artifact; kết quả hiện hành được báo cáo riêng.

## Chất lượng câu trả lời và E2E

| Chỉ số | Kết quả mới nhất | Artifact / phạm vi |
| --- | ---: | --- |
| Routing accuracy | 100,00% | `w15_answer_qwen_fix6.json`, 33 câu |
| Fact coverage | 92,59% | Cùng artifact |
| Citation accuracy | 96,15% (25/26) | Cùng artifact; đúng tài liệu và trang theo tiêu chí evaluator |
| Refusal accuracy | 96,97% (32/33) | Cùng artifact; còn 1 từ chối nhầm `ans-005` |
| Hallucination / execution error | 0 / 0 | Cùng artifact; theo định nghĩa kiểm tra tự động |
| Faithfulness | 1,000 | `w15_judge_qwen_fix6.json`; 26/27 ca answerable được chấm, coverage 96,30% |
| Answer relevance | 0,406991 | Cùng judge artifact; mức thấp, cần cải thiện/đọc kèm giới hạn phương pháp chấm |
| E2E HTTP | 27/29 pass; 0 lỗi HTTP | `w15_e2e_qwen_fix6.json`; citation 100% trên câu đã trả lời, refusal 96,55% |

Các cổng Recall@5, Faithfulness, Citation Accuracy và Refusal Accuracy của lượt Qwen đạt các ngưỡng ghi trong `docs/W14_CLOSURE_REPORT.md`. Điều đó không có nghĩa mọi ca đều đúng: answer còn các ca `ans-005`, `ans-019`, `ans-063`; E2E còn `e2e-005` và `e2e-014`. E2E evaluator ghi đủ 29 ca, nhưng artifact có 2 ca fail.

## Qwen và Gemini

Gemini chưa được đo lại trên bộ dữ liệu/gold cuối ngày 2026-12-15. Snapshot so sánh mới nhất trước đợt sửa gold là `task16_compare_after.json` ngày 2026-12-12 với Gemini `gemini-3.5-flash-lite`: faithfulness 0,461364; citation accuracy 0,4375; refusal accuracy 0,65; fact coverage 0,264706. Snapshot Qwen cùng lượt: faithfulness 0,391667; citation accuracy 0,333333; refusal accuracy 0,475; fact coverage 0,117647. Đây là số lịch sử trên cấu hình và tập cũ; không so trực tiếp với kết quả Qwen 15-12 ở bảng trên. Xem thêm `artifacts/eval_results/report_p7.md` cho các lượt Gemini P7 riêng.

## Lỗi tiêu biểu và giới hạn

- `ans-005` và `e2e-005`: từ chối nhầm trong khi gold có bằng chứng.
- `ans-019`: chỉ khớp một phần fact mong đợi; `ans-063`: thiếu trang vàng 132.
- `e2e-014`: cách diễn đạt fact vàng không khớp tiêu chí gold hiện tại.
- Faithfulness cao đi cùng Answer Relevance thấp; judge tự động không thay thế đánh giá của chuyên gia hoặc người dùng.
- Recall 100% có điều kiện: truy xuất được đo khi dịch Việt→Anh bằng Ollama thành công; chưa có phép đo mới đối chứng với nhánh tắt dịch.
- Hệ thống không chẩn đoán, kê đơn hoặc thay thế chuyên gia y tế. Citation cần kiểm tra thủ công, nhất là số liệu, đơn vị và trang PDF.
- Kết quả Playwright 13/13 và frontend 32 test/build thành công được đo trước đợt fix6; không chạy lại sau thay đổi cuối ngày 2026-12-15. Backend pytest lượt 2026-12-15: 910 passed, 10 skipped.

## Artifact và lệnh tái lập

- Retrieval: `artifacts/eval_results/w15_retrieval_eval_fix3.json`
- Answer: `artifacts/eval_results/w15_answer_qwen_fix6.json`
- Judge: `artifacts/eval_results/w15_judge_qwen_fix6.json`
- E2E: `artifacts/eval_results/w15_e2e_qwen_fix6.json`
- Đối chiếu sự cố và SHA256: `docs/W14_CLOSURE_REPORT.md`; mọi gold đã đổi được ghi trong `eval/GOLD_CHANGELOG.md`.

```powershell
$env:LLM_PROVIDER = "ollama"
$env:LLM_MODEL = "qwen3:4b-instruct"
.\.venv\Scripts\python.exe scripts\eval\evaluate_retrieval.py --dataset eval\retrieval_questions.json --output artifacts\eval_results\retrieval_new.json
.\.venv\Scripts\python.exe scripts\eval\evaluate_answers.py --output artifacts\eval_results\answer_new.json
```

Đánh giá E2E cần backend chạy riêng với `RAG_EVALUATION_MODE=true`; xem mục tái lập trong `docs/W14_CLOSURE_REPORT.md`. Mỗi lần đo mới nên dùng tên artifact mới để giữ nguyên bằng chứng trước đó.
