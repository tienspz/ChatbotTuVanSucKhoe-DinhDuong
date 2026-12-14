# KẾ HOẠCH P7 — Ổn định câu trả lời và đo lại cổng nghiệm thu

Tài liệu này để giao việc cho một AI agent. Mục 7 là prompt copy-paste.
Số liệu trong mục 1 là số đã đo thật, lấy từ artifact trong repo.

---

## 1. Trạng thái hiện tại (đo ngày 2026-12-14)

| Hạng mục | Số đo | Artifact |
|---|---|---|
| Answer Qwen, bộ 33 ca, 5 lần chạy gần nhất | Refusal 66.6667–78.7879% | `artifacts/eval_results/p6_hint_run1..4.json`, `p6_label_full.json` |
| Answer Qwen, lần cao nhất | 78.7879% (26/33), Citation 86.6667%, Fact coverage 25.9259% | `p6_label_full.json` |
| Answer Gemini | 66.6667–72.7273% (2 lần, chưa chạy lại với validator mới) | `p6_answer_gemini_run1.json` |
| E2E Qwen | 83.3333% (20/24), **5 ca CHƯA ĐO** từ P4 | `task17_e2e_qwen_30_p4_gold_v2.json` |
| E2E Gemini | 82.7586% (24/29) | `task17_e2e_gemini_30_after.json` |
| Retrieval Recall@5 | 85.1852% (46/54), chỉ đạt khi nhánh dịch chạy | `retrieval_eval_w14_curated.json` |
| Faithfulness (judge local) | 91.4815% Qwen, 93.5714% Gemini, phủ 9/27 và 14/27 | P4 |

Cổng nghiệm thu của `TASK-016`/`TASK-017`: Recall@5 ≥ 85%, Faithfulness ≥ 90%,
Citation ≥ 90%, Refusal ≥ 90%. Hiện **chưa đạt** cổng 90%.

**Việc còn dở:**

1. `ans-011` (giới hạn natri) vẫn từ chối 4/4 lần trong bộ 33 ca, dù chạy riêng
   đạt 2/3. Lỗi: model gắn "2.000 mg natri" cho nguồn chỉ nói "5 g muối", hoặc
   tự thêm năm.
2. `ans-036` vừa sửa (nhãn gộp) đạt 6/6 lần riêng, 1/1 lần trong bộ. Chưa đủ
   mẫu để gọi là ổn định.
3. Bản mới chưa có khoảng nhiễu 3 lần đo liền nhau.
4. Ollama có lúc quá hạn 120 giây, gây 4 ca CHƯA ĐO trong một lần chạy.
5. Gemini chưa đo lại với validator mới nên so sánh chưa công bằng.
6. 5 ca E2E Qwen vẫn CHƯA ĐO từ P4.
7. Fact coverage thấp (25.9259%) vì câu gold viết bằng cụm tiếng Anh.

---

## 2. Mục tiêu P7 (đo được, không ước lượng)

| Mã | Mục tiêu | Cách chứng minh |
|---|---|---|
| M1 | Bản hiện tại có khoảng nhiễu từ **3 lần chạy liền nhau**, cả 3 lần đo đủ 33/33 | 3 artifact mới + bảng trong báo cáo |
| M2 | `ans-011` trả lời đúng ở **≥ 3/5 lần** chạy riêng | 5 artifact probe |
| M3 | `ans-036` trả lời đúng ở **≥ 5/6 lần** (gộp 3 lần cũ + 3 lần mới) | 6 artifact probe |
| M4 | Không ca nào có CHƯA ĐO do quá hạn trong các lần đo của P7 | `measurement_summary` của từng artifact |
| M5 | Gemini có 3 lần chạy lại với cùng mã | 3 artifact mới |
| M6 | 5 ca E2E CHƯA ĐO được chạy lại, ghi rõ đúng/sai | artifact E2E + bảng |
| M7 | Báo cáo PASS/FAIL cho 4 cổng 90%, chỉ dùng số đã đo | mục mới trong `report_p6.md` hoặc `report_p7.md` |

Không đặt mục tiêu "đạt 90%" cho P7. P7 chỉ đo đúng và nói rõ còn cách bao xa.

---

## 3. Ràng buộc cứng

