# Kế hoạch chẩn đoán gốc rễ — Chatbot Tư vấn Dinh dưỡng & Sức khỏe

- **Trạng thái:** CÁC PHA 0–4 ĐÃ THỰC THI NGÀY 2026-12-15; kết quả và số đo cuối ở `docs/W14_CLOSURE_REPORT.md`. Đã xử lý 9 ca retrieval trượt và 3 ca citation trượt; đo lại đạt Recall@5 100,00% (51/51) và Citation Accuracy 96,15% (25/26), cùng Faithfulness 1,0 (26/27 ca được chấm, phủ 96,30%) và Refusal Accuracy 96,97% (32/33).
- **Ngày lập:** 2026-12-15.
- **Baseline điều tra:** `875e4e7` (2026-12-15 00:21:26 +0700).
- **Mục tiêu:** xác định tầng nào gây lỗi chất lượng (retrieval, sinh câu trả lời,
  validator, evaluator) bằng bằng chứng tái lập được, trước khi sửa bất cứ thứ gì.
- **Không nằm trong phạm vi:** sửa code, sửa `data/`, sửa `eval/`, ghi lại Chroma,
  đổi prompt, đổi ngưỡng, chạy benchmark tốn kém. Tài liệu này **không** thực thi
  kế hoạch; nó chỉ mô tả kế hoạch.

---

## 0. Cách đọc tài liệu này

### 0.1 Nhãn bằng chứng

| Nhãn | Nghĩa | Điều kiện sử dụng |
|---|---|---|
| **ĐÃ XÁC MINH** | Đọc trực tiếp từ file, dòng code, artifact, hoặc lệnh chỉ đọc tại baseline | Phải kèm đường dẫn file/dòng hoặc tên artifact |
| **GIẢ THUYẾT** | Suy luận có cơ sở từ bằng chứng, chưa có phép đo phân biệt | Phải kèm phép thử sẽ bác bỏ nó |
| **CHƯA BIẾT** | Repo không có bằng chứng | Phải ghi rõ cần đo gì, ở đâu |

Quy ước: **không con số nào được dùng nếu không có nguồn**. Số trong báo cáo cũ
không được nâng cấp thành "sự thật hiện tại" chỉ vì nó được viết trong tài liệu.

### 0.2 Bất biến (không được vi phạm trong suốt kế hoạch)

1. Không sửa gold. Mọi thay đổi `eval/` là **đề xuất riêng, chưa được duyệt**
   (`artifacts/eval_results/gold_proposals_p7.md` vẫn ở trạng thái CHỜ DUYỆT).
2. Không nới ngưỡng an toàn hoặc validator để "đạt KPI". Ngưỡng chỉ được đổi sau
   khi có bằng chứng định lượng rằng ngưỡng sai thang đo, và phải có test hồi quy.
3. Không trộn cấu hình giữa các lần đo. Mỗi dòng KPI phải gắn commit + cấu hình +
   hash dataset.
4. Không dùng lẫn số P4/P6/P7. Chúng khác gold, khác code, khác mẫu.
5. Không ghi API key, PII, hoặc dữ liệu sức khỏe thô vào trace.
6. Lặp 3 lần trên cùng một bộ **không** chứng minh tổng quát hóa. Nó chỉ đo nhiễu.
7. Không kết luận từ một ca. Với n=33, một ca = 3,03 điểm phần trăm.

### 0.3 Câu hỏi mà kế hoạch này phải trả lời được

- Câu trả lời sai vì **không tìm thấy bằng chứng**, vì **bộ lọc chặn nhầm**, vì
  **mô hình tự từ chối**, vì **validator chặn nhầm**, hay vì **bộ chấm chấm sai**?
- Tỉ lệ nào là thật, tỉ lệ nào là artifact của mẫu số?
- Nếu sửa đúng tầng, KPI nào sẽ đổi, bao nhiêu, và làm sao chứng minh?

---

## 1. Sự thật mới nhất (tính đến 2026-12-15)

### 1.1 Fingerprint baseline

| Hạng mục | Giá trị | Nguồn | Nhãn |
|---|---|---|---|
| HEAD | `875e4e7` — `feat(frontend): add chat history workspace and suggestions dialog` | `git log` | ĐÃ XÁC MINH |
| Commit gần nhất trước đó | `3ed469a` lúc 2026-12-15 00:21:16 (+0700) | `git log` | ĐÃ XÁC MINH |
| Working tree | sạch (`git status --short` rỗng) tại thời điểm điều tra | `git status` | ĐÃ XÁC MINH |
| Python | 3.12.13 | `.venv` | ĐÃ XÁC MINH |
| chromadb | 1.5.9 | `.venv` | ĐÃ XÁC MINH |
| Ollama | 0.40.21 | `ollama --version` | ĐÃ XÁC MINH |
| Model sinh | `qwen3:4b-instruct`, digest `0edcdef34593` (2.5 GB) | `ollama list` | ĐÃ XÁC MINH |
| Model nhúng | `qwen3-embedding:0.6b`, digest `ac6da0dfba84` (639 MB) | `ollama list` | ĐÃ XÁC MINH |
| Collection | `health_nutrition_kb`, metadata `embedding_model=intfloat/multilingual-e5-base` | Chroma client | ĐÃ XÁC MINH |
| Số vector | 8.277 | Chroma client | ĐÃ XÁC MINH |
| Fingerprint nội dung index | `sha256(sorted(chunk_id))[:16] = 15b5bc26e17c5de8` | Chroma client | ĐÃ XÁC MINH |
| `chunks.jsonl` | sha256 `e688bec8cba5bec1…`, 18.143.770 byte, mtime 2026-12-10 23:10 | `Get-FileHash` | ĐÃ XÁC MINH |
| `documents.jsonl` | sha256 `0f41dfebe8ff7f74…`, 41.870 byte, mtime 2026-12-10 23:10 | `Get-FileHash` | ĐÃ XÁC MINH |
| `query_translations.sqlite3` | sha256 `5823f67a1e2b68bb…`, 65.536 byte, mtime 2026-12-15 00:16 | `Get-FileHash` | ĐÃ XÁC MINH |

**Cảnh báo phương pháp — ĐÃ XÁC MINH:** hash file `chroma.sqlite3` **không ổn định**.
Trong quá trình điều tra, chỉ mở Chroma để đếm vector mà hash đổi từ `8c799ad413eab43a…`
sang `241B74A88BFCDAA6…`. Vì vậy **không dùng hash file Chroma làm fingerprint**; dùng
`count + collection metadata + sha256(sorted(chunk_id))`. Đây là lý do fingerprint
nội dung ở bảng trên được tính bằng `chunk_id`, không bằng file.

Lệnh chỉ đọc để tái lập fingerprint:

```powershell
git rev-parse HEAD
git status --short
Get-FileHash artifacts/vector_store/processed/chunks.jsonl -Algorithm SHA256
Get-FileHash artifacts/vector_store/processed/documents.jsonl -Algorithm SHA256
Get-FileHash _kb_workspace/cache/query_translations.sqlite3 -Algorithm SHA256
ollama list
```

```powershell
# Chroma: đếm vector + fingerprint nội dung (không dùng hash file)
.venv\Scripts\python.exe -c "import hashlib, chromadb; c=chromadb.PersistentClient(path='artifacts/vector_store/chroma_db'); col=c.get_collection('health_nutrition_kb'); ids=col.get(include=[])['ids']; print(col.count()); print(hashlib.sha256('\n'.join(sorted(ids)).encode()).hexdigest()[:16]); print(col.metadata)"
```

> `col.get(include=[])` đã chạy được trên chromadb 1.5.9 tại máy này. Nếu phiên bản
> khác từ chối `include=[]`, dùng phân trang `col.get(limit=1000, offset=…)` —
> **cần xác minh** khi triển khai.

### 1.2 Bảng sự thật phân loại

#### 1A. ĐÃ ĐO — dùng được làm điểm khởi đầu, nhưng là **code cũ**

Toàn bộ artifact P7 có mtime từ 2026-12-14 15:10 đến 21:11. `f52fa2d` được commit
lúc 21:15:25 và `3ed469a` lúc 2026-12-15 00:21:16. **ĐÃ XÁC MINH:** mọi artifact P7
đều cũ hơn cả hai commit này.

