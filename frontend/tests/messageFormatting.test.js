import test from 'node:test';
import assert from 'node:assert/strict';
import { formatInlineText, formatMessageContent } from '../src/components/formatMessageContent.js';

test('formats paragraphs and markdown list items into separate blocks', () => {
  assert.deepEqual(formatMessageContent(
    'Một bữa ăn cân bằng gồm:\n- **Nửa đĩa** là rau củ.\n- Một phần tư là tinh bột.\n\nĂn đa dạng thực phẩm.',
  ), [
    { type: 'paragraph', text: 'Một bữa ăn cân bằng gồm:' },
    { type: 'list', items: ['**Nửa đĩa** là rau củ.', 'Một phần tư là tinh bột.'] },
    { type: 'paragraph', text: 'Ăn đa dạng thực phẩm.' },
  ]);
});

test('formats bold spans while leaving unmatched markdown markers as text', () => {
  assert.deepEqual(formatInlineText('**Nửa đĩa** rau và **đạm** *khác*'), [
    { text: 'Nửa đĩa', bold: true },
    { text: ' rau và ', bold: false },
    { text: 'đạm', bold: true },
    { text: ' *khác*', bold: false },
  ]);
});

test('returns no blocks for empty content', () => {
  assert.deepEqual(formatMessageContent(' \n '), []);
});
