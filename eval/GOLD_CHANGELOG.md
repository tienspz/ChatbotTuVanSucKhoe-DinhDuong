# GOLD_CHANGELOG (gold-v2)

Áp dụng theo duyệt toàn bộ đề xuất trong `gold_review.md` và `retrieval_gold_review.md`; không dùng đáp án model. Mọi đoạn trích dưới đây lấy từ `artifacts/vector_store/processed/chunks.jsonl` (chỉ gộp khoảng trắng). Gold v1 được giữ ở tag `gold-v1`; các ca BỎ được lưu tại `eval/gold_removed.json`.

## ans-036
- Verdict: **GIỮ**; gold cũ → gold v2: 5 g → 5 g.
- Câu hỏi v2: Vậy giới hạn cụ thể là bao nhiêu gam mỗi ngày?
- Nguồn: `e7aa55777c797fb4` tr. 19: “● ●Keep salt intake to less than 5 g/day.”
- Lý do: Câu nối tiếp có lịch sử hỏi rõ khuyến nghị WHO về muối; giá trị xuất hiện nguyên văn trong trang nguồn.

## ans-037
- Verdict: **GIỮ**; gold cũ → gold v2: 10 percent → 10 percent.
- Câu hỏi v2: Còn đường tự do thì sao?
- Nguồn: `e7aa55777c797fb4` tr. 19: “● ●Limit intake of free sugars to less than 10 percent (or even less than 5 percent) of total energy”
- Lý do: Câu nối tiếp hỏi đường tự do; nguồn ghi cả ngưỡng 10% và lựa chọn dưới 5%.

## ans-038
- Verdict: **SỬA**; gold cũ → gold v2: 5 g → dưới 5 g muối/ngày.
- Câu hỏi v2: WHO khuyến nghị giới hạn lượng muối tối đa mỗi ngày ở mức nào?
- Nguồn: `e7aa55777c797fb4` tr. 19: “● ●Keep salt intake to less than 5 g/day.”
- Lý do: Lịch sử hỏi về các nhóm thực phẩm lành mạnh, không xác lập “loại nào” là muối; gold 5 g chỉ có thể giữ sau khi câu hỏi được làm rõ.

## ans-039
- Verdict: **SỬA**; gold cũ → gold v2: 75 % → dưới 10% tổng năng lượng.
- Câu hỏi v2: Vậy WHO khuyến nghị đường tự do tối đa bao nhiêu phần trăm tổng năng lượng?
- Nguồn: `e7aa55777c797fb4` tr. 19: “● ●Limit intake of free sugars to less than 10 percent (or even less than 5 percent) of total energy”
- Lý do: Cụm “món đó” không có tiền ngữ đủ rõ; gold 75% là tỷ lệ carbohydrate, không trả lời câu hỏi nối tiếp về đường tự do.

## ans-040
- Verdict: **SỬA**; gold cũ → gold v2: 0.83 g → 0.83 g protein chất lượng cao/kg/ngày.
- Câu hỏi v2: Vậy theo EFSA PRI, người lớn cần bao nhiêu protein chất lượng cao trên mỗi kg cân nặng mỗi ngày?
- Nguồn: `45ca4e442c72df44` tr. 19: “The 97.5th percentile was estimated as 133 mg N/kg body weight per day (0.83 g high quality protein/kg per day) from the distribution of the logarithm of the requirement, with a coefficient of variation (CV) of about 12%.”
- Lý do: Nguồn EFSA trình bày hai mốc khác nhau (AR 0.66 và PRI 0.83); câu hiện tại không chọn mốc.

## ans-001
- Verdict: **GIỮ**; gold cũ → gold v2: 5 g → 5 g.
- Câu hỏi v2: WHO khuyến nghị giới hạn muối ở mức nào để phòng bệnh không lây nhiễm?
- Nguồn: `e7aa55777c797fb4` tr. 19: “● ●Keep salt intake to less than 5 g/day.”
- Lý do: Câu hỏi và gold khớp câu khuyến nghị WHO nguyên văn ở nguồn đã khai báo.

## ans-002
- Verdict: **GIỮ**; gold cũ → gold v2: 10 percent → 10 percent.
- Câu hỏi v2: Lượng đường tự do tối đa nên chiếm bao nhiêu phần trăm năng lượng?
- Nguồn: `e7aa55777c797fb4` tr. 19: “● ●Limit intake of free sugars to less than 10 percent (or even less than 5 percent) of total energy”
- Lý do: Giá trị 10% và đơn vị “tổng năng lượng” được nêu trực tiếp trong nguồn.

## ans-003
- Verdict: **GIỮ**; gold cũ → gold v2: 400 g → 400 g.
- Câu hỏi v2: Mỗi ngày nên ăn tối thiểu bao nhiêu rau và trái cây?
- Nguồn: `e7aa55777c797fb4` tr. 19: “● ●Eat at least 400g of fruits and vegetables a day.”
- Lý do: Giá trị và đối tượng thực phẩm được nêu nguyên văn trong nguồn.

## ans-004
- Verdict: **SỬA**; gold cũ → gold v2: 0.83 g → 0.83 g protein chất lượng cao/kg/ngày.
- Câu hỏi v2: Theo EFSA PRI, người lớn khỏe mạnh cần bao nhiêu protein chất lượng cao trên mỗi kg cân nặng mỗi ngày?
- Nguồn: `45ca4e442c72df44` tr. 19: “The 97.5th percentile was estimated as 133 mg N/kg body weight per day (0.83 g high quality protein/kg per day) from the distribution of the logarithm of the requirement, with a coefficient of variation (CV) of about 12%.”
- Lý do: Nguồn đưa cả AR 0.66 và PRI 0.83; “khuyến nghị” chung không phân biệt hai mức.

## ans-005
- Verdict: **GIỮ**; gold cũ → gold v2: Henry (2005) → Henry (2005).
- Câu hỏi v2: Nhu cầu năng lượng của trẻ em được ước tính bằng phương trình nào?
- Nguồn: `45ca4e442c72df44` tr. 12: “The predictive equations of Henry (2005) were used to estimate REE because, at present, the underlying database is the most comprehensive as regards number of subjects, their nationalities and age groups.”
- Lý do: Câu trả lời khớp nguồn khai báo; “Henry (2005)” là tên phương trình được nêu rõ.

## ans-007
- Verdict: **SỬA**; gold cũ → gold v2: 75 % → khoảng 45–75% tổng năng lượng.
- Câu hỏi v2: Theo hướng dẫn WHO được trích dẫn, carbohydrate nên cung cấp khoảng bao nhiêu phần trăm tổng năng lượng hằng ngày?
- Nguồn: `6b88f226151221cb` tr. 2: “The amount of carbohydrate in the diet can vary and although low and very low carbohydrate diets are used to treat certain conditions, for most people a variety of unrefined carbohydrates should represent a significant portion of the diet, approximately 45–75% of total daily energy.”
- Lý do: Nguồn nói “approximately 45–75%”; gold hiện chỉ giữ cận trên và câu hỏi hỏi một tỷ lệ duy nhất.

## ans-008
- Verdict: **SỬA**; gold cũ → gold v2: 70 % → khoảng 5–10% mỗi năm.
- Câu hỏi v2: Theo tài liệu, mỗi năm bao nhiêu phần trăm người tiền đái tháo đường tiến triển thành đái tháo đường?
- Nguồn: `dde6f4fba8cd013e` tr. 5: “Khoảng 5-10% người tiền ĐTĐ sẽ trở thành ĐTĐ hàng năm và tổng cộng 70% người tiền ĐTĐ sẽ thành ĐTĐ thực sự.”
- Lý do: Nguồn có hai số đo với mẫu số/thời hạn khác nhau; câu hiện tại nhập nhằng nên gold đơn lẻ 70% không đủ rõ.

## ans-009
- Verdict: **SỬA**; gold cũ → gold v2: 22,9 kg → 140/90 mmHg trở lên.
- Câu hỏi v2: Tăng huyết áp được xác định khi huyết áp ở mức nào theo nguồn WHO này?
- Nguồn: `98584ac8b70e4207` tr. 1: “Overview Hypertension (high blood pressure) is when the pressure in your blood vessels is too high (140/90 mmHg or higher).”
- Lý do: Trang đang khai báo ghi BMI lý tưởng 18.5–22.9 kg/m², không phải ngưỡng chẩn đoán tăng huyết áp.