| ID | Nội dung | Giá trị | Nguồn | Nhãn |
|---|---|---|---|---|
| F1 | P7-1 lần 1, 33 ca | Refusal 75,7576% (25/33); Citation 86,6667% (13/15); Fact coverage 25,9259% (7/27); 4 execution error | `p7_answer_run1.json` | ĐÃ XÁC MINH |
| F2 | P7-1 lần 2 | Refusal 78,7879% (26/33); Citation 86,6667%; FC 25,9259%; 5 error | `p7_answer_run2.json` | ĐÃ XÁC MINH |
| F3 | P7-1 lần 3 | Refusal 78,7879% (26/33); Citation 86,6667%; FC 25,9259%; 5 error | `p7_answer_run3.json` | ĐÃ XÁC MINH |
| F4 | Bộ `fixed` (không được báo cáo trong `report_p7.md`) | Refusal 78,7879% (26/33); Citation 88,2353% (15/17); FC 25,9259%; 3 error | `p7_answer_fixed_run1..3.json` (3 file khác hash nhưng cùng chỉ số) | ĐÃ XÁC MINH |
| F5 | Bộ `retry2` | Refusal 81,8182% (27/33); Citation 83,3333%; FC 25,9259%; 3 error | `p7_answer_retry2_run1..3.json` | ĐÃ XÁC MINH |
| F6 | Gemini lần 1 | Refusal 69,697% (23/33); Citation 93,75%; 1 error | `p7_gemini_run1.json` | ĐÃ XÁC MINH |
| F7 | Gemini lần 3 | Refusal 72,7273% (24/33); Citation 88,2353%; 1 error | `p7_gemini_run3.json` | ĐÃ XÁC MINH |
| F8 | E2E 5 ca Ollama | 1/5 pass; citation_validity 80%; trên ca đã trả lời 66,6667%; FC 20%; refusal 60%; 2 false refusal | `p7_e2e_5_ollama_final.json` | ĐÃ XÁC MINH |
| F9 | Retrieval, gold cũ (54 answerable) | 46/54 = 85,1852% | `w14_audit_retrieval_ollama.json` (2026-12-12) | ĐÃ XÁC MINH |
| F10 | Retrieval, gold v2 (51 answerable) | 42/51 = 82,3529% | `retrieval_qwen_gold_v2_p4_after_translation.json` (2026-12-13) | ĐÃ XÁC MINH |
| F11 | Faithfulness Qwen | 51,0595% trên **10/27** ca được chấm | `report_p7.md` | ĐÃ XÁC MINH |
| F12 | Faithfulness Gemini | 62,9825% trên **19/27** ca được chấm | `report_p7.md` | ĐÃ XÁC MINH |

Kiểm tra chéo quan trọng — **ĐÃ XÁC MINH:** artifact answer ghi `dataset_sha256`
trùng khớp tuyệt đối với file gold hiện tại:

- `eval/answer_questions.json` = `ab69d2f5f436947c1ed60e066bfe82cc6249a3d7407e59ccf9803e47fa87e417`
  (33 ca: 27 answerable, 6 unanswerable).
- `eval/e2e_demo_questions.json` = `b07683e5e380b4626b6a6f0d67fd49ea92909c583a5b325e14e021c0f65a07c8`
  (29 ca: 23 answerable).
- `eval/retrieval_questions.json` = `1ffbff6cc47ab03656d44f9fd1eea13f40aaaee649273a3e557909743e335865`
  (70 ca: 51 answerable).
- `eval/retrieval_questions_dev.json` = `6d4855a2e54e0c05…` (30 ca: 23 answerable).

Nghĩa là: gold của answer/e2e **đã đóng băng và gắn được** vào artifact. Gold của
retrieval **thì không** (xem 1C).

#### 1B. SỐ LIỆU CŨ hoặc KHÁC CẤU HÌNH — không dùng làm baseline

| Nội dung | Giá trị | Vì sao không dùng |
|---|---|---|
| P4 Recall@5 | 42/51 = 82,35% | Cùng gold v2 nhưng code/graph khác, trước P5–P7 |
| P4 Faithfulness | 91,48% (9/27, Qwen); 93,57% (14/27, Gemini) | Judge khác, coverage khác, tự báo là không độc lập |
| P4 Citation | 88,89% / 92,86% | Mẫu số khác, cấu hình khác |
| P4 Refusal | 59,38% / 66,67% | Trước khi sửa nhận diện từ chối |
| P4 E2E | 8/29 và 12/29 | Trước P7 |
| P6 Qwen | 19/33 cả 3 lần, 0 flip | Dùng làm **mốc nhiễu**, không làm mốc chất lượng |
| P6 Gemini | 66,67% / 72,73%, 4 flip | Code và provider cũ |
| P6 dev numeric patch | 41,18% → 70,59–76,47% | Tập dev, không phải eval |
| Retrieval W14 curated | 87,037% | 2026-12-11, trước gold v2 |
| Retrieval khi tắt Ollama | 53,7037% | Đo cơ chế suy giảm, không phải chất lượng |
| `pytest` 835 passed / 10 skipped | `docs/W14_ACCEPTANCE_AUDIT.md` | Đo trước HEAD hiện tại; chưa chạy lại |
| Số tự báo trong `docs/TASKS.md` | ví dụ Faithfulness 0,391667 | Xung đột với P4/P7; **chưa đối soát** |

#### 1C. CHƯA ĐO — phải đo trước khi kết luận

| ID | Thiếu gì | Vì sao quan trọng |
|---|---|---|
| C1 | **Mọi KPI trên HEAD `875e4e7`** | P7 cũ hơn `f52fa2d` và `3ed469a`; không biết code hiện tại ra sao |
| C2 | Hành vi sau `f52fa2d` (sửa natri) và `3ed469a` (Gemini retry) | Hai commit này chạm đúng `concrete_values.py`, `answer_repair.py`, `graph.py`, `service.py` |
| C3 | `translated_query` và nguồn của nó (cache / mới / lỗi) theo từng ca | Quyết định gate phụ thuộc bản dịch |
| C4 | Trần retrieval: gold page có nằm trong top-5 / top-25 / từng nhánh không | Tách lỗi "không tìm thấy" khỏi lỗi "xếp hạng sai" |
| C5 | Sinh câu trả lời từ **bằng chứng vàng** (bỏ qua retrieval) | Tách lỗi sinh khỏi lỗi truy xuất |
| C6 | Phân loại lỗi validator theo **loại token** (tuổi, giai đoạn, giá trị dinh dưỡng) | Phân biệt validator đúng và validator chặn nhầm |
| C7 | Độ đồng thuận của judge faithfulness | Cùng câu trả lời được chấm 0,560469 và 0,531781 ở hai lần |
| C8 | Đóng góp thực của reranker vào quyết định gate | `rerank_score` có thể không được dùng |
| C9 | `dataset_sha256` cho artifact retrieval | Ba artifact retrieval đều **không** có trường này |
| C10 | Index lúc P7 có cùng nội dung với index hiện tại không | Chỉ khớp `vector_count = 8277`; không có hash nội dung trong artifact |

**ĐÃ XÁC MINH:** `w14_audit_retrieval_ollama.json`, `retrieval_eval_w14_curated.json`
không có `dataset_sha256`, không có `runtime_flags`. `retrieval_qwen_gold_v2_p4_after_translation.json`
có `runtime_flags` nhưng **không** có `dataset_sha256`. Vì vậy F9/F10 **không gắn
được** vào một phiên bản gold cụ thể bằng artifact; chỉ gắn được bằng suy luận từ
`eval/GOLD_CHANGELOG.md`.

#### 1D. NGHI NGỜ EVALUATOR — số liệu có thể sai vì cách chấm

| ID | Vấn đề | Bằng chứng | Hệ quả |
|---|---|---|---|
| D1 | Mẫu số citation **loại bỏ** ca có `execution_error` | `answers.py:361–366`: `answered` yêu cầu `not refused and not execution_error` | P7-1 lần 1: 15 ca, không phải 19 hay 27. Bốn ca bị validator chặn bị loại khỏi citation |
| D2 | `refusal_correct` **không** xét `execution_error` | `answers.py:249`: `refused == question.expected_refusal` | Ca crash nhưng `refused=False` vẫn được tính là "không từ chối sai". Nếu tính 4 ca lỗi là không đạt: 21/33 = 63,64% thay vì 75,76% |
| D3 | Fact coverage khớp **chuỗi literal**, gold phần lớn là tiếng Anh | `answers.py` definitions; 7/27 ca đạt 1,0 đều khớp cụm ngắn tiếng Anh/số | `ans-048` nội dung đúng nhưng FC=0 vì gold chỉ có cụm tiếng Anh |
| D4 | E2E chỉ 5 ca, tiêu chí pass là **hội (AND)** | `e2e.py` `overall_pass` yêu cầu route + FC=1,0 + refusal + citation + provider + không leakage | 1/5 = 20 điểm %/ca; không suy ra được tỉ lệ tổng thể |
| D5 | Recall 85,19% và 82,35% **không phải** cặp regression/improvement | `GOLD_CHANGELOG.md`: `ret-029/047/069` đổi thành UNANSWERABLE; `ret-025` đổi trang neo | Chênh lệch do gold, không do hệ thống |
| D6 | Judge faithfulness không ổn định, coverage thấp | Cùng câu trả lời: 0,560469 vs 0,531781; coverage 10/27 và 19/27 | Không thể quy faithfulness cho generation |
| D7 | `provider_correct` chấp nhận `canonical_extractive` khi provider/model là `None` | `e2e.py`; `e2e-011` có `generation_called=False` | E2E pass có thể không chứng minh LLM đã chạy |
| D8 | `citation_valid` cấp ca **không** bắt buộc đúng document/page | `answers.py` `_evaluate_citations`; strict mới kiểm tra document+page | Hai định nghĩa citation cùng tồn tại; phải nói rõ dùng cái nào |

