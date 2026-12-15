const ACTIVE_CONVERSATION_KEY = 'hn-active-conversation';

export function clearPersistedActiveConversation(storage) {
  try {
    (storage ?? globalThis.localStorage).removeItem(ACTIVE_CONVERSATION_KEY);
  } catch {
    // The active conversation is session-only; storage may be unavailable.
  }
}
