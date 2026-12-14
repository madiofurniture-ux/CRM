import { useState } from "react";
import { X } from "lucide-react";
import { resultLine } from "@/lib/bulk";

/**
 * The bar that shows over a list while rows are ticked (docs/BULK_ACTIONS.md). Shared by Leads, Walk-ins,
 * Quotations and Follow-ups. The page owns the selection and the API call; the bar shows the count, offers
 * "Select all N that match", lets the person pick an action and its value, asks once to confirm with the count and
 * the action (there is no undo), and then shows what changed and what was skipped and why.
 *
 * actions: [{ key, label, Input: ({ value, onChange }) => element, ready(value) -> bool, describe(value) -> text }]
 * onRun(actionKey, value) -> Promise of the merged result (lib/bulk.js runBulk).
 */
export default function BulkActionBar({
  count, noun = "records", pageCount = 0, matchTotal = 0, allMatching = false, capped = false, selecting = false,
  onSelectAllMatching, onClear, actions, onRun, testId = "bulk",
}) {
  const [actionKey, setActionKey] = useState("");
  const [value, setValue] = useState(undefined);
  const [confirming, setConfirming] = useState(false);
  const [running, setRunning] = useState(false);
  const [progress, setProgress] = useState(null);
  const [result, setResult] = useState(null);
  const action = actions.find((a) => a.key === actionKey);
  const n = (x) => (x || 0).toLocaleString("en-IN");

  if (!count && !result) return null;

  const pick = (k) => { setActionKey(k); setValue(undefined); setConfirming(false); };
  const run = async () => {
    setRunning(true);
    setProgress(null);
    try {
      const res = await onRun(actionKey, value, (done, all) => setProgress({ done, all }));
      setResult(res);
      setConfirming(false);
      setActionKey("");
      setValue(undefined);
    } finally {
      setRunning(false);
    }
  };

  return (
    <div className="mb-3 rounded-[var(--radius-lg)] border border-[var(--color-primary-soft)] bg-[var(--color-surface)] p-3 text-sm space-y-2"
         data-testid={`${testId}-bar`}>
      {count > 0 && (
        <div className="flex flex-wrap items-center gap-2">
          <span className="font-semibold" data-testid={`${testId}-count`}>{n(count)} selected</span>
          {!allMatching && matchTotal > pageCount && count >= pageCount && onSelectAllMatching && (
            <button type="button" className="text-[var(--color-primary)] hover:underline disabled:opacity-60" disabled={selecting}
                    onClick={onSelectAllMatching} data-testid={`${testId}-select-all`}>
              {selecting ? "Selecting…" : `Select all ${n(matchTotal)} that match`}
            </button>
          )}
          {allMatching && capped && (
            <span className="text-[var(--color-text-muted)]" data-testid={`${testId}-capped`}>
              The first {n(count)} of {n(matchTotal)} are selected. Narrow the filters to reach the rest.
            </span>
          )}
          <button type="button" className="ml-auto p-1 rounded hover:bg-[var(--color-surface-muted)] text-[var(--color-text-muted)]"
                  onClick={() => { onClear(); setConfirming(false); }} title="Clear the selection" aria-label="Clear the selection"
                  data-testid={`${testId}-clear`}><X size={14} /></button>
        </div>
      )}
      {count > 0 && (
        <div className="flex flex-wrap items-center gap-2">
          <select value={actionKey} onChange={(e) => pick(e.target.value)} aria-label="Bulk action" disabled={running}
                  className="min-h-[36px] px-2 rounded border border-[var(--color-border)] bg-[var(--color-surface)]"
                  data-testid={`${testId}-action`}>
            <option value="">Choose an action…</option>
            {actions.map((a) => <option key={a.key} value={a.key}>{a.label}</option>)}
          </select>
          {action && <action.Input value={value} onChange={(v) => { setValue(v); setConfirming(false); }} />}
          {action && !confirming && (
            <button type="button" className="btn-primary" disabled={!action.ready(value) || running}
                    onClick={() => setConfirming(true)} data-testid={`${testId}-apply`}>Apply</button>
          )}
        </div>
      )}
      {confirming && action && (
        <div className="flex flex-wrap items-center gap-2 rounded bg-[var(--color-surface-muted)] p-2" data-testid={`${testId}-confirm`}>
          <span>{action.describe(value, count)} This can't be undone in one step.</span>
          <button type="button" className="btn-primary" disabled={running} onClick={run} data-testid={`${testId}-confirm-yes`}>
            {running ? (progress ? `Changing ${n(progress.done)} of ${n(progress.all)}…` : "Changing…") : `Change ${n(count)} ${noun}`}
          </button>
          <button type="button" className="btn-ghost" disabled={running} onClick={() => setConfirming(false)}>Cancel</button>
        </div>
      )}
      {result && (
        <div className="rounded border border-[var(--color-border)] p-2 space-y-1" data-testid={`${testId}-result`}>
          <div className="flex items-center gap-2">
            <span className="font-semibold" data-testid={`${testId}-result-line`}>{resultLine(result, noun)}</span>
            <button type="button" className="ml-auto p-1 rounded hover:bg-[var(--color-surface-muted)] text-[var(--color-text-muted)]"
                    onClick={() => setResult(null)} aria-label="Close the result" data-testid={`${testId}-result-close`}><X size={14} /></button>
          </div>
          {result.error && <div className="text-[var(--color-danger)]">The change stopped part way. The rest wasn't sent.</div>}
          {(result.skipped || []).length > 0 && (
            <ul className="max-h-40 overflow-y-auto text-[var(--color-text-muted)]" data-testid={`${testId}-skipped`}>
              {result.skipped.map((s) => <li key={s.id}>{s.name || s.id}: {s.reason}</li>)}
            </ul>
          )}
          {(result.held_messages || []).length > 0 && (
            <div className="text-[var(--color-text-muted)]" data-testid={`${testId}-held`}>
              Customer messages held back, not sent: {result.held_messages.map((h) => `${h.record} (${h.message})`).join(", ")}
            </div>
          )}
        </div>
      )}
    </div>
  );
}