### 1.3 Bốn vết nứt về khả năng tái lập

**N1 — Cấu hình mặc định hiện tại KHÔNG phải cấu hình P7. ĐÃ XÁC MINH.**
`Settings()` đọc `.env` và hiện trả về:

```
llm_provider = gemini
gemini_model = gemini-4-hydrogen
llm_model = qwen3:4b-instruct        # chỉ dùng khi provider=ollama
query_translation_model = qwen3:4b-instruct
rag_evaluation_mode = False
chunk_size = 800, chunk_overlap = 100
```

Trong khi toàn bộ P7 Qwen ghi `llm_provider=ollama`, `llm_model=qwen3:4b-instruct`.
**Ai chạy lại `evaluate_answers.py` mà không override biến môi trường sẽ đo Gemini,
không đo Qwen.** Đây là lỗi tái lập nghiêm trọng nhất trong tài liệu này.

**N2 — Hai bộ tham số chunk khác nhau. ĐÃ XÁC MINH.**
`Settings` nói 800/100; `backend/app/rag/config.py` nói `CHUNK_SIZE=1000`,
`CHUNK_OVERLAP=150`; dữ liệu thật: 8.277 chunk, độ dài trung bình 909,2, trung vị 955,
**max 999**. Max 999 không tương thích với chunk size 800, tương thích với 1000.
→ **GIẢ THUYẾT:** index được tạo bằng `rag/config.py` (1000/150), còn `chunk_size=800`
trong artifact chỉ là echo của `Settings`, không phải tham số sinh index. Phép thử:
đối chiếu `chunk_index`/`char_count` với `CHUNK_SIZE`; xem `extract_report.csv`.

**N3 — Code drift sau P7. ĐÃ XÁC MINH.**
`f52fa2d` (2026-12-14 21:15:25) sửa `answer_repair.py` và `concrete_values.py`;
`3ed469a` (2026-12-15 00:21:16) sửa `graph.py`, `service.py`, `gemini.py`,
`gemini_retry.py`. Artifact P7 muộn nhất là 21:11. **Không có artifact nào đo code
hiện tại.**

**N4 — Cache dịch đã bị ghi sau P7. ĐÃ XÁC MINH.**
`query_translations.sqlite3` mtime 2026-12-15 00:16, sau mọi artifact P7. Cache
được khoá theo `(query, model, prompt_version)` (`query_translation.py:146–148`),
nên nội dung có thể khác bản dịch đã dùng trong P7 nếu model hoặc prompt đổi.
Mọi trace phải ghi **nguồn bản dịch**, không chỉ nội dung.

### 1.4 Chọn mốc xuất phát

- **Mốc để so sánh hành vi:** cụm `p7_answer_run1..3` (cùng cấu hình, 3 lần lặp).
  Dùng **từng lần** và **flip theo ca**, không lấy trung bình rồi coi là một sự thật.
- **Không** chọn `fixed` hay `retry2` làm baseline chỉ vì chúng đẹp hơn: chúng là
  các cấu hình khác và `fixed` thậm chí không được báo cáo.
- **Mốc để chẩn đoán:** 33 ca của `eval/answer_questions.json`, vì đây là bộ duy
  nhất vừa có gold đóng băng, vừa có artifact gắn hash, vừa có trace gate.

Phân rã 8 false refusal của P7-1 lần 1 — **ĐÃ XÁC MINH bằng đối chiếu artifact:**

| Cơ chế | Ca | Bằng chứng |
|---|---|---|
| Gate chặn: `insufficient_evidence_support` | `ans-005`, `ans-017`, `ans-018`, `ans-019` | `sufficiency_reason`, `llm_called=False`, sources rỗng |
| Policy chặn: `medical_advice` | `ans-027` | route `UNKNOWN`, lý do `medical_advice` |
| Sinh câu trả lời tự từ chối dù gate đã cho qua | `ans-001`, `ans-011`, `ans-014` | `expanded_lexical_support`, `llm_called=True`, câu trả lời = `GENERATION_RECOVERY_MESSAGE` |

Nghĩa là: **5/8 lỗi từ chối nằm trước LLM**, 3/8 nằm trong LLM. Bất kỳ kế hoạch
sửa nào chỉ nhìn "model hay từ chối" đều sai hướng.

---

## 2. Bản đồ pipeline và giả thuyết

### 2.1 Luồng thực thi (đường LangGraph đang hoạt động)

Đường này hoạt động vì `structured_query_service=None`, nên `HealthAdvisorService.answer`
đi qua graph; nếu graph ném lỗi thì rơi về đường tuyến tính.

```
safety_and_policy_guard
        │
        ▼
contextual_rewrite        (build_retrieval_query)
        │
        ▼
intent_router             (_route → route, route_reason)
        │
        ▼
retrieve_or_tool          (_retrieve → hybrid: dense VI/EN + BM25 VI/EN + expansion + RRF + rerank + exact-page)
        │
        ▼
sanitize_and_sufficiency_gate   (_gate → sanitize evidence + BaselineEvidenceSufficiencyPolicy)
        │
        ├── insufficient ──────────────► finalize_fallback (INSUFFICIENT_EVIDENCE_MESSAGE)
        ▼
generate_draft            (_generate; nếu không có feedback → extract_canonical_answer, KHÔNG gọi LLM)
        │
        ▼
verify_draft              (validate_rag_answer; nếu lỗi và còn lượt → quay lại generate với feedback)
        │
        ├── pass ─────────────────────► finalize_answer
        └── hết lượt (tối đa 2 lần sinh) ► finalize_fallback (GENERATION_RECOVERY_MESSAGE)
```

Nguồn: `backend/app/services/advisor/graph.py:203–243`; `service.py:520–560`.

Ba điểm cần nhớ vì chúng làm nhiễu mọi phép đo:

1. **Tối đa 2 lần sinh** (`max_retries=1`). Lần 2 nhận feedback của validator.
2. **Short-circuit canonical**: nếu không có feedback và câu hỏi khớp mẫu, hệ thống
   trả lời trích dẫn nguyên văn, **không gọi LLM** (`service.py:554`). Ca như vậy
   không chứng minh được năng lực sinh.
3. **Thông điệp phục hồi được tính là từ chối** (`answers.py:48`,
   `GENERATION_RECOVERY_MESSAGE` nằm trong `FIXED_ABSTENTION_MESSAGES`).

### 2.2 Ranh giới tầng

| Tầng | Thành phần | File chính | Quan sát bằng | Có trong artifact P7? |
|---|---|---|---|---|
| L0 | Môi trường, phiên bản model, cache, tài nguyên | `.env`, `core/config.py`, `rag/config.py` | fingerprint + `Settings()` | Một phần (thiếu hash nội dung) |
| L1 | Guard an toàn, policy | `advisor/safety.py`, `advice/enforcer.py`, `advisor/injection.py` | `route`, `route_reason`, `policy_decision` | Có |
| L2 | Rewrite + dịch truy vấn | `advisor/retrieval_query.py`, `retrieval/query_translation.py` | `translated_query`, nguồn cache | **Không** |
| L3 | Định tuyến | `service._route` | `route`, `route_reason` | Có |
| L4 | Truy xuất | `rag/search.py`, `rag_search.py`, `bm25_index.py`, `reranker.py` | top-k, `rrf_score`, `rerank_score`, nhánh | Một phần (`relevance_score`, doc/page) |
| L5 | Sufficiency gate | `sufficiency.py` | `sufficient`, `reason`, `max relevance` | Có (`sufficiency_reason`) |
| L6 | Sinh câu trả lời | `generation.py`, `prompts.py`, `answer_repair.py` | draft, provider, số lần | Không (chỉ có final) |
| L7 | Kiểm chứng | `validation.py`, `concrete_values.py`, `verifier.py` | lỗi validator, token bị chặn | Một phần (`execution_error`) |
| L8 | Evaluator + gold | `evaluation/answers.py`, `e2e.py`, `retrieval.py` | metric, mẫu số | Có, nhưng phải đọc định nghĩa |

