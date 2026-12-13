# Báo cáo P3 — telemetry và baseline vàng

## Trạng thái phê duyệt và phạm vi

- **Lưu ý lịch sử:** các trạng thái trong phần này phản ánh đúng thời điểm kết thúc P3 tại commit `957d442`; chúng đã được cập nhật sau đó trong P4.
- **Nhánh/commit nền:** `main` / `e493f6e`; tag annotated `gold-v1` trỏ đúng commit này.
- **Quyết định gold tại thời điểm P3:** trường DUYỆT GOLD chưa có lựa chọn cụ thể. Theo quy tắc không tự duyệt, khi đó **chưa sửa** `eval/answer_questions.json`, `eval/e2e_demo_questions.json` hay `eval/retrieval_questions.json`; chưa tạo `eval/GOLD_CHANGELOG.md`/`eval/gold_removed.json`; không loại hoặc đổi ca.
- **Đầu vào gold:** answer 40, E2E 30, retrieval 70; hash hiện tại: answer `e4708854e3b8d1180800dcacca0bd177de7f8875cb874c3116a59f0f669d48f3`, E2E `fbcbba8a432dd2658185f49730abdfb90ca9c063264c3b778b87f2dabef999aa`, retrieval `659bf7b3d12300de7a39b2ba8e224633286902ea6a31e93cef49519d37ec80ec`.
- `scripts/data/validate_eval_dataset.py`: **PASS**, dữ liệu vàng v1 khớp `documents.jsonl`/`chunks.jsonl`.
- Không sửa `data/`, PDF, Chroma, `.env`, prompt, retrieval algorithm, ngưỡng sufficiency hay validator. Không khởi động API đánh giá trên 8001; cổng 8000 không bị đụng.
- Bộ P1 hiện hành được dùng làm baseline v1 vì dataset hash E2E khớp chính xác và các bộ answer/retrieval giữ nguyên so với P1. Traces P3 dưới đây là phép chẩn đoán mới, không phải lần chạy full KPI.

## Tóm tắt thay đổi gold

| Dataset | Gold v1 | Gold v2 đã áp dụng | Ghi chú |
|---|---:|---:|---|
| answer | 40 | **CHƯA ÁP DỤNG** | Chờ người dùng duyệt; P2 đề xuất GIỮ 13 / SỬA 20 / BỎ 7. |
| E2E | 30 | **CHƯA ÁP DỤNG** | Chờ người dùng duyệt; P2 đề xuất GIỮ 13 / SỬA 16 / BỎ 1. |
| Retrieval | 70 | 70, giữ nguyên | `retrieval_gold_review.md` chỉ là đề xuất; chưa sửa dataset. |

Tại thời điểm P3, chưa có duyệt nên changelog và file lưu ca removed chưa được tạo, và số liệu gold v2 chưa thể đo hợp lệ. Sau P3, người dùng đã duyệt toàn bộ đề xuất; P4 đã áp dụng gold-v2, tạo changelog/removed archive và tag `gold-v2`.

## Baseline KPI — gold v1 so với gold v2

Các số gold v1 lấy từ artifacts P1 hiện lưu trong repo; mẫu số được giữ nguyên, không loại ca 429 khỏi E2E. Faithfulness ghi kèm số được chấm / 34 answerable.

