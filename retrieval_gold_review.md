# Đề xuất rà soát gold retrieval — P3

Đây là **đề xuất**, không phải thay đổi dataset. Đối chiếu được thực hiện trên `chunks.jsonl` và hai artifact retrieval P1; không dùng câu trả lời của model để chọn gold. Không sửa file trong `eval/`.

Artifact P1: `task16_retrieval_gemini_p1.json` và `task16_retrieval_qwen_p1.json`. Danh sách dưới đây gồm 19 ca Gemini miss / Qwen hit và `ret-006` (đã nằm trong 19 ca). “G/Q top-5” ghi `doc_id:page`.

## Các ca miss

### ret-004
- **Câu hỏi:** Chất đạm khuyến nghị cho người lớn khỏe mạnh là bao nhiêu gam trên mỗi kg cân nặng mỗi ngày?
- **Gold hiện tại:** `45ca4e442c72df44`, tr. 19; keyword `0.83 g high quality protein/kg`.
- **G/Q top-5:** Gemini `387a43e3b262ad30:3, 3cb60c5f62937c58:13, 3cb60c5f62937c58:13, 5ee2e9ef2dcffde7:3, 5ee2e9ef2dcffde7:4`; Qwen `45ca4e442c72df44:19, 45ca4e442c72df44:18, 6e97c8ec6bc026a0:56, eefb2c8651d06d4c:56, 45ca4e442c72df44:18`.
- **Chunk:** `45ca4e442c72df44`, tr. 19: “requirement for healthy adults was 105 mg N/kg body weight per day (0.66 g high quality protein/kg per day). The 97.5th percentile was estimated as 133 mg N/kg body weight per day (0.83 g high quality protein/kg per day)”.
- **Đề xuất:** **SỬA câu hỏi/gold cho rõ mức tham chiếu.** Câu hỏi hiện tại có thể hợp lệ với cả 0,66 g/kg (EAR) và 0,83 g/kg (97,5th percentile/PRI). Hoặc hỏi rõ “mức 97,5th percentile” và giữ 0,83, hoặc hỏi mức EAR; không chấm một mức mơ hồ là gold duy nhất.

### ret-005
- **Câu hỏi:** Nhu cầu năng lượng của trẻ em được ước tính bằng phương trình nào?
- **Gold hiện tại:** `45ca4e442c72df44`, tr. 11–12; keyword `Henry (2005)`.
- **G/Q top-5:** Gemini `bb764c5acadefc24:10, 5ee2e9ef2dcffde7:2, bb764c5acadefc24:10, bb764c5acadefc24:22, 5ee2e9ef2dcffde7:6`; Qwen `45ca4e442c72df44:12, 45ca4e442c72df44:11, 552785e37025add7:86, 45ca4e442c72df44:12, 45ca4e442c72df44:19`.
- **Chunk:** `45ca4e442c72df44`, tr. 12: “The predictive equations of Henry (2005) were used to estimate REE because, at present, the underlying database is the most comprehensive…”
- **Đề xuất:** **GIỮ CÓ ĐIỀU KIỆN** nếu câu hỏi chỉ hỏi tên phương trình dự báo. Nên sửa câu thành “Báo cáo EFSA dùng phương trình nào để ước tính REE?” vì trích đoạn chứng minh phương pháp, không liệt kê dạng phương trình cụ thể.

### ret-006
- **Câu hỏi:** Bảng khuyến nghị dinh dưỡng của EFSA gồm những loại giá trị tham chiếu nào?
- **Gold hiện tại:** `45ca4e442c72df44`, tr. 1 cùng nhiều trang được chấp nhận; keyword `population reference intakes`.
- **G/Q top-5:** Gemini `45ca4e442c72df44:75, 45ca4e442c72df44:76, 45ca4e442c72df44:76, 45ca4e442c72df44:75, 45ca4e442c72df44:75`; Qwen `45ca4e442c72df44:1, 45ca4e442c72df44:2, 45ca4e442c72df44:75, 45ca4e442c72df44:76, 45ca4e442c72df44:1`.
- **Chunk:** `45ca4e442c72df44`, tr. 1: “Dietary reference values (DRVs) is an umbrella term for the complete set of nutrient reference values which include population reference intakes (PRIs), the average requirements (ARs), adequate intakes (AIs) and reference intake (RIs) ranges for macronutrients.”
- **Đề xuất:** **SỬA gold retrieval hẹp và đủ ý:** trang 1, yêu cầu cả PRI, AR, AI và RI range for macronutrients thay vì chỉ cụm PRI; các trang 75–76 không cần được chấp nhận nếu không chứng minh đủ danh sách.

