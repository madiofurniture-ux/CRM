// Small helpers shared by the Architect Studio screens.

/** A readable message from an API failure (detail may be text or {message}). */
export function errText(e, fallback = "Something went wrong. Please try again.") {
  const d = e?.response?.data?.detail;
  if (typeof d === "string" && d) return d;
  if (d && typeof d.message === "string") return d.message;
  if (Array.isArray(d) && d[0]?.msg) return d[0].msg;
  if (!e?.response) return "Can't reach the server. Check the connection and retry.";
  return fallback;
}

export const isConflict = (e) => e?.response?.status === 409;

/** One id per form opening, so a double click or a retry creates one board. */
export function requestId() {
  try {
    if (window.crypto?.randomUUID) return window.crypto.randomUUID();
  } catch { /* fall through */ }
  return `r${Date.now().toString(36)}${Math.random().toString(36).slice(2, 10)}`;
}

// Per-browser conveniences only (never the source of truth); every access is guarded.
export function readLocal(key, fallback) {
  try {
    const v = window.localStorage.getItem(key);
    return v ? JSON.parse(v) : fallback;
  } catch { return fallback; }
}
export function writeLocal(key, value) {
  try { window.localStorage.setItem(key, JSON.stringify(value)); } catch { /* private window etc. */ }
}

export const RECENT_KEY = "studio.recent";
export const ACTIVE_BOARD_KEY = "studio.activeBoard";

export function pushRecent(p) {
  const list = readLocal(RECENT_KEY, []).filter((x) => x.sku !== p.sku);
  list.unshift({ sku: p.sku, name: p.name, division: p.division });
  writeLocal(RECENT_KEY, list.slice(0, 8));
}

export const money = (n) =>
  typeof n === "number" ? `₹${n.toLocaleString("en-IN", { maximumFractionDigits: 0 })}` : "";

export function variantText(v) {
  return ["finish", "colour", "material", "size"].map((k) => v?.[k]).filter(Boolean).join(" · ");
}
