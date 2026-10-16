import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import Alert from "@/components/ui/Alert";
import api, { formatApiError } from "@/lib/api";
import { todayIST } from "@/lib/format";

/** "1250.50" (exact, from the server) → "₹1,250.50" in Indian grouping, without going through a float. */
export function inrExact(text) {
  const m = /^(-?)(\d+)(?:\.(\d{1,2}))?$/.exec(String(text ?? "0").trim());
  if (!m) return "—";
  const [, sign, whole, frac = "00"] = m;
  const last3 = whole.slice(-3);
  const rest = whole.slice(0, -3).replace(/\B(?=(\d{2})+(?!\d))/g, ",");
  return `${sign}₹${rest ? `${rest},` : ""}${last3}.${frac.padEnd(2, "0")}`;
}

const input = "px-3 py-2 rounded-lg border border-[var(--color-border)] bg-[var(--color-surface)] text-sm";

/** Who owes what, by age, from issued invoices (CRM and Tally). Figures come from the server in exact paise as text. */
export default function ReceivablesAgeing() {
  const [basis, setBasis] = useState("due");
  const [asOf, setAsOf] = useState(todayIST());
  const [data, setData] = useState(null);
  const [error, setError] = useState("");
  useEffect(() => {
    setError("");
    api.get(`/finance/receivables?basis=${basis}&as_of=${asOf}`, { skipCache: true })
      .then((r) => setData(r.data)).catch((e) => setError(formatApiError(e.response?.data?.detail) || "Could not load receivables"));
  }, [basis, asOf]);
  const n = inrExact;
  return (
    <section aria-labelledby="ageing" className="bg-[var(--color-surface)] border border-[var(--color-border)] rounded-2xl p-4 sm:p-5 space-y-4">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <h2 id="ageing" className="font-heading font-semibold text-[var(--color-navy)]">Receivables ageing</h2>
          <p className="text-xs text-[var(--color-text-muted)]">{data?.definition}</p>
        </div>
        <div className="flex flex-wrap gap-2">
          <label className="text-sm">Age from
            <select className={`${input} block mt-1`} value={basis} onChange={(e) => setBasis(e.target.value)}>
              <option value="due">Due date</option><option value="invoice">Invoice date</option>
            </select>
          </label>
          <label className="text-sm">As of<input type="date" className={`${input} block mt-1`} value={asOf} onChange={(e) => setAsOf(e.target.value || todayIST())} /></label>
        </div>
      </div>
      {error && <Alert tone="danger">{error}</Alert>}
      {data && (
        <>
          <div className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-6 gap-2">
            {data.buckets.map((b) => (
              <div key={b.id} className="rounded-xl border border-[var(--color-border)] p-3" data-testid={`ageing-${b.id}`}>
                <div className="text-[11px] uppercase tracking-wide text-[var(--color-text-muted)]">{b.label}</div>
                <div className="font-mono font-semibold">{n(data.totals[b.id])}</div>
              </div>
            ))}
            <div className="rounded-xl border border-[var(--color-border)] p-3 bg-[var(--color-surface-muted)]">
              <div className="text-[11px] uppercase tracking-wide text-[var(--color-text-muted)]">Total ({data.currency})</div>
              <div className="font-mono font-bold">{n(data.totals.total)}</div>
            </div>
          </div>
          {data.customers.length > 0 && (
            <div className="relative overflow-x-auto -mx-4 sm:mx-0">
              <table className="min-w-full text-sm">
                <caption className="sr-only">Receivables by customer, as of {data.as_of}</caption>
                <thead><tr className="text-left text-xs uppercase tracking-wide text-[var(--color-text-muted)]">
                  <th className="px-4 py-2">Customer</th>
                  {data.buckets.map((b) => <th key={b.id} className="px-4 py-2 text-right">{b.label}</th>)}
                  <th className="px-4 py-2 text-right">Total</th>
                </tr></thead>
                <tbody>
                  {data.customers.slice(0, 200).map((c) => (
                    <tr key={c.customer_id || c.customer} className="border-t border-[var(--color-border)]">
                      <td className="px-4 py-2">{c.customer_id ? <Link to={`/customers/${c.customer_id}`} className="hover:underline">{c.customer}</Link> : c.customer}
                        <span className="text-xs text-[var(--color-text-muted)]"> · {c.invoices} inv.</span></td>
                      {data.buckets.map((b) => <td key={b.id} className="px-4 py-2 text-right font-mono">{Number(c[b.id]) ? n(c[b.id]) : "—"}</td>)}
                      <td className="px-4 py-2 text-right font-mono font-semibold">{n(c.total)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
          {data.invoices.some((i) => i.no_due_date) && <p className="text-xs text-[var(--color-text-muted)]">Invoices without a due date are aged from their invoice date.</p>}
        </>
      )}
    </section>
  );
}