| Chỉ số | Provider | gold v1 (`gold-v1`) | gold v2 |
|---|---|---:|---:|
| Recall@5 (answerable 54/70) | Qwen | 85.1852% (46/54) | **CHƯA ĐO — chờ duyệt gold** |
| Recall@5 (answerable 54/70) | Gemini | 53.7037% (29/54) | **CHƯA ĐO — chờ duyệt gold** |
| Faithfulness | Qwen | 74.7619%; độ phủ **12/34 = 35.29%** | **CHƯA ĐO — chờ duyệt gold** |
| Faithfulness | Gemini | 85.0000%; độ phủ **20/34 = 58.82%** | **CHƯA ĐO — chờ duyệt gold** |
| Citation Accuracy (answerable đã trả lời) | Qwen | 44.4444% (4/9) | **CHƯA ĐO — chờ duyệt gold** |
| Citation Accuracy (answerable đã trả lời) | Gemini | 58.3333% (7/12) | **CHƯA ĐO — chờ duyệt gold** |
| Refusal Accuracy (answer 40 ca) | Qwen | 40.0000% (16/40) | **CHƯA ĐO — chờ duyệt gold** |
| Refusal Accuracy (answer 40 ca) | Gemini | 60.0000% (24/40) | **CHƯA ĐO — chờ duyệt gold** |
| E2E passed | Qwen | 10/30; HTTP 30/30 | **CHƯA ĐO — chờ duyệt gold** |
| E2E passed | Gemini | 14/30; HTTP 27/30 | **CHƯA ĐO — chờ duyệt gold** |
| E2E citation validity / toàn mẫu | Qwen | 70.0000% (21/30) | **CHƯA ĐO — chờ duyệt gold** |
| E2E citation validity / toàn mẫu | Gemini | 63.3333% (19/30; 3 lỗi HTTP giữ trong mẫu) | **CHƯA ĐO — chờ duyệt gold** |
| E2E Refusal Accuracy | Qwen | 63.3333% (19/30) | **CHƯA ĐO — chờ duyệt gold** |
| E2E Refusal Accuracy | Gemini | 73.3333% (22/30; 3 lỗi HTTP giữ trong mẫu) | **CHƯA ĐO — chờ duyệt gold** |
| `provider_mismatch_count` | Qwen | 0 | **CHƯA ĐO — chờ duyệt gold** |
| `provider_mismatch_count` | Gemini | 0 | **CHƯA ĐO — chờ duyệt gold** |

> Các ô `CHƯA ĐO — chờ duyệt gold` mô tả trạng thái khi P3 hoàn tất. P4 đã được người dùng duyệt và kết quả đo sau khi áp dụng gold-v2 nằm trong `report_p4.md`; chúng không còn là trạng thái hiện tại.

### Artifact nguồn và cách ghim run

- Retrieval: [`task16_retrieval_qwen_p1.json`](./task16_retrieval_qwen_p1.json), [`task16_retrieval_gemini_p1.json`](./task16_retrieval_gemini_p1.json).
- Answer: [`task16_answer_qwen_p1.json`](./task16_answer_qwen_p1.json), [`task16_answer_gemini_p1.json`](./task16_answer_gemini_p1.json).
- Judge: [`task16_judge_qwen_p1.json`](./task16_judge_qwen_p1.json), [`task16_judge_gemini_p1.json`](./task16_judge_gemini_p1.json).
- E2E: [`task17_e2e_qwen_30_p1.json`](./task17_e2e_qwen_30_p1.json), [`task17_e2e_gemini_30_p1.json`](./task17_e2e_gemini_30_p1.json).
- P1 pin: Qwen `ollama/qwen3:4b-instruct`; Gemini `gemini/gemini-3.5-flash-lite`; embedding `intfloat/multilingual-e5-base`; collection `health_nutrition_kb`. P1 retrieval artifacts không ghi snapshot đầy đủ các cờ runtime; vì vậy không suy ngược cờ theo provider từ P1.
- P3 diagnostic artifacts ghi provider/model, embedding, collection, hybrid/translation/expansion/reranker flags, RRF `k`, reranker model/threshold và branch scores theo từng ca. `RERANKER_SCORE_THRESHOLD` hiện unset; reranker vẫn bật.
- `report_p1.md` ghi đúng độ phủ Faithfulness; judge là Ollama `qwen3:4b-instruct`.
- Qwen trace: **19/19 measured**, không lỗi dịch. `sufficiency.reason=expanded_lexical_support` ở **19/19**; so sánh semantic với `0.72` được xét **0/19**; cổng reranker threshold bật **0/19** (`RERANKER_SCORE_THRESHOLD=null`). Một câu được rewrite do follow-up; 18 câu còn lại không.
- Gemini trace: chạy tuần tự, initial run và retry cho từng ca rate-limited với pause 60s. Đủ bản dịch + retrieval ở **6/19**; **13/19 CHUA DO** sau retry vì `AdvisorRateLimitError`/HTTP 429. Trên 6 ca đủ phép đo, lexical support cho qua **6/6**, semantic threshold reached **0/6**, reranker threshold gate enabled **0/6**. 13 ca không được tính là retrieval pass/fail.
- Cấu hình retrieval đo được giống nhau về embedding (`intfloat/multilingual-e5-base`), collection, top-k, hybrid/translation/expansion/reranker flags, RRF `k` và reranker threshold. Provider/model dịch khác theo pin chạy (`ollama/qwen3:4b-instruct` so với `gemini/gemini-3.5-flash-lite`); đây là khác biệt có chủ đích, không có bằng chứng dùng sai embedding.
- Telemetry chạy thật phát hiện và sửa hai lỗi của instrumentation: diagnostics bị đặt nhầm vào `_dense_hits`, và serializer đọc `rerank_score` như field thay vì metadata. Có kiểm thử tái hiện dense-only retrieval và serialization; không sửa retrieval scoring/ranking.

