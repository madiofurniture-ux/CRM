import { useState } from "react";
import { Link } from "react-router-dom";
import { toast } from "sonner";
import { AlertTriangle, CheckCircle2, FileText } from "lucide-react";
import api from "@/lib/api";
import { errText, isConflict } from "./studioUtils";

/** Request Quotation: one draft quote per division on the board, made by the existing quote engine.
 * Safe to press again or retry: the server returns the same quote for the same board and division. */
export default function QuotationPanel({ board, canCreate, onBoard, onReload }) {
  const [busy, setBusy] = useState("");          // the division being requested
  const [error, setError] = useState(null);      // { division, message }
  const [done, setDone] = useState(null);        // the last successful reply

  const rows = board.quote_requests || [];
  if (!rows.length) return null;
  const noCustomer = !board.customer_id && !String(board.customer_name || "").trim();

  const request = async (division) => {
    if (busy) return;
    setBusy(division); setError(null); setDone(null);
    try {
      const { data } = await api.post(`/moodboards/${board.id}/request-quotation`, { division });
      onBoard(data.board);
      setDone(data);
      toast.success(data.created ? `Draft quotation ${data.quote.quote_no} created` : `Opened existing draft ${data.quote.quote_no}`);
    } catch (e) {
      const d = e?.response?.data?.detail;
      setError({ division, message: errText(e, "Couldn't create the quotation."), retry: !e?.response || e.response.status >= 500 || isConflict(e) });
      if (isConflict(e) && d && typeof d === "object") onReload();      // the board moved on: show it as it is now
    } finally { setBusy(""); }
  };

  return (
    <section aria-labelledby="rq-title" className="rounded-lg border border-[var(--color-border)] bg-[var(--color-surface)] p-4 space-y-3" data-testid="request-quotation">
      <div>
        <h2 id="rq-title" className="text-sm font-semibold">Request quotation</h2>
        <p className="text-xs text-[var(--color-text-muted)]">
          Creates a draft in Quotes for the sales team to complete. Prices come from the quote engine; quantities start at 1.
          The board stays as it is, and later board changes do not alter the quote.
        </p>
      </div>
      {noCustomer && <p className="text-xs text-[var(--color-danger)]" role="alert">Link a customer above, or enter their name only, to request a quotation.</p>}
      <ul className="divide-y divide-[var(--color-border)]">
        {rows.map((r) => (
          <li key={r.division} className="py-3 flex flex-wrap items-center gap-x-4 gap-y-2" data-testid={`rq-${r.division}`}>
            <div className="min-w-[10rem]">
              <div className="text-sm font-medium">{r.division === "D&W" ? "Aluminium Doors & Windows" : r.division}</div>
              <div className="text-xs text-[var(--color-text-muted)]">{r.count} {r.count === 1 ? "product" : "products"}</div>
              {r.needs_estimator && <div className="text-[11px] text-[var(--color-text-muted)]">The estimator confirms sizes, series, glass and price</div>}
            </div>
            {r.quote ? (
              <div className="flex flex-wrap items-center gap-2 text-sm">
                <CheckCircle2 size={16} className="text-green-700" aria-hidden="true" />
                <span>Quotation <strong>{r.quote.quote_no}</strong> · {r.quote.status}</span>
                {r.quote.openable
                  ? <Link to={`/quotes/ws/${r.quote.id}`} className="inline-flex items-center gap-1 min-h-[40px] px-3 rounded border border-[var(--color-border)] text-sm font-medium"><FileText size={14} /> Open quote</Link>
                  : <span className="text-xs text-[var(--color-text-muted)]">Held by another team member</span>}
                {r.quote.board_changed && <span className="text-xs text-[var(--color-text-muted)]">The board changed after this quote was drafted. Edit the quote itself to update it.</span>}
              </div>
            ) : canCreate ? (
              <button type="button" disabled={Boolean(busy) || noCustomer} onClick={() => request(r.division)}
                      className="min-h-[40px] px-4 rounded bg-[var(--color-primary)] text-white text-sm font-semibold disabled:opacity-50">
                {busy === r.division ? "Creating draft…" : "Request quotation"}
              </button>
            ) : <span className="text-xs text-[var(--color-text-muted)]">You don't have permission to create quotations.</span>}
            {error?.division === r.division && (
              <div className="basis-full flex flex-wrap items-center gap-2 text-xs text-[var(--color-danger)]" role="alert">
                <AlertTriangle size={14} /> <span>{error.message}</span>
                {error.retry && <button type="button" onClick={() => request(r.division)} disabled={Boolean(busy)} className="underline">Try again</button>}
              </div>
            )}
          </li>
        ))}
      </ul>
      {done && (
        <div className="rounded border border-green-700/30 bg-green-50 p-3 text-sm" role="status" data-testid="rq-success">
          <div className="font-medium">{done.created ? "Draft created" : "Already drafted"}: quotation {done.quote.quote_no}</div>
          {(done.quote.reasons || []).length > 0 && (
            <ul className="mt-1 list-disc pl-5 text-xs text-[var(--color-text-muted)]">
              {done.quote.reasons.map((x, i) => <li key={i}>{x}</li>)}
            </ul>
          )}
          <Link to={`/quotes/ws/${done.quote.id}`} className="inline-block mt-2 underline font-medium">Open draft quote</Link>
        </div>
      )}
    </section>
  );
}
