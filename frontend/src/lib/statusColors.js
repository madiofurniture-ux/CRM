/**
 * One colour language for every stage and status in the CRM, the way
 * Salesforce colours its Path and picklist values: a value is placed in one of
 * a few "tones" by what it means, so "Quoted" on a lead, "Sent" on an invoice
 * and "Pending" on a PO all read as "waiting on the customer" at a glance.
 *
 *   new       light blue  just in, nobody has worked it yet (New, Draft, Open)
 *   working   blue        being worked (Contacted, Qualified, Confirmed, In Progress)
 *   proposal  amber       waiting on someone (Quoted, Sent, Pending, Partial)
 *   closing   purple      late stage / being made (Negotiation, In Production)
 *   moving    teal        on the way (Dispatched, Arrived, Visit scheduled)
 *   won       green       done well (Won, Paid, Delivered, Installed, Approved)
 *   lost      red         stopped or needs attention (Lost, Cancelled, Overdue)
 *   hold      grey        parked (On hold, Dormant, Sold)
 *   neutral   grey        we don't know what it means
 *
 * Stages are tenant-configurable (Admin → Workflows), so a workflow stage, when
 * given, wins for closed stages: terminal + won is green, terminal otherwise is
 * red, and an open stage whose name we don't recognise is "working".
 * Colours live in index.css (`.tone-*`); every text / background pair is at
 * least 4.5:1, and badges always show the text too, so colour is never the
 * only signal.
 */

export const TONES = [
  { key: "new", label: "New", hint: "Just in, not worked yet" },
  { key: "working", label: "Being worked", hint: "Contacted, qualified, confirmed" },
  { key: "proposal", label: "Waiting", hint: "Quoted, sent, pending, part paid" },
  { key: "closing", label: "Closing / in production", hint: "Negotiation, production, installation" },
  { key: "moving", label: "On the way", hint: "Dispatched, arrived, visit scheduled" },
  { key: "won", label: "Done", hint: "Won, paid, delivered, installed" },
  { key: "lost", label: "Lost / needs attention", hint: "Lost, cancelled, rejected, overdue" },
  { key: "hold", label: "Parked", hint: "On hold, dormant, sold" },
];
const TONE_KEYS = new Set([...TONES.map((t) => t.key), "neutral"]);

// Priority picklists (tasks, tickets) use the same pills with their own meaning.
const PRIORITY = { hot: "lost", high: "lost", urgent: "lost", medium: "proposal", normal: "working", low: "hold" };

// Checked in order; the first rule whose pattern matches wins. Order matters:
// "Unpaid" / "Partially paid" must be caught before "paid", "Not converted"
// before "converted", "Closed lost" before "closed".
const RULES = [
  ["hold", /\bnot (converted|interested yet)\b/],
  ["lost", /\b(lost|cancel(l)?ed|cancel|reject(ed)?|declined|expired|missing|overdue|failed|dead|junk|not interested|lapsed|void|bounced|refused)\b/],
  ["proposal", /\b(unpaid|unbilled|partial(ly)?|part[- ]paid|balance due)\b/],
  ["won", /\b(won|paid|delivered|installed|complete(d)?|approved|received|converted|done|resolved|awarded|in stock|settled|booked|success(ful)?|closed won|handed over|fulfilled|cleared|available|returned)\b/],
  ["hold", /\b(on hold|hold|dormant|sold|inactive|archived|no response|paused|closed|parked|stale|kept|discontinued)\b/],
  ["moving", /\b(checked out|lent|dispatch(ed)?|arrived|in transit|transit|shipped|out for delivery|visit scheduled|scheduled|on site)\b/],
  ["closing", /\b(negotiat(ion|ing)?|production|in production|installation|application|checked|counted|ready|final|closing|commit(ted)?)\b/],
  ["proposal", /\b(quoted?|quotes in|sent|proposal|pending|reserved|waiting|issued|awaiting|due|submitted|review|estimate)\b/],
  ["working", /\b(contacted|qualified|confirmed|in progress|progress|assigned|follow[- ]?up|working|survey|measurement|design|active|meeting|demo|visited|warm)\b/],
  ["new", /\b(new|draft|open|prospect|expected|not started|raised|enquiry|inquiry|lead|cold|display|fresh)\b/],
];

/**
 * The tone for a stage / status value.
 * @param {string} value the stage or status text
 * @param {object} [stage] the workflow stage for it (`wf.stageOf(value)`), if known
 */
export function toneOf(value, stage = null) {
  if (stage?.terminal) return stage.won ? "won" : "lost";
  const v = String(value ?? "").trim().toLowerCase().replace(/[_]+/g, " ");
  if (!v) return "neutral";
  if (PRIORITY[v]) return PRIORITY[v];
  for (const [tone, re] of RULES) if (re.test(v)) return tone;
  return stage ? "working" : "neutral";
}

export const safeTone = (t) => (TONE_KEYS.has(t) ? t : "neutral");

/** Kanban column / card accent: a coloured top border in the tone's strong colour. */
export const toneAccentClass = (tone) => `tone-accent tone-accent--${safeTone(tone)}`;

/** Small filled dot in the tone's strong colour. */
export const toneDotClass = (tone) => `tone-dot tone-dot--${safeTone(tone)}`;

/**
 * How a due / follow-up date reads today: "overdue" (red), "today" (amber),
 * "soon" (within `soonDays`, blue) or "later". Closed records never go overdue.
 * Dates are compared as IST "YYYY-MM-DD" strings (see lib/format.js todayIST).
 */
export function dueState(date, today, { closed = false, soonDays = 2 } = {}) {
  if (!date || closed) return "none";
  const d = String(date).slice(0, 10);
  if (d < today) return "overdue";
  if (d === today) return "today";
  const ms = Date.parse(`${d}T00:00:00Z`) - Date.parse(`${today}T00:00:00Z`);
  if (Number.isFinite(ms) && ms <= soonDays * 86400000) return "soon";
  return "later";
}

export const DUE_LABEL = { overdue: "Overdue", today: "Today", soon: "Soon", later: "", none: "" };
