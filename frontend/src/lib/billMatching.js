// Bill matching list filters (pages/BillMatching.jsx, docs/BILL_MATCHING.md). Pure, so they are tested on their own.

const open = (f) => !f.review;

/** The flags to show: one side (vendor, customer or all), one check or every check, reviewed ones only when asked,
 * and a search across the reference, the party, the title and the linked records. */
export function flagsFor(flags, { side = "all", check = "", showReviewed = false, q = "" } = {}) {
  const s = String(q || "").trim().toLowerCase();
  return (flags || []).filter((f) => (side === "all" || f.side === side)
    && (!check || f.check === check)
    && (showReviewed || open(f))
    && (!s || [f.ref, f.party_name, f.title, ...(f.records || []).map((r) => r.label)]
      .some((v) => String(v || "").toLowerCase().includes(s))));
}

/** How many flags nobody has reviewed yet. */
export const countOpen = (flags) => (flags || []).filter(open).length;