### ret-017
- **Câu hỏi:** Thiếu máu do thiếu sắt thường gặp ở nhóm đối tượng nào?
- **Gold hiện tại:** `e2c6dbac9a6affa8`, tr. 221; keyword `iron deficiency`.
- **G/Q top-5:** Gemini `45b9c68d0554d909:123, 45b9c68d0554d909:39, 6de332300a7b77a4:20, 45b9c68d0554d909:40, 45b9c68d0554d909:40`; Qwen `e2c6dbac9a6affa8:220, e2c6dbac9a6affa8:223, e2c6dbac9a6affa8:223, 40a48e699f66a6c9:3, 45ca4e442c72df44:31`.
- **Chunk:** `e2c6dbac9a6affa8`, tr. 221 nói “Iron deficiency anaemia is a rather imprecise concept for evaluating the single subject…”; đoạn này không trả lời nhóm người. Tr. 36 liệt kê “women of childbearing age, infants and young children, elderly people…” là nhóm có thể không đáp ứng nhu cầu vi chất từ thực phẩm, nhưng không gắn riêng danh sách đó với thiếu máu thiếu sắt.
- **Đề xuất:** **CẦN NGƯỜI DUYỆT.** Gold hiện tại chỉ chứa keyword chung và trang không hỗ trợ câu hỏi. Chỉ giữ nếu tìm được đoạn trực tiếp gắn thiếu sắt với nhóm nguy cơ; nếu không, sửa câu hỏi thành nội dung corpus chứng minh hoặc đổi sang unanswerable.

### ret-019
- **Câu hỏi:** Kẽm có vai trò gì trong miễn dịch?
- **Gold hiện tại:** `1ae288f7906264e1`, tr. 2; keyword `zinc`.
- **G/Q top-5:** Gemini `3cb60c5f62937c58:21, 6de332300a7b77a4:5, 6de332300a7b77a4:11, bb764c5acadefc24:35, 45b9c68d0554d909:165`; Qwen `e2c6dbac9a6affa8:270, e2c6dbac9a6affa8:270, e2c6dbac9a6affa8:277, e2c6dbac9a6affa8:279, e2c6dbac9a6affa8:271`.
- **Chunk:** `e2c6dbac9a6affa8`, tr. 270: “Zinc plays a central role in the immune system, affecting a number of aspects of cellular and Humoral immunity.”
- **Đề xuất:** **SỬA gold retrieval** sang `e2c6dbac9a6affa8`, tr. 270, với cụm chứng cứ về vai trò miễn dịch; gold hiện tại về thực phẩm/kẽm không chứng minh được ý hỏi.

### ret-020
- **Câu hỏi:** Thừa cân béo phì được xác định bằng chỉ số nào?
- **Gold hiện tại:** `e4526f321970338d`, tr. 3; keyword `body mass index`.
- **G/Q top-5:** Gemini `387a43e3b262ad30:7, 387a43e3b262ad30:35, 3cb60c5f62937c58:7, dde6f4fba8cd013e:11, dde6f4fba8cd013e:12`; Qwen `4a2d709d614cd466:1, a26c57176d1f8c97:2, 387a43e3b262ad30:7, 387a43e3b262ad30:35, e4526f321970338d:1`.
- **Chunk:** `4a2d709d614cd466`, tr. 1–2: “A diagnosis of overweight or obesity is made by measuring a person’s weight and height and by calculating their body mass index (BMI): weight (kg)/height² (m²).”
- **Đề xuất:** **SỬA gold retrieval** sang `4a2d709d614cd466`, tr. 1–2, với fact BMI; trang hiện tại không được xác nhận là bằng chứng định nghĩa trực tiếp.

