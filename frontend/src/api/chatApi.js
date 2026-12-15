const statusMessages = {
  422: 'Vui lòng kiểm tra lại nội dung câu hỏi.',
  429: 'Hệ thống đang đạt giới hạn sử dụng. Vui lòng thử lại sau.',
  503: 'Hệ thống AI đang tạm thời bận. Vui lòng thử lại sau.',
  504: 'Yêu cầu xử lý mất quá nhiều thời gian. Vui lòng thử lại.',
  500: 'Đã xảy ra lỗi hệ thống. Vui lòng thử lại sau.',
};
const safeDetails = new Set([
  'Dữ liệu yêu cầu không hợp lệ. Vui lòng kiểm tra câu hỏi.',
  'Câu hỏi vượt quá độ dài cho phép.',
  'Hệ thống AI đang đạt giới hạn yêu cầu. Vui lòng thử lại sau.',
  'Yêu cầu xử lý mất quá nhiều thời gian. Vui lòng thử lại.',
  'Dữ liệu tra cứu đang tạm thời không khả dụng. Vui lòng thử lại sau.',
  'Hệ thống AI đang tạm thời bận. Vui lòng thử lại sau.',
  'Hệ thống chưa tạo được câu trả lời an toàn. Vui lòng thử lại.',
  'Hệ thống gặp lỗi xử lý. Vui lòng thử lại sau.',
]);
const routes = new Set(['STRUCTURED_NUTRITION', 'STRUCTURED_BMI', 'RAG_HEALTH', 'CONVERSATION_CONTEXT', 'UNKNOWN']);
const uuidPattern = /^[a-f0-9]{8}-[a-f0-9]{4}-[1-5][a-f0-9]{3}-[89ab][a-f0-9]{3}-[a-f0-9]{12}$/i;

export class ChatApiError extends Error {
  constructor(message, { status = null, requestId = null } = {}) {
    super(message);
    this.name = 'ChatApiError';
    this.status = status;
    this.requestId = requestId;
  }
}

export async function fetchChatSuggestions({
  signal, fetchImpl = globalThis.fetch,
  baseUrl = import.meta.env?.VITE_API_BASE_URL || 'http://127.0.0.1:8000',
} = {}) {
  let response;
  try {
    response = await fetchImpl(`${baseUrl.replace(/\/+$/, '')}/api/chat/suggestions`, {
      method: 'GET', headers: { Accept: 'application/json' }, signal, credentials: 'omit',
    });
  } catch (error) {
    if (error?.name === 'AbortError') throw error;
    throw new ChatApiError('Không thể tải câu hỏi gợi ý từ tài liệu PDF.');
  }
  if (!response.ok) {
    throw new ChatApiError(
      'Không thể tải câu hỏi gợi ý từ tài liệu PDF. Hãy kiểm tra backend và lập chỉ mục PDF.',
      { status: response.status },
    );
  }
  let data;
  try {
    data = await response.json();
  } catch (error) {
    if (error?.name === 'AbortError') throw error;
    throw new ChatApiError('Danh sách câu hỏi gợi ý từ máy chủ không hợp lệ.');
  }
  if (!data || !Array.isArray(data.suggestions)) {
    throw new ChatApiError('Danh sách câu hỏi gợi ý từ máy chủ không hợp lệ.');
  }
  const suggestions = data.suggestions.map(item => {
    if (!item || typeof item.document_id !== 'string' || typeof item.title !== 'string' ||
        typeof item.question !== 'string' || !item.question.trim() ||
        !Number.isInteger(item.page_count) || item.page_count < 0 ||
        !(item.topic == null || typeof item.topic === 'string') ||
        !(item.language == null || typeof item.language === 'string')) {
      throw new ChatApiError('Danh sách câu hỏi gợi ý từ máy chủ không hợp lệ.');
    }
    return {
      documentId: item.document_id,
      title: item.title,
      question: item.question,
      topic: item.topic,
      language: item.language,
      pageCount: item.page_count,
    };
  });
  return suggestions;
}

export function safeSourceUrl(value) {
  try {
    const url = new URL(value);
    return ['http:', 'https:'].includes(url.protocol) && !url.username && !url.password ? url.href : null;
  } catch { return null; }
}

// The catalog changes slowly and the backend caches it for 30 s. Remembering it
// in the tab avoids a second GET when React StrictMode mounts the page twice.
const MODEL_CATALOG_TTL_MS = 30_000;
let modelCatalogCache = null;
let modelCatalogInFlight = null;

export function resetChatModelsCache() {
  modelCatalogCache = null;
  modelCatalogInFlight = null;
}

