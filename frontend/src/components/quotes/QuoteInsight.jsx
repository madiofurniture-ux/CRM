import { CheckCircle2, Circle, Lightbulb, ArrowRight } from "lucide-react";

/**
 * Deal health, the next step and what a sales order needs, for an open quotation (GET /quotes/{id}/context
 * `health`, `next_step`, `readiness`; backend/quote_health.py). From the MADIO CRM redesign page.
 * Salesforce Path: key fields and guidance per stage. Dynamics business process flow: the fields a stage needs.
 * Shown as advice; nothing here blocks Convert.
 */
const LEVEL = {
  Good: "bg-[var(--color-success-soft,#ebf7e6)] text-[var(--color-success,#2e844a)]",
  Fair: "bg-[var(--color-warning-soft,#fef1e6)] text-[var(--color-warning,#a96404)]",
  Poor: "bg-[var(--color-danger-soft,#fef1ee)] text-[var(--color-danger,#ba0517)]",
};

export function HealthPill({ health }) {
  if (!health) return null;
  return (
    <span className={`inline-flex items-center gap-1 text-xs font-semibold px-2 py-0.5 rounded-full ${LEVEL[health.level] || ""}`}
          title={(health.reasons || []).join(". ")} data-testid="quote-health">
      {health.level}
      {health.days_quiet > 0 && <span className="font-normal">· quiet {health.days_quiet} day{health.days_quiet === 1 ? "" : "s"}</span>}
    </span>
  );
}

export default function QuoteInsight({ health, nextStep, readiness }) {
  const items = readiness || [];
  const done = items.filter((i) => i.done).length;
  if (!health && !nextStep?.text && !items.length) return null;
  return (
    <div className="grid gap-3 md:grid-cols-[1fr_minmax(0,22rem)]" data-testid="quote-insight">
      <div className="space-y-2">
        {nextStep?.text && (
          <div className="flex items-start gap-2 rounded-lg border border-[var(--color-primary,#0176d3)] bg-[var(--color-primary-soft,#eef4ff)] px-3 py-2"
               data-testid="quote-next-step">
            <ArrowRight size={16} className="mt-0.5 shrink-0 text-[var(--color-primary,#0176d3)]" />
            <div className="text-sm"><span className="font-semibold">Next step: </span>{nextStep.text}</div>
          </div>
        )}
        {health && (
          <div className="text-xs text-[var(--color-text-muted)] flex flex-wrap items-center gap-2" data-testid="quote-health-row">
            <HealthPill health={health} />
            <span>{(health.reasons || []).join(" · ")}</span>
          </div>
        )}
        {nextStep?.tip && (
          <p className="text-xs text-[var(--color-text-muted)] flex items-start gap-1.5" data-testid="quote-stage-tip">
            <Lightbulb size={14} className="mt-0.5 shrink-0" />{nextStep.tip}
          </p>
        )}
      </div>
      {items.length > 0 && (
        <div className="rounded-lg border border-[var(--color-border)] p-3" data-testid="quote-readiness">
          <div className="flex items-baseline justify-between mb-1.5">
            <h3 className="text-sm font-semibold">Needed before sales order</h3>
            <span className="text-xs text-[var(--color-text-muted)]">{done} of {items.length}</span>
          </div>
          <ul className="space-y-1">
            {items.map((i) => (
              <li key={i.id} className="flex items-start gap-2 text-sm" data-testid={`ready-${i.id}`} title={i.done ? "" : i.hint}>
                {i.done
                  ? <CheckCircle2 size={16} className="mt-0.5 shrink-0 text-[var(--color-success,#2e844a)]" />
                  : <Circle size={16} className="mt-0.5 shrink-0 text-[var(--color-text-muted)]" />}
                <span className={i.done ? "text-[var(--color-text-muted)]" : ""}>
                  {i.label}
                  {!i.done && i.hint && <span className="block text-xs text-[var(--color-text-muted)]">{i.hint}</span>}
                </span>
              </li>
            ))}
          </ul>
        </div>
      )}
    </div>
  );
}
