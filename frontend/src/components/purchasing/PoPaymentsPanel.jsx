import { useEffect, useState } from "react";
import { Loader2, Plus, X } from "lucide-react";
import { toast } from "sonner";
import api, { formatApiError } from "@/lib/api";
import { useAuth } from "@/context/AuthContext";
import CurrencyInput from "@/components/CurrencyInput";
import { inrFull, fmtDate, todayIST } from "@/lib/format";
import { newRequestId } from "@/lib/requestId";

const MODES = ["Bank", "UPI", "Cheque", "Cash", "Other"];
const KINDS = [["", "Work it out"], ["advance", "Advance"], ["part", "Part payment"], ["balance", "Balance"]];
const KIND_LABEL = { advance: "Advance", part: "Part", balance: "Balance" };
const STATE_TONE = { Paid: "text-emerald-700", "Part paid": "text-amber-700", Unpaid: "text-[var(--danger)]" };
const input = "w-full px-2 py-1.5 rounded border border-[var(--border)] bg-white text-sm";

/**
 * Payments against one purchase order (docs/PO_PAYMENTS.md): value, paid, balance, every payment made against it
 * (advance, part, balance; by bank, UPI, cheque or from a wallet) and Record payment. Cashbook payments that name the
 * PO count too. People with Cashbook view see it; Cashbook create records, Cashbook approve cancels.
 */
