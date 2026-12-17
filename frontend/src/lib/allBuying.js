// All buying in one list (owner's choice, Dec 17 2026: "Make all three"): purchase orders, vendor orders and vendor
// quote requests side by side on the Purchase Orders page. Each record stays what it is and opens its own page; this
// only lists them together. Salesforce shows related records of several objects in one list view on a parent;
// Dynamics 365 Supply Chain lists purchase orders and purchase requisitions in one procurement workspace.
//
// Amounts follow the audit rule (owner, Dec 16 2026): a PO shows its bill value (grand_total never holds the cash
// part, which is cash_part). A vendor order's total can hold its cash leg, so it shows only to people who can see cash.

export const KINDS = [
  { id: "po", label: "Purchase order" },
  { id: "vo", label: "Vendor order" },
  { id: "rfq", label: "Vendor quote request" },
];

const day = (v) => String(v || "").slice(0, 10);
const num = (v) => (v == null || v === "" || Number.isNaN(Number(v)) ? null : Number(v));

/** One row per record, newest first. */
export function mergeBuying({ pos = [], vos = [], rfqs = [] } = {}, { canSeeCash = false } = {}) {
  const rows = [
    ...pos.map((p) => ({
      kind: "po", id: p.id, no: p.po_no || "", date: day(p.date), status: p.status || "",
      vendor: p.vendor_name || p.vendor_code || "", division: p.division || "",
      about: "", amount: num(p.grand_total), to: `/purchase-orders?q=${encodeURIComponent(p.po_no || "")}`,
    })),
    ...vos.map((o) => ({
      kind: "vo", id: o.id, no: o.order_code || "", date: day(o.order_date || o.date || o.created_at), status: o.status || "",
      vendor: o.vendor_name || o.vendor_code || "", division: o.division || "",
      about: [o.site_location || o.site_name, o.client_name].filter(Boolean).join(" · "),
      amount: canSeeCash ? num(o.final_total) : null, to: `/manufacturer-orders/${o.id}`,
    })),
    ...rfqs.map((r) => ({
      kind: "rfq", id: r.id, no: r.rfq_no || "", date: day(r.date || r.created_at), status: r.status || "",
      vendor: `${(r.responses || []).length} asked`, division: r.division || "",
      about: r.title || r.site_location || "", amount: null, to: `/procurement/${r.id}`,
    })),
  ];
  return rows.sort((a, b) => (b.date || "").localeCompare(a.date || "") || (b.no || "").localeCompare(a.no || ""));
}

/** Rows of one kind ("all" for every kind) matching the search words. */
export function filterBuying(rows, kind = "all", term = "") {
  const t = term.trim().toLowerCase();
  return rows.filter((r) => (kind === "all" || r.kind === kind)
    && (!t || [r.no, r.vendor, r.about, r.status, r.division].some((v) => String(v || "").toLowerCase().includes(t))));
}