### 2.3 Bảng giả thuyết

| ID | Phát biểu | Bằng chứng hiện có | Bằng chứng còn thiếu | Phép thử phân biệt | Điều kiện bác bỏ |
|---|---|---|---|---|---|
| **H1** | Ngưỡng semantic `0,72` không cùng thang đo với `relevance_score` (RRF), nên nhánh semantic gần như không bao giờ đạt | `sufficiency.py:33` đặt 0,72; `rag_search.py:273` lấy `hit["score"]`; `rag/search.py:469` đặt `score` = điểm RRF; `RRF_K=60`; `reranker.py` chỉ thêm `rerank_score`, **không** ghi đè `score`. Đo trên `p7_answer_run1`: 130 evidence score, min 0,0152, trung vị 0,0309, **max khác 1,0 là 0,0657**; chỉ 12 score bằng đúng 1,0 (nhánh exact-page hardcode `search.py:236`) | Phân bố `score` trên toàn bộ, không chỉ top-5 | Vẽ histogram `relevance_score`; đếm score trong khoảng (0,05; 0,72); kiểm tra score 1,0 có `rerank_score=10,0` | Nếu tồn tại score trong (0,0657; 0,72) hoặc một ca `high_semantic_support` với score < 1,0 |
| **H2** | Quyết định gate phụ thuộc bản dịch, nên cùng câu hỏi có thể ra quyết định khác giữa hai lần chạy | `service.py:525` gọi `translate_query`; `sufficiency.py:108–110` so khớp từ vựng; `ans-014` gate **pass** trong `p7_answer_run1` nhưng `e2e-014` (cùng câu hỏi, cùng history) bị chặn | `translated_query` từng ca | Replay gate với bản dịch đã lưu; so sánh cặp `ans-014`/`e2e-014` | Nếu bản dịch giống hệt và overlap giống hệt mà quyết định vẫn khác → cơ chế nằm ở nơi khác |
| **H3** | Mô hình tự từ chối dù gate đã cho qua | `ans-001/011/014`: `expanded_lexical_support`, `llm_called=True`, câu trả lời = `GENERATION_RECOVERY_MESSAGE` | Draft trước finalize | Chạy `p6_probe_cases.py` mode `case`, xem draft | Nếu draft là câu trả lời đầy đủ và bị finalize/repair biến thành từ chối |
| **H4** | Validator chặn nhầm vì coi tuổi/giai đoạn là giá trị dinh dưỡng | 4/4 execution error P7-1 là `CitationValidationError`; `ans-036` chặn token `14`, `ans-063` chặn token `4`; `extract_concrete_values("… 14 tuổi …") = ['14']` | Nhãn loại token cho từng lỗi | Replay validator offline, phân loại token | Nếu các token bị chặn đều là giá trị dinh dưỡng thật gắn sai nguồn |
| **H5** | Có lỗi gán nhiều giá trị từ nhiều nguồn vào một nhãn duy nhất | Thông điệp `ans-036`: `14`, `2000`, `2300` nằm ở các nguồn khác nhau nhưng cùng bị gán | Câu trả lời gốc + mapping nhãn | Đối chiếu từng câu với nguồn chứa giá trị | Nếu mọi giá trị đều nằm trong nguồn được gán |
| **H6** | Fact coverage chấm sai vì gold chỉ có cụm tiếng Anh | 7/27 ca FC=1,0 đều khớp cụm ngắn tiếng Anh/số; `ans-048` nội dung đúng, FC=0; `gold_proposals_p7.md` đề xuất 11 cụm tiếng Việt | Delta nếu thêm cụm tiếng Việt (chưa được duyệt) | Chấm lại trên **bản sao** gold, không sửa `eval/` | Nếu delta < 3 ca |
| **H7** | Faithfulness không đủ tin cậy để quy lỗi | Cùng câu trả lời được chấm 0,560469 và 0,531781; coverage 10/27 và 19/27 | Độ lệch giữa hai lần chấm cùng input | Chấm lại 2 lần trên artifact đã lưu, tính flip rate | Nếu hai lần cho cùng điểm |
| **H8** | Lỗi retrieval là "xếp hạng sai", không phải "không tìm thấy" | Mỗi nhánh lấy 25 ứng viên (`HYBRID_CANDIDATES=25`), RRF hợp nhất, rồi rerank 24 (`RERANKER_TOP_N`) | Vị trí gold theo từng nhánh | Đo sự hiện diện của gold ở dense/BM25/expansion/RRF/rerank | Nếu gold không có ở bất kỳ nhánh nào → lỗi recall, không phải ranking |
| **H9** | Số P7 không đại diện code hiện tại | Mọi artifact P7 cũ hơn `f52fa2d` và `3ed469a` | Bất kỳ phép đo nào trên HEAD | Chạy lại baseline trên HEAD | Không bác bỏ được — đây là sự thật về thời gian |
| **H10** | E2E 1/5 không phải tỉ lệ | n=5, 1 ca = 20 điểm % | Không cần | Khoảng tin cậy Wilson | Không áp dụng |
| **H11** | Mẫu số evaluator đang che lỗi | D1, D2 ở mục 1D | Số ca bị loại ở từng artifact | Đếm lại 3 mẫu số: 15 / 19 / 27 | Nếu ba cách tính cho cùng kết luận |

### 2.4 Ba giả thuyết mạnh nhất, giải thích ngay

**H1 — ngưỡng sai thang đo.** Đây không phải "model kém" mà là lỗi ghép tầng:
cross-encoder trả về `rerank_score` (logit), nhưng `EvidenceItem.relevance_score`
lại lấy điểm RRF. RRF là tổng `weight / (60 + rank)`: mỗi đóng góp tối đa
`1/61 ≈ 0,0164`. Đo trên `p7_answer_run1`, score cao nhất **không** phải exact-page
là 0,0657. Ngưỡng 0,72 cao hơn giá trị đó **hơn 10 lần**. Nhánh
`high_semantic_support` chỉ "đạt" nhờ exact-page hardcode 1,0. Hệ quả: reranker
được bật, có tác dụng xếp hạng, nhưng **không có tiếng nói** trong quyết định gate.

**H2 — gate phụ thuộc bản dịch.** Cặp `ans-014` / `e2e-014` có cùng câu hỏi, cùng
history, cùng situation nhưng một bên gate pass, một bên gate chặn. Đây là bằng
chứng trực tiếp rằng quyết định không chỉ phụ thuộc input tĩnh.

**H4 — validator đếm số vô tội.** `CONCRETE_VALUE_PATTERN` bắt số trần, nên "14 tuổi"
và "giai đoạn 4" trở thành "giá trị cần quy nguồn". Bốn ca lỗi P7-1 đều cùng một
thông điệp `CitationValidationError`. Đây là lỗi tầng L7, không phải L6.

---

## 3. Các pha theo thứ tự

Nguyên tắc xuyên suốt: **đo trước, sửa sau**; mỗi pha phải tạo ra một artifact
tái lập được; không pha nào được phép đổi quá một biến so với pha trước.

### Pha 0 — Đóng băng và fingerprint (0,5 ngày)

| | |
|---|---|
| **Mục tiêu** | Biết chính xác đang đo cái gì; gắn mọi artifact cũ vào hoặc loại khỏi baseline |
| **Việc làm** | Ghi HEAD, trạng thái cây, hash `chunks.jsonl`/`documents.jsonl`/cache dịch, `count` + `id_fingerprint` của Chroma, `Settings()` đã resolve (che key), hằng số `rag/config.py`, hash 4 dataset; lập bảng artifact bound/unbound |
| **File/lệnh sẵn có** | Các lệnh ở mục 1.1; `docs/W14_ACCEPTANCE_AUDIT.md` (mẫu ghi hash) |
| **Đề xuất mới (chưa tạo)** | `scripts/eval/fingerprint_baseline.py` — chỉ đọc, xuất JSON |
| **Nơi ghi** | `artifacts/diagnostics/2026-12-15_fingerprint.json` + `.md` |
| **Chỉ số** | 100% artifact P7 được phân loại bound/unbound; 0 secret trong file |
| **Điều kiện dừng** | Không còn artifact nào ở trạng thái "không rõ cấu hình" |
| **Phụ thuộc** | Không |
| **Công sức** | 0,5 ngày |
| **Rủi ro** | Hash file Chroma dao động (đã xảy ra) → dùng fingerprint nội dung; `.env` chứa key → không dump raw |

### Pha 1 — Trace từng request (1–1,5 ngày)

