const LIST_ITEM_PATTERN = /^\s*(?:[-*]\s+|\d+[.)]\s+)/;
const INLINE_BOLD_PATTERN = /\*\*(.+?)\*\*/g;

export function formatMessageContent(content) {
  const blocks = [];
  let paragraph = [];
  let list = [];

  const flushParagraph = () => {
    if (paragraph.length) {
      blocks.push({ type: 'paragraph', text: paragraph.join(' ') });
      paragraph = [];
    }
  };
  const flushList = () => {
    if (list.length) {
      blocks.push({ type: 'list', items: list });
      list = [];
    }
  };

  for (const line of String(content || '').split(/\r?\n/)) {
    const trimmed = line.trim();
    if (!trimmed) {
      flushParagraph();
      flushList();
    } else if (LIST_ITEM_PATTERN.test(line)) {
      flushParagraph();
      list.push(trimmed.replace(LIST_ITEM_PATTERN, ''));
    } else {
      flushList();
      paragraph.push(trimmed);
    }
  }

  flushParagraph();
  flushList();
  return blocks;
}

export function formatInlineText(text) {
  const segments = [];
  let lastIndex = 0;

  for (const match of text.matchAll(INLINE_BOLD_PATTERN)) {
    if (match.index > lastIndex) {
      segments.push({ text: text.slice(lastIndex, match.index), bold: false });
    }
    segments.push({ text: match[1], bold: true });
    lastIndex = match.index + match[0].length;
  }

  if (lastIndex < text.length || segments.length === 0) {
    segments.push({ text: text.slice(lastIndex), bold: false });
  }
  return segments;
}
