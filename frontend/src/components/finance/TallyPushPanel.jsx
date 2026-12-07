import { useCallback, useEffect, useState } from "react";
import { toast } from "sonner";
import Button from "@/components/ui/Button";
import Alert from "@/components/ui/Alert";
import { useAuth } from "@/context/AuthContext";
import api, { formatApiError } from "@/lib/api";
import { fmtDate, todayIST } from "@/lib/format";

const FIELDS = [
  ["sales_ledger", "Sales ledger (default)", true], ["cgst_ledger", "Output CGST ledger", true],
  ["sgst_ledger", "Output SGST ledger", true], ["igst_ledger", "Output IGST ledger", true],
  ["round_off_ledger", "Round-off ledger", true], ["default_receipt_ledger", "Receipts: bank/cash ledger (default)", true],
  ["sales_voucher_type", "Sales voucher type", false], ["receipt_voucher_type", "Receipt voucher type", false], ["credit_note_voucher_type", "Credit note voucher type", false],
  ["debtor_group", "Customer ledger group", false],
];
const RATES = ["5", "12", "18", "28"];
const STATUS_TONE = { pending: "text-amber-700 bg-amber-50", sent: "text-emerald-700 bg-emerald-50", failed: "text-red-700 bg-red-50" };
const input = "w-full px-3 py-2 rounded-lg border border-[var(--color-border)] bg-[var(--color-surface)] text-sm";
const monthStart = () => `${todayIST().slice(0, 8)}01`;

/** CRM → Tally: the ledger names to post to, queuing invoices and receipts, and what Tally answered for each. The office
 * connector collects queued items on its next run (every 15 minutes) when its push_to_tally setting is on. */
