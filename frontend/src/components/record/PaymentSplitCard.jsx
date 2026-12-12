import { useCallback, useEffect, useState } from "react";
import { Landmark, AlertTriangle } from "lucide-react";
import { toast } from "sonner";
import { RelatedCard } from "@/components/record/RecordPage";
import CurrencyInput from "@/components/CurrencyInput";
import api, { formatApiError } from "@/lib/api";
import { fmtDateTime, inrFull } from "@/lib/format";

const round2 = (n) => Math.round((Number(n) || 0) * 100) / 100;

/** How the order's full value (GST included) is to be paid, by bank and in cash, and how much of each has come in
 * (GET/PUT/DELETE /sales/{id}/payment-split, docs/PAYMENT_SPLIT.md). The two parts always add up to the order value,
 * so the split never moves any of the order outside its tax invoice. Only the owner and the accountant can set it. */
export default function PaymentSplitCard({ saleId, refreshKey, testid = "payment-split" }) {
  const [view, setView] = useState(null);
  const [editing, setEditing] = useState(false);
  const [bank, setBank] = useState(0);
  const [saving, setSaving] = useState(false);

  const load = useCallback(() => api.get(`/sales/${saleId}/payment-split`, { skipCache: true })
    .then(({ data }) => setView(data)).catch(() => setView(null)), [saleId]);
  useEffect(() => { load(); }, [load, refreshKey]);

  if (!view?.legs) return null;
  const value = round2(view.value);
  const cash = round2(value - round2(bank));
  const startEdit = () => { setBank(view.plan ? view.plan.bank : value); setEditing(true); };

  const save = async () => {
    if (saving) return;
    if (bank < 0 || bank > value) { toast.error(`The bank part has to be between ₹0 and ${inrFull(value)}`); return; }
    setSaving(true);
    try {
      const { data } = await api.put(`/sales/${saleId}/payment-split`, { bank: round2(bank), cash });
      setView(data);
      setEditing(false);
      toast.success("Payment split saved");
      (data.warnings || []).forEach((w) => toast.warning(w));
    } catch (e) { toast.error(formatApiError(e.response?.data?.detail) || "Couldn't save the split"); }
    finally { setSaving(false); }
  };
  const clear = async () => {
    if (saving) return;
    setSaving(true);
    try { const { data } = await api.delete(`/sales/${saleId}/payment-split`); setView(data); setEditing(false); toast.success("Payment split removed"); }
    catch (e) { toast.error(formatApiError(e.response?.data?.detail) || "Couldn't remove the split"); }
    finally { setSaving(false); }
  };

  const Leg = ({ label, leg, id }) => (
    <div className="flex items-baseline justify-between gap-2 py-1 text-sm" data-testid={`${testid}-${id}`}>
      <span className="text-[var(--color-text-muted)]">{label}</span>
      <span className="text-right">
        {leg.planned != null && <span className="font-semibold">{inrFull(leg.planned)}</span>}
        <span className="block text-xs text-[var(--color-text-muted)]">
          {inrFull(leg.received)} received{leg.planned != null && leg.due > 0 ? ` · ${inrFull(leg.due)} due` : ""}
        </span>
      </span>
    </div>
  );

  return (
    <RelatedCard title="Payment split" icon={Landmark} testid={testid}>
      {!editing ? (
        <div className="py-1">
          {!view.plan && <p className="text-xs text-[var(--color-text-muted)] pb-1">No split set. Receipts so far, by mode:</p>}
          <Leg label="Bank (bank transfer, UPI, cheque)" leg={view.legs.bank} id="bank" />
          <Leg label="Cash" leg={view.legs.cash} id="cash" />
          {view.plan && (
            <p className="text-[11px] text-[var(--color-text-muted)] pt-1">
              Of the full value {inrFull(value)} with GST. Set by {view.plan.set_by || "—"}{view.plan.set_at ? `, ${fmtDateTime(view.plan.set_at)}` : ""}.
            </p>
          )}
          {(view.warnings || []).map((w) => (
            <p key={w} className="mt-2 flex gap-1.5 text-xs text-[var(--color-warning,#b45309)]" data-testid={`${testid}-warning`}>
              <AlertTriangle size={13} className="shrink-0 mt-0.5" /> {w}
            </p>
          ))}
          {view.can_edit && (
            <div className="pt-2 flex gap-2">
              <button type="button" className="lx-btn" onClick={startEdit} data-testid={`${testid}-edit`}>{view.plan ? "Change split" : "Set split"}</button>
              {view.plan && <button type="button" className="lx-btn" disabled={saving} onClick={clear} data-testid={`${testid}-clear`}>Remove</button>}
            </div>
          )}
        </div>
      ) : (
        <div className="py-1 space-y-2">
          <p className="text-xs text-[var(--color-text-muted)]">Order value with GST: <span className="font-semibold">{inrFull(value)}</span>. The cash part is the rest.</p>
          <label className="block text-xs font-semibold">By bank (₹)</label>
          <CurrencyInput value={bank} onChange={(n) => setBank(n)} testId={`${testid}-bank`}
            className="w-full px-3 py-2 text-sm rounded-lg border border-[var(--border)] outline-none focus:border-[var(--brand)] font-mono" />
          <div className="flex items-baseline justify-between text-sm">
            <span className="text-[var(--color-text-muted)]">In cash</span>
            <span className={`font-mono font-semibold ${cash < 0 ? "text-[var(--color-danger)]" : ""}`} data-testid={`${testid}-cash`}>{inrFull(cash)}</span>
          </div>
          {cash >= (view.cash_limit || 200000) && (
            <p className="flex gap-1.5 text-xs text-[var(--color-warning,#b45309)]">
              <AlertTriangle size={13} className="shrink-0 mt-0.5" /> Cash of ₹2 lakh or more from one customer for one order isn't allowed (section 186 of the Income-tax Act, 2025, old section 269ST).
            </p>
          )}
          <div className="flex gap-2 pt-1">
            <button type="button" className="lx-btn lx-btn-brand" disabled={saving} onClick={save} data-testid={`${testid}-save`}>{saving ? "Saving…" : "Save split"}</button>
            <button type="button" className="lx-btn" onClick={() => setEditing(false)}>Cancel</button>
          </div>
        </div>
      )}
    </RelatedCard>
  );
}