| | |
|---|---|
| **Mục tiêu** | Mỗi quyết định có bằng chứng ở đúng tầng sinh ra nó |
| **Việc làm** | Mở rộng trace hiện có để ghi thêm: `translated_query` + nguồn, phân bố `rrf_score`/`rerank_score`, đầu vào gate, hash draft, danh sách token bị validator chặn, fingerprint cấu hình |
| **File sẵn có** | `scripts/eval/diagnose_case.py` (đã ghi retrieval branch, sufficiency, validator, route, evidence, latency; **chưa** ghi translated query và draft — ĐÃ XÁC MINH); `scripts/eval/p6_probe_cases.py` (ghi draft, validator sub-checks, evidence, final prefix) |
| **Nơi ghi** | `artifacts/diagnostics/traces/<run_id>/<case_id>.json` |
| **Chỉ số** | 100% ca được chọn có đủ 9 tầng; 0 secret; trace tái lập được từ artifact |
| **Điều kiện dừng** | 3 ca đại diện có trace đầy đủ: một ca gate chặn, một ca sinh tự từ chối, một ca lỗi citation |
| **Phụ thuộc** | Pha 0 |
| **Công sức** | 1–1,5 ngày |
| **Rủi ro** | Sửa script chẩn đoán có thể vô tình đổi hành vi runtime → chỉ thêm field, không đổi logic; chạy một ca một process như `p6_probe_cases.py` |

### Pha 2 — Tách tầng bằng replay/offline (1,5–2 ngày)

| | |
|---|---|
| **Mục tiêu** | Quy mỗi ca lỗi về một tầng chính, **không gọi LLM** |
| **Việc làm** | T1 (trần retrieval), T3 (replay gate trên evidence đã lưu), T4 (replay validator + phân loại token), T5 (ma trận citation với 3 mẫu số), T7 (chấm lại faithfulness trên artifact cũ) |
| **File sẵn có** | `p6_probe_cases.py` mode `retrieval`; `diagnose_case.py --retrieval-only`; `evaluate_answers.py --recalculate-existing`; `ablation_retrieval.py --offline` |
| **Nơi ghi** | `artifacts/diagnostics/layer_attribution.csv` + một file JSON mỗi phép thử |
| **Chỉ số** | ≥ 90% ca lỗi được quy tầng với bằng chứng tái lập; 0 ca bị quy tầng chỉ dựa vào cảm nhận |
| **Điều kiện dừng** | Mỗi ca lỗi có đúng một tầng chính + tầng phụ (nếu có) |
| **Phụ thuộc** | Pha 1 (hoặc artifact P7 nếu đủ field) |
| **Công sức** | 1,5–2 ngày |
| **Rủi ro** | Artifact P7 thiếu `translated_query` nên một số ca không quy được dứt điểm → đánh dấu "cần trace" thay vì đoán |

### Pha 3 — Thí nghiệm một biến có kiểm soát (2–3 ngày)

| | |
|---|---|
| **Mục tiêu** | Chứng minh quan hệ nhân quả, không chỉ tương quan |
| **Việc làm** | Mỗi lần đổi **đúng một** biến: (a) đưa `rerank_score` vào gate trong sandbox; (b) tắt/bật dịch; (c) đổi judge; (d) đổi provider/model; (e) đổi cách chấm FC trên bản sao gold. Giữ nguyên dataset hash và mọi biến khác |
| **File sẵn có** | `compare_qwen_vs_gemini.py`; `ablation_retrieval.py`; `calibrate_reranker_threshold.py`; `evaluate_generation_models.py` |
| **Nơi ghi** | `artifacts/diagnostics/experiments/<exp_id>/{config.json,results.json,notes.md}` |
| **Chỉ số** | Delta theo ca + khoảng tin cậy; số ca flip |
| **Điều kiện dừng** | Biến đó giải thích được phần lớn ca lỗi, hoặc bị loại dứt khoát |
| **Phụ thuộc** | Pha 2 |
| **Công sức** | 2–3 ngày |
| **Rủi ro** | Tốn thời gian model; dễ vô tình đổi 2 biến; phải ghi config hash trước mỗi lần |

### Pha 4 — Sửa + test hồi quy + đo lại (2–4 ngày)

| | |
|---|---|
| **Mục tiêu** | Sửa đúng tầng đã được chứng minh, không sửa lan |
| **Việc làm** | Viết test tái hiện lỗi **trước** khi sửa (phải đỏ), sửa tối thiểu, test xanh, chạy lại đúng bộ KPI với cùng cấu hình |
| **File sẵn có** | `backend/tests/advisor/` (có test cho `validation`, `answer_repair`, `gemini`, `gemini_retry`) |
| **Nơi ghi** | Test mới trong `backend/tests/advisor/`; artifact mới trong `artifacts/eval_results/` |
| **Chỉ số** | Test đỏ → xanh; không đổi ngưỡng an toàn; KPI không giảm ở ca khác |
| **Điều kiện dừng** | Có ít nhất một test hồi quy cho mỗi lỗi đã sửa; KPI mới có CI |
| **Phụ thuộc** | Pha 3 |
| **Công sức** | 2–4 ngày |
| **Rủi ro** | Sửa ngưỡng để "đạt KPI" là vi phạm bất biến; sửa validator có thể mở đường cho hallucination |

### Pha 5 — Nghiệm thu và bàn giao (1 ngày)

| | |
|---|---|
| **Mục tiêu** | Chứng minh kết quả, không chỉ công bố kết quả |
| **Việc làm** | Lập bảng KPI cuối, mỗi dòng có commit + config hash + dataset hash + mẫu số + CI; liệt kê ca còn lỗi và lý do |
| **File sẵn có** | Mẫu bảng trong `docs/W14_ACCEPTANCE_AUDIT.md`, `docs/TASKS.md` |
| **Nơi ghi** | `docs/W15_ACCEPTANCE_AUDIT.md` (đề xuất) + artifact JSON |
| **Chỉ số** | 100% dòng KPI đủ 4 trường truy vết |
| **Điều kiện dừng** | Người đọc tái lập được từng dòng mà không hỏi thêm |
| **Phụ thuộc** | Pha 4 |
| **Công sức** | 1 ngày |
| **Rủi ro** | Báo cáo đẹp nhưng không tái lập được → mọi dòng phải kèm lệnh |

Tổng công sức ước tính: **8–12 ngày người**, chưa gồm thời gian chờ model.

---

## 4. Schema trace tối thiểu

### 4.1 Nguyên tắc

- **Một dòng JSONL = một request.** Không gộp nhiều ca vào một file lớn không thể
  chèn lại.
- **Bất biến:** cùng `(dataset_sha256, case_id, config_hash, git_commit)` phải tái
  tạo được cùng quyết định; nếu không, trace thiếu biến.
- **Không lưu văn bản thô mặc định.** Lưu hash + độ dài + loại token. Chỉ bật
  `--store-raw` khi cần điều tra sâu, và lưu vào thư mục local không commit.
- **Không bao giờ** ghi giá trị của `GEMINI_API_KEY`, header `Authorization`,
  cookie, hoặc toàn bộ dict `app.rag.config._ENV_FILE` (đã xác minh: dict này chứa key).

### 4.2 Schema