export default function TallyPushPanel() {
  const { canDo } = useAuth();
  const canApprove = Boolean(canDo?.("cashbook", "approve"));
  const [mapping, setMapping] = useState(null);
  const [modes, setModes] = useState([]);
  const [outbox, setOutbox] = useState({ items: [], counts: {} });
  const [from, setFrom] = useState(monthStart());
  const [busy, setBusy] = useState("");
  const [result, setResult] = useState(null);
  const [error, setError] = useState("");

  const load = useCallback(async () => {
    try {
      const [m, o] = await Promise.all([api.get("/finance/tally/mapping", { skipCache: true }), api.get("/finance/tally/outbox", { skipCache: true })]);
      setMapping(m.data.mapping || { sales_ledgers_by_rate: {}, receipt_ledgers: {} });
      setModes(m.data.receipt_modes || []);
      setOutbox(o.data);
    } catch (e) { setError(formatApiError(e.response?.data?.detail) || "Could not load the Tally settings"); }
  }, []);
  useEffect(() => { load(); }, [load]);

  const set = (k, v) => setMapping((m) => ({ ...m, [k]: v }));
  const setNested = (k, key, v) => setMapping((m) => ({ ...m, [k]: { ...(m[k] || {}), [key]: v } }));
  const run = async (name, fn) => {
    if (busy) return;
    setBusy(name); setError("");
    try { await fn(); } catch (e) { setError(formatApiError(e.response?.data?.detail) || "Failed"); } finally { setBusy(""); }
  };
  const saveMapping = () => run("map", async () => {
    const { data } = await api.put("/finance/tally/mapping", { mapping });
    setMapping(data.mapping); toast.success("Ledger mapping saved");
  });
  const queue = (kind) => run(kind, async () => {
    const { data } = await api.post("/finance/tally/outbox/queue", { kind, from });
    setResult({ kind, ...data }); await load();
  });
  const retry = (id) => run(id, async () => { await api.post(`/finance/tally/outbox/${id}/retry`); toast.success("Will be sent again on the next run"); await load(); });

  if (!mapping) return error ? <Alert tone="danger">{error}</Alert> : <p className="text-sm" role="status">Loading Tally settings…</p>;
  return (
    <section aria-labelledby="tally-push" className="bg-[var(--color-surface)] border border-[var(--color-border)] rounded-2xl p-4 sm:p-5 space-y-5">
      <div>
        <h2 id="tally-push" className="font-heading font-semibold text-[var(--color-navy)]">Send invoices, credit notes and receipts to Tally</h2>
        <p className="text-sm text-[var(--color-text-muted)] mt-1">
          The office Tally Connector posts what you queue here on its next run (needs <code>push_to_tally = yes</code> in its settings).
          Livekeeping reads Tally, so these also appear there. Ledger names must match your Tally company exactly.
        </p>
      </div>
      {error && <Alert tone="danger">{error}</Alert>}

      <details className="border border-[var(--color-border)] rounded-xl p-3" open={!outbox.items.length}>
        <summary className="font-semibold text-sm cursor-pointer">Ledger mapping</summary>
        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-3 mt-3">
          {FIELDS.map(([k, label, req]) => (
            <label key={k} className="text-sm">{label}{req && <span aria-hidden="true"> *</span>}
              <input className={`${input} mt-1`} value={mapping[k] || ""} onChange={(e) => set(k, e.target.value)} disabled={!canApprove} required={req} />
            </label>
          ))}
          {RATES.map((r) => (
            <label key={r} className="text-sm">Sales ledger for GST {r}% (optional)
              <input className={`${input} mt-1`} value={(mapping.sales_ledgers_by_rate || {})[r] || ""} onChange={(e) => setNested("sales_ledgers_by_rate", r, e.target.value)} disabled={!canApprove} />
            </label>
          ))}
          {modes.map((m) => (
            <label key={m} className="text-sm">Receipts by {m} go to (optional)
              <input className={`${input} mt-1`} value={(mapping.receipt_ledgers || {})[m] || ""} onChange={(e) => setNested("receipt_ledgers", m, e.target.value)} disabled={!canApprove} />
            </label>
          ))}
        </div>
        {canApprove && <Button className="mt-3" onClick={saveMapping} loading={busy === "map"}>Save mapping</Button>}
      </details>

      {canApprove && (
        <div className="flex flex-wrap items-end gap-3">
          <label className="text-sm">From date<input type="date" className={`${input} mt-1`} value={from} onChange={(e) => setFrom(e.target.value)} /></label>
          <Button onClick={() => queue("invoice")} loading={busy === "invoice"}>Queue issued invoices</Button>
          <Button variant="secondary" onClick={() => queue("receipt")} loading={busy === "receipt"}>Queue receipts</Button>
          <Button variant="secondary" onClick={() => queue("credit_note")} loading={busy === "credit_note"} data-testid="tally-queue-credit-notes">Queue credit notes</Button>
        </div>
      )}
      {result && (
        <Alert tone={result.counts.error ? "warning" : "success"} onDismiss={() => setResult(null)} title={`${({ invoice: "Invoices", receipt: "Receipts", credit_note: "Credit notes" })[result.kind] || "Items"}: ${Object.entries(result.counts).map(([k, v]) => `${v} ${k}`).join(", ") || "nothing found"}`}>
          {result.results.filter((r) => ["error", "manual", "skipped"].includes(r.status)).slice(0, 8).map((r) => (
            <div key={r.id}>{r.ref}: {r.message}</div>
          ))}
        </Alert>
      )}

      <div>
        <div className="flex flex-wrap gap-2 text-xs mb-2" aria-label="Outbox status">
          {["pending", "sent", "failed"].map((s) => <span key={s} className={`px-2 py-1 rounded-full font-semibold ${STATUS_TONE[s]}`}>{s}: {outbox.counts[s] || 0}</span>)}
        </div>
        {outbox.items.length === 0 ? <p className="text-sm text-[var(--color-text-muted)]">Nothing queued yet.</p> : (
          <div className="relative overflow-x-auto -mx-4 sm:mx-0">
            <table className="min-w-full text-sm">
              <thead><tr className="text-left text-xs uppercase tracking-wide text-[var(--color-text-muted)]">
                <th className="px-4 py-2">Record</th><th className="px-4 py-2">Kind</th><th className="px-4 py-2">Status</th><th className="px-4 py-2">Queued</th><th className="px-4 py-2">Tally said</th><th className="px-4 py-2"><span className="sr-only">Action</span></th>
              </tr></thead>
              <tbody>
                {outbox.items.slice(0, 100).map((i) => (
                  <tr key={i.id} className="border-t border-[var(--color-border)]">
                    <td className="px-4 py-2 font-mono text-xs">{i.ref}</td>
                    <td className="px-4 py-2 capitalize">{i.kind}</td>
                    <td className="px-4 py-2"><span className={`px-2 py-0.5 rounded-full text-xs font-semibold ${STATUS_TONE[i.status] || ""}`}>{i.status}</span></td>
                    <td className="px-4 py-2 whitespace-nowrap">{fmtDate((i.queued_at || "").slice(0, 10))}</td>
                    <td className="px-4 py-2 max-w-xs truncate" title={i.message}>{i.message || "—"}</td>
                    <td className="px-4 py-2">{i.status === "failed" && canApprove && <Button size="sm" variant="secondary" onClick={() => retry(i.id)} loading={busy === i.id}>Retry</Button>}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>
    </section>
  );
}
