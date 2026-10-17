/** One id per user action, reused when that action is retried, so the server can save it once (payments, timeline entries). */
export const newRequestId = () => globalThis.crypto?.randomUUID?.() || `${Date.now()}-${Math.random().toString(36).slice(2)}`;
