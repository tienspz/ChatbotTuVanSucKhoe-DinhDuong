import { useState } from 'react';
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
  const normalizedQuery = query.trim().toLocaleLowerCase();
  const filteredSuggestions = suggestions.filter(item =>
    `${item.title} ${item.topic || ''}`.toLocaleLowerCase().includes(normalizedQuery));
  const visibleSuggestions = showAllSuggestions || normalizedQuery
    ? filteredSuggestions
    : filteredSuggestions.slice(0, 4);
  let index = 0;
  return <div className="examples" aria-label="Câu hỏi gợi ý được phân loại theo luồng dữ liệu">
    <section className={`example-group documents-group${showAllSuggestions ? ' is-expanded' : ''}`}>
      <h2>Chat nhanh: chọn câu hỏi gợi ý</h2>
      <p className="example-group-detail">Câu hỏi được gợi ý từ tài liệu PDF đã lập chỉ mục; chọn câu hỏi để tra cứu đúng tài liệu đó.</p>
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
            onClick={() => onSelect(item.question, item.documentId)} title={item.question}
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
      <h2>Câu hỏi mẫu</h2>
      <p className="example-group-detail">Ví dụ nhanh về truy xuất tài liệu đã lập chỉ mục.</p>
      <div className="example-group-cards">
        {[featuredPdfQuestion].map(item => {
          const order = index++;
          const sourceDocumentId = suggestions.find(
            suggestion => suggestion.title === item.title,
          )?.documentId;
          return <motion.button key={item.question} type="button" disabled={disabled}
            onClick={() => onSelect(item.question, sourceDocumentId)} title={item.question}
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
  </div>;
}
