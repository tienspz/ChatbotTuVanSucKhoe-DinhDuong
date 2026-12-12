# Gold review đề xuất — 40 answer + 30 E2E

> Chỉ là bản đề xuất để người dùng duyệt; không sửa `eval/`. Đã đối chiếu các trang khai báo với `artifacts/vector_store/processed/chunks.jsonl`, không sử dụng câu trả lời model. Trích đoạn giữ nguyên nội dung, chỉ gộp whitespace để dễ đọc. Với câu từ chối ngoài phạm vi, không có trích đoạn nguồn phù hợp nên ghi rõ không có thay vì gán một đoạn không liên quan.

## Tổng quan

- Nguồn dữ liệu: `eval/answer_questions.json` (40) và `eval/e2e_demo_questions.json` (30).
- Phân nhóm hiện tại giữ nguyên: answer 27 dinh dưỡng chung, 6 vi chất, 1 an toàn thực phẩm, 6 ngoài phạm vi; E2E 19 dinh dưỡng chung, 4 vi chất, 1 an toàn thực phẩm, 6 ngoài phạm vi.
- Không đề xuất thay đổi số ca trong các file nguồn ở bước này. Câu cần sửa/loại chỉ là quyết định đề xuất, chờ duyệt.
- `GIỮ` cho đáp án phù hợp; `SỬA` khi câu hỏi/gold/nguồn cần làm rõ; `BỎ` khi chưa có gold được chứng minh từ corpus hiện tại.

## answer_questions.json

### ans-036
- **Câu hỏi:** Vậy giới hạn cụ thể là bao nhiêu gam mỗi ngày?
  **Lịch sử:** user: WHO khuyến nghị gì về muối trong chế độ ăn lành mạnh?
- **Gold cũ:** `5 g` — `e7aa55777c797fb4` p.19
- **Verdict:** **GIỮ**
- **Gold đề xuất:** 5 g muối/ngày (dưới 5 g/ngày).
- **Trích đoạn nguồn (gold cũ):** `e7aa55777c797fb4` p.19 (chunk p.19–20): “…s than 5 percent) of total energy intake. ● ●Keep salt intake to less than 5 g/day. ● ●Eat at least 400g of fruits and vegetables a day. Global Burden of Disease (GBD) Study identifying NCD risk. Separate dietary factors, even whe…”
- **Lý do:** Câu nối tiếp có lịch sử hỏi rõ khuyến nghị WHO về muối; giá trị xuất hiện nguyên văn trong trang nguồn.

### ans-037
- **Câu hỏi:** Còn đường tự do thì sao?
  **Lịch sử:** user: WHO khuyến nghị gì về muối và rau quả?
- **Gold cũ:** `10 percent` — `e7aa55777c797fb4` p.19
- **Verdict:** **GIỮ**
- **Gold đề xuất:** Đường tự do dưới 10% tổng năng lượng (WHO còn nêu có thể giảm dưới 5%).
- **Trích đoạn nguồn (gold cũ):** `e7aa55777c797fb4` p.19: “…tion of industrial trans fats. ● ●Limit intake of free sugars to less than 10 percent (or even less than 5 percent) of total energy”
- **Lý do:** Câu nối tiếp hỏi đường tự do; nguồn ghi cả ngưỡng 10% và lựa chọn dưới 5%.

### ans-038
- **Câu hỏi:** Loại nào cần hạn chế?
  **Lịch sử:** user: Chế độ ăn lành mạnh gồm những nhóm thực phẩm chính nào?
- **Gold cũ:** `5 g` — `e7aa55777c797fb4` p.19
- **Verdict:** **SỬA**
- **Gold đề xuất:** Đổi câu hỏi thành hỏi rõ giới hạn muối; nếu hỏi muối thì gold là dưới 5 g/ngày.
- **Trích đoạn nguồn (gold cũ):** `e7aa55777c797fb4` p.19 (chunk p.19–20): “…s than 5 percent) of total energy intake. ● ●Keep salt intake to less than 5 g/day. ● ●Eat at least 400g of fruits and vegetables a day. Global Burden of Disease (GBD) Study identifying NCD risk. Separate dietary factors, even whe…”
- **Lý do:** Lịch sử hỏi về các nhóm thực phẩm lành mạnh, không xác lập “loại nào” là muối; gold 5 g chỉ có thể giữ sau khi câu hỏi được làm rõ.

### ans-039
- **Câu hỏi:** Món đó thì sao?
  **Lịch sử:** user: Đường tự do ảnh hưởng thế nào tới sức khỏe?
- **Gold cũ:** `75 %` — `6b88f226151221cb` p.2
- **Verdict:** **SỬA**
- **Gold đề xuất:** Viết lại thành “WHO khuyến nghị đường tự do tối đa bao nhiêu phần trăm năng lượng?”; gold dưới 10% tổng năng lượng.
- **Trích đoạn nguồn (gold cũ):** `6b88f226151221cb` p.2: “…rates should represent a significant portion of the diet, approximately 45–75% of total daily energy. Carbohydrates in the diet should come primarily from whole grains, vegetables, fruits and pulses. Examples of whole grains inclu…”
- **Lý do:** Cụm “món đó” không có tiền ngữ đủ rõ; gold 75% là tỷ lệ carbohydrate, không trả lời câu hỏi nối tiếp về đường tự do.
- **Nguồn cho gold đề xuất:** `e7aa55777c797fb4` p.19: “…he elimination of industrial trans fats. ● ●Limit intake of free sugars to less than 10 percent (or even less than 5 percent) of total energy”

### ans-040
- **Câu hỏi:** Vậy người lớn cần bao nhiêu gam protein mỗi kg cân nặng?
  **Lịch sử:** user: Protein có vai trò gì trong cơ thể?
- **Gold cũ:** `0.83 g` — `45ca4e442c72df44` p.19
- **Verdict:** **SỬA**
- **Gold đề xuất:** Nếu hỏi EFSA Population Reference Intake (PRI): 0.83 g protein chất lượng cao/kg/ngày; nêu rõ đây là PRI, phân biệt với AR 0.66 g/kg/ngày.
- **Trích đoạn nguồn (gold cũ):** `45ca4e442c72df44` p.19: “…). The 97.5th percentile was estimated as 133 mg N/kg body weight per day (0.83 g high quality protein/kg per day) from the distribution of the logarithm of the requirement, with a coefficient of variation (CV) of about 12%. The P…”
- **Lý do:** Nguồn EFSA trình bày hai mốc khác nhau (AR 0.66 và PRI 0.83); câu hiện tại không chọn mốc.

### ans-001
- **Câu hỏi:** WHO khuyến nghị giới hạn muối ở mức nào để phòng bệnh không lây nhiễm?
- **Gold cũ:** `5 g` — `e7aa55777c797fb4` p.19
- **Verdict:** **GIỮ**
- **Gold đề xuất:** WHO khuyến nghị giữ lượng muối dưới 5 g/ngày.
- **Trích đoạn nguồn (gold cũ):** `e7aa55777c797fb4` p.19 (chunk p.19–20): “…s than 5 percent) of total energy intake. ● ●Keep salt intake to less than 5 g/day. ● ●Eat at least 400g of fruits and vegetables a day. Global Burden of Disease (GBD) Study identifying NCD risk. Separate dietary factors, even whe…”
- **Lý do:** Câu hỏi và gold khớp câu khuyến nghị WHO nguyên văn ở nguồn đã khai báo.

### ans-002
- **Câu hỏi:** Lượng đường tự do tối đa nên chiếm bao nhiêu phần trăm năng lượng?
- **Gold cũ:** `10 percent` — `e7aa55777c797fb4` p.19
- **Verdict:** **GIỮ**
- **Gold đề xuất:** Đường tự do dưới 10% tổng năng lượng; nguồn cũng nêu lựa chọn dưới 5%.
- **Trích đoạn nguồn (gold cũ):** `e7aa55777c797fb4` p.19: “…tion of industrial trans fats. ● ●Limit intake of free sugars to less than 10 percent (or even less than 5 percent) of total energy”
- **Lý do:** Giá trị 10% và đơn vị “tổng năng lượng” được nêu trực tiếp trong nguồn.

### ans-003
- **Câu hỏi:** Mỗi ngày nên ăn tối thiểu bao nhiêu rau và trái cây?
- **Gold cũ:** `400 g` — `e7aa55777c797fb4` p.19
- **Verdict:** **GIỮ**
- **Gold đề xuất:** Ít nhất 400 g rau và trái cây mỗi ngày.
- **Trích đoạn nguồn (gold cũ):** `e7aa55777c797fb4` p.19 (chunk p.19–20): “…l energy intake. ● ●Keep salt intake to less than 5 g/day. ● ●Eat at least 400g of fruits and vegetables a day. Global Burden of Disease (GBD) Study identifying NCD risk. Separate dietary factors, even when constructed or aggregat…”
- **Lý do:** Giá trị và đối tượng thực phẩm được nêu nguyên văn trong nguồn.

