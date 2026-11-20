import { useCallback, useEffect, useMemo, useState } from "react";
import api from "@/lib/api";
import usePersistedState from "@/hooks/usePersistedState";

/**
 * Lightning-style list views for one list page (docs/LIST_VIEWS.md).
 *
 *   const lv = useListViews("leads", BUILTINS);
 *   lv.current          // the chosen view: a built-in ({ id, label, builtin: true, scope }) or a saved one
 *   lv.views            // saved views this person can pick: their own + the ones an admin shared
 *   lv.recentIds        // record ids this person opened lately, newest first ("Recently viewed")
 *   lv.markViewed(id)   // call when a record is opened
 *   lv.toApply          // a view the page must replay into its filters, then call lv.applied(): the remembered saved
 *                       // view once it has loaded (its custom-field filters aren't kept per browser), or "All …" after
 *                       // the chosen view was deleted
 *
 * A saved view's `filters` is the page's own snapshot (see `snapshotKey`), replayed as-is; `scope` inside it says
 * which built-in it started from (recent / mine_open / all …). The chosen view is remembered per browser.
 */
export default function useListViews(entity, builtins) {
  const [views, setViews] = useState([]);
  const [recentIds, setRecentIds] = useState([]);
  const [toApply, setToApply] = useState(null);
  const [restored, setRestored] = useState(false);
  const [currentId, setCurrentId] = usePersistedState(`${entity}.listView`, builtins[builtins.length - 1]?.id || "all");   // first visit: "All …", as before

  const load = useCallback(() => {
    api.get(`/saved-views?entity=${encodeURIComponent(entity)}`, { skipCache: true })
      .then(({ data }) => { setViews(Array.isArray(data) ? data : []); setViewsLoaded(true); })   // a failed load restores nothing
      .catch(() => setViews([]));
    api.get(`/recent-views?entity=${encodeURIComponent(entity)}`, { skipCache: true })
      .then(({ data }) => setRecentIds(Array.isArray(data) ? data.map((r) => r.record_id) : []))
      .catch(() => setRecentIds([]));
  }, [entity]);
  useEffect(() => { load(); }, [load]);

  const fallback = builtins[builtins.length - 1];
  // Once the saved views arrive, replay the remembered one (or fall back to "All …" if it's gone).
  const [viewsLoaded, setViewsLoaded] = useState(false);
  useEffect(() => {
    if (!viewsLoaded || restored) return;
    setRestored(true);
    if (builtins.some((x) => x.id === currentId)) return;
    const v = views.find((x) => x.id === currentId);
    if (v) setToApply(v);
    else { setCurrentId(fallback.id); setToApply(fallback); }
  }, [viewsLoaded, restored, views, currentId, builtins, fallback, setCurrentId]);

  const current = useMemo(() => {
    const b = builtins.find((x) => x.id === currentId);
    if (b) return { ...b, builtin: true };
    const v = views.find((x) => x.id === currentId);
    if (v) return { ...v, builtin: false, scope: v.filters?.scope || "all" };
    // A saved view that was deleted (or not loaded yet): fall back to the last built-in, "All …".
    return { ...fallback, builtin: true, pending: !!currentId && !builtins.some((x) => x.id === currentId) };
  }, [builtins, views, currentId, fallback]);

  const save = async ({ name, filters, layout, shared = false }) => {
    const { data } = await api.post("/saved-views", { entity, name, filters, layout, shared });
    setViews((p) => [data, ...p]);
    setCurrentId(data.id);
    return data;
  };

  const update = async (id, patch) => {
    const { data } = await api.put(`/saved-views/${id}`, patch);
    setViews((p) => p.map((v) => (v.id === id ? { ...v, ...data } : v)));
    return data;
  };

  const remove = async (id) => {
    await api.delete(`/saved-views/${id}`);
    setViews((p) => p.filter((v) => v.id !== id));
    if (currentId === id) { setCurrentId(fallback.id); setToApply(fallback); }   // and clear its filters
  };

  const markViewed = useCallback((recordId) => {
    if (!recordId) return;
    setRecentIds((p) => [recordId, ...p.filter((x) => x !== recordId)].slice(0, 50));
    api.post("/recent-views", { entity, record_id: recordId }).catch(() => {});
  }, [entity]);

  const applied = useCallback(() => setToApply(null), []);

  return { views, recentIds, current, currentId, setCurrentId, save, update, remove, markViewed, reload: load, toApply, applied };
}

/** Drop empty values so "nothing typed" and "a cleared box" compare equal. */
export function cleanFilters(value) {
  if (Array.isArray(value)) return value.length ? value : undefined;
  if (value && typeof value === "object") {
    const out = {};
    Object.keys(value).sort().forEach((k) => {
      const v = cleanFilters(value[k]);
      if (v !== undefined) out[k] = v;
    });
    return Object.keys(out).length ? out : undefined;
  }
  if (value === "" || value == null || value === "All") return undefined;
  return value;
}

/** A stable text for comparing two filter snapshots ("has this view been changed?"). */
export const snapshotKey = (filters) => JSON.stringify(cleanFilters(filters) || {});

/** Has the list moved away from the chosen view? A built-in view has no filters (its layout is free); a saved view
 * keeps its filters and layout. `scope` is the view itself, never a change. */
export function viewIsDirty(current, filters, layout) {
  const strip = (f) => Object.fromEntries(Object.entries(f || {}).filter(([k]) => k !== "scope"));
  if (current.builtin) return snapshotKey(strip(filters)) !== "{}";
  return snapshotKey(strip(filters)) !== snapshotKey(strip(current.filters))
    || (current.layout || "table") !== layout;
}

/** Order rows the way "Recently viewed" lists them: newest opened first, others left out. */
export function recentRows(rows, recentIds) {
  const rank = new Map(recentIds.map((id, i) => [id, i]));
  return rows.filter((r) => rank.has(r.id)).sort((a, b) => rank.get(a.id) - rank.get(b.id));
}
