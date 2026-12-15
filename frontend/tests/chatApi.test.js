import test from 'node:test';
import assert from 'node:assert/strict';
import { ChatApiError, clearConversations, deleteConversation, fetchChatModels, fetchChatSuggestions, fetchConversation, fetchConversations, renameConversation, safeSourceUrl, sendMessage } from '../src/api/chatApi.js';

const requestId = '3812a519-0131-40ec-a822-a41c908f922f';
const result = { answer: 'Gạo tẻ cung cấp 344 kcal trên 100 g [Nguồn 1].', route: 'RAG_HEALTH', provider: 'gemini', response_time_ms: 3400,
  sources: [{ title: 'Hướng dẫn dinh dưỡng', document_id: 'nutrition-guide', page_number: 7, source_url: 'https://example.org/nutrition-guide', provenance_type: 'unverified', publisher: 'Bộ Y tế', audience: 'Người trưởng thành', region: 'Việt Nam' }] };
const respond = (body, status = 200) => async () => new Response(JSON.stringify(body), { status, headers: { 'X-Request-ID': requestId } });

test('sends only trimmed Vietnamese message to configurable FastAPI URL', async () => {
  let captured;
  const signal = new AbortController().signal;
  const answer = await sendMessage('  Gạo tẻ có bao nhiêu kcal?  ', { baseUrl: 'http://localhost:8000/', signal,
    fetchImpl: async (url, init) => { captured = { url, init }; return respond(result)(); } });
  assert.equal(captured.url, 'http://localhost:8000/api/chat');
  assert.deepEqual(JSON.parse(captured.init.body), { message: 'Gạo tẻ có bao nhiêu kcal?' });
  assert.equal(captured.init.credentials, 'omit');
  assert.equal(captured.init.signal, signal);
  assert.equal(answer.requestId, requestId);
  assert.equal(answer.sources[0].page_number, 7);
  assert.equal(answer.sources[0].publisher, 'Bộ Y tế');
  assert.equal(answer.sources[0].audience, 'Người trưởng thành');
  assert.equal(answer.sources[0].region, 'Việt Nam');
  assert.equal(answer.sources[0].program, undefined);
  assert.equal(answer.sources[0].cohort, undefined);
});
test('sends the selected model with the chat request', async () => {
  let captured;
  await sendMessage('Q', {
    modelId: 'ollama:llama3.2:3b',
    fetchImpl: async (url, init) => { captured = { url, init }; return respond(result)(); },
  });
  assert.deepEqual(JSON.parse(captured.init.body), { message: 'Q', model_id: 'ollama:llama3.2:3b' });
});
test('sends a valid saved conversation ID with the chat request', async () => {
  let captured;
  await sendMessage('Q', {
    conversationId: requestId,
    fetchImpl: async (url, init) => { captured = { url, init }; return respond({ ...result, conversation_id: requestId })(); },
  });
  assert.deepEqual(JSON.parse(captured.init.body), { message: 'Q', conversation_id: requestId });
});
test('sends the selected PDF document ID with the chat request', async () => {
  let captured;
  await sendMessage('Q', {
    sourceDocumentId: 'selected-pdf',
    fetchImpl: async (url, init) => { captured = { url, init }; return respond(result)(); },
  });
  assert.deepEqual(JSON.parse(captured.init.body), {
    message: 'Q',
    source_document_id: 'selected-pdf',
  });
});
test('structured response preserves null provider and removes diagnostics', async () => {
  const answer = await sendMessage('Q', { fetchImpl: respond({ ...result, route: 'STRUCTURED_BMI', provider: null, debug: { prompt: 'private' } }) });
  assert.equal(answer.provider, null);
  assert.equal(answer.debug, undefined);
});
test('empty input never invokes fetch', async () => {
  let called = false;
  await assert.rejects(sendMessage(' \n ', { fetchImpl: () => { called = true; } }), ChatApiError);
  assert.equal(called, false);
});
for (const status of [422, 429, 503, 504, 500, 502]) {
  test(`HTTP ${status} never renders untrusted error payload`, async () => {
    await assert.rejects(sendMessage('Q', { fetchImpl: respond({ detail: 'Lỗi API key=secret C:\\private Traceback' }, status) }), error => {
      assert.equal(error.status, status);
      assert.equal(error.requestId, requestId);
      assert.doesNotMatch(error.message, /secret|Traceback|private/);
      return true;
    });
  });
}
test('uses known safe Vietnamese backend detail', async () => {
  const detail = 'Hệ thống AI đang tạm thời bận. Vui lòng thử lại sau.';
  await assert.rejects(sendMessage('Q', { fetchImpl: respond({ detail }, 503) }), error => error.message === detail);
});
test('network and invalid JSON fail safely', async () => {
  await assert.rejects(sendMessage('Q', { fetchImpl: async () => { throw Error('secret'); } }), error => error instanceof ChatApiError && !error.message.includes('secret'));
  await assert.rejects(sendMessage('Q', { fetchImpl: async () => new Response('Traceback secret', { status: 500 }) }), error => error instanceof ChatApiError && !error.message.includes('secret'));
});
test('malformed success response is rejected', async () => {
  await assert.rejects(sendMessage('Q', { fetchImpl: respond({ ...result, provider: 'unknown' }) }), ChatApiError);
  await assert.rejects(sendMessage('Q', { fetchImpl: respond({ ...result, sources: null }) }), ChatApiError);
  await assert.rejects(sendMessage('Q', { fetchImpl: respond({ ...result, route: 'RAG_UNKNOWN' }) }), ChatApiError);
});
test('conversation-context recall route is accepted', async () => {
  const answer = await sendMessage('Mai dị ứng với gì?', {
    fetchImpl: respond({
      ...result,
      answer: 'Theo thông tin bạn đã cung cấp, Mai dị ứng đậu phộng.',
      route: 'CONVERSATION_CONTEXT',
      sources: [],
    }),
  });
  assert.equal(answer.route, 'CONVERSATION_CONTEXT');
});
test('abort stays distinct from provider errors', async () => {
  const controller = new AbortController(); controller.abort();
  await assert.rejects(sendMessage('Q', { signal: controller.signal, fetchImpl: async (_, { signal }) => signal.throwIfAborted() }), error => error.name === 'AbortError');
});
test('source links allow http(s) only and never manufacture missing links', () => {
  for (const input of [null, '', 'javascript:alert(1)', 'data:text/html,test', 'file:///private', '/internal', 'https://user:secret@example.org']) assert.equal(safeSourceUrl(input), null);
  assert.equal(safeSourceUrl('https://example.org/regulation'), 'https://example.org/regulation');
});
test('chat models are fetched and sanitized for the selector', async () => {
  let captured;
  const catalog = await fetchChatModels({
    baseUrl: 'http://localhost:8000/',
    fetchImpl: async (url, init) => {
      captured = { url, init };
      return new Response(JSON.stringify({
        default_model_id: 'gemini:gemini-4-hydrogen',
        models: [
          { id: 'gemini:gemini-4-hydrogen', name: 'Gemini · gemini-4-hydrogen', provider: 'gemini', available: true },
          { id: 'ollama:qwen3:4b', name: 'Ollama · qwen3:4b', provider: 'ollama', available: false, reason: 'Chưa cài' },
          { id: 'invalid', name: 'Invalid', provider: 'unknown', available: true },
        ],
      }), { status: 200 });
    },
  });
  assert.equal(captured.url, 'http://localhost:8000/api/models');
  assert.equal(captured.init.method, 'GET');
  assert.equal(captured.init.credentials, 'omit');
  assert.equal(catalog.defaultModelId, 'gemini:gemini-4-hydrogen');
  assert.deepEqual(catalog.models.map(model => model.id), [
    'gemini:gemini-4-hydrogen', 'ollama:qwen3:4b',
  ]);
});
test('chat model catalog reports connection and invalid-response errors', async () => {
  await assert.rejects(fetchChatModels({ fetchImpl: async () => { throw Error('secret'); } }),
    error => error instanceof ChatApiError && !error.message.includes('secret'));
  await assert.rejects(
    fetchChatModels({ fetchImpl: async () => new Response('{}', { status: 404 }) }),
    error => error instanceof ChatApiError && /khởi động lại backend/i.test(error.message) && error.status === 404,
  );
  await assert.rejects(fetchChatModels({ fetchImpl: async () => new Response('{}', { status: 200 }) }),
    ChatApiError);
});
test('fetches PDF suggestions from the indexed-document API', async () => {
  let captured;
  const suggestions = await fetchChatSuggestions({
    baseUrl: 'http://localhost:8000/',
    fetchImpl: async (url, init) => {
      captured = { url, init };
      return new Response(JSON.stringify({
        suggestions: [{
          document_id: 'pdf-1',
          title: 'Hướng dẫn an toàn thực phẩm',
          question: 'Tóm tắt tài liệu.',
          topic: 'food_safety',
          language: 'vi',
          page_count: 5,
        }],
      }), { status: 200 });
    },
  });
  assert.equal(captured.url, 'http://localhost:8000/api/chat/suggestions');
  assert.equal(captured.init.method, 'GET');
  assert.equal(captured.init.credentials, 'omit');
  assert.deepEqual(suggestions, [{
    documentId: 'pdf-1',
    title: 'Hướng dẫn an toàn thực phẩm',
    question: 'Tóm tắt tài liệu.',
    topic: 'food_safety',
    language: 'vi',
    pageCount: 5,
  }]);
});
test('PDF suggestions surface connection and malformed-response errors safely', async () => {
  await assert.rejects(
    fetchChatSuggestions({ fetchImpl: async () => { throw Error('private'); } }),
    error => error instanceof ChatApiError && !error.message.includes('private'),
  );
  await assert.rejects(
    fetchChatSuggestions({ fetchImpl: async () => new Response('{}', { status: 200 }) }),
    ChatApiError,
  );
});
test('abort while reading response body remains cancellation', async () => {
  await assert.rejects(sendMessage('Q', { fetchImpl: async () => ({
    headers: new Headers(), ok: true,
    json: async () => { throw new DOMException('Cancelled', 'AbortError'); },
  }) }), error => error.name === 'AbortError');
});
test('loads persisted conversation summaries and messages', async () => {
  const summary = { id: requestId, title: 'Câu hỏi đầu', created_at: '2026-01-01T00:00:00+00:00', updated_at: '2026-01-01T00:01:00+00:00', message_count: 2 };
  const conversations = await fetchConversations({
    fetchImpl: async url => new Response(JSON.stringify([summary]), { status: 200 }),
  });
  assert.equal(conversations[0].id, requestId);

  const conversation = await fetchConversation(requestId, {
    fetchImpl: async url => new Response(JSON.stringify({ ...summary, messages: [
      { id: 1, role: 'user', content: 'Câu hỏi đầu', created_at: '2026-01-01T00:00:00+00:00' },
      { id: 2, role: 'assistant', content: result.answer, created_at: '2026-01-01T00:01:00+00:00', response: result },
    ] }), { status: 200 }),
  });
  assert.equal(conversation.messages[1].model, null);
  assert.equal(conversation.messages[1].route, 'RAG_HEALTH');
});

