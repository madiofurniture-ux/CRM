import api from "@/lib/api";

/**
 * The one way a type-to-search box asks the server who someone is (GET /customers/search and the phone lookups),
 * docs/PHONE_NUMBERS.md "Searching as you type".
 *
 * - Latest answer only: typing "9885", pausing, then finishing "9885216977" sends two searches. The shorter one is
 *   slower (many more matches), so its answer used to arrive last and replace the right list. Each new search now
 *   cancels the one before it, and an answer that still arrives for an older search is dropped.
 * - Quiet: a search never brings up the full-screen loader over the form (lib/api.js `background`); the box shows
 *   its own "Searching…" instead.
 * - Not too early: a number is looked up from 4 digits (the server can't match a phone on fewer), a name from 2
 *   letters.
 */
export const PHONE_MIN_DIGITS = 4;
export const NAME_MIN_CHARS = 2;

const looksLikePhone = (q) => /^[+\d][\d\s()-]*$/.test(q);

export function searchReady(raw) {
  const q = String(raw || "").trim();
  if (!q) return false;
  if (looksLikePhone(q)) return q.replace(/\D/g, "").length >= PHONE_MIN_DIGITS;
  return q.length >= NAME_MIN_CHARS;
}

export function peopleSearchUrl(q, { includeWalkIns = false } = {}) {
  return `/customers/search?q=${encodeURIComponent(String(q || "").trim())}${includeWalkIns ? "&include_walkins=true" : ""}`;
}

/**
 * A search box's own request line: `run(url, config)` resolves with `{ data, stale: false }` for the newest request,
 * `{ data: null, stale: true }` for any request a newer one has overtaken (the caller ignores it). `cancel()` drops
 * whatever is on its way (closing the form, clearing the box).
 */
export function latestOnly() {
  let seq = 0;
  let controller = null;
  const cancel = () => {
    seq += 1;
    if (controller) controller.abort();
    controller = null;
  };
  const run = async (url, config = {}) => {
    cancel();
    const mine = seq;
    const ctl = typeof AbortController === "function" ? new AbortController() : null;
    controller = ctl;
    try {
      const res = await api.get(url, { ...config, background: true, ...(ctl ? { signal: ctl.signal } : {}) });
      if (mine !== seq) return { data: null, stale: true };
      return { data: res?.data, stale: false };
    } catch (e) {
      if (mine !== seq) return { data: null, stale: true };
      throw e;
    } finally {
      if (controller === ctl) controller = null;
    }
  };
  return { run, cancel };
}
