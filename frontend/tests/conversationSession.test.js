import test from 'node:test';
import assert from 'node:assert/strict';
import { clearPersistedActiveConversation } from '../src/state/conversationSession.js';

test('clears the legacy active-conversation cache on startup', () => {
  const values = new Map([['hn-active-conversation', 'stale-conversation-id']]);
  const storage = {
    removeItem(key) {
      values.delete(key);
    },
  };

  clearPersistedActiveConversation(storage);

  assert.equal(values.has('hn-active-conversation'), false);
});

test('continues with a new chat when browser storage is unavailable', () => {
  const storage = {
    removeItem() {
      throw new Error('storage is unavailable');
    },
  };

  assert.doesNotThrow(() => clearPersistedActiveConversation(storage));
});