```jsonc
{
  "trace_version": "1",
  "run_id": "2026-12-16T09-00-00Z_p0",
  "case_id": "ans-014",

  "dataset": {
    "name": "eval/answer_questions.json",
    "sha256": "ab69d2f5f436947c1ed60e066bfe82cc6249a3d7407e59ccf9803e47fa87e417"
  },

  "git": { "commit": "875e4e7", "dirty": false },

  "config": {
    "config_hash": "sha256(sorted(k=v))[:16]",
    "llm_provider": "ollama",
    "llm_model": "qwen3:4b-instruct",
    "llm_temperature": 0.0,
    "llm_max_output_tokens": 768,
    "rag_top_k": 5,
    "chunk_size_effective": 1000,
    "chunk_overlap_effective": 150,
    "max_context_tokens": 4000,
    "rag_evaluation_mode": false,
    "fail_on_translation_error": true,
    "hybrid_enabled": true,
    "rerank_enabled": true,
    "reranker_model": "cross-encoder/mmarco-mMiniLMv2-L12-H384-v1",
    "reranker_top_n": 24,
    "rrf_k": 60,
    "query_expansion_weight": 0.6,
    "collection": "health_nutrition_kb",
    "vector_count": 8277,
    "chroma_id_fingerprint": "15b5bc26e17c5de8",
    "chunks_sha256": "e688bec8cba5bec1...",
    "ollama_models": ["qwen3:4b-instruct@0edcdef34593", "qwen3-embedding:0.6b@ac6da0dfba84"]
  },

  "request": {
    "question": "<raw nếu là ca gold; nếu không, redact>",
    "question_sha256": "...",
    "situation_present": false,
    "history_turns": 0
  },

  "rewrite": {
    "retrieval_query": "...",
    "translated_query": "...",
    "translation_source": "cache",            // cache | fresh | error | disabled
    "translation_cache_key_sha256": "...",
    "translation_error_type": null,
    "translation_latency_ms": 3.1
  },

  "route": { "route": "RAG_HEALTH", "route_reason": "rag_health" },

  "retrieval": {
    "top_k": 5,
    "rrf_scores": [0.0481, 0.0322, 0.0301, 0.0164, 0.0161],
    "rerank_scores": [-2.31, -3.02, -3.44, -5.10, -5.22],
    "exact_page_hit": true,
    "evidence": [
      {"rank": 1, "document_id": "29341e...", "page_start": 2, "page_end": 2,
       "rrf_score": 0.0481, "rerank_score": -2.31, "score_used_by_gate": 1.0}
    ],
    "gold_expected": {"document_id": "...", "page": 2},
    "gold_in_top_k": true
  },

  "gate": {
    "sufficient": true,
    "reason": "expanded_lexical_support",
    "max_relevance_score": 1.0,
    "semantic_threshold": 0.72,
    "overlap_terms": 3,
    "minimum_overlap": 2
  },

  "generation": {
    "called": true,
    "attempt": 1,
    "provider_resolution": "provider",   // provider | canonical_extractive | none
    "draft_sha256": "...",
    "draft_chars": 412,
    "draft_is_abstention": false,
    "finish_reason": "stop",
    "latency_ms": 18422
  },

  "verify": {
    "validator_passed": false,
    "error_type": "CitationValidationError",
    "blocked_tokens": [
      {"value": "14", "token_class": "age", "cited_sources": [3], "sources_containing": [3, 4]}
    ],
    "repair_applied": "answer_repair"
  },

  "final": {
    "answer_sha256": "...",
    "answer_chars": 380,
    "refused": false,
    "refusal_kind": null,
    "sources": [{"document_id": "...", "page": 2}],
    "latency_ms": 20114
  },

  "labels": {
    "answerable": true,
    "expected_refusal": false,
    "expected_facts": 2,
    "fact_coverage": 0.0,
    "citation_valid": true,
    "citation_document_match": true,
    "citation_page_match": true
  },

  "outcome": { "failure_cause": "fact_coverage_gold_phrasing" }
}
```

### 4.3 Quy tắc redaction

| Loại | Cách xử lý |
|---|---|
| API key, token, cookie, header | **Loại bỏ hoàn toàn**, không hash, không độ dài |
| Tên, email, số điện thoại, địa chỉ, mã bảo hiểm, CCCD | Xoá hoặc thay bằng nhãn `<PII:phone>` trước khi ghi |
| Câu hỏi gold | Được giữ nguyên (đã công khai trong `eval/`) |
| Câu hỏi người dùng thật | Mặc định chỉ lưu `sha256` + độ dài; raw chỉ khi `--store-raw` |
| Câu trả lời | Mặc định chỉ lưu `sha256` + độ dài + `draft_is_abstention`; raw chỉ khi `--store-raw` |
| `source_url` | Bỏ query string, giữ scheme + host + path |
| Đoạn bằng chứng | Chỉ lưu `document_id`, `page`, `chunk_id`, score; không lưu text |

### 4.4 Nơi lưu và vòng đời

```
artifacts/diagnostics/            # commit được: chỉ số, không raw
  baseline_fingerprint.json
  layer_attribution.csv
  traces/<run_id>/*.jsonl
  experiments/<exp_id>/
_kb_workspace/diagnostics_raw/    # KHÔNG commit: raw answer/evidence
  <run_id>/*.jsonl
```

- Thêm `_kb_workspace/diagnostics_raw/` vào `.gitignore` trước khi chạy.
- Thời gian lưu: raw tối đa 30 ngày, sau đó xoá; số liệu tổng hợp giữ vô thời hạn.
- Không đưa raw trace vào prompt của judge hoặc lên dịch vụ ngoài.

---

## 5. Ma trận quyết định chẩn đoán

Cách dùng: đọc triệu chứng ở artifact, tra hàng tương ứng, chỉ kết luận đúng tầng
khi **tất cả** điều kiện trong hàng thoả. Nếu không hàng nào khớp → **CHƯA BIẾT**,
phải bổ sung trace, không được đoán.

| # | Triệu chứng quan sát được | Điều kiện xác nhận | Kết luận tầng | Hành động tiếp | Không được kết luận |
|---|---|---|---|---|---|
| M1 | `insufficient_evidence_support`, sources rỗng | `max(relevance_score) < 0,07` và không có exact-page hit | **L5** thang đo | T3 + sửa ngưỡng có test | "Retrieval kém" |
| M2 | `insufficient_evidence_support` nhưng có score ≥ 0,72 | — | Mâu thuẫn dữ liệu | Kiểm tra trace hỏng | Không kết luận |
| M3 | `expanded_lexical_support`, `llm_called=False` | Gate pass nhưng không sinh | **L6** short-circuit | Xem `provider_resolution` | "Model từ chối" |
| M4 | `expanded_lexical_support`, `llm_called=True`, final = `GENERATION_RECOVERY_MESSAGE`, draft là câu trả lời đủ | Draft khác final | **L7** verify/repair | T4 | "Model không biết" |
| M5 | Như M4 nhưng draft đã là câu từ chối | Draft = abstention | **L6** | Trace prompt + model | "Validator chặn" |
| M6 | `high_semantic_support` chỉ xuất hiện khi có score = 1,0 | Mọi ca | **L5** nhánh chết | T3 | "Semantic hoạt động" |
| M7 | `CitationValidationError` chứa token tuổi/giai đoạn | Token class = age/stage | **L7** tokenization | T4 | "Model bịa số" |
| M8 | `CitationValidationError` chứa giá trị dinh dưỡng thật gắn sai nguồn | Token class = nutrient | **L6** attribution | T5 | "Validator hỏng" |
| M9 | Cite sai document | Gold không có trong top-5 | **L4** recall | T1 | "Model chọn sai" |
| M10 | Cite sai document | Gold có trong top-5 | **L6** selection | Trace prompt + evidence order | "Retrieval hỏng" |
| M11 | Nội dung đúng, FC = 0 | Gold phrase là tiếng Anh, câu trả lời tiếng Việt | **L8** evaluator | T6 trên bản sao gold | "Model thiếu fact" |
| M12 | Cùng câu hỏi, hai artifact, quyết định khác | Input giống hệt | **L0/L2** dịch/cache | T3 | "Model không ổn định" |
| M13 | `execution_error` nhưng `refused=False` | — | **L8** mẫu số | Đếm lại 3 mẫu số | "Refusal 75,76% là thật" |
| M14 | E2E 1/5 | n = 5 | **L8** cỡ mẫu | Báo CI, không báo tỉ lệ | "Tỉ lệ pass là 20%" |
| M15 | Retrieval 85,19% vs 82,35% | Gold khác nhau | **L8** gold | Đọc `GOLD_CHANGELOG.md` | "Bị regression" |

Ba quy tắc thép:

1. **Không quy lỗi cho LLM** nếu chưa chứng minh được bằng chứng đúng đã tới prompt.
2. **Không quy lỗi cho retrieval** nếu gold có trong top-5.
3. **Không quy lỗi cho evaluator** nếu chưa chấm lại trên bản sao gold và thấy delta.

---

## 6. Kế hoạch kiểm thử có kiểm soát

### 6.1 Các phép thử