export async function fetchChatModels({
  signal, fetchImpl = globalThis.fetch,
  baseUrl = import.meta.env?.VITE_API_BASE_URL || 'http://127.0.0.1:8000',
} = {}) {
  const useCache = fetchImpl === globalThis.fetch;
  if (useCache && modelCatalogCache && modelCatalogCache.baseUrl === baseUrl
    && Date.now() - modelCatalogCache.at < MODEL_CATALOG_TTL_MS) {
    return modelCatalogCache.value;
  }
  if (useCache && modelCatalogInFlight && modelCatalogInFlight.baseUrl === baseUrl) {
    return modelCatalogInFlight.promise;
  }
  const pending = loadChatModels({ signal, fetchImpl, baseUrl, useCache });
  if (useCache) {
    modelCatalogInFlight = { baseUrl, promise: pending };
    pending.catch(() => {
      if (modelCatalogInFlight?.promise === pending) modelCatalogInFlight = null;
    });
  }
  return pending;
}

async function loadChatModels({ signal, fetchImpl, baseUrl, useCache }) {
  let response;
  try {
    response = await fetchImpl(`${baseUrl.replace(/\/+$/, '')}/api/models`, {
      method: 'GET', headers: { Accept: 'application/json' }, signal, credentials: 'omit',
    });
  } catch (error) {
    if (error?.name === 'AbortError') throw error;
    throw new ChatApiError('Không thể tải danh sách mô hình. Vui lòng kiểm tra máy chủ.');
  }
  if (!response.ok) {
    const message = response.status === 404
      ? 'Backend chưa có API danh sách mô hình. Hãy khởi động lại backend để nạp phiên bản mới.'
      : 'Không thể tải danh sách mô hình. Vui lòng kiểm tra backend và thử lại.';
    throw new ChatApiError(message, { status: response.status });
  }
  let data;
  try {
    data = await response.json();
  } catch (error) {
    if (error?.name === 'AbortError') throw error;
    throw new ChatApiError('Danh sách mô hình từ máy chủ không hợp lệ.');
  }
  if (!data || !Array.isArray(data.models) || typeof data.default_model_id !== 'string') {
    throw new ChatApiError('Danh sách mô hình từ máy chủ không hợp lệ.');
  }
  const models = data.models
    .filter(item => item && typeof item.id === 'string' && typeof item.name === 'string' &&
      ['gemini', 'ollama'].includes(item.provider) && typeof item.available === 'boolean')
    .map(item => ({
      id: item.id,
      name: item.name,
      provider: item.provider,
      available: item.available,
      reason: typeof item.reason === 'string' ? item.reason : null,
    }));
  if (!models.length || !models.some(item => item.id === data.default_model_id)) {
    throw new ChatApiError('Danh sách mô hình từ máy chủ không hợp lệ.');
  }
  const catalog = { models, defaultModelId: data.default_model_id };
  if (useCache) {
    modelCatalogCache = { baseUrl, at: Date.now(), value: catalog };
    modelCatalogInFlight = null;
  }
  return catalog;
}