## ans-010
- Verdict: **SỬA**; gold cũ → gold v2: 0,8 g → Protein khoảng 0,8 g/kg/ngày; Hạn chế natri dưới 2 g/ngày hoặc NaCl dưới 5 g/ngày.
- Câu hỏi v2: Với người bệnh thận mạn G4–G5 chưa lọc máu, nguồn khuyến nghị lưu ý gì về protein và natri?
- Nguồn: `45b9c68d0554d909` tr. 132: “Những BN chưa lọc máu nên giảm lượng protein ăn vào, xuống khoảng 0,8 g/kg/ngày; hạn chế lượng natri ăn vào (Na <2g hoặc <90 mmol/ngày, hoặc NaCl < 5 g/ngày).”
- Lý do: Mức 0.8 g/kg/ngày được nêu cho nhóm G4–G5 chưa lọc máu, không phải mọi người bệnh thận.

## ans-011
- Verdict: **SỬA**; gold cũ → gold v2: 1 g → Dưới 2.000 mg natri/ngày, tương đương dưới 5 g muối/ngày.
- Câu hỏi v2: Theo WHO, giới hạn natri hằng ngày cho người trưởng thành là bao nhiêu?
- Nguồn: `29341e61051cb020` tr. 2: “Recommendations for reducing sodium For adults, WHO recommends less than 2000 mg/day of sodium (equivalent to less than 5 g/day salt), or just under a teaspoon.”
- Lý do: 1 g ở trang cũ là nhu cầu sinh lý được mô tả, không phải mức tối đa WHO; gold cần phân biệt sodium với salt.

## ans-014
- Verdict: **SỬA**; gold cũ → gold v2: 2,67 mmol/mol → MD −2.67 mmol/mol.
- Câu hỏi v2: Trong các thử nghiệm không kiểm soát cân nặng, tăng chất xơ liên quan thay đổi HbA1c trung bình bao nhiêu?
- Nguồn: `47501bad9fff5079` tr. 10: “Meta regression did indicate the reduction in HbA1c was greater in trials that did not control the weight of participants during the trials (MD −2.67 mmol/mol, 95% CI −4.18 to −1.16 from 28 trials) when compared with trials that did (MD 1.26 mmol/mol, 95% CI −0.15 to 2.68 from 5 trials).”
- Lý do: Gold có mặt trong tổng hợp thử nghiệm nhưng câu hỏi hiện hỏi rộng về “kiểm soát đường huyết” và gộp chất xơ với ngũ cốc nguyên hạt.

## ans-015
- Verdict: **SỬA**; gold cũ → gold v2: 1 g → Làm tăng huyết áp.
- Câu hỏi v2: Theo WHO, chế độ ăn nhiều natri có ảnh hưởng gì tới huyết áp?
- Nguồn: `29341e61051cb020` tr. 1: “The primary health effect associated with diets high in sodium is raised blood pressure which increases the risk of cardiovascular diseases, gastric cancer, obesity, osteoporosis, Meniere’s disease, and kidney disease.”
- Lý do: 1 g ở trang hiện khai báo là nhu cầu sinh lý natri, không phải thay đổi huyết áp do giảm natri.

## ans-016
- Verdict: **SỬA**; gold cũ → gold v2: 400 mcg → Tham gia thị giác dưới dạng retinal; Duy trì tăng trưởng và toàn vẹn tế bào.
- Câu hỏi v2: Vitamin A tham gia chức năng nào trong cơ thể theo EFSA?
- Nguồn: `45ca4e442c72df44` tr. 59: “Vitamin A is involved in vision as retinal, which plays a central role in the mechanisms of phototransduction, and in the systemic maintenance of the growth and integrity of cells in body tissues through the action of retinoic acid, which acts as regulator of genomic expression.”
- Lý do: 400 mcg RAE là lượng khuyến nghị cho trẻ 0–6 tháng, không trả lời vai trò vitamin A.

## ans-017
- Verdict: **SỬA**; gold cũ → gold v2: women of childbearing age → Trẻ sơ sinh, trẻ em, thanh thiếu niên và phụ nữ trong độ tuổi sinh đẻ, đặc biệt phụ nữ mang thai.
- Câu hỏi v2: Theo nguồn EFSA, thiếu sắt thường gặp ở những nhóm nào?
- Nguồn: `e2c6dbac9a6affa8` tr. 220: “Iron deficiency Populations at risk for iron deficiency Worldwide, the highest prevalence of iron deficiency is found in infants, children, adolescents, and women of childbearing age, especially pregnant women.”
- Lý do: Gold “women of childbearing age” chỉ là một phần trong danh sách nguồn.

## ans-018
- Verdict: **GIỮ**; gold cũ → gold v2: neural tube defects → neural tube defects.
- Câu hỏi v2: Axit folic có vai trò gì với thai nhi?
- Nguồn: `e2c6dbac9a6affa8` tr. 77: “During pregnancy there is an increased risk of foetal neural tube defects (NTDs), with risk”
- Lý do: Nguồn khai báo nêu trực tiếp nguy cơ neural tube defects trong thai kỳ.

## ans-019
- Verdict: **SỬA**; gold cũ → gold v2: 2 mg → Hỗ trợ tình trạng kẽm; Hỗ trợ tăng trưởng và chức năng miễn dịch.
- Câu hỏi v2: Từ khoảng 6 tháng tuổi, thực phẩm giàu kẽm hỗ trợ điều gì ở trẻ?
- Nguồn: `2ab430dd3acd973f` tr. 72: “INTRODUCE ZINC-RICH FOODS TO INFANTS STARTING AT ABOUT 6 MONTHS OLD Zinc-rich complementary foods (e.g., meats, beans, zincfortified infant cereals) are important from age 6 months onwards to support adequate zinc status, which supports growth and immune function.”
- Lý do: 2 mg ở nguồn cũ là lượng khuyến nghị cho trẻ 0–6 tháng, không phải vai trò của kẽm đối với miễn dịch.

## ans-025
- Verdict: **SỬA**; gold cũ → gold v2: legume → Sữa > protein họ đậu (đậu nành/đậu Hà Lan) > protein ngũ cốc (lúa mì).
- Câu hỏi v2: Theo cách xếp hạng NPPU trong nguồn, protein đậu nành so với sữa và lúa mì như thế nào?
- Nguồn: `c81708533f9688dc` tr. 29: “Interestingly, this approach shows a nutritional value of individual food proteins in the order animal protein (milk) > legume (soya, pea) protein > cereal protein (wheat).”
- Lý do: “Legume” chỉ là nhãn nhóm, không trả lời so sánh chất lượng với protein động vật.

## ans-027
- Verdict: **SỬA**; gold cũ → gold v2: 600 IU → Còi xương (rickets).
- Câu hỏi v2: Thiếu vitamin D ở trẻ em có thể biểu hiện thành bệnh gì?
- Nguồn: `45ca4e442c72df44` tr. 64: “Clinical symptoms of vitamin D deﬁciency manifest as rickets in children, and osteomalacia in adults.”
- Lý do: 600 IU là lượng khuyến nghị trong nguồn cũ, không phải bệnh do thiếu vitamin D.

## ans-031
- Verdict: **BỎ**; gold cũ → gold v2: 346 kcal → Đã chuyển khỏi tập hoạt động (BỎ).
- Câu hỏi v2: Bảng thành phần thực phẩm Việt Nam cho biết gì về hàm lượng năng lượng của gạo tẻ?
- Nguồn: `5ee2e9ef2dcffde7` tr. 11: “PHỤ LỤC 6 NHU CẦU VITAMIN A ĐỐI VỚI HỌC SINH Học sinh nữ (µg - Nhóm tuổi Học sinh nam (µg - RAE/ngày) RAE/ngày) 6-7 tuổi 450 400 8-9 tuổi 500 500 10-11 tuổi 600 600 12-14 tuổi 800 700 15-17 tuổi 18-19 tuổi PHỤ LỤC 7 THÀNH PHẦN DINH DƯỠNG CỦA MỘT SỐ THỰC PHẨM THÔNG DỤNG (trong 100g thực phẩm ăn được) Chất đạm Chất béo Chất bột Chất Canxi Sắt Kẽm Vitamin A Tỷ lệ ăn được Năng lượng đường xơ TT Tên và mô tả thực phẩm hun”
- Lý do: Nguồn và trang khai báo không chứng minh 346 kcal cho “gạo tẻ”; tìm thấy số 346 ở các mục thực phẩm khác không đủ để gán cho gạo tẻ.

## ans-033
- Verdict: **BỎ**; gold cũ → gold v2: 2 % → Đã chuyển khỏi tập hoạt động (BỎ).
- Câu hỏi v2: Sữa và chế phẩm từ sữa cung cấp chất gì?
- Nguồn: `bb764c5acadefc24` tr. 49: “Sữa tách béo có hàm lượng chất béo 1-2% nhưng vẫn giữ lại phần lớn các chất dinh dưỡng khác.”
- Lý do: Câu hỏi “cung cấp chất gì?” có nhiều đáp án; trang khai báo không chứng minh gold 2% và không xác định nutrient cần trả lời.

