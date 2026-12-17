// New leads nobody has contacted (docs/LEAD_RESPONSE.md). The server gives a lead made live a response time
// (`response_due_at`) and marks `first_contacted_at` when someone calls, messages or meets the customer. This reads
// where a lead stands; backend/lead_response.py `state()` is the same rule.

export const DUE_SOON_MINUTES = 30;

/** "waiting" | "due_soon" | "overdue" | "contacted" | "" (no clock: older, imported, or switched off). */
export function responseState(lead, now = new Date()) {
  if (!lead) return "";
  if (lead.first_contacted_at) return "contacted";
  const due = lead.response_due_at ? new Date(lead.response_due_at) : null;
  if (!due || Number.isNaN(due.getTime())) return "";
  const left = due.getTime() - now.getTime();
  if (left <= 0) return "overdue";
  if (left <= DUE_SOON_MINUTES * 60 * 1000) return "due_soon";
  return "waiting";
}

/** Still waiting on a first contact (and not closed). */
export function notContacted(lead, now = new Date(), isClosed = () => false) {
  const s = responseState(lead, now);
  return (s === "waiting" || s === "due_soon" || s === "overdue") && !isClosed(lead);
}

const TIME = { hour: "numeric", minute: "2-digit", hour12: true, timeZone: "Asia/Kolkata" };

/** "Call by 1:00 pm", "Call by 16 Dec, 11:30 am", in India time. */
export function dueLabel(iso, now = new Date()) {
  const d = iso ? new Date(iso) : null;
  if (!d || Number.isNaN(d.getTime())) return "";
  const day = (x) => x.toLocaleDateString("en-IN", { timeZone: "Asia/Kolkata" });
  const time = d.toLocaleTimeString("en-IN", TIME).toLowerCase();
  if (day(d) === day(now)) return time;
  const date = d.toLocaleDateString("en-IN", { day: "numeric", month: "short", timeZone: "Asia/Kolkata" });
  return `${date}, ${time}`;
}

export const RESPONSE_CHIP = {
  waiting: { label: "Not contacted", tone: "bg-slate-100 text-slate-700" },
  due_soon: { label: "Not contacted · due soon", tone: "bg-amber-50 text-amber-800" },
  overdue: { label: "Not contacted · overdue", tone: "bg-red-50 text-red-700" },
};
