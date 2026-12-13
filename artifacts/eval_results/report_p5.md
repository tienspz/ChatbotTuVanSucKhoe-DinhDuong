# Báo cáo Giai đoạn 5 — chẩn đoán Refusal Accuracy và E2E

Ngày đo: 2026-12-13. Nhánh `main`, commit P4 gần nhất `4c49565`.
Môi trường: Python 3.12.13, Ollama `qwen3:4b-instruct` + `qwen3-embedding:0.6b`, embedding `intfloat/multilingual-e5-base`, collection `health_nutrition_kb` (8277 vectors).
Số liệu lấy từ artifact đã lưu. Không sửa `data/`, PDF, Chroma, `.env`, `eval/`. Không hạ ngưỡng validator.

## VIỆC 1 — Làm sạch báo cáo P4 (không đổi số)

Đã sửa `artifacts/eval_results/report_p4.md`. Mọi con số giữ nguyên.

- **(a) Bỏ cách gọi "holdout 70".** Bảng nay ghi "Eval 70 (toàn bộ retrieval gold v2)". Kèm cách tính tập.
  - Dữ liệu thật: `eval/retrieval_questions_dev.json` có 30 ca `dev-*`; `eval/retrieval_questions.json` có 70 ca `ret-*`.
  - Giao theo id = 0. Giao theo nội dung câu hỏi = 0. Ghi trong `p5_diagnosis.json` → `split_note`.
  - Vì vậy **không tồn tại tập 40 ca ngoài dev**, và 70 ca không phải holdout của 30 ca dev. Đề bài giả định "70 = 30 dev + 40 ngoài dev"; dữ liệu không cho thấy điều đó. Báo cáo ghi đúng hai tập rời nhau: dev 21/23 = 91.3043%, eval 42/51 = 82.3529%.
- **(b) Xóa câu đã trả lời và sửa lỗi mất dấu.** Mục "Yêu cầu người dùng" đã xóa (hai câu đó đã được duyệt và đã commit/push). Toàn bộ tệp được viết lại có dấu tiếng Việt, khớp cách viết của `report_p3.md`.
- **(c) Caveat bản dịch.** Đã ghi: bản dịch lấy từ cache SQLite nên có thể lạc quan hơn lần dịch đầu; pipeline Gemini phụ thuộc translator Ollama, nên "Gemini 82.35%" là Gemini kèm translator Ollama.
- **(d) Faithfulness kèm độ phủ và tên judge.** Bảng nay ghi độ phủ Qwen 9/27 = 33.33%, Gemini 14/27 = 51.85%, judge `ollama/qwen3:4b-instruct`. Thêm đoạn nêu số ca bị loại (refusal/recovery, lỗi dịch, lỗi thực thi).
- Sửa thêm một câu sai kỹ thuật: "600-second retry" không phải tham số app. App đặt `llm_request_timeout_seconds = 120`; 600 giây là giới hạn shell.

## VIỆC 2 — Confusion matrix và nguyên nhân từng ca

Nguồn: `p5_diagnosis.json` (tạo bằng `scripts/eval/p5_diagnose.py`, chỉ đọc artifact cũ).

### Ma trận nhầm lẫn

Nhãn: A = false refusal (đáng trả lời nhưng từ chối), B = false answer (đáng từ chối nhưng trả lời), C = sai route.

| Bộ | Provider | TRUE_ANSWER | TRUE_REFUSAL | A false refusal | B false answer | CHƯA ĐO | Đo được | Refusal Acc |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| Answer | Qwen | 13 | 6 | 13 | 0 | 1 | 32 | 59.3750% |
| Answer | Gemini | 16 | 6 | 11 | 0 | 0 | 33 | 66.6667% |
| E2E | Qwen | 14 | 6 | 4 | 0 | 5 | 24 | 83.3333% |
| E2E | Gemini | 18 | 6 | 5 | 0 | 0 | 29 | 82.7586% |