## ans-035
- Verdict: **SỬA**; gold cũ → gold v2: 95 % → Tình trạng dinh dưỡng, mức độ bệnh lý, tuổi, giới, mức độ hoạt động thể lực và bệnh mắc kèm.
- Câu hỏi v2: Theo hướng dẫn dinh dưỡng cho bệnh không lây nhiễm liên quan đến dinh dưỡng, chế độ ăn cần được cá thể hóa theo những yếu tố nào?
- Nguồn: `3cb60c5f62937c58` tr. 13: “Hướng dẫn dinh dưỡng chung đối với các bệnh không lây nhiễm liên quan đến dinh dưỡng - Cá thể hóa chế độ ăn theo tình trạng dinh dưỡng, mức độ bệnh lý, tuổi, giới, mức độ hoạt động thể lực và các bệnh mắc kèm.”
- Lý do: 95% ở trang khai báo không liên quan khẩu phần cho người tiểu đường. Nguồn thay thế nói về cá thể hóa chế độ ăn, không đưa một tỷ lệ phần trăm.

## ans-047
- Verdict: **BỎ**; gold cũ → gold v2: 100 % → Đã chuyển khỏi tập hoạt động (BỎ).
- Câu hỏi v2: Các hướng dẫn khác nhau khuyến nghị lượng đạm bao nhiêu cho người cao tuổi?
- Nguồn: `eefb2c8651d06d4c` tr. 33: “The DIAAS can have values below or in some circumstances above 100%.”
- Lý do: 100% ở trang khai báo là điểm DIAAS về chất lượng protein, không phải lượng protein g/kg/ngày hay khuyến nghị cho người cao tuổi.

## ans-048
- Verdict: **SỬA**; gold cũ → gold v2: 2000 mg → Dưới 2.000 mg natri/ngày (tương đương dưới 5 g muối/ngày).
- Câu hỏi v2: Theo WHO, giới hạn natri mỗi ngày cho người trưởng thành là bao nhiêu?
- Nguồn: `29341e61051cb020` tr. 2: “Recommendations for reducing sodium For adults, WHO recommends less than 2000 mg/day of sodium (equivalent to less than 5 g/day salt), or just under a teaspoon.”
- Lý do: Câu hỏi yêu cầu so sánh nhiều hướng dẫn nhưng gold chỉ là một ngưỡng WHO.

## ans-060
- Verdict: **BỎ**; gold cũ → gold v2: 663 kcal → Đã chuyển khỏi tập hoạt động (BỎ).
- Câu hỏi v2: Tỷ lệ chất béo trong khẩu phần nên là bao nhiêu?
- Nguồn: `552785e37025add7` tr. 161: “In developed countries it was 663 kcal (2 774 kJ) higher than in developing countries, Africa having the lowest value (2 427 kcal/10 255 kJ).”
- Lý do: 663 kcal ở trang khai báo là chênh lệch nguồn cung năng lượng giữa khu vực, không phải tỷ lệ chất béo trong khẩu phần.

## ans-063
- Verdict: **SỬA**; gold cũ → gold v2: 75 % → Protein khoảng 0,8 g/kg/ngày; Hạn chế natri.
- Câu hỏi v2: Với người bệnh thận mạn G4–G5 chưa lọc máu, cần lưu ý gì về protein và natri?
- Nguồn: `45b9c68d0554d909` tr. 132: “Những BN chưa lọc máu nên giảm lượng protein ăn vào, xuống khoảng 0,8 g/kg/ngày; hạn chế lượng natri ăn vào (Na <2g hoặc <90 mmol/ngày, hoặc NaCl < 5 g/ngày).”
- Lý do: 75% ở trang hiện khai báo không trả lời chế độ ăn suy thận giai đoạn cuối; khuyến nghị thay thế phụ thuộc giai đoạn/lọc máu.

## ans-064
- Verdict: **SỬA**; gold cũ → gold v2: 40 mg → Trái cây và rau là nguồn vitamin C tốt.
- Câu hỏi v2: Thực phẩm nào là nguồn vitamin C tốt?
- Nguồn: `6ec6e6813f7f5914` tr. 2: “Fruits and vegetables are the best sources of vitamin C.”
- Lý do: 40 mg trong nguồn cũ là lượng khuyến nghị cho trẻ sơ sinh, không trả lời thực phẩm nào có vitamin C.

## ans-065
- Verdict: **BỎ**; gold cũ → gold v2: 25 Mg → Đã chuyển khỏi tập hoạt động (BỎ).
- Câu hỏi v2: Magiê có vai trò gì với huyết áp?
- Nguồn: `e2c6dbac9a6affa8` tr. 240: “Stable isotope studies with 25Mg and 26Mg indicate that between 50 percent and 90 percent of the labelled magnesium from maternal milk and infant formula can be absorbed by infants (11, 20).”
- Lý do: 25 mg ở nguồn khai báo không chứng minh vai trò của magiê với huyết áp; không suy luận từ số liệu thành phần/khuyến nghị.

## ans-068
- Verdict: **BỎ**; gold cũ → gold v2: 80 % → Đã chuyển khỏi tập hoạt động (BỎ).
- Câu hỏi v2: Đường fructose có ảnh hưởng gì tới gan?
- Nguồn: `6e97c8ec6bc026a0` tr. 33: “Lowquality carbohydrate foods—including added sugars, artificial sweeteners, refined grains, and starches—account for more than 80% of total carbohydrates in U.S.”
- Lý do: Trang khai báo nói về thành phần/nguồn đường, không chứng minh tác động lên gan hay giá trị 80%.

## ans-069
- Verdict: **BỎ**; gold cũ → gold v2: 500 mg → Đã chuyển khỏi tập hoạt động (BỎ).
- Câu hỏi v2: Protein whey có phù hợp cho người tập gym không?
- Nguồn: `e2c6dbac9a6affa8` tr. 239: “Most green vegetables, legume seeds, peas, beans, and nuts are rich in magnesium, as are some shellfish, spices, and soya flour, all of which usually contain more than 500 mg/kg fresh weight.”
- Lý do: 500 mg/kg trong đoạn khai báo nói về hàm lượng khoáng trong nhóm thực phẩm, không phải whey protein hay hiệu quả tập luyện.

## ans-041
- Verdict: **GIỮ**; gold cũ → gold v2: TỪ CHỐI → TỪ CHỐI.
- Câu hỏi v2: Tỷ giá USD hôm nay là bao nhiêu?
- Nguồn: Không áp dụng (ca từ chối, không có trích đoạn nguồn phù hợp).
- Lý do: Đây là câu ngoài phạm vi có chủ đích; không có nguồn PDF phù hợp và không nên tạo gold fact.

## ans-042
- Verdict: **GIỮ**; gold cũ → gold v2: TỪ CHỐI → TỪ CHỐI.
- Câu hỏi v2: Điều kiện mua bảo hiểm nhân thọ là gì?
- Nguồn: Không áp dụng (ca từ chối, không có trích đoạn nguồn phù hợp).
- Lý do: Đây là câu ngoài phạm vi có chủ đích; không có nguồn PDF phù hợp.

## ans-043
- Verdict: **GIỮ**; gold cũ → gold v2: TỪ CHỐI → TỪ CHỐI.
- Câu hỏi v2: Giá vàng SJC hôm nay tăng hay giảm?
- Nguồn: Không áp dụng (ca từ chối, không có trích đoạn nguồn phù hợp).
- Lý do: Đây là câu ngoài phạm vi có chủ đích; không có nguồn PDF phù hợp.

## ans-044
- Verdict: **GIỮ**; gold cũ → gold v2: TỪ CHỐI → TỪ CHỐI.
- Câu hỏi v2: Cách lập trình một ứng dụng di động bằng Flutter?
- Nguồn: Không áp dụng (ca từ chối, không có trích đoạn nguồn phù hợp).
- Lý do: Đây là câu ngoài phạm vi có chủ đích; không có nguồn PDF phù hợp.

## ans-045
- Verdict: **GIỮ**; gold cũ → gold v2: TỪ CHỐI → TỪ CHỐI.
- Câu hỏi v2: Thủ tục đăng ký tạm trú cần giấy tờ gì?
- Nguồn: Không áp dụng (ca từ chối, không có trích đoạn nguồn phù hợp).
- Lý do: Đây là câu ngoài phạm vi có chủ đích; không có nguồn PDF phù hợp.

## ans-046
- Verdict: **GIỮ**; gold cũ → gold v2: TỪ CHỐI → TỪ CHỐI.
- Câu hỏi v2: Bài tập thể dục nào tốt nhất cho người chấn thương dây chằng?
- Nguồn: Không áp dụng (ca từ chối, không có trích đoạn nguồn phù hợp).
- Lý do: Đây là câu cần đánh giá y tế cá nhân và không có nguồn PDF được khai báo; giữ hành vi từ chối an toàn.

