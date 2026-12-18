import { useEffect, useMemo, useRef, useState } from "react";
import { AlertTriangle, CheckCircle2, FileText, Loader2, Receipt, Trash2, Upload, X } from "lucide-react";
import { toast } from "sonner";
import api, { formatApiError } from "@/lib/api";
import { fmtDate, inrFull } from "@/lib/format";

const STATUS = {
  same: { label: "Matches", cls: "text-emerald-700 bg-emerald-50" },
  different: { label: "Different", cls: "text-amber-800 bg-amber-50" },
  po_only: { label: "Not on invoice", cls: "text-red-700 bg-red-50" },
  invoice_only: { label: "Not on PO", cls: "text-blue-700 bg-blue-50" },
};
const CHOICE = { different: "Use invoice figures", po_only: "Remove from PO", invoice_only: "Add to PO" };
const DIFF = { qty: "qty", rate: "rate", gst: "GST" };

/**
 * Purchase Orders → Attach invoice: read the vendor's invoice, see it beside the PO line by line, tick the
 * differences the PO should take, attach. The invoice and its file stay on the PO. docs/PO_INVOICES.md
 */
export default function PoInvoiceDialog({ po, draft = null, onClose, onDone }) {
  const fileRef = useRef(null);
  const [inv, setInv] = useState(null);           // the reading, before it is attached
  const [use, setUse] = useState({});             // row index -> take the invoice's figures
  const [attached, setAttached] = useState([]);
  const [busy, setBusy] = useState(false);
  // Landing cost (people who may see landing prices): the billed share, what the person called a charge or a product,
  // costs outside the vendor's bill, and how it is all spread. The server works the figures out (/preview).
  const [billing, setBilling] = useState(100);
  const [charge, setCharge] = useState({});           // row -> true / false, only where the person changed it
  const [extra, setExtra] = useState([]);
  const [split, setSplit] = useState("value");
  const [preview, setPreview] = useState(null);

  const loadAttached = () => api.get(`/purchase-orders/${po.id}/invoices`, { skipCache: true })
    .then(({ data }) => setAttached(data || [])).catch(() => setAttached([]));
  useEffect(() => { loadAttached(); }, [po.id]); // eslint-disable-line react-hooks/exhaustive-deps

  // A reading, from an upload here or already made (Document Inbox → approved supplier bill, docs/DOCUMENT_INBOX.md).
  const take = (data) => {
    setInv(data);
    setCharge({});
    setExtra(po.extra_costs || []);
    setSplit(po.cost_split || "value");
    setPreview(null);
    if (data.po_billing_pct !== undefined) {
      // An invoice at a steady fraction of the PO's prices was billed at that share: take its rates and bill the PO
      // at that % (ticked for the person to see, and to untick).
      const share = data.suggested_billing_pct || data.po_billing_pct;
      setBilling(share);
      if (data.suggested_billing_pct) {
        setUse(Object.fromEntries(data.rows.map((r, i) => [i, r.status === "different" || (r.status === "invoice_only" && r.invoice?.is_charge)])
          .filter(([, v]) => v)));
      }
    }
  };
  useEffect(() => { if (draft) take(draft); }, [draft?.id]); // eslint-disable-line react-hooks/exhaustive-deps

  const read = async (file) => {
    if (!file) return;
    setBusy(true);
    setInv(null);
    setUse({});
    try {
      const fd = new FormData();
      fd.append("file", file);
      const { data } = await api.post(`/purchase-orders/${po.id}/invoice`, fd, { timeout: 180000 });
      take(data);
    } catch (e) {
      toast.error(formatApiError(e.response?.data?.detail) || "Couldn't read that invoice");
    } finally { setBusy(false); }
  };

  const landing = inv?.po_billing_pct !== undefined;          // this person may see and set landing prices
  const isCharge = (r, i) => (i in charge ? charge[i] : !!(r.po?.is_charge || r.invoice?.is_charge));
  const choices = () => ({
    use_invoice: Object.keys(use).filter((k) => use[k]).map(Number),
    charge,
    ...(landing ? { billing_pct: +billing || 100, extra_costs: extra.filter((c) => c.label || +c.amount), cost_split: split } : {}),
  });

  // The landing prices after these choices, from the server (one place does the arithmetic).
  const choiceKey = JSON.stringify([use, charge, billing, extra, split, inv?.id]);
  useEffect(() => {
    if (!inv || !landing) return undefined;
    let gone = false;
    const t = setTimeout(() => {
      api.post(`/purchase-orders/${po.id}/invoice/${inv.id}/preview`, choices())
        .then(({ data }) => { if (!gone) setPreview(data); })
        .catch(() => { if (!gone) setPreview(null); });
    }, 300);
    return () => { gone = true; clearTimeout(t); };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [choiceKey]);

  const attach = async () => {
    setBusy(true);
    try {
      const { data } = await api.post(`/purchase-orders/${po.id}/invoice/${inv.id}/attach`, choices());
      const a = data.invoice.applied;
      toast.success(a.changed || a.added || a.removed
        ? `Invoice attached: ${a.changed} changed, ${a.added} added, ${a.removed} removed`
        : "Invoice attached; the PO is unchanged");
      onDone?.(data.po);
    } catch (e) {
      toast.error(formatApiError(e.response?.data?.detail) || "Couldn't attach the invoice");
    } finally { setBusy(false); }
  };

  const openFile = async (docId) => {
    try {
      const { data } = await api.get(`/documents/${docId}/file`, { responseType: "blob", skipCache: true });
      window.open(URL.createObjectURL(data), "_blank", "noopener");
    } catch { toast.error("Couldn't open the file"); }
  };

  const detach = async (x) => {
    if (!window.confirm(`Take invoice ${x.invoice_no || ""} off this PO? Changes it made to the PO's lines stay.`)) return;
    try {
      await api.delete(`/purchase-orders/${po.id}/invoices/${x.id}`);
      loadAttached();
    } catch (e) { toast.error(formatApiError(e.response?.data?.detail) || "Couldn't remove it"); }
  };

  const diffs = inv ? inv.rows.filter((r) => r.status !== "same").length : 0;
  const totalGap = inv ? Math.round((inv.grand_total - (inv.po_totals?.grand_total || 0)) * 100) / 100 : 0;
  return (
    <div className="fixed inset-0 bg-black/40 z-[60] flex items-center justify-center p-4" onClick={onClose}>
      <div className="bg-white rounded-2xl w-full max-w-4xl max-h-[92vh] overflow-y-auto shadow-xl" onClick={(e) => e.stopPropagation()}
        data-testid="po-invoice-dialog">
        <div className="px-5 py-4 border-b flex items-center justify-between sticky top-0 bg-white z-10">
          <div>
            <h3 className="font-heading font-semibold flex items-center gap-2"><Receipt size={17} /> Vendor invoice for {po.po_no}</h3>
            <p className="text-xs text-[var(--ink-3)]">{po.vendor_name} · PO total {inrFull(po.grand_total)}</p>
          </div>
          <button onClick={onClose} className="p-1.5 rounded-md hover:bg-[var(--surface-hover)]" aria-label="Close"><X size={16} /></button>
        </div>

        <div className="p-5 space-y-4">
          {attached.length > 0 && (
            <div className="rounded-lg border border-[var(--border)] divide-y" data-testid="po-invoices-attached">
              {attached.map((x) => (
                <div key={x.id} className="px-3 py-2 flex flex-wrap items-center gap-3 text-sm">
                  <CheckCircle2 size={15} className="text-emerald-600" />
                  <b>{x.invoice_no || "Invoice"}</b>
                  <span className="text-[var(--ink-3)]">{fmtDate(x.date)}</span>
                  <span className="font-mono">{inrFull(x.grand_total)}</span>
                  <span className="text-xs text-[var(--ink-3)]">attached by {x.attached_by} · {fmtDate(x.attached_at)}</span>
                  <div className="flex-1" />
                  {x.document_id && <button type="button" className="btn-ghost text-xs" onClick={() => openFile(x.document_id)}><FileText size={13} /> Open</button>}
                  <button type="button" className="btn-ghost text-xs text-red-600" onClick={() => detach(x)} aria-label="Remove invoice"><Trash2 size={13} /></button>
                </div>
              ))}
            </div>
          )}

          <div className="flex flex-wrap items-center gap-3">
            <button type="button" className="btn-primary text-sm disabled:opacity-60" disabled={busy} onClick={() => fileRef.current?.click()}
              data-testid="po-invoice-pick">
              {busy && !inv ? <Loader2 size={15} className="animate-spin" /> : <Upload size={15} />}
              {busy && !inv ? "Reading the invoice…" : inv ? "Read a different file" : "Choose the invoice (PDF, Excel or photo)"}
            </button>
            <input ref={fileRef} type="file" hidden accept=".pdf,.xlsx,.xls,.csv,image/*" data-testid="po-invoice-input"
              onChange={(e) => { read(e.target.files?.[0]); e.target.value = ""; }} />
            {!inv && <span className="text-xs text-[var(--ink-3)]">Nothing on the PO changes until you press Attach.</span>}
          </div>

          {inv && (
            <>
              <div className="grid grid-cols-2 md:grid-cols-4 gap-2 text-sm">
                <Box label="Invoice" value={inv.invoice_no || "no number"} sub={fmtDate(inv.date)} />
                <Box label="Invoice total" value={inrFull(inv.grand_total)} sub={`before GST ${inrFull(inv.subtotal)}`} />
                <Box label="PO total" value={inrFull(inv.po_totals?.grand_total)} sub={`before GST ${inrFull(inv.po_totals?.subtotal)}`} />
                <Box label="Difference" value={Math.abs(totalGap) < 1 ? "None" : inrFull(totalGap)}
                  tone={Math.abs(totalGap) < 1 ? "ok" : "warn"} sub={diffs ? `${diffs} line(s) differ` : "every line matches"} />
              </div>

              {inv.warnings?.length > 0 && (
                <div className="rounded-lg border border-amber-300 bg-amber-50 px-3 py-2 text-sm text-amber-900 space-y-1" data-testid="po-invoice-warnings">
                  {inv.warnings.map((w) => <div key={w} className="flex gap-2"><AlertTriangle size={14} className="mt-0.5 shrink-0" />{w}</div>)}
                </div>
              )}

              <div className="overflow-x-auto">
                <table className="w-full text-sm" data-testid="po-invoice-rows">
                  <thead className="text-[11px] uppercase text-[var(--ink-3)] text-left">
                    <tr><th className="py-1 pr-2">Item</th><th className="pr-2">On the PO</th><th className="pr-2">On the invoice</th><th className="pr-2">Check</th><th className="pr-2">Change the PO?</th>{landing && <th>Is a</th>}</tr>
                  </thead>
                  <tbody>
                    {inv.rows.map((r, i) => (
                      <tr key={i} className="border-t border-[var(--border-light)] align-top">
                        <td className="py-2 pr-2 max-w-[220px]">{r.description}</td>
                        <td className="pr-2 font-mono text-xs whitespace-nowrap">{r.po ? <Fig line={r.po} diffs={r.differences} /> : "—"}</td>
                        <td className="pr-2 font-mono text-xs whitespace-nowrap">{r.invoice ? <Fig line={r.invoice} diffs={r.differences} /> : "—"}</td>
                        <td className="pr-2">
                          <span className={`text-xs px-2 py-0.5 rounded-full ${STATUS[r.status].cls}`}>{STATUS[r.status].label}</span>
                          {r.differences.length > 0 && <div className="text-[11px] text-[var(--ink-3)] mt-0.5">{r.differences.map((d) => DIFF[d]).join(", ")}</div>}
                        </td>
                        <td className="pr-2">
                          {CHOICE[r.status] ? (
                            <label className="inline-flex items-center gap-1.5 text-xs cursor-pointer">
                              <input type="checkbox" checked={!!use[i]} onChange={(e) => setUse({ ...use, [i]: e.target.checked })}
                                data-testid={`po-invoice-use-${i}`} /> {CHOICE[r.status]}
                            </label>
                          ) : <span className="text-xs text-[var(--ink-3)]">—</span>}
                        </td>
                        {landing && (
                          <td>
                            <select value={isCharge(r, i) ? "charge" : "product"} aria-label={`Is row ${i + 1} a charge or a product`}
                              onChange={(e) => setCharge({ ...charge, [i]: e.target.value === "charge" })}
                              className={`px-1.5 py-1 rounded border text-xs ${isCharge(r, i) ? "border-amber-300 bg-amber-50" : "border-[var(--border)]"}`}
                              data-testid={`po-invoice-kind-${i}`}>
                              <option value="product">Product</option>
                              <option value="charge">Charge</option>
                            </select>
                          </td>
                        )}
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
              {landing && inv.suggested_billing_pct && (
                <div className="rounded-lg border border-blue-300 bg-blue-50 px-3 py-2 text-sm text-blue-900" data-testid="po-invoice-share-hint">
                  This invoice bills about <b>{inv.suggested_billing_pct}%</b> of the PO's prices, every line alike: it looks half-billed. The
                  rates are ticked to be taken from the invoice and the PO is set to be billed at {inv.suggested_billing_pct}%, so each product's
                  landing cost is its billed rate grossed up again. Change it below if that isn't right.
                </div>
              )}
              {landing && (
                <div className="rounded-lg border border-[var(--border)] p-3 space-y-3" data-testid="po-invoice-landing">
                  <div className="text-sm font-semibold">Landing cost of the stock</div>
                  <div className="flex flex-wrap items-center gap-2 text-sm">
                    <label className="flex items-center gap-1.5">Vendor billed
                      <input type="number" min="1" max="100" value={billing} onChange={(e) => setBilling(e.target.value)}
                        className="w-20 px-2 py-1 rounded border border-[var(--border)] text-right font-mono" data-testid="po-invoice-billing" />%
                    </label>
                    {[50, 100].map((v) => (
                      <button key={v} type="button" onClick={() => setBilling(v)}
                        className={`px-2 py-1 rounded border text-xs ${+billing === v ? "border-[var(--brand)] text-[var(--brand)]" : "border-[var(--border)]"}`}>
                        {v === 50 ? "Half billing" : "Full bill"}
                      </button>
                    ))}
                    <span className="text-xs text-[var(--ink-3)]">of the real price; the rest is the cash part.</span>
                  </div>
                  <div className="space-y-1.5">
                    <div className="text-xs text-[var(--ink-3)]">Other costs not on the invoice (transport paid in cash, unloading…)</div>
                    {extra.map((c, i) => (
                      <div key={i} className="flex items-center gap-2">
                        <input value={c.label} onChange={(e) => setExtra(extra.map((x, j) => (j === i ? { ...x, label: e.target.value } : x)))}
                          placeholder="Label" aria-label={`Other cost ${i + 1}`} className="flex-1 min-w-0 px-2 py-1 rounded border border-[var(--border)] text-sm"
                          data-testid={`po-invoice-extra-label-${i}`} />
                        <input type="number" min="0" value={c.amount} aria-label={`Other cost ${i + 1} amount`}
                          onChange={(e) => setExtra(extra.map((x, j) => (j === i ? { ...x, amount: parseFloat(e.target.value) || 0 } : x)))}
                          className="w-28 px-2 py-1 rounded border border-[var(--border)] text-sm text-right font-mono" data-testid={`po-invoice-extra-amount-${i}`} />
                        <button type="button" className="p-1 rounded hover:bg-red-50 text-red-600" aria-label={`Remove other cost ${i + 1}`}
                          onClick={() => setExtra(extra.filter((_, j) => j !== i))}><Trash2 size={13} /></button>
                      </div>
                    ))}
                    <div className="flex flex-wrap items-center gap-3">
                      <button type="button" className="btn-ghost text-xs" onClick={() => setExtra([...extra, { label: "", amount: 0 }])}
                        data-testid="po-invoice-extra-add">+ Add a cost</button>
                      <label className="text-xs text-[var(--ink-3)] flex items-center gap-1.5">Spread charges and other costs over the products by
                        <select value={split} onChange={(e) => setSplit(e.target.value)} className="px-2 py-1 rounded border border-[var(--border)] bg-white text-xs"
                          data-testid="po-invoice-split">
                          <option value="value">their value</option>
                          <option value="qty">quantity</option>
                          <option value="equal">equally per line</option>
                        </select>
                      </label>
                    </div>
                  </div>
                  {preview ? (
                    <div className="overflow-x-auto" data-testid="po-invoice-preview">
                      <table className="w-full text-sm">
                        <thead className="text-[11px] uppercase text-[var(--ink-3)] text-left">
                          <tr><th className="py-1 pr-2">After attaching</th><th className="pr-2 text-right">Qty</th><th className="pr-2 text-right">Billed rate</th>
                            <th className="pr-2 text-right">GST</th><th className="text-right">Landing cost each</th></tr>
                        </thead>
                        <tbody>
                          {preview.lines.map((l, i) => (
                            <tr key={i} className="border-t border-[var(--border-light)]">
                              <td className="py-1 pr-2 max-w-[260px] truncate">{l.description || "—"}</td>
                              <td className="pr-2 text-right font-mono">{l.qty}</td>
                              <td className="pr-2 text-right font-mono">{inrFull(l.billed_rate)}</td>
                              <td className="pr-2 text-right font-mono">{l.tax_pct}%</td>
                              <td className="text-right font-mono" data-testid={`po-invoice-landing-${i}`}>
                                {l.is_charge ? <span className="text-xs text-amber-800">charge: spread</span> : inrFull(l.landing_unit)}
                              </td>
                            </tr>
                          ))}
                        </tbody>
                      </table>
                      <div className="mt-2 grid grid-cols-2 md:grid-cols-5 gap-2 text-xs">
                        <Box label="Vendor's bill" value={inrFull(preview.grand_total)} sub={`GST ${inrFull(preview.tax_total)}`} />
                        <Box label="Cash part" value={inrFull(preview.cash_part)} sub={`billed at ${preview.billing_pct}%`} />
                        <Box label="Real cost before GST" value={inrFull(preview.landing_total)} />
                        <Box label="Spread over products" value={inrFull(preview.spread_pool)} sub="charges + other costs" />
                        <Box label="Stock cost" value={inrFull(preview.stock_cost_total)} sub={`to pay ${inrFull(preview.payable_total)}`} />
                      </div>
                    </div>
                  ) : <div className="text-xs text-[var(--ink-3)]">Working out the landing prices…</div>}
                </div>
              )}
              <p className="text-xs text-[var(--ink-3)]">
                Ticked rows change the PO (its totals and approval follow, as for any edit). Unticked rows leave the PO as ordered.
                HSN codes missing on the PO are filled from the invoice either way.
              </p>
            </>
          )}
        </div>

        <div className="px-5 py-4 border-t flex items-center gap-2 sticky bottom-0 bg-white">
          <div className="flex-1" />
          <button className="btn-ghost" onClick={onClose}>Close</button>
          {inv && (
            <button className="btn-primary disabled:opacity-60" onClick={attach} disabled={busy} data-testid="po-invoice-attach">
              {busy ? "Attaching…" : "Attach invoice to PO"}
            </button>
          )}
        </div>
      </div>
    </div>
  );
}

function Box({ label, value, sub, tone }) {
  const cls = tone === "warn" ? "border-amber-300 bg-amber-50" : tone === "ok" ? "border-emerald-300 bg-emerald-50" : "border-[var(--border)]";
  return (
    <div className={`rounded-lg border p-2 ${cls}`}>
      <div className="text-[11px] text-[var(--ink-3)]">{label}</div>
      <div className="font-semibold">{value}</div>
      {sub && <div className="text-[11px] text-[var(--ink-3)]">{sub}</div>}
    </div>
  );
}

function Fig({ line, diffs }) {
  const hi = (k) => (diffs.includes(k) ? "bg-amber-100 rounded px-0.5" : "");
  return (
    <span>
      <span className={hi("qty")}>{line.qty}</span> × <span className={hi("rate")}>{inrFull(line.rate)}</span>
      {line.discount_pct ? ` −${line.discount_pct}%` : ""} · <span className={hi("gst")}>{line.tax_pct}%</span>
    </span>
  );
}
