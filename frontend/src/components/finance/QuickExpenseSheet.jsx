import { useEffect, useMemo, useState } from "react";
import { Camera, X, Wallet } from "lucide-react";
import { toast } from "sonner";
import api, { formatApiError } from "@/lib/api";
import { shrinkImage } from "@/lib/image";
import { inrFull, todayIST } from "@/lib/format";
import { useAuth } from "@/context/AuthContext";
import { usePrivacyMode } from "@/context/PrivacyModeContext";
import RecordLookup, { LINK_FIELD } from "@/components/finance/RecordLookup";

export const FALLBACK_CATEGORIES = ["Hardware", "Fuel", "Refreshments", "Transport", "Advances", "Other"];
const MODES = [["CASH", "Cash"], ["UPI", "UPI"], ["ONLINE", "Bank"]];
const LAST_WALLET = "madio.petty.lastWallet";
const label = "text-[11px] font-semibold uppercase tracking-wider text-[var(--ink-3)] block mb-1";

function linkOf(entry) {
  if (!entry) return { kind: "", id: "", label: "" };
  if (entry.project_id) return { kind: "project", id: entry.project_id, label: entry.link_label || "Project" };
  if (entry.sale_id) return { kind: "sale", id: entry.sale_id, label: entry.link_label || "Sales order" };
  if (entry.quote_id) return { kind: "quote", id: entry.quote_id, label: entry.link_label || "Quotation" };
  return { kind: "", id: "", label: "" };
}

const GSTIN_RE = /^[0-9]{2}[A-Z0-9]{10}[0-9A-Z]Z[0-9A-Z]$/;

/** Log a spend in a few taps, phone first: amount, wallet, category, what it was for (lookup to a Project,
 * Quotation or Sales order), receipt photo. Opened from the wallet screen or from a record's Expenses list (then the
 * record is already picked). With `entry` it corrects a spend still waiting for approval (PUT /cashbook-entries/{id}). */