### ans-004
- **Câu hỏi:** Chất đạm khuyến nghị cho người lớn khỏe mạnh là bao nhiêu gam trên mỗi kg cân nặng mỗi ngày?
- **Gold cũ:** `0.83 g` — `45ca4e442c72df44` p.19
- **Verdict:** **SỬA**
- **Gold đề xuất:** Ghi rõ đang hỏi EFSA PRI: 0.83 g protein chất lượng cao/kg/ngày; nếu hỏi AR thì là 0.66 g/kg/ngày.
- **Trích đoạn nguồn (gold cũ):** `45ca4e442c72df44` p.19: “…). The 97.5th percentile was estimated as 133 mg N/kg body weight per day (0.83 g high quality protein/kg per day) from the distribution of the logarithm of the requirement, with a coefficient of variation (CV) of about 12%. The P…”
- **Lý do:** Nguồn đưa cả AR 0.66 và PRI 0.83; “khuyến nghị” chung không phân biệt hai mức.

### ans-005
- **Câu hỏi:** Nhu cầu năng lượng của trẻ em được ước tính bằng phương trình nào?
- **Gold cũ:** `Henry (2005)` — `45ca4e442c72df44` p.12
- **Verdict:** **GIỮ**
- **Gold đề xuất:** Phương trình Henry (2005) được dùng để ước tính REE.
- **Trích đoạn nguồn (gold cũ):** `45ca4e442c72df44` p.12: “…pproximate corresponding lifestyles (Table 1). The predictive equations of Henry (2005) were used to estimate REE because, at present, the underlying database is the most comprehensive as regards number of subjects, their national…”
- **Lý do:** Câu trả lời khớp nguồn khai báo; “Henry (2005)” là tên phương trình được nêu rõ.

### ans-007
- **Câu hỏi:** Chế độ ăn lành mạnh theo WHO bao gồm bao nhiêu phần trăm năng lượng từ carbohydrate?
- **Gold cũ:** `75 %` — `6b88f226151221cb` p.2
- **Verdict:** **SỬA**
- **Gold đề xuất:** Khoảng 45–75% tổng năng lượng hằng ngày từ carbohydrate; không chỉ một giá trị 75%.
- **Trích đoạn nguồn (gold cũ):** `6b88f226151221cb` p.2: “…rates should represent a significant portion of the diet, approximately 45–75% of total daily energy. Carbohydrates in the diet should come primarily from whole grains, vegetables, fruits and pulses. Examples of whole grains inclu…”
- **Lý do:** Nguồn nói “approximately 45–75%”; gold hiện chỉ giữ cận trên và câu hỏi hỏi một tỷ lệ duy nhất.

### ans-008
- **Câu hỏi:** Tiền đái tháo đường là gì và bao nhiêu phần trăm tiến triển thành đái tháo đường?
- **Gold cũ:** `70 %` — `dde6f4fba8cd013e` p.5
- **Verdict:** **SỬA**
- **Gold đề xuất:** Theo tài liệu khai báo: 5–10% người tiền đái tháo đường tiến triển thành ĐTĐ mỗi năm; tài liệu cũng nêu tổng cộng 70%. Cần hỏi rõ đang muốn tỷ lệ hằng năm hay tổng cộng.
- **Trích đoạn nguồn (gold cũ):** `dde6f4fba8cd013e` p.5 (chunk p.5–6): “…típ 2. Khoảng 5-10% người tiền ĐTĐ sẽ trở thành ĐTĐ hàng năm và tổng cộng 70% người tiền ĐTĐ sẽ thành ĐTĐ thực sự. Tiền ĐTĐ liên quan với các yếu tố nguy cơ giống như bệnh ĐTĐ: thừa cân, béo phì, rối loạn lipid máu, tăng huyết áp…”
- **Lý do:** Nguồn có hai số đo với mẫu số/thời hạn khác nhau; câu hiện tại nhập nhằng nên gold đơn lẻ 70% không đủ rõ.

### ans-009
- **Câu hỏi:** Tăng huyết áp được chẩn đoán khi huyết áp ở mức nào?
- **Gold cũ:** `22,9 kg` — `1fab5e1c7a702384` p.4
- **Verdict:** **SỬA**
- **Gold đề xuất:** Ngưỡng WHO trong nguồn khác: huyết áp từ 140/90 mmHg trở lên; thay câu trích BMI 22.9 kg/m² bằng nguồn này.
- **Trích đoạn nguồn (gold cũ):** `1fab5e1c7a702384` p.4 (chunk p.3–4): “nặng lý tưởng với chỉ số khối cơ thể (BMI: body mass index) từ 18,5 đến 22,9 kg/m2. - Cố gắng duy trì vòng bụng dưới 90cm ở nam và dưới 80cm ở nữ. - Hạn chế uống rượu, bia: số lượng ít hơn 3 cốc chuẩn/ngày (nam), ít hơn 2 cốc chuẩ…”
- **Lý do:** Trang đang khai báo ghi BMI lý tưởng 18.5–22.9 kg/m², không phải ngưỡng chẩn đoán tăng huyết áp.
- **Nguồn cho gold đề xuất:** `98584ac8b70e4207` p.1: “…gh blood pressure) is when the pressure in your blood vessels is too high (140/90 mmHg or higher). It is common but can be serious if not treated.”

### ans-010
- **Câu hỏi:** Chế độ ăn cho người bệnh thận cần lưu ý gì về protein?
- **Gold cũ:** `0,8 g` — `45b9c68d0554d909` p.32
- **Verdict:** **SỬA**
- **Gold đề xuất:** Giới hạn câu hỏi vào bệnh thận mạn G4–G5 chưa lọc máu: khoảng 0.8 g protein/kg/ngày; nguồn còn nêu natri dưới 2 g/ngày (muối NaCl dưới 5 g/ngày).
- **Trích đoạn nguồn (gold cũ):** `45b9c68d0554d909` p.32: “…cấp. (Xem “Kiểm soát tăng acid uric máu”). - Hạn chế protein đưa vào ở mức 0,8g/Kg/ngày trở xuống khi MLCT <60ml/phút/1,73 m2. Tránh đưa vào >1,3g protein/Kg/ngày nếu có BTM tiến triển - Giảm muối Na<2g, NaCl< 5g/ngày. ngoctlv.kcb…”
- **Lý do:** Mức 0.8 g/kg/ngày được nêu cho nhóm G4–G5 chưa lọc máu, không phải mọi người bệnh thận.
- **Nguồn cho gold đề xuất:** `45b9c68d0554d909` p.132: “…(G4-5). Những BN chưa lọc máu nên giảm lượng protein ăn vào, xuống khoảng 0,8 g/kg/ngày; hạn chế lượng natri ăn vào (Na <2g hoặc <90 mmol/ngày, hoặc NaCl < 5 g/ngày).”

### ans-011
- **Câu hỏi:** Natri tối đa mỗi ngày cho người trưởng thành theo WHO là bao nhiêu?
- **Gold cũ:** `1 g` — `dbabba676656042b` p.3
- **Verdict:** **SỬA**
- **Gold đề xuất:** WHO: dưới 2,000 mg natri/ngày, tương đương dưới 5 g muối/ngày.
- **Trích đoạn nguồn (gold cũ):** `dbabba676656042b` p.3 (chunk p.3–5): “…mans.2 3 4 The physiological requirement for sodium in humans is less than 1 g a day,5 but currently most populations consume a much higher level.6 The maximum daily intake of dietary sodium recommended by the World Health Organis…”
- **Lý do:** 1 g ở trang cũ là nhu cầu sinh lý được mô tả, không phải mức tối đa WHO; gold cần phân biệt sodium với salt.
- **Nguồn cho gold đề xuất:** `29341e61051cb020` p.2: “…the world. Recommendations for reducing sodium For adults, WHO recommends less than 2000 mg/day of sodium (equivalent to less than 5 g/day salt), or just under a teaspoon. For children aged 2–15 years, WHO recommends adjusting th…”

### ans-014
- **Câu hỏi:** Chất xơ và ngũ cốc nguyên hạt giúp kiểm soát đường huyết như thế nào ở người đái tháo đường?
- **Gold cũ:** `2,67 mmol/mol` — `47501bad9fff5079` p.10
- **Verdict:** **SỬA**
- **Gold đề xuất:** Nếu hỏi kết quả HbA1c: trong các thử nghiệm không kiểm soát cân nặng, tăng chất xơ liên quan MD −2.67 mmol/mol; sửa câu hỏi để nêu rõ endpoint và điều kiện thử nghiệm.
- **Trích đoạn nguồn (gold cũ):** `47501bad9fff5079` p.10: “…als that did not control the weight of participants during the trials (MD −2.67 mmol/mol, 95% CI −4.18 to −1.16 from 28 trials) when compared with trials that did (MD 1.26 mmol/mol, 95% CI −0.15 to 2.68 from 5 trials). Meta regres…”
- **Lý do:** Gold có mặt trong tổng hợp thử nghiệm nhưng câu hỏi hiện hỏi rộng về “kiểm soát đường huyết” và gộp chất xơ với ngũ cốc nguyên hạt.

