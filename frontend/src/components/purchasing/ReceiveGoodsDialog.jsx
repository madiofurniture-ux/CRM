import { useEffect, useMemo, useState } from "react";
import { Loader2, PackageCheck, X } from "lucide-react";
import { toast } from "sonner";
import api, { formatApiError } from "@/lib/api";
import SearchSelect from "@/components/SearchSelect";
import { inrFull } from "@/lib/format";

/**
 * Purchase Orders → Receive goods: what arrived, line by line, into stock. A line already linked to a stock item
 * just adds to it; otherwise it goes to an existing item (a same-model item is suggested) or to a new one made from
 * the line: code, name, model no, category and MRP (landing cost × markup) to check, sizes and the vendor's
 * pictures carried over. docs/PURCHASE_RECEIPT.md
 */
export default function ReceiveGoodsDialog({ poId, onClose, onDone }) {
  const [plan, setPlan] = useState(null);
  const [rows, setRows] = useState([]);
  const [stock, setStock] = useState([]);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    api.get(`/purchase-orders/${poId}/receive-plan`, { skipCache: true }).then(({ data }) => {
      setPlan(data);
      setRows(data.lines.map((l) => ({
        qty: l.remaining,
        mode: l.linked ? "linked" : l.match ? "existing" : "new",
        item_id: l.match?.id || "",
        item: { sku: l.new_item.sku, name: l.new_item.name, model_no: l.new_item.model_no || "",
                category: l.new_item.category || "", mrp: l.new_item.mrp || 0 },
      })));
    }).catch((e) => { toast.error(formatApiError(e.response?.data?.detail) || "Couldn't open the receipt"); onClose(); });
    api.get("/inventory").then(({ data }) => setStock(data || [])).catch(() => setStock([]));
  }, [poId]); // eslint-disable-line react-hooks/exhaustive-deps -- once per PO

  const stockOptions = useMemo(() => stock.map((s) => ({ id: s.id, label: `${s.sku} — ${s.name}`, sub: s.model_no || "" })), [stock]);
  const set = (i, patch) => setRows((rs) => rs.map((r, k) => (k === i ? { ...r, ...patch } : r)));
  const setItem = (i, patch) => setRows((rs) => rs.map((r, k) => (k === i ? { ...r, item: { ...r.item, ...patch } } : r)));

  const receive = async () => {
    const lines = [];
    for (const [i, r] of rows.entries()) {
      const l = plan.lines[i];
      const qty = +r.qty || 0;
      if (qty <= 0) continue;
      if (qty > l.remaining + 0.005) { toast.error(`Line ${i + 1}: only ${l.remaining} still to come`); return; }
      const entry = { index: l.index, qty };
      if (r.mode === "existing") {
        if (!r.item_id) { toast.error(`Line ${i + 1}: pick the stock item`); return; }
        entry.item_id = r.item_id;
      } else if (r.mode === "new") {
        if (!r.item.sku.trim() || !r.item.name.trim()) { toast.error(`Line ${i + 1}: a new item needs a code and a name`); return; }
        entry.new_item = { ...r.item, mrp: +r.item.mrp || 0 };
      }
      lines.push(entry);
    }
    if (!lines.length) { toast.error("Enter what arrived"); return; }
    setBusy(true);
    try {
      const { data } = await api.post(`/purchase-orders/${poId}/receive`, { lines }, { timeout: 180000 });
      const made = data.created_items?.length || 0;
      toast.success(`Received into stock${made ? `: ${made} new item${made === 1 ? "" : "s"} added` : ""}`);
      onDone?.(data);
    } catch (e) {
      toast.error(formatApiError(e.response?.data?.detail) || "Couldn't receive the goods");
    } finally { setBusy(false); }
  };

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
        {!plan ? (
          <div className="p-10 flex justify-center"><Loader2 className="animate-spin" /></div>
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
                      <Field label="MRP" type="number" value={rows[i].item.mrp} onChange={(v) => setItem(i, { mrp: v })} testId={`receive-mrp-${i}`} />
                      <label className="text-[11px] text-[var(--ink-3)] md:col-span-2">Category
                        <select value={rows[i].item.category} onChange={(e) => setItem(i, { category: e.target.value })}
                                className="mt-0.5 w-full px-2 py-1 rounded border border-[var(--border)] text-sm text-[var(--ink)]">
                          <option value="">—</option>
                          {plan.categories.map((c) => <option key={c}>{c}</option>)}
                        </select>
                      </label>
                    </div>
                  )}
                </div>
              </div>
            ))}
          </div>
        )}
        <div className="px-5 py-4 mt-3 border-t border-[var(--border)] flex justify-end gap-2">
          <button type="button" className="btn-ghost text-sm" onClick={onClose} disabled={busy}>Cancel</button>
          {open.length > 0 && (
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
