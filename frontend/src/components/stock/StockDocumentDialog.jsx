import { useEffect, useMemo, useState } from "react";
import { FileUp, Layers, Loader2, PackageCheck, X } from "lucide-react";
import { toast } from "sonner";
import api, { formatApiError } from "@/lib/api";
import SearchSelect from "@/components/SearchSelect";
import { inrFull } from "@/lib/format";
import SetForm from "@/components/stock/SetForm";
import { draftSet } from "@/lib/setDraft";

// MRP = landing price × the multiplier, rounded up to the next hundred (the server works out the same figure).
const mrpFrom = (landing, markup) => (landing > 0 && markup > 0 ? Math.ceil((landing * markup) / 100) * 100 : 0);

/**
 * Inventory → Add from vendor document: a vendor's quotation, proforma or invoice (PDF, Excel or photo) is read into
 * a preview of stock items — code, name, category, picture, quantity, landing cost and MRP — and the ticked ones are
 * created, with their quantities put on the shelf. No purchase order is made. Same reader and item builder as
 * Purchase Orders → Receive goods. docs/STOCK_DOCUMENT_IMPORT.md
 */
export default function StockDocumentDialog({ onClose, onDone, canMakeSet = false }) {
  const [step, setStep] = useState("choose");        // choose → preview → done
  const [share, setShare] = useState(100);
  const [busy, setBusy] = useState(false);
  const [plan, setPlan] = useState(null);
  const [rows, setRows] = useState([]);
  const [vendorId, setVendorId] = useState("");
  const [vendors, setVendors] = useState([]);
  const [stock, setStock] = useState([]);
  const [addStock, setAddStock] = useState(true);
  const [result, setResult] = useState(null);
  const [makingSet, setMakingSet] = useState(null);
  const [markup, setMarkup] = useState("");

  useEffect(() => {
    api.get("/inventory").then(({ data }) => setStock(data || [])).catch(() => setStock([]));
    api.get("/vendors").then(({ data }) => setVendors(data || [])).catch(() => setVendors([]));
  }, []);
  const stockOptions = useMemo(() => stock.map((s) => ({ id: s.id, label: `${s.sku} — ${s.name}`, sub: s.model_no || "" })), [stock]);
  const vendorOptions = useMemo(() => vendors.map((v) => ({ id: v.id, label: v.name, sub: v.code || "" })), [vendors]);

  const read = async (file) => {
    if (!file) return;
    setBusy(true);
    try {
      const fd = new FormData();
      fd.append("file", file);
      fd.append("billing_pct", String(+share || 100));
      const { data } = await api.post("/inventory/import-document/read", fd, { timeout: 180000 });
      setPlan(data);
      setMarkup(data.markup || "");
      setVendorId(data.vendor?.id || "");
      setRows(data.lines.map((l) => ({
        include: !l.is_charge,
        qty: l.qty,
        mode: l.match ? "existing" : "new",
        item_id: l.match?.id || "",
        mrpTyped: false,
        item: { sku: l.new_item.sku, name: l.new_item.name || l.description, model_no: l.new_item.model_no || "",
                category: l.new_item.category || "", mrp: l.new_item.mrp || 0,
                material_finish: l.new_item.material_finish || "", dimensions: l.new_item.dimensions || "" },
      })));
      setStep("preview");
    } catch (e) {
      toast.error(formatApiError(e.response?.data?.detail) || "Couldn't read that document");
    } finally { setBusy(false); }
  };

  const set = (i, patch) => setRows((rs) => rs.map((r, k) => (k === i ? { ...r, ...patch } : r)));
  const setItem = (i, patch) => setRows((rs) => rs.map((r, k) => (k === i ? { ...r, item: { ...r.item, ...patch } } : r)));
  const ticked = rows.filter((r, i) => r.include && !plan.lines[i].is_charge).length;
  // A new multiplier re-prices every new item whose MRP wasn't typed by hand.
  const changeMarkup = (v) => {
    setMarkup(v);
    const m = +v || 0;
    setRows((rs) => rs.map((r, k) => {
      const landing = plan?.lines[k]?.landing_cost;
      return r.mrpTyped || landing == null || !m ? r : { ...r, item: { ...r.item, mrp: mrpFrom(landing, m) } };
    }));
  };
  const markupBad = markup !== "" && !(+markup >= 1 && +markup <= 20);

  const load = async () => {
    const lines = [];
    for (const [i, r] of rows.entries()) {
      const l = plan.lines[i];
      const include = r.include && !l.is_charge;
      if (include && r.mode === "existing" && !r.item_id) { toast.error(`Line ${i + 1}: pick the stock item`); return; }
      if (include && r.mode === "new" && (!r.item.sku.trim() || !r.item.name.trim())) {
        toast.error(`Line ${i + 1}: a new item needs a code and a name`); return;
      }
      lines.push({
        description: l.description, qty: +r.qty || 0, rate: l.rate, unit: l.unit, hsn: l.hsn, tax_pct: l.tax_pct,
        discount_pct: l.discount_pct, is_charge: l.is_charge, picture_id: l.picture_id, include,
        item_id: r.mode === "existing" ? r.item_id : "",
        sku: r.item.sku, name: r.item.name, model_no: r.item.model_no, category: r.item.category, mrp: +r.item.mrp || 0,
        mrp_auto: !r.mrpTyped && +markup > 0, material_finish: r.item.material_finish, dimensions: r.item.dimensions,
      });
    }
    if (markupBad) { toast.error("The multiplier must be between 1 and 20"); return; }
    setBusy(true);
    try {
      const { data } = await api.post("/inventory/import-document/apply", {
        vendor_id: vendorId, division: plan.division, billing_pct: plan.billing_pct, add_stock: addStock,
        markup: +markup || null,
        reference: plan.reference || "", lines,
      }, { timeout: 180000 });
      setResult(data);
      setStep("done");
      onDone?.(data);
    } catch (e) {
      toast.error(formatApiError(e.response?.data?.detail) || "Couldn't load the items");
    } finally { setBusy(false); }
  };

  return (
    <div className="fixed inset-0 z-[60] bg-black/40 flex items-center justify-center p-4" onClick={busy ? undefined : onClose}>
      <div role="dialog" aria-modal="true" aria-labelledby="stock-doc-title" onClick={(e) => e.stopPropagation()}
           className="w-full max-w-5xl max-h-[92vh] flex flex-col bg-[var(--surface)] rounded-xl border border-[var(--border)]" data-testid="stock-document">
        <div className="flex items-center justify-between px-5 pt-5">
          <h2 id="stock-doc-title" className="font-heading text-lg font-semibold">Add stock from a vendor document</h2>
          <button type="button" onClick={onClose} disabled={busy} aria-label="Close" className="p-1.5 rounded-md hover:bg-[var(--surface-hover)]"><X size={16} /></button>
        </div>

        {step === "choose" && (
          <>
            <p className="px-5 text-xs text-[var(--ink-3)] mt-1">
              Choose the vendor's quotation, proforma or invoice (PDF, Excel or a photo). You will see every item it lists, with
              its picture, suggested code and MRP, before anything is saved. If it is already on a purchase order, use
              Receive goods on that order instead, so stock isn't counted twice.
            </p>
            <label className="mx-5 mt-4 text-xs text-[var(--ink-3)] w-44">Billed share %
              <input type="number" min="1" max="100" value={share} onChange={(e) => setShare(e.target.value)}
                     className="mt-0.5 w-full px-2 py-1 rounded border border-[var(--border)] text-sm text-[var(--ink)]" data-testid="stock-doc-share" />
              <span className="block mt-0.5">100 unless the vendor billed only part of it</span>
            </label>
            <label className={`mx-5 my-5 h-40 rounded-xl border-2 border-dashed border-[var(--border)] flex flex-col items-center justify-center gap-2 text-sm text-[var(--ink-2)] cursor-pointer hover:border-[var(--brand)] ${busy ? "opacity-60" : ""}`}>
              {busy ? <Loader2 size={22} className="animate-spin" /> : <FileUp size={22} />}
              {busy ? "Reading the document…" : "Choose the document"}
              <input type="file" accept=".pdf,.xlsx,.xls,.csv,image/jpeg,image/png,image/webp" className="hidden" disabled={busy}
                     data-testid="stock-doc-input" onChange={(e) => { read(e.target.files?.[0]); e.target.value = ""; }} />
            </label>
          </>
        )}

        {step === "preview" && plan && (
          <>
            <div className="px-5 mt-2 text-sm flex flex-wrap items-end gap-x-6 gap-y-2">
              <span><b>{plan.reference || "Vendor document"}</b>{plan.date ? ` · ${plan.date}` : ""}</span>
              <span className="text-xs text-[var(--ink-3)]">{plan.lines.length} rows read{plan.document_total ? ` · document total ${inrFull(plan.document_total)}` : ""}</span>
              <div className="w-64 text-xs text-[var(--ink-3)]">Vendor
                <SearchSelect options={vendorOptions} value={vendorId} onChange={setVendorId} placeholder="Pick the vendor…"
                              emptyLabel="No vendors" testId="stock-doc-vendor" />
              </div>
              <label className="text-xs text-[var(--ink-3)]">MRP = landing price ×
                <input type="number" min="1" max="20" step="0.05" value={markup} onChange={(e) => changeMarkup(e.target.value)}
                       className={`ml-1 w-20 px-2 py-1 rounded border text-sm text-[var(--ink)] text-right font-mono ${markupBad ? "border-red-500" : "border-[var(--border)]"}`}
                       data-testid="stock-doc-markup" />
              </label>
            </div>
            {(plan.notes || []).length > 0 && (
              <ul className="mx-5 mt-2 text-xs text-[var(--warn)] list-disc ml-9">{plan.notes.map((n) => <li key={n}>{n}</li>)}</ul>
            )}
            <div className="mt-3 mx-5 overflow-y-auto divide-y divide-[var(--border)] border border-[var(--border)] rounded-lg" data-testid="stock-doc-rows">
              {plan.lines.map((l, i) => (
                <div key={l.index} className={`p-3 flex gap-3 items-start text-sm ${rows[i].include && !l.is_charge ? "" : "opacity-60"}`} data-testid={`stock-doc-row-${i}`}>
                  <input type="checkbox" checked={rows[i].include && !l.is_charge} disabled={l.is_charge} aria-label={`Load line ${i + 1}`}
                         onChange={(e) => set(i, { include: e.target.checked })} className="mt-1 accent-[var(--brand)]" data-testid={`stock-doc-include-${i}`} />
                  <div className="w-16 h-16 shrink-0 rounded bg-[var(--surface-2)] overflow-hidden flex items-center justify-center">
                    {l.thumb ? <img src={l.thumb} alt="" className="w-full h-full object-cover" /> : <PackageCheck size={18} className="text-[var(--ink-3)]" />}
                  </div>
                  <div className="flex-1 min-w-0 space-y-2">
                    <div className="flex flex-wrap items-center gap-x-4 gap-y-1">
                      <span className="font-medium truncate max-w-md" title={l.description}>{l.description}</span>
                      <span className="text-xs text-[var(--ink-3)]">{l.qty} × {inrFull(l.rate)} + {l.tax_pct}% GST</span>
                      {l.landing_cost != null && !l.is_charge && <span className="text-xs text-[var(--ink-3)]">landing <b className="font-mono">{inrFull(l.landing_cost)}</b> each</span>}
                      {l.is_charge && <span className="text-xs text-[var(--ink-3)]">A charge (transport, packing…): spread over the items, not stock</span>}
                    </div>
                    {!l.is_charge && rows[i].include && (
                      <>
                        <div className="flex flex-wrap items-center gap-2">
                          <label className="text-xs text-[var(--ink-3)]">Quantity
                            <input type="number" min="0" value={rows[i].qty} onChange={(e) => set(i, { qty: e.target.value })}
                                   className="ml-1 w-20 px-2 py-1 rounded border border-[var(--border)] text-right font-mono" data-testid={`stock-doc-qty-${i}`} />
                          </label>
                          <select value={rows[i].mode} onChange={(e) => set(i, { mode: e.target.value })} aria-label={`Where line ${i + 1} goes`}
                                  className="px-2 py-1 rounded border border-[var(--border)] text-xs" data-testid={`stock-doc-mode-${i}`}>
                            <option value="new">New stock item</option>
                            <option value="existing">Add to an existing item</option>
                          </select>
                          {l.match && rows[i].mode === "new" && (
                            <span className="text-xs text-[var(--warn)]">Already in stock: {l.match.sku} {l.match.name}</span>
                          )}
                        </div>
                        {rows[i].mode === "existing" ? (
                          <div className="max-w-md">
                            <SearchSelect options={stockOptions} value={rows[i].item_id} onChange={(id) => set(i, { item_id: id })}
                                          placeholder="Search stock by code, name or model…" emptyLabel="No stock items" testId={`stock-doc-item-${i}`} />
                          </div>
                        ) : (
                          <div className="grid grid-cols-2 md:grid-cols-5 gap-2">
                            <Field label="Code" value={rows[i].item.sku} onChange={(v) => setItem(i, { sku: v })} testId={`stock-doc-sku-${i}`} />
                            <Field label="Name" value={rows[i].item.name} onChange={(v) => setItem(i, { name: v })} cls="md:col-span-2" testId={`stock-doc-name-${i}`} />
                            <Field label="Model no" value={rows[i].item.model_no} onChange={(v) => setItem(i, { model_no: v })} />
                            <Field label={rows[i].mrpTyped ? "MRP (typed)" : "MRP"} type="number" value={rows[i].item.mrp}
                                   onChange={(v) => { setItem(i, { mrp: v }); set(i, { mrpTyped: true }); }} testId={`stock-doc-mrp-${i}`} />
                            <label className="text-[11px] text-[var(--ink-3)] md:col-span-2">Category
                              <select value={rows[i].item.category} onChange={(e) => setItem(i, { category: e.target.value })}
                                      className="mt-0.5 w-full px-2 py-1 rounded border border-[var(--border)] text-sm text-[var(--ink)]">
                                <option value="">—</option>
                                {plan.categories.map((c) => <option key={c}>{c}</option>)}
                              </select>
                            </label>
                            <Field label="Material (on the price tag)" value={rows[i].item.material_finish} onChange={(v) => setItem(i, { material_finish: v })} cls="md:col-span-2" testId={`stock-doc-material-${i}`} />
                            <Field label="Dimensions (on the price tag)" value={rows[i].item.dimensions} onChange={(v) => setItem(i, { dimensions: v })} cls="col-span-2 md:col-span-1" testId={`stock-doc-dimensions-${i}`} />
                          </div>
                        )}
                      </>
                    )}
                  </div>
                </div>
              ))}
            </div>
            <div className="px-5 pt-3 text-sm">
              <label className="inline-flex items-center gap-2">
                <input type="checkbox" checked={addStock} onChange={(e) => setAddStock(e.target.checked)} className="accent-[var(--brand)]" data-testid="stock-doc-add-stock" />
                Also add these quantities to stock (untick to create the items at zero and receive them later)
              </label>
            </div>
          </>
        )}

        {step === "done" && result && (
          <div className="px-5 py-8 text-sm space-y-2" data-testid="stock-doc-done">
            <div className="text-base font-semibold">Done</div>
            <p>{result.created.length} new item{result.created.length === 1 ? "" : "s"} created
              {result.topped_up.length ? `, ${result.topped_up.length} existing item${result.topped_up.length === 1 ? "" : "s"} topped up` : ""}
              {result.stock_added ? "; quantities added to stock." : "; no quantities added."}</p>
            {result.created.length > 0 && (
              <p className="text-xs text-[var(--ink-3)]">{result.created.map((c) => c.sku).join(", ")}. They can be picked on a quotation now.</p>
            )}
            {result.created.length >= 2 && result.created.length <= 12 && canMakeSet && (
              <p>
                <button type="button" className="btn-ghost text-sm" data-testid="stock-doc-make-set"
                        onClick={() => setMakingSet(draftSet(result.created.map((c) => ({ sku: c.sku, name: c.name, qty: 1 }))))}>
                  <Layers size={14} /> These are pieces of one set: make the set
                </button>
              </p>
            )}
            {makingSet && <SetForm initial={makingSet} onClose={() => setMakingSet(null)}
                                   onSaved={() => setMakingSet(null)} />}
          </div>
        )}

        <div className="px-5 py-4 mt-3 border-t border-[var(--border)] flex justify-end gap-2">
          {step === "preview" && <button type="button" className="btn-ghost text-sm" onClick={() => { setStep("choose"); setPlan(null); }} disabled={busy}>Choose another document</button>}
          {step !== "done" && <button type="button" className="btn-ghost text-sm" onClick={onClose} disabled={busy}>Cancel</button>}
          {step === "preview" && (
            <button type="button" className="btn-primary text-sm disabled:opacity-50" disabled={busy || !ticked} onClick={load} data-testid="stock-doc-load">
              {busy ? "Loading…" : `Load ${ticked} item${ticked === 1 ? "" : "s"}`}
            </button>
          )}
          {step === "done" && <button type="button" className="btn-primary text-sm" onClick={onClose} data-testid="stock-doc-close">Done</button>}
        </div>
      </div>
    </div>
  );
}

function Field({ label, value, onChange, type = "text", cls = "", testId }) {
  return (
    <label className={`text-[11px] text-[var(--ink-3)] ${cls}`}>{label}
      <input type={type} value={value} onChange={(e) => onChange(e.target.value)} data-testid={testId}
             className="mt-0.5 w-full px-2 py-1 rounded border border-[var(--border)] text-sm text-[var(--ink)]" />
    </label>
  );
}
