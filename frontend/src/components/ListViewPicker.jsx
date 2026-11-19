import { useEffect, useRef, useState } from "react";
import { toast } from "sonner";
import { ChevronDown, Check, Settings2, Users, Lock } from "lucide-react";
import { formatApiError } from "@/lib/api";

/**
 * The Lightning list-view switcher: "LEADS / My open leads ▾" plus a gear menu (Save, Save as, Rename, Share,
 * Delete, Reset). Built-in views first, then the person's own saved views, then the ones an admin shared.
 *
 * `lv` is useListViews(); `filters` / `layout` are the page's live snapshot; `dirty` says the list no longer matches
 * the chosen view; `onApply(view)` replays a view into the page (built-in: clear filters, saved: its filters).
 */
export default function ListViewPicker({ objectLabel, lv, builtins, filters, layout, dirty, onApply, canShare, testid = "list-view" }) {
  const [open, setOpen] = useState(false);
  const [gear, setGear] = useState(false);
  const [naming, setNaming] = useState(null);          // { mode: "new" | "rename", name, shared }
  const [busy, setBusy] = useState(false);
  const box = useRef(null);
  const cur = lv.current;

  useEffect(() => {
    if (!open && !gear) return undefined;
    const close = (e) => { if (box.current && !box.current.contains(e.target)) { setOpen(false); setGear(false); } };
    const esc = (e) => { if (e.key === "Escape") { setOpen(false); setGear(false); } };
    document.addEventListener("mousedown", close);
    document.addEventListener("keydown", esc);
    return () => { document.removeEventListener("mousedown", close); document.removeEventListener("keydown", esc); };
  }, [open, gear]);

  const pick = (view) => {
    setOpen(false);
    lv.setCurrentId(view.id);
    onApply(view);
  };

  const run = async (fn, ok) => {
    setBusy(true);
    try { await fn(); if (ok) toast.success(ok); } catch (e) { toast.error(formatApiError(e?.response?.data?.detail)); } finally { setBusy(false); }
  };

  const submitName = async () => {
    const name = (naming?.name || "").trim();
    if (!name) { toast.error("Give the view a name"); return; }
    if (naming.mode === "rename") {
      await run(() => lv.update(cur.id, { name }), "View renamed");
    } else {
      await run(() => lv.save({ name, filters, layout, shared: !!naming.shared }), "View saved");
    }
    setNaming(null);
  };

  const mine = lv.views.filter((v) => v.mine);
  const shared = lv.views.filter((v) => !v.mine);
  const editable = !cur.builtin && cur.can_edit;

  const Item = ({ view, icon }) => (
    <button type="button" role="menuitemradio" aria-checked={cur.id === view.id} onClick={() => pick(view)}
            className="w-full flex items-center gap-2 px-3 py-1.5 text-sm text-left hover:bg-[var(--color-surface-muted)]"
            data-testid={`${testid}-option-${view.id}`}>
      <span className="w-4 shrink-0">{cur.id === view.id && <Check size={14} className="text-[var(--color-primary)]" />}</span>
      <span className="flex-1 truncate">{view.label || view.name}</span>
      {icon}
    </button>
  );
  const Heading = ({ children }) => (
    <div className="px-3 pt-2 pb-1 text-[10px] font-semibold uppercase tracking-wider text-[var(--color-text-muted)]">{children}</div>
  );
  const GearItem = ({ onClick, children, danger, id }) => (
    <button type="button" role="menuitem" onClick={() => { setGear(false); onClick(); }} disabled={busy}
            className={`w-full px-3 py-1.5 text-sm text-left hover:bg-[var(--color-surface-muted)] disabled:opacity-50 ${danger ? "text-red-600" : ""}`}
            data-testid={`${testid}-${id}`}>{children}</button>
  );

  return (
    <div ref={box} className="relative flex items-end gap-1 min-w-0" data-testid={testid}>
      <div className="min-w-0">
        <div className="text-[10px] font-semibold uppercase tracking-wider text-[var(--color-text-muted)] leading-none mb-0.5">{objectLabel}</div>
        <button type="button" aria-haspopup="menu" aria-expanded={open} onClick={() => { setOpen((o) => !o); setGear(false); }}
                className="inline-flex items-center gap-1 text-lg font-heading font-semibold text-[var(--color-text)] hover:text-[var(--color-primary)] max-w-full"
                data-testid={`${testid}-button`}>
          <span className="truncate">{cur.label || cur.name}</span>
          <ChevronDown size={16} className="shrink-0" />
        </button>
      </div>
      {dirty && (
        <span className="mb-1 ml-1 text-[11px] text-[var(--color-text-muted)] italic whitespace-nowrap" data-testid={`${testid}-dirty`}>Filtered · not saved</span>
      )}
      <button type="button" aria-label="List view controls" aria-haspopup="menu" aria-expanded={gear}
              onClick={() => { setGear((g) => !g); setOpen(false); }}
              className="mb-0.5 ml-1 p-1.5 rounded-md border border-[var(--color-border)] text-[var(--color-text-muted)] hover:bg-[var(--color-surface-muted)]"
              data-testid={`${testid}-controls`}><Settings2 size={14} /></button>

      {open && (
        <div role="menu" className="absolute z-40 left-0 top-full mt-1 w-72 max-w-[calc(100vw-2rem)] max-h-[60vh] overflow-y-auto bg-[var(--color-surface)] border border-[var(--color-border)] rounded-[var(--radius-sm)] shadow-lg py-1">
          <Heading>List views</Heading>
          {builtins.map((b) => <Item key={b.id} view={b} />)}
          {mine.length > 0 && <Heading>My views</Heading>}
          {mine.map((v) => <Item key={v.id} view={v} icon={v.shared ? <Users size={12} className="text-[var(--color-text-muted)]" /> : <Lock size={12} className="text-[var(--color-text-muted)] opacity-60" />} />)}
          {shared.length > 0 && <Heading>Shared with everyone</Heading>}
          {shared.map((v) => <Item key={v.id} view={v} icon={<Users size={12} className="text-[var(--color-text-muted)]" />} />)}
        </div>
      )}

      {gear && (
        <div role="menu" className="absolute z-40 left-0 top-full mt-1 w-56 bg-[var(--color-surface)] border border-[var(--color-border)] rounded-[var(--radius-sm)] shadow-lg py-1">
          <GearItem id="new" onClick={() => setNaming({ mode: "new", name: "", shared: false })}>Save as new view…</GearItem>
          {editable && dirty && (
            <GearItem id="save" onClick={() => run(() => lv.update(cur.id, { filters, layout }), "View saved")}>Save changes to “{cur.name}”</GearItem>
          )}
          {dirty && <GearItem id="reset" onClick={() => onApply(cur)}>{cur.builtin ? "Clear filters" : "Reset to the saved view"}</GearItem>}
          {editable && <GearItem id="rename" onClick={() => setNaming({ mode: "rename", name: cur.name })}>Rename</GearItem>}
          {editable && canShare && (
            <GearItem id="share" onClick={() => run(() => lv.update(cur.id, { shared: !cur.shared }), cur.shared ? "Only you see this view now" : "Everyone sees this view now")}>
              {cur.shared ? "Stop sharing" : "Share with everyone"}
            </GearItem>
          )}
          {editable && (
            <GearItem id="delete" danger onClick={() => {
              if (window.confirm(`Delete the view “${cur.name}”?`)) run(() => lv.remove(cur.id), "View deleted");
            }}>Delete</GearItem>
          )}
        </div>
      )}

      {naming && (
        <div className="fixed inset-0 bg-black/40 z-50 flex items-end sm:items-center justify-center sm:p-4" onClick={() => setNaming(null)}>
          <div role="dialog" aria-label={naming.mode === "rename" ? "Rename list view" : "New list view"}
               className="bg-[var(--color-surface)] rounded-t-2xl sm:rounded-xl border border-[var(--color-border)] w-full max-w-sm shadow-2xl"
               onClick={(e) => e.stopPropagation()}>
            <div className="px-5 py-4 border-b font-heading font-semibold">{naming.mode === "rename" ? "Rename list view" : "New list view"}</div>
            <div className="p-5 space-y-3">
              {naming.mode === "new" && (
                <p className="text-xs text-[var(--color-text-muted)]">Keeps the search, filters, columns and {layout === "board" ? "board" : "table"} layout you have now{cur.scope && cur.scope !== "all" ? `, starting from “${(builtins.find((b) => b.id === cur.scope) || {}).label || cur.scope}”` : ""}.</p>
              )}
              <label className="block">
                <span className="text-[11px] font-semibold uppercase tracking-wider text-[var(--color-text-muted)] block mb-1">View name</span>
                <input autoFocus value={naming.name} maxLength={80} onChange={(e) => setNaming((n) => ({ ...n, name: e.target.value }))}
                       onKeyDown={(e) => e.key === "Enter" && submitName()}
                       className="w-full px-3 py-2 rounded-lg border border-[var(--color-border)] bg-[var(--color-surface)] text-sm outline-none focus:border-[var(--color-primary)]"
                       data-testid={`${testid}-name`} />
              </label>
              {naming.mode === "new" && canShare && (
                <label className="flex items-center gap-2 text-sm">
                  <input type="checkbox" checked={!!naming.shared} onChange={(e) => setNaming((n) => ({ ...n, shared: e.target.checked }))} data-testid={`${testid}-share`} />
                  Share with everyone in the company
                </label>
              )}
            </div>
            <div className="px-5 py-4 border-t flex justify-end gap-2">
              <button type="button" className="btn-ghost" onClick={() => setNaming(null)}>Cancel</button>
              <button type="button" className="btn-primary disabled:opacity-60" disabled={busy} onClick={submitName} data-testid={`${testid}-name-save`}>Save</button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