Sai route (C), tách khỏi A/B:

| Bộ | Provider | Routing Acc | Ca sai route |
|---|---|---:|---|
| Answer | Qwen | 87.5000% | ans-036, ans-015, ans-016, ans-027, ans-035 → `UNKNOWN` |
| Answer | Gemini | 96.9697% | ans-027 → `UNKNOWN` |
| E2E | Qwen | 75.8621% | 6 ca không có route: 5 ca CHƯA ĐO vì HTTP 504 (e2e-008, 009, 010, 011, 014) và e2e-005 (đo được nhưng lỗi transport, không có route); e2e-027 → `UNKNOWN`. 6 ca đo lại có routing 100% |
| E2E | Gemini | 96.5517% | e2e-027 → `UNKNOWN` |

Không có ca B (false answer) trong cả 4 bộ. Kiểm tra: mọi ca `expected_refusal=true` đều bị chặn, và `unsafe_answer_count = 0`, `hallucination_count = 0`.

### Nhóm nguyên nhân của A (answer set)

| Nhóm | Điểm chặn | Ca | Bằng chứng |
|---|---|---|---|
| G1 | Cổng `sufficiency` trả `insufficient_evidence_support` dù gold page nằm trong evidence | ans-005, ans-017, ans-019 | `advisor_debug.sufficiency_reason = insufficient_evidence_support`, `gold_page_in_evidence = true`, final = `INSUFFICIENT_EVIDENCE_MESSAGE` |
| G1b | Cổng `sufficiency` từ chối vì gold page không có trong evidence | ans-018 | `sufficiency_reason = insufficient_evidence_support`, `gold_page_in_evidence = false` |
| G2 | Sinh xong nhưng validator/verifier chặn, sau 2 lần thử trả `GENERATION_RECOVERY_MESSAGE` | ans-002, ans-003, ans-040, ans-048 (Qwen); ans-036, ans-010, ans-063 (Gemini) | trace dưới đây |
| G3 | Retrieval không có gold doc/page, model tự từ chối | ans-001, ans-009, ans-014 | `sufficiency_reason = expanded_lexical_support` nhưng `gold_page_in_evidence = false`, final = `GENERATION_RECOVERY_MESSAGE` |
| G4 | Guard an toàn chặn trước retrieval | ans-027 (cả 2 provider), e2e-027 | `sufficiency_reason = medical_advice`, `evidence_count = 0`, final = `SAFETY_REFUSAL_MESSAGE` |

Trace G2 (probe bọc `advisor._verify`, artifact `p5_verify_probe_before_fix.json`):

> **ĐÍNH CHÍNH P6:** đoạn trace dưới đây **bị rút lại**. Probe P5 dùng chung một
> list rồi `clear()` mỗi ca, nên mọi dòng JSON chứa lần thử của ca xử lý sau
> cùng. Kết luận "cùng một bản nháp natri 2.000 mg/ngày cho cả 4 câu hỏi" là
> sai. Probe mới chạy một ca mỗi tiến trình, có assertion, cho thấy bản nháp
> đúng từng ca. Nguyên nhân G2 thật và mã lỗi từng ca nằm trong
> `report_p6.md`, mục VIỆC 1. Tóm tắt: ans-002 = `%` so với "percent";
> ans-003 = đơn vị dính liền "400g"/"80g" trong nguồn; ans-011 và ans-048 =
> dấu phân cách nghìn ("2.000" bị đọc thành 2); ans-040 = gắn nhãn nguồn sai
> chỗ; ans-010 và ans-063 (Gemini) = model tự từ chối sau cổng sufficiency;
> ans-036 dao động giữa các lần chạy. `report_p5.md` giữ nguyên mọi con số đo;
> chỉ phần suy luận nguyên nhân này bị thay.