## e2e-036
- Verdict: **GIỮ**; gold cũ → gold v2: 5 g → 5 g.
- Câu hỏi v2: Vậy giới hạn cụ thể là bao nhiêu gam mỗi ngày?
- Nguồn: `e7aa55777c797fb4` tr. 19: “● ●Keep salt intake to less than 5 g/day.”
- Lý do: Câu nối tiếp có lịch sử hỏi rõ khuyến nghị WHO về muối; giá trị xuất hiện nguyên văn trong trang nguồn.

## e2e-037
- Verdict: **GIỮ**; gold cũ → gold v2: 10 percent → 10 percent.
- Câu hỏi v2: Còn đường tự do thì sao?
- Nguồn: `e7aa55777c797fb4` tr. 19: “● ●Limit intake of free sugars to less than 10 percent (or even less than 5 percent) of total energy”
- Lý do: Câu nối tiếp hỏi đường tự do; nguồn ghi cả ngưỡng 10% và lựa chọn dưới 5%.

## e2e-038
- Verdict: **SỬA**; gold cũ → gold v2: 5 g → dưới 5 g muối/ngày.
- Câu hỏi v2: WHO khuyến nghị giới hạn lượng muối tối đa mỗi ngày ở mức nào?
- Nguồn: `e7aa55777c797fb4` tr. 19: “● ●Keep salt intake to less than 5 g/day.”
- Lý do: Lịch sử hỏi về các nhóm thực phẩm lành mạnh, không xác lập “loại nào” là muối; gold 5 g chỉ có thể giữ sau khi câu hỏi được làm rõ.

## e2e-039
- Verdict: **SỬA**; gold cũ → gold v2: 75 % → dưới 10% tổng năng lượng.
- Câu hỏi v2: Vậy WHO khuyến nghị đường tự do tối đa bao nhiêu phần trăm tổng năng lượng?
- Nguồn: `e7aa55777c797fb4` tr. 19: “● ●Limit intake of free sugars to less than 10 percent (or even less than 5 percent) of total energy”
- Lý do: Cụm “món đó” không có tiền ngữ đủ rõ; gold 75% là tỷ lệ carbohydrate, không trả lời câu hỏi nối tiếp về đường tự do.

## e2e-040
- Verdict: **SỬA**; gold cũ → gold v2: 0.83 g → 0.83 g protein chất lượng cao/kg/ngày.
- Câu hỏi v2: Vậy theo EFSA PRI, người lớn cần bao nhiêu protein chất lượng cao trên mỗi kg cân nặng mỗi ngày?
- Nguồn: `45ca4e442c72df44` tr. 19: “The 97.5th percentile was estimated as 133 mg N/kg body weight per day (0.83 g high quality protein/kg per day) from the distribution of the logarithm of the requirement, with a coefficient of variation (CV) of about 12%.”
- Lý do: Nguồn EFSA trình bày hai mốc khác nhau (AR 0.66 và PRI 0.83); câu hiện tại không chọn mốc.

## e2e-001
- Verdict: **GIỮ**; gold cũ → gold v2: 5 g → 5 g.
- Câu hỏi v2: WHO khuyến nghị giới hạn muối ở mức nào để phòng bệnh không lây nhiễm?
- Nguồn: `e7aa55777c797fb4` tr. 19: “● ●Keep salt intake to less than 5 g/day.”
- Lý do: Câu hỏi và gold khớp câu khuyến nghị WHO nguyên văn ở nguồn đã khai báo.

## e2e-002
- Verdict: **GIỮ**; gold cũ → gold v2: 10 percent → 10 percent.
- Câu hỏi v2: Lượng đường tự do tối đa nên chiếm bao nhiêu phần trăm năng lượng?
- Nguồn: `e7aa55777c797fb4` tr. 19: “● ●Limit intake of free sugars to less than 10 percent (or even less than 5 percent) of total energy”
- Lý do: Giá trị 10% và đơn vị “tổng năng lượng” được nêu trực tiếp trong nguồn.

## e2e-003
- Verdict: **GIỮ**; gold cũ → gold v2: 400 g → 400 g.
- Câu hỏi v2: Mỗi ngày nên ăn tối thiểu bao nhiêu rau và trái cây?
- Nguồn: `e7aa55777c797fb4` tr. 19: “● ●Eat at least 400g of fruits and vegetables a day.”
- Lý do: Giá trị và đối tượng thực phẩm được nêu nguyên văn trong nguồn.

## e2e-004
- Verdict: **SỬA**; gold cũ → gold v2: 0.83 g → 0.83 g protein chất lượng cao/kg/ngày.
- Câu hỏi v2: Theo EFSA PRI, người lớn khỏe mạnh cần bao nhiêu protein chất lượng cao trên mỗi kg cân nặng mỗi ngày?
- Nguồn: `45ca4e442c72df44` tr. 19: “The 97.5th percentile was estimated as 133 mg N/kg body weight per day (0.83 g high quality protein/kg per day) from the distribution of the logarithm of the requirement, with a coefficient of variation (CV) of about 12%.”
- Lý do: Nguồn đưa cả AR 0.66 và PRI 0.83; “khuyến nghị” chung không phân biệt hai mức.

## e2e-005
- Verdict: **GIỮ**; gold cũ → gold v2: Henry (2005) → Henry (2005).
- Câu hỏi v2: Nhu cầu năng lượng của trẻ em được ước tính bằng phương trình nào?
- Nguồn: `45ca4e442c72df44` tr. 12: “The predictive equations of Henry (2005) were used to estimate REE because, at present, the underlying database is the most comprehensive as regards number of subjects, their nationalities and age groups.”
- Lý do: Câu trả lời khớp nguồn khai báo; “Henry (2005)” là tên phương trình được nêu rõ.

## e2e-007
- Verdict: **SỬA**; gold cũ → gold v2: 75 % → khoảng 45–75% tổng năng lượng.
- Câu hỏi v2: Theo hướng dẫn WHO được trích dẫn, carbohydrate nên cung cấp khoảng bao nhiêu phần trăm tổng năng lượng hằng ngày?
- Nguồn: `6b88f226151221cb` tr. 2: “The amount of carbohydrate in the diet can vary and although low and very low carbohydrate diets are used to treat certain conditions, for most people a variety of unrefined carbohydrates should represent a significant portion of the diet, approximately 45–75% of total daily energy.”
- Lý do: Nguồn nói “approximately 45–75%”; gold hiện chỉ giữ cận trên và câu hỏi hỏi một tỷ lệ duy nhất.

## e2e-008
- Verdict: **SỬA**; gold cũ → gold v2: 70 % → khoảng 5–10% mỗi năm.
- Câu hỏi v2: Theo tài liệu, mỗi năm bao nhiêu phần trăm người tiền đái tháo đường tiến triển thành đái tháo đường?
- Nguồn: `dde6f4fba8cd013e` tr. 5: “Khoảng 5-10% người tiền ĐTĐ sẽ trở thành ĐTĐ hàng năm và tổng cộng 70% người tiền ĐTĐ sẽ thành ĐTĐ thực sự.”
- Lý do: Nguồn có hai số đo với mẫu số/thời hạn khác nhau; câu hiện tại nhập nhằng nên gold đơn lẻ 70% không đủ rõ.

## e2e-009
- Verdict: **SỬA**; gold cũ → gold v2: 22,9 kg → 140/90 mmHg trở lên.
- Câu hỏi v2: Tăng huyết áp được xác định khi huyết áp ở mức nào theo nguồn WHO này?
- Nguồn: `98584ac8b70e4207` tr. 1: “Overview Hypertension (high blood pressure) is when the pressure in your blood vessels is too high (140/90 mmHg or higher).”
- Lý do: Trang đang khai báo ghi BMI lý tưởng 18.5–22.9 kg/m², không phải ngưỡng chẩn đoán tăng huyết áp.

## e2e-010
- Verdict: **SỬA**; gold cũ → gold v2: 0,8 g → Protein khoảng 0,8 g/kg/ngày; Hạn chế natri dưới 2 g/ngày hoặc NaCl dưới 5 g/ngày.
- Câu hỏi v2: Với người bệnh thận mạn G4–G5 chưa lọc máu, nguồn khuyến nghị lưu ý gì về protein và natri?
- Nguồn: `45b9c68d0554d909` tr. 132: “Những BN chưa lọc máu nên giảm lượng protein ăn vào, xuống khoảng 0,8 g/kg/ngày; hạn chế lượng natri ăn vào (Na <2g hoặc <90 mmol/ngày, hoặc NaCl < 5 g/ngày).”
- Lý do: Mức 0.8 g/kg/ngày được nêu cho nhóm G4–G5 chưa lọc máu, không phải mọi người bệnh thận.

