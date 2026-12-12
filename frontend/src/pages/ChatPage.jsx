import { useEffect, useRef, useState } from 'react';
import { AnimatePresence, motion, useReducedMotion } from 'motion/react';
import { ChatApiError, clearConversations, deleteConversation, fetchChatModels, fetchChatSuggestions, fetchConversation, fetchConversations, renameConversation, sendMessage } from '../api/chatApi';
import ChatMessage from '../components/ChatMessage';
import ChatComposer from '../components/ChatComposer';
import LoadingMessage from '../components/LoadingMessage';
import ExampleQuestions from '../components/ExampleQuestions';
import MotionButton from '../components/MotionButton';
import AppearanceMenu from '../components/AppearanceMenu';
import { motionTokens, motionTransition } from '../motion/motionTokens';

const configuredLimit = Number(import.meta.env.VITE_CHAT_MAX_MESSAGE_LENGTH || 2000);
const maxLength = Number.isInteger(configuredLimit) && configuredLimit > 0 ? configuredLimit : 2000;
const MODEL_STORAGE_KEY = 'hn-chat-model';
const CONVERSATION_STORAGE_KEY = 'hn-active-conversation';
const THEME_STORAGE_KEY = 'hn-chat-theme';
const BACKGROUND_STORAGE_KEY = 'hn-chat-background';
const themes = ['system', 'light', 'dark'];
const backgrounds = ['sage', 'warm', 'sky'];

function readPreference(key, allowedValues, fallback) {
  try {
    const value = localStorage.getItem(key);
    return allowedValues.includes(value) ? value : fallback;
  } catch {
    return fallback;
  }
}

