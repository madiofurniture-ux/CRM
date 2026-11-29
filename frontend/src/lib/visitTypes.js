// Visitor type: who came to the store (docs/FOOTFALL.md, backend/visit_types.py). Same keys and order as the server.
// `tone` is a .tone-pill colour (lib/statusColors.js classes), so the list and the report read alike.
export const VISIT_TYPES = [
  { key: "regular", label: "Regular walk-in", short: "Regular", tone: "new" },
  { key: "architect_referral", label: "Referred by architect", short: "Architect referral", tone: "proposal" },
  { key: "customer_referral", label: "Referred by customer", short: "Customer referral", tone: "won" },
  { key: "navaki", label: "Referred by Navaki", short: "Navaki", tone: "moving" },
  { key: "architect", label: "Architect (on their own)", short: "Architect visit", tone: "hold" },
  { key: "with_architect", label: "Visitor with architect", short: "With architect", tone: "closing" },
];
export const NEEDS_ARCHITECT = new Set(["architect_referral", "with_architect", "architect"]);
const BY_KEY = Object.fromEntries(VISIT_TYPES.map((t) => [t.key, t]));

// A walk-in saved before the type existed: worked out from its fields, as the server does.
export function visitTypeOf(v = {}) {
  if (BY_KEY[v.visit_type]) return v.visit_type;
  if (String(v.visit_kind || "").toLowerCase() === "architect") return "architect";
  if (/navaki/i.test(v.referred_by || "") || /navaki/i.test(v.reference || "")) return "navaki";
  if (v.reference_id) return v.architect_came ? "with_architect" : "architect_referral";
  if (v.referrer_customer_id) return "customer_referral";
  if (/^\s*(ar\.?|arch\.?|architect)\b/i.test(v.reference || "")) return "architect_referral";
  return "regular";
}

export const visitTypeInfo = (key) => BY_KEY[key] || BY_KEY.regular;
export const visitTypeLabel = (v) => visitTypeInfo(visitTypeOf(v)).label;