export default function QuickExpenseSheet({ onClose, onSaved, walletId = "", link = null, entry = null, fallbackLabel }) {
  const { user } = useAuth();
  const { isOtherHidden } = usePrivacyMode();
  const [wallets, setWallets] = useState(null);
  const [policy, setPolicy] = useState(null);
  const [saving, setSaving] = useState(false);
  const [form, setForm] = useState(() => ({
    cashbook_id: entry?.cashbook_id || walletId || localStorage.getItem(LAST_WALLET) || "",
    amount: entry?.amount ?? "", category: entry?.category || "", date: entry?.date || todayIST(),
    remark: entry?.remark || "", payment_mode: entry?.payment_mode && entry.payment_mode !== "OTHER" ? entry.payment_mode : "CASH",
    receipt_url: entry?.receipt_url || "", has_receipt: !!entry?.has_receipt,
    has_gst: !!entry?.vendor_gstin, vendor_gstin: entry?.vendor_gstin || "", gst_amount: entry?.gst_amount || "",
    gst_igst: !!entry?.gst_igst, bill_no: entry?.bill_no || "",
  }));
  const [forLink, setForLink] = useState(() => link || linkOf(entry));

  useEffect(() => {
    api.get(`/cashbooks?mask_other=${isOtherHidden}`, { skipCache: true }).then(({ data }) => {
      const active = (data || []).filter((b) => b.status === "ACTIVE" && !b.tally_ledger);
      setWallets(active);
      setForm((f) => (active.some((b) => b.id === f.cashbook_id) ? f : { ...f, cashbook_id: active[0]?.id || "" }));
    }).catch(() => setWallets([]));
    api.get("/finance/expense-policy").then(({ data }) => setPolicy(data)).catch(() => setPolicy(null));
  }, [isOtherHidden]);

  const categories = policy?.categories?.length ? policy.categories : FALLBACK_CATEGORIES;
  const receiptLimit = Number(policy?.receipt_required_above ?? 500);
  const amount = Number(form.amount || 0);
  const needsReceipt = amount >= receiptLimit;
  const wallet = useMemo(() => (wallets || []).find((b) => b.id === form.cashbook_id), [wallets, form.cashbook_id]);

  const pickReceipt = async (file) => {
    if (!file) return;
    try {
      const url = await shrinkImage(file, 1400, 0.75);
      setForm((f) => ({ ...f, receipt_url: url, has_receipt: true }));
    } catch { toast.error("Could not read that photo — try a JPG or PNG"); }
  };

  const save = async (e) => {
    e?.preventDefault();
    if (!(amount > 0)) return toast.error("Enter the amount spent");
    if (!entry && !form.cashbook_id) return toast.error("Pick the wallet the money came from");
    if (!form.category) return toast.error("Pick a category");
    if (forLink.kind && !forLink.id) return toast.error("Pick the record it was for, or choose Overhead");
    if (needsReceipt && !form.receipt_url && !form.has_receipt) return toast.error(`Add a receipt photo for spends of ${inrFull(receiptLimit)} or more`);
    const gst = form.has_gst ? Number(form.gst_amount) || 0 : 0;
    const gstin = form.has_gst ? form.vendor_gstin.replace(/\s+/g, "").toUpperCase() : "";
    if (form.has_gst && !GSTIN_RE.test(gstin)) return toast.error("Type the seller's GSTIN from the bill (15 characters)");
    if (gst && gst >= amount) return toast.error("The GST part must be less than the amount paid");
    setSaving(true);
    const body = {
      amount, category: form.category, date: form.date, remark: form.remark, payment_mode: form.payment_mode,
      receipt_url: form.receipt_url, entry_person: entry?.entry_person || user?.name || "",
      project_id: "", sale_id: "", quote_id: "",
      vendor_gstin: gstin, gst_amount: gstin ? gst : 0, gst_igst: !!(gstin && form.gst_igst), bill_no: form.has_gst ? form.bill_no : "",
    };
    if (forLink.kind && forLink.id) body[LINK_FIELD[forLink.kind]] = forLink.id;
    try {
      let data;
      if (entry) {
        if (!body.receipt_url && form.has_receipt) {
          const r = await api.get(`/cashbook-entries/${entry.id}/receipt`, { skipCache: true }).catch(() => null);
          body.receipt_url = r?.data?.receipt_url || "";
        }
        ({ data } = await api.put(`/cashbook-entries/${entry.id}`, body));
        toast.success("Spend corrected");
      } else {
        ({ data } = await api.post(`/cashbooks/${form.cashbook_id}/expense`, body));
        localStorage.setItem(LAST_WALLET, form.cashbook_id);
        toast.success("Spend logged — waiting for approval");
      }
      onSaved?.(data);
    } catch (err) { toast.error(formatApiError(err.response?.data?.detail)); }
    finally { setSaving(false); }
  };

  return (
    <div className="fixed inset-0 z-[70] bg-black/40 flex items-end sm:items-center justify-center sm:p-4" onClick={onClose}>
      <form onSubmit={save} onClick={(e) => e.stopPropagation()} role="dialog" aria-modal="true" aria-label={entry ? "Correct spend" : "Log a spend"}
        className="w-full sm:max-w-md bg-white rounded-t-2xl sm:rounded-xl max-h-[92vh] overflow-y-auto" data-testid="quick-expense">
        <header className="sticky top-0 bg-white flex items-center justify-between px-5 py-3 border-b border-[var(--border)]">
          <h2 className="font-heading font-semibold">{entry ? "Correct spend" : "Log a spend"}</h2>
          <button type="button" aria-label="Close" onClick={onClose}><X size={18} /></button>
        </header>
        <div className="p-5 space-y-4">
          <div>
            <label htmlFor="qe-amount" className={label}>Amount (₹)</label>
            <input id="qe-amount" inputMode="decimal" autoFocus value={form.amount} placeholder="0"
              onChange={(e) => setForm({ ...form, amount: e.target.value.replace(/[^\d.]/g, "") })}
              className="w-full px-3 py-3 rounded-lg border border-[var(--border)] text-2xl font-mono font-semibold" data-testid="qe-amount" />
          </div>
          {!entry && (
            <div>
              <label htmlFor="qe-wallet" className={label}>Paid from</label>
              {wallets && wallets.length === 0 ? (
                <p className="text-sm text-[var(--danger)]">No wallet you can spend from. Ask accounts to make one for you.</p>
              ) : (
                <div className="relative">
                  <Wallet size={14} className="absolute left-3 top-2.5 text-[var(--ink-3)]" aria-hidden="true" />
                  <select id="qe-wallet" value={form.cashbook_id} onChange={(e) => setForm({ ...form, cashbook_id: e.target.value })}
                    className="w-full pl-8 pr-3 py-2 rounded-lg border border-[var(--border)] bg-white text-sm" data-testid="qe-wallet">
                    {(wallets || []).map((b) => <option key={b.id} value={b.id}>{b.book_name}{b.current_balance != null ? ` · ${inrFull(b.current_balance)}` : ""}</option>)}
                  </select>
                </div>
              )}
              {wallet && wallet.current_balance != null && amount > wallet.current_balance && (
                <p className="text-xs text-[var(--danger)] mt-1">More than the wallet holds ({inrFull(wallet.current_balance)}).</p>
              )}
            </div>
          )}
          <div>
            <span className={label}>Category</span>
            <div className="flex flex-wrap gap-1.5" role="radiogroup" aria-label="Category">
              {categories.map((c) => (
                <button type="button" key={c} role="radio" aria-checked={form.category === c} onClick={() => setForm({ ...form, category: c })}
                  className={`px-3 py-1.5 rounded-full text-xs border ${form.category === c ? "bg-[var(--brand)] text-white border-[var(--brand)]" : "border-[var(--border)] text-[var(--ink-2)]"}`}>
                  {c}
                </button>
              ))}
            </div>
          </div>
          <div>
            <span className={label}>Spent for</span>
            {link ? (
              <div className="px-3 py-2 rounded-lg bg-[var(--surface-2)] text-sm" data-testid="qe-fixed-link">{link.label}</div>
            ) : (
              <RecordLookup value={forLink} onChange={setForLink} testId="qe-link"
                fallbackLabel={fallbackLabel || (wallet?.project_id ? "This wallet's project" : "Overhead")} />
            )}
          </div>
          <div className="grid grid-cols-2 gap-3">
            <div>
              <label htmlFor="qe-date" className={label}>Spent on</label>
              <input id="qe-date" type="date" value={form.date} max={todayIST()} onChange={(e) => setForm({ ...form, date: e.target.value })}
                className="w-full px-3 py-2 rounded-lg border border-[var(--border)] bg-white text-sm" />
            </div>
            <div>
              <label htmlFor="qe-mode" className={label}>Paid by</label>
              <select id="qe-mode" value={form.payment_mode} onChange={(e) => setForm({ ...form, payment_mode: e.target.value })}
                className="w-full px-3 py-2 rounded-lg border border-[var(--border)] bg-white text-sm">
                {MODES.map(([v, l]) => <option key={v} value={v}>{l}</option>)}
              </select>
            </div>
          </div>
          <div>
            <label htmlFor="qe-note" className={label}>Note</label>
            <input id="qe-note" value={form.remark} placeholder="e.g. Auto to site, screws, tea for fitters"
              onChange={(e) => setForm({ ...form, remark: e.target.value })}
              className="w-full px-3 py-2 rounded-lg border border-[var(--border)] bg-white text-sm" data-testid="qe-note" />
          </div>
          <div className="rounded-lg border border-[var(--border)] p-3" data-testid="qe-gst">
            <label className="flex items-center gap-2 text-sm font-medium">
              <input type="checkbox" checked={form.has_gst} onChange={(e) => setForm({ ...form, has_gst: e.target.checked })} data-testid="qe-has-gst" />
              Bill shows the seller's GSTIN
            </label>
            <p className="text-xs text-[var(--ink-3)] mt-1">Only then is GST taken out as input credit. Without a GSTIN the whole bill is expense.</p>
            {form.has_gst && (
              <div className="grid grid-cols-2 gap-3 mt-3">
                <div className="col-span-2">
                  <label htmlFor="qe-gstin" className={label}>Seller's GSTIN</label>
                  <input id="qe-gstin" value={form.vendor_gstin} maxLength={18} placeholder="36ABCDE1234F1Z5" autoCapitalize="characters"
                    onChange={(e) => setForm({ ...form, vendor_gstin: e.target.value.toUpperCase() })}
                    className="w-full px-3 py-2 rounded-lg border border-[var(--border)] bg-white text-sm font-mono" data-testid="qe-gstin" />
                </div>
                <div>
                  <label htmlFor="qe-gst" className={label}>GST on the bill (₹)</label>
                  <input id="qe-gst" type="number" inputMode="decimal" min="0" step="0.01" value={form.gst_amount}
                    onChange={(e) => setForm({ ...form, gst_amount: e.target.value })}
                    className="w-full px-3 py-2 rounded-lg border border-[var(--border)] bg-white text-sm" data-testid="qe-gst-amount" />
                </div>
                <div>
                  <label htmlFor="qe-billno" className={label}>Bill no.</label>
                  <input id="qe-billno" value={form.bill_no} onChange={(e) => setForm({ ...form, bill_no: e.target.value })}
                    className="w-full px-3 py-2 rounded-lg border border-[var(--border)] bg-white text-sm" data-testid="qe-bill-no" />
                </div>
                <label className="col-span-2 flex items-center gap-2 text-sm">
                  <input type="checkbox" checked={form.gst_igst} onChange={(e) => setForm({ ...form, gst_igst: e.target.checked })} data-testid="qe-igst" />
                  Seller is in another state (IGST)
                </label>
                {Number(form.gst_amount) > 0 && amount > 0 && (
                  <p className="col-span-2 text-xs text-[var(--ink-2)]" data-testid="qe-gst-split">
                    Expense {inrFull(amount - Number(form.gst_amount))} + {form.gst_igst ? "IGST" : "CGST + SGST"} {inrFull(Number(form.gst_amount))}
                  </p>
                )}
              </div>
            )}
          </div>
          <div>
            <span className={label}>Receipt photo {needsReceipt ? "(needed)" : "(optional)"}</span>
            <label className={`flex items-center justify-center gap-2 px-3 py-3 rounded-lg border-2 border-dashed text-sm cursor-pointer ${needsReceipt && !form.has_receipt ? "border-[var(--danger)] text-[var(--danger)]" : "border-[var(--border)] text-[var(--ink-2)]"}`}>
              <Camera size={16} /> {form.has_receipt ? "Photo added — tap to replace" : "Take or choose a photo"}
              <input type="file" accept="image/*" capture="environment" className="sr-only" data-testid="qe-receipt"
                onChange={(e) => pickReceipt(e.target.files?.[0])} />
            </label>
            {form.receipt_url && <img src={form.receipt_url} alt="Receipt" className="mt-2 max-h-32 rounded border border-[var(--border)]" />}
          </div>
        </div>
        <div className="sticky bottom-0 bg-white p-4 border-t border-[var(--border)]">
          <button type="submit" disabled={saving} className="btn-primary w-full justify-center py-3 disabled:opacity-60" data-testid="qe-save">
            {saving ? "Saving…" : entry ? "Save changes" : `Log spend${amount ? ` of ${inrFull(amount)}` : ""}`}
          </button>
        </div>
      </form>
    </div>
  );
}
