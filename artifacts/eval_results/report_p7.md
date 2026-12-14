# Báo cáo P7 — đo nhiễu, Gemini và E2E

Ngày: 2026-12-14. Model Qwen/Ollama: `qwen3:4b-instruct`. Model Gemini: `gemini-3.5-flash-lite`. Không sửa `data/`, PDF, Chroma, `.env` hoặc `eval/`; không hạ validator. Các lần đo được giữ trong mẫu số, không loại ca chưa đo.

## P7-1 — Nhiễu Qwen, 33 ca

| Lần | Đo được | Đúng | Refusal Accuracy | Citation | Fact coverage | Latency trung bình |
|---|---:|---:|---:|---:|---:|---:|
| 1 | 33/33 | 25/33 | 75.7576% | 86.6667% | 25.9259% | 13,242 ms |
| 2 | 33/33 | 26/33 | 78.7879% | 86.6667% | 25.9259% | 8,407 ms |
| 3 | 33/33 | 26/33 | 78.7879% | 86.6667% | 25.9259% | 8,397 ms |

Refusal Accuracy dao động 75.7576–78.7879%; có 1 ca đổi nhãn (`ans-011`), không có false answer, 0 ca CHƯA ĐO. Tốc độ Ollama đo trước lần 2 là 46.243 token/giây (trên ngưỡng 3). Nguồn: `p7_answer_run1.json`–`p7_answer_run3.json`, `p7_noise.json`, `p7_ollama_speed_run4_pre_run2.json`.

## P7-2/3 — Probe và retry

- `ans-011`: 5/5 trả lời đúng, mỗi lần một attempt. Artifact: `p7_probe_ans011_final_run1.json`–`p7_probe_ans011_final_run5.json`.
- `ans-036`: 6/6 trả lời đúng, mỗi lần một attempt. Artifact: `p7_probe_ans036_run1.json`–`p7_probe_ans036_run6.json`.
- Với cấu hình retry-2, ba lần đều đo đủ 33/33 và đạt 27/33 = 81.8182% Refusal Accuracy; Citation Accuracy 83.3333%; không có false answer. Latency trung bình lần lượt 8,141 ms, 8,101 ms và 8,111 ms. Không thấy mức tăng gấp đôi so với các lần retry-1, nhưng đây không phải thử nghiệm latency có kiểm soát. Artifact: `p7_answer_retry2_run1.json`–`p7_answer_retry2_run3.json`, `p7_noise_retry2.json`.

## P7-4 — Gemini, 33 ca

| Lần | Đo được | Refusal Accuracy | Citation Accuracy | Fact coverage | Execution errors |
|---|---:|---:|---:|---:|---:|
| 1 | 33/33 | 69.6970% | 93.7500% | 25.9259% | 1 |
| 2 | 33/33 | 75.7576% | 83.3333% | 25.9259% | 1 |
| 3 | 33/33 | 72.7273% | 88.2353% | 25.9259% | 1 |

Refusal Accuracy dao động 69.6970–75.7576%; Citation Accuracy trung bình 88.4395%. Có các HTTP 503/retry được log, nhưng cả ba artifact đều ghi 33/33 measured và 0 CHƯA ĐO. Artifact: `p7_gemini_run1.json`–`p7_gemini_run3.json`. Lần Gemini bị dừng trước đó (`p7_gemini_run1_retry2_stopped_rejected.json`) không đưa vào thống kê.

## P7-5 — E2E HTTP, 5 ca

Đo trên backend thật tại `http://127.0.0.1:8001`, provider Ollama, model `qwen3:4b-instruct`. Server chỉ bind `127.0.0.1` và đã được dừng sau phép đo. Artifact: `p7_e2e_5_ollama_final.json`.

| Ca | Kết quả | Ghi nhận |
|---|---|---|
| `e2e-008` | PASS | Đúng route, fact và tài liệu/trang; citation hợp lệ. |
| `e2e-009` | FAIL | Câu trả lời nêu ngưỡng nhưng trích tài liệu Bộ Y tế thay vì tài liệu WHO vàng; fact coverage 0. |
| `e2e-010` | FAIL | Bị từ chối do retrieval/evidence sufficiency; false refusal với câu hỏi có đáp án trong gold. |
| `e2e-011` | FAIL theo evaluator | Nội dung `dưới 2.000 mg natri/ngày`, đúng tài liệu và trang 2; fact coverage 0 do gold chỉ có acceptable phrase tiếng Anh. Câu trả lời canonical, không gọi LLM nên provider/model không được attest. Đề xuất cập nhật gold vẫn chờ duyệt; `eval/` không đổi. |
| `e2e-014` | FAIL | Bị từ chối do retrieval/evidence sufficiency; false refusal. |

Tổng: 5/5 measured, 1/5 overall pass, HTTP completion 100%, routing 100%, fact coverage 20%, citation validity 80% (66.67% trên ca được trả lời), refusal accuracy 60%, 2 false refusals, 0 CHƯA ĐO. Không cộng các lần này vào mẫu P4.

## P7-6 — Đề xuất gold

`gold_proposals_p7.md` giữ nguyên trạng thái CHỜ DUYỆT. Đề xuất chỉ thêm acceptable phrases cho cách diễn đạt tiếng Việt; không thay `fact`, không sửa bất kỳ file nào trong `eval/`. Các trường hợp nội dung sai như `ans-001`, `ans-010`, `ans-063` không được đề xuất nới gold.

## P7-7 — Cổng nghiệm thu

| Chỉ tiêu | Số đo có bằng chứng | Kết quả |
|---|---|---|
| Recall@5 ≥ 85% | 85.1852% (46/54), khi Query Translation/Ollama hoạt động; `w14_audit_retrieval_ollama.json` | PASS có điều kiện; không phải phép đo mới của P7. |
| Faithfulness ≥ 90% | Qwen 51.0595% (10 ca được judge); Gemini 62.9825% (19 ca); `w14_audit_judge_qwen.json`, `w14_audit_judge_gemini.json` | FAIL; số cũ hơn P7 và độ phủ judge hạn chế. |
| Citation Accuracy ≥ 90% | Qwen P7-1: 86.6667%; Gemini P7: trung bình 88.4395%; E2E 5 ca: 80% | FAIL. |
| Refusal Accuracy ≥ 90% | Qwen P7-1: 75.7576–78.7879%; Gemini P7: 69.6970–75.7576%; E2E 5 ca: 60% | FAIL. |

Kết luận: P7-1 đến P7-7 đã có phép đo và báo cáo; chỉ Recall@5 qua ngưỡng, với điều kiện nhánh dịch chạy. Chất lượng Faithfulness, Citation và Refusal chưa đạt 90%. Không tuyên bố hệ thống đạt endpoint nghiệm thu Tuần 14. Không có ca CHƯA ĐO trong các bộ P7 hợp lệ nêu trên; các lỗi generation/HTTP 503 được giữ trong artifact và được ghi riêng.
