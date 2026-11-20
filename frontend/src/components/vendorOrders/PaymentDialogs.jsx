import { useEffect, useMemo, useState } from "react";
import { X, Loader2 } from "lucide-react";
import { toast } from "sonner";
import SearchSelect from "@/components/SearchSelect";
import CurrencyInput from "@/components/CurrencyInput";
import api, { formatApiError } from "@/lib/api";
import { inrFull, todayIST } from "@/lib/format";
import { MODE_LABEL, MASK, money } from "@/lib/vendorOrders";

const input = "w-full px-3 py-2 rounded-lg border border-[var(--border)] bg-white text-sm";
const label = "text-[11px] font-semibold uppercase tracking-wider text-[var(--ink-3)] block mb-1";

function Shell({ title, onClose, children, footer, testid }) {
  return (
    <div className="fixed inset-0 bg-black/40 z-50 flex items-center justify-center p-4" onClick={onClose}>
      <div role="dialog" aria-modal="true" aria-label={title} data-testid={testid}
        className="bg-white rounded-2xl border w-full max-w-lg max-h-[92vh] overflow-y-auto" onClick={(e) => e.stopPropagation()}>
        <div className="flex items-center justify-between px-5 py-4 border-b">
          <h3 className="font-heading font-semibold text-lg">{title}</h3>
          <button onClick={onClose} aria-label="Close"><X size={16} /></button>
        </div>
        <div className="p-5 space-y-4">{children}</div>
        <div className="px-5 py-4 border-t flex justify-end gap-2">{footer}</div>
      </div>
    </div>
  );
}

function useWallets() {
  const [wallets, setWallets] = useState([]);
  useEffect(() => { api.get("/cashbooks").then(({ data }) => setWallets(data || [])).catch(() => setWallets([])); }, []);
  return wallets.filter((w) => w.status !== "CLOSED" && !w.tally_ledger);
}