export async function sendMessage(message, {
  modelId = null, conversationId = null, sourceDocumentId = null,
  signal, fetchImpl = globalThis.fetch,
  baseUrl = import.meta.env?.VITE_API_BASE_URL || 'http://127.0.0.1:8000',
} = {}) {
  if (typeof message !== 'string' || !message.trim()) {
    throw new ChatApiError(statusMessages[422], { status: 422 });
  }
  let response;
  try {
    const payload = { message: message.trim() };
    if (typeof modelId === 'string' && modelId.trim()) {
      payload.model_id = modelId.trim();
    }
    if (typeof conversationId === 'string' && uuidPattern.test(conversationId)) {
      payload.conversation_id = conversationId;
    }
    if (typeof sourceDocumentId === 'string' && sourceDocumentId.trim() &&
        sourceDocumentId.length <= 200) {
      payload.source_document_id = sourceDocumentId.trim();
    }
    response = await fetchImpl(`${baseUrl.replace(/\/+$/, '')}/api/chat`, {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload), signal,
      credentials: 'omit',
    });
  } catch (error) {
    if (error?.name === 'AbortError') throw error;
    throw new ChatApiError('Không thể kết nối máy chủ. Vui lòng kiểm tra kết nối và thử lại.');
  }
  const id = response.headers.get('X-Request-ID');
  const requestId = typeof id === 'string' && /^[a-f0-9-]{36}$/i.test(id) ? id : null;
  let data;
  try { data = await response.json(); } catch (error) {
    if (error?.name === 'AbortError') throw error;
    data = null;
  }
  if (!response.ok) {
    throw new ChatApiError(safeDetails.has(data?.detail) ? data.detail :
      statusMessages[response.status] || 'Không thể xử lý yêu cầu. Vui lòng thử lại sau.',
    { status: response.status, requestId });
  }
  if (!data || typeof data.answer !== 'string' || !data.answer.trim() ||
      !routes.has(data.route) || !['gemini', 'ollama', null].includes(data.provider) ||
      !(data.model == null || typeof data.model === 'string') ||
      !Number.isFinite(data.response_time_ms) || data.response_time_ms < 0 || !Array.isArray(data.sources)) {
    throw new ChatApiError('Phản hồi máy chủ không hợp lệ. Vui lòng thử lại.', { requestId });
  }
  const fields = ['document_id', 'title', 'source_url', 'provenance_type', 'publisher', 'issuer', 'year', 'audience', 'region', 'version', 'effective_date'];
  const sources = data.sources.map(source => {
    if (!source || typeof source !== 'object') return {};
    const clean = Object.fromEntries(fields.map(field => [field, typeof source[field] === 'string' ? source[field] : null]));
    clean.page_number = Number.isInteger(source.page_number) && source.page_number > 0 ? source.page_number : null;
    clean.page_end = Number.isInteger(source.page_end) && source.page_end >= (clean.page_number || 0)
      ? source.page_end : null;
    return clean;
  });
  const policyGroup = typeof data.policy_group === 'string' && data.policy_group.trim()
    ? data.policy_group.trim() : null;
  const riskLevel = ['low', 'medium', 'high', 'critical'].includes(data.risk_level)
    ? data.risk_level : null;
  const disclaimer = typeof data.disclaimer === 'string' && data.disclaimer.trim()
    ? data.disclaimer.trim() : null;
  const returnedConversationId = typeof data.conversation_id === 'string' && uuidPattern.test(data.conversation_id)
    ? data.conversation_id : null;
  return { answer: data.answer, route: data.route, provider: data.provider, model: data.model || null,
    responseTime: data.response_time_ms, sources, requestId,
    conversationId: returnedConversationId,
    policyGroup, riskLevel, disclaimer, toolUsed: data.tool_used === true };
}

function conversationSummary(item) {
  if (!item || typeof item.id !== 'string' || !uuidPattern.test(item.id) ||
      typeof item.title !== 'string' || !item.title.trim() ||
      typeof item.created_at !== 'string' || typeof item.updated_at !== 'string' ||
      !Number.isInteger(item.message_count) || item.message_count < 0) {
    throw new ChatApiError('Lịch sử trò chuyện từ máy chủ không hợp lệ.');
  }
  return { id: item.id, title: item.title, createdAt: item.created_at, updatedAt: item.updated_at, messageCount: item.message_count };
}

function conversationMessage(item) {
  if (!item || !Number.isInteger(item.id) || item.id < 1 ||
      !['user', 'assistant'].includes(item.role) || typeof item.content !== 'string' ||
      typeof item.created_at !== 'string') {
    throw new ChatApiError('Lịch sử trò chuyện từ máy chủ không hợp lệ.');
  }
  const response = item.response && typeof item.response === 'object' ? item.response : null;
  return { id: `saved-${item.id}`, role: item.role, content: item.content, createdAt: item.created_at,
    status: 'success', route: response?.route, sources: Array.isArray(response?.sources) ? response.sources : [],
    provider: response?.provider ?? null, model: response?.model ?? null,
    responseTime: Number.isFinite(response?.response_time_ms) ? response.response_time_ms : null,
    policyGroup: response?.policy_group ?? null, riskLevel: response?.risk_level ?? null,
    disclaimer: response?.disclaimer ?? null, toolUsed: response?.tool_used === true };
}

async function getJson(path, { signal, fetchImpl, baseUrl }) {
  let response;
  try {
    response = await fetchImpl(`${baseUrl.replace(/\/+$/, '')}${path}`, {
      method: 'GET', headers: { Accept: 'application/json' }, signal, credentials: 'omit',
      cache: 'no-store',
    });
  } catch (error) {
    if (error?.name === 'AbortError') throw error;
    throw new ChatApiError('Không thể tải lịch sử trò chuyện. Vui lòng thử lại sau.');
  }
  let data;
  try { data = await response.json(); } catch { data = null; }
  if (!response.ok) {
    throw new ChatApiError(response.status === 404 ? 'Cuộc trò chuyện không còn tồn tại.' :
      'Không thể tải lịch sử trò chuyện. Vui lòng thử lại sau.', { status: response.status });
  }
  return data;
}

export async function fetchConversations({
  signal, fetchImpl = globalThis.fetch,
  baseUrl = import.meta.env?.VITE_API_BASE_URL || 'http://127.0.0.1:8000',
} = {}) {
  const data = await getJson('/api/conversations', { signal, fetchImpl, baseUrl });
  if (!Array.isArray(data)) throw new ChatApiError('Lịch sử trò chuyện từ máy chủ không hợp lệ.');
  return data.map(conversationSummary);
}