test('renames a saved conversation with PATCH and no browser cache', async () => {
  let captured;
  const summary = { id: requestId, title: 'Tên mới', created_at: '2026-01-01T00:00:00+00:00', updated_at: '2026-01-01T00:01:00+00:00', message_count: 2 };
  const renamed = await renameConversation(requestId, '  Tên   mới  ', {
    baseUrl: 'http://localhost:8000/',
    fetchImpl: async (url, init) => {
      captured = { url, init };
      return new Response(JSON.stringify(summary), { status: 200 });
    },
  });
  assert.equal(captured.url, `http://localhost:8000/api/conversations/${requestId}`);
  assert.equal(captured.init.method, 'PATCH');
  assert.deepEqual(JSON.parse(captured.init.body), { title: 'Tên mới' });
  assert.equal(captured.init.cache, 'no-store');
  assert.equal(renamed.title, 'Tên mới');
  assert.equal(renamed.messageCount, 2);
});

test('rename validates the id and title before calling fetch', async () => {
  let called = false;
  const fetchImpl = async () => { called = true; };
  await assert.rejects(renameConversation(requestId, '   ', { fetchImpl }),
    error => error instanceof ChatApiError && error.status === 422);
  await assert.rejects(renameConversation(requestId, 'x'.repeat(101), { fetchImpl }), ChatApiError);
  await assert.rejects(renameConversation('bad-id', 'Tên hợp lệ', { fetchImpl }), ChatApiError);
  assert.equal(called, false);
});

