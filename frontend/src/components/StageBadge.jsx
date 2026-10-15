// Aura Blue stage-pill mapping: New/Contacted ~ Discovery, Qualified stays
// cobalt, Quoted ~ Proposal (amber), Negotiation ~ Closing (indigo).
const MAP = {
  New: { bg: "bg-[var(--brand-soft)]", text: "text-[var(--brand-hover)]", dot: "bg-[var(--brand)]" },
  Contacted: { bg: "bg-[var(--brand-soft)]", text: "text-[var(--brand-hover)]", dot: "bg-[var(--brand)]" },
  Qualified: { bg: "bg-[var(--brand)]", text: "text-white", dot: "bg-white" },
  Quoted: { bg: "bg-[var(--warn-soft)]", text: "text-[var(--warn)]", dot: "bg-[var(--warn)]" },
  Negotiation: { bg: "bg-[var(--color-navy,#14213d)]", text: "text-white", dot: "bg-white/70" },
  // Manufacturer-order production states. Quoted/Delivered already map
  // above and carry the same meaning here (draft-ish amber, done green).
  Confirmed: { bg: "bg-[var(--brand)]", text: "text-white", dot: "bg-white" },
  "In Production": { bg: "bg-[var(--color-navy,#14213d)]", text: "text-white", dot: "bg-white/70" },
  Dispatched: { bg: "bg-[var(--warn-soft)]", text: "text-[var(--warn)]", dot: "bg-[var(--warn)]" },
  Installed: { bg: "bg-[var(--moss-soft)]", text: "text-[var(--moss)]", dot: "bg-[var(--moss)]" },
  Won: { bg: "bg-[var(--moss-soft)]", text: "text-[var(--moss)]", dot: "bg-[var(--moss)]" },
  Delivered: { bg: "bg-[var(--moss-soft)]", text: "text-[var(--moss)]", dot: "bg-[var(--moss)]" },
  Lost: { bg: "bg-[var(--danger-soft)]", text: "text-[var(--danger)]", dot: "bg-[var(--danger)]" },
  Partial: { bg: "bg-[var(--warn-soft)]", text: "text-[var(--warn)]", dot: "bg-[var(--warn)]" },
  "In Stock": { bg: "bg-[var(--moss-soft)]", text: "text-[var(--moss)]", dot: "bg-[var(--moss)]" },
  Display: { bg: "bg-[var(--brand-soft)]", text: "text-[var(--brand-hover)]", dot: "bg-[var(--brand)]" },
  Sold: { bg: "bg-[var(--surface-2)]", text: "text-[var(--ink-2)]", dot: "bg-[var(--ink-3)]" },
  Missing: { bg: "bg-[var(--danger-soft)]", text: "text-[var(--danger)]", dot: "bg-[var(--danger)]" },
  Reserved: { bg: "bg-[var(--warn-soft)]", text: "text-[var(--warn)]", dot: "bg-[var(--warn)]" },
  Low: { bg: "bg-[var(--surface-2)]", text: "text-[var(--ink-2)]", dot: "bg-[var(--ink-3)]" },
  Medium: { bg: "bg-[var(--brand)]", text: "text-white", dot: "bg-white" },
  High: { bg: "bg-[var(--warn)]", text: "text-white", dot: "bg-white" },
};

import { memo } from "react";

function StageBadge({ stage }) {
  const m = MAP[stage] || MAP.New;
  return (
    <span className={`inline-flex items-center gap-1.5 px-2 py-0.5 rounded-full text-[11px] font-medium ${m.bg} ${m.text}`}>
      <span className={`w-1.5 h-1.5 rounded-full ${m.dot}`} aria-hidden="true" />
      {stage || "—"}
    </span>
  );
}

export default memo(StageBadge);
