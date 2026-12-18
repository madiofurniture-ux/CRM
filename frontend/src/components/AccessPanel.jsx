import { useEffect, useMemo, useState } from "react";
import { AlertTriangle, CalendarClock, CheckCircle2, Download, History, Loader2, ShieldCheck } from "lucide-react";
import { toast } from "sonner";
import api, { formatApiError } from "@/lib/api";
import { MODULE_LABELS, SPECIAL_LABELS, SCOPE_LABELS, todayIndia } from "@/lib/access";
import ScreensMove from "@/components/ScreensMove";
import WhoCanOpen from "@/components/WhoCanOpen";
import GuardedAccess from "@/components/GuardedAccess";

/**
 * Roles & Permissions → People and access (administrators). Who holds the selected Role, give it to more people,
 * what each person can actually do and why not (GET /admin/access/review), and the backup / restore of Roles and
 * each person's Role, team and pages (no passwords). docs/ROLE_ACCESS.md "People and access"
 */
export default function AccessPanel({ roleId, roleName, isSet = false, version = 0, onChanged }) {
  const [data, setData] = useState(null);
  const [backups, setBackups] = useState([]);
  const [adding, setAdding] = useState([]);
  const [until, setUntil] = useState("");            // a permission set given until this day (optional)
  const [busy, setBusy] = useState(false);
  const [onlyProblems, setOnlyProblems] = useState(false);
  const [moves, setMoves] = useState(0);              // bumps after a screen-tick move, so "Who can open" re-reads people

  const load = async () => {
    try {
      const [r, b] = await Promise.all([api.get("/admin/access/review", { skipCache: true }),
                                        api.get("/admin/access/backups", { skipCache: true })]);
      setData(r.data);
      setBackups(b.data || []);
    } catch (e) { toast.error(formatApiError(e.response?.data?.detail) || "Couldn't read people's access"); }
  };
  useEffect(() => { load(); }, [version]); // eslint-disable-line react-hooks/exhaustive-deps -- on open and after a Role is saved

  // A Role: one per person. A permission set: added to people on top of their Role, several each.
  const holds = (p) => (isSet ? (p.permission_sets || []).some((x) => x.id === roleId) : p.role_id === roleId);
  const holders = useMemo(() => (data ? data.people.filter(holds) : []), [data, roleId, isSet]); // eslint-disable-line react-hooks/exhaustive-deps
  const others = useMemo(() => (data ? data.people.filter((p) => !holds(p) && !p.admin && p.active)
    .sort((a, b) => a.name.localeCompare(b.name)) : []), [data, roleId, isSet]); // eslint-disable-line react-hooks/exhaustive-deps
  // Access that ends by itself within two weeks, and sets whose last day has passed but are still on the person.
  const ending = useMemo(() => {
    if (!data) return [];
    const today = todayIndia();
    const soon = new Date(Date.parse(`${today}T00:00:00Z`) + 14 * 86400000).toISOString().slice(0, 10);
    return data.people.flatMap((p) => (p.permission_sets || []).filter((x) => x.until && (x.ended || x.until <= soon))
      .map((x) => ({ person: p, set: x }))).sort((a, b) => a.set.until.localeCompare(b.set.until));
  }, [data]);
  const shown = useMemo(() => (data ? data.people.filter((p) => !onlyProblems || p.problems.length) : []), [data, onlyProblems]);

  const run = async (fn, okText) => {
    if (busy) return;
    setBusy(true);
    try { await fn(); if (okText) toast.success(okText); await load(); onChanged?.(); }
    catch (e) { toast.error(formatApiError(e.response?.data?.detail) || "That didn't save"); }
    finally { setBusy(false); }
  };
  const what = isSet ? "permission set" : "Role";
  const give = () => adding.length && run(async () => {
    if (isSet) await api.post("/admin/access/permission-sets/assign", { user_ids: adding, set_id: roleId, ...(until ? { until } : {}) });
    else await api.post("/admin/access/assign", { user_ids: adding, role_id: roleId });
    setAdding([]);
    setUntil("");
  }, `${adding.length} ${adding.length === 1 ? "person now has" : "people now have"} the ${what} ${roleName}${isSet && until ? ` until ${until}` : ""}`);
  const takeAway = (p) => run(() => api.post("/admin/access/permission-sets/assign", { user_ids: [p.id], set_id: roleId, remove: true }),
    `${roleName} taken from ${p.name}`);
  const backup = () => run(() => api.post("/admin/access/backups", { reason: "Made by hand" }), "Backup kept");
  const restore = (b) => {
    if (!window.confirm(`Put the Roles and everyone's Role, team and pages back as they were on ${fmt(b.created_at)}?\n\nToday's set-up is kept as a backup first, so you can come back to it. No account is added or removed and no password changes.`)) return;
    run(() => api.post(`/admin/access/backups/${b.id}/restore`), "Roles and people's access put back");
  };
  const download = async (b) => {
    try {
      const { data: blob } = await api.get(`/admin/access/backups/${b.id}/file`, { skipCache: true, responseType: "blob" });
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = `roles-and-accounts-${String(b.created_at || "").slice(0, 10)}.json`;
      a.click();
      setTimeout(() => URL.revokeObjectURL(url), 2000);
    } catch (e) { toast.error("Couldn't download the backup"); }
  };

  if (!data) return <div className="p-6 flex justify-center"><Loader2 className="animate-spin" /></div>;
  return (
    <div className="space-y-6" data-testid="access-panel">
      {roleId && (
        <section className="bg-[var(--surface)] border border-blue-100/80 rounded-2xl p-5" data-testid="role-people">
          <h3 className="font-heading font-semibold">People with the {what} {roleName}</h3>
          <p className="text-xs text-[var(--ink-3)] mt-0.5">
            {isSet ? "A permission set adds to each person's Role and never takes anything away. A person can hold several."
              : "A person has one Role. Giving this one replaces the Role they have now."}
          </p>
          <div className="flex flex-wrap gap-2 mt-3">
            {holders.map((p) => (
              <span key={p.id} className="inline-flex items-center gap-1 px-2.5 py-1 rounded-full bg-[var(--brand-soft)] text-[var(--brand)] text-sm" data-testid={`role-holder-${p.username}`}>
                {p.name}{!p.active && " (off)"}
                {isSet && (() => {
                  const mine = (p.permission_sets || []).find((x) => x.id === roleId);
                  return mine?.until ? <span className="text-xs opacity-80">{mine.ended ? "· ended" : `· until ${mine.until}`}</span> : null;
                })()}
                {isSet && (
                  <button type="button" className="ml-1 text-xs opacity-70 hover:opacity-100" disabled={busy} onClick={() => takeAway(p)}
                          title={`Take ${roleName} from ${p.name}`} data-testid={`set-remove-${p.username}`}>×</button>
                )}
              </span>
            ))}
            {holders.length === 0 && <span className="text-sm text-[var(--ink-3)]">Nobody has this {what} yet.</span>}
          </div>
          <div className="mt-4">
            <div className="text-[11px] font-semibold uppercase tracking-wider text-[var(--ink-3)] mb-1">Give this {what} to</div>
            <div className="max-h-44 overflow-auto border border-[var(--border)] rounded-lg divide-y divide-[var(--border-light)]">
              {others.map((p) => (
                <label key={p.id} className="flex items-center gap-2 px-3 py-1.5 text-sm cursor-pointer hover:bg-[var(--surface-hover)]">
                  <input type="checkbox" className="accent-[var(--brand)]" checked={adding.includes(p.id)} data-testid={`role-give-${p.username}`}
                    onChange={(e) => setAdding((a) => (e.target.checked ? [...a, p.id] : a.filter((x) => x !== p.id)))} />
                  <span className="flex-1">{p.name} <span className="text-xs text-[var(--ink-3)]">@{p.username}</span></span>
                  <span className="text-xs text-[var(--ink-3)]">{p.role_name ? `Role: ${p.role_name}` : "no Role"}</span>
                </label>
              ))}
              {others.length === 0 && <div className="px-3 py-3 text-sm text-[var(--ink-3)]">Everyone else is an administrator or already has it.</div>}
            </div>
            <div className="flex flex-wrap items-center gap-3 mt-3">
              {isSet && (
                <label className="inline-flex items-center gap-2 text-sm text-[var(--ink-2)]">
                  Until (optional)
                  <input type="date" value={until} min={todayIndia()} onChange={(e) => setUntil(e.target.value)} data-testid="role-give-until"
                         className="px-2 py-1 rounded-md border border-[var(--border)] bg-white text-sm" />
                </label>
              )}
              <button type="button" className="btn-primary text-sm disabled:opacity-50" disabled={busy || !adding.length} onClick={give} data-testid="role-give-apply">
                {adding.length ? `Give ${roleName} to ${adding.length} ${adding.length === 1 ? "person" : "people"}${isSet && until ? ` until ${until}` : ""}` : "Tick people above"}
              </button>
            </div>
            {isSet && <p className="text-[11px] text-[var(--ink-3)] mt-1">With a date, the set stops by itself after that day. Good for cover during leave, an audit, or a short project.</p>}
          </div>
        </section>
      )}

      {ending.length > 0 && (
        <section className="bg-[var(--surface)] border border-blue-100/80 rounded-2xl p-5" data-testid="access-ending">
          <h3 className="font-heading font-semibold flex items-center gap-2"><CalendarClock size={16} /> Access that ends by itself</h3>
          <p className="text-xs text-[var(--ink-3)] mt-0.5">Permission sets given until a day, in the next two weeks or already ended. Give a new date from the person's Edit form if they still need it.</p>
          <div className="mt-3 divide-y divide-[var(--border-light)] border border-[var(--border)] rounded-lg">
            {ending.map(({ person, set }) => (
              <div key={`${person.id}-${set.id}`} className="px-3 py-2 text-sm flex flex-wrap items-center gap-2">
                <span className="font-medium">{person.name}</span>
                <span className="text-xs px-1.5 py-0.5 rounded border border-[var(--brand)]/40 text-[var(--brand)]">+ {set.name}</span>
                <span className={`text-xs ml-auto ${set.ended ? "text-amber-700" : "text-[var(--ink-3)]"}`}>
                  {set.ended ? `Ended after ${set.until}: adds nothing now` : `Last day ${set.until}`}
                </span>
              </div>
            ))}
          </div>
        </section>
      )}

      <GuardedAccess version={version} />
      <WhoCanOpen version={version * 1000 + moves} />
      <ScreensMove version={version} onChanged={async () => { setMoves((m) => m + 1); await load(); onChanged?.(); }} />

      <section className="bg-[var(--surface)] border border-blue-100/80 rounded-2xl p-5" data-testid="access-check">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div>
            <h3 className="font-heading font-semibold flex items-center gap-2"><ShieldCheck size={16} /> Check people's access</h3>
            <p className="text-xs text-[var(--ink-3)] mt-0.5">
              {data.with_problems ? `${data.with_problems} ${data.with_problems === 1 ? "person has" : "people have"} something in the way.` : "Nothing is in anyone's way."}
              {" "}Settings, Roles, imports and other Admin screens need the Administrator account type (Users tab); a Role cannot open them.
            </p>
          </div>
          <label className="inline-flex items-center gap-1.5 text-xs text-[var(--ink-3)]">
            <input type="checkbox" className="accent-[var(--brand)]" checked={onlyProblems} onChange={(e) => setOnlyProblems(e.target.checked)} data-testid="access-only-problems" />
            Only people with a problem
          </label>
        </div>
        <div className="mt-3 divide-y divide-[var(--border-light)] border border-[var(--border)] rounded-lg">
          {shown.map((p) => (
            <div key={p.id} className="px-3 py-2.5 text-sm" data-testid={`access-person-${p.username}`}>
              <div className="flex flex-wrap items-center gap-2">
                {p.problems.length ? <AlertTriangle size={14} className="text-amber-600" /> : <CheckCircle2 size={14} className="text-emerald-600" />}
                <span className="font-medium">{p.name}</span>
                <span className="text-xs text-[var(--ink-3)]">@{p.username}</span>
                <span className="text-xs px-1.5 py-0.5 rounded bg-[var(--surface-2)]">{p.admin ? "Administrator" : p.role_name || "No Role"}</span>
                {(p.permission_sets || []).map((x) => (
                  <span key={x.id} className={`text-xs px-1.5 py-0.5 rounded border ${x.ended ? "border-[var(--border)] text-[var(--ink-3)] line-through"
                    : "border-[var(--brand)]/40 text-[var(--brand)]"}`}>+ {x.name}{x.active ? "" : " (off)"}{x.until && !x.ended ? ` · until ${x.until}` : ""}</span>
                ))}
                {p.team && <span className="text-xs text-[var(--ink-3)]">Team {p.team}</span>}
              </div>
              {p.problems.map((x) => <div key={x} className="text-xs text-amber-700 mt-1 pl-6">{x}</div>)}
              {p.notes.map((x) => <div key={x} className="text-xs text-[var(--ink-3)] mt-1 pl-6">{x}</div>)}
              {p.opens.length > 0 && (
                <div className="text-xs text-[var(--ink-3)] mt-1 pl-6">
                  Opens: {p.opens.map((o) => `${MODULE_LABELS[o.module] || o.module} (${o.actions.join(", ")}; ${(SCOPE_LABELS[o.scope] || o.scope).toLowerCase()}${(o.from_sets || []).length ? `; via ${o.from_sets.join(", ")}` : ""})`).join(" · ")}
                </div>
              )}
              {!p.admin && (p.special || []).length > 0 && (
                <div className="text-xs text-[var(--ink-3)] mt-1 pl-6" data-testid={`access-special-${p.username}`}>
                  Special access: {p.special.map((k) => SPECIAL_LABELS[k] || k).join(" · ")}
                </div>
              )}
            </div>
          ))}
          {shown.length === 0 && <div className="px-3 py-6 text-center text-sm text-[var(--ink-3)]">Nobody to show.</div>}
        </div>
      </section>

      <section className="bg-[var(--surface)] border border-blue-100/80 rounded-2xl p-5" data-testid="access-backups">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div>
            <h3 className="font-heading font-semibold flex items-center gap-2"><History size={16} /> Backups of Roles and accounts</h3>
            <p className="text-xs text-[var(--ink-3)] mt-0.5">The Roles, the teams, and each person's Role, team and pages. Never a password. Keep one before a round of changes.</p>
          </div>
          <button type="button" className="btn-primary text-sm disabled:opacity-50" disabled={busy} onClick={backup} data-testid="access-backup-make">Back up now</button>
        </div>
        <div className="mt-3 divide-y divide-[var(--border-light)] border border-[var(--border)] rounded-lg">
          {backups.map((b) => (
            <div key={b.id} className="px-3 py-2 text-sm flex flex-wrap items-center gap-2" data-testid="access-backup-row">
              <span className="font-medium">{fmt(b.created_at)}</span>
              <span className="text-xs text-[var(--ink-3)] flex-1">{b.reason} · {b.roles} Roles, {b.users} accounts · by {b.by_user}</span>
              <button type="button" className="btn-ghost text-xs" onClick={() => download(b)}><Download size={13} /> Download</button>
              <button type="button" className="btn-ghost text-xs disabled:opacity-50" disabled={busy} onClick={() => restore(b)} data-testid="access-backup-restore">Put back</button>
            </div>
          ))}
          {backups.length === 0 && <div className="px-3 py-6 text-center text-sm text-[var(--ink-3)]">No backup yet.</div>}
        </div>
      </section>
    </div>
  );
}

const fmt = (iso) => {
  try {
    return new Date(iso).toLocaleString("en-IN", { timeZone: "Asia/Kolkata", day: "2-digit", month: "short", year: "numeric", hour: "2-digit", minute: "2-digit" });
  } catch { return String(iso || ""); }
};