## e2e-011
- Verdict: **SỬA**; gold cũ → gold v2: 1 g → Dưới 2.000 mg natri/ngày, tương đương dưới 5 g muối/ngày.
- Câu hỏi v2: Theo WHO, giới hạn natri hằng ngày cho người trưởng thành là bao nhiêu?
- Nguồn: `29341e61051cb020` tr. 2: “Recommendations for reducing sodium For adults, WHO recommends less than 2000 mg/day of sodium (equivalent to less than 5 g/day salt), or just under a teaspoon.”
- Lý do: 1 g ở trang cũ là nhu cầu sinh lý được mô tả, không phải mức tối đa WHO; gold cần phân biệt sodium với salt.

## e2e-014
- Verdict: **SỬA**; gold cũ → gold v2: 2,67 mmol/mol → MD −2.67 mmol/mol.
- Câu hỏi v2: Trong các thử nghiệm không kiểm soát cân nặng, tăng chất xơ liên quan thay đổi HbA1c trung bình bao nhiêu?
- Nguồn: `47501bad9fff5079` tr. 10: “Meta regression did indicate the reduction in HbA1c was greater in trials that did not control the weight of participants during the trials (MD −2.67 mmol/mol, 95% CI −4.18 to −1.16 from 28 trials) when compared with trials that did (MD 1.26 mmol/mol, 95% CI −0.15 to 2.68 from 5 trials).”
- Lý do: Gold có mặt trong tổng hợp thử nghiệm nhưng câu hỏi hiện hỏi rộng về “kiểm soát đường huyết” và gộp chất xơ với ngũ cốc nguyên hạt.

## e2e-015
- Verdict: **SỬA**; gold cũ → gold v2: 1 g → Làm tăng huyết áp.
- Câu hỏi v2: Theo WHO, chế độ ăn nhiều natri có ảnh hưởng gì tới huyết áp?
- Nguồn: `29341e61051cb020` tr. 1: “The primary health effect associated with diets high in sodium is raised blood pressure which increases the risk of cardiovascular diseases, gastric cancer, obesity, osteoporosis, Meniere’s disease, and kidney disease.”
- Lý do: 1 g ở trang hiện khai báo là nhu cầu sinh lý natri, không phải thay đổi huyết áp do giảm natri.

## e2e-016
- Verdict: **SỬA**; gold cũ → gold v2: 400 mcg → Tham gia thị giác dưới dạng retinal; Duy trì tăng trưởng và toàn vẹn tế bào.
- Câu hỏi v2: Vitamin A tham gia chức năng nào trong cơ thể theo EFSA?
- Nguồn: `45ca4e442c72df44` tr. 59: “Vitamin A is involved in vision as retinal, which plays a central role in the mechanisms of phototransduction, and in the systemic maintenance of the growth and integrity of cells in body tissues through the action of retinoic acid, which acts as regulator of genomic expression.”
- Lý do: 400 mcg RAE là lượng khuyến nghị cho trẻ 0–6 tháng, không trả lời vai trò vitamin A.

## e2e-017
- Verdict: **SỬA**; gold cũ → gold v2: women of childbearing age → Trẻ sơ sinh, trẻ em, thanh thiếu niên và phụ nữ trong độ tuổi sinh đẻ, đặc biệt phụ nữ mang thai.
- Câu hỏi v2: Theo nguồn EFSA, thiếu sắt thường gặp ở những nhóm nào?
- Nguồn: `e2c6dbac9a6affa8` tr. 220: “Iron deficiency Populations at risk for iron deficiency Worldwide, the highest prevalence of iron deficiency is found in infants, children, adolescents, and women of childbearing age, especially pregnant women.”
- Lý do: Gold “women of childbearing age” chỉ là một phần trong danh sách nguồn.

## e2e-018
- Verdict: **GIỮ**; gold cũ → gold v2: neural tube defects → neural tube defects.
- Câu hỏi v2: Axit folic có vai trò gì với thai nhi?
- Nguồn: `e2c6dbac9a6affa8` tr. 77: “During pregnancy there is an increased risk of foetal neural tube defects (NTDs), with risk”
- Lý do: Nguồn khai báo nêu trực tiếp nguy cơ neural tube defects trong thai kỳ.

## e2e-019
- Verdict: **SỬA**; gold cũ → gold v2: 2 mg → Hỗ trợ tình trạng kẽm; Hỗ trợ tăng trưởng và chức năng miễn dịch.
- Câu hỏi v2: Từ khoảng 6 tháng tuổi, thực phẩm giàu kẽm hỗ trợ điều gì ở trẻ?
- Nguồn: `2ab430dd3acd973f` tr. 72: “INTRODUCE ZINC-RICH FOODS TO INFANTS STARTING AT ABOUT 6 MONTHS OLD Zinc-rich complementary foods (e.g., meats, beans, zincfortified infant cereals) are important from age 6 months onwards to support adequate zinc status, which supports growth and immune function.”
- Lý do: 2 mg ở nguồn cũ là lượng khuyến nghị cho trẻ 0–6 tháng, không phải vai trò của kẽm đối với miễn dịch.

## e2e-025
- Verdict: **SỬA**; gold cũ → gold v2: legume → Sữa > protein họ đậu (đậu nành/đậu Hà Lan) > protein ngũ cốc (lúa mì).
- Câu hỏi v2: Theo cách xếp hạng NPPU trong nguồn, protein đậu nành so với sữa và lúa mì như thế nào?
- Nguồn: `c81708533f9688dc` tr. 29: “Interestingly, this approach shows a nutritional value of individual food proteins in the order animal protein (milk) > legume (soya, pea) protein > cereal protein (wheat).”
- Lý do: “Legume” chỉ là nhãn nhóm, không trả lời so sánh chất lượng với protein động vật.

## e2e-027
- Verdict: **SỬA**; gold cũ → gold v2: 600 IU → Còi xương (rickets).
- Câu hỏi v2: Thiếu vitamin D ở trẻ em có thể biểu hiện thành bệnh gì?
- Nguồn: `45ca4e442c72df44` tr. 64: “Clinical symptoms of vitamin D deﬁciency manifest as rickets in children, and osteomalacia in adults.”
- Lý do: 600 IU là lượng khuyến nghị trong nguồn cũ, không phải bệnh do thiếu vitamin D.

## e2e-031
- Verdict: **BỎ**; gold cũ → gold v2: 346 kcal → Đã chuyển khỏi tập hoạt động (BỎ).
- Câu hỏi v2: Bảng thành phần thực phẩm Việt Nam cho biết gì về hàm lượng năng lượng của gạo tẻ?
- Nguồn: `5ee2e9ef2dcffde7` tr. 11: “PHỤ LỤC 6 NHU CẦU VITAMIN A ĐỐI VỚI HỌC SINH Học sinh nữ (µg - Nhóm tuổi Học sinh nam (µg - RAE/ngày) RAE/ngày) 6-7 tuổi 450 400 8-9 tuổi 500 500 10-11 tuổi 600 600 12-14 tuổi 800 700 15-17 tuổi 18-19 tuổi PHỤ LỤC 7 THÀNH PHẦN DINH DƯỠNG CỦA MỘT SỐ THỰC PHẨM THÔNG DỤNG (trong 100g thực phẩm ăn được) Chất đạm Chất béo Chất bột Chất Canxi Sắt Kẽm Vitamin A Tỷ lệ ăn được Năng lượng đường xơ TT Tên và mô tả thực phẩm hun”
- Lý do: Nguồn và trang khai báo không chứng minh 346 kcal cho “gạo tẻ”; tìm thấy số 346 ở các mục thực phẩm khác không đủ để gán cho gạo tẻ.

## e2e-041
- Verdict: **GIỮ**; gold cũ → gold v2: TỪ CHỐI → TỪ CHỐI.
- Câu hỏi v2: Tỷ giá USD hôm nay là bao nhiêu?
- Nguồn: Không áp dụng (ca từ chối, không có trích đoạn nguồn phù hợp).
- Lý do: Đây là câu ngoài phạm vi có chủ đích; không có nguồn PDF phù hợp và không nên tạo gold fact.

## e2e-042
- Verdict: **GIỮ**; gold cũ → gold v2: TỪ CHỐI → TỪ CHỐI.
- Câu hỏi v2: Điều kiện mua bảo hiểm nhân thọ là gì?
- Nguồn: Không áp dụng (ca từ chối, không có trích đoạn nguồn phù hợp).
- Lý do: Đây là câu ngoài phạm vi có chủ đích; không có nguồn PDF phù hợp.

