import { useState } from "react";
import { toast } from "sonner";
import { Trash2 } from "lucide-react";
import Dialog from "@/components/ui/Dialog";
import ProductPicker from "@/components/ProductPicker";
import api from "@/lib/api";
import { inrFull } from "@/lib/format";

/**
 * Make or edit a product set (docs/PRODUCT_SETS_AND_SAMPLES.md "Sets"): name, code (blank = SET-0001 …), category,
 * set price (blank = the pieces' MRPs added up) and its pieces, each a stock item with how many go in one set.
 * A sofa 3+1+1 is the 3-seater × 1 and the 1-seater × 2.
 */
const lbl = "text-[11px] font-semibold uppercase tracking-wider text-[var(--ink-3)] block mb-1";
const input = "w-full px-3 py-2 rounded-lg border border-[var(--border)] bg-white text-sm";
const errText = (e, fallback) => {
  const d = e?.response?.data?.detail;
  return typeof d === "string" ? d : d?.message || fallback;
};

export default function SetForm({ initial, onClose, onSaved }) {
  const [f, setF] = useState({
    name: initial?.name || "", sku: initial?.sku || "", category: initial?.category || "Sofa",
    division: initial?.division || "furniture", configuration: initial?.configuration || "",
    mrp: initial?.mrp && initial.mrp !== initial.pieces_mrp ? initial.mrp : "", material_finish: initial?.material_finish || "",
    dimensions: initial?.dimensions || "", description: initial?.description || "", status: initial?.status || "Active",
  });
  const [pieces, setPieces] = useState(() => (initial?.components || []).map((c) => ({
    sku: c.sku, qty: c.qty, label: c.label || c.name, name: c.name, mrp: c.mrp ?? null })));
  const [busy, setBusy] = useState(false);
  const set = (k) => (e) => setF((p) => ({ ...p, [k]: e.target.value }));
  const pick = (item) => {
    if (item.set || item.virtual) { toast.error("Pick a stock item: a set is made of the pieces you keep in stock."); return; }
    setPieces((ps) => (ps.some((p) => p.sku === item.sku)
      ? ps.map((p) => (p.sku === item.sku ? { ...p, qty: Number(p.qty) + 1 } : p))
      : [...ps, { sku: item.sku, qty: 1, label: item.name, name: item.name, mrp: item.mrp }]));
  };
  const piecesMrp = pieces.reduce((t, p) => t + (Number(p.mrp) || 0) * (Number(p.qty) || 0), 0);
  const save = async () => {
    setBusy(true);
    const body = { ...f, mrp: f.mrp === "" ? 0 : Number(f.mrp),
      components: pieces.map((p) => ({ sku: p.sku, qty: Number(p.qty), label: p.label })) };
    if (initial?.id) delete body.sku;
    try {
      const { data } = initial?.id ? await api.put(`/product-sets/${initial.id}`, body) : await api.post("/product-sets", body);
      toast.success(initial?.id ? "Set saved" : `Set ${data.sku} made`);
      onSaved(data);
    } catch (e) { toast.error(errText(e, "Couldn't save the set")); } finally { setBusy(false); }
  };
  return (
    <Dialog title={initial?.id ? `Edit ${initial.sku}` : "New product set"} onClose={onClose} size="lg"
      footer={<><button className="btn-ghost" onClick={onClose}>Cancel</button>
        <button className="btn-primary" onClick={save} disabled={busy || !pieces.length || !f.name.trim()} data-testid="set-save">
          {busy ? "Saving…" : "Save"}</button></>}>
      <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
        <label className="sm:col-span-2"><span className={lbl}>Name</span>
          <input className={input} value={f.name} onChange={set("name")} placeholder="e.g. Aria sofa 3+1+1" data-testid="set-name" /></label>
        {!initial?.id && <label><span className={lbl}>Code</span>
          <input className={input} value={f.sku} onChange={set("sku")} placeholder="Blank: SET-0001 …" /></label>}
        <label><span className={lbl}>Category</span><input className={input} value={f.category} onChange={set("category")} /></label>
        <label><span className={lbl}>Set price before GST (₹)</span>
          <input type="number" min={0} className={input} value={f.mrp} onChange={set("mrp")} data-testid="set-mrp"
            placeholder={piecesMrp ? `Blank: ${inrFull(piecesMrp)}, the pieces added up` : "Blank: the pieces added up"} /></label>
        <label><span className={lbl}>Material / finish</span><input className={input} value={f.material_finish} onChange={set("material_finish")} /></label>
        <label><span className={lbl}>Size on the tag</span><input className={input} value={f.dimensions} onChange={set("dimensions")} /></label>
        {initial?.id && <label><span className={lbl}>Status</span>
          <select className={input} value={f.status} onChange={set("status")}><option>Active</option><option>Inactive</option></select></label>}
        <div className="sm:col-span-2">
          <span className={lbl}>Pieces in one set</span>
          <ProductPicker onPick={pick} filters={false} placeholder="Search the stock item (3 seater, 1 seater…)" testId="set-piece-picker" />
          <ul className="mt-2 divide-y border border-[var(--border)] rounded-lg" data-testid="set-pieces">
            {!pieces.length && <li className="p-3 text-sm text-[var(--ink-3)]">Add each piece: the 3-seater once, the 1-seater twice for a 3+1+1.</li>}
            {pieces.map((p, i) => (
              <li key={p.sku} className="p-2 flex flex-wrap items-center gap-2">
                <span className="font-mono text-xs w-24 truncate">{p.sku}</span>
                <input className={`${input} flex-1 min-w-[10rem]`} value={p.label} aria-label="Piece name"
                  onChange={(e) => setPieces((ps) => ps.map((x, j) => (j === i ? { ...x, label: e.target.value } : x)))} />
                <input type="number" min={1} step={1} className={`${input} w-20`} value={p.qty} aria-label="How many in one set"
                  data-testid={`set-piece-qty-${p.sku}`}
                  onChange={(e) => setPieces((ps) => ps.map((x, j) => (j === i ? { ...x, qty: e.target.value } : x)))} />
                <button type="button" className="btn-ghost" aria-label={`Remove ${p.label}`}
                  onClick={() => setPieces((ps) => ps.filter((_, j) => j !== i))}><Trash2 size={14} /></button>
              </li>
            ))}
          </ul>
          {initial?.id && <div className="text-xs text-[var(--ink-3)] mt-1">Once an order carries the set its pieces can't change; make a new set instead.</div>}
        </div>
      </div>
    </Dialog>
  );
}
