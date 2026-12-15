import assert from 'node:assert/strict';
import test from 'node:test';

import {
  curatedQuestions,
  findSourceDocument,
  getCuratedQuestionSelection,
} from '../src/components/questionExamples.js';

test('the cardiovascular suggestion matches a sodium source, not a fibre paper', () => {
  const question = curatedQuestions.find(item => item.topic === 'hypertension_cardiovascular');
  const fibreDocument = {
    topic: question.topic,
    title: 'Dietary fibre in hypertension and cardiovascular disease management',
  };
  const sodiumDocument = {
    topic: question.topic,
    title: 'WHO fact sheet: Sodium reduction (salt reduction)',
  };

  assert.equal(
    findSourceDocument(question, [fibreDocument, sodiumDocument]),
    sodiumDocument,
  );
});

test('an unmatched topic does not silently attach its first PDF', () => {
  const question = curatedQuestions.find(item => item.topic === 'food_safety');
  const unrelatedDocument = {
    topic: question.topic,
    title: 'Food labeling and nutrition facts',
  };

  assert.equal(findSourceDocument(question, [unrelatedDocument]), null);
});

test('Level 2 questions search the full PDF collection instead of hard-scoping one file', () => {
  const levelTwoQuestions = curatedQuestions.filter(item => item.topic);

  assert.equal(levelTwoQuestions.length, 8);
  for (const question of levelTwoQuestions) {
    assert.deepEqual(getCuratedQuestionSelection(question), {
      message: question.question,
      sourceDocumentId: null,
    });
  }
});

test('the feeding question names the covered age range and answerable details', () => {
  const feeding = curatedQuestions.find(item => item.topic === 'maternal_child_nutrition');
  assert.match(feeding.question, /6 đến 23 tháng tuổi/);
  assert.match(feeding.question, /bắt đầu ăn bổ sung khi nào/);
});

test('the food-safety question asks for the four steps stated in its PDF', () => {
  const foodSafety = curatedQuestions.find(item => item.topic === 'food_safety');
  assert.match(foodSafety.question, /bốn bước an toàn thực phẩm tại nhà/i);
});
