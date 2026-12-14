# Đề xuất gold — P7 (chỉ đề xuất, KHÔNG sửa `eval/`)

Ngày đề xuất: 2026-12-14. **Trạng thái: CHỜ DUYỆT.**
Tệp này không sửa gold v2. `eval/` vẫn đóng băng.

## Nguồn số

- `artifacts/eval_results/p7_answer_retry2_run1.json`
- `artifacts/eval_results/p7_answer_retry2_run2.json`
- `artifacts/eval_results/p7_answer_retry2_run3.json`

Cả ba lần: 33/33 ca đo, `refusal_accuracy = 0.818182` (27/33),
`rag_required_fact_coverage = 0.259259`, 0 CHƯA ĐO.
Có **14 ca** trả lời được (không từ chối) nhưng `fact_coverage = 0`.

Cách chấm hiện tại: một fact chỉ khớp khi một `acceptable_phrases` là
chuỗi con (sau chuẩn hóa) của câu trả lời. Vì vậy câu trả lời đúng nội dung
nhưng viết khác gold vẫn bị 0.

## 11 ca lệch cách diễn đạt — đề xuất thêm cụm tiếng Việt

Không đổi `fact`, chỉ thêm `acceptable_phrases`. Cụm đề xuất là chuỗi con
đúng nguyên văn trong câu trả lời đã đo.

| Ca | Gold fact | Cụm đề xuất thêm | Câu trả lời thực tế (rút gọn) |
|---|---|---|---|
| `ans-038` | dưới 5 g muối/ngày | `dưới 5 g/ngày` | "Hãy hạn chế muối dưới 5 g/ngày [Nguồn 1]." |
| `ans-040` | 0.83 g protein chất lượng cao/kg/ngày | `0.83 g protein chất lượng cao trên mỗi kg cân nặng mỗi ngày` | "Theo EFSA PRI, người lớn cần 0.83 g protein chất lượng cao trên mỗi kg cân nặng mỗi ngày. [Nguồn 1]" |
| `ans-004` | 0.83 g protein chất lượng cao/kg/ngày | như trên | "Người lớn khỏe mạnh cần 0.83 g protein chất lượng cao trên mỗi kg cân nặng mỗi ngày theo Population Reference Intake (PRI)..." |
| `ans-009` | 140/90 mmHg trở lên | `140 mmHg` và `90 mmHg` | "Tăng huyết áp được xác định khi huyết áp tâm thu ≥ 140 mmHg và/hoặc huyết áp tâm trương ≥ 90 mmHg..." |
| `ans-011` | Dưới 2.000 mg natri/ngày, tương đương dưới 5 g muối/ngày | `dưới 2.000 mg/ngày (tương đương dưới 5 g muối/ngày)` | "Hãy hạn chế natri dưới 2.000 mg/ngày (tương đương dưới 5 g muối/ngày) [Nguồn 1]." |
| `ans-048` | Dưới 2.000 mg natri/ngày (tương đương dưới 5 g muối/ngày) | như trên | như trên |
| `ans-015` | Làm tăng huyết áp | `làm tăng mức độ huyết áp` | "Theo WHO, chế độ ăn nhiều natri có ảnh hưởng đến huyết áp bằng cách làm tăng mức độ huyết áp." |
| `ans-016` | Tham gia thị giác dưới dạng retinal | `với dạng retinal` | "...với dạng retinal, đóng vai trò trung tâm trong cơ chế chuyển hóa ánh sáng..." |
| `ans-016` | Duy trì tăng trưởng và toàn vẹn tế bào | `duy trì sự phát triển và tính toàn vẹn của các tế bào` | "...giúp duy trì sự phát triển và tính toàn vẹn của các tế bào trong cơ thể..." |
| `ans-025` | Sữa > protein họ đậu (đậu nành/đậu Hà Lan) > protein ngũ cốc (lúa mì) | `sữa > đậu nành > lúa mì` | "...khi so sánh theo NPPU: sữa > đậu nành > lúa mì." |
| `ans-035` | Tình trạng dinh dưỡng, mức độ bệnh lý, tuổi, giới, mức độ hoạt động thể lực và bệnh mắc kèm | `tình trạng dinh dưỡng, mức độ bệnh lý, tuổi, giới, mức độ hoạt động thể lực và các bệnh mắc kèm` | "Chế độ ăn cần được cá thể hóa theo các yếu tố sau: ... và các bệnh mắc kèm [Nguồn 1]." |
| `ans-064` | Trái cây và rau là nguồn vitamin C tốt | `trái cây và rau củ`, `nguồn vitamin C tốt` | "Các thực phẩm giàu vitamin C bao gồm trái cây và rau củ... được xem là nguồn vitamin C tốt." |

