import { useEffect, useRef, useState } from 'react';
import { motion, useReducedMotion } from 'motion/react';
import { motionTokens, motionTransition } from '../motion/motionTokens';
import {
  curatedQuestions,
  findSourceDocument,
  getCuratedQuestionSelection,
} from './questionExamples';

const featuredPdfQuestion = {
  label: 'Chế độ ăn lành mạnh',
  title: 'WHO fact sheet: Healthy diet',
  question: 'Theo WHO, chế độ ăn lành mạnh nên hạn chế những nhóm thực phẩm nào?',
};

export default function ExampleQuestions({
  onSelect,
  suggestions = [],
  suggestionsLoading = false,
  suggestionsError = '',
  onRefreshSuggestions,
  disabled = false,
}) {
  const reduceMotion = useReducedMotion();
  const transition = motionTransition(reduceMotion, 'gentle');
  const [popupOpen, setPopupOpen] = useState(false);
  const popupRef = useRef(null);

  useEffect(() => {
    if (!popupOpen) return undefined;
    popupRef.current?.focus();
    function closeOnEscape(event) {
      if (event.key === 'Escape') setPopupOpen(false);
    }
    document.addEventListener('keydown', closeOnEscape);
    return () => document.removeEventListener('keydown', closeOnEscape);
  }, [popupOpen]);

  return <div className="examples" aria-label="Câu hỏi gợi ý">
    <button className="suggestion-popup-trigger" type="button" onClick={() => setPopupOpen(true)} disabled={disabled}>
      <span aria-hidden="true">✦</span> Câu hỏi gợi ý <span className="suggestion-popup-count">10</span>
    </button>
    {popupOpen && <div className="suggestion-popup-backdrop" onMouseDown={event => {
      if (event.target === event.currentTarget) setPopupOpen(false);
    }}>
      <section ref={popupRef} className="suggestion-popup" role="dialog" aria-modal="true" aria-labelledby="suggestion-popup-title" tabIndex={-1}>
        <div className="suggestion-popup-heading">
          <div><span className="sidebar-kicker">LEVEL 2 · CÓ CĂN CỨ</span><h2 id="suggestion-popup-title">Câu hỏi gợi ý</h2></div>
          <button type="button" className="suggestion-popup-close" aria-label="Đóng câu hỏi gợi ý" onClick={() => setPopupOpen(false)}>×</button>
        </div>
        <p className="example-group-detail">Chọn một câu để hỏi trên Web. Hệ thống tìm trong thư viện PDF và trích nguồn phù hợp.</p>
        {suggestionsLoading && <p className="examples-data-note" role="status">Đang tải tài liệu để gắn nguồn...</p>}
        {suggestionsError && <p className="examples-data-note" role="status">Chưa tải được danh mục PDF; câu hỏi vẫn có thể gửi để hệ thống kiểm tra.</p>}
        <div className="example-group-cards">
          {curatedQuestions.map((item, index) => {
            const source = findSourceDocument(item, suggestions);
            return <motion.button key={item.label} type="button" disabled={disabled}
              onClick={() => {
                setPopupOpen(false);
                const selection = getCuratedQuestionSelection(item);
                onSelect(selection.message, selection.sourceDocumentId);
              }}
              title={item.question}
              initial={{ opacity: 0, y: reduceMotion ? 0 : motionTokens.distance.xs }}
              animate={{ opacity: 1, y: 0 }}
              transition={{ ...transition, delay: reduceMotion ? 0 : index * motionTokens.duration.instant }}
              whileHover={reduceMotion || disabled ? undefined : { scale: motionTokens.scale.hover }}
              whileTap={reduceMotion || disabled ? undefined : { scale: motionTokens.scale.press }}>
              <span>{item.label}</span>
              <strong>{item.question}</strong>
              {source && <small>PDF gợi ý · {source.title}</small>}
              <span className="example-arrow" aria-hidden="true">↗</span>
            </motion.button>;
          })}
        </div>
        <section className="example-group">
          <h2>Level 1: HARD CODE</h2>
          <p className="example-group-detail">Đặt câu hỏi mẫu ngay trong code.</p>
          <div className="example-group-cards">
            <motion.button type="button" disabled={disabled}
              onClick={() => {
                const source = suggestions.find(document => document.title === featuredPdfQuestion.title);
                setPopupOpen(false);
                onSelect(featuredPdfQuestion.question, source?.documentId || null);
              }}
              title={featuredPdfQuestion.question}
              initial={{ opacity: 0, y: reduceMotion ? 0 : motionTokens.distance.xs }}
              animate={{ opacity: 1, y: 0 }}
              transition={{ ...transition, delay: reduceMotion ? 0 : curatedQuestions.length * motionTokens.duration.instant }}
              whileHover={reduceMotion || disabled ? undefined : { scale: motionTokens.scale.hover }}
              whileTap={reduceMotion || disabled ? undefined : { scale: motionTokens.scale.press }}>
              <span>{featuredPdfQuestion.label}</span>
              <strong>{featuredPdfQuestion.question}</strong>
              <small>PDF · {featuredPdfQuestion.title}</small>
              <span className="example-arrow" aria-hidden="true">↗</span>
            </motion.button>
          </div>
        </section>
        <div className="suggestions-controls">
          <button className="suggestions-refresh" type="button" onClick={onRefreshSuggestions}
            disabled={suggestionsLoading || disabled}>
            {suggestionsLoading ? 'Đang tải tài liệu...' : 'Tải lại danh mục PDF'}
          </button>
        </div>
      </section>
    </div>}
  </div>;
}
