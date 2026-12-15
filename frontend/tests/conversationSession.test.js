import test from 'node:test';
import assert from 'node:assert/strict';
import { persistActiveConversation, readActiveConversation } from '../src/state/conversationSession.js';

const ACTIVE_KEY = 'hn-active-conversation';
const CONVERSATION_ID = '7cb0f8f9-d02e-45e4-b33e-c2a52e6c63d2';

function memoryStorage(initial = []) {
  const values = new Map(initial);
  return {
    getItem(key) { return values.get(key) ?? null; },
    setItem(key, value) { values.set(key, value); },
    removeItem(key) { values.delete(key); },
  };
}

test('restores a valid active conversation from the current browser session', () => {
  const storage = memoryStorage([[ACTIVE_KEY, CONVERSATION_ID]]);

  assert.equal(readActiveConversation(storage), CONVERSATION_ID);
});

test('persists the active conversation and clears it for a new chat', () => {
  const storage = memoryStorage();

  persistActiveConversation(CONVERSATION_ID, storage);
  assert.equal(readActiveConversation(storage), CONVERSATION_ID);

  persistActiveConversation('', storage);
  assert.equal(readActiveConversation(storage), '');
});

test('ignores invalid stored IDs and clears invalid values', () => {
  const storage = memoryStorage([[ACTIVE_KEY, 'not-a-conversation-id']]);

  assert.equal(readActiveConversation(storage), '');
  persistActiveConversation('not-a-conversation-id', storage);
  assert.equal(storage.getItem(ACTIVE_KEY), null);
});

test('storage failures do not prevent a fresh chat', () => {
  const storage = {
    getItem() { throw new Error('storage unavailable'); },
    setItem() { throw new Error('storage unavailable'); },
    removeItem() { throw new Error('storage unavailable'); },
  };

  assert.equal(readActiveConversation(storage), '');
  assert.doesNotThrow(() => persistActiveConversation(CONVERSATION_ID, storage));
  assert.doesNotThrow(() => persistActiveConversation('', storage));
});