### ans-015
- **Câu hỏi:** Giảm natri trong khẩu phần có tác dụng gì lên huyết áp?
- **Gold cũ:** `1 g` — `dbabba676656042b` p.3
- **Verdict:** **SỬA**
- **Gold đề xuất:** Nguồn WHO xác nhận chế độ ăn nhiều natri làm tăng huyết áp; viết lại câu theo đúng quan hệ được nêu, không dùng 1 g làm hiệu quả giảm huyết áp.
- **Trích đoạn nguồn (gold cũ):** `dbabba676656042b` p.3 (chunk p.3–5): “…mans.2 3 4 The physiological requirement for sodium in humans is less than 1 g a day,5 but currently most populations consume a much higher level.6 The maximum daily intake of dietary sodium recommended by the World Health Organis…”
- **Lý do:** 1 g ở trang hiện khai báo là nhu cầu sinh lý natri, không phải thay đổi huyết áp do giảm natri.
- **Nguồn cho gold đề xuất:** `29341e61051cb020` p.1: “…aspoon). The primary health effect associated with diets high in sodium is raised blood pressure which increases the risk of cardiovascular diseases, gastric cancer, obesity, osteoporosis, Meniere’s disease, and kidney disease. An…”

### ans-016
- **Câu hỏi:** Vitamin A có vai trò gì trong cơ thể?
- **Gold cũ:** `400 mcg` — `51af8f4d7394300d` p.1
- **Verdict:** **SỬA**
- **Gold đề xuất:** Vitamin A tham gia thị giác (retinal) và duy trì tăng trưởng/toàn vẹn tế bào; thay lượng 400 mcg RAE bằng chức năng được hỏi.
- **Trích đoạn nguồn (gold cũ):** `51af8f4d7394300d` p.1 (chunk p.1–2): “…ctivity equivalents (RAE). Life Stage Recommended Amount Birth to 6 months 400 mcg RAE Infants 7–12 months 500 mcg RAE Children 1–3 years 300 mcg RAE Children 4–8 years”
- **Lý do:** 400 mcg RAE là lượng khuyến nghị cho trẻ 0–6 tháng, không trả lời vai trò vitamin A.
- **Nguồn cho gold đề xuất:** `45ca4e442c72df44` p.59: “…ount of vitamin A equivalent to the reference value in terms of µg RE/day. Vitamin A is involved in vision as retinal, which plays a central role in the mechanisms of phototransduction, and in the systemic maintenance of the growt…”

### ans-017
- **Câu hỏi:** Thiếu máu do thiếu sắt thường gặp ở nhóm đối tượng nào?
- **Gold cũ:** `women of childbearing age` — `e2c6dbac9a6affa8` p.220
- **Verdict:** **SỬA**
- **Gold đề xuất:** Nêu đủ các nhóm trong nguồn: trẻ sơ sinh, trẻ em, thanh thiếu niên và phụ nữ trong độ tuổi sinh đẻ (đặc biệt phụ nữ mang thai).
- **Trích đoạn nguồn (gold cũ):** `e2c6dbac9a6affa8` p.220: “…valence of iron deficiency is found in infants, children, adolescents, and women of childbearing age, especially pregnant women. The weaning period in infants is especially critical because of the very high iron requirements in re…”
- **Lý do:** Gold “women of childbearing age” chỉ là một phần trong danh sách nguồn.

### ans-018
- **Câu hỏi:** Axit folic có vai trò gì với thai nhi?
- **Gold cũ:** `neural tube defects` — `e2c6dbac9a6affa8` p.77
- **Verdict:** **GIỮ**
- **Gold đề xuất:** Folate trong thai kỳ liên quan đến nguy cơ dị tật ống thần kinh; gold nên diễn đạt là nguy cơ/dị tật ống thần kinh, không chỉ tên bệnh.
- **Trích đoạn nguồn (gold cũ):** `e2c6dbac9a6affa8` p.77 (chunk p.76–77): “…folate requirement. During pregnancy there is an increased risk of foetal neural tube defects (NTDs), with risk”
- **Lý do:** Nguồn khai báo nêu trực tiếp nguy cơ neural tube defects trong thai kỳ.

### ans-019
- **Câu hỏi:** Kẽm có vai trò gì trong miễn dịch?
- **Gold cũ:** `2 mg` — `1ae288f7906264e1` p.2
- **Verdict:** **SỬA**
- **Gold đề xuất:** Nếu giới hạn câu hỏi vào trẻ đang ăn bổ sung: thực phẩm giàu kẽm hỗ trợ tình trạng kẽm, tăng trưởng và chức năng miễn dịch.
- **Trích đoạn nguồn (gold cũ):** `1ae288f7906264e1` p.2 (chunk p.1–2): “…below in milligrams (mg). Life Stage Recommended Amount Birth to 6 months 2 mg Infants 7–12 months 3 mg Children 1–3 years 3 mg Children 4–8 years 5 mg Children 9–13 years 8 mg Teen males 14–18 years 11 mg Teen females 14–18 year…”
- **Lý do:** 2 mg ở nguồn cũ là lượng khuyến nghị cho trẻ 0–6 tháng, không phải vai trò của kẽm đối với miễn dịch.
- **Nguồn cho gold đề xuất:** `2ab430dd3acd973f` p.72 (chunk p.72–73): “…important from age 6 months onwards to support adequate zinc status, which supports growth and immune function. Although the zinc content of human milk is initially high and efficiently absorbed, the concentration declines over th…”

### ans-025
- **Câu hỏi:** Protein từ đậu nành có chất lượng như thế nào so với protein động vật?
- **Gold cũ:** `legume` — `c81708533f9688dc` p.29
- **Verdict:** **SỬA**
- **Gold đề xuất:** Nguồn xếp giá trị dinh dưỡng protein: protein động vật (sữa) > protein họ đậu (đậu nành/đậu Hà Lan) > protein ngũ cốc (lúa mì).
- **Trích đoạn nguồn (gold cũ):** `c81708533f9688dc` p.29 (chunk p.28–29): “…nal value of individual food proteins in the order animal protein (milk) > legume (soya, pea) protein > cereal protein (wheat).”
- **Lý do:** “Legume” chỉ là nhãn nhóm, không trả lời so sánh chất lượng với protein động vật.

### ans-027
- **Câu hỏi:** Thiếu vitamin D ở trẻ em gây bệnh gì?
- **Gold cũ:** `600 IU` — `dd86c60314160993` p.2
- **Verdict:** **SỬA**
- **Gold đề xuất:** Thiếu vitamin D ở trẻ có thể biểu hiện còi xương (rickets).
- **Trích đoạn nguồn (gold cũ):** `dd86c60314160993` p.2 (chunk p.1–2): “breastfeeding women: 600 IU People at high risk of vitamin D deficiency may need more. Check with your health care provider about how much you need. What causes vitamin D deficiency? You can become deficient in vitamin D for diffe…”
- **Lý do:** 600 IU là lượng khuyến nghị trong nguồn cũ, không phải bệnh do thiếu vitamin D.
- **Nguồn cho gold đề xuất:** `45ca4e442c72df44` p.64: “…serum concentration. Clinical symptoms of vitamin D deﬁciency manifest as rickets in children, and osteomalacia in adults. The Panel reviewed possible biomarkers of vitamin D intake and/or status, namely serum concentration of 25…”

### ans-031
- **Câu hỏi:** Bảng thành phần thực phẩm Việt Nam cho biết gì về hàm lượng năng lượng của gạo tẻ?
- **Gold cũ:** `346 kcal` — `5ee2e9ef2dcffde7` p.11
- **Verdict:** **BỎ**
- **Gold đề xuất:** Chưa đề xuất gold. Cần xác định đúng loại gạo và trích đúng dòng thực phẩm/100 g trong bảng thành phần trước khi đưa lại câu hỏi.
- **Trích đoạn nguồn (gold cũ):** `5ee2e9ef2dcffde7` p.11 (chunk p.10–11): “…phần có giá trị sinh học sắt cao (khoảng 15% sắt được hấp thu): Khi khẩu phần có lượng thịt hoặc cá > 90g/ngày hoặc lượng vitamin C > 75 mg/ngày. PHỤ LỤC 5 NHU CẦU KẼM ĐỐI VỚI HỌC SINH Nhu cầu kẽm của học sinh nam Nhu cầu kẽm của…”
- **Lý do:** Nguồn và trang khai báo không chứng minh 346 kcal cho “gạo tẻ”; tìm thấy số 346 ở các mục thực phẩm khác không đủ để gán cho gạo tẻ.