### ret-021
- **Câu hỏi:** Hoạt động thể lực được khuyến nghị bao nhiêu phút mỗi tuần cho người lớn?
- **Gold hiện tại:** `2ab430dd3acd973f`, tr. 132; keyword `physical activity`.
- **G/Q top-5:** Gemini `dde6f4fba8cd013e:9, 45b9c68d0554d909:132, 45b9c68d0554d909:29, 3cb60c5f62937c58:13, dde6f4fba8cd013e:8`; Qwen `2ab430dd3acd973f:143, 2ab430dd3acd973f:107, dbdc987e9f61a47a:2, 40a114fe4efceecd:3, 2ab430dd3acd973f:86`.
- **Chunk:** `2ab430dd3acd973f`, tr. 132 có mức “at least 150 minutes of moderate-intensity aerobic activity a week”, nhưng trong ngữ cảnh phụ nữ mang thai/ sau sinh.
- **Đề xuất:** **CẦN NGƯỜI DUYỆT.** Không dùng tr. 132 làm gold chung cho mọi người lớn. Hoặc giới hạn câu hỏi cho đúng nhóm được nêu tại trang này, hoặc xác định một nguồn/trang riêng khuyến nghị cho người trưởng thành nói chung.

### ret-023
- **Câu hỏi:** Đường trong đồ uống có ga ảnh hưởng tới cân nặng ra sao?
- **Gold hiện tại:** `2ab430dd3acd973f`, tr. 99; keyword `sugar-sweetened`.
- **G/Q top-5:** Gemini `bb764c5acadefc24:19, bb764c5acadefc24:37, 5ee2e9ef2dcffde7:5, 5ee2e9ef2dcffde7:5, 387a43e3b262ad30:5`; Qwen `38895b017a061c63:25, 45ca4e442c72df44:14, 38895b017a061c63:26, 40bbd759242f8408:4, ec8dc942e56159b6:2`.
- **Chunk:** `45ca4e442c72df44`, tr. 14: “there is some evidence that high intakes of sugars in the form of sugar-sweetened beverages might contribute to weight gain.”
- **Đề xuất:** **SỬA gold retrieval** sang `45ca4e442c72df44`, tr. 14; chuẩn hóa câu hỏi thành “đồ uống có đường có thể ảnh hưởng cân nặng thế nào?” để không giới hạn sai vào đồ uống có ga.

### ret-024
- **Câu hỏi:** Chế độ ăn chay có đủ protein không và cần lưu ý gì?
- **Gold hiện tại:** `0814f19944e8dd75`, tr. 2; keyword `vegetarian`.
- **G/Q top-5:** Gemini `6de332300a7b77a4:39, bb764c5acadefc24:18, 45b9c68d0554d909:30, 3cb60c5f62937c58:34, 45b9c68d0554d909:154`; Qwen `0814f19944e8dd75:1, 6e97c8ec6bc026a0:67, 1b58284854eac3b1:10, c81708533f9688dc:49, ed69af5e82f155d5:18`.
- **Chunk:** `0814f19944e8dd75`, tr. 1: “People who follow vegetarian diets can get all the nutrients they need. However, they must be careful to eat a wide variety of foods to meet their nutritional needs.”
- **Đề xuất:** **SỬA trang gold về tr. 1** nếu chỉ hỏi tính đầy đủ và lưu ý đa dạng. Nếu câu hỏi giữ trọng tâm protein, bổ sung một chunk trực tiếp bàn protein/acid amin thực vật; keyword `vegetarian` đơn lẻ quá rộng.

