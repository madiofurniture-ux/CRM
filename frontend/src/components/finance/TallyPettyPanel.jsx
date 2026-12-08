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
const GST_FIELDS = [
  ["input_cgst_ledger", "Input CGST ledger", "blank = the main mapping's"],
  ["input_sgst_ledger", "Input SGST ledger", "blank = the main mapping's"],
  ["input_igst_ledger", "Input IGST ledger", "blank = the main mapping's"],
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
  const [deleted, setDeleted] = useState([]);

  const load = useCallback(async () => {
    try {
      const { data: d } = await api.get("/finance/tally/petty-mapping", { skipCache: true });
      setData(d);
      setMapping(d.mapping || { wallet_ledgers: {}, expense_ledgers: {} });
    } catch (e) { setError(formatApiError(e.response?.data?.detail) || "Could not load the petty cash settings"); }
    api.get("/finance/tally/petty/deleted", { skipCache: true }).then(({ data: d }) => setDeleted(d.items || [])).catch(() => setDeleted([]));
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
  const markDone = (row) => run(`done-${row.id}`, async () => {
    await api.post(`/finance/tally/petty/deleted/${row.id}/done`, {});
    setDeleted((d) => d.filter((x) => x.id !== row.id));
    toast.success("Marked as removed in Tally");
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

        <h3 className="text-sm font-semibold mt-4">Project cost centres</h3>
        <label className="flex items-center gap-2 text-sm mt-1">
          <input type="checkbox" checked={mapping.project_cost_centres !== false} disabled={!canApprove}
            onChange={(e) => set("project_cost_centres", e.target.checked)} data-testid="petty-cost-centres" />
          Book each spend tied to a project to that project's cost centre (made in Tally the first time, e.g. "PRJ-0012 Anita Rao")
        </label>
        <p className="text-xs text-[var(--color-text-muted)]">In Tally, the expense ledgers need "Cost centres are applicable" set to Yes.</p>
        <label className="text-sm block mt-2 max-w-sm">Cost category
          <input className={`${input} mt-1`} value={mapping.cost_category || ""} placeholder="Primary Cost Category"
            onChange={(e) => set("cost_category", e.target.value)} disabled={!canApprove} />
        </label>

        <h3 className="text-sm font-semibold mt-4">GST on bills with a GSTIN</h3>
        <p className="text-xs text-[var(--color-text-muted)]">A spend logged with the seller's GSTIN and a GST amount posts the GST to these input ledgers; the rest is expense.</p>
        <div className="grid grid-cols-1 sm:grid-cols-3 gap-3 mt-2">
          {GST_FIELDS.map(([k, label, ph]) => (
            <label key={k} className="text-sm">{label}
              <input className={`${input} mt-1`} value={mapping[k] || ""} placeholder={ph} onChange={(e) => set(k, e.target.value)} disabled={!canApprove} />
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

      <div className="border border-[var(--color-border)] rounded-xl p-3" data-testid="petty-deleted">
        <h3 className="text-sm font-semibold">Deleted in the CRM, still in Tally {deleted.length ? `(${deleted.length})` : ""}</h3>
        <p className="text-xs text-[var(--color-text-muted)]">These spends or top-ups were deleted here after they reached Tally. Remove or cancel each voucher in Tally, then mark it done. Tally is never changed for you.</p>
        {deleted.length === 0 ? <p className="text-sm text-[var(--color-text-muted)] mt-2">Nothing waiting.</p> : (
          <ul className="divide-y divide-[var(--color-border)] mt-2">
            {deleted.map((d) => (
              <li key={d.id} className="py-2 flex flex-wrap items-center justify-between gap-2 text-sm" data-testid={`petty-deleted-${d.id}`}>
                <span className="min-w-0">
                  <span className="font-medium">{d.kind === "petty-topup" ? "Top-up" : "Payment"} · {d.ref}</span>
                  <span className="block text-xs text-[var(--color-text-muted)]">
                    {[d.deleted_category, d.deleted_remark, d.deleted_by && `deleted by ${d.deleted_by}`, d.deleted_at && d.deleted_at.slice(0, 10)].filter(Boolean).join(" · ")}
                  </span>
                </span>
                {canApprove && <Button size="sm" variant="secondary" onClick={() => markDone(d)} loading={busy === `done-${d.id}`}>Removed in Tally</Button>}
              </li>
            ))}
          </ul>
        )}
      </div>
    </section>
  );
}