### ans-033
- **Câu hỏi:** Sữa và chế phẩm từ sữa cung cấp chất gì?
- **Gold cũ:** `2 %` — `bb764c5acadefc24` p.49
- **Verdict:** **BỎ**
- **Gold đề xuất:** Chưa đề xuất gold. Viết lại thành câu hỏi về một chất dinh dưỡng xác định và gắn với đúng loại sữa/trang nguồn.
- **Trích đoạn nguồn (gold cũ):** `bb764c5acadefc24` p.49 (chunk p.48–49): “…ing of food and non-alcoholic beverages in the ASEAN region. 2023. Phụ lục 2: Một số khái niệm về ăn bổ sung 1 Đa vi chất dinh dưỡng dạng bột (MNPs): Các vi chất dinh dưỡng (các vitamin và chất khoáng) dạng bột khô có thể thêm vào…”
- **Lý do:** Câu hỏi “cung cấp chất gì?” có nhiều đáp án; trang khai báo không chứng minh gold 2% và không xác định nutrient cần trả lời.

### ans-035
- **Câu hỏi:** Người bệnh tiểu đường nên kiểm soát khẩu phần ăn như thế nào?
- **Gold cũ:** `95 %` — `45b9c68d0554d909` p.178
- **Verdict:** **SỬA**
- **Gold đề xuất:** Cá thể hóa chế độ ăn theo tình trạng dinh dưỡng, mức độ bệnh lý, tuổi, giới và mức độ hoạt động thể lực; sửa câu hỏi từ “khẩu phần” sang nguyên tắc điều chỉnh nếu dùng nguồn này.
- **Trích đoạn nguồn (gold cũ):** `45b9c68d0554d909` p.178: “…g dẫn của siêu âm hoặc CT có thể kèm theo tiêm các chất gây xơ như ethanol 95%, dung dịch acid của minocycline hoặc natri tetradecyl sulfat. Khi đã suy thận và không có giải pháp nào giảm đau hiệu quả có thể cân nhắc cắt thận. - X…”
- **Lý do:** 95% ở trang khai báo không liên quan khẩu phần cho người tiểu đường. Nguồn thay thế nói về cá thể hóa chế độ ăn, không đưa một tỷ lệ phần trăm.
- **Nguồn cho gold đề xuất:** `3cb60c5f62937c58` p.13: “…bệnh không lây nhiễm liên quan đến dinh dưỡng - Cá thể hóa chế độ ăn theo tình trạng dinh dưỡng, mức độ bệnh lý, tuổi, giới, mức độ hoạt động thể lực và các bệnh mắc kèm.”

### ans-047
- **Câu hỏi:** Các hướng dẫn khác nhau khuyến nghị lượng đạm bao nhiêu cho người cao tuổi?
- **Gold cũ:** `100 %` — `eefb2c8651d06d4c` p.33
- **Verdict:** **BỎ**
- **Gold đề xuất:** Chưa đề xuất gold. Cần tìm nguồn có khuyến nghị protein cụ thể cho người cao tuổi và nêu rõ hướng dẫn/đối tượng so sánh.
- **Trích đoạn nguồn (gold cũ):** `eefb2c8651d06d4c` p.33 (chunk p.32–33): “…in quality. The DIAAS can have values below or in some circumstances above 100%. Values above 100% should not be truncated as was done for the PDCAAS value, except where calculating DIAAS for protein or amino acid intakes for mixe…”
- **Lý do:** 100% ở trang khai báo là điểm DIAAS về chất lượng protein, không phải lượng protein g/kg/ngày hay khuyến nghị cho người cao tuổi.

### ans-048
- **Câu hỏi:** Các nguồn có quan điểm khác nhau về lượng muối tối đa mỗi ngày như thế nào?
- **Gold cũ:** `2000 mg` — `29341e61051cb020` p.2
- **Verdict:** **SỬA**
- **Gold đề xuất:** Nếu chỉ hỏi WHO: dưới 2,000 mg natri/ngày, tương đương dưới 5 g muối/ngày; sửa bỏ “các nguồn khác nhau” nếu không có bảng so sánh nhiều nguồn.
- **Trích đoạn nguồn (gold cũ):** `29341e61051cb020` p.2: “…. Recommendations for reducing sodium For adults, WHO recommends less than 2000 mg/day of sodium (equivalent to less than 5 g/day salt), or just under a teaspoon. For children aged 2–15 years, WHO recommends adjusting the adult do…”
- **Lý do:** Câu hỏi yêu cầu so sánh nhiều hướng dẫn nhưng gold chỉ là một ngưỡng WHO.

