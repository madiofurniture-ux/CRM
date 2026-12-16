import { Flame, Lightbulb } from "lucide-react";
import { RelatedCard } from "@/components/record/RecordPage";

/**
 * Lead score (docs/LEAD_SCORE.md): the server's `smart_score` on a lead ({value, band, reasons, next_step}), worked
 * out from rules on the lead (stage, source, value, last contact, follow-up, the salesperson's confidence). Won and
 * lost leads have none, so nothing is drawn for them.
 */
export const BAND_TONE = { Hot: "lost", Warm: "closing", Cold: "neutral" };

export function LeadScoreChip({ score, testid }) {
  if (!score) return null;
  const tip = [`Lead score ${score.value} of 100`, ...(score.reasons || []), score.next_step && `Next: ${score.next_step}`]
    .filter(Boolean).join("\n");
  return (
    <span className={`tone-pill tone-pill--${BAND_TONE[score.band] || "neutral"} !text-[10px] !py-0 !px-1.5 font-semibold`}
          title={tip} aria-label={`${score.band} lead, score ${score.value} of 100`} data-testid={testid} data-band={score.band}>
      {score.band === "Hot" && <Flame size={10} aria-hidden="true" />}
      {score.band} · {score.value}
    </span>
  );
}

export function LeadScoreCard({ score, testid = "lead-side-score" }) {
  if (!score) return null;
  return (
    <RelatedCard title="Lead score" icon={Flame} testid={testid}
                 action={<LeadScoreChip score={score} testid={`${testid}-chip`} />}>
      <div className="h-1.5 rounded-full bg-[var(--color-surface-muted)] overflow-hidden mt-1" aria-hidden="true">
        <div className={`h-full tone-pill--${BAND_TONE[score.band] || "neutral"}`}
             style={{ width: `${Math.max(4, Math.min(100, score.value))}%`, background: "currentColor" }} />
      </div>
      {score.next_step && (
        <div className="mt-3 flex gap-2 rounded-md bg-[var(--color-primary-soft)] px-2.5 py-2 text-sm text-[var(--color-text)]"
             data-testid={`${testid}-next`}>
          <Lightbulb size={15} className="shrink-0 mt-0.5 text-[var(--color-primary)]" aria-hidden="true" />
          <span><span className="font-semibold">Next step: </span>{score.next_step}</span>
        </div>
      )}
      {(score.reasons || []).length > 0 && (
        <ul className="mt-2 space-y-1 text-xs text-[var(--color-text-muted)]">
          {score.reasons.map((r) => <li key={r}>• {r}</li>)}
        </ul>
      )}
    </RelatedCard>
  );
}
