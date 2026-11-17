import { useEffect, useState } from "react";
import Topbar from "@/components/Topbar";
import api, { formatApiError } from "@/lib/api";
import { useTenantConfig } from "@/context/TenantConfigContext";
import { useAuth } from "@/context/AuthContext";
import { toast } from "sonner";
import { Save, Plus, Trash2, Users, History, ShieldCheck } from "lucide-react";
import SalesAccessDialog from "@/components/SalesAccessDialog";
import AccessPanel from "@/components/AccessPanel";

// The modules the backend enforces this matrix against (server.py's
// make_crud module= calls and _require_permission) — matches AuthContext's
// GATED_MODULES. "projects" is enforced on every project route, so a Role has to
// be able to grant it.
const MODULES = [
  "leads", "customers", "quotes", "sales", "inventory",
  "visitors", "architects", "tasks", "invoice-gen", "meetplan", "petty", "calls", "analytics",
  "commissions", "cashbook", "record-contacts", "documents", "discussions", "projects",
  "payroll", "leave", "hr-attendance", "whatsapp",
];
const ACTIONS = ["view", "create", "edit", "delete", "approve", "export"];
const SCOPES = ["own", "team", "all"];
const SCOPE_LABELS = { own: "Own records only", team: "Their team's", all: "Everyone's" };

function emptyPerm(module) {
  return { module, view: false, create: false, edit: false, delete: false, approve: false, export: false, scope: "own" };
}