export async function renameConversation(conversationId, title, {
  signal, fetchImpl = globalThis.fetch,
  baseUrl = import.meta.env?.VITE_API_BASE_URL || 'http://127.0.0.1:8000',
} = {}) {
  if (typeof conversationId !== 'string' || !uuidPattern.test(conversationId)) {
    throw new ChatApiError('ID cuộc trò chuyện không hợp lệ.');
  }
  const cleanTitle = typeof title === 'string' ? title.trim().replace(/\s+/g, ' ') : '';
  if (!cleanTitle) {
    throw new ChatApiError('Tên cuộc trò chuyện không được để trống.', { status: 422 });
  }
  if (Array.from(cleanTitle).length > 100) {
    throw new ChatApiError('Tên cuộc trò chuyện không được vượt quá 100 ký tự.', { status: 422 });
  }
  let response;
  try {
    response = await fetchImpl(`${baseUrl.replace(/\/+$/, '')}/api/conversations/${conversationId}`, {
      method: 'PATCH',
      headers: { 'Content-Type': 'application/json', Accept: 'application/json' },
      body: JSON.stringify({ title: cleanTitle }), signal, credentials: 'omit',
      cache: 'no-store',
    });
  } catch (error) {
    if (error?.name === 'AbortError') throw error;
    throw new ChatApiError('Không thể kết nối máy chủ. Vui lòng kiểm tra kết nối và thử lại.');
  }
  let data;
  try { data = await response.json(); } catch (error) {
    if (error?.name === 'AbortError') throw error;
    data = null;
  }
  if (!response.ok) {
    throw new ChatApiError(response.status === 404
      ? 'Cuộc trò chuyện không còn tồn tại.'
      : 'Không thể đổi tên cuộc trò chuyện. Vui lòng thử lại sau.',
    { status: response.status });
  }
  return conversationSummary(data);
}

export async function deleteConversation(conversationId, {
  signal, fetchImpl = globalThis.fetch,
  baseUrl = import.meta.env?.VITE_API_BASE_URL || 'http://127.0.0.1:8000',
} = {}) {
  if (typeof conversationId !== 'string' || !uuidPattern.test(conversationId)) {
    throw new ChatApiError('ID cuộc trò chuyện không hợp lệ.');
  }
  let response;
  try {
    response = await fetchImpl(`${baseUrl.replace(/\/+$/, '')}/api/conversations/${conversationId}`, {
      method: 'DELETE', headers: { Accept: 'application/json' }, signal,
      credentials: 'omit', cache: 'no-store',
    });
  } catch (error) {
    if (error?.name === 'AbortError') throw error;
    throw new ChatApiError('Không thể kết nối máy chủ. Vui lòng kiểm tra kết nối và thử lại.');
  }
  if (!response.ok) {
    throw new ChatApiError(response.status === 404
      ? 'Cuộc trò chuyện không còn tồn tại.'
      : 'Không thể xóa cuộc trò chuyện. Vui lòng thử lại sau.',
    { status: response.status });
  }
}

export async function clearConversations({
  signal, fetchImpl = globalThis.fetch,
  baseUrl = import.meta.env?.VITE_API_BASE_URL || 'http://127.0.0.1:8000',
} = {}) {
  let response;
  try {
    response = await fetchImpl(`${baseUrl.replace(/\/+$/, '')}/api/conversations`, {
      method: 'DELETE', headers: { Accept: 'application/json' }, signal,
      credentials: 'omit', cache: 'no-store',
    });
  } catch (error) {
    if (error?.name === 'AbortError') throw error;
    throw new ChatApiError('Không thể kết nối máy chủ. Vui lòng kiểm tra kết nối và thử lại.');
  }
  if (!response.ok) {
    throw new ChatApiError('Không thể xóa lịch sử trò chuyện. Vui lòng thử lại sau.',
      { status: response.status });
  }
}

export async function fetchConversation(conversationId, {
  signal, fetchImpl = globalThis.fetch,
  baseUrl = import.meta.env?.VITE_API_BASE_URL || 'http://127.0.0.1:8000',
} = {}) {
  if (typeof conversationId !== 'string' || !uuidPattern.test(conversationId)) {
    throw new ChatApiError('ID cuộc trò chuyện không hợp lệ.');
  }
  const data = await getJson(`/api/conversations/${conversationId}`, { signal, fetchImpl, baseUrl });
  const summary = conversationSummary(data);
  if (!Array.isArray(data.messages)) throw new ChatApiError('Lịch sử trò chuyện từ máy chủ không hợp lệ.');
  return { ...summary, messages: data.messages.map(conversationMessage) };
}