test('deletes a conversation with DELETE and reports safe errors', async () => {
  let captured;
  await deleteConversation(requestId, {
    fetchImpl: async (url, init) => {
      captured = { url, init };
      return new Response(null, { status: 204 });
    },
  });
  assert.equal(captured.url, `http://127.0.0.1:8000/api/conversations/${requestId}`);
  assert.equal(captured.init.method, 'DELETE');
  assert.equal(captured.init.cache, 'no-store');
  await assert.rejects(
    deleteConversation(requestId, { fetchImpl: async () => new Response('{}', { status: 503 }) }),
    error => error instanceof ChatApiError && error.status === 503 && !error.message.includes('secret'),
  );
  await assert.rejects(
    deleteConversation(requestId, { fetchImpl: async () => new Response('{}', { status: 404 }) }),
    error => error instanceof ChatApiError && /không còn tồn tại/i.test(error.message),
  );
});

test('clears all saved conversations with DELETE and reports safe errors', async () => {
  let captured;
  await clearConversations({
    baseUrl: 'http://localhost:8000/',
    fetchImpl: async (url, init) => {
      captured = { url, init };
      return new Response(null, { status: 204 });
    },
  });
  assert.equal(captured.url, 'http://localhost:8000/api/conversations');
  assert.equal(captured.init.method, 'DELETE');
  assert.equal(captured.init.cache, 'no-store');
  await assert.rejects(
    clearConversations({ fetchImpl: async () => new Response('{}', { status: 503 }) }),
    error => error instanceof ChatApiError && error.status === 503,
  );
});

test('conversation list requests bypass the browser cache', async () => {
  let captured;
  await fetchConversations({
    fetchImpl: async (url, init) => {
      captured = init;
      return new Response(JSON.stringify([]), { status: 200 });
    },
  });
  assert.equal(captured.cache, 'no-store');
});

test('keeps optional page_end, issuer and year while dropping invalid page_end', async () => {
  const payload = {
    ...result,
    sources: [
      { title: 'Hướng dẫn', document_id: 'doc-1', page_number: 12, page_end: 13,
        provenance_type: 'official_document', issuer: 'Bộ Y tế', year: '2024' },
      { title: 'Báo cáo', document_id: 'doc-2', page_number: 5, page_end: 3,
        provenance_type: 'scientific_review' },
    ],
  };

  const answer = await sendMessage('Câu hỏi', { fetchImpl: respond(payload) });

  assert.equal(answer.sources[0].page_end, 13);
  assert.equal(answer.sources[0].issuer, 'Bộ Y tế');
  assert.equal(answer.sources[0].year, '2024');
  assert.equal(answer.sources[1].page_end, null);
});