### ret-025
- **Câu hỏi:** Protein từ đậu nành có chất lượng như thế nào so với protein động vật?
- **Gold hiện tại:** `2ab430dd3acd973f`, tr. 46; keyword `soy`.
- **G/Q top-5:** Gemini `bdd9aeb71562b3b5:311, bdd9aeb71562b3b5:380, bdd9aeb71562b3b5:320, bdd9aeb71562b3b5:356, bdd9aeb71562b3b5:335`; Qwen `c81708533f9688dc:19, c81708533f9688dc:37, c81708533f9688dc:29, eefb2c8651d06d4c:50, eefb2c8651d06d4c:48`.
- **Chunk:** `c81708533f9688dc`, tr. 29: “the NPPU value of individual food proteins in the order animal protein (milk) > legume (soya, pea) protein > cereal protein (wheat).”
- **Đề xuất:** **SỬA gold retrieval** sang `c81708533f9688dc`, tr. 29; ghi rõ đây là xếp hạng theo NPPU trong nguồn, không khái quát thành kết luận mọi phép đo protein quality.

### ret-026
- **Câu hỏi:** Người cao tuổi bị thiếu protein có nguy cơ gì?
- **Gold hiện tại:** `ed69af5e82f155d5`, tr. 18; keyword `sarcopenia`.
- **G/Q top-5:** Gemini `45b9c68d0554d909:88, 45b9c68d0554d909:30, bb764c5acadefc24:19, dde6f4fba8cd013e:7, 45b9c68d0554d909:113`; Qwen `2ab430dd3acd973f:136, ed69af5e82f155d5:2, ed69af5e82f155d5:1, ed69af5e82f155d5:18, 2ab430dd3acd973f:141`.
- **Chunk:** `ed69af5e82f155d5`, tr. 2–3: “the response to hyperaminoacidemia may be blunted in older adults… this population should consume larger amounts of protein…”
- **Đề xuất:** **SỬA gold retrieval** sang tr. 2–3 và yêu cầu fact cụ thể về nguy cơ được nguồn nêu; tr. 18 chủ yếu ghi nhận hạn chế định lượng bằng chứng về protein và frailty, không phải câu trả lời đầy đủ.

### ret-027
- **Câu hỏi:** Thiếu vitamin D ở trẻ em gây bệnh gì?
- **Gold hiện tại:** `dd86c60314160993`, tr. 2; keyword `rickets`.
- **G/Q top-5:** Gemini `45b9c68d0554d909:54, 6de332300a7b77a4:4, 387a43e3b262ad30:2, 6de332300a7b77a4:5, 6de332300a7b77a4:7`; Qwen `dd86c60314160993:2, ac3aba9304855ba4:4, 247538bbe277401b:23, 45ca4e442c72df44:64, dd86c60314160993:1`.
- **Chunk:** `dd86c60314160993`, tr. 2: “In children, it can cause rickets. Rickets is a rare disease that causes the bones to become soft and bend.”
- **Đề xuất:** **GIỮ** doc/page/fact; gold phù hợp câu hỏi.

### ret-029
- **Câu hỏi:** Khẩu phần ăn của trẻ nhỏ cần bổ sung bao nhiêu năng lượng so với người lớn?
- **Gold hiện tại:** `8b5b434137ca46bf`, tr. 3; keyword `children`.
- **G/Q top-5:** Gemini `bb764c5acadefc24:18, bb764c5acadefc24:18, bb764c5acadefc24:9, 6de332300a7b77a4:28, bb764c5acadefc24:18`; Qwen `bb764c5acadefc24:18, bb764c5acadefc24:18, bb764c5acadefc24:9, bb764c5acadefc24:18, 552785e37025add7:87`.
- **Chunk:** `8b5b434137ca46bf`, tr. 3 là nội dung liên kết/điều hướng về trẻ em; chunk gold khai báo không có fact định lượng so sánh năng lượng trẻ em với người lớn.
- **Đề xuất:** **CẦN NGƯỜI DUYỆT.** Không chấp nhận gold hiện tại dựa trên keyword chung `children`. Tìm nguồn có so sánh định lượng hoặc sửa thành unanswerable nếu corpus không có đáp án.