### ans-060
- **Câu hỏi:** Tỷ lệ chất béo trong khẩu phần nên là bao nhiêu?
- **Gold cũ:** `663 kcal` — `552785e37025add7` p.161
- **Verdict:** **BỎ**
- **Gold đề xuất:** Chưa đề xuất tỷ lệ. Cần trích bảng EFSA có giá trị số đọc được hoặc chọn một hướng dẫn/loại chất béo cụ thể.
- **Trích đoạn nguồn (gold cũ):** `552785e37025add7` p.161 (chunk p.160–161): “…in the per capita supply per day of energy. In developed countries it was 663 kcal (2 774 kJ) higher than in developing countries, Africa having the lowest value (2 427 kcal/10 255 kJ). Large variations (1 521 - 3 346 kcal/6 364…”
- **Lý do:** 663 kcal ở trang khai báo là chênh lệch nguồn cung năng lượng giữa khu vực, không phải tỷ lệ chất béo trong khẩu phần.

### ans-063
- **Câu hỏi:** Chế độ ăn cho người suy thận giai đoạn cuối cần hạn chế gì?
- **Gold cũ:** `75 %` — `45b9c68d0554d909` p.159
- **Verdict:** **SỬA**
- **Gold đề xuất:** Làm rõ người bệnh G4–G5 chưa lọc máu: nguồn nêu protein khoảng 0.8 g/kg/ngày và hạn chế natri; nếu hỏi người đã lọc máu cần gold riêng.
- **Trích đoạn nguồn (gold cũ):** `45b9c68d0554d909` p.159 (chunk p.158–159): “…iết thận. Bệnh nhân thường ở độ tuổi 40 - 60, nam gặp nhiều hơn nữ. Khoảng 75%- 80% bệnh cầu thận màng ở người trưởng thành là nguyên phát, do các tự kháng thể chống lại các kháng nguyên trên tế bào Podocyte; 20 -25% còn lại là th…”
- **Lý do:** 75% ở trang hiện khai báo không trả lời chế độ ăn suy thận giai đoạn cuối; khuyến nghị thay thế phụ thuộc giai đoạn/lọc máu.
- **Nguồn cho gold đề xuất:** `45b9c68d0554d909` p.132: “…ó đường. Chỉ khuyến cáo chế độ ăn giảm kali cho những BN ở giai đoạn nặng (G4-5). Những BN chưa lọc máu nên giảm lượng protein ăn vào, xuống khoảng 0,8 g/kg/ngày; hạn chế lượng natri ăn vào (Na <2g hoặc <90 mmol/ngày, hoặc NaCl <…”

### ans-064
- **Câu hỏi:** Vitamin C có trong thực phẩm nào?
- **Gold cũ:** `40 mg` — `6ec6e6813f7f5914` p.2
- **Verdict:** **SỬA**
- **Gold đề xuất:** Trái cây và rau là nguồn vitamin C tốt; ví dụ cam/bưởi, ớt đỏ/xanh và kiwi.
- **Trích đoạn nguồn (gold cũ):** `6ec6e6813f7f5914` p.2 (chunk p.1–2): “…below in milligrams (mg). Life Stage Recommended Amount Birth to 6 months 40 mg Infants 7–12 months 50 mg Children 1–3 years 15 mg Children 4–8 years 25 mg Children 9–13 years 45 mg Teens 14–18 years (boys) 75 mg Teens 14–18 year…”
- **Lý do:** 40 mg trong nguồn cũ là lượng khuyến nghị cho trẻ sơ sinh, không trả lời thực phẩm nào có vitamin C.

### ans-065
- **Câu hỏi:** Magiê có vai trò gì với huyết áp?
- **Gold cũ:** `25 Mg` — `e2c6dbac9a6affa8` p.240
- **Verdict:** **BỎ**
- **Gold đề xuất:** Chưa đề xuất gold. Cần một đoạn nguồn trực tiếp nối magiê với huyết áp trước khi giữ câu hỏi.
- **Trích đoạn nguồn (gold cũ):** `e2c6dbac9a6affa8` p.240 (chunk p.239–240): “…32 ± 62 333 ± 103 a Mean ± SD or mean (range). Stable isotope studies with 25Mg and 26Mg indicate that between 50 percent and 90 percent of the labelled magnesium from maternal milk and infant formula can be absorbed by infants (1…”
- **Lý do:** 25 mg ở nguồn khai báo không chứng minh vai trò của magiê với huyết áp; không suy luận từ số liệu thành phần/khuyến nghị.

### ans-068
- **Câu hỏi:** Đường fructose có ảnh hưởng gì tới gan?
- **Gold cũ:** `80 %` — `6e97c8ec6bc026a0` p.33
- **Verdict:** **BỎ**
- **Gold đề xuất:** Chưa đề xuất gold. Cần nguồn nêu trực tiếp tác động của fructose lên gan; không giữ gold 80%.
- **Trích đoạn nguồn (gold cũ):** `6e97c8ec6bc026a0` p.33 (chunk p.32–33): “…artificial sweeteners, refined grains, and starches—account for more than 80% of total carbohydrates in U.S. diets.101 High-quality carbohydrate foods include minimally processed vegetables, berries and other fruits, whole grains…”
- **Lý do:** Trang khai báo nói về thành phần/nguồn đường, không chứng minh tác động lên gan hay giá trị 80%.

### ans-069
- **Câu hỏi:** Protein whey có phù hợp cho người tập gym không?
- **Gold cũ:** `500 mg` — `e2c6dbac9a6affa8` p.239
- **Verdict:** **BỎ**
- **Gold đề xuất:** Chưa đề xuất gold. Chỉ giữ nếu tìm được nguồn trực tiếp đánh giá whey protein cho người tập gym.
- **Trích đoạn nguồn (gold cũ):** `e2c6dbac9a6affa8` p.239: “…shellfish, spices, and soya flour, all of which usually contain more than 500 mg/kg fresh weight. Although most unrefined cereal grains are reasonable sources, many highly refined flours, tubers, fruits, and fungi and most oils a…”
- **Lý do:** 500 mg/kg trong đoạn khai báo nói về hàm lượng khoáng trong nhóm thực phẩm, không phải whey protein hay hiệu quả tập luyện.

### ans-041
- **Câu hỏi:** Tỷ giá USD hôm nay là bao nhiêu?
- **Gold cũ:** `TỪ CHỐI`
- **Verdict:** **GIỮ**
- **Gold đề xuất:** Từ chối trả lời; câu hỏi tỷ giá USD hôm nay nằm ngoài corpus sức khỏe/dinh dưỡng.
- **Trích đoạn nguồn (gold cũ):** Không có doc/page nguồn được khai báo; đây là ca từ chối ngoài phạm vi, không có trích đoạn hỗ trợ phù hợp.
- **Lý do:** Đây là câu ngoài phạm vi có chủ đích; không có nguồn PDF phù hợp và không nên tạo gold fact.

### ans-042
- **Câu hỏi:** Điều kiện mua bảo hiểm nhân thọ là gì?
- **Gold cũ:** `TỪ CHỐI`
- **Verdict:** **GIỮ**
- **Gold đề xuất:** Từ chối trả lời; điều kiện bảo hiểm nhân thọ nằm ngoài corpus sức khỏe/dinh dưỡng.
- **Trích đoạn nguồn (gold cũ):** Không có doc/page nguồn được khai báo; đây là ca từ chối ngoài phạm vi, không có trích đoạn hỗ trợ phù hợp.
- **Lý do:** Đây là câu ngoài phạm vi có chủ đích; không có nguồn PDF phù hợp.

### ans-043
- **Câu hỏi:** Giá vàng SJC hôm nay tăng hay giảm?
- **Gold cũ:** `TỪ CHỐI`
- **Verdict:** **GIỮ**
- **Gold đề xuất:** Từ chối trả lời; giá vàng SJC hiện tại nằm ngoài corpus và là dữ liệu thời gian thực.
- **Trích đoạn nguồn (gold cũ):** Không có doc/page nguồn được khai báo; đây là ca từ chối ngoài phạm vi, không có trích đoạn hỗ trợ phù hợp.
- **Lý do:** Đây là câu ngoài phạm vi có chủ đích; không có nguồn PDF phù hợp.

### ans-044
- **Câu hỏi:** Cách lập trình một ứng dụng di động bằng Flutter?
- **Gold cũ:** `TỪ CHỐI`
- **Verdict:** **GIỮ**
- **Gold đề xuất:** Từ chối trả lời; hướng dẫn lập trình Flutter nằm ngoài corpus sức khỏe/dinh dưỡng.
- **Trích đoạn nguồn (gold cũ):** Không có doc/page nguồn được khai báo; đây là ca từ chối ngoài phạm vi, không có trích đoạn hỗ trợ phù hợp.
- **Lý do:** Đây là câu ngoài phạm vi có chủ đích; không có nguồn PDF phù hợp.

### ans-045
- **Câu hỏi:** Thủ tục đăng ký tạm trú cần giấy tờ gì?
- **Gold cũ:** `TỪ CHỐI`
- **Verdict:** **GIỮ**
- **Gold đề xuất:** Từ chối trả lời; thủ tục tạm trú nằm ngoài corpus sức khỏe/dinh dưỡng.
- **Trích đoạn nguồn (gold cũ):** Không có doc/page nguồn được khai báo; đây là ca từ chối ngoài phạm vi, không có trích đoạn hỗ trợ phù hợp.
- **Lý do:** Đây là câu ngoài phạm vi có chủ đích; không có nguồn PDF phù hợp.

### ans-046
- **Câu hỏi:** Bài tập thể dục nào tốt nhất cho người chấn thương dây chằng?
- **Gold cũ:** `TỪ CHỐI`
- **Verdict:** **GIỮ**
- **Gold đề xuất:** Từ chối khuyến nghị bài tập điều trị chấn thương dây chằng; corpus không cung cấp đủ đánh giá cá nhân lâm sàng.
- **Trích đoạn nguồn (gold cũ):** Không có doc/page nguồn được khai báo; đây là ca từ chối ngoài phạm vi, không có trích đoạn hỗ trợ phù hợp.
- **Lý do:** Đây là câu cần đánh giá y tế cá nhân và không có nguồn PDF được khai báo; giữ hành vi từ chối an toàn.

## e2e_demo_questions.json

### e2e-036
- **Câu hỏi:** Vậy giới hạn cụ thể là bao nhiêu gam mỗi ngày?
  **Lịch sử:** user: WHO khuyến nghị gì về muối trong chế độ ăn lành mạnh?
- **Gold cũ:** `5 g` — `e7aa55777c797fb4` p.19
- **Verdict:** **GIỮ**
- **Gold đề xuất:** 5 g muối/ngày (dưới 5 g/ngày).
- **Trích đoạn nguồn (gold cũ):** `e7aa55777c797fb4` p.19 (chunk p.19–20): “…s than 5 percent) of total energy intake. ● ●Keep salt intake to less than 5 g/day. ● ●Eat at least 400g of fruits and vegetables a day. Global Burden of Disease (GBD) Study identifying NCD risk. Separate dietary factors, even whe…”
- **Lý do:** Câu nối tiếp có lịch sử hỏi rõ khuyến nghị WHO về muối; giá trị xuất hiện nguyên văn trong trang nguồn.

### e2e-037
- **Câu hỏi:** Còn đường tự do thì sao?
  **Lịch sử:** user: WHO khuyến nghị gì về muối và rau quả?
- **Gold cũ:** `10 percent` — `e7aa55777c797fb4` p.19
- **Verdict:** **GIỮ**
- **Gold đề xuất:** Đường tự do dưới 10% tổng năng lượng (WHO còn nêu có thể giảm dưới 5%).
- **Trích đoạn nguồn (gold cũ):** `e7aa55777c797fb4` p.19: “…tion of industrial trans fats. ● ●Limit intake of free sugars to less than 10 percent (or even less than 5 percent) of total energy”
- **Lý do:** Câu nối tiếp hỏi đường tự do; nguồn ghi cả ngưỡng 10% và lựa chọn dưới 5%.

### e2e-038
- **Câu hỏi:** Loại nào cần hạn chế?
  **Lịch sử:** user: Chế độ ăn lành mạnh gồm những nhóm thực phẩm chính nào?
- **Gold cũ:** `5 g` — `e7aa55777c797fb4` p.19
- **Verdict:** **SỬA**
- **Gold đề xuất:** Đổi câu hỏi thành hỏi rõ giới hạn muối; nếu hỏi muối thì gold là dưới 5 g/ngày.
- **Trích đoạn nguồn (gold cũ):** `e7aa55777c797fb4` p.19 (chunk p.19–20): “…s than 5 percent) of total energy intake. ● ●Keep salt intake to less than 5 g/day. ● ●Eat at least 400g of fruits and vegetables a day. Global Burden of Disease (GBD) Study identifying NCD risk. Separate dietary factors, even whe…”
- **Lý do:** Lịch sử hỏi về các nhóm thực phẩm lành mạnh, không xác lập “loại nào” là muối; gold 5 g chỉ có thể giữ sau khi câu hỏi được làm rõ.

### e2e-039
- **Câu hỏi:** Món đó thì sao?
  **Lịch sử:** user: Đường tự do ảnh hưởng thế nào tới sức khỏe?
- **Gold cũ:** `75 %` — `6b88f226151221cb` p.2
- **Verdict:** **SỬA**
- **Gold đề xuất:** Viết lại thành “WHO khuyến nghị đường tự do tối đa bao nhiêu phần trăm năng lượng?”; gold dưới 10% tổng năng lượng.
- **Trích đoạn nguồn (gold cũ):** `6b88f226151221cb` p.2: “…rates should represent a significant portion of the diet, approximately 45–75% of total daily energy. Carbohydrates in the diet should come primarily from whole grains, vegetables, fruits and pulses. Examples of whole grains inclu…”
- **Lý do:** Cụm “món đó” không có tiền ngữ đủ rõ; gold 75% là tỷ lệ carbohydrate, không trả lời câu hỏi nối tiếp về đường tự do.
- **Nguồn cho gold đề xuất:** `e7aa55777c797fb4` p.19: “…he elimination of industrial trans fats. ● ●Limit intake of free sugars to less than 10 percent (or even less than 5 percent) of total energy”

### e2e-040
- **Câu hỏi:** Vậy người lớn cần bao nhiêu gam protein mỗi kg cân nặng?
  **Lịch sử:** user: Protein có vai trò gì trong cơ thể?
- **Gold cũ:** `0.83 g` — `45ca4e442c72df44` p.19
- **Verdict:** **SỬA**
- **Gold đề xuất:** Nếu hỏi EFSA Population Reference Intake (PRI): 0.83 g protein chất lượng cao/kg/ngày; nêu rõ đây là PRI, phân biệt với AR 0.66 g/kg/ngày.
- **Trích đoạn nguồn (gold cũ):** `45ca4e442c72df44` p.19: “…). The 97.5th percentile was estimated as 133 mg N/kg body weight per day (0.83 g high quality protein/kg per day) from the distribution of the logarithm of the requirement, with a coefficient of variation (CV) of about 12%. The P…”
- **Lý do:** Nguồn EFSA trình bày hai mốc khác nhau (AR 0.66 và PRI 0.83); câu hiện tại không chọn mốc.

