import { useState } from "react";
import { Flame } from "lucide-react";
import api from "@/lib/api";
import { Popover, PopoverContent, PopoverTrigger } from "@/components/ui/popover";

export const GRADE_TONE = {
  Hot: "bg-red-50 text-red-700 border-red-200",
  Warm: "bg-amber-50 text-amber-700 border-amber-200",
  Cool: "bg-blue-50 text-blue-700 border-blue-200",
  Cold: "bg-slate-100 text-slate-600 border-slate-200",
};

/** A lead's rule-based score (GET /leads/scores). Clicking it opens the reasons
 * behind the number (GET /leads/{id}/score) and the suggested next step. */
export default function LeadScoreBadge({ leadId, score }) {
  const [detail, setDetail] = useState(null);
  const [failed, setFailed] = useState(false);
  if (!score || !GRADE_TONE[score.grade]) return null;

  const open = (isOpen) => {
    if (!isOpen || detail) return;
    api.get(`/leads/${leadId}/score`, { skipCache: true })
      .then((r) => setDetail(r.data)).catch(() => setFailed(true));
  };
  const na = (detail || score).next_action;

  return (
    <Popover onOpenChange={open}>
      <PopoverTrigger asChild>
        <button type="button" data-testid={`lead-score-${leadId}`}
                title={`Lead score ${score.score}/100 (${score.grade}). Click to see why.`}
                className={`inline-flex items-center gap-0.5 text-[10px] px-1.5 py-0.5 rounded border font-semibold ${GRADE_TONE[score.grade]}`}>
          {score.grade === "Hot" && <Flame size={10} />}{score.score} · {score.grade}
        </button>
      </PopoverTrigger>
      <PopoverContent className="w-72 text-xs space-y-2" align="start">
        <div className="font-semibold text-sm">Score {score.score}/100 · {score.grade}</div>
        {na && (
          <div className={`rounded-md border p-2 ${na.urgent ? "border-red-200 bg-red-50" : "border-[var(--color-border)]"}`}>
            <div className="text-[10px] uppercase tracking-wider text-[var(--color-text-muted)]">Next best action</div>
            <div className="font-semibold">{na.label}</div>
            <div className="text-[var(--color-text-muted)]">{na.why}</div>
          </div>
        )}
        {!detail && !failed && <div className="text-[var(--color-text-muted)]">Loading reasons…</div>}
        {failed && <div className="text-[var(--color-danger)]">Couldn't load the reasons.</div>}
        {detail && (
          <ul className="space-y-1" data-testid="lead-score-reasons">
            {detail.reasons.map((r) => (
              <li key={r.label} className="flex justify-between gap-2">
                <span>{r.label}</span>
                <span className={`font-mono ${r.points < 0 ? "text-[var(--color-danger)]" : "text-[var(--color-success,#15803d)]"}`}>
                  {r.points > 0 ? "+" : ""}{r.points}
                </span>
              </li>
            ))}
            {!detail.reasons.length && <li className="text-[var(--color-text-muted)]">Nothing scored yet.</li>}
          </ul>
        )}
        <div className="text-[10px] text-[var(--color-text-muted)]">Rule-based: an admin sets the weights in Master Data → Lead scoring.</div>
      </PopoverContent>
    </Popover>
  );
}
