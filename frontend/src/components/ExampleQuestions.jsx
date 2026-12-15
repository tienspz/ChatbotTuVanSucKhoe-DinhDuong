import { useEffect, useRef, useState } from 'react';
import { motion, useReducedMotion } from 'motion/react';
import { motionTokens, motionTransition } from '../motion/motionTokens';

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
  const [query, setQuery] = useState('');
  const [showAllSuggestions, setShowAllSuggestions] = useState(false);
  const [popupOpen, setPopupOpen] = useState(false);
  const popupRef = useRef(null);
  const normalizedQuery = query.trim().toLocaleLowerCase();
  const filteredSuggestions = suggestions.filter(item =>
    `${item.title} ${item.topic || ''}`.toLocaleLowerCase().includes(normalizedQuery));
  const visibleSuggestions = showAllSuggestions || normalizedQuery
    ? filteredSuggestions
    : filteredSuggestions.slice(0, 4);
  useEffect(() => {
    if (!popupOpen) return undefined;
    popupRef.current?.focus();
    function closeOnEscape(event) {
      if (event.key === 'Escape') setPopupOpen(false);
    }
    document.addEventListener('keydown', closeOnEscape);
    return () => document.removeEventListener('keydown', closeOnEscape);
  }, [popupOpen]);
  let index = 0;
  return <div className="examples" aria-label="Câu hỏi gợi ý">
    <button className="suggestion-popup-trigger" type="button" onClick={() => setPopupOpen(true)} disabled={disabled}>
      <span aria-hidden="true">✦</span> Câu hỏi gợi ý <span className="suggestion-popup-count">{suggestions.length}</span>
    </button>
    {popupOpen && <div className="suggestion-popup-backdrop" onMouseDown={event => {
      if (event.target === event.currentTarget) setPopupOpen(false);
    }}>
      <section ref={popupRef} className="suggestion-popup" role="dialog" aria-modal="true" aria-labelledby="suggestion-popup-title" tabIndex={-1}>
        <div className="suggestion-popup-heading">
          <div><span className="sidebar-kicker">THƯ VIỆN PDF</span><h2 id="suggestion-popup-title">Câu hỏi gợi ý</h2></div>
          <button type="button" className="suggestion-popup-close" aria-label="Đóng câu hỏi gợi ý" onClick={() => setPopupOpen(false)}>×</button>
        </div>
    <section className={`example-group documents-group${showAllSuggestions ? ' is-expanded' : ''}`}>
      <p className="example-group-detail">Level 2: người dùng đặt câu hỏi trên giao diện Web và nhận câu trả lời có căn cứ.</p>
      <div className="suggestions-controls">
        <button className="suggestions-refresh" type="button" onClick={onRefreshSuggestions}
          disabled={suggestionsLoading || disabled}>
          {suggestionsLoading ? 'Đang làm mới...' : 'Làm mới tài liệu'}
        </button>
        {suggestions.length > 4 && <button className="suggestions-refresh" type="button"
          onClick={() => setShowAllSuggestions(current => !current)} disabled={disabled}
          aria-expanded={showAllSuggestions}>
          {showAllSuggestions ? 'Thu gọn' : `Xem tất cả ${suggestions.length}`}
        </button>}
      </div>
      {suggestionsLoading && <p className="examples-data-note" role="status">Đang tải tài liệu PDF...</p>}
      {suggestionsError && <p className="examples-data-note" role="alert">{suggestionsError}</p>}
      {!suggestionsLoading && !suggestionsError && suggestions.length === 0 &&
        <p className="examples-data-note">Chưa có PDF được lập chỉ mục. Hãy chạy pipeline ingest để cập nhật câu hỏi gợi ý.</p>}
      {suggestions.length > 4 && showAllSuggestions && <>
        <label className="suggestions-search">
          <span className="sr-only">Tìm tài liệu PDF đã lập chỉ mục</span>
          <input type="search" value={query} onChange={event => setQuery(event.target.value)}
            placeholder="Tìm chủ đề hoặc tài liệu..." />
        </label>
      </>}
      {suggestions.length > 0 && <div className="example-group-cards">
        {visibleSuggestions.map(item => {
          const order = index++;
          return <motion.button key={item.documentId} type="button" disabled={disabled}
            onClick={() => { setPopupOpen(false); onSelect(item.question, item.documentId); }} title={item.question}
            initial={{ opacity: 0, y: reduceMotion ? 0 : motionTokens.distance.xs }}
            animate={{ opacity: 1, y: 0 }}
            transition={{ ...transition, delay: reduceMotion ? 0 : order * motionTokens.duration.instant }}
            whileHover={reduceMotion || disabled ? undefined : { scale: motionTokens.scale.hover }}
            whileTap={reduceMotion || disabled ? undefined : { scale: motionTokens.scale.press }}>
            <span>PDF · {item.topic || 'Tài liệu sức khỏe'}</span>
            <strong>{item.question}</strong>
            <small>{item.title} · {item.pageCount} trang</small>
            <span className="example-arrow" aria-hidden="true">↗</span>
          </motion.button>;
        })}
      </div>}
      {normalizedQuery && visibleSuggestions.length === 0 &&
        <p className="examples-data-note">Không tìm thấy tài liệu khớp với từ khóa.</p>}
    </section>
    <section className="example-group">
      <h2>Level 1: HARD CODE</h2>
      <p className="example-group-detail">Đặt câu hỏi mẫu ngay trong code.</p>
      <div className="example-group-cards">
        {[featuredPdfQuestion].map(item => {
          const order = index++;
          const sourceDocumentId = suggestions.find(
            suggestion => suggestion.title === item.title,
          )?.documentId;
          return <motion.button key={item.question} type="button" disabled={disabled}
            onClick={() => { setPopupOpen(false); onSelect(item.question, sourceDocumentId); }} title={item.question}
            initial={{ opacity: 0, y: reduceMotion ? 0 : motionTokens.distance.xs }}
            animate={{ opacity: 1, y: 0 }}
            transition={{ ...transition, delay: reduceMotion ? 0 : order * motionTokens.duration.instant }}
            whileHover={reduceMotion || disabled ? undefined : { scale: motionTokens.scale.hover }}
            whileTap={reduceMotion || disabled ? undefined : { scale: motionTokens.scale.press }}>
            <span>{item.label}</span>
            <strong>{item.question}</strong>
            <small>PDF · {item.title}</small>
            <span className="example-arrow" aria-hidden="true">↗</span>
          </motion.button>;
        })}
      </div>
    </section>
      </section>
    </div>}
  </div>;
}
