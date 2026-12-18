import { useEffect, useMemo, useState } from "react";
import { History, Search } from "lucide-react";
import Topbar from "@/components/Topbar";
import AccessTabs from "@/components/AccessTabs";
import api, { formatApiError } from "@/lib/api";
import { fmtDateTime } from "@/lib/format";

/**
 * Setup → Users & access → Access history (administrators): who changed whose access, and when. People added or
 * removed, account type, Role, team, permission sets and their end dates, Roles and permission sets themselves, backups
 * put back, and sign-in resets. Reads GET /admin/access/history (the access part of the change log; writes nothing).
 * Salesforce: Setup Audit Trail; Dynamics: auditing of security role changes. docs/ROLE_ACCESS.md "Access history"
 */
const KINDS = [
  { id: "", label: "Everything" },
  { id: "people", label: "People" },
  { id: "roles", label: "Roles & sets" },
  { id: "sign-in", label: "Sign-in" },
];

const WHAT = {
  user_created: "Added", user_deleted: "Removed", user_renamed: "Renamed", user_activated: "Switched on",
  user_deactivated: "Switched off", user_account_type: "Account type", user_role_assigned: "Role",
  user_team_assigned: "Team", user_permission_sets: "Permission sets", user_permission_set_until: "End date",
  role_changed: "Role or set saved", screens_moved_to_sets: "Screens moved to sets", access_backup_made: "Backup kept",
  access_backup_restored: "Backup put back", "password.reset_by_admin": "Temporary password",
  "password.set": "Password chosen", "login.google_linked": "Google linked", "login.pin_switchover": "PIN to password",
  "session.signed_out_by_admin": "Signed out by admin", "session.signed_out_everywhere": "Signed out everywhere",
};

export default function AccessHistory() {
  const [rows, setRows] = useState(null);
  const [kind, setKind] = useState("");
  const [q, setQ] = useState("");
  const [typed, setTyped] = useState("");
  const [error, setError] = useState("");

  useEffect(() => {
    const t = setTimeout(() => setQ(typed.trim()), 300);
    return () => clearTimeout(t);
  }, [typed]);

  useEffect(() => {
    let live = true;
    setRows(null);
    api.get("/admin/access/history", { params: { q, kind }, skipCache: true })
      .then((r) => { if (live) { setRows(r.data || []); setError(""); } })
      .catch((e) => { if (live) { setRows([]); setError(formatApiError(e.response?.data?.detail) || "Couldn't read the access history"); } });
    return () => { live = false; };
  }, [q, kind]);

  const guarded = useMemo(() => (rows || []).filter((r) => /landing prices and cash|-> admin|admin ->/i.test(r.detail || "")).length, [rows]);

  return (
    <>
      <Topbar title="Access history" subtitle="Who changed whose access, and when" />
      <div className="p-6 space-y-4" data-testid="access-history-page">
        <AccessTabs active="history" />
        <div className="flex flex-wrap items-center gap-3">
          <div className="inline-flex items-center gap-1 bg-[var(--surface-2)] rounded-lg p-0.5">
            {KINDS.map((k) => (
              <button key={k.id || "all"} type="button" onClick={() => setKind(k.id)} data-testid={`access-history-kind-${k.id || "all"}`}
                className={`px-3 py-1.5 text-sm rounded-md font-medium ${kind === k.id ? "bg-white shadow-sm text-[var(--ink)]" : "text-[var(--ink-2)]"}`}>
                {k.label}
              </button>
            ))}
          </div>
          <label className="relative flex-1 min-w-[200px] max-w-sm">
            <Search size={14} className="absolute left-3 top-1/2 -translate-y-1/2 text-[var(--ink-3)]" />
            <input value={typed} onChange={(e) => setTyped(e.target.value)} placeholder="Search a person, Role or set"
                   className="w-full pl-8 pr-3 py-2 rounded-lg border border-[var(--border)] bg-white text-sm" data-testid="access-history-search" />
          </label>
          {guarded > 0 && (
            <span className="text-xs text-[var(--ink-3)]" data-testid="access-history-guarded">
              {guarded} {guarded === 1 ? "change touches" : "changes touch"} landing prices and cash or the administrator account type
            </span>
          )}
        </div>
        <section className="bg-[var(--surface)] border border-blue-100/80 rounded-2xl">
          {error && <div className="px-4 py-3 text-sm text-amber-700">{error}</div>}
          {rows === null ? (
            <div className="px-4 py-8 text-center text-sm text-[var(--ink-3)]">Loading…</div>
          ) : rows.length === 0 ? (
            <div className="px-4 py-8 text-center text-sm text-[var(--ink-3)]">
              <History size={18} className="mx-auto mb-2 opacity-60" />Nothing to show{q ? ` for "${q}"` : ""}.
            </div>
          ) : (
            <div className="divide-y divide-[var(--border-light)]">
              {rows.map((r) => (
                <div key={r.id} className="px-4 py-2.5 text-sm flex flex-wrap items-baseline gap-x-3 gap-y-1" data-testid="access-history-row">
                  <span className="text-xs text-[var(--ink-3)] w-36 shrink-0">{fmtDateTime(r.created_at)}</span>
                  <span className="text-xs px-1.5 py-0.5 rounded bg-indigo-50 text-indigo-700 shrink-0">{WHAT[r.action] || r.action}</span>
                  <span className="flex-1 min-w-[200px]">{r.detail}</span>
                  <span className="text-xs text-[var(--ink-3)]">by {r.by_user || "the system"}</span>
                </div>
              ))}
            </div>
          )}
        </section>
        <p className="text-xs text-[var(--ink-3)]">The latest 500 changes. The full change log, with every other kind of change, is in Audit Trail.</p>
      </div>
    </>
  );
}
