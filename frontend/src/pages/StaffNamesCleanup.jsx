import { useEffect, useState } from "react";
import Topbar from "@/components/Topbar";
import api from "@/lib/api";
import { RefreshCw, Undo2, CheckCircle2 } from "lucide-react";

// Staff names cleanup (docs/STAFF_NAMES.md): a trial run of the owner's confirmed mapping, then apply, with undo.
const LABELS = { visitors: "Walk-ins", leads: "Leads", quotes: "Quotations", sales: "Sales orders" };

export function CleanupReport({ report }) {
  if (!report) return null;
  const colls = Object.entries(report.collections || {});
  return (
    <div className="space-y-4" data-testid="cleanup-report">
      <div className="grid grid-cols-2 md:grid-cols-6 gap-3">
        {colls.map(([c, v]) => (
          <div key={c} className="rounded-2xl border border-[var(--line)] p-4">
            <div className="text-[11px] uppercase tracking-widest font-semibold text-[var(--ink-2)]">{LABELS[c] || c}</div>
            <div className="text-2xl font-heading font-bold" data-testid={`count-${c}`}>{v.count}</div>
          </div>
        ))}
        <div className="rounded-2xl border border-[var(--line)] p-4">
          <div className="text-[11px] uppercase tracking-widest font-semibold text-[var(--ink-2)]">Commission payees</div>
          <div className="text-2xl font-heading font-bold">{report.payouts}</div>
        </div>
        <div className="rounded-2xl border border-[var(--line)] p-4">
          <div className="text-[11px] uppercase tracking-widest font-semibold text-[var(--ink-2)]">Total records</div>
          <div className="text-2xl font-heading font-bold" data-testid="count-total">{report.total}</div>
        </div>
      </div>
      {report.accounts?.length > 0 && (
        <p className="text-sm">
          {report.applied ? "Made" : "Will make"} {report.accounts.length} switched-off account(s), with no sign-in, so their
          records keep a name: {report.accounts.join(", ")}.
        </p>
      )}
      {colls.map(([c, v]) => v.changes?.length > 0 && (
        <details key={c} className="rounded-2xl border border-[var(--line)] p-4">
          <summary className="cursor-pointer font-medium">{LABELS[c] || c}: {v.count} {report.applied ? "changed" : "to change"}</summary>
          <table className="mt-3 text-sm w-full">
            <thead><tr className="text-left text-[var(--ink-2)]"><th>Typed as</th><th>Becomes</th><th className="text-right">Records</th></tr></thead>
            <tbody>
              {v.changes.map((ch) => (
                <tr key={ch.typed + ch.to}><td>{ch.typed}</td><td>{ch.to}</td><td className="text-right">{ch.count}</td></tr>
              ))}
            </tbody>
          </table>
        </details>
      ))}
      {report.unknown?.length > 0 && (
        <details className="rounded-2xl border border-[var(--line)] p-4">
          <summary className="cursor-pointer font-medium">Left as typed: {report.unknown.length} name(s) not in the mapping</summary>
          <ul className="mt-3 text-sm">
            {report.unknown.map((u) => <li key={u.where + u.typed}>{u.where}: {u.typed} ({u.count})</li>)}
          </ul>
        </details>
      )}
    </div>
  );
}

export default function StaffNamesCleanup() {
  const [trial, setTrial] = useState(null);
  const [done, setDone] = useState(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [undone, setUndone] = useState(null);

  const runTrial = () => {
    setBusy(true); setError("");
    api.get("/admin/staff-names/cleanup").then((r) => setTrial(r.data))
      .catch((e) => setError(e?.response?.data?.detail || "The trial run failed."))
      .finally(() => setBusy(false));
  };
  useEffect(runTrial, []);

  const apply = () => {
    if (!window.confirm(`Change ${trial?.total ?? 0} records now? Every change is backed up and can be undone.`)) return;
    setBusy(true); setError("");
    api.post("/admin/staff-names/cleanup").then((r) => { setDone(r.data); setUndone(null); })
      .catch((e) => setError(e?.response?.data?.detail || "The cleanup failed."))
      .finally(() => setBusy(false));
  };

  const undo = (runId) => {
    if (!window.confirm(`Put back everything run ${runId} changed?`)) return;
    setBusy(true); setError("");
    api.post("/admin/staff-names/cleanup/undo", { run_id: runId }).then((r) => { setUndone(r.data); setDone(null); runTrial(); })
      .catch((e) => setError(e?.response?.data?.detail || "The undo failed."))
      .finally(() => setBusy(false));
  };

  const runs = trial?.runs || [];
  return (
    <>
      <Topbar title="Staff names cleanup" subtitle="One staff account for every spelling of a person's name"
        actions={<button className="btn-ghost" onClick={runTrial} disabled={busy}>
          <RefreshCw size={14} className={busy ? "animate-spin" : ""} /> Trial run
        </button>} />
      <div className="p-4 sm:p-6 space-y-6" data-testid="staff-names-cleanup-page">
        {error && <div className="rounded-xl bg-red-50 dark:bg-red-950/30 p-4 text-sm text-red-700">{error}</div>}
        {done ? (
          <div className="space-y-4">
            <div className="flex items-center gap-2 text-emerald-700 font-medium" data-testid="cleanup-done">
              <CheckCircle2 size={18} /> Done. Run {done.run_id} changed {done.total} records.
            </div>
            <CleanupReport report={done} />
            <button className="btn-ghost" onClick={() => undo(done.run_id)} disabled={busy}><Undo2 size={14} /> Undo this run</button>
          </div>
        ) : (
          <>
            <p className="text-sm text-[var(--ink-2)]">
              Trial run: nothing has been changed yet. These counts use the spellings the owner confirmed.
            </p>
            <CleanupReport report={trial} />
            {trial && (
              <button className="btn-primary" onClick={apply} disabled={busy || !trial.total} data-testid="cleanup-apply">
                Apply to {trial.total} records
              </button>
            )}
          </>
        )}
        {undone && <p className="text-sm" data-testid="cleanup-undone">Put back {undone.records} records and removed {undone.accounts} switched-off account(s).</p>}
        {runs.length > 0 && !done && (
          <div className="rounded-2xl border border-[var(--line)] divide-y divide-[var(--line)]">
            {runs.map((r) => (
              <div key={r.run_id} className="flex items-center justify-between p-4 text-sm">
                <span>Run {r.run_id}: {r.records} backed-up changes, {String(r.at).slice(0, 16).replace("T", " ")}</span>
                <button className="btn-ghost" onClick={() => undo(r.run_id)} disabled={busy}><Undo2 size={14} /> Undo</button>
              </div>
            ))}
          </div>
        )}
      </div>
    </>
  );
}
