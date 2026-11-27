import { useEffect, useMemo, useState } from "react";
import { Loader2, Minus, Plus } from "lucide-react";
import { toast } from "sonner";
import Dialog from "@/components/ui/Dialog";
import SearchSelect from "@/components/SearchSelect";
import api, { formatApiError } from "@/lib/api";
import { todayIST } from "@/lib/format";

const lbl = "text-[11px] font-semibold uppercase tracking-wider text-[var(--ink-3)] block mb-1";
const input = "w-full px-2.5 py-1.5 rounded-lg border border-[var(--border)] bg-white text-sm";

/**
 * Record material taken from the shelf for a project (docs/MATERIAL_STOCK.md): pick the project (unless opened from
 * one), the date and each item with how much went. Stock goes down and the project is charged the item's average
 * landing cost. POST /projects/{id}/material-usage.
 */
export default function MaterialUseDialog({ projectId = "", division = "MAP", onClose, onDone }) {
  const [project, setProject] = useState(projectId);
  const [projects, setProjects] = useState([]);
  const [stock, setStock] = useState([]);
  const [date, setDate] = useState(todayIST());
  const [note, setNote] = useState("");
  const [lines, setLines] = useState([{ item_id: "", qty: "" }]);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    api.get(`/material-stock?division=${encodeURIComponent(division)}`, { skipCache: true })
      .then(({ data }) => setStock(data?.rows || [])).catch(() => setStock([]));
    if (!projectId) api.get("/projects").then(({ data }) => setProjects(Array.isArray(data) ? data : [])).catch(() => setProjects([]));
  }, [division, projectId]);

  const byId = useMemo(() => Object.fromEntries(stock.map((s) => [s.id, s])), [stock]);
  const stockOptions = useMemo(() => stock.filter((s) => s.on_hand > 0)
    .map((s) => ({ id: s.id, label: s.name, sub: `${s.sku} · ${s.on_hand} ${s.unit || ""} on hand` })), [stock]);
  const projectOptions = useMemo(() => projects
    .filter((p) => !division || !p.division || String(p.division).toUpperCase() === String(division).toUpperCase())
    .map((p) => ({ id: p.id, label: [p.project_no, p.project_name].filter(Boolean).join(" — ") || p.id, sub: p.customer || "" })),
  [projects, division]);

  const set = (i, patch) => setLines((ls) => ls.map((l, k) => (k === i ? { ...l, ...patch } : l)));
  const ready = lines.filter((l) => l.item_id && +l.qty > 0);

  const save = async () => {
    if (!project) { toast.error("Pick the project"); return; }
    if (!ready.length) { toast.error("Add at least one item and how much was used"); return; }
    setBusy(true);
    try {
      await api.post(`/projects/${project}/material-usage`, {
        date, note, lines: ready.map((l) => ({ item_id: l.item_id, qty: +l.qty })),
      });
      toast.success("Material use recorded");
      onDone?.();
    } catch (e) {
      toast.error(formatApiError(e.response?.data?.detail) || "Couldn't record that");
    } finally {
      setBusy(false);
    }
  };

  return (
    <Dialog title="Record material used" onClose={onClose} size="lg" footer={(
      <>
        <button className="btn-ghost" onClick={onClose}>Cancel</button>
        <button className="btn-primary" onClick={save} disabled={busy} data-testid="mu-save">
          {busy && <Loader2 size={15} className="animate-spin" />} Record
        </button>
      </>
    )}>
      <div className="space-y-3" data-testid="mu-dialog">
        {!projectId && (
          <div><span className={lbl}>Project</span>
            <SearchSelect options={projectOptions} value={project} onChange={(id) => setProject(id || "")} placeholder="Pick the project" testId="mu-project" />
          </div>
        )}
        <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
          <label><span className={lbl}>Date</span>
            <input type="date" className={input} value={date} onChange={(e) => setDate(e.target.value)} /></label>
          <label className="sm:col-span-2"><span className={lbl}>Note (optional)</span>
            <input className={input} value={note} onChange={(e) => setNote(e.target.value)} maxLength={300} placeholder="e.g. first coat, living room" /></label>
        </div>
        <div className="space-y-2">
          <span className={lbl}>Material</span>
          {lines.map((l, i) => {
            const item = byId[l.item_id];
            return (
              <div key={i} className="grid grid-cols-[1fr_6.5rem_2rem] gap-2 items-start" data-testid={`mu-line-${i}`}>
                <SearchSelect options={stockOptions} value={l.item_id} onChange={(id) => set(i, { item_id: id || "" })}
                              placeholder="Pick an item" emptyLabel="Nothing in stock" testId={`mu-item-${i}`} />
                <div>
                  <input type="number" min="0" step="any" className={`${input} text-right`} value={l.qty}
                         onChange={(e) => set(i, { qty: e.target.value })} aria-label="Quantity used" placeholder="Qty" />
                  {item && <div className="text-[11px] text-[var(--ink-3)] mt-0.5 text-right">of {item.on_hand} {item.unit}</div>}
                </div>
                <button type="button" className="p-2 rounded hover:bg-[var(--surface-hover)]" aria-label="Remove this line"
                        onClick={() => setLines((ls) => (ls.length > 1 ? ls.filter((_, k) => k !== i) : [{ item_id: "", qty: "" }]))}>
                  <Minus size={15} />
                </button>
              </div>
            );
          })}
          <button type="button" className="btn-ghost text-sm" onClick={() => setLines((ls) => [...ls, { item_id: "", qty: "" }])} data-testid="mu-add-line">
            <Plus size={14} /> Another item
          </button>
        </div>
      </div>
    </Dialog>
  );
}
