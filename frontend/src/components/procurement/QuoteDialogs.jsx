import { useState } from "react";
import { X, Trophy } from "lucide-react";
import { toast } from "sonner";
import api, { formatApiError } from "@/lib/api";
import { inrFull, todayIST } from "@/lib/format";
import { GST_SLABS } from "@/lib/constants";
import { BILLING_CHOICES } from "@/lib/vendorOrders";
import { quoteMath, fmtQty, lineSize } from "@/lib/procurement";

const input = "w-full px-3 py-2 rounded-lg border border-[var(--border)] bg-white text-sm outline-none focus:border-[var(--brand)]";
const L = ({ children, htmlFor }) => <label htmlFor={htmlFor} className="text-[11px] font-semibold uppercase tracking-wider text-[var(--ink-3)] block mb-1">{children}</label>;

function Shell({ title, onClose, children, footer, testid }) {
  return (
    <div className="fixed inset-0 bg-black/40 z-50 flex items-center justify-center p-2 sm:p-4" onClick={onClose}>
      <div role="dialog" aria-modal="true" aria-label={title} data-testid={testid}
        className="bg-white rounded-xl border w-full max-w-2xl max-h-[94vh] overflow-y-auto" onClick={(e) => e.stopPropagation()}>
        <div className="flex items-center justify-between px-5 py-4 border-b sticky top-0 bg-white z-10">
          <h3 className="font-heading font-semibold text-lg">{title}</h3>
          <button onClick={onClose} aria-label="Close" className="p-1.5 rounded-md hover:bg-[var(--surface-hover)]"><X size={16} /></button>
        </div>
        <div className="p-5 space-y-4">{children}</div>
        <div className="flex justify-end gap-2 px-5 py-4 border-t sticky bottom-0 bg-white">{footer}</div>
      </div>
    </div>
  );
}

/** Record (or correct) what one vendor quoted: a rate per item, or one total; GST, billing, their quote no.,
 * validity and lead time. The server works the totals out again. */
export function RecordQuoteDialog({ rfq, response, label, onClose, onDone }) {
  const lines = rfq.lines || [];
  const [f, setF] = useState(() => ({
    rates: Object.fromEntries(lines.map((l) => [l.id, response.rates?.[l.id] ?? ""])),
    actual_amount: response.actual_amount || "", tax_rate: String(response.tax_rate ?? 18),
    billing_pct: response.billing_pct == null ? "100" : String(response.billing_pct),
    vendor_ref: response.vendor_ref || "", quote_date: response.quote_date || todayIST(),
    valid_until: response.valid_until || "", lead_time_days: response.lead_time_days || "",
    terms: response.terms || "", notes: response.notes || "",
  }));
  const [byLine, setByLine] = useState(lines.length > 0 && (Object.keys(response.rates || {}).length > 0 || !response.actual_amount));
  const [saving, setSaving] = useState(false);
  const set = (patch) => setF((x) => ({ ...x, ...patch }));
  const m = quoteMath(lines, byLine ? f.rates : {}, f.actual_amount, f.tax_rate, f.billing_pct);

  const save = async () => {
    if (m.actual <= 0) { toast.error(byLine ? "Enter the vendor's rate for at least one item" : "Enter the vendor's total before GST"); return; }
    setSaving(true);
    try {
      const body = { ...f, rates: byLine ? f.rates : {}, actual_amount: byLine ? 0 : m.actual, billing_pct: Number(f.billing_pct) };
      const { data } = await api.put(`/vendor-rfqs/${rfq.id}/vendors/${response.id}/quote`, body);
      toast.success(`Quote from ${label} saved`);
      onDone?.(data);
    } catch (e) { toast.error(formatApiError(e.response?.data?.detail) || "Could not save the quote"); }
    finally { setSaving(false); }
  };

  return (
    <Shell title={`Quote from ${label}`} onClose={onClose} testid="rfq-quote-dialog"
      footer={<>
        <button type="button" className="btn-ghost" onClick={onClose}>Cancel</button>
        <button type="button" className="btn-primary" onClick={save} disabled={saving} data-testid="rfq-quote-save">{saving ? "Saving…" : "Save quote"}</button>
      </>}>
      {lines.length > 0 && (
        <div className="inline-flex rounded-lg bg-[var(--surface-2)] p-0.5 text-sm">
          <button type="button" className={`px-3 py-1 rounded-md ${byLine ? "bg-white shadow-sm font-medium" : ""}`} onClick={() => setByLine(true)} data-testid="rfq-quote-by-line">Rate per item</button>
          <button type="button" className={`px-3 py-1 rounded-md ${!byLine ? "bg-white shadow-sm font-medium" : ""}`} onClick={() => setByLine(false)} data-testid="rfq-quote-total">One total</button>
        </div>
      )}
      {byLine && lines.length > 0 ? (
        <table className="w-full text-sm">
          <thead className="text-[11px] text-[var(--ink-3)]"><tr><th className="text-left py-1">Item</th><th className="text-right py-1">Qty</th><th className="text-right py-1 w-36">Rate (before GST)</th><th className="text-right py-1">Amount</th></tr></thead>
          <tbody>
            {lines.map((l) => (
              <tr key={l.id} className="border-t">
                <td className="py-1.5 pr-2">{l.description}<span className="block text-xs text-[var(--ink-3)]">{[lineSize(l), l.specs].filter(Boolean).join(" · ")}</span></td>
                <td className="py-1.5 text-right">{fmtQty(l.qty)} {l.unit}</td>
                <td className="py-1.5 pl-2"><input type="number" min="0" aria-label={`Rate for ${l.description}`} className={`${input} text-right`} value={f.rates[l.id]}
                  onChange={(e) => set({ rates: { ...f.rates, [l.id]: e.target.value } })} data-testid={`rfq-rate-${l.id}`} /></td>
                <td className="py-1.5 text-right font-mono">{Number(f.rates[l.id]) > 0 ? inrFull(Number(f.rates[l.id]) * Number(l.qty)) : "—"}</td>
              </tr>
            ))}
          </tbody>
        </table>
      ) : (
        <div>
          <L htmlFor="rfq-q-amount">Vendor's total before GST *</L>
          <input id="rfq-q-amount" type="number" min="0" className={input} value={f.actual_amount} onChange={(e) => set({ actual_amount: e.target.value })} data-testid="rfq-quote-amount" />
        </div>
      )}
      <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
        <div>
          <L htmlFor="rfq-q-gst">GST %</L>
          <select id="rfq-q-gst" className={input} value={f.tax_rate} onChange={(e) => set({ tax_rate: e.target.value })}>
            {(GST_SLABS || [0, 5, 12, 18, 28]).map((g) => <option key={g} value={String(g)}>{g}%</option>)}
          </select>
        </div>
        <div>
          <L htmlFor="rfq-q-bill">Billing</L>
          <select id="rfq-q-bill" className={input} value={f.billing_pct} onChange={(e) => set({ billing_pct: e.target.value })}>
            {BILLING_CHOICES.map((b) => <option key={b.value} value={b.value}>{b.label}</option>)}
          </select>
        </div>
        <div>
          <L htmlFor="rfq-q-ref">Vendor's quote no.</L>
          <input id="rfq-q-ref" className={input} value={f.vendor_ref} onChange={(e) => set({ vendor_ref: e.target.value })} data-testid="rfq-quote-ref" />
        </div>
        <div>
          <L htmlFor="rfq-q-date">Quote date</L>
          <input id="rfq-q-date" type="date" className={input} value={f.quote_date} onChange={(e) => set({ quote_date: e.target.value })} />
        </div>
        <div>
          <L htmlFor="rfq-q-valid">Valid until</L>
          <input id="rfq-q-valid" type="date" className={input} value={f.valid_until} onChange={(e) => set({ valid_until: e.target.value })} data-testid="rfq-quote-valid" />
        </div>
        <div>
          <L htmlFor="rfq-q-lead">Lead time (days)</L>
          <input id="rfq-q-lead" type="number" min="0" className={input} value={f.lead_time_days} onChange={(e) => set({ lead_time_days: e.target.value })} data-testid="rfq-quote-lead" />
        </div>
        <div className="sm:col-span-2">
          <L htmlFor="rfq-q-terms">Terms (payment, transport, installation…)</L>
          <textarea id="rfq-q-terms" rows={2} className={input} value={f.terms} onChange={(e) => set({ terms: e.target.value })} />
        </div>
      </div>
      <dl className="grid grid-cols-3 gap-2 rounded-lg bg-[var(--surface-2)] p-3 text-sm" data-testid="rfq-quote-math">
        <div><dt className="text-xs text-[var(--ink-3)]">Before GST</dt><dd className="font-mono">{inrFull(m.actual)}</dd></div>
        <div><dt className="text-xs text-[var(--ink-3)]">GST</dt><dd className="font-mono">{inrFull(m.tax)}</dd></div>
        <div><dt className="text-xs text-[var(--ink-3)]">Total</dt><dd className="font-mono font-semibold">{inrFull(m.final)}</dd></div>
      </dl>
    </Shell>
  );
}