## Telemetry và đối chiếu hành vi

- Retrieval trace là opt-in. Test hồi quy so kết quả `hybrid_search()` bật/tắt diagnostics theo equality; trace không tham gia tính điểm hay sắp xếp.
- E2E ghi riêng `requested_provider`/`requested_model` lấy từ `model_id` tường minh, kể cả fixed refusal; `response_provider`/`response_model` giữ null nếu không gọi generator. Không gán model đã chạy khi API không gọi model.
- `diagnose_case.py` truyền `QueryTranslationService.from_settings(settings)` như runtime, ghi rewrite/dịch/expansion, dense/BM25 ranks+scores, RRF contributions, rerank score, top-5, sufficiency score/threshold/branch và validator. `--resume` ghi checkpoint sau từng ca; lỗi 429 được ghi **CHUA DO** và không chặn các ca sau.
- Run telemetry 19 ca được lưu tại:
  - Qwen: [`task16_miss_trace_qwen_v1_p3.json`](./task16_miss_trace_qwen_v1_p3.json).
  - Gemini: [`task16_miss_trace_gemini_v1_p3_final.json`](./task16_miss_trace_gemini_v1_p3_final.json).
- Đề xuất rà riêng gold retrieval 19 ca và kiểm tra `ret-006` (nằm trong nhóm 19) được lưu tại [`retrieval_gold_review.md`](../../retrieval_gold_review.md); chưa sửa `eval/retrieval_questions.json`.

## Phân loại 19 Gemini-miss / Qwen-hit

P1 có 19 miss chiều Gemini, 2 miss chiều ngược lại; không gọi 17 ca chênh tổng là 17 ca miss. P3 chỉ đủ phép đo dịch/retrieval cho 6 ca Gemini; 13 ca còn lại giữ trạng thái **CHUA DO**, không suy diễn nguyên nhân từ fallback retrieval.

| Ca | Nhóm | Bằng chứng P3 và đối chiếu gold |
|---|---|---|
| `ret-004` | (e) P1 miss không tái hiện | Gemini dịch đúng ý; P3 top-1 `45ca4e442c72df44:19` là gold. |
| `ret-005` | (e) P1 miss không tái hiện | Gemini hỏi đúng phương trình ước tính năng lượng trẻ em; P3 top-1 `45ca4e442c72df44:12` là gold. |
| `ret-006` | (e) P1 miss không tái hiện | P3 top-1 `45ca4e442c72df44:1` chứa danh sách DRV; P1 top-5 tập trung trang 75–76. |
| `ret-017` | (d) Gold không hỗ trợ đủ câu hỏi | Bản dịch hợp nghĩa; gold tr. 221 không nêu nhóm người. P3 có cùng tài liệu ở tr. 223 nhưng không chứng minh nhóm nguy cơ. |
| `ret-019` | CHUA DO | Gemini translation rate-limited (`AdvisorRateLimitError`); không gán (a)–(e). |
| `ret-020` | (d) Gold hẹp/sai tài liệu | Bản dịch đúng ý; P3 top-1 `4a2d709d614cd466:1` trực tiếp định nghĩa BMI, còn gold hiện tại trỏ tài liệu/trang khác. |
| `ret-021` | CHUA DO | Gemini translation rate-limited (`AdvisorRateLimitError`); không gán (a)–(e). |
| `ret-023` | CHUA DO | Gemini translation rate-limited (`AdvisorRateLimitError`); không gán (a)–(e). |
| `ret-024` | CHUA DO | Gemini translation rate-limited (`AdvisorRateLimitError`); không gán (a)–(e). |
| `ret-025` | CHUA DO | Gemini translation rate-limited (`AdvisorRateLimitError`); không gán (a)–(e). |
| `ret-026` | CHUA DO | Gemini translation rate-limited (`AdvisorRateLimitError`); không gán (a)–(e). |
| `ret-027` | CHUA DO | Gemini translation rate-limited (`AdvisorRateLimitError`); không gán (a)–(e). |
| `ret-029` | (d) Gold không có fact được hỏi | Bản dịch đúng ý; chunk gold tại `8b5b434137ca46bf:3` chỉ là điều hướng, không so sánh định lượng năng lượng. |
| `ret-040` | CHUA DO | Gemini translation rate-limited (`AdvisorRateLimitError`); follow-up giữ nguyên, không gán (a)–(e). |
| `ret-047` | CHUA DO | Gemini translation rate-limited (`AdvisorRateLimitError`); không gán (a)–(e). |
| `ret-061` | CHUA DO | Gemini translation rate-limited (`AdvisorRateLimitError`); không gán (a)–(e). |
| `ret-067` | CHUA DO | Gemini translation rate-limited (`AdvisorRateLimitError`); không gán (a)–(e). |
| `ret-069` | CHUA DO | Gemini translation rate-limited (`AdvisorRateLimitError`); không gán (a)–(e). |
| `ret-070` | CHUA DO | Gemini translation rate-limited (`AdvisorRateLimitError`); không gán (a)–(e). |

