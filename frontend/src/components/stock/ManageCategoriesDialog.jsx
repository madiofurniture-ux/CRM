import { useCallback, useEffect, useState } from "react";
import { Loader2, Pencil, Trash2, X } from "lucide-react";
import { toast } from "sonner";
import api, { formatApiError } from "@/lib/api";

/**
 * Inventory → Categories: one division's categories with how many items carry each. Rename one (its items move with
 * it; renaming onto another category merges a typo or a double into it), add one, or take an unused one off the
 * list. For anyone who may edit stock. docs/STOCK_CATEGORIES.md "Managing categories".
 */
export default function ManageCategoriesDialog({ divisions = [], divisionLabel = "Division", initialDivision = "", onClose, onDone }) {
  const first = initialDivision || divisions[0]?.slug || "Furniture";
  const [division, setDivision] = useState(first);
  const [data, setData] = useState(null);
  const [busy, setBusy] = useState("");
  const [editing, setEditing] = useState(null);       // {name, to}
  const [adding, setAdding] = useState("");
  const [changed, setChanged] = useState(false);

  const load = useCallback(() => {
    setData(null);
    api.get(`/stock-categories/manage?division=${encodeURIComponent(division)}`, { skipCache: true })
      .then(({ data: d }) => setData(d))
      .catch((e) => { toast.error(formatApiError(e.response?.data?.detail) || "Couldn't load the categories"); setData({ rows: [], no_category: 0 }); });
  }, [division]);
  useEffect(() => { load(); }, [load]);

  const rename = async () => {
    if (!editing?.to?.trim()) return;
    setBusy(editing.name);
    try {
      const { data: d } = await api.post("/stock-categories/rename", { division, name: editing.name, to: editing.to.trim() });
      setData(d); setEditing(null); setChanged(true);
      toast.success(d.moved ? `${d.moved} item${d.moved === 1 ? "" : "s"} moved to ${d.name}` : `Renamed to ${d.name}`);
    } catch (e) { toast.error(formatApiError(e.response?.data?.detail) || "Couldn't rename it"); }
    finally { setBusy(""); }
  };

  const remove = async (name) => {
    setBusy(name);
    try {
      const { data: d } = await api.post("/stock-categories/remove", { division, name });
      setData(d); setChanged(true); toast.success(`${name} taken off the list`);
    } catch (e) { toast.error(formatApiError(e.response?.data?.detail) || "Couldn't remove it"); }
    finally { setBusy(""); }
  };

  const add = async () => {
    const name = adding.trim();
    if (!name) return;
    setBusy("+");
    try {
      const { data: d } = await api.post("/stock-categories", { division, name });
      setAdding(""); setChanged(true);
      toast.success(d.added ? `Added ${d.name}` : `${d.name} is already on the list`);
      load();
    } catch (e) { toast.error(formatApiError(e.response?.data?.detail) || "Couldn't add it"); }
    finally { setBusy(""); }
  };

  const close = () => { if (changed) onDone?.(); onClose(); };
  const merging = editing && data?.rows?.some((r) => r.name.toLowerCase() === editing.to.trim().toLowerCase() && r.name !== editing.name);
  const box = "px-3 py-2 rounded-lg border border-[var(--border)] bg-white text-base sm:text-sm";

  return (
    <div className="fixed inset-0 z-[60] bg-black/40 flex items-end sm:items-center justify-center p-0 sm:p-4" onClick={close}>
      <div role="dialog" aria-modal="true" aria-label="Categories" onClick={(e) => e.stopPropagation()} data-testid="manage-categories"
           className="w-full max-w-lg max-h-[92vh] flex flex-col bg-white rounded-t-2xl sm:rounded-xl border">
        <div className="flex items-center justify-between px-4 sm:px-5 py-3 border-b">
          <h3 className="font-heading font-semibold text-lg">Categories</h3>
          <button type="button" onClick={close} className="p-2 rounded-md hover:bg-[var(--surface-hover)]" aria-label="Close"><X size={18} /></button>
        </div>
        <div className="px-4 sm:px-5 py-3 flex flex-wrap items-center gap-2 border-b">
          <select aria-label={divisionLabel} value={division} onChange={(e) => { setDivision(e.target.value); setEditing(null); }}
                  className={box} data-testid="mc-division">
            {divisions.map((d) => <option key={d.id || d.slug} value={d.slug}>{d.name || d.slug}</option>)}
            {!divisions.some((d) => d.slug === division) && <option value={division}>{division}</option>}
          </select>
          <input value={adding} onChange={(e) => setAdding(e.target.value)} maxLength={80} placeholder="New category"
                 onKeyDown={(e) => { if (e.key === "Enter") add(); }} className={`${box} flex-1 min-w-[8rem]`} data-testid="mc-new" />
          <button type="button" className="btn-primary text-sm disabled:opacity-50" disabled={!adding.trim() || busy === "+"} onClick={add} data-testid="mc-add">Add</button>
        </div>
        <div className="overflow-y-auto flex-1">
          {!data ? (
            <div className="p-6 flex justify-center text-[var(--ink-3)]"><Loader2 className="animate-spin" size={18} /></div>
          ) : (
            <ul className="divide-y" data-testid="mc-rows">
              {data.rows.map((r) => (
                <li key={r.name} className="px-4 sm:px-5 py-2.5 flex flex-wrap items-center gap-2 text-sm" data-testid={`mc-row-${r.name}`}>
                  {editing?.name === r.name ? (
                    <>
                      <input autoFocus value={editing.to} onChange={(e) => setEditing({ ...editing, to: e.target.value })} maxLength={80}
                             onKeyDown={(e) => { if (e.key === "Enter") rename(); if (e.key === "Escape") setEditing(null); }}
                             className={`${box} flex-1 min-w-[10rem]`} data-testid="mc-rename-input" />
                      <button type="button" className="btn-primary text-xs disabled:opacity-50" disabled={busy === r.name || !editing.to.trim()}
                              onClick={rename} data-testid="mc-rename-save">{merging ? "Merge" : "Rename"}</button>
                      <button type="button" className="btn-ghost text-xs" onClick={() => setEditing(null)}>Cancel</button>
                      {merging && <p className="w-full text-xs text-amber-700">{r.items} item{r.items === 1 ? "" : "s"} will join {editing.to.trim()}; the two become one.</p>}
                    </>
                  ) : (
                    <>
                      <span className="flex-1 font-medium">{r.name}{!r.on_list && <span className="ml-2 text-[10px] text-[var(--ink-3)]">(not on the list)</span>}</span>
                      <span className="text-xs text-[var(--ink-3)] w-16 text-right">{r.items} item{r.items === 1 ? "" : "s"}</span>
                      <button type="button" className="btn-ghost text-xs" onClick={() => setEditing({ name: r.name, to: r.name })}
                              aria-label={`Rename ${r.name}`} data-testid={`mc-rename-${r.name}`}><Pencil size={13} /> Rename</button>
                      <button type="button" className="btn-ghost text-xs text-[var(--danger)] disabled:opacity-30" disabled={r.items > 0 || busy === r.name}
                              title={r.items > 0 ? "Rename it into another category first" : "Take it off the list"}
                              onClick={() => remove(r.name)} aria-label={`Remove ${r.name}`} data-testid={`mc-remove-${r.name}`}><Trash2 size={13} /></button>
                    </>
                  )}
                </li>
              ))}
              {!data.rows.length && <li className="px-5 py-6 text-sm text-[var(--ink-3)]">No categories yet. Add one above.</li>}
            </ul>
          )}
        </div>
        {data?.no_category > 0 && (
          <div className="px-4 sm:px-5 py-2 border-t text-xs text-[var(--ink-3)]" data-testid="mc-none">
            {data.no_category} item{data.no_category === 1 ? " has" : "s have"} no category: pick "No category" in the category filter to find {data.no_category === 1 ? "it" : "them"}.
          </div>
        )}
      </div>
    </div>
  );
}
