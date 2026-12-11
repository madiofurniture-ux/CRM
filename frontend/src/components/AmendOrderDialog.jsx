import { useEffect, useMemo, useRef, useState } from "react";
import { toast } from "sonner";
import { X, Plus, Trash2, AlertTriangle, Info } from "lucide-react";
import api, { formatApiError } from "@/lib/api";
import { inrFull } from "@/lib/format";
import ProductPicker, { rateFromMrp } from "@/components/ProductPicker";

const num = (v) => (v === "" || v == null ? "" : Number(v));
const inputCls = "w-full px-2 py-1.5 text-sm rounded-lg border border-[var(--border)] outline-none focus:border-[var(--brand)] bg-white";

/**
 * Amend a sales order after its quotation was converted (docs/SALE_AMENDMENTS.md; GET/POST /sales/{id}/amend):
 * change, add or take off lines, quantities and prices, and the order's discount and transport, with the reason.
 * The server works out the new value, GST and balance as you type (POST /sales/{id}/amend/preview) and says what
 * stops the change (an issued invoice, pieces already on a delivery challan, more received than the new value).
 * Every amendment is kept with who, when, why and the order as it was.
 */
export default function AmendOrderDialog({ saleId, onClose, onSaved }) {
  const [form, setForm] = useState(null);
  const [lines, setLines] = useState([]);
  const [terms, setTerms] = useState({});
  const [reason, setReason] = useState("");
  const [preview, setPreview] = useState(null);
  const [previewError, setPreviewError] = useState("");
  const [loadError, setLoadError] = useState("");
  const [saving, setSaving] = useState(false);
  const [picking, setPicking] = useState(false);
  const seq = useRef(0);

  useEffect(() => {
    api.get(`/sales/${saleId}/amend`, { skipCache: true })
      .then(({ data }) => {
        setForm(data);
        setLines((data.lines || []).map((l) => ({ ...l, _key: l.id })));
        setTerms({ ...(data.terms || {}) });
      })
      .catch((e) => setLoadError(formatApiError(e?.response?.data?.detail) || "Couldn't open this order for amending."));
  }, [saleId]);

  const blocked = (form?.blockers || []).length > 0;
  const body = useMemo(() => ({
    lines: lines.map((l) => ({
      ...(l.id ? { id: l.id } : { sku: l.sku || "", hsn: l.hsn || "" }),
      description: l.description || "", qty: num(l.qty), rate: num(l.rate), unit: l.unit || "",
    })),
    terms: {
      discount: num(terms.discount) || 0, discount_pct: num(terms.discount_pct) || 0,
      transport: num(terms.transport) || 0, deal_price: num(terms.deal_price) || null,
      deal_price_basis: terms.deal_price_basis || "incl",
    },
  }), [lines, terms]);

  // The server's totals and checks, a moment after each change.
  useEffect(() => {
    if (!form || blocked) return undefined;
    const mine = ++seq.current;
    const t = setTimeout(() => {
      api.post(`/sales/${saleId}/amend/preview`, body)
        .then(({ data }) => { if (mine === seq.current) { setPreview(data); setPreviewError(""); } })
        .catch((e) => { if (mine === seq.current) { setPreview(null); setPreviewError(formatApiError(e?.response?.data?.detail) || "Couldn't work out the totals."); } });
    }, 350);
    return () => clearTimeout(t);
  }, [body, form, blocked, saleId]);

  const setLine = (i, patch) => setLines((ls) => ls.map((l, j) => (j === i ? { ...l, ...patch } : l)));
  const removeLine = (i) => setLines((ls) => ls.filter((_, j) => j !== i));
  const addTyped = () => setLines((ls) => [...ls, { _key: `new-${Date.now()}`, description: "", qty: 1, rate: 0, unit: "Nos" }]);
  const addProduct = (item) => {
    setLines((ls) => [...ls, { _key: `new-${item.sku}-${Date.now()}`, sku: item.sku, hsn: item.hsn || "",
                               description: item.name || item.sku, qty: 1, rate: rateFromMrp(item.mrp), unit: item.unit || "Nos" }]);
    setPicking(false);
  };

  const problems = preview?.problems || [];
  const canSave = !blocked && preview && !problems.length && reason.trim() && !saving;

  const save = async (e) => {
    e.preventDefault();
    if (!canSave) return;
    setSaving(true);
    try {
      const { data } = await api.post(`/sales/${saleId}/amend`, {
        ...body, reason: reason.trim(), base_amendment_count: form?.sale?.amendment_count || 0,
      });
      toast.success(`Order amended (amendment ${data?.amendment?.amendment_no || ""})`.replace(" ()", ""));
      onSaved?.(data);
    } catch (err) {
      toast.error(formatApiError(err?.response?.data?.detail) || "Couldn't save the amendment.");
    } finally {
      setSaving(false);
    }
  };

  const amountOf = (l, i) => {
    const p = preview?.lines?.[i];
    if (p && preview.lines.length === lines.length) return p.amount;
    return (Number(l.qty) || 0) * (Number(l.rate) || 0);
  };
  const sale = form?.sale || {};

  return (
    <div className="fixed inset-0 bg-black/40 backdrop-blur-sm z-50 flex items-center justify-center p-4" data-testid="amend-dialog">
      <div className="bg-white rounded-2xl border border-[var(--border)] w-full max-w-4xl shadow-xl overflow-hidden max-h-[94vh] flex flex-col">
        <div className="px-6 py-4 border-b border-[var(--border)] flex items-center justify-between bg-[var(--surface-2)]">
          <div>
            <h3 className="font-heading font-bold text-base text-[var(--ink)]">Amend order</h3>
            <p className="text-xs text-[var(--ink-3)]">
              {[sale.sale_no, sale.customer, sale.quote_ref && `from ${sale.quote_ref}`].filter(Boolean).join(" · ")}
            </p>
          </div>
          <button type="button" onClick={onClose} className="p-1 rounded-lg text-[var(--ink-3)] hover:bg-white" aria-label="Close">
            <X size={18} />
          </button>
        </div>

        {loadError && <p className="p-6 text-sm text-[var(--danger)]" data-testid="amend-load-error">{loadError}</p>}
        {!form && !loadError && <p className="p-6 text-sm text-[var(--ink-3)]">Loading the order…</p>}

        {form && blocked && (
          <div className="p-6 space-y-3" data-testid="amend-blocked">
            {form.blockers.map((b) => (
              <p key={b} className="flex gap-2 text-sm text-[var(--ink)]"><AlertTriangle size={16} className="text-[var(--danger)] shrink-0 mt-0.5" />{b}</p>
            ))}
            <div className="flex justify-end"><button type="button" className="lx-btn" onClick={onClose}>Close</button></div>
          </div>
        )}

        {form && !blocked && (
          <form onSubmit={save} className="flex-1 overflow-y-auto p-6 space-y-5">
            <p className="text-xs text-[var(--ink-3)] flex gap-1.5">
              <Info size={14} className="shrink-0 mt-px" />
              The quotation stays as it was offered. This changes the order, and the change is kept with your reason.
            </p>

            <div className="overflow-x-auto">
              <table className="w-full text-sm" data-testid="amend-lines">
                <thead className="text-[11px] text-[var(--ink-3)] uppercase tracking-wide">
                  <tr>
                    <th className="text-left py-1.5">Product</th>
                    <th className="text-right py-1.5 w-24">Qty</th>
                    <th className="text-right py-1.5 w-32">Rate (₹)</th>
                    <th className="text-right py-1.5 w-32">Amount</th>
                    <th className="w-8" />
                  </tr>
                </thead>
                <tbody>
                  {lines.map((l, i) => (
                    <tr key={l._key} className="border-t border-[var(--border)] align-top" data-testid={`amend-line-${i}`}>
                      <td className="py-1.5 pr-2">
                        <input className={inputCls} value={l.description || ""} placeholder="Description"
                               onChange={(e) => setLine(i, { description: e.target.value })} data-testid={`amend-desc-${i}`} />
                        <div className="text-[11px] text-[var(--ink-3)] mt-0.5">
                          {[l.sku, !l.id && "new line", l.on_challans > 0 && `${l.on_challans} on delivery challans`,
                            l.on_po && `on ${l.on_po}`].filter(Boolean).join(" · ")}
                        </div>
                      </td>
                      <td className="py-1.5 px-1">
                        <input type="number" min="0" step="any" className={`${inputCls} text-right font-mono`} value={l.qty ?? ""}
                               onChange={(e) => setLine(i, { qty: e.target.value })} data-testid={`amend-qty-${i}`} />
                      </td>
                      <td className="py-1.5 px-1">
                        <input type="number" min="0" step="any" className={`${inputCls} text-right font-mono`} value={l.rate ?? ""}
                               onChange={(e) => setLine(i, { rate: e.target.value })} data-testid={`amend-rate-${i}`} />
                      </td>
                      <td className="py-1.5 text-right font-mono">{inrFull(amountOf(l, i))}</td>
                      <td className="py-1.5 text-right">
                        <button type="button" onClick={() => removeLine(i)} className="p-1 rounded text-[var(--ink-3)] hover:text-[var(--danger)]"
                                aria-label="Remove line" title="Take this line off the order" data-testid={`amend-remove-${i}`}>
                          <Trash2 size={15} />
                        </button>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
              <div className="flex flex-wrap gap-2 mt-2">
                <button type="button" className="lx-btn" onClick={() => setPicking((p) => !p)} data-testid="amend-add-product"><Plus size={14} /> Add product</button>
                <button type="button" className="lx-btn" onClick={addTyped} data-testid="amend-add-line"><Plus size={14} /> Add typed line</button>
              </div>
              {picking && <div className="mt-2 max-w-lg"><ProductPicker onPick={addProduct} division={sale.division || ""} /></div>}
            </div>

            <div className="grid grid-cols-2 sm:grid-cols-4 gap-3">
              <Field label="Discount (₹)" value={terms.discount} onChange={(v) => setTerms({ ...terms, discount: v })} testid="amend-discount" />
              <Field label="Discount (%)" value={terms.discount_pct} onChange={(v) => setTerms({ ...terms, discount_pct: v })} testid="amend-discount-pct" />
              <Field label="Transport (₹)" value={terms.transport} onChange={(v) => setTerms({ ...terms, transport: v })} testid="amend-transport" />
              <Field label="Deal price (₹, optional)" value={terms.deal_price ?? ""} onChange={(v) => setTerms({ ...terms, deal_price: v })} testid="amend-deal" />
            </div>

            <Totals preview={preview} sale={sale} error={previewError} />

            {preview?.changes?.length > 0 && (
              <div className="text-xs text-[var(--ink-2)]" data-testid="amend-summary">
                <span className="font-semibold">What changes: </span>{preview.summary}
              </div>
            )}
            {(preview?.warnings || []).map((w) => (
              <p key={w} className="flex gap-2 text-xs text-[var(--ink-2)] bg-[var(--surface-2)] rounded-lg px-3 py-2" data-testid="amend-warning">
                <Info size={14} className="shrink-0 mt-px" />{w}
              </p>
            ))}
            {problems.map((p) => (
              <p key={p} className="flex gap-2 text-xs text-[var(--danger)]" data-testid="amend-problem">
                <AlertTriangle size={14} className="shrink-0 mt-px" />{p}
              </p>
            ))}

            <div>
              <label className="block text-xs font-semibold text-[var(--ink-2)] mb-1">Reason for the amendment *</label>
              <textarea rows={2} value={reason} onChange={(e) => setReason(e.target.value)} maxLength={500}
                        placeholder="What the customer asked for, say" className={inputCls} data-testid="amend-reason" />
            </div>

            <div className="flex items-center justify-end gap-2">
              <button type="button" onClick={onClose} className="px-4 py-2 text-xs font-semibold rounded-lg border border-[var(--border)] hover:bg-[var(--surface-2)]">Cancel</button>
              <button type="submit" disabled={!canSave} data-testid="amend-save"
                      className="px-5 py-2 text-xs font-semibold rounded-lg bg-[var(--brand)] text-white hover:opacity-90 shadow-sm disabled:opacity-60">
                {saving ? "Saving…" : "Save amendment"}
              </button>
            </div>
          </form>
        )}
      </div>
    </div>
  );
}

function Field({ label, value, onChange, testid }) {
  return (
    <div>
      <label className="block text-xs font-semibold text-[var(--ink-2)] mb-1">{label}</label>
      <input type="number" min="0" step="any" value={value ?? ""} onChange={(e) => onChange(e.target.value)}
             className={`${inputCls} text-right font-mono`} data-testid={testid} />
    </div>
  );
}

function Totals({ preview, sale, error }) {
  if (error) return <p className="text-xs text-[var(--danger)]" data-testid="amend-preview-error">{error}</p>;
  if (!preview) return <p className="text-xs text-[var(--ink-3)]">Working out the totals…</p>;
  const t = preview.totals || {};
  const rows = [
    ["Lines", t.subtotal],
    t.discount > 0 && ["Discount", -t.discount],
    t.transport > 0 && ["Transport", t.transport],
    ["GST", t.tax_total],
  ].filter(Boolean);
  return (
    <div className="grid sm:grid-cols-2 gap-4 text-sm" data-testid="amend-totals">
      <div className="space-y-1">
        {rows.map(([k, v]) => (
          <div key={k} className="flex justify-between"><span className="text-[var(--ink-3)]">{k}</span><span className="font-mono">{inrFull(v)}</span></div>
        ))}
      </div>
      <div className="space-y-1 bg-[var(--surface-2)] rounded-lg px-3 py-2">
        <div className="flex justify-between"><span>Order value now</span><span className="font-mono">{inrFull(preview.value_before ?? sale.value)}</span></div>
        <div className="flex justify-between font-semibold"><span>Amended value</span><span className="font-mono" data-testid="amend-new-value">{inrFull(preview.value_after)}</span></div>
        <div className="flex justify-between text-[var(--ink-3)]"><span>Received</span><span className="font-mono">{inrFull(preview.paid)}</span></div>
        <div className="flex justify-between"><span>New balance</span><span className="font-mono">{inrFull(preview.balance)}</span></div>
      </div>
    </div>
  );
}
