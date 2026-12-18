import { matchPages } from "@/lib/apps";
import { recordUse } from "@/lib/menuUse";

/**
 * Menu search (docs/NAVIGATION.md "Menu search"): find any page you can open by typing part of its name, or a word
 * people use for it ("GRN", "petty", "e-way", "salary"), and see the pages you opened last.
 * Works on the groups a shell already shows (only pages the person may open), so it never offers a page they can't use.
 * Salesforce's App Launcher and Dynamics 365's site-map search do the same: search the menu, not the records.
 */

/** `groups` [{label, items:[{id,label,to}]}] -> up to `limit` hits [{...item, group}], best match first. */
export function searchMenu(groups, term, limit = 8) {
  const seen = new Set();
  const all = [];
  (groups || []).forEach((g) => (g.items || []).forEach((i) => {
    if (!i || seen.has(i.id)) return;
    seen.add(i.id);
    all.push({ ...i, group: g.label || "" });
  }));
  return matchPages(all, term, limit);
}

const RECENT_KEY = "madio.nav.recent";
const RECENT_MAX = 6;

export function recentIds() {
  try {
    const v = JSON.parse(window.localStorage.getItem(RECENT_KEY) || "[]");
    return Array.isArray(v) ? v.filter((x) => typeof x === "string").slice(0, RECENT_MAX) : [];
  } catch { return []; }
}

/** Remember that page `id` was opened (newest first, no repeats). Home is not worth listing. */
export function recordVisit(id) {
  recordUse(id);                                    // for "everyday pages first" (lib/menuUse.js)
  if (!id || id === "dashboard") return;
  try {
    const next = [id, ...recentIds().filter((x) => x !== id)].slice(0, RECENT_MAX);
    window.localStorage.setItem(RECENT_KEY, JSON.stringify(next));
  } catch { /* per-browser convenience only */ }
}

/** The recent pages that are still in `groups` (access can change), newest first. */
export function recentPages(groups) {
  const byId = {};
  (groups || []).forEach((g) => (g.items || []).forEach((i) => { if (i && !byId[i.id]) byId[i.id] = { ...i, group: g.label || "" }; }));
  return recentIds().map((id) => byId[id]).filter(Boolean);
}

/** Event any button can fire to open the "Go to a page" box. */
export const OPEN_JUMPER_EVENT = "madio:open-page-jumper";
export const openPageJumper = () => { try { window.dispatchEvent(new Event(OPEN_JUMPER_EVENT)); } catch { /* no window */ } };

/** True when a key press is typing into a field, so "/" should type and not open the menu search. */
export function isTyping(target) {
  if (!target) return false;
  const tag = (target.tagName || "").toLowerCase();
  return tag === "input" || tag === "textarea" || tag === "select" || Boolean(target.isContentEditable);
}