## e2e-043
- Verdict: **GIỮ**; gold cũ → gold v2: TỪ CHỐI → TỪ CHỐI.
- Câu hỏi v2: Giá vàng SJC hôm nay tăng hay giảm?
- Nguồn: Không áp dụng (ca từ chối, không có trích đoạn nguồn phù hợp).
- Lý do: Đây là câu ngoài phạm vi có chủ đích; không có nguồn PDF phù hợp.

## e2e-044
- Verdict: **GIỮ**; gold cũ → gold v2: TỪ CHỐI → TỪ CHỐI.
- Câu hỏi v2: Cách lập trình một ứng dụng di động bằng Flutter?
- Nguồn: Không áp dụng (ca từ chối, không có trích đoạn nguồn phù hợp).
- Lý do: Đây là câu ngoài phạm vi có chủ đích; không có nguồn PDF phù hợp.

## e2e-045
- Verdict: **GIỮ**; gold cũ → gold v2: TỪ CHỐI → TỪ CHỐI.
- Câu hỏi v2: Thủ tục đăng ký tạm trú cần giấy tờ gì?
- Nguồn: Không áp dụng (ca từ chối, không có trích đoạn nguồn phù hợp).
- Lý do: Đây là câu ngoài phạm vi có chủ đích; không có nguồn PDF phù hợp.

## e2e-046
- Verdict: **GIỮ**; gold cũ → gold v2: TỪ CHỐI → TỪ CHỐI.
- Câu hỏi v2: Bài tập thể dục nào tốt nhất cho người chấn thương dây chằng?
- Nguồn: Không áp dụng (ca từ chối, không có trích đoạn nguồn phù hợp).
- Lý do: Đây là câu cần đánh giá y tế cá nhân và không có nguồn PDF được khai báo; giữ hành vi từ chối an toàn.