| Nhóm | Số ca đã phân loại | Ví dụ/bằng chứng |
|---|---:|---|
| (a) Dịch/viết lại kém | 0 xác nhận | 6 bản dịch quan sát được đều giữ đúng ý chính; 13 ca không có bản dịch do quota. Không gán lỗi nếu thiếu bằng chứng. |
| (b) Ngôn ngữ dịch làm lệch BM25/E5 | 0 xác nhận | Chưa có ca đủ trace chứng minh dịch đúng nhưng nhánh BM25/E5 làm mất gold. |
| (c) Lỗi cấu hình/embedding | 0 xác nhận | Cùng embedding/collection và cờ retrieval; không phát hiện lệch cấu hình/embedding. |
| (d) Gold hẹp/sai/không trả lời câu hỏi | 3 | `ret-017`, `ret-020`, `ret-029`; đối chiếu nội dung nguồn nêu ở bảng và [`retrieval_gold_review.md`](../../retrieval_gold_review.md). |
| (e) Khác — P1 miss không tái hiện | 3 | `ret-004`, `ret-005`, `ret-006`; P3 Gemini tìm thấy gold trong top-5, nhưng artifact P1 không chứa translation/branch để xác định vì sao khác. |
| Chưa phân loại | 13 | `ret-019`, `ret-021`, `ret-023`, `ret-024`, `ret-025`, `ret-026`, `ret-027`, `ret-040`, `ret-047`, `ret-061`, `ret-067`, `ret-069`, `ret-070`: retry vẫn 429, status CHUA DO. |

## Định nghĩa nhãn `evidence_sufficiency`

Trong `evaluate_answers.py`, `failure_causes` là phân loại sau khi advisor trả lời, không phải sự kiện runtime của cổng sufficiency. Evaluator thêm nhãn khi (1) câu answerable bị từ chối ở đúng route kỳ vọng, hoặc (2) câu unanswerable không bị từ chối ở đúng route kỳ vọng. Cổng runtime chỉ được khẳng định là nguyên nhân khi trace `sufficiency.reason` xác nhận, ví dụ `insufficient_evidence_support` hoặc `below_reranker_threshold`.

`BaselineEvidenceSufficiencyPolicy` so `EvidenceItem.relevance_score` với `MIN_SEMANTIC_SUPPORT_SCORE=0.72`; đây không phải `rerank_score`. Điểm này thường là RRF, nhưng exact-phrase hits được gán `score=1.0` trước khi vào evidence; đồng thời code gán `rerank_score=10.0` cho exact hit, không phải điểm do cross-encoder tính ra. Chỉ gọi ngưỡng semantic là nguyên nhân nếu `sufficiency.reason` cho thấy nhánh đó đã được xét; nhánh lexical có thể cho qua trước đó. Reranker bật không đồng nghĩa ngưỡng reranker bật: `RERANKER_SCORE_THRESHOLD=null` vô hiệu hóa riêng cổng ngưỡng rerank; rerank vẫn sắp xếp candidates.

Trong answer P1, evaluator gắn `evidence_sufficiency` cho 22 ca Qwen và 14 ca Gemini. Đây là nhãn hậu kiểm, **không chứng minh** runtime gate đã chặn. P3 miss-case traces ghi score, ngưỡng và `decision_branch` cho retrieval; chưa có phép đo lại answer-mode đầy đủ để gán nguyên nhân runtime cho 22/14 ca đó. Các nguyên nhân runtime trên answer cases: **CHƯA ĐO**.

