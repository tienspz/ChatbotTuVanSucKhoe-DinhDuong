# Bao cao Giai doan 4 - Gold v2 va translator pin

## Branch va pham vi

- Nhanh: `main`
- Tag: `gold-v1 = e493f6e`, `gold-v2 = b3d9119`
- Dataset gold v2: answer 33, E2E 29, retrieval 70
- Embedding: `intfloat/multilingual-e5-base`
- Collection: `health_nutrition_kb`, 8277 vectors
- Query translator: provider/model `ollama/qwen3:4b-instruct`, prompt `query-translation-v1`, cache SQLite
- Answer providers: `ollama/qwen3:4b-instruct` va `gemini/gemini-3.5-flash-lite`
- Reranker: bat; `RERANKER_SCORE_THRESHOLD = null`
- API E2E: `127.0.0.1:8001`; cang 8000 khong dung
- Python: 3.12.13
- Ollama: `qwen3:4b-instruct`, `qwen3-embedding:0.6b`

## Gold v2 va truy vet

- `eval/answer_questions.json`: 33 ca, 7 ca archived trong `eval/gold_removed.json`
- `eval/e2e_demo_questions.json`: 29 ca, 1 ca archived
- `eval/retrieval_questions.json`: 70 ca
- `scripts/data/validate_eval_dataset.py`: PASS
- Changelog: `eval/GOLD_CHANGELOG.md`
- Removed: `eval/gold_removed.json`
- Moi ca gold duoc truy vet toi doc_id, page va text trong `chunks.jsonl`.

## Baseline KPI gold v1 vs gold v2

Gold v1 lay tu artifact P1/P2 da luu. Gold v2 la do P4 sau khi ap dung translator.

| Chi so | Provider | Gold v1 | Gold v2 P4 | Mau |
|---|---|---:|---:|---|
| Recall@5 | Qwen | 85.1852% (46/54) | **82.3529% (42/51)** | 51 answerable / 70 |
| Recall@5 | Gemini | 53.7037% (29/54) | **82.3529% (42/51)** | 51 answerable / 70 |
| Faithfulness | Qwen | 74.7619%; 12/34 = 35.29% | **91.4815%; 9/27 = 33.33%** | Ollama judge |
| Faithfulness | Gemini | 85.0000%; 20/34 = 58.82% | **93.5714%; 14/27 = 51.85%** | Ollama judge |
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

Ket qua gold v1 sang v2 khong duoc su dung de thay doi gold de khop model.

## Lat dat dich truoc/sau

Baseline truoc translator pin:

- Gemini retrieval dev: 0/30 measured, 30 CHUA DO vi HTTP 429 khi dich.
- Mot diagnostic override Gemini 3.1 da bi danh dau discarded va khong dung lam baseline.

Sau translator pin:

| Tap | Provider | Recall@5 | CHUA DO | Ghi chu |
|---|---|---:|---:|---|
| Dev 30 | Qwen | 21/23 = 91.3043% | 0 | 30/30 measured |
| Dev 30 | Gemini | 21/23 = 91.3043% | 0 | Provider sinh cau tra loi chi la context; translator la Ollama |
| Holdout 70 | Qwen | 42/51 = 82.3529% | 0 | 70/70 measured |
| Holdout 70 | Gemini | 42/51 = 82.3529% | 0 | 70/70 measured |

Do translation coverage 30/30 tren dev va Recall@5 khong giam/false retrieval khong tang, lat dich dat gate dev va duoc chay mot lan tren holdout. Khong thay ranking, sufficiency, validator, prompt hay embedding.

## Nhan evidence_sufficiency

Nha n evidence_sufficiency trong metric evaluator duoc tinh tu fail cause cua answer evaluator; no khong phai nha n rieng cua Qwen/Gemini provider va khong la nhan API.

Qwen gold v2 co 12 ca dat label:

- 7 ca reason `insufficient_evidence_support` hoac `expanded_lexical_support` duoc cham la cang sufficiency sau khi retrieval/evaluator chay.
- 5 ca con lai can duoc doc vu telemetri va evaluator; retrieval co gold doc/page o mot so ca.
- Runtime Qwen: cang sufficiency can actual reason `insufficient_evidence_support`; mot so ca chi la post-validator/evaluator label.

Gemini answer artifact co 10 ca `evidence_sufficiency`. Can xac minh per-case nhu sau:

1. Cang runtime: `advisor_debug.sufficiency_reason`
2. Validator: `execution_error`
3. Gold: expected_source_document/expected_page va evidence
4. Retrieval: expected gold doc/page khong xuat hien trong top-k

## CHUA DO va loi

- Qwen answer: 1/33 unmeasured: `ans-016`, answer-generation timeout (`provider_unavailable=true`), du 600-second retry.
- Qwen E2E: 5 provider/transport failures, 1 transport timeout; HTTP completion 23/29.
- Gemini answer: 33/33 measured.
- Gemini E2E: 29/29 measured, 0 HTTP/provider failures.
- Gemini retrieval: 70/70 measured sau khi translator shared.

## Artifact va pin

- [Answer Qwen](./answer_qwen_gold_v2_p4_baseline.json)
- [Answer Gemini](./answer_gemini_gold_v2_p4_baseline.json)
- [Judge Qwen](./judge_qwen_gold_v2_p4_baseline.json)
- [Judge Gemini](./judge_gemini_gold_v2_p4_baseline.json)
- [Retrieval Qwen](./retrieval_qwen_gold_v2_p4_after_translation.json)
- [Retrieval Gemini](./retrieval_gemini_gold_v2_p4_after_translation.json)
- [E2E Qwen](./task17_e2e_qwen_30_p4_gold_v2.json)
- [E2E Gemini](./task17_e2e_gemini_29_p4_gold_v2.json)
- [Comparator](./compare_qwen_vs_gemini_gold_v2_p4.json)

## Nghiem thu

**FAIL TASK-016/TASK-017**: Recall@5 Qwen/Gemini dat 82.35%, duoi 85%; Citation Gemini 92.86 dat 90, Qwen 88.89 duoi 90; Refusal hai provider duoi 90; Faithfulness ca hai dat tren 90 o measured claims nhung coverage thap va ca provider/evaluation khong chung to threshold tren toan sample.

Ly do chinh con lai: retrieval fact, false refusal/llm generation, timeout provider va tung loai citation. Khong co evidence de dung so KPIMot.

## Yeu cau nguoi dung

- Duoc chap nhan de giu lat translator shared da do tren dev/holdout hay can mot review rieng?
- Co chap nhan commit/push main va tag gold-v2 khong? Neu co, chi push sau khi commit va verify full suite.
