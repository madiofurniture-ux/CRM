import { inrFull, fmtDate, todayIST } from "@/lib/format";

/**
 * Vendor Orders (docs/VENDOR_ORDERS.md): the shared vocabulary of the list, the record page and their dialogs.
 * Rebuilt from MADIO Doors & Windows' tracking sheet: its stages, half billing ("Add 9%" = GST on half the amount, the
 * other half paid in cash) and its settlement status.
 */

// Mirrors models.MO_STATUSES ("Quoted" = not yet ordered; "Cancelled" = closed, never money owed).
export const STATUSES = ["Quoted", "Confirmed", "In Production", "Ready", "Dispatched", "Delivered", "Installed", "Cancelled"];
export const CLOSED = new Set(["Installed", "Cancelled"]);
export const NOT_OWED = new Set(["Quoted", "Cancelled"]);
export const SETTLEMENT = ["Unbilled", "Unpaid", "Partially Settled", "Fully Settled"];
export const SETTLEMENT_TONE = {
  "Fully Settled": "bg-emerald-100 text-emerald-800", "Partially Settled": "bg-amber-100 text-amber-800",
  Unpaid: "bg-red-100 text-red-700", Unbilled: "bg-slate-100 text-slate-600",
  Quoted: "bg-slate-100 text-slate-600", Cancelled: "bg-slate-100 text-slate-500",
};
// The sheet's words for the two legs: BT (bank transfer, billed with GST) and Cash (the unbilled share).
export const MODE_LABEL = { BANK_TRANSFER: "Bank transfer (BT)", OTHER: "Cash" };
export const BILLING_CHOICES = [
  { value: "50", label: "Half billed (50% with GST, rest cash)" },
  { value: "100", label: "Fully billed (all with GST)" },
  { value: "0", label: "Not billed (all cash)" },
];

// The server nulls every settlement figure under privacy mode: `null` is masked, a number (even 0) is real.
export const MASK = "••••••";
export const money = (v) => (v == null ? MASK : inrFull(v));

/** Half billing worked out the way models.manufacturer_order_totals does (the server recomputes on save). */
export function orderMath(actualAmount, taxRate, billingPct) {
  const actual = Number(actualAmount) || 0;
  const rate = Number(taxRate) || 0;
  const pct = billingPct === "" || billingPct == null ? 100 : Math.max(0, Math.min(100, Number(billingPct) || 0));
  const billed = Math.round(actual * pct) / 100;
  const tax = Math.round(billed * rate) / 100;
  return { actual, rate, pct, billed, tax, fullTax: Math.round(actual * rate) / 100,
           final: Math.round((actual + tax) * 100) / 100, bankPart: Math.round((billed + tax) * 100) / 100,
           cashPart: Math.round((actual - billed) * 100) / 100 };
}

/** Promised vs actual delivery: late when delivered after the promise, or still not delivered once it has passed. */
export function deliveryNote(o) {
  if (!o.promised_date && !o.delivered_date) return null;
  const late = o.promised_date && ((o.delivered_date && o.delivered_date > o.promised_date)
    || (!o.delivered_date && o.promised_date < todayIST() && !CLOSED.has(o.status) && o.status !== "Delivered"));
  return { late: !!late, text: o.delivered_date ? `Delivered ${fmtDate(o.delivered_date)}` : `Due ${fmtDate(o.promised_date)}` };
}

export const isLate = (o) => !!deliveryNote(o)?.late && !o.delivered_date;
export const vendorLabel = (o) => o.vendor_name || o.vendor_code || "—";

/** The sheet's Dashboard over a set of orders: billed, paid, outstanding, % collected, by vendor and by status.
 * Quoted and cancelled orders owe nothing and are left out of the money. `masked` when any figure is hidden. */
export function summarize(rows) {
  const live = rows.filter((r) => !NOT_OWED.has(r.status));
  const masked = live.some((r) => r.total_balance_due == null || r.final_total == null);
  const sum = (list, k) => list.reduce((a, r) => a + (Number(r[k]) || 0), 0);
  const billed = sum(live, "final_total");
  const paid = sum(live, "total_paid");
  const due = sum(live, "total_balance_due");
  const byVendor = {};
  live.forEach((r) => {
    const k = vendorLabel(r);
    const v = byVendor[k] || (byVendor[k] = { vendor: k, orders: 0, billed: 0, cash: 0, bt: 0, paid: 0, due: 0 });
    v.orders += 1; v.billed += Number(r.final_total) || 0; v.cash += Number(r.other_due) || 0;
    v.bt += Number(r.bank_due) || 0; v.paid += Number(r.total_paid) || 0; v.due += Number(r.total_balance_due) || 0;
  });
  const byStatus = STATUSES.map((s) => ({ status: s, orders: rows.filter((r) => r.status === s).length,
                                           value: sum(rows.filter((r) => r.status === s), "final_total") }));
  const bySettlement = SETTLEMENT.map((s) => ({ status: s, orders: rows.filter((r) => r.settlement_status === s).length }));
  return { orders: rows.length, billed, paid, due, collected: billed > 0 ? paid / billed : 0, masked,
           byVendor: Object.values(byVendor).sort((a, b) => b.due - a.due), byStatus, bySettlement };
}

export const pct = (v) => (v == null ? MASK : `${Math.round((Number(v) || 0) * 100)}%`);