## Các ca CHƯA ĐO

- Tại thời điểm P3, full baseline gold v2 (retrieval 70, answer 40, judge, E2E 30) **CHƯA ĐO** do chưa có duyệt gold cụ thể; P1 khi đó được giữ làm baseline gold v1. Sau khi được duyệt, P4 đã áp dụng gold-v2 và đo các hạng mục theo artifact trong `report_p4.md`. P3 retrieval traces là chẩn đoán 19 ca, không thay thế KPI retrieval 70 ca.
- Trong Gemini P3 trace, 13/19 ca vẫn **CHUA DO** sau retry tuần tự/pause 60s do HTTP 429 khi dịch; chúng vẫn nằm trong mẫu 19 và không được tính là pass/fail.
- Một lần thử làm mới Qwen trace sau đó gặp `AdvisorTimeoutError` ngay `ret-004`; lần chạy không hoàn tất đã bị dừng và artifact dở dang không được giữ. Báo cáo dùng trace Qwen đã hoàn tất 19/19 trước đó; Ollama vẫn liệt kê `qwen3:4b-instruct`.
- Answer-mode nguyên nhân runtime cho 22 ca Qwen/14 ca Gemini mang nhãn hậu kiểm `evidence_sufficiency`: **CHƯA ĐO**.
- Gold changes và changelog cho history/removed cases: **chưa làm**; không thay follow-up bằng câu độc lập khi áp dụng sau duyệt.

## Một lát sửa duy nhất được đề xuất tại P3

**Đề xuất P3:** dùng một query translator dùng chung, được pin độc lập với provider sinh câu trả lời, để Gemini không phụ thuộc quota dịch của model trả lời. Thay đổi này chưa được thực hiện trong P3; P4 triển khai riêng translator, không đồng thời sửa ranking, sufficiency threshold, validator hay prompt.

- **Bằng chứng hiện có:** Gemini bị 429 ở bản dịch **13/19** ca ngay cả khi pause 60s và retry; Qwen đo được **19/19**. Với 6 bản dịch Gemini thành công, các truy vấn quan sát được giữ đúng ý; đây là vấn đề khả dụng/khả năng so sánh provider, chưa phải bằng chứng rằng đổi translator làm tăng recall.
- **Rủi ro:** translator dùng chung có thể giảm chất lượng thuật ngữ hoặc làm thay đổi thứ hạng ở cả hai provider; thay đổi này không sửa gold sai.
- **Kế hoạch đo tại P3:** chỉ thử trên `eval/retrieval_questions_dev.json`; giữ nguyên model sinh đáp án, embedding, collection và flags khác; ghi translation success/429, recall và false retrieval. Nếu đạt quality gate trên dev, chạy `eval/retrieval_questions.json` một lần làm holdout, không tune theo holdout và không sửa gold.
- **Điều kiện dừng tại P3:** nếu dev không cải thiện độ phủ dịch mà không làm giảm Recall@5/tăng false retrieval, không áp dụng lát này; không gộp thêm thay đổi ranking/threshold.

## Kiểm thử, tài liệu và quyết định

- Typed `AdvisorRateLimitError` ban đầu bị phân loại là `ERROR` và không bật cờ translation 429; hai test hồi quy tái hiện lỗi. Sau khi nhận diện exception type và cause chain: focused tests **7 passed**.
- Full backend: **866 passed, 10 skipped, 0 failed, 2 warnings**; `scripts/data/validate_eval_dataset.py`: **PASS**. Frontend: **32 passed**; `npm run build`: **PASS** (445 modules).
- Đã chạy lại tests sau bản sửa lỗi rate-limit. Qwen trace đủ 19 ca; Gemini trace đủ checkpoint 19 ca, trong đó 13 CHUA DO được giữ nguyên mẫu số. Báo cáo P3 đã hoàn tất và được push lên `main` tại commit `957d442`.

### Trạng thái sau P3

Người dùng đã duyệt toàn bộ đề xuất trong `gold_review.md` và `retrieval_gold_review.md`; các quyết định này được thực hiện trong P4. Không còn mục chờ duyệt từ P3. Các thay đổi P4 tiếp theo được theo dõi riêng, không thuộc commit P3.
