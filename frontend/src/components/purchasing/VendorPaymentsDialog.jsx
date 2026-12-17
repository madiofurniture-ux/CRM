import { useEffect, useMemo, useState } from "react";
import { Loader2, Wallet, X } from "lucide-react";
import { toast } from "sonner";
import api, { formatApiError } from "@/lib/api";
import { useAuth } from "@/context/AuthContext";
import { fmtDate, inrFull, todayIST } from "@/lib/format";
import { newRequestId } from "@/lib/requestId";

// Cash goes out only through the admin and promoters (owner, Dec 16 2026): the server refuses it from anyone else,
// so the form doesn't offer it to them.
export const paymentModes = (canSeeCash) => (canSeeCash ? ["Bank", "UPI", "Cheque", "Cash", "Other"] : ["Bank", "UPI", "Cheque"]);

const KIND = { advance: "Advance", part: "Part", balance: "Balance" };

/**
 * Purchase Orders → Vendor payments: what has been paid against this PO, what is left, and a form to record an
 * advance, part or balance payment (optionally out of a CRM wallet). Cancel undoes one recorded by mistake.
 * The server caps a payment at what is still payable and leaves out what the person may not see. docs/PAYABLES.md
 */
export default function VendorPaymentsDialog({ po, onClose, onDone }) {
  const { canDo, hasSpecial } = useAuth();
  const canSeeCash = hasSpecial("view_cash");
  const canRecord = canDo("cashbook", "create");
  const canCancel = canDo("cashbook", "approve");
  const [info, setInfo] = useState(null);
  const [wallets, setWallets] = useState([]);
  const [busy, setBusy] = useState(false);
  const [form, setForm] = useState({ amount: "", date: todayIST(), mode: "Bank", kind: "", reference_no: "", wallet_id: "", remarks: "" });
  const [requestId, setRequestId] = useState(newRequestId);

  const load = () => api.get(`/purchase-orders/${po.id}/vendor-payments`, { skipCache: true })
    .then(({ data }) => setInfo(data))
    .catch((e) => { toast.error(formatApiError(e.response?.data?.detail) || "Couldn't open the payments"); onClose(); });

  useEffect(() => {
    load();
    if (canRecord) {
      // Only wallets the CRM keeps (a Tally-linked wallet is paid from Tally).
      api.get("/cashbooks", { skipCache: true })
        .then(({ data }) => setWallets((data || []).filter((w) => w.status === "ACTIVE" && !w.tally_ledger)))
        .catch(() => setWallets([]));
    }
  }, [po.id]); // eslint-disable-line react-hooks/exhaustive-deps -- once per PO

  const payable = ["Issued", "Received"].includes(info?.status || po.status);
  const balance = info ? Math.max(info.balance || 0, 0) : 0;
  const amount = +form.amount || 0;
  const tooMuch = amount > balance + 0.005;
  const modes = useMemo(() => paymentModes(canSeeCash), [canSeeCash]);
  const set = (k, v) => setForm((f) => ({ ...f, [k]: v }));

  const record = async () => {
    if (amount <= 0 || tooMuch) return;
    setBusy(true);
    try {
      await api.post(`/purchase-orders/${po.id}/vendor-payments`, { ...form, amount, request_id: requestId });
      toast.success(`Payment of ${inrFull(amount)} recorded against ${po.po_no}`);
      setForm((f) => ({ ...f, amount: "", reference_no: "", remarks: "", kind: "" }));
      setRequestId(newRequestId());
      await load();
      onDone?.();
    } catch (e) {
      toast.error(formatApiError(e.response?.data?.detail) || "Couldn't record the payment");
    } finally {
      setBusy(false);
    }
  };

  const cancel = async (vp) => {
    if (!window.confirm(`Cancel the ${inrFull(vp.amount)} payment of ${fmtDate(vp.date)}?`)) return;
    setBusy(true);
    try {
      const { data } = await api.post(`/vendor-payments/${vp.id}/cancel`);
      toast.success(data?.in_tally ? "Cancelled here. It is already in Tally, so cancel the voucher there too." : "Payment cancelled");
      await load();
      onDone?.();
    } catch (e) {
      toast.error(formatApiError(e.response?.data?.detail) || "Couldn't cancel the payment");
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="fixed inset-0 bg-black/40 z-[60] flex items-end sm:items-center justify-center sm:p-4" onClick={onClose}>
      <div className="bg-white w-full sm:max-w-xl max-h-[92vh] overflow-y-auto rounded-t-2xl sm:rounded-xl border"
        onClick={(e) => e.stopPropagation()} data-testid="vendor-payments">
        <div className="flex items-center justify-between px-5 py-4 border-b sticky top-0 bg-white z-10">
          <h3 className="font-heading font-semibold text-lg flex items-center gap-2"><Wallet size={18} /> Vendor payments · {po.po_no}</h3>
          <button onClick={onClose} className="p-1.5 rounded-md hover:bg-[var(--surface-hover)]" aria-label="Close"><X size={16} /></button>
        </div>

        {!info ? (
          <div className="p-10 flex justify-center text-[var(--ink-3)]"><Loader2 className="animate-spin" size={20} /></div>
        ) : (
          <div className="p-5 space-y-5">
            <div className="grid grid-cols-3 gap-2 text-center" data-testid="vp-summary">
              <div className="rounded-lg bg-[var(--surface-2)] px-2 py-2">
                <div className="text-[11px] uppercase tracking-wider text-[var(--ink-3)]">Payable</div>
                <div className="font-mono font-semibold">{inrFull(info.value)}</div>
              </div>
              <div className="rounded-lg bg-[var(--surface-2)] px-2 py-2">
                <div className="text-[11px] uppercase tracking-wider text-[var(--ink-3)]">Paid</div>
                <div className="font-mono font-semibold">{inrFull(info.paid)}</div>
              </div>
              <div className="rounded-lg bg-[var(--surface-2)] px-2 py-2">
                <div className="text-[11px] uppercase tracking-wider text-[var(--ink-3)]">Balance</div>
                <div className="font-mono font-semibold text-[var(--danger)]" data-testid="vp-balance">{inrFull(balance)}</div>
              </div>
            </div>

            <div>
              <div className="text-[11px] font-semibold uppercase tracking-wider text-[var(--ink-3)] mb-2">Paid so far</div>
              {info.payments.length === 0 ? (
                <div className="text-sm text-[var(--ink-3)]">
                  No vendor payments recorded{info.paid_cashbook > 0 ? `; ${inrFull(info.paid_cashbook)} went out through the cashbook` : ""}.
                </div>
              ) : (
                <ul className="divide-y border rounded-lg">
                  {info.payments.map((vp) => (
                    <li key={vp.id} className="px-3 py-2 flex items-center gap-3 text-sm" data-testid={`vp-row-${vp.id}`}>
                      <div className="flex-1 min-w-0">
                        <div className="font-mono font-semibold">{inrFull(vp.amount)}</div>
                        <div className="text-xs text-[var(--ink-3)] truncate">
                          {fmtDate(vp.date)} · {KIND[vp.kind] || vp.kind} · {vp.mode}{vp.reference_no ? ` · ${vp.reference_no}` : ""}
                        </div>
                      </div>
                      {canCancel && (
                        <button type="button" className="btn-ghost text-xs text-red-700" disabled={busy} onClick={() => cancel(vp)}
                          data-testid={`vp-cancel-${vp.id}`}>Cancel</button>
                      )}
                    </li>
                  ))}
                </ul>
              )}
              {info.payments.length > 0 && info.paid_cashbook > 0 && (
                <div className="text-xs text-[var(--ink-3)] mt-1">Plus {inrFull(info.paid_cashbook)} paid through the cashbook.</div>
              )}
            </div>

            {canRecord && payable && balance > 0 && (
              <div className="space-y-3 border-t pt-4" data-testid="vp-form">
                <div className="text-[11px] font-semibold uppercase tracking-wider text-[var(--ink-3)]">Record a payment</div>
                <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                  <label className="text-sm">
                    <span className="block text-xs text-[var(--ink-3)] mb-1">Amount</span>
                    <input type="number" inputMode="decimal" min="0" step="0.01" value={form.amount}
                      onChange={(e) => set("amount", e.target.value)} placeholder={String(balance)}
                      className="w-full px-3 py-2 rounded-lg border" data-testid="vp-amount" />
                    {tooMuch && <span className="text-xs text-red-700" data-testid="vp-too-much">Only {inrFull(balance)} is still payable</span>}
                  </label>
                  <label className="text-sm">
                    <span className="block text-xs text-[var(--ink-3)] mb-1">Date</span>
                    <input type="date" value={form.date} onChange={(e) => set("date", e.target.value)} className="w-full px-3 py-2 rounded-lg border" />
                  </label>
                  <label className="text-sm">
                    <span className="block text-xs text-[var(--ink-3)] mb-1">Paid by</span>
                    <select value={form.mode} onChange={(e) => set("mode", e.target.value)} className="w-full px-3 py-2 rounded-lg border" data-testid="vp-mode">
                      {modes.map((m) => <option key={m}>{m}</option>)}
                    </select>
                  </label>
                  <label className="text-sm">
                    <span className="block text-xs text-[var(--ink-3)] mb-1">Type</span>
                    <select value={form.kind} onChange={(e) => set("kind", e.target.value)} className="w-full px-3 py-2 rounded-lg border">
                      <option value="">Work it out</option>
                      {Object.entries(KIND).map(([k, l]) => <option key={k} value={k}>{l}</option>)}
                    </select>
                  </label>
                  <label className="text-sm">
                    <span className="block text-xs text-[var(--ink-3)] mb-1">Reference (UTR / cheque no)</span>
                    <input value={form.reference_no} onChange={(e) => set("reference_no", e.target.value)} className="w-full px-3 py-2 rounded-lg border" />
                  </label>
                  {wallets.length > 0 && (
                    <label className="text-sm">
                      <span className="block text-xs text-[var(--ink-3)] mb-1">Out of wallet (optional)</span>
                      <select value={form.wallet_id} onChange={(e) => set("wallet_id", e.target.value)} className="w-full px-3 py-2 rounded-lg border" data-testid="vp-wallet">
                        <option value="">Not from a CRM wallet</option>
                        {wallets.map((w) => <option key={w.id} value={w.id}>{w.name}</option>)}
                      </select>
                    </label>
                  )}
                  <label className="text-sm sm:col-span-2">
                    <span className="block text-xs text-[var(--ink-3)] mb-1">Remarks</span>
                    <input value={form.remarks} onChange={(e) => set("remarks", e.target.value)} className="w-full px-3 py-2 rounded-lg border" />
                  </label>
                </div>
                <div className="flex justify-end">
                  <button type="button" className="btn-primary disabled:opacity-60" onClick={record}
                    disabled={busy || amount <= 0 || tooMuch} data-testid="vp-record">
                    {busy ? "Saving…" : "Record payment"}
                  </button>
                </div>
              </div>
            )}
            {canRecord && !payable && (
              <div className="text-xs text-[var(--ink-3)]">Issue the purchase order first to pay the vendor against it.</div>
            )}
          </div>
        )}
      </div>
    </div>
  );
}