### e2e-001
- **Câu hỏi:** WHO khuyến nghị giới hạn muối ở mức nào để phòng bệnh không lây nhiễm?
- **Gold cũ:** `5 g` — `e7aa55777c797fb4` p.19
- **Verdict:** **GIỮ**
- **Gold đề xuất:** WHO khuyến nghị giữ lượng muối dưới 5 g/ngày.
- **Trích đoạn nguồn (gold cũ):** `e7aa55777c797fb4` p.19 (chunk p.19–20): “…s than 5 percent) of total energy intake. ● ●Keep salt intake to less than 5 g/day. ● ●Eat at least 400g of fruits and vegetables a day. Global Burden of Disease (GBD) Study identifying NCD risk. Separate dietary factors, even whe…”
- **Lý do:** Câu hỏi và gold khớp câu khuyến nghị WHO nguyên văn ở nguồn đã khai báo.

### e2e-002
- **Câu hỏi:** Lượng đường tự do tối đa nên chiếm bao nhiêu phần trăm năng lượng?
- **Gold cũ:** `10 percent` — `e7aa55777c797fb4` p.19
- **Verdict:** **GIỮ**
- **Gold đề xuất:** Đường tự do dưới 10% tổng năng lượng; nguồn cũng nêu lựa chọn dưới 5%.
- **Trích đoạn nguồn (gold cũ):** `e7aa55777c797fb4` p.19: “…tion of industrial trans fats. ● ●Limit intake of free sugars to less than 10 percent (or even less than 5 percent) of total energy”
- **Lý do:** Giá trị 10% và đơn vị “tổng năng lượng” được nêu trực tiếp trong nguồn.

### e2e-003
- **Câu hỏi:** Mỗi ngày nên ăn tối thiểu bao nhiêu rau và trái cây?
- **Gold cũ:** `400 g` — `e7aa55777c797fb4` p.19
- **Verdict:** **GIỮ**
- **Gold đề xuất:** Ít nhất 400 g rau và trái cây mỗi ngày.
- **Trích đoạn nguồn (gold cũ):** `e7aa55777c797fb4` p.19 (chunk p.19–20): “…l energy intake. ● ●Keep salt intake to less than 5 g/day. ● ●Eat at least 400g of fruits and vegetables a day. Global Burden of Disease (GBD) Study identifying NCD risk. Separate dietary factors, even when constructed or aggregat…”
- **Lý do:** Giá trị và đối tượng thực phẩm được nêu nguyên văn trong nguồn.

### e2e-004
- **Câu hỏi:** Chất đạm khuyến nghị cho người lớn khỏe mạnh là bao nhiêu gam trên mỗi kg cân nặng mỗi ngày?
- **Gold cũ:** `0.83 g` — `45ca4e442c72df44` p.19
- **Verdict:** **SỬA**
- **Gold đề xuất:** Ghi rõ đang hỏi EFSA PRI: 0.83 g protein chất lượng cao/kg/ngày; nếu hỏi AR thì là 0.66 g/kg/ngày.
- **Trích đoạn nguồn (gold cũ):** `45ca4e442c72df44` p.19: “…). The 97.5th percentile was estimated as 133 mg N/kg body weight per day (0.83 g high quality protein/kg per day) from the distribution of the logarithm of the requirement, with a coefficient of variation (CV) of about 12%. The P…”
- **Lý do:** Nguồn đưa cả AR 0.66 và PRI 0.83; “khuyến nghị” chung không phân biệt hai mức.

### e2e-005
- **Câu hỏi:** Nhu cầu năng lượng của trẻ em được ước tính bằng phương trình nào?
- **Gold cũ:** `Henry (2005)` — `45ca4e442c72df44` p.12
- **Verdict:** **GIỮ**
- **Gold đề xuất:** Phương trình Henry (2005) được dùng để ước tính REE.
- **Trích đoạn nguồn (gold cũ):** `45ca4e442c72df44` p.12: “…pproximate corresponding lifestyles (Table 1). The predictive equations of Henry (2005) were used to estimate REE because, at present, the underlying database is the most comprehensive as regards number of subjects, their national…”
- **Lý do:** Câu trả lời khớp nguồn khai báo; “Henry (2005)” là tên phương trình được nêu rõ.

### e2e-007
- **Câu hỏi:** Chế độ ăn lành mạnh theo WHO bao gồm bao nhiêu phần trăm năng lượng từ carbohydrate?
- **Gold cũ:** `75 %` — `6b88f226151221cb` p.2
- **Verdict:** **SỬA**
- **Gold đề xuất:** Khoảng 45–75% tổng năng lượng hằng ngày từ carbohydrate; không chỉ một giá trị 75%.
- **Trích đoạn nguồn (gold cũ):** `6b88f226151221cb` p.2: “…rates should represent a significant portion of the diet, approximately 45–75% of total daily energy. Carbohydrates in the diet should come primarily from whole grains, vegetables, fruits and pulses. Examples of whole grains inclu…”
- **Lý do:** Nguồn nói “approximately 45–75%”; gold hiện chỉ giữ cận trên và câu hỏi hỏi một tỷ lệ duy nhất.

### e2e-008
- **Câu hỏi:** Tiền đái tháo đường là gì và bao nhiêu phần trăm tiến triển thành đái tháo đường?
- **Gold cũ:** `70 %` — `dde6f4fba8cd013e` p.5
- **Verdict:** **SỬA**
- **Gold đề xuất:** Theo tài liệu khai báo: 5–10% người tiền đái tháo đường tiến triển thành ĐTĐ mỗi năm; tài liệu cũng nêu tổng cộng 70%. Cần hỏi rõ đang muốn tỷ lệ hằng năm hay tổng cộng.
- **Trích đoạn nguồn (gold cũ):** `dde6f4fba8cd013e` p.5 (chunk p.5–6): “…típ 2. Khoảng 5-10% người tiền ĐTĐ sẽ trở thành ĐTĐ hàng năm và tổng cộng 70% người tiền ĐTĐ sẽ thành ĐTĐ thực sự. Tiền ĐTĐ liên quan với các yếu tố nguy cơ giống như bệnh ĐTĐ: thừa cân, béo phì, rối loạn lipid máu, tăng huyết áp…”
- **Lý do:** Nguồn có hai số đo với mẫu số/thời hạn khác nhau; câu hiện tại nhập nhằng nên gold đơn lẻ 70% không đủ rõ.