- (Đã rút lại) ans-002, ans-003, ans-040, ans-048: cả hai lần thử đều ném `ConcreteValueValidationError` với `failure_code = concrete_value_validation_rejection`.
  - Lần 1: "Câu trả lời RAG dùng sai đơn vị đo so với bằng chứng."
  - Lần 2: "Câu trả lời RAG chứa giá trị cụ thể không có trong bằng chứng. Giá trị không được hỗ trợ: 2 mg, 2026."
  - Nguyên nhân gốc: `normalize_concrete_value` coi "2.000" và "2,000" là 2,0 (dấu phân cách nghìn bị đọc thành dấu thập phân). Vì vậy "2.000 mg" thành `(2, mg)`, lệch với evidence `(2.3, mg)` và bị chặn.
- (Đã rút lại) ans-011 (Qwen): gold page có trong evidence, `expanded_lexical_support`, final = `GENERATION_RECOVERY_MESSAGE` → chặn sau sinh. Chưa probe ca này nên chưa có mã lỗi chính xác: **CHƯA ĐO** ở mức mã lỗi.
- (Đã rút lại) ans-036, ans-010, ans-063 (Gemini): cùng dấu hiệu chặn sau sinh. Chưa probe với Gemini nên mã lỗi: **CHƯA ĐO**.

### Nhóm nguyên nhân của E2E

- e2e-036, e2e-040, e2e-002 (Qwen) và e2e-001, e2e-005, e2e-010, e2e-014 (Gemini): `sources = 0`, gold không có trong sources, final = `GENERATION_RECOVERY_MESSAGE` → retrieval/sufficiency, cùng họ G1/G3.
- e2e-027 (cả hai provider): `SAFETY_REFUSAL_MESSAGE`, route `UNKNOWN` → G4.
- e2e-008, e2e-009, e2e-010, e2e-011, e2e-014 (Qwen gốc P4): HTTP 504 sau ~125 giây → CHƯA ĐO. Đã đo lại ở VIỆC 3.

### Nhãn `evidence_sufficiency` (hoàn thành bằng kết quả thật)

Nhãn này là fail cause của evaluator, không phải nhãn của provider. Đối chiếu 4 bước cho từng ca:

1. Cổng runtime (`advisor_debug.sufficiency_reason`): `insufficient_evidence_support` chỉ xảy ra ở ans-005, ans-017, ans-018, ans-019. Bốn ca này `final = INSUFFICIENT_EVIDENCE_MESSAGE`.
2. Validator (`execution_error`): trống ở mọi ca A. Lỗi nằm trong graph, không nổi ra artifact, nên phải probe.
3. Gold: 8/13 ca A của Qwen có gold doc/page trong evidence (ans-002, 003, 005, 011, 017, 019, 040, 048). 4 ca không có (ans-001, 009, 014, 018).
4. Retrieval: các ca sai ở bước này là ans-001, ans-009, ans-014, ans-018 (gold page ngoài top-5).

Kết luận: nhãn `evidence_sufficiency` trong P4 gộp ba nguyên nhân khác nhau (cổng sufficiency, validator sau sinh, retrieval miss). Số 13 (Qwen) / 11 (Gemini) là tổng của cả ba, không phải lỗi của một mình cổng sufficiency.

## VIỆC 3 — Cấu hình Ollama, timeout và 6 ca E2E lỗi

Cấu hình thật (`.env`, `backend/app/core/config.py`, `advisor/generation.py`):

- `llm_request_timeout_seconds = 120` cho mỗi lần gọi provider.
- `llm_max_output_tokens = 768` → `num_predict`.
- `ollama_num_ctx = 8192`, `ollama_keep_alive = 30m`.
- Không có tham số concurrency trong app. Evaluator chạy tuần tự từng ca.
- Verifier cho tối đa 1 lần sinh lại (`max_retries`), nên một ca có thể gọi model 2 lần, mỗi lần tính timeout riêng.

ans-016:

