import { RESPONSE_CHIP, dueLabel, responseState } from "../lib/leadResponse";

/** "Not contacted" on a new lead nobody has called, messaged or met yet, coloured by how close its response time
 * is (docs/LEAD_RESPONSE.md). Nothing once contacted, or for a lead with no response time. */
export default function ResponseChip({ lead, now, closed = false, className = "" }) {
  if (closed) return null;
  const state = responseState(lead, now || new Date());
  const chip = RESPONSE_CHIP[state];
  if (!chip) return null;
  const when = dueLabel(lead.response_due_at, now || new Date());
  const title = state === "overdue"
    ? `Nobody has called, messaged or met this customer yet. It was due by ${when}.`
    : `Nobody has called, messaged or met this customer yet. Contact them by ${when}.`;
  return (
    <span className={`text-[10px] px-1.5 py-0.5 rounded font-semibold ${chip.tone} ${className}`} title={title}
          data-testid={`lead-response-${lead.id}`} data-state={state}>{chip.label}</span>
  );
}
