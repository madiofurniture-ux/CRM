// Site visits (docs/DATA_MODEL_FIXES.md "Site visits"): the words the screens use.
export const VISIT_TYPES = [
  ["survey", "Survey"], ["measurement", "Measurement"], ["install", "Installation"],
  ["application", "Application (Madio Architectural Plasters)"], ["snag", "Snag"], ["service", "Service"],
];
export const typeLabel = (t) => (VISIT_TYPES.find(([k]) => k === t) || [t, t])[1];
export const visitDay = (v) => String(v.scheduled_at || "").slice(0, 10);
export const visitTime = (v) => String(v.scheduled_at || "").slice(11, 16);

/** Visits grouped by IST day, in order: [[day, [visits…]], …]. */
export function byDay(rows) {
  const out = new Map();
  [...(rows || [])].sort((a, b) => String(a.scheduled_at).localeCompare(String(b.scheduled_at)))
    .forEach((v) => { const d = visitDay(v); if (!out.has(d)) out.set(d, []); out.get(d).push(v); });
  return [...out.entries()];
}
