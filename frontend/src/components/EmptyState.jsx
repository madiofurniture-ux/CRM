import { EmptyTip } from "@/components/guide/GuideProvider";

/** A graceful "nothing here yet" block for list pages — icon + message,
 * replacing a bare line of text. `action` (optional) is a real button or link the person can use next.
 * `tip` (+ `tour`): what to do first, with "Show me" (docs/GUIDANCE.md); hidden for people who turned tips off. */
export default function EmptyState({ icon: Icon, title, hint, action, tip, tour }) {
  return (
    <div className="flex flex-col items-center justify-center gap-2 py-14 px-4 text-center" role="status">
      {Icon && (
        <span className="w-12 h-12 rounded-full bg-[var(--color-surface-muted)] grid place-items-center text-[var(--color-text-muted)]" aria-hidden="true">
          <Icon size={22} strokeWidth={1.6} />
        </span>
      )}
      <div className="text-sm font-semibold text-[var(--color-text)]">{title}</div>
      {hint && <div className="text-xs text-[var(--color-text-muted)] max-w-xs">{hint}</div>}
      {action && <div className="mt-2">{action}</div>}
      {tip && <EmptyTip tour={tour}>{tip}</EmptyTip>}
    </div>
  );
}
