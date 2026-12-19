import { useEffect, useMemo, useState } from "react";
import { Loader2, PackageCheck, X } from "lucide-react";
import { toast } from "sonner";
import api, { formatApiError } from "@/lib/api";
import SearchSelect from "@/components/SearchSelect";
import { inrFull } from "@/lib/format";
import { draftSet } from "@/lib/setDraft";

// MRP = landing price × the multiplier, rounded up to the next hundred (the server works out the same figure).
const mrpFrom = (landing, markup) => (landing > 0 && markup > 0 ? Math.ceil((landing * markup) / 100) * 100 : 0);

/**
 * Purchase Orders → Receive goods: what arrived, line by line, into stock. A line already linked to a stock item
 * just adds to it; otherwise it goes to an existing item (a same-model item is suggested) or to a new one made from
 * the line: code, name, model no, category and MRP (landing cost × markup) to check, sizes and the vendor's
 * pictures carried over. "×" converts the ordered unit to the stock unit (1 box = 4 chairs). An existing item's landing
 * price is averaged with what arrives; ticking re-price sets its MRP to that × the multiplier. docs/PURCHASE_RECEIPT.md
 */
export default function ReceiveGoodsDialog({ poId, onClose, onDone }) {
  const [plan, setPlan] = useState(null);
  const [rows, setRows] = useState([]);
  const [stock, setStock] = useState([]);
  const [busy, setBusy] = useState(false);
  const [markup, setMarkup] = useState("");
  const [siteId, setSiteId] = useState("");
  // The vendor's invoice (GRN, docs/HYBRID_FULFILMENT.md): saved on the receipt and the vendor bill it makes.
  const [vendorInvoiceNo, setVendorInvoiceNo] = useState("");
  const [billDate, setBillDate] = useState("");
  const [reprice, setReprice] = useState(false);
  // Pieces of one set billed a line each (a 3+2 sofa as the 3-seater and the 2-seater): each is its own stock item,
  // and ticking this also makes the set over them, so the sofa is quoted and sold as one line.
  const [asSet, setAsSet] = useState(false);
  const [setName, setSetName] = useState("");

  useEffect(() => {
    api.get(`/purchase-orders/${poId}/receive-plan`, { skipCache: true }).then(({ data }) => {
      setPlan(data);
      setMarkup(data.markup || "");
      setSiteId(data.site_id || "");
      setRows(data.lines.map((l) => ({
        qty: l.remaining,
        mode: l.linked ? "linked" : l.match ? "existing" : "new",
        item_id: l.match?.id || "",
        mrpTyped: false,
        perUnit: l.per_unit || 1,
        stockUnit: l.stock_unit || "",
        item: { sku: l.new_item.sku, name: l.new_item.name, model_no: l.new_item.model_no || "",
                category: l.new_item.category || "", mrp: l.new_item.mrp || 0,
                material_finish: l.new_item.material_finish || "", dimensions: l.new_item.dimensions || "" },
      })));
    }).catch((e) => { toast.error(formatApiError(e.response?.data?.detail) || "Couldn't open the receipt"); onClose(); });
    api.get("/inventory").then(({ data }) => setStock(data || [])).catch(() => setStock([]));
  }, [poId]); // eslint-disable-line react-hooks/exhaustive-deps -- once per PO

  const stockOptions = useMemo(() => stock.map((s) => ({ id: s.id, label: `${s.sku} — ${s.name}`, sub: s.model_no || "" })), [stock]);
  const set = (i, patch) => setRows((rs) => rs.map((r, k) => (k === i ? { ...r, ...patch } : r)));
  const setItem = (i, patch) => setRows((rs) => rs.map((r, k) => (k === i ? { ...r, item: { ...r.item, ...patch } } : r)));
  // A new multiplier re-prices every new item whose MRP wasn't typed by hand.
  const changeMarkup = (v) => {
    setMarkup(v);
    const m = +v || 0;
    setRows((rs) => rs.map((r, k) => {
      const landing = plan?.lines[k]?.landing_cost;
      return r.mrpTyped || landing == null || !m ? r : { ...r, item: { ...r.item, mrp: mrpFrom(landing / (+r.perUnit || 1), m) } };
    }));
  };
  // A new conversion re-prices that line's new item: the landing price is per stock unit.
  const changePerUnit = (i, v) => setRows((rs) => rs.map((r, k) => {
    if (k !== i) return r;
    const landing = plan?.lines[k]?.landing_cost;
    const per = +v || 0;
    return r.mrpTyped || landing == null || !(+markup > 0) || per <= 0
      ? { ...r, perUnit: v } : { ...r, perUnit: v, item: { ...r.item, mrp: mrpFrom(landing / per, +markup) } };
  }));
  const markupBad = markup !== "" && !(+markup >= 1 && +markup <= 20);

  const receive = async () => {
    const lines = [];
    for (const [i, r] of rows.entries()) {
      const l = plan.lines[i];
      const qty = +r.qty || 0;
      if (qty <= 0) continue;
      if (qty > l.remaining + 0.005) { toast.error(`Line ${i + 1}: only ${l.remaining} still to come`); return; }
      const entry = { index: l.index, qty };
      const per = +r.perUnit || 0;
      if (per <= 0) { toast.error(`Line ${i + 1}: stock units per ordered unit must be more than 0`); return; }
      if (per !== (l.per_unit || 1)) entry.per_unit = per;
      if (r.stockUnit.trim() && r.stockUnit.trim() !== (l.stock_unit || "")) entry.stock_unit = r.stockUnit.trim();
      if (r.mode === "existing") {
        if (!r.item_id) { toast.error(`Line ${i + 1}: pick the stock item`); return; }
        entry.item_id = r.item_id;
      } else if (r.mode === "new") {
        if (!r.item.sku.trim() || !r.item.name.trim()) { toast.error(`Line ${i + 1}: a new item needs a code and a name`); return; }
        entry.new_item = { ...r.item, mrp: +r.item.mrp || 0, mrp_auto: !r.mrpTyped && +markup > 0 };
      }
      lines.push(entry);
    }
    if (!lines.length) { toast.error("Enter what arrived"); return; }
    const setPieces = lines.filter((e) => e.new_item).map((e) => ({ sku: e.new_item.sku.trim(), name: e.new_item.name.trim(),
      qty: e.qty * (e.per_unit || plan.lines.find((l) => l.index === e.index)?.per_unit || 1), mrp: e.new_item.mrp,
      category: e.new_item.category }));
    if (markupBad) { toast.error("The multiplier must be between 1 and 20"); return; }
    setBusy(true);
    try {
      const { data } = await api.post(`/purchase-orders/${poId}/receive`, { lines, markup: +markup || null, reprice_existing: reprice && +markup > 0,
          ...((plan.sites || []).length > 1 && siteId ? { site_id: siteId } : {}),
          ...(vendorInvoiceNo.trim() ? { vendor_invoice_no: vendorInvoiceNo.trim() } : {}), ...(billDate ? { bill_date: billDate } : {}) }, { timeout: 180000 });
      const made = data.created_items?.length || 0;
      const repriced = data.repriced_items?.length || 0;
      toast.success(`Received into stock${made ? `: ${made} new item${made === 1 ? "" : "s"} added` : ""}${
        repriced ? `, ${repriced} item${repriced === 1 ? "" : "s"} re-priced` : ""}`);
      if (asSet && setPieces.length >= 2) await makeSet(setPieces, data.created_items || []);
      onDone?.(data);
    } catch (e) {
      toast.error(formatApiError(e.response?.data?.detail) || "Couldn't receive the goods");
    } finally { setBusy(false); }
  };

  const makeSet = async (pieces, created) => {
    // The codes the server gave (a blank code is numbered on save), matched by the code typed, else in order.
    const bySku = Object.fromEntries(created.map((c) => [String(c.sku || "").toLowerCase(), c]));
    const real = pieces.map((p, k) => ({ ...p, sku: (bySku[p.sku.toLowerCase()] || created[k] || {}).sku || p.sku,
                                          name: (bySku[p.sku.toLowerCase()] || created[k] || {}).name || p.name }));
    const draft = draftSet(real);
    try {
      const { data: st } = await api.post("/product-sets", { name: setName.trim() || draft.name || "New set",
        category: draft.category, division: plan.division || draft.division,
        components: draft.components.map((c) => ({ sku: c.sku, qty: c.qty, label: c.label })) });
      toast.success(`Set ${st?.sku || ""} made from ${real.length} pieces`.replace("  ", " "));
    } catch (e) {
      toast.error(`Received, but the set wasn't made: ${formatApiError(e.response?.data?.detail) || "try Stock → Product Sets"}`);
    }
  };
  const newPieces = rows.filter((r, k) => r.mode === "new" && (+r.qty || 0) > 0 && (plan?.lines[k]?.remaining || 0) > 0).length;

  const open = plan?.lines.filter((l) => l.remaining > 0) || [];
  return (
    <div className="fixed inset-0 z-[60] bg-black/40 flex items-center justify-center p-4" onClick={busy ? undefined : onClose}>
      <div role="dialog" aria-modal="true" aria-labelledby="receive-title" onClick={(e) => e.stopPropagation()}
           className="w-full max-w-5xl max-h-[92vh] flex flex-col bg-[var(--surface)] rounded-xl border border-[var(--border)]" data-testid="receive-goods">
        <div className="flex items-center justify-between px-5 pt-5">
          <h2 id="receive-title" className="font-heading text-lg font-semibold">Receive goods{plan ? ` · ${plan.po_no}` : ""}</h2>
          <button type="button" onClick={onClose} disabled={busy} aria-label="Close" className="p-1.5 rounded-md hover:bg-[var(--surface-hover)]"><X size={16} /></button>
        </div>
        <p className="px-5 text-xs text-[var(--ink-3)] mt-1">
          Enter what arrived. Each line goes into stock: to the item it's linked to, an existing item, or a new item made
          from the line with the vendor's pictures.
          {plan?.billing_pct && plan.billing_pct < 100 ? ` Landing cost includes the cash part (billed at ${plan.billing_pct}%).` : ""}
          {plan?.spread_total > 0 ? ` It also carries its share of ${inrFull(plan.spread_total)} in charges and other costs, spread by ${
            { value: "value", qty: "quantity", equal: "line" }[plan.cost_split] || "value"}.` : ""}
        </p>
        {plan && open.length > 0 && (plan.sites || []).length > 1 && (
          // Stock sites (docs/STOCK_SITES.md "Orders and goods received"): received at the site picked here, the one
          // this PO was last received at to start with. With one site there is nothing to pick.
          <label className="mx-5 mt-3 text-xs text-[var(--ink-3)] flex flex-wrap items-center gap-2" data-testid="receive-site-row">
            Receive at
            <select value={siteId} onChange={(e) => setSiteId(e.target.value)} disabled={busy}
                    className="px-2 py-1 rounded border border-[var(--border)] text-sm text-[var(--ink)]" data-testid="receive-site">
              {plan.sites.map((x) => <option key={x.id} value={x.id}>{x.name}{x.default ? " (main)" : ""}</option>)}
            </select>
          </label>
        )}
        {plan && open.length > 0 && (
          <div className="mx-5 mt-3 grid grid-cols-1 sm:grid-cols-2 gap-2 max-w-xl" data-testid="receive-bill-row">
            <label className="text-xs text-[var(--ink-3)]">Vendor's invoice no
              <input value={vendorInvoiceNo} onChange={(e) => setVendorInvoiceNo(e.target.value)} maxLength={60} disabled={busy}
                     placeholder="As printed on their bill" className="mt-0.5 w-full px-2 py-1.5 rounded border border-[var(--border)] text-sm text-[var(--ink)]"
                     data-testid="receive-vendor-invoice" />
            </label>
            <label className="text-xs text-[var(--ink-3)]">Bill date
              <input type="date" value={billDate} onChange={(e) => setBillDate(e.target.value)} disabled={busy}
                     className="mt-0.5 w-full px-2 py-1.5 rounded border border-[var(--border)] text-sm text-[var(--ink)]"
                     data-testid="receive-bill-date" />
            </label>
          </div>
        )}
        {plan && open.length > 0 && (
          <label className="mx-5 mt-3 text-xs text-[var(--ink-3)] flex flex-wrap items-center gap-2" data-testid="receive-markup-row">
            MRP = landing price ×
            <input type="number" min="1" max="20" step="0.05" value={markup} onChange={(e) => changeMarkup(e.target.value)}
                   className={`w-20 px-2 py-1 rounded border text-sm text-[var(--ink)] text-right font-mono ${markupBad ? "border-red-500" : "border-[var(--border)]"}`}
                   data-testid="receive-markup" />
            <span>for every new item below. A price you type on an item is kept.</span>
            <label className="flex items-center gap-1 basis-full" data-testid="receive-reprice-row">
              <input type="checkbox" checked={reprice} onChange={(e) => setReprice(e.target.checked)} disabled={!(+markup > 0)}
                     data-testid="receive-reprice" />
              Also re-price existing items this adds to (their landing price is averaged with what arrives, then × the multiplier)
            </label>
          </label>
        )}
        {!plan ? (
          <div className="p-10 flex justify-center"><Loader2 className="animate-spin" /></div>
        ) : plan.loaded_by_invoice ? (
          <div className="p-10 text-center text-sm text-[var(--ink-3)]" data-testid="receive-loaded-by-invoice">
            This order's goods were loaded into stock from the vendor's invoice ({plan.loaded_by_invoice} in Materials),
            so there is nothing to receive here.
          </div>
        ) : !open.length ? (
          <div className="p-10 text-center text-sm text-[var(--ink-3)]">Everything on this order has been received.</div>
        ) : (
          <div className="mt-3 mx-5 overflow-y-auto divide-y divide-[var(--border)] border border-[var(--border)] rounded-lg" data-testid="receive-rows">
            {plan.lines.map((l, i) => l.remaining > 0 && (
              <div key={l.index} className="p-3 flex gap-3 items-start text-sm" data-testid={`receive-row-${i}`}>
                <div className="w-16 h-16 shrink-0 rounded bg-[var(--surface-2)] overflow-hidden flex items-center justify-center">
                  {l.thumb ? <img src={l.thumb} alt="" className="w-full h-full object-cover" /> : <PackageCheck size={18} className="text-[var(--ink-3)]" />}
                </div>
                <div className="flex-1 min-w-0 space-y-2">
                  <div className="flex flex-wrap items-center gap-x-4 gap-y-1">
                    <span className="font-medium truncate max-w-md" title={l.description}>{l.description}</span>
                    <span className="text-xs text-[var(--ink-3)]">ordered {l.qty}, received {l.received}</span>
                    {l.landing_cost != null && <span className="text-xs text-[var(--ink-3)]">landing <b className="font-mono">{inrFull(l.landing_cost)}</b> each</span>}
                  </div>
                  <div className="flex flex-wrap items-center gap-2">
                    <label className="text-xs text-[var(--ink-3)]">Arrived
                      <input type="number" min="0" max={l.remaining} value={rows[i].qty} onChange={(e) => set(i, { qty: e.target.value })}
                             className="ml-1 w-20 px-2 py-1 rounded border border-[var(--border)] text-right font-mono" data-testid={`receive-qty-${i}`} />
                    </label>
                    <label className="text-xs text-[var(--ink-3)]" title="How many stock units one ordered unit holds, e.g. 1 box = 4 chairs">
                      × <input type="number" min="0" step="any" value={rows[i].perUnit} onChange={(e) => changePerUnit(i, e.target.value)}
                               aria-label={`Stock units per ${l.unit || "ordered unit"} on line ${i + 1}`}
                               className="w-16 px-2 py-1 rounded border border-[var(--border)] text-right font-mono" data-testid={`receive-per-unit-${i}`} />
                      <input value={rows[i].stockUnit} onChange={(e) => set(i, { stockUnit: e.target.value })} placeholder={l.unit || "pcs"}
                             aria-label={`Stock unit on line ${i + 1}`} maxLength={12}
                             className="ml-1 w-16 px-2 py-1 rounded border border-[var(--border)]" data-testid={`receive-stock-unit-${i}`} />
                      {(+rows[i].perUnit || 1) !== 1 && (
                        <span className="ml-1" data-testid={`receive-stock-qty-${i}`}>
                          = <b className="font-mono">{+((+rows[i].qty || 0) * (+rows[i].perUnit || 0)).toFixed(3)}</b> {rows[i].stockUnit || l.unit || "pcs"} into stock
                        </span>
                      )}
                    </label>
                    {l.linked ? (
                      <span className="text-xs">→ <b>{l.linked.sku}</b> {l.linked.name} (in stock {l.linked.qty})</span>
                    ) : (
                      <select value={rows[i].mode} onChange={(e) => set(i, { mode: e.target.value })} aria-label={`Where line ${i + 1} goes`}
                              className="px-2 py-1 rounded border border-[var(--border)] text-xs" data-testid={`receive-mode-${i}`}>
                        <option value="new">New stock item</option>
                        <option value="existing">Add to an existing item</option>
                      </select>
                    )}
                  </div>
                  {!l.linked && rows[i].mode === "existing" && (
                    <div className="max-w-md">
                      <SearchSelect options={stockOptions} value={rows[i].item_id} onChange={(id) => set(i, { item_id: id })}
                                    placeholder="Search stock by code, name or model…" emptyLabel="No stock items" testId={`receive-item-${i}`} />
                      {l.match && <div className="text-[11px] text-[var(--ink-3)] mt-1">Same model in stock: {l.match.sku} {l.match.name}</div>}
                    </div>
                  )}
                  {!l.linked && rows[i].mode === "new" && (
                    <div className="grid grid-cols-2 md:grid-cols-5 gap-2">
                      <Field label="Code" value={rows[i].item.sku} onChange={(v) => setItem(i, { sku: v })} testId={`receive-sku-${i}`} />
                      <Field label="Name" value={rows[i].item.name} onChange={(v) => setItem(i, { name: v })} cls="md:col-span-2" testId={`receive-name-${i}`} />
                      <Field label="Model no" value={rows[i].item.model_no} onChange={(v) => setItem(i, { model_no: v })} />
                      <Field label={rows[i].mrpTyped ? "MRP (typed)" : "MRP"} type="number" value={rows[i].item.mrp}
                             onChange={(v) => { setItem(i, { mrp: v }); set(i, { mrpTyped: true }); }} testId={`receive-mrp-${i}`} />
                      <label className="text-[11px] text-[var(--ink-3)] md:col-span-2">Category
                        <select value={rows[i].item.category} onChange={(e) => setItem(i, { category: e.target.value })}
                                className="mt-0.5 w-full px-2 py-1 rounded border border-[var(--border)] text-sm text-[var(--ink)]">
                          <option value="">—</option>
                          {plan.categories.map((c) => <option key={c}>{c}</option>)}
                        </select>
                      </label>
                      <Field label="Material (on the price tag)" value={rows[i].item.material_finish} onChange={(v) => setItem(i, { material_finish: v })} cls="md:col-span-2" testId={`receive-material-${i}`} />
                      <Field label="Dimensions (on the price tag)" value={rows[i].item.dimensions} onChange={(v) => setItem(i, { dimensions: v })} cls="col-span-2 md:col-span-1" testId={`receive-dimensions-${i}`} />
                    </div>
                  )}
                </div>
              </div>
            ))}
          </div>
        )}
        {newPieces >= 2 && !plan?.loaded_by_invoice && (
          <div className="mx-5 mt-3 px-3 py-2 rounded-lg border border-[var(--border)] bg-[var(--surface-2)] text-sm flex flex-wrap items-center gap-2" data-testid="receive-as-set">
            <label className="inline-flex items-center gap-2">
              <input type="checkbox" checked={asSet} onChange={(e) => setAsSet(e.target.checked)} disabled={busy}
                     className="accent-[var(--brand)]" data-testid="receive-as-set-tick" />
              These {newPieces} new items are pieces of one set (like a 3+2 sofa billed a line each)
            </label>
            {asSet && (
              <input value={setName} onChange={(e) => setSetName(e.target.value)} maxLength={120} disabled={busy}
                     placeholder="Set name, e.g. Aria sofa 3+2" data-testid="receive-set-name"
                     className="flex-1 min-w-[12rem] px-3 py-1.5 rounded-lg border border-[var(--border)] bg-white text-sm" />
            )}
          </div>
        )}
        <div className="px-5 py-4 mt-3 border-t border-[var(--border)] flex justify-end gap-2">
          <button type="button" className="btn-ghost text-sm" onClick={onClose} disabled={busy}>Cancel</button>
          {open.length > 0 && !plan?.loaded_by_invoice && (
            <button type="button" className="btn-primary text-sm disabled:opacity-50" disabled={busy} onClick={receive} data-testid="receive-save">
              {busy ? "Receiving…" : "Receive into stock"}
            </button>
          )}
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