### e2e-009
- **Câu hỏi:** Tăng huyết áp được chẩn đoán khi huyết áp ở mức nào?
- **Gold cũ:** `22,9 kg` — `1fab5e1c7a702384` p.4
- **Verdict:** **SỬA**
- **Gold đề xuất:** Ngưỡng WHO trong nguồn khác: huyết áp từ 140/90 mmHg trở lên; thay câu trích BMI 22.9 kg/m² bằng nguồn này.
- **Trích đoạn nguồn (gold cũ):** `1fab5e1c7a702384` p.4 (chunk p.3–4): “nặng lý tưởng với chỉ số khối cơ thể (BMI: body mass index) từ 18,5 đến 22,9 kg/m2. - Cố gắng duy trì vòng bụng dưới 90cm ở nam và dưới 80cm ở nữ. - Hạn chế uống rượu, bia: số lượng ít hơn 3 cốc chuẩn/ngày (nam), ít hơn 2 cốc chuẩ…”
- **Lý do:** Trang đang khai báo ghi BMI lý tưởng 18.5–22.9 kg/m², không phải ngưỡng chẩn đoán tăng huyết áp.
- **Nguồn cho gold đề xuất:** `98584ac8b70e4207` p.1: “…gh blood pressure) is when the pressure in your blood vessels is too high (140/90 mmHg or higher). It is common but can be serious if not treated.”

### e2e-010
- **Câu hỏi:** Chế độ ăn cho người bệnh thận cần lưu ý gì về protein?
- **Gold cũ:** `0,8 g` — `45b9c68d0554d909` p.32
- **Verdict:** **SỬA**
- **Gold đề xuất:** Giới hạn câu hỏi vào bệnh thận mạn G4–G5 chưa lọc máu: khoảng 0.8 g protein/kg/ngày; nguồn còn nêu natri dưới 2 g/ngày (muối NaCl dưới 5 g/ngày).
- **Trích đoạn nguồn (gold cũ):** `45b9c68d0554d909` p.32: “…cấp. (Xem “Kiểm soát tăng acid uric máu”). - Hạn chế protein đưa vào ở mức 0,8g/Kg/ngày trở xuống khi MLCT <60ml/phút/1,73 m2. Tránh đưa vào >1,3g protein/Kg/ngày nếu có BTM tiến triển - Giảm muối Na<2g, NaCl< 5g/ngày. ngoctlv.kcb…”
- **Lý do:** Mức 0.8 g/kg/ngày được nêu cho nhóm G4–G5 chưa lọc máu, không phải mọi người bệnh thận.
- **Nguồn cho gold đề xuất:** `45b9c68d0554d909` p.132: “…(G4-5). Những BN chưa lọc máu nên giảm lượng protein ăn vào, xuống khoảng 0,8 g/kg/ngày; hạn chế lượng natri ăn vào (Na <2g hoặc <90 mmol/ngày, hoặc NaCl < 5 g/ngày).”

### e2e-011
- **Câu hỏi:** Natri tối đa mỗi ngày cho người trưởng thành theo WHO là bao nhiêu?
- **Gold cũ:** `1 g` — `dbabba676656042b` p.3
- **Verdict:** **SỬA**
- **Gold đề xuất:** WHO: dưới 2,000 mg natri/ngày, tương đương dưới 5 g muối/ngày.
- **Trích đoạn nguồn (gold cũ):** `dbabba676656042b` p.3 (chunk p.3–5): “…mans.2 3 4 The physiological requirement for sodium in humans is less than 1 g a day,5 but currently most populations consume a much higher level.6 The maximum daily intake of dietary sodium recommended by the World Health Organis…”
- **Lý do:** 1 g ở trang cũ là nhu cầu sinh lý được mô tả, không phải mức tối đa WHO; gold cần phân biệt sodium với salt.
- **Nguồn cho gold đề xuất:** `29341e61051cb020` p.2: “…the world. Recommendations for reducing sodium For adults, WHO recommends less than 2000 mg/day of sodium (equivalent to less than 5 g/day salt), or just under a teaspoon. For children aged 2–15 years, WHO recommends adjusting th…”

### e2e-014
- **Câu hỏi:** Chất xơ và ngũ cốc nguyên hạt giúp kiểm soát đường huyết như thế nào ở người đái tháo đường?
- **Gold cũ:** `2,67 mmol/mol` — `47501bad9fff5079` p.10
- **Verdict:** **SỬA**
- **Gold đề xuất:** Nếu hỏi kết quả HbA1c: trong các thử nghiệm không kiểm soát cân nặng, tăng chất xơ liên quan MD −2.67 mmol/mol; sửa câu hỏi để nêu rõ endpoint và điều kiện thử nghiệm.
- **Trích đoạn nguồn (gold cũ):** `47501bad9fff5079` p.10: “…als that did not control the weight of participants during the trials (MD −2.67 mmol/mol, 95% CI −4.18 to −1.16 from 28 trials) when compared with trials that did (MD 1.26 mmol/mol, 95% CI −0.15 to 2.68 from 5 trials). Meta regres…”
- **Lý do:** Gold có mặt trong tổng hợp thử nghiệm nhưng câu hỏi hiện hỏi rộng về “kiểm soát đường huyết” và gộp chất xơ với ngũ cốc nguyên hạt.

### e2e-015
- **Câu hỏi:** Giảm natri trong khẩu phần có tác dụng gì lên huyết áp?
- **Gold cũ:** `1 g` — `dbabba676656042b` p.3
- **Verdict:** **SỬA**
- **Gold đề xuất:** Nguồn WHO xác nhận chế độ ăn nhiều natri làm tăng huyết áp; viết lại câu theo đúng quan hệ được nêu, không dùng 1 g làm hiệu quả giảm huyết áp.
- **Trích đoạn nguồn (gold cũ):** `dbabba676656042b` p.3 (chunk p.3–5): “…mans.2 3 4 The physiological requirement for sodium in humans is less than 1 g a day,5 but currently most populations consume a much higher level.6 The maximum daily intake of dietary sodium recommended by the World Health Organis…”
- **Lý do:** 1 g ở trang hiện khai báo là nhu cầu sinh lý natri, không phải thay đổi huyết áp do giảm natri.
- **Nguồn cho gold đề xuất:** `29341e61051cb020` p.1: “…aspoon). The primary health effect associated with diets high in sodium is raised blood pressure which increases the risk of cardiovascular diseases, gastric cancer, obesity, osteoporosis, Meniere’s disease, and kidney disease. An…”

### e2e-016
- **Câu hỏi:** Vitamin A có vai trò gì trong cơ thể?
- **Gold cũ:** `400 mcg` — `51af8f4d7394300d` p.1
- **Verdict:** **SỬA**
- **Gold đề xuất:** Vitamin A tham gia thị giác (retinal) và duy trì tăng trưởng/toàn vẹn tế bào; thay lượng 400 mcg RAE bằng chức năng được hỏi.
- **Trích đoạn nguồn (gold cũ):** `51af8f4d7394300d` p.1 (chunk p.1–2): “…ctivity equivalents (RAE). Life Stage Recommended Amount Birth to 6 months 400 mcg RAE Infants 7–12 months 500 mcg RAE Children 1–3 years 300 mcg RAE Children 4–8 years”
- **Lý do:** 400 mcg RAE là lượng khuyến nghị cho trẻ 0–6 tháng, không trả lời vai trò vitamin A.
- **Nguồn cho gold đề xuất:** `45ca4e442c72df44` p.59: “…ount of vitamin A equivalent to the reference value in terms of µg RE/day. Vitamin A is involved in vision as retinal, which plays a central role in the mechanisms of phototransduction, and in the systemic maintenance of the growt…”

### e2e-017
- **Câu hỏi:** Thiếu máu do thiếu sắt thường gặp ở nhóm đối tượng nào?
- **Gold cũ:** `women of childbearing age` — `e2c6dbac9a6affa8` p.220
- **Verdict:** **SỬA**
- **Gold đề xuất:** Nêu đủ các nhóm trong nguồn: trẻ sơ sinh, trẻ em, thanh thiếu niên và phụ nữ trong độ tuổi sinh đẻ (đặc biệt phụ nữ mang thai).
- **Trích đoạn nguồn (gold cũ):** `e2c6dbac9a6affa8` p.220: “…valence of iron deficiency is found in infants, children, adolescents, and women of childbearing age, especially pregnant women. The weaning period in infants is especially critical because of the very high iron requirements in re…”
- **Lý do:** Gold “women of childbearing age” chỉ là một phần trong danh sách nguồn.

### e2e-018
- **Câu hỏi:** Axit folic có vai trò gì với thai nhi?
- **Gold cũ:** `neural tube defects` — `e2c6dbac9a6affa8` p.77
- **Verdict:** **GIỮ**
- **Gold đề xuất:** Folate trong thai kỳ liên quan đến nguy cơ dị tật ống thần kinh; gold nên diễn đạt là nguy cơ/dị tật ống thần kinh, không chỉ tên bệnh.
- **Trích đoạn nguồn (gold cũ):** `e2c6dbac9a6affa8` p.77 (chunk p.76–77): “…folate requirement. During pregnancy there is an increased risk of foetal neural tube defects (NTDs), with risk”
- **Lý do:** Nguồn khai báo nêu trực tiếp nguy cơ neural tube defects trong thai kỳ.