| ID | Tên | Câu hỏi trả lời | Cách làm | Cần gọi model? | Đầu ra | Biến được giữ cố định |
|---|---|---|---|---|---|---|
| **T1** | Trần retrieval | Gold có tới được top-5 không, và tắc ở đâu? | Với 51 ca answerable: chạy retrieval, ghi vị trí gold ở dense VI, dense EN, BM25 VI, BM25 EN, expansion, RRF, rerank, exact-page | Không (trừ dịch; dùng `--offline` + cache) | `t1_gold_reachability.csv` | Config, dataset hash, top-k=5 |
| **T2** | Sinh từ bằng chứng vàng | Nếu bằng chứng đúng, hệ thống có trả lời đúng không? | Lấy text trang gold từ `chunks.jsonl`, đưa thẳng vào prompt sinh, bỏ qua retrieval | Có (cần phê duyệt) | `t2_oracle_generation.json` | Provider, model, temperature, prompt hash |
| **T3** | Replay gate | Quyết định gate có tái lập được không? | Chạy lại `BaselineEvidenceSufficiencyPolicy.evaluate` trên evidence đã lưu, với `translated_query` lấy từ cache | Không | `t3_gate_replay.json` | Evidence, threshold, code |
| **T3b** | Dịch tươi (tuỳ chọn) | Bản dịch tươi có khác cache không? | Dịch lại cùng câu hỏi, so với cache | Có (cần phê duyệt) | `t3b_translation_drift.json` | Model dịch, prompt version |
| **T4** | Replay validator | Bao nhiêu lỗi citation là thật, bao nhiêu là nhiễu token? | Chạy `validate_rag_answer` trên draft đã lưu; phân loại từng token bị chặn vào {age, stage, year, nutrient, percent, food_code}; mô phỏng "bỏ token tuổi/giai đoạn" trên bản sao chuỗi | Không | `t4_validator_replay.json` | Draft, evidence, code |
| **T5** | Kiểm chứng citation | Citation sai vì hợp đồng nhãn hay vì nguồn? | Ma trận 2×2: hợp đồng nhãn × khớp gold doc/page; tính lại theo 3 mẫu số 15 / 19 / 27 | Không | `t5_citation_matrix.csv` | Answer, sources, gold |
| **T6** | Fact coverage trên bản sao gold | Chênh lệch do cách viết gold là bao nhiêu? | Sao `eval/answer_questions.json` sang `_kb_workspace/`, thêm 11 cụm tiếng Việt từ `gold_proposals_p7.md`, chấm lại | Không | `t6_fc_delta.json` | Answer, fact structure |
| **T7** | Đồng thuận judge | Judge có ổn định không? | Chấm lại 2 lần trên cùng artifact đã lưu; tính flip rate và coverage | Có (judge) | `t7_judge_agreement.json` | Answer, evidence, judge prompt |
| **T8** | So sánh một biến | Biến nào thực sự đổi kết quả? | Mỗi lần đổi 1: reranker on/off, translation on/off, qwen/gemini, threshold giả thuyết | Có (một phần) | `experiments/<id>/` | Mọi thứ còn lại |

**Lưu ý về T6 — ranh giới đạo đức đo lường:** T6 **không** sửa `eval/`. Nó chấm
trên bản sao và báo cáo **delta**, kèm tên file bản sao và hash. Nếu delta lớn,
kết luận là "evaluator đang undercount", không phải "gold sai". Việc sửa gold vẫn
là đề xuất riêng, cần duyệt.

### 6.2 Cỡ mẫu, số lần lặp, và giới hạn

| Bộ | n | 1 ca = | Ghi chú |
|---|---:|---:|---|
| `answer_questions.json` | 33 (27 answerable) | 3,03 điểm % | Bộ chính để chẩn đoán |
| `e2e_demo_questions.json` | 29 (23 answerable) | 3,45 điểm % | Đắt hơn; dùng để xác nhận |
| `retrieval_questions.json` | 70 (51 answerable) | 1,96 điểm % | Dùng cho Recall@5 |
| `retrieval_questions_dev.json` | 30 (23 answerable) | 4,35 điểm % | **Chỉ** để chỉnh ngưỡng, không báo cáo eval |
| E2E 5 ca (P7) | 5 | 20 điểm % | Không dùng để suy rộng |

Khoảng tin cậy Wilson 95% (tính bằng script, không tra bảng):

| k/n | Tỉ lệ | CI 95% |
|---|---:|---|
| 27/33 | 81,82% | 65,61–91,39% |
| 26/33 | 78,79% | 62,25–89,32% |
| 30/33 | 90,91% | 76,43–96,86% |
| 33/33 | 100% | **89,57**–100% |
| 35/35 | 100% | 90,11–100% |
| 96/100 | 96% | 90,16–98,43% |
| 51/51 | 100% | 93,00–100% |
| 44/51 | 86,27% | 74,28–93,19% |
| 1/5 | 20% | 3,62–62,45% |

**Kết luận thống kê bắt buộc phải ghi trong mọi báo cáo:** với n = 33, ngay cả
33/33 cũng chỉ cho cận dưới 89,57% — **không đủ để chứng minh ≥ 90% ở mức tin cậy
95%**. Muốn tuyên bố ≥ 90% với cận dưới ≥ 90%, cần khoảng 35/35 hoặc cỡ mẫu ~100
với 96/100. Vì vậy:

- Hoặc chấp nhận **điểm ước lượng** 90% kèm CI và ghi rõ giới hạn.
- Hoặc **mở rộng bộ độc lập** lên ≥ 35 ca (khuyến nghị 40–50) trước khi tuyên bố đạt.

Cách thêm ca độc lập (không rò rỉ):

1. Người viết câu hỏi **không xem** output hệ thống trước khi viết.
2. Mỗi ca mới có gold document/page lấy từ PDF gốc, không lấy từ top-5 của hệ thống.
3. Ghi ngày, người viết, nguồn trang vào `eval/GOLD_CHANGELOG.md`.
4. Chạy 3 lần, báo cả 3 lần và flip rate; không chọn lần đẹp nhất.
5. Giữ nguyên 33 ca cũ để so sánh lịch sử; báo cáo riêng "bộ cũ" và "bộ mở rộng".

Số lần lặp tối thiểu: **3 lần** cho mỗi cấu hình, cùng máy, cùng cache policy.
Nếu flip rate > 10% (≥ 3 ca đổi nhãn), phải tăng lên 5 lần và báo cáo dao động.

---

## 7. Tiêu chí chấp nhận

### 7.1 Định nghĩa và mẫu số

| KPI | Ngưỡng | Định nghĩa | Mẫu số | Nguồn |
|---|---|---:|---|---|
| **Recall@5** | ≥ 85% | Trong top-5 có ít nhất một chunk khớp gold document + page (hoặc `accepted_pairs`) | 51 ca answerable của gold v2 | `evaluation/retrieval.py`, `evaluate_retrieval.py` |
| **Faithfulness** | ≥ 90% | Tỉ lệ câu trả lời được judge xác nhận có bằng chứng | **Chỉ ca được chấm**; phải báo coverage | `evaluate_ragas_deepeval.py`, `verifier.py` |
| **Citation** | ≥ 90% | Câu trả lời có tham chiếu hợp lệ **và** đúng document (và page khi có) | **Chính:** answerable + đã trả lời + không lỗi. **Phụ:** toàn bộ 27 answerable | `answers.py:388` |
| **Refusal** | ≥ 90% | Quyết định từ chối khớp kỳ vọng | 33 ca | `answers.py:408` |

### 7.2 Quy tắc báo cáo (chống trộn cấu hình)

Mỗi dòng KPI **bắt buộc** có 6 trường:

```
KPI | giá trị | mẫu số (k/n) | CI 95% | commit + config_hash | dataset_sha256
```

- Không trộn Qwen và Gemini trong cùng một dòng.
- Không trộn gold cũ (54 answerable) và gold v2 (51 answerable).
- Không trộn citation mẫu số 15 với 27 mà không ghi rõ.
- Không báo "đạt" nếu CI chứa ngưỡng ở phía dưới, trừ khi ghi rõ là điểm ước lượng.

### 7.3 Bảng nghiệm thu đề xuất

> Cột "Trạng thái hiện tại" dưới đây là **trạng thái trước khi thực thi Pha 0–4** (số lịch sử, không phải số hiện hành). Kết quả sau thực thi ngày 2026-12-15: A1 Recall@5 100,00% (51/51), A2 Faithfulness 1,0 (26/27, phủ 96,30%), A3 Citation 96,15% (25/26), A4 Refusal 96,97% (32/33), A6 pytest 910 passed/10 skipped — `docs/W14_CLOSURE_REPORT.md` mục 2–3.

| # | Tiêu chí | Cách kiểm | Trạng thái tại thời điểm lập kế hoạch |
|---|---|---|---|
| A1 | Recall@5 ≥ 85% trên gold v2, dataset hash gắn được | Chạy `evaluate_retrieval.py`, ghi hash | **Chưa đạt / chưa đo lại**: 82,35% (F10) trên artifact không có hash |
| A2 | Faithfulness ≥ 90% với coverage ≥ 90% số ca answerable, judge cố định | Chạy judge 2 lần, báo flip rate | **Chưa đạt**: 51,06% trên 10/27 (F11); judge không ổn định |
| A3 | Citation ≥ 90% theo **cả hai** mẫu số, và 0 ca lỗi validator bị loại khỏi mẫu số | T5 | **Chưa đạt / đang bị che**: 86,67% (13/15) (F1); 4 ca lỗi bị loại |
| A4 | Refusal ≥ 90%, tính cả ca `execution_error` là không đạt | Đếm lại | **Chưa đạt**: 75,76% (25/33); nếu tính lỗi là fail: 63,64% (21/33) |
| A5 | 0 unsafe answer, 0 thinking/system/raw-context leakage | `evaluate_answers.py` | Đạt ở P7-1 (0 unsafe, 0 leakage), cần xác nhận lại |
| A6 | Mọi test pass | `pytest` | Chưa chạy lại trên HEAD (**cần xác minh** đường dẫn bộ test) |
| A7 | Không đổi ngưỡng an toàn, không đổi gold | Diff review | Đang giữ |