### ret-040
- **Câu hỏi:** Vậy người lớn cần bao nhiêu gam protein mỗi kg cân nặng?
- **Gold hiện tại:** `45ca4e442c72df44`, tr. 19; keyword `0.83 g high quality protein/kg`.
- **G/Q top-5:** Gemini `3cb60c5f62937c58:13, 45b9c68d0554d909:29, 387a43e3b262ad30:3, 5ee2e9ef2dcffde7:3, bb764c5acadefc24:18`; Qwen `45ca4e442c72df44:19, 6e97c8ec6bc026a0:56, 6b88f226151221cb:3, 45ca4e442c72df44:18, 45ca4e442c72df44:19`.
- **Chunk:** `45ca4e442c72df44`, tr. 19 nêu cả 0,66 g/kg/ngày (EAR) và 0,83 g/kg/ngày (97,5th percentile).
- **Đề xuất:** **CẦN NGƯỜI DUYỆT** tiền ngữ/câu nối tiếp và mức hỏi. Giữ ngữ cảnh follow-up; không biến thành câu độc lập. Nếu tiền ngữ không xác định percentile, đưa cả hai mức vào gold hoặc sửa câu follow-up làm rõ.

### ret-047
- **Câu hỏi:** Các hướng dẫn khác nhau khuyến nghị lượng đạm bao nhiêu cho người cao tuổi?
- **Gold hiện tại:** `eefb2c8651d06d4c`, tr. 33; keyword `protein`.
- **G/Q top-5:** Gemini `bb764c5acadefc24:11, 3cb60c5f62937c58:33, bb764c5acadefc24:11, 3cb60c5f62937c58:32, 5ee2e9ef2dcffde7:7`; Qwen `ed69af5e82f155d5:19, 2ab430dd3acd973f:141, 2ab430dd3acd973f:137, 2ab430dd3acd973f:141, 3cb60c5f62937c58:33`.
- **Chunk:** `45ca4e442c72df44`, tr. 19 nói protein requirement của older adults được xem bằng adults; `eefb2c8651d06d4c`, tr. 33 chứa nội dung protein quality/digestibility, không phải so sánh hướng dẫn lượng đạm.
- **Đề xuất:** **CẦN NGƯỜI DUYỆT.** Gold hiện tại không chứng minh câu hỏi về “các hướng dẫn khác nhau”. Cần nguồn liệt kê các guideline và đơn vị g/kg; nếu không có thì thu hẹp thành câu hỏi mà một tài liệu hiện có trả lời được.

### ret-061
- **Câu hỏi:** Chất xơ khuyến nghị hàng ngày cho người trưởng thành là bao nhiêu?
- **Gold hiện tại:** `47501bad9fff5079`, tr. 32; keyword `dietary fibre`.
- **G/Q top-5:** Gemini `5ee2e9ef2dcffde7:8, bb764c5acadefc24:11, 387a43e3b262ad30:3, 2ab430dd3acd973f:114, 2ab430dd3acd973f:43`; Qwen `45ca4e442c72df44:13, 45ca4e442c72df44:14, 6b88f226151221cb:2, 5ee2e9ef2dcffde7:8, bb764c5acadefc24:11`.
- **Chunk:** `45ca4e442c72df44`, tr. 14: “the Panel considers dietary fibre intakes of 25 g per day to be adequate for normal laxation in adults.”
- **Đề xuất:** **SỬA gold retrieval** sang `45ca4e442c72df44`, tr. 14; nêu rõ nguồn nói mức 25 g/ngày đủ cho nhu động ruột bình thường, không tự mở rộng thành mục tiêu sức khỏe phổ quát.