export default function ChatPage() {
  const [theme, setTheme] = useState(() => readPreference(THEME_STORAGE_KEY, themes, 'system'));
  const [background, setBackground] = useState(() => readPreference(BACKGROUND_STORAGE_KEY, backgrounds, 'sage'));
  const [messages, setMessages] = useState([]);
  const [conversationId, setConversationId] = useState(() => {
    try { return localStorage.getItem(CONVERSATION_STORAGE_KEY) || ''; } catch { return ''; }
  });
  const [conversations, setConversations] = useState([]);
  const [conversationListError, setConversationListError] = useState('');
  const [conversationReloadKey, setConversationReloadKey] = useState(0);
  const [openHistoryActions, setOpenHistoryActions] = useState('');
  const [conversationDialog, setConversationDialog] = useState(null);
  const [dialogTitle, setDialogTitle] = useState('');
  const [dialogError, setDialogError] = useState('');
  const [dialogPending, setDialogPending] = useState(false);
  const [value, setValue] = useState('');
  const [pending, setPending] = useState(false);
  const [longWait, setLongWait] = useState(false);
  const [models, setModels] = useState([]);
  const [selectedModelId, setSelectedModelId] = useState(() => {
    try { return localStorage.getItem(MODEL_STORAGE_KEY) || ''; } catch { return ''; }
  });
  const [modelsLoading, setModelsLoading] = useState(true);
  const [modelError, setModelError] = useState('');
  const [modelReloadKey, setModelReloadKey] = useState(0);
  const [suggestions, setSuggestions] = useState([]);
  const [suggestionsLoading, setSuggestionsLoading] = useState(true);
  const [suggestionsError, setSuggestionsError] = useState('');
  const [suggestionsReloadKey, setSuggestionsReloadKey] = useState(0);
  const reduceMotion = useReducedMotion();
  const controller = useRef(null);
  const inputRef = useRef(null);
  const bottomRef = useRef(null);
  const historyRef = useRef(null);

  useEffect(() => () => controller.current?.abort(), []);

  useEffect(() => {
    if (!conversationId) return undefined;
    const request = new AbortController();
    fetchConversation(conversationId, { signal: request.signal })
      .then(conversation => setMessages(conversation.messages))
      .catch(error => {
        if (error?.name !== 'AbortError') {
          setConversationId('');
          setMessages([]);
          try { localStorage.removeItem(CONVERSATION_STORAGE_KEY); } catch {}
        }
      });
    return () => request.abort();
  }, [conversationId]);

  useEffect(() => {
    const request = new AbortController();
    setConversationListError('');
    fetchConversations({ signal: request.signal })
      .then(setConversations)
      .catch(error => {
        if (error?.name !== 'AbortError') {
          setConversationListError(error instanceof ChatApiError ? error.message : 'Không thể tải lịch sử trò chuyện.');
        }
      });
    return () => request.abort();
  }, [conversationReloadKey]);

  useEffect(() => {
    // The catalog request is shared and cached at the API layer, so it is not
    // aborted on unmount: StrictMode's double mount would otherwise cancel the
    // only in-flight request and leave the picker empty.
    let active = true;
    setModelsLoading(true);
    setModelError('');
    fetchChatModels()
      .then(catalog => {
        if (!active) return;
        setModels(catalog.models);
        setSelectedModelId(current => {
          const migratedCurrent = current === 'ollama:qwen3:4b'
            && catalog.models.some(model => model.id === 'ollama:qwen3:4b-instruct' && model.available)
            ? 'ollama:qwen3:4b-instruct'
            : current;
          const currentModel = catalog.models.find(model => model.id === migratedCurrent && model.available);
          const defaultModel = catalog.models.find(model =>
            model.id === catalog.defaultModelId && model.available);
          const firstAvailable = catalog.models.find(model => model.available);
          const selected = currentModel || defaultModel || firstAvailable;
          if (!selected) return '';
          try { localStorage.setItem(MODEL_STORAGE_KEY, selected.id); } catch {}
          return selected.id;
        });
        setModelError('');
      })
      .catch(error => {
        if (active && error?.name !== 'AbortError') {
          setModelError(error instanceof ChatApiError ? error.message : 'Không thể tải danh sách mô hình.');
        }
      })
      .finally(() => {
        if (active) setModelsLoading(false);
      });
    return () => { active = false; };
  }, [modelReloadKey]);

  useEffect(() => {
    const request = new AbortController();
    setSuggestionsLoading(true);
    setSuggestionsError('');
    fetchChatSuggestions({ signal: request.signal })
      .then(setSuggestions)
      .catch(error => {
        if (error?.name !== 'AbortError') {
          setSuggestionsError(error instanceof ChatApiError
            ? error.message
            : 'Không thể tải câu hỏi gợi ý từ tài liệu PDF.');
        }
      })
      .finally(() => {
        if (!request.signal.aborted) setSuggestionsLoading(false);
      });
    return () => request.abort();
  }, [suggestionsReloadKey]);

  useEffect(() => {
    if (!openHistoryActions && !conversationDialog) return undefined;
    function handlePointerDown(event) {
      if (event.target instanceof Element && event.target.closest('.conversation-history-item')) return;
      setOpenHistoryActions('');
    }
    function handleKeyDown(event) {
      if (event.key !== 'Escape') return;
      if (conversationDialog) {
        if (!dialogPending) {
          setConversationDialog(null);
          setDialogError('');
        }
        return;
      }
      setOpenHistoryActions('');
    }
    document.addEventListener('pointerdown', handlePointerDown);
    document.addEventListener('keydown', handleKeyDown);
    return () => {
      document.removeEventListener('pointerdown', handlePointerDown);
      document.removeEventListener('keydown', handleKeyDown);
    };
  }, [openHistoryActions, conversationDialog, dialogPending]);

  useEffect(() => {
    document.documentElement.dataset.theme = theme;
    try { localStorage.setItem(THEME_STORAGE_KEY, theme); } catch {}
  }, [theme]);

  useEffect(() => {
    document.documentElement.dataset.background = background;
    try { localStorage.setItem(BACKGROUND_STORAGE_KEY, background); } catch {}
  }, [background]);

  useEffect(() => {
    if (!messages.length) return;
    const reducedMotion = window.matchMedia('(prefers-reduced-motion: reduce)').matches;
    bottomRef.current?.scrollIntoView({ behavior: reducedMotion ? 'auto' : 'smooth', block: 'end' });
  }, [messages, pending]);

  useEffect(() => {
    if (!pending) { setLongWait(false); return; }
    const timer = setTimeout(() => setLongWait(true), 8000);
    return () => clearTimeout(timer);
  }, [pending]);

  function stopActiveRequest() {
    if (controller.current) {
      controller.current.abort();
      controller.current = null;
      setPending(false);
    }
  }

  function startNewConversation() {
    stopActiveRequest();
    setConversationId('');
    setMessages([]);
    setValue('');
    try { localStorage.removeItem(CONVERSATION_STORAGE_KEY); } catch {}
    inputRef.current?.focus();
  }

  function openConversation(conversation) {
    setOpenHistoryActions('');
    if (historyRef.current) historyRef.current.open = false;
    if (conversation.id === conversationId) return;
    setMessages([]);
    setConversationId(conversation.id);
    try { localStorage.setItem(CONVERSATION_STORAGE_KEY, conversation.id); } catch {}
  }

  function openRenameDialog(conversation) {
    setOpenHistoryActions('');
    setDialogTitle(conversation.title);
    setDialogError('');
    setConversationDialog({ mode: 'rename', conversation });
  }

  function openDeleteDialog(conversation) {
    setOpenHistoryActions('');
    setDialogError('');
    setConversationDialog({ mode: 'delete', conversation });
  }

  function openDeleteAllDialog() {
    setDialogError('');
    setConversationDialog({ mode: 'delete-all' });
  }

  function closeConversationDialog() {
    if (dialogPending) return;
    setConversationDialog(null);
    setDialogError('');
  }

  async function submitRename(event) {
    event.preventDefault();
    if (!conversationDialog || conversationDialog.mode !== 'rename') return;
    const title = dialogTitle.trim().replace(/\s+/g, ' ');
    if (!title) {
      setDialogError('Tên cuộc trò chuyện không được để trống.');
      return;
    }
    if (Array.from(title).length > 100) {
      setDialogError('Tên cuộc trò chuyện không được vượt quá 100 ký tự.');
      return;
    }
    setDialogPending(true);
    setDialogError('');
    try {
      const updated = await renameConversation(conversationDialog.conversation.id, title);
      setConversations(current => current.map(item => item.id === updated.id ? updated : item));
      setConversationDialog(null);
    } catch (error) {
      if (error instanceof ChatApiError && error.status === 404) {
        setConversationReloadKey(current => current + 1);
      }
      setDialogError(error instanceof ChatApiError
        ? error.message
        : 'Không thể đổi tên cuộc trò chuyện. Vui lòng thử lại sau.');
    } finally {
      setDialogPending(false);
    }
  }

  async function confirmDeleteConversation() {
    if (!conversationDialog || conversationDialog.mode !== 'delete') return;
    const target = conversationDialog.conversation;
    setDialogPending(true);
    setDialogError('');
    try {
      await deleteConversation(target.id);
      setConversations(current => current.filter(item => item.id !== target.id));
      if (target.id === conversationId) startNewConversation();
      setConversationDialog(null);
    } catch (error) {
      if (error instanceof ChatApiError && error.status === 404) {
        // The conversation is already gone; reconcile the list instead of
        // leaving a stale row behind.
        setConversations(current => current.filter(item => item.id !== target.id));
        if (target.id === conversationId) startNewConversation();
        setConversationDialog(null);
        setConversationReloadKey(current => current + 1);
      } else {
        setDialogError(error instanceof ChatApiError
          ? error.message
          : 'Không thể xóa cuộc trò chuyện. Vui lòng thử lại sau.');
      }
    } finally {
      setDialogPending(false);
    }
  }

  async function confirmDeleteAllConversations() {
    if (!conversationDialog || conversationDialog.mode !== 'delete-all') return;
    setDialogPending(true);
    setDialogError('');
    stopActiveRequest();
    try {
      await clearConversations();
      setConversations([]);
      setConversationId('');
      setMessages([]);
      setOpenHistoryActions('');
      try { localStorage.removeItem(CONVERSATION_STORAGE_KEY); } catch {}
      setConversationDialog(null);
    } catch (error) {
      setDialogError(error instanceof ChatApiError
        ? error.message
        : 'Không thể xóa lịch sử trò chuyện. Vui lòng thử lại sau.');
    } finally {
      setDialogPending(false);
    }
  }

  function appendMessage(message) {
    setMessages(current => [...current, message]);
  }

  function submit(event) {
    event.preventDefault();
    void submitQuestion(value);
  }

  async function submitQuestion(question, sourceDocumentId = null) {
    const text = question.trim();
    // Ref guard prevents duplicate submits before React's next render.
    if (!text || controller.current || Array.from(text).length > maxLength) return;
    const request = new AbortController();
    controller.current = request;
    setPending(true);
    setValue('');

    appendMessage({ id: crypto.randomUUID(), role: 'user', content: text, createdAt: new Date().toISOString() });
    try {
      const result = await sendMessage(text, {
        signal: request.signal,
        conversationId: conversationId || null,
        sourceDocumentId,
        modelId: models.some(model => model.id === selectedModelId && model.available)
          ? selectedModelId
          : undefined,
      });
      if (controller.current !== request) return;
      if (result.conversationId && result.conversationId !== conversationId) {
        setConversationId(result.conversationId);
        try { localStorage.setItem(CONVERSATION_STORAGE_KEY, result.conversationId); } catch {}
      }
      if (result.conversationId) {
        const now = new Date().toISOString();
        const fallbackTitle = Array.from(text.replace(/\s+/g, ' ')).slice(0, 100).join('');
        setConversations(current => {
          const existing = current.find(item => item.id === result.conversationId);
          const summary = existing
            ? { ...existing, updatedAt: now, messageCount: existing.messageCount + 2 }
            : { id: result.conversationId, title: fallbackTitle, createdAt: now, updatedAt: now, messageCount: 2 };
          return [summary, ...current.filter(item => item.id !== result.conversationId)];
        });
      }
      setConversationReloadKey(current => current + 1);
      appendMessage({ id: crypto.randomUUID(), role: 'assistant', content: result.answer, status: 'success', createdAt: new Date().toISOString(), ...result });
    } catch (error) {
      if (controller.current !== request) return;
      const aborted = error?.name === 'AbortError';
      appendMessage({ id: crypto.randomUUID(), role: 'assistant', status: aborted ? 'cancelled' : 'error', createdAt: new Date().toISOString(),
        content: aborted ? 'Đã dừng chờ phản hồi. Bạn có thể gửi câu hỏi khác.' : error instanceof ChatApiError ? error.message : 'Không thể xử lý yêu cầu. Vui lòng thử lại sau.',
        requestId: error instanceof ChatApiError ? error.requestId : null });
    } finally {
      if (controller.current === request) {
        controller.current = null;
        setPending(false);
        inputRef.current?.focus();
      }
    }
  }

  return <>
    <header className="site-header"><div className="header-inner">
      <div className="brand"><div><strong>Trợ lý sức khỏe</strong><span>Dinh dưỡng · Sức khỏe cộng đồng</span></div></div>
      <div className="header-actions">
        <AppearanceMenu
          theme={theme}
          onThemeChange={setTheme}
          background={background}
          onBackgroundChange={setBackground}
        />
        {messages.length > 0 && (
          <MotionButton type="button" className="btn-clear-chat" onClick={startNewConversation} title="Bắt đầu một cuộc trò chuyện mới">
            Chat mới
          </MotionButton>
        )}
      </div>
    </div></header>
    <main className="chat-layout">
      <div className="chat-toolbar">
        <div className="scope"><span className="scope-dot" aria-hidden="true" />Dinh dưỡng · Sức khỏe cộng đồng</div>
        <details className="conversation-history" ref={historyRef} onToggle={event => {
          if (event.currentTarget.open) {
            setConversationReloadKey(current => current + 1);
          } else {
            setOpenHistoryActions('');
          }
        }}>
          <summary>Lịch sử ({conversations.length})</summary>
          <div className="conversation-history-panel">
            {conversationListError && <p role="status">{conversationListError}</p>}
            {!conversationListError && !conversations.length && <p>Chưa có cuộc trò chuyện đã lưu.</p>}
            {conversations.length > 0 && <div className="conversation-history-clear">
              <button type="button" className="danger" onClick={openDeleteAllDialog}>
                Xóa toàn bộ lịch sử
              </button>
            </div>}
            {conversations.map(conversation => {
              const active = conversation.id === conversationId;
              const menuOpen = openHistoryActions === conversation.id;
              return <div key={conversation.id} className={`conversation-history-item${active ? ' active' : ''}`}>
                <button type="button" className="conversation-select"
                  aria-current={active ? 'true' : undefined}
                  onClick={() => openConversation(conversation)}>
                  <strong>{conversation.title}</strong><span>{Math.ceil(conversation.messageCount / 2)} lượt hỏi đáp</span>
                </button>
                <button type="button" className="conversation-actions-trigger"
                  aria-label={`Tùy chọn cho cuộc trò chuyện ${conversation.title}`}
                  aria-haspopup="menu" aria-expanded={menuOpen}
                  onClick={event => {
                    event.stopPropagation();
                    setOpenHistoryActions(current => current === conversation.id ? '' : conversation.id);
                  }}>
                  <span aria-hidden="true">⋯</span>
                </button>
                {menuOpen && <div className="conversation-actions" role="menu">
                  <button type="button" role="menuitem" onClick={() => openRenameDialog(conversation)}>Đổi tên</button>
                  <button type="button" role="menuitem" className="danger" onClick={() => openDeleteDialog(conversation)}>Xóa cuộc trò chuyện</button>
                </div>}
              </div>;
            })}
          </div>
        </details>
      </div>
      <div className="chat-content-grid">
        <div className="chat-main-column">
          {!messages.length && <section className="welcome">
            <span className="eyebrow">TRA CỨU THÔNG TIN VỀ SỨC KHỎE VÀ DINH DƯỠNG</span>
            <h1>Bạn đang quan tâm điều gì?</h1>
            <p>Hỏi về dinh dưỡng hoặc sức khỏe. Câu trả lời dựa trên PDF trong ChromaDB và kèm nguồn để bạn tham khảo.</p>
            <ExampleQuestions
              onSelect={submitQuestion}
              suggestions={suggestions}
              suggestionsLoading={suggestionsLoading}
              suggestionsError={suggestionsError}
              onRefreshSuggestions={() => setSuggestionsReloadKey(current => current + 1)}
              disabled={pending}
            />
          </section>}
          {(messages.length > 0 || pending) && <section className="conversation" aria-label="Cuộc trao đổi" aria-live="polite" aria-busy={pending}>
            <AnimatePresence initial={false} mode="popLayout">
              {messages.map(message => <motion.div key={message.id}
                initial={{ opacity: 0, y: reduceMotion ? 0 : motionTokens.distance.xs }}
                animate={{ opacity: 1, y: 0 }}
                exit={{ opacity: 0, y: reduceMotion ? 0 : -motionTokens.distance.xs }}
                transition={motionTransition(reduceMotion, 'gentle')}>
                <ChatMessage message={message} />
              </motion.div>)}
              {pending && <LoadingMessage key="chat-loading" longWait={longWait} />}
            </AnimatePresence>
            <div ref={bottomRef} />
          </section>}
        </div>
      </div>
      <div className="composer-wrap"><ChatComposer value={value} onChange={setValue} onSubmit={submit} pending={pending}
        maxLength={maxLength} inputRef={inputRef} onCancel={() => controller.current?.abort()}
        models={models} selectedModelId={selectedModelId}
        onModelChange={modelId => {
          setSelectedModelId(modelId);
          try { localStorage.setItem(MODEL_STORAGE_KEY, modelId); } catch {}
        }}
        modelsLoading={modelsLoading} modelError={modelError}
        onRetryModels={() => setModelReloadKey(current => current + 1)} />
        <p className="disclaimer">Thông tin mang tính tham khảo, không thay thế chẩn đoán hoặc điều trị y tế.</p>
      </div>
    </main>
    {conversationDialog && <div className="conversation-dialog-backdrop"
      onMouseDown={event => {
        if (event.target === event.currentTarget) closeConversationDialog();
      }}>
      <div className="conversation-dialog" role="dialog" aria-modal="true" aria-labelledby="conversation-dialog-title">
        {conversationDialog.mode === 'rename'
          ? <>
              <h2 id="conversation-dialog-title">Đổi tên cuộc trò chuyện</h2>
              <form onSubmit={submitRename}>
                <label htmlFor="conversation-title">Tên cuộc trò chuyện
                  <input id="conversation-title" type="text" value={dialogTitle} maxLength={100}
                    autoFocus onChange={event => { setDialogTitle(event.target.value); if (dialogError) setDialogError(''); }}
                    onFocus={event => event.currentTarget.select()} disabled={dialogPending} />
                </label>
                {dialogError && <p className="conversation-dialog-error" role="alert">{dialogError}</p>}
                <div className="conversation-dialog-actions">
                  <button type="button" onClick={closeConversationDialog} disabled={dialogPending}>Hủy</button>
                  <button type="submit" className="primary" disabled={dialogPending}>{dialogPending ? 'Đang lưu…' : 'Lưu'}</button>
                </div>
              </form>
            </>
          : conversationDialog.mode === 'delete-all'
            ? <>
                <h2 id="conversation-dialog-title">Xóa toàn bộ lịch sử?</h2>
                <p>Tất cả cuộc trò chuyện và tin nhắn đã lưu sẽ bị xóa vĩnh viễn. Dữ liệu tài liệu dinh dưỡng không bị ảnh hưởng. Thao tác này không thể hoàn tác.</p>
                {dialogError && <p className="conversation-dialog-error" role="alert">{dialogError}</p>}
                <div className="conversation-dialog-actions">
                  <button type="button" onClick={closeConversationDialog} disabled={dialogPending} autoFocus>Hủy</button>
                  <button type="button" className="danger" onClick={confirmDeleteAllConversations} disabled={dialogPending}>{dialogPending ? 'Đang xóa…' : 'Xóa toàn bộ'}</button>
                </div>
              </>
          : <>
              <h2 id="conversation-dialog-title">Xóa cuộc trò chuyện?</h2>
              <p>Cuộc trò chuyện “{conversationDialog.conversation.title}” sẽ bị xóa vĩnh viễn khỏi cơ sở dữ liệu, bao gồm toàn bộ tin nhắn. Thao tác này không thể hoàn tác.</p>
              {dialogError && <p className="conversation-dialog-error" role="alert">{dialogError}</p>}
              <div className="conversation-dialog-actions">
                <button type="button" onClick={closeConversationDialog} disabled={dialogPending} autoFocus>Hủy</button>
                <button type="button" className="danger" onClick={confirmDeleteConversation} disabled={dialogPending}>{dialogPending ? 'Đang xóa…' : 'Xóa vĩnh viễn'}</button>
              </div>
            </>}
      </div>
    </div>}
  </>;
}