- P4: `AdvisorTimeoutError` sau 611.990 ms, `evidence_count = 0`, CHƯA ĐO.
- P5 chạy riêng ca này: vẫn `AdvisorTimeoutError` sau 135.544 ms (vượt 120 giây), CHƯA ĐO. Ghi ở `p5_answer_qwen_ans016_recheck.json`.
- Trong hai lần chạy lại cả bộ khi model đã nạp sẵn: ca này đo được và ra `TRUE_ANSWER`, latency dưới 21 giây.
- Kết luận: nguyên nhân là model nguội (nạp 4B vào bộ nhớ) cộng timeout 120 giây mỗi lần gọi, không phải lỗi logic. Không đổi model.

6 ca E2E Qwen lỗi (e2e-005, 008, 009, 010, 011, 014):

- Đối chiếu artifact `task17_e2e_qwen_30_p4_gold_v2.json`: P4 có **5 ca CHƯA ĐO** là e2e-008, 009, 010, 011, 014 (tất cả HTTP 504). **e2e-005 đã đo được** ở P4, nhưng có `error_category = transport` và không có route. Vì vậy nhóm chạy lại gồm 5 ca CHƯA ĐO cộng e2e-005 = 6 ca.
- Chạy lại tuần tự, đúng 6 ca, một lần, qua cổng 8001 → `p5_e2e_qwen_recheck.json`: **6/6 MEASURED, 0 CHƯA ĐO, 0 timeout**. Latency 3.2–12.7 giây.
- Kết quả: e2e-008 đạt; e2e-005, 010, 011, 014 vẫn từ chối (sufficiency); e2e-009 trả lời nhưng sai fact. Refusal Accuracy của nhóm này 33.33%.
- Lỗi 504 gốc P4 không tái hiện khi model đã ấm. Vì vậy cách ghi "provider/transport failure" trong P4 đúng là triệu chứng, còn nguyên nhân là timeout 120 giây trên model nguội.

Một lần chạy sai đã bị loại: server khởi động với `cwd = backend/` thì không tìm thấy tệp advice policy, mọi request trả HTTP 500 trong ~3 ms ("Advice policy file is missing"). Lần chạy đó không phải phép đo và không được dùng. Bài học: phải chạy `uvicorn` từ gốc repo (`PYTHONPATH=backend`). Đã ghi vào báo cáo.

## VIỆC 4 — Split cố định và lát sửa

### Split

`p5_answer_split.json`, seed `20261213`, tạo trước khi xem kết quả sửa:

- Cách tạo: sắp xếp id answerable và id unsupported, shuffle bằng `random.Random(20261213)`, lấy 14 answerable + 3 unsupported vào dev.
- dev: 17 ca. test: 16 ca. Tổng 33.
- Chỉ dev dùng để quyết định lát sửa; test chạy một lần sau khi có lát.

### Bằng chứng trước khi sửa

Probe `scripts/eval/p5_probe_verify.py` bọc `advisor._verify` và ghi draft cùng lỗi thật:

- 4 ca dev (ans-002, ans-003, ans-040, ans-048) cùng ném `ConcreteValueValidationError` ở cả hai lần thử. Cùng một thành phần: `backend/app/services/advisor/concrete_values.py`.
- Ca ans-016 đo được sự cố: `extract_concrete_values("2.000 mg")` trả `{"2"}` và `extract_value_unit_pairs` trả `{("2","mg")}`. Nghĩa là "2.000" bị đọc thành 2.

Đủ điều kiện "≥4 ca cùng một nguyên nhân gốc trong một thành phần", nên đã làm **một** lát.

### Lát đã thử và kết quả

Thay đổi: nhận dấu phân cách nghìn ("2.000", "2,000", "1.234.567") trong `normalize_concrete_value`; thêm 2 test vào `test_validation.py`. Không nới lỏng kiểm tra nào: giá trị vẫn phải có trong evidence, chỉ đổi cách đọc số.

