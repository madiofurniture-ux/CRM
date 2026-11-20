import { useCallback, useEffect, useState } from "react";
import { toast } from "sonner";
import Button from "@/components/ui/Button";
import Alert from "@/components/ui/Alert";
import { useAuth } from "@/context/AuthContext";
import api, { formatApiError } from "@/lib/api";
import { todayIST } from "@/lib/format";

const input = "w-full px-3 py-2 rounded-lg border border-[var(--color-border)] bg-[var(--color-surface)] text-sm";
const monthStart = () => `${todayIST().slice(0, 8)}01`;
const FIELDS = [
  ["default_expense_ledger", "Expenses go to (default) *", "e.g. Petty Expenses"],
  ["topup_source_ledger", "Top-ups come from", "e.g. HDFC Bank"],
  ["payment_voucher_type", "Payment voucher type", "Payment"],
  ["contra_voucher_type", "Contra voucher type", "Contra"],
  ["cash_group", "Group for new wallet ledgers", "Cash-in-Hand"],
];

/** Petty cash → Tally: which wallets go to Tally as which Cash-in-Hand ledger, which expense ledger each category posts
 * to, and queuing approved spends (Payment vouchers) and top-ups (Contra) for the office connector. Wallets that follow
 * a Tally ledger already are written by Tally and are not listed for sending. */
