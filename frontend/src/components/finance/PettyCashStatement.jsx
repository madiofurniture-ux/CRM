import { useCallback, useEffect, useState } from "react";
import { Link } from "react-router-dom";
import api, { formatApiError } from "@/lib/api";
import { inrFull, todayIST } from "@/lib/format";

const HIDDEN = "••••••";
const money = (v) => (v == null ? HIDDEN : inrFull(v));
const monthStart = () => `${todayIST().slice(0, 8)}01`;
const field = "px-3 py-2 rounded-lg bg-[var(--surface)] border border-[var(--border)] text-sm";

/** Petty cash statement for a period, every wallet: opening, money in, money out, closing, waiting for approval, spend
 * by category, top-up needed to the imprest limit, spends without a receipt and entries not yet in Tally
 * (GET /cashbooks-statement). Amounts follow privacy mode like the rest of the wallet screen. */
export default function PettyCashStatement({ maskOther = true, onTopUp }) {
  const [start, setStart] = useState(monthStart());
  const [end, setEnd] = useState(todayIST());
  const [rep, setRep] = useState(null);
  const [error, setError] = useState("");

  const load = useCallback(async () => {
    setError("");
    try {
      const qs = new URLSearchParams({ start, end, mask_other: String(maskOther) });
      const { data } = await api.get(`/cashbooks-statement?${qs}`, { skipCache: true });
      setRep(data);
    } catch (e) { setError(formatApiError(e.response?.data?.detail) || "Could not load the statement"); }
  }, [start, end, maskOther]);
  useEffect(() => { load(); }, [load]);

  return (
    <section className="bg-[var(--surface)] border border-[var(--border)] rounded-2xl p-4 space-y-3" data-testid="petty-statement" aria-labelledby="petty-statement-h">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <h2 id="petty-statement-h" className="font-heading font-semibold">Petty cash statement</h2>
          <p className="text-xs text-[var(--ink-3)]">Each entry counts on its own date (the spend date, else the day it was approved).</p>
        </div>
        <div className="flex flex-wrap gap-2 items-end">
          <label className="text-xs text-[var(--ink-3)]">From<input type="date" className={`${field} block mt-1`} value={start} max={end} onChange={(e) => setStart(e.target.value)} /></label>
          <label className="text-xs text-[var(--ink-3)]">To<input type="date" className={`${field} block mt-1`} value={end} min={start} onChange={(e) => setEnd(e.target.value)} /></label>
        </div>
      </div>
      {error && <div className="text-sm text-[var(--danger)]" role="alert">{error}</div>}
      {!rep ? <p className="text-sm text-[var(--ink-3)]" role="status">Loading…</p> : (
        <div className="overflow-x-auto -mx-4 sm:mx-0">
          <table className="w-full text-sm min-w-[720px]">
            <thead className="bg-[var(--surface-2)]">
              <tr className="text-[11px] uppercase tracking-wider text-[var(--ink-3)]">
                <th className="text-left font-semibold px-3 py-2">Wallet</th>
                <th className="text-right font-semibold px-3 py-2">Opening</th>
                <th className="text-right font-semibold px-3 py-2">In</th>
                <th className="text-right font-semibold px-3 py-2">Out</th>
                <th className="text-right font-semibold px-3 py-2">Closing</th>
                <th className="text-right font-semibold px-3 py-2">Awaiting approval</th>
                <th className="text-left font-semibold px-3 py-2">Top spend</th>
                <th className="text-left font-semibold px-3 py-2">Checks</th>
              </tr>
            </thead>
            <tbody>
              {rep.wallets.map((w) => (
                <tr key={w.id} className="border-t border-[var(--border-light)]" data-testid={`statement-${w.id}`}>
                  <td className="px-3 py-2 font-medium whitespace-nowrap">{w.book_name}{w.follows_tally && <span className="ml-1 text-[10px] text-[var(--ink-3)]">(Tally)</span>}</td>
                  <td className="px-3 py-2 text-right font-mono">{money(w.opening)}</td>
                  <td className="px-3 py-2 text-right font-mono text-[var(--moss)]">{money(w.money_in)}</td>
                  <td className="px-3 py-2 text-right font-mono text-[var(--danger)]">{money(w.money_out)}</td>
                  <td className="px-3 py-2 text-right font-mono font-semibold">{money(w.closing)}</td>
                  <td className="px-3 py-2 text-right">{w.pending_count ? `${money(w.pending)} (${w.pending_count})` : "—"}</td>
                  <td className="px-3 py-2 text-xs text-[var(--ink-2)]">
                    {w.by_category.slice(0, 3).map((c) => `${c.category} ${money(c.amount)}`).join(" · ") || "—"}
                  </td>
                  <td className="px-3 py-2 text-xs space-x-1 whitespace-nowrap">
                    {w.missing_receipts > 0 && <span className="px-1.5 py-0.5 rounded bg-amber-100 text-amber-800" title={`Spends of ₹${rep.receipt_required_above ?? 500} or more without a receipt photo`}>{w.missing_receipts} without receipt</span>}
                    {w.in_tally && (w.not_in_tally > 0
                      ? <Link to="/finance/tally" className="px-1.5 py-0.5 rounded bg-blue-50 text-blue-700 underline">{w.not_in_tally} not in Tally</Link>
                      : <span className="px-1.5 py-0.5 rounded bg-emerald-50 text-emerald-700">In Tally</span>)}
                    {w.top_up_needed > 0 && onTopUp && !w.follows_tally && (
                      <button type="button" onClick={() => onTopUp(w.id, w.top_up_needed)} className="px-1.5 py-0.5 rounded border border-[var(--border)] hover:bg-[var(--surface-hover)]">
                        Top up {money(w.top_up_needed)}
                      </button>
                    )}
                  </td>
                </tr>
              ))}
              {rep.wallets.length === 0 && <tr><td colSpan={8} className="py-6 text-center text-[var(--ink-3)]">No wallets yet.</td></tr>}
            </tbody>
            {rep.wallets.length > 1 && (
              <tfoot>
                <tr className="border-t-2 border-[var(--border)] font-semibold">
                  <td className="px-3 py-2">All wallets</td>
                  <td className="px-3 py-2 text-right font-mono">{money(rep.totals.opening)}</td>
                  <td className="px-3 py-2 text-right font-mono">{money(rep.totals.money_in)}</td>
                  <td className="px-3 py-2 text-right font-mono">{money(rep.totals.money_out)}</td>
                  <td className="px-3 py-2 text-right font-mono">{money(rep.totals.closing)}</td>
                  <td className="px-3 py-2 text-right">{rep.totals.pending_count ? money(rep.totals.pending) : "—"}</td>
                  <td className="px-3 py-2 text-xs" colSpan={2}>
                    {rep.by_category.slice(0, 4).map((c) => `${c.category} ${money(c.amount)}`).join(" · ")}
                  </td>
                </tr>
              </tfoot>
            )}
          </table>
        </div>
      )}
    </section>
  );
}
