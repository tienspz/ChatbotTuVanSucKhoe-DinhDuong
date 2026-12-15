import { useEffect, useRef, useState } from 'react';
import MotionButton from './MotionButton';

function ModelPicker({
  models, selectedModelId, onModelChange, modelsLoading, modelError, onRetryModels, pending,
}) {
  const [open, setOpen] = useState(false);
  const pickerRef = useRef(null);
  const triggerRef = useRef(null);
  const selectedModel = models.find(model => model.id === selectedModelId);
  const hasAvailableModel = models.some(model => model.available);
  const label = selectedModel?.name || (
    modelsLoading ? 'Đang tải mô hình…' : models.length ? 'Chọn mô hình' : 'Chưa có mô hình'
  );

  useEffect(() => {
    if (!open) return undefined;
    function handlePointerDown(event) {
      if (!pickerRef.current?.contains(event.target)) setOpen(false);
    }
    function handleKeyDown(event) {
      if (event.key === 'Escape') {
        setOpen(false);
        triggerRef.current?.focus();
      }
    }
    document.addEventListener('pointerdown', handlePointerDown);
    document.addEventListener('keydown', handleKeyDown);
    return () => {
      document.removeEventListener('pointerdown', handlePointerDown);
      document.removeEventListener('keydown', handleKeyDown);
    };
  }, [open]);

  return <div className="model-picker" ref={pickerRef}>
    <MotionButton
      ref={triggerRef}
      type="button"
      className="model-picker-trigger"
      aria-label={`Mô hình trả lời: ${label}`}
      aria-expanded={open}
      aria-controls="model-picker-options"
      disabled={pending}
      onClick={() => setOpen(current => !current)}
    >
      <span className="model-picker-caption">Mô hình</span>
      <span className="model-picker-name" title={label}>{label}</span>
      <span className="model-picker-chevron" aria-hidden="true">
        <svg viewBox="0 0 24 24" focusable="false">
          <path d="m6 9 6 6 6-6" />
        </svg>
      </span>
    </MotionButton>
    <div className="model-picker-popover" id="model-picker-options" role="group"
      aria-label="Danh sách mô hình" hidden={!open}>
      {modelsLoading && <p className="model-picker-status" role="status">Đang tải danh sách mô hình…</p>}
      {modelError && <p className="model-picker-error" role="status">{modelError}</p>}
      {!modelsLoading && !modelError && !models.length && (
        <p className="model-picker-status" role="status">Máy chủ chưa trả về mô hình nào.</p>
      )}
      {models.length > 0 && <ul className="model-picker-list">
        {models.map(model => <li key={model.id}>
          <MotionButton
            type="button"
            className="model-picker-option"
            aria-pressed={model.id === selectedModelId}
            disabled={!model.available || pending}
            onClick={() => {
              onModelChange(model.id);
              setOpen(false);
            }}
          >
            <span className="model-picker-option-copy">
              <span className="model-picker-option-name">{model.name}</span>
              {!model.available && <span className="model-picker-option-reason">
                {model.reason || 'Hiện không khả dụng'}
              </span>}
            </span>
            {model.id === selectedModelId && <span aria-hidden="true">✓</span>}
          </MotionButton>
        </li>)}
      </ul>}
      {(!hasAvailableModel || modelError) && <MotionButton
        type="button"
        className="model-picker-retry"
        disabled={modelsLoading || pending}
        onClick={onRetryModels}
      >
        {modelsLoading ? 'Đang tải…' : 'Tải lại danh sách mô hình'}
      </MotionButton>}
      {!modelsLoading && models.length > 0 && !hasAvailableModel && !modelError && (
        <p className="model-picker-status">Cài model Ollama hoặc cấu hình GEMINI_API_KEY để dùng chatbot.</p>
      )}
    </div>
  </div>;
}

export default function ChatComposer({
  value, onChange, onSubmit, pending, disabled = false, maxLength, inputRef, onCancel,
  models, selectedModelId, onModelChange, modelsLoading, modelError, onRetryModels,
}) {
  const count = Array.from(value).length;
  const invalid = !value.trim() || count > maxLength;
  return <form className="composer" onSubmit={onSubmit}>
    <label className="sr-only" htmlFor="question">Câu hỏi của bạn</label>
    <div className="composer-input">
      <textarea id="question" ref={inputRef} value={value} rows={1} disabled={disabled} placeholder="Hỏi về dinh dưỡng, thực phẩm hoặc sức khỏe…"
        onChange={event => onChange(event.target.value)}
        aria-describedby="composer-hint" aria-invalid={count > maxLength}
        onKeyDown={event => {
          if (event.key === 'Enter' && !event.shiftKey && !event.nativeEvent.isComposing) {
            event.preventDefault();
            if (!pending && !disabled && !invalid) onSubmit(event);
          }
        }} />
      <MotionButton type="submit" className="send-button" disabled={pending || disabled || invalid}>Gửi <span aria-hidden="true">↑</span></MotionButton>
    </div>
    <div className="composer-footer">
      <ModelPicker models={models} selectedModelId={selectedModelId} onModelChange={onModelChange}
        modelsLoading={modelsLoading} modelError={modelError} onRetryModels={onRetryModels} pending={pending || disabled} />
      <span id="composer-hint">Enter để gửi · Shift + Enter để xuống dòng</span>
      {count >= maxLength * .8 && <span className={count > maxLength ? 'over-limit' : ''} aria-live="polite">{count}/{maxLength}</span>}
      {pending && <MotionButton type="button" className="cancel-button" onClick={onCancel}>Dừng chờ</MotionButton>}
    </div>
  </form>;
}