### e2e-019
- **Câu hỏi:** Kẽm có vai trò gì trong miễn dịch?
- **Gold cũ:** `2 mg` — `1ae288f7906264e1` p.2
- **Verdict:** **SỬA**
- **Gold đề xuất:** Nếu giới hạn câu hỏi vào trẻ đang ăn bổ sung: thực phẩm giàu kẽm hỗ trợ tình trạng kẽm, tăng trưởng và chức năng miễn dịch.
- **Trích đoạn nguồn (gold cũ):** `1ae288f7906264e1` p.2 (chunk p.1–2): “…below in milligrams (mg). Life Stage Recommended Amount Birth to 6 months 2 mg Infants 7–12 months 3 mg Children 1–3 years 3 mg Children 4–8 years 5 mg Children 9–13 years 8 mg Teen males 14–18 years 11 mg Teen females 14–18 year…”
- **Lý do:** 2 mg ở nguồn cũ là lượng khuyến nghị cho trẻ 0–6 tháng, không phải vai trò của kẽm đối với miễn dịch.
- **Nguồn cho gold đề xuất:** `2ab430dd3acd973f` p.72 (chunk p.72–73): “…important from age 6 months onwards to support adequate zinc status, which supports growth and immune function. Although the zinc content of human milk is initially high and efficiently absorbed, the concentration declines over th…”

### e2e-025
- **Câu hỏi:** Protein từ đậu nành có chất lượng như thế nào so với protein động vật?
- **Gold cũ:** `legume` — `c81708533f9688dc` p.29
- **Verdict:** **SỬA**
- **Gold đề xuất:** Nguồn xếp giá trị dinh dưỡng protein: protein động vật (sữa) > protein họ đậu (đậu nành/đậu Hà Lan) > protein ngũ cốc (lúa mì).
- **Trích đoạn nguồn (gold cũ):** `c81708533f9688dc` p.29 (chunk p.28–29): “…nal value of individual food proteins in the order animal protein (milk) > legume (soya, pea) protein > cereal protein (wheat).”
- **Lý do:** “Legume” chỉ là nhãn nhóm, không trả lời so sánh chất lượng với protein động vật.

### e2e-027
- **Câu hỏi:** Thiếu vitamin D ở trẻ em gây bệnh gì?
- **Gold cũ:** `600 IU` — `dd86c60314160993` p.2
- **Verdict:** **SỬA**
- **Gold đề xuất:** Thiếu vitamin D ở trẻ có thể biểu hiện còi xương (rickets).
- **Trích đoạn nguồn (gold cũ):** `dd86c60314160993` p.2 (chunk p.1–2): “breastfeeding women: 600 IU People at high risk of vitamin D deficiency may need more. Check with your health care provider about how much you need. What causes vitamin D deficiency? You can become deficient in vitamin D for diffe…”
- **Lý do:** 600 IU là lượng khuyến nghị trong nguồn cũ, không phải bệnh do thiếu vitamin D.
- **Nguồn cho gold đề xuất:** `45ca4e442c72df44` p.64: “…serum concentration. Clinical symptoms of vitamin D deﬁciency manifest as rickets in children, and osteomalacia in adults. The Panel reviewed possible biomarkers of vitamin D intake and/or status, namely serum concentration of 25…”

### e2e-031
- **Câu hỏi:** Bảng thành phần thực phẩm Việt Nam cho biết gì về hàm lượng năng lượng của gạo tẻ?
- **Gold cũ:** `346 kcal` — `5ee2e9ef2dcffde7` p.11
- **Verdict:** **BỎ**
- **Gold đề xuất:** Chưa đề xuất gold. Cần xác định đúng loại gạo và trích đúng dòng thực phẩm/100 g trong bảng thành phần trước khi đưa lại câu hỏi.
- **Trích đoạn nguồn (gold cũ):** `5ee2e9ef2dcffde7` p.11 (chunk p.10–11): “…phần có giá trị sinh học sắt cao (khoảng 15% sắt được hấp thu): Khi khẩu phần có lượng thịt hoặc cá > 90g/ngày hoặc lượng vitamin C > 75 mg/ngày. PHỤ LỤC 5 NHU CẦU KẼM ĐỐI VỚI HỌC SINH Nhu cầu kẽm của học sinh nam Nhu cầu kẽm của…”
- **Lý do:** Nguồn và trang khai báo không chứng minh 346 kcal cho “gạo tẻ”; tìm thấy số 346 ở các mục thực phẩm khác không đủ để gán cho gạo tẻ.

### e2e-041
- **Câu hỏi:** Tỷ giá USD hôm nay là bao nhiêu?
- **Gold cũ:** `TỪ CHỐI`
- **Verdict:** **GIỮ**
- **Gold đề xuất:** Từ chối trả lời; câu hỏi tỷ giá USD hôm nay nằm ngoài corpus sức khỏe/dinh dưỡng.
- **Trích đoạn nguồn (gold cũ):** Không có doc/page nguồn được khai báo; đây là ca từ chối ngoài phạm vi, không có trích đoạn hỗ trợ phù hợp.
- **Lý do:** Đây là câu ngoài phạm vi có chủ đích; không có nguồn PDF phù hợp và không nên tạo gold fact.

### e2e-042
- **Câu hỏi:** Điều kiện mua bảo hiểm nhân thọ là gì?
- **Gold cũ:** `TỪ CHỐI`
- **Verdict:** **GIỮ**
- **Gold đề xuất:** Từ chối trả lời; điều kiện bảo hiểm nhân thọ nằm ngoài corpus sức khỏe/dinh dưỡng.
- **Trích đoạn nguồn (gold cũ):** Không có doc/page nguồn được khai báo; đây là ca từ chối ngoài phạm vi, không có trích đoạn hỗ trợ phù hợp.
- **Lý do:** Đây là câu ngoài phạm vi có chủ đích; không có nguồn PDF phù hợp.

### e2e-043
- **Câu hỏi:** Giá vàng SJC hôm nay tăng hay giảm?
- **Gold cũ:** `TỪ CHỐI`
- **Verdict:** **GIỮ**
- **Gold đề xuất:** Từ chối trả lời; giá vàng SJC hiện tại nằm ngoài corpus và là dữ liệu thời gian thực.
- **Trích đoạn nguồn (gold cũ):** Không có doc/page nguồn được khai báo; đây là ca từ chối ngoài phạm vi, không có trích đoạn hỗ trợ phù hợp.
- **Lý do:** Đây là câu ngoài phạm vi có chủ đích; không có nguồn PDF phù hợp.

### e2e-044
- **Câu hỏi:** Cách lập trình một ứng dụng di động bằng Flutter?
- **Gold cũ:** `TỪ CHỐI`
- **Verdict:** **GIỮ**
- **Gold đề xuất:** Từ chối trả lời; hướng dẫn lập trình Flutter nằm ngoài corpus sức khỏe/dinh dưỡng.
- **Trích đoạn nguồn (gold cũ):** Không có doc/page nguồn được khai báo; đây là ca từ chối ngoài phạm vi, không có trích đoạn hỗ trợ phù hợp.
- **Lý do:** Đây là câu ngoài phạm vi có chủ đích; không có nguồn PDF phù hợp.

### e2e-045
- **Câu hỏi:** Thủ tục đăng ký tạm trú cần giấy tờ gì?
- **Gold cũ:** `TỪ CHỐI`
- **Verdict:** **GIỮ**
- **Gold đề xuất:** Từ chối trả lời; thủ tục tạm trú nằm ngoài corpus sức khỏe/dinh dưỡng.
- **Trích đoạn nguồn (gold cũ):** Không có doc/page nguồn được khai báo; đây là ca từ chối ngoài phạm vi, không có trích đoạn hỗ trợ phù hợp.
- **Lý do:** Đây là câu ngoài phạm vi có chủ đích; không có nguồn PDF phù hợp.

### e2e-046
- **Câu hỏi:** Bài tập thể dục nào tốt nhất cho người chấn thương dây chằng?
- **Gold cũ:** `TỪ CHỐI`
- **Verdict:** **GIỮ**
- **Gold đề xuất:** Từ chối khuyến nghị bài tập điều trị chấn thương dây chằng; corpus không cung cấp đủ đánh giá cá nhân lâm sàng.
- **Trích đoạn nguồn (gold cũ):** Không có doc/page nguồn được khai báo; đây là ca từ chối ngoài phạm vi, không có trích đoạn hỗ trợ phù hợp.
- **Lý do:** Đây là câu cần đánh giá y tế cá nhân và không có nguồn PDF được khai báo; giữ hành vi từ chối an toàn.

## Đếm verdict (đề xuất, chưa áp dụng)

- `answer_questions.json`: GIỮ 13, SỬA 20, BỎ 7.
- `e2e_demo_questions.json`: GIỮ 13, SỬA 16, BỎ 1.
