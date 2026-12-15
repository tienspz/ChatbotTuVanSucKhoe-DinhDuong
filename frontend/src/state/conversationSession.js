const ACTIVE_CONVERSATION_KEY = 'hn-active-conversation';
const UUID_PATTERN = /^[a-f0-9]{8}-[a-f0-9]{4}-[1-5][a-f0-9]{3}-[89ab][a-f0-9]{3}-[a-f0-9]{12}$/i;

export function readActiveConversation(storage) {
  try {
    const identifier = (storage ?? globalThis.sessionStorage).getItem(ACTIVE_CONVERSATION_KEY);
    return typeof identifier === 'string' && UUID_PATTERN.test(identifier) ? identifier : '';
  } catch {
    return '';
  }
}

export function persistActiveConversation(identifier, storage) {
  try {
    const target = storage ?? globalThis.sessionStorage;
    if (typeof identifier === 'string' && UUID_PATTERN.test(identifier)) {
      target.setItem(ACTIVE_CONVERSATION_KEY, identifier);
    } else {
      target.removeItem(ACTIVE_CONVERSATION_KEY);
    }
  } catch {
    // Conversation history is still available from the sidebar if storage is unavailable.
  }
}