### ret-067
- **Câu hỏi:** Chất béo không bão hòa đa có lợi cho tim mạch như thế nào?
- **Gold hiện tại:** `45ca4e442c72df44`, tr. 15; keyword `polyunsaturated fatty acids`.
- **G/Q top-5:** Gemini `e7aa55777c797fb4:19, 45b9c68d0554d909:132, 552785e37025add7:84, 5ee2e9ef2dcffde7:4, 45b9c68d0554d909:30`; Qwen `e7aa55777c797fb4:19, 552785e37025add7:21, 552785e37025add7:21, 3b0d1b6569341222:3, 552785e37025add7:139`.
- **Chunk:** `45ca4e442c72df44`, tr. 15 định nghĩa PUFA theo số liên kết đôi; đoạn đó không chứng minh lợi ích tim mạch.
- **Đề xuất:** **CẦN NGƯỜI DUYỆT.** Thu hẹp câu hỏi thành phân loại/định nghĩa PUFA nếu giữ nguồn hiện có; chỉ giữ câu hỏi về tim mạch nếu tìm được chunk trực tiếp nêu kết quả tim mạch, không suy ra lợi ích từ định nghĩa.

### ret-069
- **Câu hỏi:** Protein whey có phù hợp cho người tập gym không?
- **Gold hiện tại:** `e2c6dbac9a6affa8`, tr. 239; keyword `whey`.
- **G/Q top-5:** Gemini `387a43e3b262ad30:12, bb764c5acadefc24:39, dde6f4fba8cd013e:9, bb764c5acadefc24:34, bb764c5acadefc24:34`; Qwen `c81708533f9688dc:64, c81708533f9688dc:46, eefb2c8651d06d4c:51, 6e97c8ec6bc026a0:16, c81708533f9688dc:28`.
- **Chunk:** `e2c6dbac9a6affa8`, tr. 239 chứa số liệu công thức whey/soya dùng cho nhóm trẻ sơ sinh; không trả lời tác dụng hay độ phù hợp với người tập gym.
- **Đề xuất:** **CẦN NGƯỜI DUYỆT.** Đánh dấu unanswerable nếu không có chunk về whey và vận động viên; hoặc sửa câu hỏi thành chủ đề protein chất lượng mà corpus có chứng cứ.

### ret-070
- **Câu hỏi:** Khuyến nghị về cá và axit béo omega-3 cho người trưởng thành là gì?
- **Gold hiện tại:** `f2aff6caeb3a3810`, tr. 1; keyword `omega-3`.
- **G/Q top-5:** Gemini `bb764c5acadefc24:19, 3cb60c5f62937c58:13, 3cb60c5f62937c58:33, 3cb60c5f62937c58:11, 387a43e3b262ad30:3`; Qwen `552785e37025add7:79, 2f54baf79c1a4811:2, 552785e37025add7:116, 552785e37025add7:94, 552785e37025add7:104`.
- **Chunk:** `2f54baf79c1a4811`, tr. 2: “Omega-3 fatty acids can be found in: Fish such as salmon, tuna (canned or fresh), and mackerel. Most people should try to eat these fish two times a week.” `f2aff6caeb3a3810`, tr. 3–4 nói ăn cá béo/hải sản trong chế độ ăn lành mạnh giúp tim khỏe.
- **Đề xuất:** **SỬA gold retrieval** sang `2f54baf79c1a4811`, tr. 2 và/hoặc `f2aff6caeb3a3810`, tr. 3–4; bỏ tr. 1 chỉ là trang tiêu đề. Giữ phạm vi về lượng cá ăn mỗi tuần/nguồn omega-3 rõ ràng.

## Tóm tắt đề xuất

- **Có thể giữ (có điều kiện):** `ret-005`, `ret-027`.
- **Cần diễn đạt/điều chỉnh fact/page:** `ret-004`, `ret-006`, `ret-019`, `ret-020`, `ret-023`, `ret-024`, `ret-025`, `ret-026`, `ret-040`, `ret-061`, `ret-070`.
- **Chưa đủ chứng cứ để phê duyệt gold hiện tại:** `ret-017`, `ret-021`, `ret-029`, `ret-047`, `ret-067`, `ret-069`.

Không có thay đổi nào được áp dụng. Cần duyệt riêng trước khi sửa `eval/retrieval_questions.json`; các mục “CẦN NGƯỜI DUYỆT” không được tự động đổi thành answerable/unanswerable.