/** Choose one vendor's quote: it becomes a vendor order, and every other quote on the request is closed. */
export function AwardDialog({ rfq, response, label, onClose, onDone }) {
  const [saving, setSaving] = useState(false);
  const [status, setStatus] = useState("Confirmed");
  const others = (rfq.responses || []).filter((r) => r.id !== response.id);
  const expired = response.status === "Expired";
  const choose = async () => {
    setSaving(true);
    try {
      const { data } = await api.post(`/vendor-rfqs/${rfq.id}/award`, { response_id: response.id, status, accept_expired: expired });
      toast.success(`Vendor order ${data.order.order_code} created`);
      onDone?.(data);
    } catch (e) { toast.error(formatApiError(e.response?.data?.detail) || "Could not choose this quote"); }
    finally { setSaving(false); }
  };
  return (
    <Shell title={`Choose ${label}'s quote`} onClose={onClose} testid="rfq-award-dialog"
      footer={<>
        <button type="button" className="btn-ghost" onClick={onClose}>Cancel</button>
        <button type="button" className="btn-primary inline-flex items-center gap-1.5" onClick={choose} disabled={saving} data-testid="rfq-award-confirm"><Trophy size={14} /> {saving ? "Creating…" : "Choose and create vendor order"}</button>
      </>}>
      <p className="text-sm">A vendor order for <b>{inrFull(response.final_total)}</b> is created with {label}, linked to this request{rfq.quote_id ? ", the customer quotation" : ""}{rfq.project_id ? " and the project" : ""}.</p>
      {expired && <p className="text-sm rounded border border-orange-300 bg-orange-50 px-3 py-2">This quote's validity ran out on {response.valid_until}. Choose it only if the vendor has confirmed they still hold the price.</p>}
      {others.length > 0 && <p className="text-sm text-[var(--ink-2)]">The other {others.length === 1 ? "vendor" : `${others.length} vendors`} will be closed: quotes as Lost (or Expired), anyone who didn't reply as No response. This can't be undone.</p>}
      <div className="max-w-xs">
        <L htmlFor="rfq-award-status">Vendor order status</L>
        <select id="rfq-award-status" className={input} value={status} onChange={(e) => setStatus(e.target.value)}>
          <option>Confirmed</option><option>Quoted</option><option>In Production</option>
        </select>
      </div>
    </Shell>
  );
}