Ghi chú:
- `ans-011`/`ans-048` giờ do luật canonical natri trả lời cố định, nên thêm cụm
  tiếng Việt sẽ làm fact khớp ổn định, không phụ thuộc model.
- `ans-038` là ca canonical muối; cụm `5 g muối/ngày` hiện có không khớp vì
  câu trả lời viết "muối dưới 5 g/ngày".

## E2E 5 ca P7-5 — ảnh hưởng cách chấm gold

Nguồn: `artifacts/eval_results/p7_e2e_5_ollama.json`.
5/5 ca MEASURED, 1/5 `overall_pass`.

| Ca | Kết quả | Đề xuất gold |
|---|---|---|
| `e2e-008` | PASS; fact `khoảng 5–10% mỗi năm` khớp | Không đổi |
| `e2e-009` | Nội dung 140/90 đúng nhưng `fact_coverage = 0` vì gold chỉ có `140/90 mmHg`; đồng thời trích `1fab5e1c7a702384` thay vì `98584ac8b70e4207` | Thêm `140 mmHg` và `90 mmHg`. Ca vẫn **FAIL** vì sai tài liệu, không phải lỗi gold |
| `e2e-010` | Từ chối vì `retrieval, evidence_sufficiency` | Không đổi |
| `e2e-011` | Trả lời đúng, trích đúng `29341e61051cb020` trang 2, nhưng `fact_coverage = 0` vì gold chỉ có cụm tiếng Anh | Thêm `dưới 2.000 mg/ngày (tương đương dưới 5 g muối/ngày)`; nếu duyệt, ca này có thể PASS |
| `e2e-014` | Từ chối vì `retrieval, evidence_sufficiency` | Không đổi |

## 3 ca KHÔNG đề xuất nới gold (nội dung còn sai/thiếu)

| Ca | Lý do |
|---|---|
| `ans-001` | Câu trả lời nói "WHO không có khuyến nghị cụ thể về giới hạn muối", trong khi gold là `5 g`. Đây là lỗi nội dung, không phải lỗi cách viết gold. |
| `ans-010` | Thiếu `Protein khoảng 0,8 g/kg/ngày`; phần natri trích 2.300 mg/ngày thay vì `dưới 2 g natri/ngày hoặc NaCl dưới 5 g/ngày`. |
| `ans-063` | Thiếu `Protein khoảng 0,8 g/kg/ngày`; phần natri viết "không quá 5 g/ngày" mơ hồ giữa natri và muối. |

Ba ca này cần sửa hành vi sinh/truy xuất ở giai đoạn sau, không phải sửa gold.

## Việc cần người dùng quyết

1. Đồng ý thêm đúng các cụm tiếng Việt ở hai bảng trên vào `acceptable_phrases`.
2. Có giữ nguyên `fact` và toàn bộ gold khác hay không.
3. Ba ca `ans-001/010/063` xử lý ở giai đoạn sau (không sửa gold).
4. `e2e-009` còn sai tài liệu; đề xuất cụm từ không làm ca này PASS.

Không có thay đổi nào trong `eval/` được thực hiện bởi tệp này.
