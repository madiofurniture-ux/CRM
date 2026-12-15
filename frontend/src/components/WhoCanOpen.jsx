import { useEffect, useMemo, useState } from "react";
import { Eye, Loader2 } from "lucide-react";
import api from "@/lib/api";
import { useAuth } from "@/context/AuthContext";
import { NAV } from "@/lib/nav";
import { GATED_MODULES, MODULE_LABELS, grantsFor, isPermissionSet, specialAccess } from "@/lib/access";
import { screenOpen } from "@/lib/pageAccess";
import { screenTickSource } from "@/lib/screens";
import { MENU_LABELS } from "@/lib/screenLabels";

const PICKABLE = NAV.filter((n) => !n.adminOnly && n.id !== "start-here");

/** Why this person can open the screen, in a few words: the Role, permission set or tick that gives it. */
export function whyOpen(u, roles, item) {
  if (u.role === "admin") return "Administrator";
  const src = screenTickSource(u, roles, item.id);
  if (src?.kind === "set") return `Permission set ${src.name}`;
  if (src?.kind === "role" && src.on) return `Role ${src.name}: screen ticked On`;
  if (src?.kind === "pages") return "Their own tick on Users & access";
  const mods = [].concat(item.perm || item.id).filter((m) => GATED_MODULES.includes(m));
  for (const g of grantsFor(u, roles)) {
    const m = mods.find((x) => (g.permissions || []).some((p) => p.module === x && p.view));
    if (m) return `${isPermissionSet(g) ? "Permission set" : "Role"} ${g.name}: View on ${MODULE_LABELS[m] || m}`;
  }
  if (u.role === "accountant") return "Accountant account type";
  const role = grantsFor(u, roles)[0];
  return role ? `Role ${role.name}` : "Account with no Role";
}

/** Each active person who can open one screen, and what gives it to them (computed the way their own menu is). */
export function whoCanOpen(users, roles, tenant, item) {
  const out = [];
  for (const raw of users || []) {
    if (raw.active === false) continue;
    const u = { ...raw, needs_role: raw.role !== "admin" && !grantsFor(raw, roles).length };
    const special = specialAccess({ ...u, special_access: undefined }, roles);
    if (item.costOnly && u.role !== "admin" && !special.includes("view_cost")) continue;
    if (!screenOpen({ user: u, roles, tenant, special }, item)) continue;
    out.push({ id: u.id, name: u.name || u.username, username: u.username, why: whyOpen(u, roles, item) });
  }
  return out.sort((a, b) => a.name.localeCompare(b.name));
}

/** Roles & Permissions → Who can open a screen. docs/ROLE_ACCESS.md "Who can open this" */
export default function WhoCanOpen({ version = 0 }) {
  const { roles = [], tenant = null } = useAuth() || {};
  const [users, setUsers] = useState(null);
  const [pick, setPick] = useState("");
  useEffect(() => {
    api.get("/auth/users", { skipCache: true }).then((r) => setUsers(Array.isArray(r.data) ? r.data : [])).catch(() => setUsers([]));
  }, [version]);
  const item = PICKABLE.find((n) => n.id === pick);
  const rows = useMemo(() => (item && users ? whoCanOpen(users, roles, tenant, item) : []), [item, users, roles, tenant]);
  const active = (users || []).filter((u) => u.active !== false).length;
  return (
    <section className="bg-[var(--surface)] border border-blue-100/80 rounded-2xl p-5" data-testid="who-can-open">
      <h3 className="font-heading font-semibold flex items-center gap-2"><Eye size={16} /> Who can open a screen</h3>
      <p className="text-xs text-[var(--ink-3)] mt-0.5">Pick a screen to see everyone who has it in their menu, and the Role, permission set or tick that gives it.</p>
      <select value={pick} onChange={(e) => setPick(e.target.value)} data-testid="who-can-open-pick"
        className="mt-3 px-3 py-2 rounded-lg border border-[var(--border)] bg-white text-sm w-full sm:w-80">
        <option value="">Choose a screen…</option>
        {Object.entries(MENU_LABELS).map(([app, label]) => (
          <optgroup key={app} label={label}>
            {PICKABLE.filter((n) => n.app === app).map((n) => <option key={n.id} value={n.id}>{n.label}</option>)}
          </optgroup>
        ))}
      </select>
      {item && users === null && <div className="p-4 flex justify-center"><Loader2 className="animate-spin" /></div>}
      {item && users && (
        <div className="mt-3">
          <div className="text-xs text-[var(--ink-3)] mb-1" data-testid="who-can-open-count">
            {rows.length} of {active} active {active === 1 ? "account" : "accounts"} can open {item.label}.
          </div>
          <div className="divide-y divide-[var(--border-light)] border border-[var(--border)] rounded-lg max-h-72 overflow-auto">
            {rows.map((r) => (
              <div key={r.id} className="px-3 py-1.5 text-sm flex flex-wrap gap-2" data-testid={`who-can-open-${r.username}`}>
                <span className="font-medium">{r.name}</span>
                <span className="text-xs text-[var(--ink-3)] self-center">{r.why}</span>
              </div>
            ))}
            {rows.length === 0 && <div className="px-3 py-4 text-center text-sm text-[var(--ink-3)]">Nobody can open it.</div>}
          </div>
        </div>
      )}
    </section>
  );
}
