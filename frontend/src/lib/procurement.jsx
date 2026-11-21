/**
 * Procurement (docs/VENDOR_RFQ.md): vendor quotation requests. A request asks one or more vendors to quote; each
 * vendor's answer is a response. Only the chosen quote becomes a vendor order. Mirrors backend/vendor_rfq.py.
 */
export const REQUEST_STAGES = ["Draft", "Sent", "Quotes in", "Awarded"];
export const REQUEST_STATUSES = [...REQUEST_STAGES, "Closed"];
export const OPEN_REQUEST = new Set(["Draft", "Sent", "Quotes in"]);

export const RESPONSE_TONE = {
  "Not sent": "bg-slate-100 text-slate-600",
  Requested: "bg-sky-100 text-sky-800",
  Received: "bg-amber-100 text-amber-800",
  Accepted: "bg-emerald-100 text-emerald-800",
  Declined: "bg-slate-100 text-slate-500",
  Lost: "bg-red-50 text-red-700",
  Expired: "bg-orange-100 text-orange-800",
  "No response": "bg-slate-100 text-slate-500",
};
export const REQUEST_TONE = {
  Draft: "bg-slate-100 text-slate-600", Sent: "bg-sky-100 text-sky-800", "Quotes in": "bg-amber-100 text-amber-800",
  Awarded: "bg-emerald-100 text-emerald-800", Closed: "bg-slate-100 text-slate-500",
};
export const QUOTED = new Set(["Received", "Accepted", "Lost", "Expired"]);

/** A vendor's label: name when the person may see supplier names, else the code. */
export const vendorName = (r, contacts = {}) => r.vendor_name || contacts[r.vendor_id]?.name || r.vendor_code || "Vendor";

/** A vendor's quote worked out as the server does (vendor_rfq.response_money), to show while typing. */
export function quoteMath(lines, rates, amount, taxRate, billingPct) {
  const priced = lines.filter((l) => Number(rates?.[l.id]) > 0);
  const actual = priced.length
    ? Math.round(priced.reduce((s, l) => s + Number(rates[l.id]) * (Number(l.qty) || 0), 0) * 100) / 100
    : Math.max(0, Number(amount) || 0);
  const rate = taxRate === "" || taxRate == null ? 18 : Math.max(0, Math.min(28, Number(taxRate) || 0));
  const pct = billingPct === "" || billingPct == null ? 100 : Math.max(0, Math.min(100, Number(billingPct) || 0));
  const tax = Math.round(actual * pct / 100 * rate) / 100;
  return { actual, tax, final: Math.round((actual + tax) * 100) / 100, fromLines: priced.length > 0 };
}

export const fmtQty = (q) => { const n = Number(q) || 0; return Number.isInteger(n) ? String(n) : String(+n.toFixed(3)); };
export const lineSize = (l) => (l.w || l.h ? `${fmtQty(l.w)} × ${fmtQty(l.h)} ${l.dim_unit || ""}`.trim() : "");

export function StatusPill({ status, tone = RESPONSE_TONE, testid }) {
  return <span data-testid={testid} className={`text-[11px] font-semibold px-1.5 py-0.5 rounded whitespace-nowrap ${tone[status] || "bg-slate-100 text-slate-600"}`}>{status}</span>;
}