function CommonFields({ mode, setMode, amount, setAmount, date, setDate, reference, setReference, walletId, setWalletId, wallets, due, onUnlock }) {
  return (
    <>
      <div>
        <label htmlFor="vo-pay-mode" className={label}>Paid by</label>
        <select id="vo-pay-mode" value={mode} onChange={(e) => setMode(e.target.value)} className={input} data-testid="mo-settle-mode">
          {Object.entries(MODE_LABEL).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
        </select>
        {due !== undefined && (
          <div className="text-[11px] text-[var(--ink-3)] mt-1">
            Still due this way: {due == null ? <>{MASK} <button onClick={onUnlock} className="text-blue-600 underline">unlock</button></> : inrFull(due)}
          </div>
        )}
      </div>
      <div className="grid grid-cols-2 gap-3">
        <div>
          <label htmlFor="vo-pay-amount" className={label}>Amount</label>
          <CurrencyInput id="vo-pay-amount" value={amount} onChange={(n) => setAmount(String(n))} testId="mo-settle-amount" className={input} />
        </div>
        <div>
          <label htmlFor="vo-pay-date" className={label}>Date</label>
          <input id="vo-pay-date" type="date" value={date} onChange={(e) => setDate(e.target.value)} className={input} />
        </div>
      </div>
      <div>
        <label htmlFor="vo-pay-ref" className={label}>{mode === "BANK_TRANSFER" ? "UTR / reference" : "Voucher / note"}</label>
        <input id="vo-pay-ref" value={reference} onChange={(e) => setReference(e.target.value)} className={input} data-testid="mo-settle-ref" />
      </div>
      <div>
        <label htmlFor="vo-pay-wallet" className={label}>Paid from wallet (optional)</label>
        <select id="vo-pay-wallet" value={walletId} onChange={(e) => setWalletId(e.target.value)} className={input} data-testid="mo-settle-wallet">
          <option value="">Not from a wallet</option>
          {wallets.map((w) => <option key={w.id} value={w.id}>{w.book_name}</option>)}
        </select>
        <div className="text-[11px] text-[var(--ink-3)] mt-1">Debits that wallet. The project is not charged twice: the order already carries the cost.</div>
      </div>
    </>
  );
}

/** Record a payment against one order (one leg). The balances are worked out on the server. */
export function OrderPaymentDialog({ order, onClose, onDone, masked, onUnlock }) {
  const [mode, setMode] = useState(order.bank_due === 0 && order.other_due > 0 ? "OTHER" : "BANK_TRANSFER");
  const [amount, setAmount] = useState("");
  const [date, setDate] = useState(todayIST());
  const [reference, setReference] = useState("");
  const [walletId, setWalletId] = useState("");
  const [saving, setSaving] = useState(false);
  const wallets = useWallets();
  const due = mode === "BANK_TRANSFER" ? order.bank_due : order.other_due;

  const submit = async () => {
    if (saving) return;
    const value = parseFloat(amount) || 0;
    if (value <= 0) { toast.error("Enter the amount"); return; }
    setSaving(true);
    try {
      const { data } = await api.post(`/manufacturer-orders/${order.id}/payments?mask_other=${masked}`,
        { mode, amount: value, date, reference_no: reference, wallet_id: walletId });
      toast.success("Payment recorded");
      onDone?.(data);
    } catch (e) {
      toast.error(formatApiError(e.response?.data?.detail) || "Could not record the payment");
    } finally { setSaving(false); }
  };

  return (
    <Shell title={`Record payment · ${order.order_code}`} onClose={onClose} testid="mo-settle-dialog"
      footer={<><button className="btn-ghost" onClick={onClose}>Cancel</button>
        <button className="btn-primary disabled:opacity-60" onClick={submit} disabled={saving} data-testid="mo-settle-save">{saving ? "Saving…" : "Record"}</button></>}>
      <div className="text-sm text-[var(--ink-2)]">Final total <span className="font-mono">{money(order.final_total)}</span> · still due <span className="font-mono">{money(order.total_balance_due)}</span></div>
      <CommonFields {...{ mode, setMode, amount, setAmount, date, setDate, reference, setReference, walletId, setWalletId, wallets, due, onUnlock }} />
    </Shell>
  );
}

/** One payment to a vendor spread over their open orders, oldest first (the tracking sheet's FIFO rule). Shows the
 * split before saving; the server refuses a payment bigger than what is due that way. */
export function PayVendorDialog({ vendors, defaultVendorId = "", onClose, onDone, masked }) {
  const [vendorId, setVendorId] = useState(defaultVendorId);
  const [mode, setMode] = useState("BANK_TRANSFER");
  const [amount, setAmount] = useState("");
  const [date, setDate] = useState(todayIST());
  const [reference, setReference] = useState("");
  const [walletId, setWalletId] = useState("");
  const [plan, setPlan] = useState(null);
  const [busy, setBusy] = useState(false);
  const wallets = useWallets();
  const options = useMemo(() => vendors.map((v) => ({ id: v.id, label: v.label, sub: v.sub })), [vendors]);
  useEffect(() => { setPlan(null); }, [vendorId, mode, amount]);

  const body = () => ({ vendor_id: vendorId, mode, amount: parseFloat(amount) || 0, date, reference_no: reference, wallet_id: walletId });
  const check = async () => {
    if (!vendorId) { toast.error("Pick the vendor"); return; }
    if (!(parseFloat(amount) > 0)) { toast.error("Enter the amount"); return; }
    setBusy(true);
    try {
      const { data } = await api.post(`/manufacturer-orders/vendor-payment?mask_other=${masked}`, { ...body(), preview: true });
      setPlan(data);
    } catch (e) { setPlan(null); toast.error(formatApiError(e.response?.data?.detail) || "Couldn't work out the split"); }
    finally { setBusy(false); }
  };
  const save = async () => {
    setBusy(true);
    try {
      const { data } = await api.post(`/manufacturer-orders/vendor-payment?mask_other=${masked}`, body());
      toast.success(`Payment spread over ${data.allocations.length} order${data.allocations.length === 1 ? "" : "s"}`);
      onDone?.(data);
    } catch (e) { toast.error(formatApiError(e.response?.data?.detail) || "Could not record the payment"); }
    finally { setBusy(false); }
  };

  return (
    <Shell title="Pay vendor" onClose={onClose} testid="mo-pay-vendor"
      footer={<><button className="btn-ghost" onClick={onClose}>Cancel</button>
        {plan
          ? <button className="btn-primary disabled:opacity-60" onClick={save} disabled={busy} data-testid="mo-pay-vendor-save">{busy ? "Saving…" : "Record payment"}</button>
          : <button className="btn-primary disabled:opacity-60" onClick={check} disabled={busy} data-testid="mo-pay-vendor-check">{busy ? <Loader2 size={14} className="animate-spin" /> : null} Show the split</button>}</>}>
      <p className="text-sm text-[var(--ink-2)]">The payment goes to this vendor's open orders, oldest first, as the tracking sheet does. Quoted and cancelled orders are skipped.</p>
      <div>
        <label className={label}>Vendor</label>
        <SearchSelect options={options} value={vendorId} onChange={setVendorId} placeholder="Search vendor…" emptyLabel="No vendors with open orders" testId="mo-pay-vendor-vendor" />
      </div>
      <CommonFields {...{ mode, setMode, amount, setAmount, date, setDate, reference, setReference, walletId, setWalletId, wallets }} />
      {plan && (
        <div className="rounded-lg border" data-testid="mo-pay-vendor-plan">
          <div className="px-3 py-2 text-xs font-semibold text-[var(--ink-3)] border-b">How {inrFull(plan.amount)} is spread</div>
          <ul className="divide-y text-sm">
            {plan.allocations.map((a) => (
              <li key={a.order_id} className="flex justify-between px-3 py-1.5">
                <span><span className="font-mono text-xs font-semibold">{a.order_code}</span> {a.site}</span>
                <span className="font-mono">{money(a.amount)}</span>
              </li>
            ))}
          </ul>
        </div>
      )}
    </Shell>
  );
}