export default function RolesPermissions() {
  const [roles, setRoles] = useState([]);
  const [selectedId, setSelectedId] = useState(null);
  const [perms, setPerms] = useState([]);
  const [name, setName] = useState("");
  // The divisions the Role works in: none ticked = every division.
  const [roleDivisions, setRoleDivisions] = useState([]);
  const { divisions } = useTenantConfig();
  const { refreshRoles } = useAuth();
  const [saving, setSaving] = useState(false);
  const [creating, setCreating] = useState(false);
  const [newName, setNewName] = useState("");
  const [salesAccess, setSalesAccess] = useState(false);
  const [accessVersion, setAccessVersion] = useState(0);     // bumps when Roles change, so the people panel re-reads
  const [backingUp, setBackingUp] = useState(false);
  // One click from the top of the page: keep a copy of the Roles and everyone's Role / team / pages (never a password).
  const backUpNow = async () => {
    if (backingUp) return;
    setBackingUp(true);
    try {
      await api.post("/admin/access/backups", { reason: "Made by hand" });
      toast.success("Backup kept. Download or put it back under Backups of Roles and accounts, at the bottom of this page.");
      setAccessVersion((v) => v + 1);
    } catch (e) { toast.error(formatApiError(e.response?.data?.detail) || "Couldn't make the backup"); }
    finally { setBackingUp(false); }
  };
  const goToPeople = () => document.getElementById("people-and-access")?.scrollIntoView({ behavior: "smooth", block: "start" });

  const load = async () => {
    const { data } = await api.get("/roles");
    setRoles(data);
    if (!selectedId && data.length) select(data[0]);
  };
  useEffect(() => { load(); }, []); // eslint-disable-line

  const select = (role) => {
    setSelectedId(role.id);
    setName(role.name);
    setRoleDivisions((role.divisions || []).filter(Boolean));
    setPerms(MODULES.map((m) => role.permissions.find((p) => p.module === m) || emptyPerm(m)));
  };

  const toggle = (module, field) => setPerms((p) => p.map((row) =>
    row.module === module ? { ...row, [field]: field === "scope" ? row.scope : !row[field] } : row));
  const setScope = (module, scope) => setPerms((p) => p.map((row) => row.module === module ? { ...row, scope } : row));

  const save = async () => {
    if (!selectedId || saving) return;
    setSaving(true);
    try {
      await api.put(`/roles/${selectedId}`, { name, divisions: roleDivisions,
                                              permissions: perms.filter((p) => ACTIONS.some((a) => p[a])) });
      toast.success("Role saved");
      load();
      refreshRoles?.();
      setAccessVersion((v) => v + 1);
    } catch (e) { toast.error(formatApiError(e.response?.data?.detail)); }
    finally { setSaving(false); }
  };

  const createRole = async () => {
    if (!newName.trim() || creating) return;
    setCreating(true);
    try {
      const { data } = await api.post("/roles", { name: newName.trim(), permissions: [] });
      toast.success("Role created");
      setNewName("");
      await load();
      select(data);
    } catch (e) { toast.error(formatApiError(e.response?.data?.detail)); }
    finally { setCreating(false); }
  };

  const removeRole = async (role) => {
    if (!window.confirm(`Delete role "${role.name}"? Users with this role keep it assigned but it will grant nothing.`)) return;
    try {
      await api.delete(`/roles/${role.id}`);
      toast.success("Role deleted");
      setSelectedId(null);
      load();
    } catch (e) { toast.error(formatApiError(e.response?.data?.detail)); }
  };

  return (
    <>
      <Topbar title="Roles & Permissions" subtitle="Module access, per role"
        actions={(
          <>
            <button type="button" className="btn-ghost text-sm disabled:opacity-60" onClick={backUpNow} disabled={backingUp} data-testid="roles-backup-now"
              title="Keep a copy of the Roles and everyone's Role, team and pages (no passwords)">
              <History size={15} /><span className="hidden sm:inline">{backingUp ? "Backing up…" : "Back up now"}</span>
            </button>
            <button type="button" className="btn-ghost text-sm" onClick={goToPeople} data-testid="roles-people-access"
              title="Give a Role to people, check what each person can open, and see your backups">
              <ShieldCheck size={15} /><span className="hidden sm:inline">People &amp; access</span>
            </button>
            <button type="button" className="btn-ghost text-sm" onClick={() => setSalesAccess(true)} data-testid="sales-access-open"
              title="Let the sales team see everyone's sales records, and give them Stock, Catalogues and the WhatsApp Inbox">
              <Users size={15} /><span className="hidden sm:inline">Open up sales access</span>
            </button>
          </>
        )} />
      {salesAccess && <SalesAccessDialog onClose={() => setSalesAccess(false)} onDone={async () => {
        // Show the widened grants (and never let a later Save write the old ones back).
        const { data } = await api.get("/roles", { skipCache: true });
        setRoles(data);
        const cur = data.find((r) => r.id === selectedId);
        if (cur) select(cur);
        refreshRoles?.();
      }} />}
      <div className="p-6 grid grid-cols-1 lg:grid-cols-[220px_1fr] gap-6" data-testid="roles-permissions-page">
        <div className="bg-[var(--surface)] border border-blue-100/80 rounded-2xl p-3 space-y-1 h-fit">
          {roles.map((r) => (
            <button key={r.id} onClick={() => select(r)}
              className={`w-full text-left px-3 py-2 rounded-lg text-sm flex items-center justify-between group ${selectedId === r.id ? "bg-[var(--brand-soft)] text-[var(--brand)] font-semibold" : "hover:bg-[var(--surface-hover)]"}`}
              data-testid={`role-${r.id}`}>
              {r.name}
              <Trash2 size={12} className="opacity-0 group-hover:opacity-60 hover:!opacity-100" onClick={(e) => { e.stopPropagation(); removeRole(r); }} />
            </button>
          ))}
          <div className="flex gap-1 pt-2 border-t border-[var(--border-light)] mt-2">
            <input value={newName} onChange={(e) => setNewName(e.target.value)} placeholder="New role…" className="flex-1 min-w-0 px-2 py-1.5 rounded-md border border-[var(--border)] text-xs" />
            <button onClick={createRole} disabled={creating} className="p-1.5 rounded-md bg-[var(--brand)] text-white disabled:opacity-50"><Plus size={13} /></button>
          </div>
        </div>

        {!selectedId && (
          <div className="bg-[var(--surface)] border border-blue-100/80 rounded-2xl p-5 flex items-center justify-center text-center min-h-[240px]">
            <div className="text-sm text-[var(--ink-3)]">
              {roles.length === 0
                ? "No roles defined yet — create one on the left to start assigning permissions."
                : "Select a role on the left to edit its permissions."}
            </div>
          </div>
        )}

        {selectedId && (
          <div className="bg-[var(--surface)] border border-blue-100/80 rounded-2xl p-5">
            <div className="mb-4">
              <label className="text-[11px] font-semibold uppercase tracking-wider text-[var(--ink-3)] block mb-1">Role Name</label>
              <input value={name} onChange={(e) => setName(e.target.value)} className="px-3 py-2 rounded-lg border border-[var(--border)] bg-white text-sm outline-none focus:border-[var(--brand)] w-64" />
            </div>
            <div className="mb-4" data-testid="role-divisions">
              <div className="text-[11px] font-semibold uppercase tracking-wider text-[var(--ink-3)] mb-1">Divisions this role works in</div>
              <div className="flex flex-wrap gap-2">
                {divisions.map((d) => {
                  const on = roleDivisions.includes(d.slug);
                  return (
                    <label key={d.id} className={`inline-flex items-center gap-1.5 px-3 py-1.5 rounded-full border text-sm cursor-pointer ${on
                      ? "border-[var(--brand)] bg-[var(--brand-soft)] text-[var(--brand)]" : "border-[var(--border)] bg-white"}`}>
                      <input type="checkbox" checked={on} className="accent-[var(--brand)]" data-testid={`role-division-${d.slug}`}
                             onChange={() => setRoleDivisions((p) => (on ? p.filter((x) => x !== d.slug) : [...p, d.slug]))} />
                      {d.name || d.slug}
                    </label>
                  );
                })}
              </div>
              <p className="text-xs text-[var(--ink-3)] mt-1.5">
                {roleDivisions.length === 0
                  ? "None ticked: people with this role see every division."
                  : `People with this role see and make visitors, leads, quotations and sales orders for ${roleDivisions.join(", ")} only (and ones with no division yet). Tick several for a team that covers more than one.`}
              </p>
            </div>
            <div className="overflow-x-auto">
              <table className="w-full text-sm">
                <thead>
                  <tr className="text-left text-[11px] uppercase tracking-wider text-[var(--ink-3)]">
                    <th className="py-2 pr-3">Module</th>
                    {ACTIONS.map((a) => <th key={a} className="py-2 px-2 text-center capitalize">{a}</th>)}
                    <th className="py-2 pl-3">Scope</th>
                  </tr>
                </thead>
                <tbody>
                  {perms.map((row) => (
                    <tr key={row.module} className="border-t border-[var(--border-light)]">
                      <td className="py-2 pr-3 font-medium capitalize">{row.module}</td>
                      {ACTIONS.map((a) => (
                        <td key={a} className="py-2 px-2 text-center">
                          <input type="checkbox" checked={row[a]} onChange={() => toggle(row.module, a)} className="accent-[var(--brand)]" data-testid={`perm-${row.module}-${a}`} />
                        </td>
                      ))}
                      <td className="py-2 pl-3">
                        <select value={row.scope} onChange={(e) => setScope(row.module, e.target.value)} className="px-2 py-1 rounded-md border border-[var(--border)] bg-white text-xs">
                          {SCOPES.map((s) => <option key={s} value={s}>{SCOPE_LABELS[s]}</option>)}
                        </select>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            <p className="text-xs text-[var(--ink-3)] mt-3" data-testid="role-scope-help">
              Scope decides whose records the ticks cover. <b>Own records only</b> shows a person just the leads, quotations, orders
              and tasks in their own name, which is why a Role can have every box ticked and still show an almost empty list.
              Choose <b>Everyone's</b> for people who must see the whole company's records, or <b>Their team's</b> once they are in a team.
            </p>
            <button onClick={save} disabled={saving} className="btn-primary mt-4 disabled:opacity-60" data-testid="roles-save">
              <Save size={14} /> {saving ? "Saving…" : "Save"}
            </button>
          </div>
        )}
        <div className="lg:col-start-2" id="people-and-access">
          <AccessPanel roleId={selectedId} roleName={name} version={accessVersion}
            onChanged={async () => { const { data } = await api.get("/roles", { skipCache: true }); setRoles(data); refreshRoles?.(); }} />
        </div>
      </div>
    </>
  );
}