export default function PoPaymentsPanel({ poId, onChanged }) {
  const { canDo } = useAuth();
  const [info, setInfo] = useState(null);
  const [wallets, setWallets] = useState([]);
  const [form, setForm] = useState(null);
  const [busy, setBusy] = useState(false);

  const load = () => api.get(`/purchase-orders/${poId}/payments`, { skipCache: true })
    .then(({ data }) => setInfo(data)).catch(() => setInfo(null));
  useEffect(() => { load(); }, [poId]); // eslint-disable-line react-hooks/exhaustive-deps -- once per PO

  const open = () => {
    setForm({ amount: Math.max(info?.balance || 0, 0), date: todayIST(), mode: "Bank", kind: "", reference_no: "",
              wallet_id: "", remarks: "", request_id: newRequestId() });
    if (!wallets.length) {
      api.get("/cashbooks").then(({ data }) => setWallets((data || []).filter((w) => w.status === "ACTIVE" && !w.tally_ledger)))
        .catch(() => setWallets([]));
    }
  };

  const record = async () => {
    if (!(+form.amount > 0)) { toast.error("Enter the amount paid"); return; }
    if (+form.amount > (info?.balance || 0) + 0.005) { toast.error(`Only ${inrFull(info?.balance || 0)} is still to pay`); return; }
    setBusy(true);
    try {
      await api.post(`/purchase-orders/${poId}/vendor-payments`, { ...form, amount: +form.amount });
      toast.success("Payment recorded");
      setForm(null);
      await load();
      onChanged?.();
    } catch (e) {
      toast.error(formatApiError(e.response?.data?.detail) || "Couldn't record the payment");
    } finally { setBusy(false); }
  };

  const cancel = async (vp) => {
    if (!window.confirm(`Cancel the payment of ${inrFull(vp.amount)} on ${fmtDate(vp.date)}?`)) return;
    try {
      const { data } = await api.post(`/vendor-payments/${vp.id}/cancel`);
      toast.success(data.in_tally ? "Cancelled here. It is already in Tally: cancel it there too." : "Payment cancelled");
      await load();
      onChanged?.();
    } catch (e) {
      toast.error(formatApiError(e.response?.data?.detail) || "Couldn't cancel the payment");
    }
  };

  if (!info) return null;
  const rows = [
    ...(info.vendor_payments || []).map((v) => ({ key: v.id, date: v.date, what: KIND_LABEL[v.kind] || "Payment",
      how: [v.mode, v.reference_no].filter(Boolean).join(" · "), amount: v.amount, cancelled: v.status === "Cancelled", vp: v })),
    ...(info.payments || []).map((c) => ({ key: c.id, date: (c.created_at || "").slice(0, 10), what: "Wallet",
      how: [c.payment_mode, c.remark].filter(Boolean).join(" · "), amount: c.amount, pending: c.status === "Pending",
      cancelled: !["Approved", "Pending"].includes(c.status) })),
  ].sort((a, b) => String(a.date).localeCompare(String(b.date)));

  return (
    <div className="col-span-2 rounded-lg border border-[var(--border)] bg-[var(--surface-2)] px-3 py-2 text-xs space-y-2" data-testid="po-payments">
      <div className="flex flex-wrap items-center gap-x-6 gap-y-1" data-testid="po-paid-summary">
        <span>Value <b className="font-mono">{inrFull(info.value)}</b></span>
        <span>Paid <b className="font-mono">{inrFull(info.paid)}</b></span>
        {info.pending > 0 && <span>Awaiting approval <b className="font-mono">{inrFull(info.pending)}</b></span>}
        <span>Balance <b className="font-mono text-[var(--danger)]">{inrFull(info.balance)}</b></span>
        {info.payment_state && <span className={`font-semibold ${STATE_TONE[info.payment_state] || ""}`} data-testid="po-payment-state">{info.payment_state}</span>}
        <span className="flex-1" />
        {info.can_pay && canDo("cashbook", "create") && info.balance > 0.005 && !form && (
          <button type="button" className="btn-ghost text-xs" onClick={open} data-testid="po-pay-open">
            <Plus size={13} /> Record payment
          </button>
        )}
      </div>
      {rows.length > 0 && (
        <table className="w-full" data-testid="po-payment-rows">
          <tbody>
            {rows.map((r) => (
              <tr key={r.key} className={`border-t border-[var(--border-light)] ${r.cancelled ? "line-through text-[var(--ink-3)]" : ""}`}>
                <td className="py-1 pr-2 whitespace-nowrap">{fmtDate(r.date)}</td>
                <td className="py-1 pr-2">{r.what}{r.pending ? " (awaiting approval)" : ""}</td>
                <td className="py-1 pr-2 text-[var(--ink-3)]">{r.how}</td>
                <td className="py-1 pr-2 text-right font-mono">{inrFull(r.amount)}</td>
                <td className="py-1 w-6">
                  {r.vp && !r.cancelled && canDo("cashbook", "approve") && (
                    <button type="button" onClick={() => cancel(r.vp)} aria-label="Cancel this payment" title="Cancel this payment"
                            className="p-0.5 rounded hover:bg-red-50 text-[var(--ink-3)] hover:text-red-600"><X size={12} /></button>
                  )}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
      {form && (
        <div className="grid grid-cols-2 md:grid-cols-4 gap-2 pt-1 border-t border-[var(--border-light)]" data-testid="po-pay-form">
          <label>Amount<CurrencyInput value={form.amount} onChange={(v) => setForm({ ...form, amount: v })} className={input} testId="po-pay-amount" /></label>
          <label>Date<input type="date" value={form.date} onChange={(e) => setForm({ ...form, date: e.target.value })} className={input} /></label>
          <label>Paid by
            <select value={form.mode} onChange={(e) => setForm({ ...form, mode: e.target.value })} className={input} data-testid="po-pay-mode">
              {MODES.map((m) => <option key={m}>{m}</option>)}
            </select>
          </label>
          <label>Kind
            <select value={form.kind} onChange={(e) => setForm({ ...form, kind: e.target.value })} className={input} data-testid="po-pay-kind">
              {KINDS.map(([v, l]) => <option key={v} value={v}>{l}</option>)}
            </select>
          </label>
          <label>Reference (UTR, cheque no)<input value={form.reference_no} onChange={(e) => setForm({ ...form, reference_no: e.target.value })} className={input} /></label>
          <label>From a wallet (optional)
            <select value={form.wallet_id} onChange={(e) => setForm({ ...form, wallet_id: e.target.value })} className={input} data-testid="po-pay-wallet">
              <option value="">Not from a CRM wallet</option>
              {wallets.map((w) => <option key={w.id} value={w.id}>{w.name}</option>)}
            </select>
          </label>
          <label className="col-span-2">Remarks<input value={form.remarks} onChange={(e) => setForm({ ...form, remarks: e.target.value })} className={input} /></label>
          <div className="col-span-2 md:col-span-4 flex justify-end gap-2">
            <button type="button" className="btn-ghost text-xs" onClick={() => setForm(null)} disabled={busy}>Cancel</button>
            <button type="button" className="btn-primary text-xs" onClick={record} disabled={busy} data-testid="po-pay-save">
              {busy ? <Loader2 size={13} className="animate-spin" /> : null} Save payment
            </button>
          </div>
        </div>
      )}
    </div>
  );
}
