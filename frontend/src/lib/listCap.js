// Lists that stopped short (docs/PERFORMANCE.md "Lists that stop short", backend/list_cap.py).
//
// A list read that reached its server limit (3,000 rows for most lists) comes back cut, with the headers
// X-List-Truncated: true and X-List-Limit: <n>. api.js hands every GET answer here, fresh or from its cache, and this
// store keeps which lists were cut on the screen the person is on, so ListCapBanner can say so on the page instead of
// the list quietly ending. A later full answer for the same list clears it. No provider: read with useListCaps().
import { useSyncExternalStore } from "react";

let caps = []; // [{ key, route, limit }]
const listeners = new Set();
const emit = () => { for (const l of listeners) l(); };

// What a list is called on screen, by its API path. Anything else reads as its path ("dw-openings" → "dw openings").
const NAMES = {
  leads: "leads",
  quotes: "quotations",
  visitors: "walk-ins",
  customers: "customers",
  tasks: "tasks",
  inventory: "stock items",
  architects: "architects",
  vendors: "vendors",
  meets: "meetings",
};

const header = (headers, name) => {
  if (!headers) return undefined;
  if (typeof headers.get === "function") return headers.get(name);
  return headers[name.toLowerCase()] ?? headers[name];
};

// One note per address asked for, query included: "/leads?lite=1" answering in full must not clear a cut "/leads".
export const listKey = (url) => String(url || "").replace(/^\/+/, "");

export const listName = (key) => {
  const last = listKey(key).split("?")[0].replace(/\/+$/, "").split("/").pop() || "records";
  return NAMES[last] || last.replace(/[-_]+/g, " ");
};

const currentRoute = () => (typeof window !== "undefined" ? window.location.pathname : "");

/** Called by api.js with every GET answer. */
export function noteListAnswer(url, response) {
  const key = listKey(url);
  if (!key) return;
  const route = currentRoute();
  const cut = String(header(response?.headers, "X-List-Truncated") || "").toLowerCase() === "true";
  // Only the screen the person is on matters: notes from screens they have left are dropped.
  const others = caps.filter((c) => c.route === route && c.key !== key);
  const next = cut ? [...others, { key, route, limit: Number(header(response.headers, "X-List-Limit")) || 0 }] : others;
  const changed = next.length !== caps.length || next.some((c, i) => c.key !== caps[i]?.key || c.limit !== caps[i]?.limit);
  if (!changed) return;
  caps = next;
  emit();
}

export function subscribe(listener) {
  listeners.add(listener);
  return () => listeners.delete(listener);
}

export const getSnapshot = () => caps;

/** The lists cut on `route` (the current path), each as { key, name, limit }, one per list name. */
export function capsFor(route, all = caps) {
  const seen = new Set();
  return all.filter((c) => c.route === route)
    .map((c) => ({ key: c.key, name: listName(c.key), limit: c.limit }))
    .filter((c) => (seen.has(c.name) ? false : seen.add(c.name)));
}

export function useListCaps(route) {
  const all = useSyncExternalStore(subscribe, getSnapshot, getSnapshot);
  return capsFor(route, all);
}

/** Tests only. */
export function _resetListCaps() {
  caps = [];
  emit();
}