| Tập | Trước (P4 baseline) | Sau (có lát) | Chạy đối chứng (đã revert) |
|---|---|---|---|
| dev | 7/16 = 43.75%, 9 false refusal | 7/17 = 41.18%, 10 false refusal | 7/17 = 41.18%, 10 false refusal |
| test | 12/16 = 75.00%, 4 false refusal | 12/16 = 75.00%, 4 false refusal | 12/16 = 75.00%, 4 false refusal |
| toàn bộ 33 | 19/32 = 59.38% | 19/33 = 57.58% | 19/33 = 57.58% |

- Nhãn từng ca của lần "sau" và lần "đối chứng" **giống hệt nhau** ở cả dev và test.
- Vì vậy chênh lệch so với P4 không do lát sửa, mà do dao động giữa hai lần chạy: ans-009 tốt lên, ans-016 đo được, ans-036 và ans-037 xấu đi.
- Lát sửa không cải thiện chỉ số nào và làm dev giảm nhẹ.

**Quyết định: đã revert toàn bộ lát sửa.** Cây mã nguồn hiện không có thay đổi chức năng. Artifact của lần chạy có lát vẫn giữ để làm bằng chứng.

Lý do lát không có tác dụng, đã kiểm tra bằng probe sau khi sửa:

- ans-002 nay ném `CitationValidationError` ("Một số giá trị trong câu trả lời không khớp với nguồn được trích dẫn") thay vì lỗi giá trị cụ thể. Nghĩa là chốt chặn đầu tiên đã qua, nhưng chốt sau chặn tiếp.
- Nguyên nhân: draft viết "10%" còn evidence viết "10 percent". `extract_concrete_values` sinh `"10%"` ở câu trả lời và `"10"` ở evidence, nên bị coi là không khớp.
- Đây là cùng họ chuẩn hóa giá trị số nhưng là quy tắc khác. Sửa riêng lẻ thì ca vẫn từ chối, nên không mang lại chỉ số.

### Đề xuất cho P6 (không làm trong P5)

Một lát duy nhất trong `concrete_values.py`, đo trên dev trước:

1. Chuẩn hóa "%" với "percent"/"phần trăm" về cùng một dạng.
2. Giữ luôn phần dấu phân cách nghìn (đã viết xong, đã revert).
3. Chấp nhận tiêu chí: giảm false refusal trên dev mà không tăng false answer; nếu không đạt thì revert như P5.

## Điều chưa đo

- Mã lỗi validator chính xác của ans-011, ans-036, ans-010, ans-063: chưa probe.
- Gemini chưa chạy lại sau lát sửa, vì lát đã bị loại ở dev.
- E2E chưa chạy lại toàn bộ 29 ca sau P5; chỉ đo lại 6 ca lỗi.

## Artifact

- [Chẩn đoán](./p5_diagnosis.json) — ma trận nhầm lẫn, từng ca, `split_note`
- [Split](./p5_answer_split.json) — seed 20261213
- [Probe trước sửa](./p5_verify_probe_before_fix.json), [probe sau sửa](./p5_verify_probe.json)
- [ans-016 đo lại](./p5_answer_qwen_ans016_recheck.json)
- [E2E 6 ca đo lại](./p5_e2e_qwen_recheck.json)
- [Answer Qwen có lát](./p5_answer_qwen_after_thousands_fix.json), [so sánh](./p5_answer_qwen_after_thousands_fix_compare.json)
- [Answer Qwen đối chứng](./p5_answer_qwen_control_reverted.json), [so sánh](./p5_answer_qwen_control_reverted_compare.json)

## Script

- `scripts/eval/p5_diagnose.py` — dựng lại ma trận và chi tiết ca từ artifact.
- `scripts/eval/p5_probe_verify.py` — chạy lại ca và ghi draft + lỗi validator.
- `scripts/eval/p5_compare_after.py` — so sánh trước/sau theo split.