1. Không sửa `data/`, PDF, Chroma, `.env`, `eval/` (gold v2 đóng băng).
2. Không hạ ngưỡng validator, không nới kiểm tra an toàn, không bỏ cổng.
3. Không làm giả số. Ca chưa đo ghi **CHƯA ĐO** và vẫn nằm trong mẫu số.
4. Không thêm `seed` vào code sản phẩm chỉ để làm đẹp số. Nếu muốn đo nhiễu có
   kiểm soát, ghi rõ trong báo cáo là "đo có seed" và đo cả hai cách.
5. Chỉ một contributor: `tienspz`. Không thêm `Co-Authored-By` hay footer AI.
6. Trước khi push: `pytest backend/tests`, `npm test -- --run`, `npm run build`
   đều exit 0.
7. Commit nhỏ, mỗi commit một mục đích. Push xong thì dừng, không tự mở giai đoạn mới.
8. Chạy uvicorn/Ollama xong phải dừng. Cổng 8001, chỉ `127.0.0.1`.

---

## 4. Các việc, theo thứ tự

### P7-1. Đo nhiễu chuẩn của bản hiện tại (M1)

- Chạy `scripts/eval/evaluate_answers.py` 3 lần liền nhau, mỗi lần một tiến
  trình, output `p7_answer_run1..3.json`.
- Trước mỗi lần chạy, kiểm tra Ollama trả lời được và tốc độ sinh ≥ 3 token/giây.
  Nếu chậm hơn, khởi động lại Ollama rồi mới chạy. Ghi lại việc này.
- Nếu một ca bị quá hạn: tăng `llm_timeout` (biến môi trường, không sửa gold) và
  chạy lại **cả lần đó**, không trộn hai cấu hình trong một bảng.
- Xong: bảng 3 lần + số ca đổi nhãn.

### P7-2. `ans-011` (M2)

Nguyên nhân đã biết, phải xác nhận lại bằng log trước khi sửa:

1. Chạy `scripts/eval/p6_probe_cases.py case ans-011` 2 lần, đọc `attempts`.
2. Nếu lỗi là "gán 2.000 mg cho nguồn không chứa nó": thử **một** trong hai
   cách, đo rồi mới giữ:
   - (a) Thêm luật canonical cho câu hỏi nối tiếp về natri: chỉ trả lời khi
     evidence có đúng cụm "2000 mg" và "5 g", dùng lại
     `extract_canonical_answer`.
   - (b) Tăng số lần sinh lại từ 1 lên 2 (xem P7-3) và đo lại.
3. Nếu lỗi là model tự thêm năm: giữ nguyên cổng năm, không sửa gì thêm.
4. Chạy 5 lần, ghi 5 kết quả.

### P7-3. Ngân sách sinh lại (phụ thuộc P7-2)

- `verifier.max_retries` hiện là 1. Thử 2, đo trên bộ 33 ca 2 lần.
- Ghi cả thời gian chạy trung bình trước và sau. Nếu chậm quá 2 lần, cân nhắc
  quay lại 1 và ghi lý do.
- Không đổi ngưỡng kiểm tra, chỉ đổi số lần thử.

### P7-4. Gemini đo lại (M5)

- Chạy `--provider gemini` 3 lần trên cùng bộ 33 ca.
- Không so sánh với Qwen nếu Gemini thiếu lần chạy hoặc thiếu ca.

### P7-5. E2E 5 ca CHƯA ĐO (M6)

- Chạy lại `e2e-008`, `e2e-009`, `e2e-010`, `e2e-011`, `e2e-014` theo cách của P5.
- Ghi rõ: ca nào đạt, ca nào không, lỗi gì. Không cộng các lần đo lại vào mẫu P4.

### P7-6. Fact coverage (chỉ đề xuất, không sửa gold)

- Liệt kê ca có câu trả lời đúng nhưng `fact_coverage = 0` vì gold viết tiếng Anh.
- Viết `eval/` đề xuất ra file riêng `artifacts/eval_results/gold_proposals_p7.md`.
- **Không** sửa `eval/`. Chờ người dùng duyệt.

### P7-7. Báo cáo cổng (M7)

- Bảng 4 cổng: Recall@5, Faithfulness, Citation, Refusal. Ghi PASS/FAIL và số đo.
- Ghi rõ phần nào CHƯA ĐO và vì sao.

---

## 5. Thứ tự và phụ thuộc