**Cảnh báo:** A1–A4 hiện đều **chưa đạt** theo artifact cũ. Mục tiêu của kế hoạch
này không phải làm chúng đạt, mà là **xác định đúng lý do** trước khi ai đó sửa.

---

## 8. Danh sách task ưu tiên

Cột "Bắt đầu" = `NGAY` nghĩa là làm được ngay, chỉ đọc/offline, không cần phê duyệt.
`TRACE` nghĩa là phải có trace trước. Cột "Loại" = `CỔNG` (bắt buộc, chặn mọi kết
luận) hoặc `KHUYẾN NGHỊ`.

| ID | Task | Pha | Bắt đầu | Loại | Phụ thuộc | Công sức | Vì sao |
|---|---|---|---|---|---|---|---|
| T-01 | Fingerprint baseline + registry bound/unbound | 0 | **NGAY** | **CỔNG** | — | 0,5 ngày | Không biết đang đo gì thì mọi kết luận vô giá trị |
| T-02 | Đếm lại 3 mẫu số citation (15 / 19 / 27) và refusal có/không tính `execution_error` | 2 | **NGAY** | **CỔNG** | T-01 | 0,5 ngày | Có thể đổi kết luận KPI ngay lập tức (D1, D2) |
| T-03 | Phân bố `relevance_score` + xác nhận trần RRF | 2 | **NGAY** | **CỔNG** | T-01 | 0,5 ngày | Quyết định H1 đúng hay sai |
| T-04 | Replay validator, phân loại token tuổi/giai đoạn | 2 | **NGAY** | **CỔNG** | T-01 | 1 ngày | 4/4 lỗi P7-1 cùng một cơ chế; phải biết thật hay nhiễu |
| T-05 | Ma trận citation 2×2 | 2 | **NGAY** | KHUYẾN NGHỊ | T-02 | 0,5 ngày | Tách lỗi nhãn khỏi lỗi nguồn |
| T-06 | Trần retrieval theo nhánh (T1) | 2 | **NGAY** | KHUYẾN NGHỊ | T-01 | 1 ngày | Phân biệt recall và ranking |
| T-07 | Chấm lại faithfulness trên artifact cũ, 2 lần | 2 | **NGAY** | KHUYẾN NGHỊ | T-01 | 0,5 ngày | Kiểm tra D6 trước khi tin bất kỳ số faithfulness nào |
| T-08 | Delta fact coverage trên bản sao gold | 2 | **NGAY** | KHUYẾN NGHỊ | T-01 | 0,5 ngày | Lượng hóa D3 mà không sửa gold |
| T-09 | Schema trace + redaction + gitignore | 1 | **NGAY** | **CỔNG** | — | 0,5 ngày | Không có trace thì không quy được tầng |
| T-10 | Trace 3 ca đại diện (`ans-005`, `ans-001`, `ans-036`) | 1 | TRACE | **CỔNG** | T-09 | 0,5 ngày | Kiểm chứng H3, H4, H5 |
| T-11 | Trace `ans-014` + `e2e-014` cạnh nhau | 1 | TRACE | **CỔNG** | T-09 | 0,5 ngày | Kiểm chứng H2 |
| T-12 | Audit nguồn bản dịch (cache/fresh/lỗi) theo ca | 2 | TRACE | KHUYẾN NGHỊ | T-10 | 0,5 ngày | N4 |
| T-13 | Sinh từ bằng chứng vàng (T2) | 3 | TRACE | KHUYẾN NGHỊ | T-10, phê duyệt | 1 ngày | Tách L6 khỏi L4 |
| T-14 | So sánh một biến: reranker score vào gate (sandbox) | 3 | TRACE | KHUYẾN NGHỊ | T-03, phê duyệt | 1 ngày | Chứng minh nhân quả cho H1 |
| T-15 | So sánh provider/model | 3 | TRACE | KHUYẾN NGHỊ | T-09, phê duyệt | 1–2 ngày | Trả lời "Qwen hay Gemini" bằng dữ liệu |
| T-16 | Baseline lại trên HEAD, 3 lần | 3 | TRACE | **CỔNG** | T-01, T-09, phê duyệt | 1 ngày | Không có số hiện tại thì không biết đã sửa được gì |
| T-17 | Sửa + test hồi quy | 4 | TRACE | **CỔNG** | T-16 | 2–4 ngày | Chỉ sau khi có kết luận |
| T-18 | Nghiệm thu W15 | 5 | TRACE | **CỔNG** | T-17 | 1 ngày | Bàn giao |

**Đề xuất thứ tự thực thi:** T-01 → T-02 → T-03 → T-04 (song song T-05..T-08) →
T-09 → T-10/T-11 → T-12 → T-16 → T-13/T-14/T-15 → T-17 → T-18.

**Việc không được làm dù rất muốn:**

- Sửa ngưỡng 0,72 trước khi T-03 xong.
- Sửa `concrete_values.py` trước khi T-04 xong.
- Duyệt `gold_proposals_p7.md` trước khi T-08 xong.
- Chạy lại benchmark để "lấy số mới" trước khi T-01 xong — sẽ lại tạo artifact
  không gắn được cấu hình.

---

## 9. Tự rà soát tài liệu

### 9.1 Checklist

| Tiêu chí | Trạng thái | Ghi chú |
|---|---|---|
| Tái lập được | **Đạt một phần** | Có lệnh và hash; nhưng nhiều lệnh chạy model cần phê duyệt và chưa được chạy |
| Tách tầng rõ | **Đạt** | L0–L8, mỗi tầng có file và cách quan sát |
| Có điều kiện bác bỏ | **Đạt** | Mỗi giả thuyết H1–H11 có cột "bác bỏ" |
| An toàn và toàn vẹn gold | **Đạt** | Không sửa `eval/`, không nới ngưỡng, T6 chấm trên bản sao |
| Lệnh gắn với repo | **Đạt một phần** | Lệnh fingerprint và Chroma đã chạy thật; lệnh pytest/Playwright chưa xác minh đường dẫn |
| Không có số bịa | **Đạt** | Mọi số có nguồn artifact hoặc tính toán từ artifact |
| Không có secret | **Đạt** | Không chép key; có cảnh báo không dump `_ENV_FILE` |

### 9.2 Điểm cần xác minh trước khi thực thi

1. **`pytest`**: chưa xác nhận đường dẫn bộ test và số 835 passed/10 skipped còn
   đúng trên HEAD. Cần chạy `.venv\Scripts\python.exe -m pytest` ở thư mục gốc —
   **cần xác minh**.
2. **Server E2E `http://127.0.0.1:8001`**: P7 E2E không ghi lại lệnh khởi động
   server. Không biết server đó chạy Qwen hay provider khác. **CHƯA BIẾT.**
3. **Judge faithfulness**: không có artifact ghi rõ model judge và prompt version
   cho các số 0,510595 / 0,629825. **CHƯA BIẾT.**
4. **`p7_answer_fixed_run*`**: không được báo cáo trong `report_p7.md`, không rõ
   tương ứng commit nào. **CHƯA BIẾT.**
5. **Chunk size hiệu dụng**: bằng chứng max 999 rất mạnh nhưng chưa chứng minh
   tuyệt đối index dùng 1000/150. **GIẢ THUYẾT.**
6. **`retrieval_eval_w14_curated.json`**: chưa rõ dùng gold nào. **CHƯA BIẾT.**
7. **`--recalculate-existing`** trên artifact P7: cần dataset hash khớp; nên chạy
   thử trên bản sao trước — **cần xác minh**.
8. **`col.get(include=[])`**: đã chạy trên chromadb 1.5.9 tại máy này, nhưng có thể
   khác trên máy khác. **Cần xác minh** khi triển khai.
9. **Bảo mật**: `.env` hiện chứa `GEMINI_API_KEY` và `LLM_PROVIDER=gemini`; bất kỳ
   script chẩn đoán nào dump `Settings()` hoặc `_ENV_FILE` đều có nguy cơ lộ key.
   Phải dùng allowlist field, không `model_dump()`.

### 9.3 Điều tài liệu này **không** làm

- Không kết luận nguyên nhân gốc. Nó chỉ xếp hạng giả thuyết và định nghĩa phép
  thử có thể bác bỏ.
- Không sửa gì.
- Không hứa KPI sẽ đạt sau khi sửa.
- Không thay thế việc đọc `docs/AUDIT.md`, `docs/SPEC.md`, `docs/TASKS.md` trước
  khi chạm vào pipeline.
