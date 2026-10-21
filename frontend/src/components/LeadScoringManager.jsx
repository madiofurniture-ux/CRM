import { useEffect, useState } from "react";
import { toast } from "sonner";
import api, { formatApiError } from "@/lib/api";

// Weights a company can tune, grouped the way the score is built.
const GROUPS = [
  ["Fit: is this a good lead for us", [
    ["high_value", "Large deal from (₹)"], ["high_value_points", "Points: large deal"],
    ["mid_value", "Good deal from (₹)"], ["mid_value_points", "Points: good deal"],
    ["warm_source_points", "Points: warm source"], ["architect_points", "Points: architect involved"],
    ["requirement_points", "Points: requirement captured"], ["contact_details_points", "Points: email / address given"],
  ]],
  ["Intent: is the customer moving", [
    ["showroom_visit_points", "Visited the showroom"], ["shortlist_points", "Shortlisted products"],
    ["quote_points", "Quotation sent"], ["interested_call_points", "Last call: interested"],
    ["callback_call_points", "Last call: call back"], ["not_interested_points", "Last call: not interested"],
    ["confidence_factor", "× rep confidence (0–1)"],
  ]],
  ["Freshness: is anyone working it", [
    ["touched_3d_points", "Worked in last 3 days"], ["touched_7d_points", "Worked this week"],
    ["silent_21d_points", "Silent 21+ days"], ["silent_45d_points", "Silent 45+ days"],
    ["overdue_followup_points", "Follow-up overdue"], ["stale_no_quote_days", "Old with no quote after (days)"],
    ["stale_no_quote_points", "Points: old with no quote"],
  ]],
  ["Grades and timing", [
    ["hot_at", "Hot from score"], ["warm_at", "Warm from score"], ["cool_at", "Cool from score"],
    ["quote_followup_days", "Chase a quote after (days)"], ["reengage_days", "Re-engage after silent (days)"],
  ]],
];

/** Master Data → Lead scoring: the company's weights for the rule-based score.
 * No AI: every point is a rule shown here and explained on each lead. */
export default function LeadScoringManager() {
  const [rules, setRules] = useState(null);
  const [defaults, setDefaults] = useState(null);
  const [saving, setSaving] = useState(false);

  useEffect(() => {
    api.get("/lead-scoring/rules", { skipCache: true })
      .then(({ data }) => { setRules(data.rules); setDefaults(data.defaults); })
      .catch(() => setRules(false));
  }, []);

  const save = async (next) => {
    setSaving(true);
    try {
      const { data } = await api.put("/lead-scoring/rules", { rules: next });
      setRules(data.rules);
      toast.success("Lead scoring saved");
    } catch (e) {
      toast.error(formatApiError(e.response?.data?.detail) || "Couldn't save lead scoring");
    } finally {
      setSaving(false);
    }
  };

  if (rules === false) return null;
  if (!rules) return <div className="text-sm text-[var(--ink-3)]">Loading lead scoring…</div>;
  const set = (k, v) => setRules((r) => ({ ...r, [k]: v }));

  return (
    <section className="bg-[var(--surface)] border border-[var(--border)] rounded-xl p-4 space-y-4" data-testid="lead-scoring-manager">
      <div>
        <h3 className="font-heading font-semibold">Lead scoring</h3>
        <p className="text-xs text-[var(--ink-3)]">
          Every open lead gets a 0–100 score and a next best action from these rules. Changing a weight re-scores every lead at once.
        </p>
      </div>
      {GROUPS.map(([title, fields]) => (
        <div key={title}>
          <div className="text-[11px] font-semibold uppercase tracking-wider text-[var(--ink-3)] mb-1">{title}</div>
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-2">
            {fields.map(([k, label]) => (
              <label key={k} className="flex items-center justify-between gap-2 text-sm">
                <span>{label}</span>
                <input type="number" step="any" value={rules[k]} data-testid={`ls-${k}`}
                       onChange={(e) => set(k, e.target.value)}
                       className="w-24 px-2 py-1 rounded-md border border-[var(--border)] bg-[var(--surface)] text-right font-mono text-xs" />
              </label>
            ))}
          </div>
        </div>
      ))}
      <label className="block text-sm">
        <span className="text-[11px] font-semibold uppercase tracking-wider text-[var(--ink-3)]">Warm sources (one per line)</span>
        <textarea rows={3} value={(rules.warm_sources || []).join("\n")}
                  onChange={(e) => set("warm_sources", e.target.value.split("\n"))}
                  className="mt-1 w-full px-2 py-1 rounded-md border border-[var(--border)] bg-[var(--surface)] text-xs" />
      </label>
      <div className="flex gap-2">
        <button type="button" disabled={saving} onClick={() => save({ ...rules, warm_sources: (rules.warm_sources || []).filter((s) => s.trim()) })}
                className="px-3 py-1.5 rounded-md bg-[var(--color-primary)] text-white text-sm disabled:opacity-60" data-testid="ls-save">
          {saving ? "Saving…" : "Save"}
        </button>
        <button type="button" disabled={saving} onClick={() => save(defaults)}
                className="px-3 py-1.5 rounded-md border border-[var(--border)] text-sm">Reset to defaults</button>
      </div>
    </section>
  );
}
