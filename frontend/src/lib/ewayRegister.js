/** Which e-way bills show under each tab of the register (pages/EWayBills.jsx). */

export function needsAction(r) {
  if (r.status === "JSON Exported") return true;                              // downloaded, number not typed back
  return r.status === "Generated" && ["Expired", "Expiring soon"].includes(r.expiry?.state);
}

export function inTab(r, tab) {
  switch (tab) {
    case "Needs action": return needsAction(r);
    case "On the way": return r.status === "Generated" && r.expiry?.state !== "Delivered";
    case "Drafts": return r.status === "Draft" || r.status === "JSON Exported";
    case "Generated": return r.status === "Generated";
    case "Cancelled": return r.status === "Cancelled";
    default: return true;
  }
}
