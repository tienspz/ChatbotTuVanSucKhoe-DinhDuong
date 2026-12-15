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
import { persistActiveConversation, readActiveConversation } from '../state/conversationSession';

const configuredLimit = Number(import.meta.env.VITE_CHAT_MAX_MESSAGE_LENGTH || 2000);
const maxLength = Number.isInteger(configuredLimit) && configuredLimit > 0 ? configuredLimit : 2000;
const MODEL_STORAGE_KEY = 'hn-chat-model';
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
  const [conversationId, setConversationId] = useState(readActiveConversation);
  const [conversationLoading, setConversationLoading] = useState(() => Boolean(readActiveConversation()));
  const [conversationLoadError, setConversationLoadError] = useState('');
  const [historyDrawerOpen, setHistoryDrawerOpen] = useState(false);
  const [sidebarHidden, setSidebarHidden] = useState(false);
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
  const historyToggleRef = useRef(null);
  const latestAssistantMessage = [...messages].reverse().find(message =>
    message.role === 'assistant' && message.status !== 'error');

  useEffect(() => () => controller.current?.abort(), []);

  useEffect(() => {
    persistActiveConversation(conversationId);
  }, [conversationId]);

  useEffect(() => {
    if (!conversationId) {
      setConversationLoading(false);
      return undefined;
    }
    const request = new AbortController();
    let active = true;
    setConversationLoading(true);
    setConversationLoadError('');
    fetchConversation(conversationId, { signal: request.signal })
      .then(conversation => {
        if (active) setMessages(conversation.messages);
      })
      .catch(error => {
        if (active && error?.name !== 'AbortError') {
          setConversationId('');
          setMessages([]);
          setConversationLoadError('Không thể khôi phục cuộc trò chuyện gần nhất. Hãy chọn lại trong lịch sử.');
        }
      })
      .finally(() => {
        if (active) setConversationLoading(false);
      });
    return () => {
      active = false;
      request.abort();
    };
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
    if (!openHistoryActions && !conversationDialog && !historyDrawerOpen) return undefined;
    function handlePointerDown(event) {
      if (event.target instanceof Element && event.target.closest('.sidebar-conversation')) return;
      setOpenHistoryActions('');
    }
    function handleKeyDown(event) {
      if (event.key !== 'Escape') return;
      if (historyDrawerOpen) {
        historyToggleRef.current?.focus();
        setHistoryDrawerOpen(false);
        return;
      }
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
  }, [openHistoryActions, conversationDialog, dialogPending, historyDrawerOpen]);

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
    setHistoryDrawerOpen(false);
    setConversationId('');
    setConversationLoading(false);
    setConversationLoadError('');
    setMessages([]);
    setValue('');
    inputRef.current?.focus();
  }

  function openConversation(conversation) {
    setHistoryDrawerOpen(false);
    setOpenHistoryActions('');
    if (conversation.id === conversationId) return;
    setMessages([]);
    setConversationLoading(true);
    setConversationLoadError('');
    setConversationId(conversation.id);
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
    if (!text || controller.current || conversationLoading || Array.from(text).length > maxLength) return;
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

      </div>
    </div></header>
    <div className={`workspace-shell${historyDrawerOpen ? ' history-open' : ''}${sidebarHidden ? ' sidebar-hidden' : ''}`}>
      {historyDrawerOpen && <button type="button" className="history-backdrop" aria-label="Đóng lịch sử"
        onClick={() => {
          historyToggleRef.current?.focus();
          setHistoryDrawerOpen(false);
        }} />}
      <aside id="history-sidebar" className="conversation-sidebar" aria-label="Lịch sử cuộc trò chuyện">
        <div className="sidebar-heading">
          <div><span className="sidebar-kicker">KHÔNG GIAN CỦA BẠN</span><h2>Trò chuyện</h2></div>
          <button type="button" className="sidebar-close" aria-label="Ẩn không gian của bạn"
            onClick={() => {
              historyToggleRef.current?.focus();
              setHistoryDrawerOpen(false);
              setSidebarHidden(true);
            }}>×</button>
        </div>
        <MotionButton type="button" id="sidebar-new-chat" className="sidebar-new-chat" onClick={startNewConversation}>
          <span aria-hidden="true">＋</span> Cuộc trò chuyện mới
        </MotionButton>
        <div className="sidebar-list-heading"><span>Gần đây</span><span>{conversations.length}</span></div>
        {conversationListError && <p className="sidebar-empty" role="status">{conversationListError}</p>}
        <div className="sidebar-conversations">
          {conversations.map(conversation => {
            const active = conversation.id === conversationId;
            const menuOpen = openHistoryActions === conversation.id;
            return <div key={conversation.id} className={`sidebar-conversation${active ? ' active' : ''}`}>
              <button type="button" className="sidebar-conversation-select"
                aria-current={active ? 'true' : undefined} onClick={() => openConversation(conversation)}>
                <strong>{conversation.title}</strong>
                <span>{Math.ceil(conversation.messageCount / 2)} lượt hỏi đáp</span>
              </button>
              <button type="button" className="sidebar-conversation-menu"
                aria-label={`Tùy chọn cho cuộc trò chuyện ${conversation.title}`}
                aria-haspopup="menu" aria-expanded={menuOpen}
                onClick={event => {
                  event.stopPropagation();
                  setOpenHistoryActions(current => current === conversation.id ? '' : conversation.id);
                }}>···</button>
              {menuOpen && <div className="sidebar-actions" role="menu">
                <button type="button" role="menuitem" onClick={() => openRenameDialog(conversation)}>Đổi tên</button>
                <button type="button" role="menuitem" className="danger" onClick={() => openDeleteDialog(conversation)}>Xóa cuộc trò chuyện</button>
              </div>}
            </div>;
          })}
        </div>
        {conversations.length > 0 && <button type="button" className="sidebar-clear-history" onClick={openDeleteAllDialog}>
          Xóa toàn bộ lịch sử
        </button>}
      </aside>
      <main className="chat-layout">
        <div className="chat-toolbar">
          <button ref={historyToggleRef} type="button" className="toolbar-history-toggle" aria-controls="history-sidebar" aria-expanded={!sidebarHidden || historyDrawerOpen}
            onKeyDown={event => {
              if (historyDrawerOpen && event.key === 'Tab' && !event.shiftKey) {
                event.preventDefault();
                document.getElementById('sidebar-new-chat')?.focus();
              }
            }}
            onClick={() => {
              setConversationReloadKey(current => current + 1);
              if (window.matchMedia('(max-width: 820px)').matches) setHistoryDrawerOpen(true);
              setSidebarHidden(false);
            }}><span aria-hidden="true">☰</span> {sidebarHidden ? 'Hiện không gian' : 'Lịch sử'}</button>
          <div className="scope" title="Lịch sử được lưu trong cuộc trò chuyện; mỗi câu hỏi cần kiến thức đều tra cứu lại thư viện PDF đã lập chỉ mục.">
            <span className="scope-dot" aria-hidden="true" />
            <span>{conversationLoading ? 'Đang khôi phục phiên' : conversationId ? 'Đang tiếp tục phiên' : 'Phiên mới'}</span>
            <span className="context-scope-detail">· Tra cứu {suggestions.length ? `${suggestions.length} PDF` : 'thư viện PDF'}</span>
          </div>
        </div>
        <div className="chat-content-grid">
          <div className="chat-main-column">
            {!messages.length && <section className="welcome">
              <span className="eyebrow">TRA CỨU THÔNG TIN SỨC KHỎE VÀ DINH DƯỠNG</span>
              <h1>Bạn đang quan tâm điều gì?</h1>
              <p>Ngữ cảnh hội thoại được giữ riêng trong phiên này. Mỗi câu hỏi cần kiến thức sẽ tra cứu toàn bộ thư viện PDF và kèm nguồn để bạn tham khảo.</p>
              {conversationLoading && <p className="conversation-load-status" role="status">Đang tải lịch sử và ngữ cảnh của cuộc trò chuyện...</p>}
              {conversationLoadError && <p className="conversation-load-error" role="alert">{conversationLoadError}</p>}
              <ExampleQuestions
                onSelect={submitQuestion}
                suggestions={suggestions}
                suggestionsLoading={suggestionsLoading}
                suggestionsError={suggestionsError}
                onRefreshSuggestions={() => setSuggestionsReloadKey(current => current + 1)}
                disabled={pending || conversationLoading}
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
        <div className="composer-wrap"><ChatComposer value={value} onChange={setValue} onSubmit={submit} pending={pending} disabled={conversationLoading}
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
    </div>    {conversationDialog && <div className="conversation-dialog-backdrop"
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