```
P7-1 (nhiễu)  ──► P7-7 (báo cáo)
P7-2 (ans-011) ──► P7-3 (retry) ──► P7-1 chạy lại nếu có đổi mã
P7-4 (Gemini) ──► P7-7
P7-5 (E2E)    ──► P7-7
P7-6 (gold đề xuất) độc lập
```

Nếu một việc đổi mã nguồn thì phải chạy lại P7-1 cho bản mới. Không trộn số
của hai bản trong một bảng.

---

## 6. Định nghĩa hoàn thành

- Có đủ artifact cho từng mục M1–M7, tên file ghi trong báo cáo.
- Báo cáo ghi: ngày, lệnh đã chạy, số đo, ca CHƯA ĐO, việc còn dở.
- `pytest backend/tests` ≥ 903 passed. Frontend test và build exit 0.
- Cây làm việc sạch, đã push, Ollama đã dừng.

---

## 7. Prompt giao cho AI agent

Sao chép nguyên khối dưới đây và gửi cho agent:

```
Bạn là kỹ sư backend cho repo ChatbotTuVanDinhDuongVaSucKhoe (Windows, Git Bash).
Hãy đọc plan.md ở gốc repo và thực hiện đúng các việc trong đó, theo thứ tự
P7-1 → P7-7. Đọc thêm: AGENTS.md, docs/TASKS.md, artifacts/eval_results/report_p6.md,
docs/W14_ACCEPTANCE_AUDIT.md, backend/app/services/advisor/validation.py,
backend/app/services/advisor/concrete_values.py,
backend/app/services/advisor/verifier.py.

Ràng buộc bắt buộc:
1. Không sửa data/, PDF, Chroma, .env, eval/. Gold v2 đóng băng.
2. Không hạ ngưỡng validator và không bỏ cổng kiểm tra nào. Nếu một ca hỏng,
   tìm nguyên nhân gốc trước, sửa sau.
3. Không bịa số. Ca chưa đo ghi "CHƯA ĐO" và giữ trong mẫu số. Không làm tròn
   khác đi. Mọi con số phải chỉ ra được file artifact.
4. Chỉ một contributor là tienspz. Không thêm Co-Authored-By hay footer AI.
5. Commit nhỏ, mỗi commit một mục đích. Trước khi push phải chạy:
   .venv/Scripts/python.exe -m pytest backend/tests -q
   cd frontend && npm test -- --run && npm run build
   và cả ba phải exit 0.
6. Chạy Ollama bằng "$LOCALAPPDATA/Programs/Ollama/ollama.exe" serve &, dừng
   bằng taskkill //IM ollama.exe //F khi xong. Không chạy dịch vụ trên 0.0.0.0.
7. Không tự mở giai đoạn mới. Làm xong P7-7 thì dừng và báo cáo.

Cách làm mỗi việc:
- Nêu giả thuyết, chạy đo nhỏ trước (1–2 lần), đọc log/attempts.
- Nếu phải sửa mã: sửa nhỏ nhất có thể, thêm test, chạy test của file đó, rồi
  chạy full pytest.
- Đo lại và so với số trước. Nếu kết quả xấu hơn, revert và ghi lý do.
- Lưu artifact vào artifacts/eval_results/ với tên p7_*.

Khi bị chặn:
- Ollama quá hạn hoặc tốc độ dưới 3 token/giây: khởi động lại, ghi lại, chạy lại
  lần đó. Không trộn hai cấu hình vào một bảng.
- Không tìm được nguyên nhân gốc: dừng việc đó, ghi "CHƯA XÁC ĐỊNH NGUYÊN NHÂN",
  chuyển việc tiếp theo.

Kết quả cuối phải có:
- Bảng 3 lần chạy bộ 33 ca của bản hiện tại, kèm khoảng nhiễu và số ca đổi nhãn.
- 5 kết quả cho ans-011, 6 kết quả cho ans-036.
- 3 lần chạy Gemini, 5 ca E2E chạy lại.
- Bảng 4 cổng nghiệm thu với PASS/FAIL và số đo thật.
- Danh sách việc còn dở và phần CHƯA ĐO.

Viết ngắn, tiếng Việt, câu ngắn. Không tuyên bố "đã ổn định" khi chưa có đủ lần đo.
```

---

## 8. Không làm trong P7

- Không đổi model, không đổi embedding, không đổi Chroma.
- Không sửa câu gold, không thêm câu hỏi mới vào `eval/`.
- Không làm lại giao diện.
- Không viết báo cáo tuần 15 (`TASK-018`).
