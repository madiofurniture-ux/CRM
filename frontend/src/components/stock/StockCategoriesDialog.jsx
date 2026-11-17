import { useEffect, useMemo, useState } from "react";
import { Loader2, X } from "lucide-react";
import { toast } from "sonner";
import api, { formatApiError } from "@/lib/api";

/**
 * Inventory → Fix categories (administrators): the stock items whose category wants a look — none at all, a model
 * name in its place, or one that isn't on the list — each with the category its name suggests. Tick, correct where
 * needed, apply: only the category changes, and the Stock categories list is brought in step (every category in use,
 * the standard ones on offer, unused ones dropped). docs/STOCK_CATEGORIES.md
 */
export default function StockCategoriesDialog({ onClose, onDone }) {
  const [data, setData] = useState(null);
  const [picks, setPicks] = useState({});          // id -> { on, category }
  const [show, setShow] = useState("suggested");   // suggested | none (no category at all) | all
  const [bulk, setBulk] = useState("");            // the category to give every row shown
  const [typing, setTyping] = useState("");
  const [extra, setExtra] = useState([]);          // categories the admin added here
  const [busy, setBusy] = useState(false);
  const [done, setDone] = useState(null);

  const load = async () => {
    try {
      const { data: d } = await api.get("/inventory/categories/review", { skipCache: true });
      setData(d);
      setPicks(Object.fromEntries(d.rows.map((r) => [r.id, { on: !!r.suggested, category: r.suggested || "" }])));
      // Items with no category are what people come here for: open on them when nothing has a suggestion.
      if (!d.with_suggestion && d.uncategorised) setShow("none");
    } catch (e) {
      toast.error(formatApiError(e.response?.data?.detail) || "Couldn't open the category review");
      onClose();
    }
  };
  useEffect(() => { load(); }, []); // eslint-disable-line react-hooks/exhaustive-deps -- once

  const options = useMemo(() => {
    if (!data) return [];
    const seen = new Set();
    return [...data.standard, ...data.list, ...extra].filter((c) => {
      const k = c.toLowerCase();
      if (seen.has(k)) return false;
      seen.add(k);
      return true;
    }).sort((a, b) => a.localeCompare(b));
  }, [data, extra]);

  const rows = useMemo(() => (data ? data.rows.filter((r) => (
    show === "all" || (show === "none" ? !r.category : r.suggested))) : []), [data, show]);
  const setShown = () => {
    if (!bulk) return;
    setPicks((p) => {
      const next = { ...p };
      rows.forEach((r) => { next[r.id] = { on: true, category: bulk }; });
      return next;
    });
  };
  const set = (id, patch) => setPicks((p) => ({ ...p, [id]: { ...p[id], ...patch } }));
  const chosen = data ? data.rows.filter((r) => picks[r.id]?.on && picks[r.id]?.category) : [];
  const allOn = rows.length > 0 && rows.every((r) => picks[r.id]?.on);
  const toggleAll = () => setPicks((p) => {
    const next = { ...p };
    rows.forEach((r) => { next[r.id] = { ...next[r.id], on: !allOn && !!next[r.id]?.category }; });
    return next;
  });
  const addCategory = () => {
    const v = typing.replace(/\s+/g, " ").trim().slice(0, 80);
    if (!v) return;
    if (!options.some((o) => o.toLowerCase() === v.toLowerCase())) setExtra((x) => [...x, v]);
    setTyping("");
  };

  const apply = async () => {
    if (!chosen.length || busy) return;
    setBusy(true);
    try {
      const { data: res } = await api.post("/inventory/categories/apply",
        { changes: chosen.map((r) => ({ id: r.id, category: picks[r.id].category })) }, { timeout: 120000 });
      setDone(res);
      onDone?.();
    } catch (e) {
      toast.error(formatApiError(e.response?.data?.detail) || "Couldn't save the categories");
    } finally { setBusy(false); }
  };

  return (
    <div className="fixed inset-0 z-[60] bg-black/40 flex items-center justify-center p-4" onClick={busy ? undefined : onClose}>
      <div role="dialog" aria-modal="true" aria-labelledby="stock-cats-title" onClick={(e) => e.stopPropagation()}
           className="w-full max-w-4xl max-h-[92vh] flex flex-col bg-[var(--surface)] rounded-xl border border-[var(--border)]" data-testid="stock-categories">
        <div className="flex items-center justify-between px-5 pt-5">
          <h2 id="stock-cats-title" className="font-heading text-lg font-semibold">Fix stock categories</h2>
          <button type="button" onClick={onClose} disabled={busy} aria-label="Close" className="p-1.5 rounded-md hover:bg-[var(--surface-hover)]"><X size={16} /></button>
        </div>
        {!data ? (
          <div className="p-10 flex justify-center"><Loader2 className="animate-spin" /></div>
        ) : done ? (
          <div className="px-5 py-8 text-sm space-y-2" data-testid="stock-cats-done">
            <div className="text-base font-semibold">Done</div>
            <p>{done.changed} item{done.changed === 1 ? "" : "s"} moved into {done.categories.length} categor{done.categories.length === 1 ? "y" : "ies"}. The category list now has {done.list.length} entries, and the Inventory filter follows it.</p>
          </div>
        ) : (
          <>
            <p className="px-5 text-xs text-[var(--ink-3)] mt-1">
              {data.rows.length} of {data.total} items have no category, a model name in its place, or one that isn't on the list.
              {" "}{data.with_suggestion} have a suggestion read from the item's name. Tick what is right, correct what isn't. Only the category changes.
            </p>
            {data.rows.length === 0 ? (
              <div className="p-10 text-center text-sm text-[var(--ink-3)]" data-testid="stock-cats-none">Every item has a category from the list.</div>
            ) : (
              <>
                <div className="px-5 mt-3 flex flex-wrap items-center gap-3 text-sm">
                  <div className="inline-flex rounded-lg border border-[var(--border)] overflow-hidden">
                    {[["suggested", `With a suggestion (${data.with_suggestion})`], ["none", `No category (${data.uncategorised || 0})`],
                      ["all", `All (${data.rows.length})`]].map(([k, l]) => (
                      <button key={k} type="button" onClick={() => setShow(k)} data-testid={`stock-cats-show-${k}`}
                        className={`px-3 py-1.5 ${show === k ? "bg-[var(--brand)] text-white" : "bg-white text-[var(--ink-2)]"}`}>{l}</button>
                    ))}
                  </div>
                  <label className="inline-flex items-center gap-1.5 text-xs text-[var(--ink-3)]">New category
                    <input id="stock-cats-new" value={typing} onChange={(e) => setTyping(e.target.value)}
                      onKeyDown={(e) => { if (e.key === "Enter") { e.preventDefault(); addCategory(); } }}
                      className="px-2 py-1 rounded border border-[var(--border)] text-sm text-[var(--ink)] w-40" data-testid="stock-cats-new" />
                  </label>
                  <button type="button" className="btn-ghost text-xs" onClick={addCategory} data-testid="stock-cats-add">Add to the choices</button>
                </div>
                <div className="px-5 mt-2 flex flex-wrap items-center gap-2 text-xs text-[var(--ink-3)]">
                  <label htmlFor="stock-cats-bulk">Put all {rows.length} shown into</label>
                  <select id="stock-cats-bulk" value={bulk} onChange={(e) => setBulk(e.target.value)}
                    className="px-2 py-1 rounded border border-[var(--border)] bg-white text-sm text-[var(--ink)]" data-testid="stock-cats-bulk">
                    <option value="">Choose…</option>
                    {options.map((c) => <option key={c} value={c}>{c}</option>)}
                  </select>
                  <button type="button" className="btn-ghost text-xs disabled:opacity-50" disabled={!bulk || !rows.length} onClick={setShown} data-testid="stock-cats-bulk-set">Set for all shown</button>
                  <span>You can still change single rows afterwards.</span>
                </div>
                <div className="mt-3 mx-5 overflow-auto border border-[var(--border)] rounded-lg" data-testid="stock-cats-rows">
                  <table className="w-full text-sm">
                    <thead className="sticky top-0 bg-[var(--surface-2)] text-[11px] uppercase tracking-wider text-[var(--ink-3)]">
                      <tr>
                        <th className="px-3 py-2 text-left w-8"><input type="checkbox" checked={allOn} onChange={toggleAll} aria-label="Tick all shown" data-testid="stock-cats-all" /></th>
                        <th className="px-3 py-2 text-left">Item</th>
                        <th className="px-3 py-2 text-left">Now</th>
                        <th className="px-3 py-2 text-left">Change to</th>
                      </tr>
                    </thead>
                    <tbody>
                      {rows.map((r) => (
                        <tr key={r.id} className="border-t border-[var(--border-light)]" data-testid={`stock-cats-row-${r.sku}`}>
                          <td className="px-3 py-2"><input type="checkbox" checked={!!picks[r.id]?.on} disabled={!picks[r.id]?.category}
                            onChange={(e) => set(r.id, { on: e.target.checked })} aria-label={`Change ${r.sku}`} /></td>
                          <td className="px-3 py-2">
                            <div className="font-medium">{r.name}</div>
                            <div className="text-xs text-[var(--ink-3)] font-mono">{r.sku}{r.division ? ` · ${r.division}` : ""}</div>
                          </td>
                          <td className="px-3 py-2 text-xs">
                            <div>{r.category || "—"}</div>
                            <div className="text-[var(--ink-3)]">{r.why}{r.basis === "vendor" ? " · suggestion from the same vendor's other stock" : ""}</div>
                          </td>
                          <td className="px-3 py-2">
                            <select value={picks[r.id]?.category || ""} aria-label={`Category for ${r.sku}`}
                              onChange={(e) => set(r.id, { category: e.target.value, on: !!e.target.value })}
                              className="px-2 py-1 rounded border border-[var(--border)] bg-white text-sm max-w-[14rem]" data-testid={`stock-cats-pick-${r.sku}`}>
                              <option value="">Choose…</option>
                              {options.map((c) => <option key={c} value={c}>{c}</option>)}
                            </select>
                          </td>
                        </tr>
                      ))}
                      {rows.length === 0 && <tr><td colSpan={4} className="px-3 py-8 text-center text-[var(--ink-3)]">Nothing here. Choose “No category” or “All” to set the rest by hand, one by one or all together.</td></tr>}
                    </tbody>
                  </table>
                </div>
              </>
            )}
          </>
        )}
        <div className="px-5 py-4 mt-3 border-t border-[var(--border)] flex justify-end gap-2">
          {!done && <button type="button" className="btn-ghost text-sm" onClick={onClose} disabled={busy}>Cancel</button>}
          {data && !done && data.rows.length > 0 && (
            <button type="button" className="btn-primary text-sm disabled:opacity-50" disabled={busy || !chosen.length} onClick={apply} data-testid="stock-cats-apply">
              {busy ? "Saving…" : `Change ${chosen.length} item${chosen.length === 1 ? "" : "s"}`}
            </button>
          )}
          {done && <button type="button" className="btn-primary text-sm" onClick={onClose} data-testid="stock-cats-close">Done</button>}
        </div>
      </div>
    </div>
  );
}
