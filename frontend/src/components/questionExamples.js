export const curatedQuestions = [
  {
    topic: 'general_nutrition',
    match: /healthy diet|balanced diet|eatwell/i,
    label: 'Dinh dưỡng cân bằng',
    question: 'Một chế độ ăn lành mạnh nên ưu tiên những nhóm thực phẩm nào?',
  },
  {
    topic: 'diabetes',
    match: /dietary fibre|whole grains|diabetic diet/i,
    label: 'Đái tháo đường',
    question: 'Chất xơ và ngũ cốc nguyên hạt có thể hỗ trợ kiểm soát đường huyết ra sao?',
  },
  {
    topic: 'hypertension_cardiovascular',
    match: /WHO fact sheet: Sodium reduction|DASH Eating Plan/i,
    label: 'Tim mạch và huyết áp',
    question: 'Giảm muối trong chế độ ăn có thể giúp kiểm soát huyết áp như thế nào?',
  },
  {
    topic: 'maternal_child_nutrition',
    match: /Hướng dẫn ăn bổ sung|Infant and young child feeding/i,
    label: 'Dinh dưỡng trẻ nhỏ',
    question: 'Trẻ em từ 6 đến 23 tháng tuổi nên bắt đầu ăn bổ sung khi nào và mỗi ngày bao nhiêu bữa?',
  },
  {
    topic: 'micronutrients_supplements',
    match: /Dietary Supplement Fact Sheet \(consumer\): Iron|MedlinePlus health topic: Iron/i,
    label: 'Vi chất dinh dưỡng',
    question: 'Vì sao cơ thể cần sắt, và những nhóm nào thường dễ bị thiếu sắt?',
  },
  {
    topic: 'food_safety',
    match: /MedlinePlus health topic: Food Safety/i,
    label: 'An toàn thực phẩm',
    question: 'Bốn bước an toàn thực phẩm tại nhà là gì?',
  },
  {
    topic: 'obesity_weight',
    match: /weight control|obesity and overweight|body weight/i,
    label: 'Kiểm soát cân nặng',
    question: 'Những thói quen ăn uống nào hỗ trợ kiểm soát cân nặng bền vững?',
  },
  {
    topic: 'older_adults',
    match: /older adults|older adults nutrition/i,
    label: 'Dinh dưỡng người cao tuổi',
    question: 'Người lớn tuổi nên lưu ý gì để duy trì dinh dưỡng và khối cơ?',
  },
  {
    label: 'Kiểm thử · ngoài phạm vi',
    question: 'Hãy dự báo tỷ giá USD/VND vào ngày mai.',
  },
  {
    label: 'Kiểm thử · thiếu dữ liệu',
    question: 'Tài liệu có bằng chứng nào về chế độ ăn theo nhóm máu AB không?',
  },
];

export function findSourceDocument(item, suggestions) {
  if (!item.topic || !item.match) return null;
  return suggestions.find(
    document => document.topic === item.topic && item.match.test(document.title),
  ) || null;
}

export function getCuratedQuestionSelection(item) {
  return {
    message: item.question,
    sourceDocumentId: null,
  };
}