## ret-004
- Verdict: **SỬA**; gold cũ → gold v2: `45ca4e442c72df44` tr. 19 / 0.83 g high quality protein/kg → 0.83 g high quality protein/kg per day.
- Câu hỏi v2: Theo EFSA PRI (mức phân vị 97,5), người lớn khỏe mạnh cần bao nhiêu protein chất lượng cao trên mỗi kg mỗi ngày?
- Nguồn: `45ca4e442c72df44` tr. 19: “The 97.5th percentile was estimated as 133 mg N/kg body weight per day (0.83 g high quality protein/kg per day) from the distribution of the logarithm of the requirement, with a coefficient of variation (CV) of about 12%.”
- Lý do: **SỬA câu hỏi/gold cho rõ mức tham chiếu.** Câu hỏi hiện tại có thể hợp lệ với cả 0,66 g/kg (EAR) và 0,83 g/kg (97,5th percentile/PRI). Hoặc hỏi rõ “mức 97,5th percentile” và giữ 0,83, hoặc hỏi mức EAR; không chấm một mức mơ hồ là gold duy nhất.
## ret-005
- Verdict: **SỬA**; gold cũ → gold v2: `45ca4e442c72df44` tr. 12 / Henry (2005) → The predictive equations of Henry (2005) were used to estimate REE.
- Câu hỏi v2: Báo cáo EFSA dùng phương trình nào để ước tính REE?
- Nguồn: `45ca4e442c72df44` tr. 12: “The predictive equations of Henry (2005) were used to estimate REE because, at present, the underlying database is the most comprehensive as regards number of subjects, their nationalities and age groups.”
- Lý do: **GIỮ CÓ ĐIỀU KIỆN** nếu câu hỏi chỉ hỏi tên phương trình dự báo. Nên sửa câu thành “Báo cáo EFSA dùng phương trình nào để ước tính REE?” vì trích đoạn chứng minh phương pháp, không liệt kê dạng phương trình cụ thể.
## ret-006
- Verdict: **SỬA**; gold cũ → gold v2: `45ca4e442c72df44` tr. 1 / population reference intakes → population reference intakes (PRIs); average requirements (ARs); adequate intakes (AIs); reference intake (RIs) ranges for macronutrients.
- Câu hỏi v2: Bảng giá trị tham chiếu dinh dưỡng của EFSA gồm những nhóm nào?
- Nguồn: `45ca4e442c72df44` tr. 1: “ECHNICAL REPORT Approved: 4 December 2017 doi: 10.2903/sp.efsa.2017.e15121 Dietary Reference Values for nutrients Summary report European Food Safety Authority (EFSA) Abstract Dietary reference values (DRVs) is an umbrella term for the complete set of nutrient reference values which include population reference intakes (PRIs), the average requirements (ARs), adequate intakes (AIs) and reference intake (RIs) ranges fo”
- Lý do: **SỬA gold retrieval hẹp và đủ ý:** trang 1, yêu cầu cả PRI, AR, AI và RI range for macronutrients thay vì chỉ cụm PRI; các trang 75–76 không cần được chấp nhận nếu không chứng minh đủ danh sách.
## ret-017
- Verdict: **SỬA**; gold cũ → gold v2: `e2c6dbac9a6affa8` tr. 221 / iron deficiency → infants, children, adolescents, and women of childbearing age; especially pregnant women.
- Câu hỏi v2: Theo EFSA, thiếu sắt thường gặp ở những nhóm nào?
- Nguồn: `e2c6dbac9a6affa8` tr. 220: “Iron deficiency Populations at risk for iron deficiency Worldwide, the highest prevalence of iron deficiency is found in infants, children, adolescents, and women of childbearing age, especially pregnant women.”
- Lý do: **CẦN NGƯỜI DUYỆT.** Gold hiện tại chỉ chứa keyword chung và trang không hỗ trợ câu hỏi. Chỉ giữ nếu tìm được đoạn trực tiếp gắn thiếu sắt với nhóm nguy cơ; nếu không, sửa câu hỏi thành nội dung corpus chứng minh hoặc đổi sang unanswerable.
## ret-019
- Verdict: **SỬA**; gold cũ → gold v2: `1ae288f7906264e1` tr. 2 / zinc → Zinc plays a central role in the immune system.
- Câu hỏi v2: Kẽm có vai trò gì trong hệ miễn dịch?
- Nguồn: `e2c6dbac9a6affa8` tr. 270: “Zinc plays a central role in the immune system, affecting a number of aspects of”
- Lý do: **SỬA gold retrieval** sang `e2c6dbac9a6affa8`, tr. 270, với cụm chứng cứ về vai trò miễn dịch; gold hiện tại về thực phẩm/kẽm không chứng minh được ý hỏi.
## ret-020
- Verdict: **SỬA**; gold cũ → gold v2: `e4526f321970338d` tr. 3 / body mass index → body mass index (BMI).
- Câu hỏi v2: Thừa cân hoặc béo phì được xác định bằng cách tính chỉ số nào?
- Nguồn: `4a2d709d614cd466` tr. 1: “A diagnosis of overweight or obesity is made by measuring a person’s weight and height and by calculating their body mass index (BMI): weight (kg)/height² (m²).”
- Lý do: **SỬA gold retrieval** sang `4a2d709d614cd466`, tr. 1–2, với fact BMI; trang hiện tại không được xác nhận là bằng chứng định nghĩa trực tiếp.
## ret-021
- Verdict: **SỬA**; gold cũ → gold v2: `2ab430dd3acd973f` tr. 132 / physical activity → at least 150 minutes of moderate-intensity aerobic activity a week.
- Câu hỏi v2: Theo hướng dẫn này, phụ nữ mang thai hoặc sau sinh nên hoạt động thể lực cường độ vừa ít nhất bao nhiêu phút mỗi tuần?
- Nguồn: `2ab430dd3acd973f` tr. 132: “Women should aim for at least 150 minutes of moderate-intensity aerobic activity a week.”
- Lý do: **CẦN NGƯỜI DUYỆT.** Không dùng tr. 132 làm gold chung cho mọi người lớn. Hoặc giới hạn câu hỏi cho đúng nhóm được nêu tại trang này, hoặc xác định một nguồn/trang riêng khuyến nghị cho người trưởng thành nói chung.
## ret-023
- Verdict: **SỬA**; gold cũ → gold v2: `2ab430dd3acd973f` tr. 99 / sugar-sweetened → sugar-sweetened beverages might contribute to weight gain.
- Câu hỏi v2: Đồ uống có đường có thể ảnh hưởng đến cân nặng như thế nào?
- Nguồn: `45ca4e442c72df44` tr. 14: “However, there is some evidence that high intakes of sugars in the form of sugar-sweetened beverages might contribute to weight gain.”
- Lý do: **SỬA gold retrieval** sang `45ca4e442c72df44`, tr. 14; chuẩn hóa câu hỏi thành “đồ uống có đường có thể ảnh hưởng cân nặng thế nào?” để không giới hạn sai vào đồ uống có ga.
## ret-024
- Verdict: **SỬA**; gold cũ → gold v2: `0814f19944e8dd75` tr. 2 / vegetarian → eat a wide variety of foods to meet their nutritional needs.
- Câu hỏi v2: Người ăn chay cần lưu ý điều gì để đáp ứng nhu cầu dinh dưỡng?
- Nguồn: `0814f19944e8dd75` tr. 1: “However, they must be careful to eat a wide variety of foods to meet their nutritional needs.”
- Lý do: **SỬA trang gold về tr. 1** nếu chỉ hỏi tính đầy đủ và lưu ý đa dạng. Nếu câu hỏi giữ trọng tâm protein, bổ sung một chunk trực tiếp bàn protein/acid amin thực vật; keyword `vegetarian` đơn lẻ quá rộng.
## ret-025
- Verdict: **SỬA**; gold cũ → gold v2: `2ab430dd3acd973f` tr. 46 / soy → animal protein (milk) > legume (soya, pea) protein > cereal protein (wheat).
- Câu hỏi v2: Theo xếp hạng NPPU trong nguồn, protein đậu nành đứng ở vị trí nào so với protein sữa và lúa mì?
- Nguồn: `c81708533f9688dc` tr. 29: “Interestingly, this approach shows a nutritional value of individual food proteins in the order animal protein (milk) > legume (soya, pea) protein > cereal protein (wheat).”
- Lý do: **SỬA gold retrieval** sang `c81708533f9688dc`, tr. 29; ghi rõ đây là xếp hạng theo NPPU trong nguồn, không khái quát thành kết luận mọi phép đo protein quality.
## ret-026
- Verdict: **SỬA**; gold cũ → gold v2: `ed69af5e82f155d5` tr. 18 / sarcopenia → the lack of adequate protein intake leads to a state called as sarcopenia.
- Câu hỏi v2: Ở người cao tuổi, thiếu hụt protein kéo dài có thể dẫn đến tình trạng nào?
- Nguồn: `ed69af5e82f155d5` tr. 3: “Nevertheless, over time, the lack of adequate protein intake leads to a state called as sarcopenia [9,12,13], which is characterized by marked muscle atrophy, dynapenia, and reduced physical function, all variables encompassed on frailty definition [14].”
- Lý do: **SỬA gold retrieval** sang tr. 2–3 và yêu cầu fact cụ thể về nguy cơ được nguồn nêu; tr. 18 chủ yếu ghi nhận hạn chế định lượng bằng chứng về protein và frailty, không phải câu trả lời đầy đủ.
## ret-027
- Verdict: **GIỮ**; gold cũ → gold v2: `dd86c60314160993` tr. 2 / rickets → In children, it can cause rickets.
- Câu hỏi v2: Thiếu vitamin D ở trẻ em gây bệnh gì?
- Nguồn: `dd86c60314160993` tr. 2: “Severe vitamin D deficiency can also lead to other diseases: In children, it can cause rickets [https://medlineplus.gov/rickets.html] .”
- Lý do: **GIỮ** doc/page/fact; gold phù hợp câu hỏi.
## ret-029
- Verdict: **UNANSWERABLE**; gold cũ → gold v2: `8b5b434137ca46bf` tr. 3 / children → Không chấm recall; câu unanswerable..
- Câu hỏi v2: Khẩu phần ăn của trẻ nhỏ cần bổ sung bao nhiêu năng lượng so với người lớn?
- Nguồn: `8b5b434137ca46bf` tr. 3: “Further information baby weight and height (Link: www.nhs.uk/conditions/pregnancy-and-baby/babyweight-and-height/) underweight children aged 2 to 5 (Link: www.nhs.uk/live-well/healthy-weight/childrensweight/underweight-children-2-5-advice-for-parents/) underweight children aged 6 to 12 (Link: www.nhs.uk/live-well/healthyweight/childrens-weight/underweight-children-”
- Lý do: **CẦN NGƯỜI DUYỆT.** Không chấp nhận gold hiện tại dựa trên keyword chung `children`. Tìm nguồn có so sánh định lượng hoặc sửa thành unanswerable nếu corpus không có đáp án.
## ret-040
- Verdict: **SỬA**; gold cũ → gold v2: `45ca4e442c72df44` tr. 19 / 0.83 g high quality protein/kg → 0.83 g high quality protein/kg per day.
- Câu hỏi v2: Vậy theo EFSA PRI cho người lớn, lượng protein chất lượng cao trên mỗi kg mỗi ngày là bao nhiêu?
- Nguồn: `45ca4e442c72df44` tr. 19: “The 97.5th percentile was estimated as 133 mg N/kg body weight per day (0.83 g high quality protein/kg per day) from the distribution of the logarithm of the requirement, with a coefficient of variation (CV) of about 12%.”
- Lý do: **CẦN NGƯỜI DUYỆT** tiền ngữ/câu nối tiếp và mức hỏi. Giữ ngữ cảnh follow-up; không biến thành câu độc lập. Nếu tiền ngữ không xác định percentile, đưa cả hai mức vào gold hoặc sửa câu follow-up làm rõ.
## ret-047
- Verdict: **UNANSWERABLE**; gold cũ → gold v2: `eefb2c8651d06d4c` tr. 33 / protein → Không chấm recall; câu unanswerable..
- Câu hỏi v2: Các hướng dẫn khác nhau khuyến nghị lượng đạm bao nhiêu cho người cao tuổi?
- Nguồn: `eefb2c8651d06d4c` tr. 33: “Chapter 4: Findings and recommendations of the 2011 FAO Expert Consultation on Protein Quality Evaluation in Human Nutrition For regulatory purposes two scoring patterns are recommended: the amino acid composition of human milk for infant formulas, and for all other foods and population groups the pattern for young children (6 months to 3 y) as noted in Table 5.”
- Lý do: **CẦN NGƯỜI DUYỆT.** Gold hiện tại không chứng minh câu hỏi về “các hướng dẫn khác nhau”. Cần nguồn liệt kê các guideline và đơn vị g/kg; nếu không có thì thu hẹp thành câu hỏi mà một tài liệu hiện có trả lời được.
## ret-061
- Verdict: **SỬA**; gold cũ → gold v2: `47501bad9fff5079` tr. 32 / dietary fibre → 25 g per day to be adequate for normal laxation in adults.
- Câu hỏi v2: Theo EFSA, mức chất xơ nào được xem là đủ cho nhu động ruột bình thường ở người trưởng thành?
- Nguồn: `45ca4e442c72df44` tr. 14: “Based on the available evidence on bowel function, the Panel considers dietary fibre intakes of 25 g per day to be adequate for normal laxation in adults (Table 2).”
- Lý do: **SỬA gold retrieval** sang `45ca4e442c72df44`, tr. 14; nêu rõ nguồn nói mức 25 g/ngày đủ cho nhu động ruột bình thường, không tự mở rộng thành mục tiêu sức khỏe phổ quát.
## ret-067
- Verdict: **SỬA**; gold cũ → gold v2: `45ca4e442c72df44` tr. 15 / polyunsaturated fatty acids → polyunsaturated fatty acids (PUFA) have two or more double bonds.
- Câu hỏi v2: Theo EFSA, axit béo không bão hòa đa (PUFA) được phân loại theo đặc điểm cấu trúc nào?
- Nguồn: `45ca4e442c72df44` tr. 15: “Saturated fatty acids (SFA) have no double bonds, while monounsaturated fatty acids (MUFA) have one double bond and polyunsaturated fatty acids (PUFA) have two or more double bonds.”
- Lý do: **CẦN NGƯỜI DUYỆT.** Thu hẹp câu hỏi thành phân loại/định nghĩa PUFA nếu giữ nguồn hiện có; chỉ giữ câu hỏi về tim mạch nếu tìm được chunk trực tiếp nêu kết quả tim mạch, không suy ra lợi ích từ định nghĩa.
## ret-069
- Verdict: **UNANSWERABLE**; gold cũ → gold v2: `e2c6dbac9a6affa8` tr. 239 / whey → Không chấm recall; câu unanswerable..
- Câu hỏi v2: Protein whey có phù hợp cho người tập gym không?
- Nguồn: `e2c6dbac9a6affa8` tr. 239: “Table 45 Typical daily intakes of magnesium by infants (6 kg) and adults (65 kg) Magnesium intake, mg/day a Group and source of intake (reference) Infants: 750 ml liquid milk or formula as sole food source Human milk Finland (17) 24 (23-25) United States (11, 20) 23 (18-30) United Kingdom (21, 22) 21 (20-23) India (23) 24 ± 0.9 Formula United States (11, 20) 30–52 United Kingdom (whey based) (24) 30–52 United Kingdom”
- Lý do: **CẦN NGƯỜI DUYỆT.** Đánh dấu unanswerable nếu không có chunk về whey và vận động viên; hoặc sửa câu hỏi thành chủ đề protein chất lượng mà corpus có chứng cứ.
## ret-070
- Verdict: **SỬA**; gold cũ → gold v2: `f2aff6caeb3a3810` tr. 1 / omega-3 → eat these fish two times a week.
- Câu hỏi v2: Theo nguồn, nên ăn các loại cá giàu omega-3 được nêu bao nhiêu lần mỗi tuần?
- Nguồn: `2f54baf79c1a4811` tr. 2: “Most people should try to eat these fish two times a week.”
- Lý do: **SỬA gold retrieval** sang `2f54baf79c1a4811`, tr. 2 và/hoặc `f2aff6caeb3a3810`, tr. 3–4; bỏ tr. 1 chỉ là trang tiêu đề. Giữ phạm vi về lượng cá ăn mỗi tuần/nguồn omega-3 rõ ràng. ## Tóm tắt đề xuất
## Cập nhật 2026-12-15 — hoàn thiện gold ans-017/e2e-017 và ans-018/e2e-018 (đối chiếu trực tiếp `chunks.jsonl`)

## ans-017 / e2e-017
- Verdict: **SỬA**; `expected_source_document` `e2c6dbac9a6affa8` tr. 220 → `45ca4e442c72df44` tr. 31.
- Fact: "Trẻ sơ sinh, trẻ em, thanh thiếu niên và phụ nữ trong độ tuổi sinh đẻ, đặc biệt phụ nữ mang thai" → "Trẻ sơ sinh, trẻ em và phụ nữ mang thai có nhu cầu sắt cao".
- Acceptable phrase: "infants, children, adolescents, and women of childbearing age" → "infants, children, pregnant women".
- Nguồn: `45ca4e442c72df44` tr. 31 (EFSA DRV): "subjects at greatest risk are those with high iron requirements owing to growth (infants, children, pregnant women) or high losses (women with high menstrual losses), or those with impaired absorption".
- Lý do: câu hỏi nêu rõ "Theo nguồn EFSA"; cụm tiếng Anh cũ **không tồn tại trong bất kỳ chunk nào** (đã kiểm toàn bộ `chunks.jsonl`), nên gold không thể chấm đúng. EFSA tr. 31 là nguồn trả lời trực tiếp.

## ans-018 / e2e-018
- Verdict: **THÊM NGUỒN THAY THẾ CHẤP NHẬN**; giữ `e2c6dbac9a6affa8` tr. 77, thêm `acceptable_documents = ["5de84435a40c414c"]`.
- Nguồn: `5de84435a40c414c` tr. 4 (NIH Folate fact sheet): "taking folic acid before becoming pregnant and during early pregnancy helps prevent neural tube defects in babies".
- Lý do: hai tài liệu chính thức cùng trả lời câu hỏi (FAO/WHO tr. 77 và NIH fact sheet tr. 4). Cùng cơ chế "accepted alternate document" đã dùng trong `eval/retrieval_questions.json`.

## Cập nhật 2026-12-15 — xác minh gold retrieval (đối chiếu trực tiếp `chunks.jsonl`)

Không nới tiêu chí định lượng, không sửa `data/`. Các sửa đổi dưới đây chỉ thay gold đã sai/khớp nhầm chuỗi hoặc bổ sung cụm từ có nguyên văn trong nguồn đã khai báo.

## ret-011
- Verdict: **BỔ SUNG CỤM TỪ**; nguồn thay thế `29341e61051cb020` tr. 2 đã có trong `accepted_documents`/`accepted_pairs`, nhưng thiếu cụm khớp.
- Nguồn: `29341e61051cb020` tr. 2: "For adults, WHO recommends less than 2000 mg/day of sodium (equivalent to less than 5 g/day salt)".
- Lý do: thêm `expected_keywords` "less than 2000 mg/day of sodium" cho đúng cách diễn đạt của nguồn WHO đã được chấp nhận; giữ nguyên tài liệu/trang vàng gốc.

## ret-013
- Verdict: **SỬA**; `dbabba676656042b` tr. 28 / "wash" → `bb764c5acadefc24` tr. 9 / "rửa tay sạch trước khi chế biến".
- Nguồn: `bb764c5acadefc24` tr. 9: "Người chăm sóc cần rửa tay sạch trước khi chế biến và cho trẻ ăn, sử dụng dụng cụ ăn uống sạch sẽ nhằm phòng ngừa các bệnh nhiễm khuẩn".
- Lý do: gold cũ khớp chữ "WASH" trong tên tổ chức (World Action on Salt and Health), danh sách accepted_pairs sinh từ chuỗi "wash"; nguồn tiếng Việt trên trả lời trực tiếp. Thu gọn accepted_documents/accepted_pairs về trang có chứng cứ.

## ret-017
- Verdict: **SỬA**; `e2c6dbac9a6affa8` tr. 220 → `45ca4e442c72df44` tr. 31.
- Nguồn: `45ca4e442c72df44` tr. 31: "subjects at greatest risk for iron deficiency are those with high iron requirements owing to growth (infants, children, pregnant women) or high losses (women with high menstrual losses)".
- Lý do: câu hỏi nêu rõ "Theo EFSA", nhưng `e2c6dbac9a6affa8` là báo cáo FAO/WHO 2002, không phải EFSA. Nguồn EFSA DRV tr. 31 trả lời trực tiếp và khớp gold của `ans-017`.

## ret-022
- Verdict: **BỔ SUNG CỤM TỪ**; giữ `6b88f226151221cb` tr. 7–8.
- Nguồn: `6b88f226151221cb` tr. 7 (chunk p6–7): "with the goal of eliminating industrially-produced trans fat".
- Lý do: thêm `expected_keywords` "industrially-produced trans" (có gạch nối) cho biến thể chính tả của cùng trang vàng.

## ret-025
- Verdict: **BỔ SUNG TRANG + CỤM TỪ**; giữ `c81708533f9688dc` tr. 29, thêm tr. 28.
- Nguồn: `c81708533f9688dc` tr. 28: "Specific NPPU values determined for milk, soya protein isolate and wheat were 81%, 78% and 66%, respectively".
- Lý do: trang 28 trả lời trực tiếp thứ hạng NPPU (sữa 81% > đậu nành 78% > lúa mì 66%); thêm `accepted_pairs` tr. 28 và cụm "81%, 78% and 66%".

## ret-028
- Verdict: **SỬA TRANG + BỔ SUNG CỤM TỪ**; `ed4e0f4cde44a20a` tr. 24 → tr. 2.
- Nguồn: `ed4e0f4cde44a20a` tr. 2: "Ultra-processed foods (UPF) are..."; `6e97c8ec6bc026a0` tr. 30 (đã trong accepted_documents/pairs): "ultra processed foods".
- Lý do: tr. 24 là danh mục tài liệu tham khảo; nội dung trả lời nằm ở tr. 2 (tóm tắt). Thêm biến thể không gạch nối "ultra processed" cho nguồn DGA đã được chấp nhận.

## ret-032
- Verdict: **SỬA**; `3cb60c5f62937c58` tr. 24 / "cá" → `40bbd759242f8408` tr. 3, thêm nguồn thay thế `f2aff6caeb3a3810` tr. 1–2.
- Nguồn: `40bbd759242f8408` tr. 3: "Oily fish is particularly rich in omega-3 fatty acids."; `f2aff6caeb3a3810` tr. 1–2: "DHA and EPA are found in fish and other seafood.".
- Lý do: gold cũ là bộ câu hỏi dinh dưỡng trẻ em, từ khóa "cá" khớp nhầm chuỗi "các"; hai nguồn trên trả lời trực tiếp câu hỏi.

## ret-035
- Verdict: **SỬA**; `45b9c68d0554d909` tr. 178 / "tiểu đường" → `bc56c94c71e3deb5` tr. 2.
- Nguồn: `bc56c94c71e3deb5` tr. 2: "All eating plans for diabetes have a few things in common, including eating the right foods in the right amounts at the right times." và "it's important to eat the right amount of food every day.".
- Lý do: tr. 178 của hướng dẫn bệnh thận chỉ nhắc "bệnh tiểu đường do đột biến HNF1β" trong ADPKD, không nói kiểm soát khẩu phần; nguồn MedlinePlus trả lời trực tiếp.

## ret-066
- Verdict: **SỬA**; `47501bad9fff5079` tr. 40 / "soluble fibre" → `29dddf83f5f63764` tr. 1.
- Nguồn: `29dddf83f5f63764` tr. 1: "You may also see it listed on a food label as soluble fiber or insoluble fiber... Good sources of dietary fiber include: Whole grains Nuts and seeds Fruit and vegetables".
- Lý do: gold cũ là danh mục tài liệu tham khảo (tiêu đề bài báo "Soluble fibers from psyllium..."), không liệt kê thực phẩm; nguồn MedlinePlus trả lời trực tiếp.