export default function TallyPettyPanel() {
  const { canDo } = useAuth();
  const canApprove = Boolean(canDo?.("cashbook", "approve"));
  const [data, setData] = useState(null);
  const [mapping, setMapping] = useState(null);
  const [from, setFrom] = useState(monthStart());
  const [busy, setBusy] = useState("");
  const [result, setResult] = useState(null);
  const [error, setError] = useState("");

  const load = useCallback(async () => {
    try {
      const { data: d } = await api.get("/finance/tally/petty-mapping", { skipCache: true });
      setData(d);
      setMapping(d.mapping || { wallet_ledgers: {}, expense_ledgers: {} });
    } catch (e) { setError(formatApiError(e.response?.data?.detail) || "Could not load the petty cash settings"); }
  }, []);
  useEffect(() => { load(); }, [load]);

  const set = (k, v) => setMapping((m) => ({ ...m, [k]: v }));
  const setNested = (k, key, v) => setMapping((m) => ({ ...m, [k]: { ...(m[k] || {}), [key]: v } }));
  const run = async (name, fn) => {
    if (busy) return;
    setBusy(name); setError("");
    try { await fn(); } catch (e) { setError(formatApiError(e.response?.data?.detail) || "Failed"); } finally { setBusy(""); }
  };
  const save = () => run("map", async () => {
    const { data: d } = await api.put("/finance/tally/petty-mapping", { mapping });
    setMapping(d.mapping); toast.success("Petty cash ledgers saved");
  });
  const queue = () => run("queue", async () => {
    const { data: d } = await api.post("/finance/tally/petty/queue", { from });
    setResult(d);
  });

  if (!mapping) return error ? <Alert tone="danger">{error}</Alert> : <p className="text-sm" role="status">Loading petty cash settings…</p>;
  const sendable = data.wallets.filter((w) => !w.follows_tally && w.status !== "ARCHIVED");
  const tallyNames = (data.tally_cash_ledgers || []).map((l) => l.name);
  const mappedCount = Object.values(mapping.wallet_ledgers || {}).filter(Boolean).length;
  return (
    <section aria-labelledby="tally-petty" className="bg-[var(--color-surface)] border border-[var(--color-border)] rounded-2xl p-4 sm:p-5 space-y-5" data-testid="tally-petty-panel">
      <div>
        <h2 id="tally-petty" className="font-heading font-semibold text-[var(--color-navy)]">Send petty cash to Tally</h2>
        <p className="text-sm text-[var(--color-text-muted)] mt-1">
          Approved spends from a wallet go as <b>Payment</b> vouchers (expense ledger debit, the wallet's ledger credit) and top-ups as{" "}
          <b>Contra</b> (the wallet's ledger debit, the bank they came from credit). Payments to vendors, customer refunds and
          transfers are not sent: record those in Tally against the bill or the customer. Ledger names must match Tally exactly.
        </p>
      </div>
      {error && <Alert tone="danger">{error}</Alert>}

      <details className="border border-[var(--color-border)] rounded-xl p-3" open={!mappedCount}>
        <summary className="font-semibold text-sm cursor-pointer">Ledger mapping {mappedCount ? `· ${mappedCount} wallet(s) go to Tally` : ""}</summary>
        <datalist id="tally-cash-ledgers">{tallyNames.map((n) => <option key={n} value={n} />)}</datalist>
        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-3 mt-3">
          {FIELDS.map(([k, label, ph]) => (
            <label key={k} className="text-sm">{label}
              <input className={`${input} mt-1`} value={mapping[k] || ""} placeholder={ph} list={k === "topup_source_ledger" ? "tally-cash-ledgers" : undefined}
                onChange={(e) => set(k, e.target.value)} disabled={!canApprove} />
            </label>
          ))}
        </div>

        <h3 className="text-sm font-semibold mt-4">Wallets and their Tally ledger</h3>
        <p className="text-xs text-[var(--color-text-muted)]">Leave blank to keep a wallet in the CRM only. A ledger Tally doesn't have yet is created under the group above.</p>
        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-3 mt-2">
          {sendable.map((w) => (
            <label key={w.id} className="text-sm">{w.book_name}
              <input className={`${input} mt-1`} value={(mapping.wallet_ledgers || {})[w.id] || ""} placeholder="e.g. Petty Cash - Site"
                list="tally-cash-ledgers" onChange={(e) => setNested("wallet_ledgers", w.id, e.target.value)} disabled={!canApprove}
                data-testid={`petty-wallet-${w.id}`} />
            </label>
          ))}
          {sendable.length === 0 && <p className="text-sm text-[var(--color-text-muted)]">No CRM-only wallets.</p>}
        </div>
        {data.wallets.some((w) => w.follows_tally) && (
          <p className="text-xs text-[var(--color-text-muted)] mt-2">
            Following Tally already (not sent back): {data.wallets.filter((w) => w.follows_tally).map((w) => w.book_name).join(", ")}.
          </p>
        )}

        <h3 className="text-sm font-semibold mt-4">Expense ledger by category (optional)</h3>
        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-3 mt-2">
          {data.categories.map((c) => (
            <label key={c} className="text-sm">{c}
              <input className={`${input} mt-1`} value={(mapping.expense_ledgers || {})[c] || ""} placeholder={mapping.default_expense_ledger || "default ledger"}
                onChange={(e) => setNested("expense_ledgers", c, e.target.value)} disabled={!canApprove} />
            </label>
          ))}
        </div>
        {canApprove && <Button className="mt-3" onClick={save} loading={busy === "map"}>Save petty cash ledgers</Button>}
      </details>

      {canApprove && (
        <div className="flex flex-wrap items-end gap-3">
          <label className="text-sm">From date<input type="date" className={`${input} mt-1`} value={from} onChange={(e) => setFrom(e.target.value)} /></label>
          <Button onClick={queue} loading={busy === "queue"} disabled={!mappedCount}>Queue petty cash</Button>
        </div>
      )}
      {result && (
        <Alert tone={result.counts.error ? "warning" : "success"} onDismiss={() => setResult(null)}
          title={`Petty cash: ${Object.entries(result.counts).map(([k, v]) => `${v} ${k}`).join(", ") || "nothing found"}`}>
          {result.results.filter((r) => ["error", "skipped"].includes(r.status)).slice(0, 8).map((r) => (
            <div key={r.id}>{r.ref}: {r.message}</div>
          ))}
        </Alert>
      )}
      <p className="text-xs text-[var(--color-text-muted)]">Queued vouchers appear in the outbox above with what Tally answered.</p>
    </section>
  );
}
