import { useEffect, useState } from "react";
import Topbar from "@/components/Topbar";
import api, { formatApiError } from "@/lib/api";
import { useTenantConfig } from "@/context/TenantConfigContext";
import { useAuth } from "@/context/AuthContext";
import { toast } from "sonner";
import { Save, Plus, Trash2, Users, History, ShieldCheck } from "lucide-react";
import SalesAccessDialog from "@/components/SalesAccessDialog";
import AccessPanel from "@/components/AccessPanel";
import AccessTabs from "@/components/AccessTabs";
import ScreenTicks from "@/components/ScreenTicks";
import { NAV } from "@/lib/nav";
import { MAX_PHONE_TABS } from "@/lib/navModel";
import { MODULES, MODULE_GROUPS, MODULE_LABELS, ACTIONS, SCOPES, SCOPE_LABELS, SPECIAL_ACCESS, GUARDED_SPECIAL, isPermissionSet, isPromoterRole } from "@/lib/access";

// Pages offered as phone tabs: every menu page, by name.
const phonePages = [...NAV].sort((a, b) => a.label.localeCompare(b.label));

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
  const [special, setSpecial] = useState([]);
  const [description, setDescription] = useState("");
  const [screens, setScreens] = useState({});
  const [mobileTabs, setMobileTabs] = useState([]);           // phone bottom tabs for this Role (blank = automatic)
  const [newKind, setNewKind] = useState("role");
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
    setSpecial(role.special || []);
    setDescription(role.description || "");
    setScreens(role.screens || {});
    setMobileTabs(role.mobile_tabs || []);
    setPerms(MODULES.map((m) => (role.permissions || []).find((p) => p.module === m) || emptyPerm(m)));
  };
  const selected = roles.find((r) => r.id === selectedId);
  const isSet = isPermissionSet(selected);
  // The Promoter Role's landing-price and cash ticks are switches on Users → Promoter access, not ticked here.
  const isPromoter = isPromoterRole(selected);
  const baseRoles = roles.filter((r) => !isPermissionSet(r));
  const permSets = roles.filter(isPermissionSet);
  const kindWord = isSet ? "Permission set" : "Role";

  const toggle = (module, field) => setPerms((p) => p.map((row) =>
    row.module === module ? { ...row, [field]: field === "scope" ? row.scope : !row[field] } : row));
  const setScope = (module, scope) => setPerms((p) => p.map((row) => row.module === module ? { ...row, scope } : row));

  const save = async () => {
    if (!selectedId || saving) return;
    setSaving(true);
    try {
      await api.put(`/roles/${selectedId}`, { name, description, special, screens, ...(isSet ? {} : { divisions: roleDivisions, mobile_tabs: mobileTabs.filter(Boolean) }),
                                              permissions: perms.filter((p) => ACTIONS.some((a) => p[a])) });
      toast.success(`${kindWord} saved`);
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
      const { data } = await api.post("/roles", { name: newName.trim(), kind: newKind, permissions: [] });
      toast.success(newKind === "permission_set" ? "Permission set created" : "Role created");
      setNewName("");
      await load();
      select(data);
    } catch (e) { toast.error(formatApiError(e.response?.data?.detail)); }
    finally { setCreating(false); }
  };

  const removeRole = async (role) => {
    const msg = isPermissionSet(role)
      ? `Delete the permission set "${role.name}"? Everyone who has it loses what it adds; their Role is unchanged.`
      : `Delete role "${role.name}"? Users with this role keep it assigned but it will grant nothing.`;
    if (!window.confirm(msg)) return;
    try {
      await api.delete(`/roles/${role.id}`);
      toast.success("Deleted");
      setSelectedId(null);
      load();
    } catch (e) { toast.error(formatApiError(e.response?.data?.detail)); }
  };

  return (
    <>
      <Topbar title="Roles & Permissions" subtitle="Roles (base access) and permission sets (extra access)"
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
      <div className="px-6 pt-6"><AccessTabs active="roles" /></div>
      <div className="px-6 pb-6 grid grid-cols-1 lg:grid-cols-[240px_1fr] gap-6" data-testid="roles-permissions-page">
        <div className="bg-[var(--surface)] border border-blue-100/80 rounded-2xl p-3 space-y-1 h-fit">
          <ListHeading title="Roles" hint="Base access: one per person" />
          {baseRoles.map((r) => <RoleButton key={r.id} r={r} selectedId={selectedId} onSelect={select} onRemove={removeRole} />)}
          {baseRoles.length === 0 && <div className="px-3 py-1 text-xs text-[var(--ink-3)]">None yet.</div>}
          <ListHeading title="Permission sets" hint="Extra access, given to people on top of their Role" />
          {permSets.map((r) => <RoleButton key={r.id} r={r} selectedId={selectedId} onSelect={select} onRemove={removeRole} />)}
          {permSets.length === 0 && <div className="px-3 py-1 text-xs text-[var(--ink-3)]">None yet.</div>}
          <div className="pt-2 border-t border-[var(--border-light)] mt-2 space-y-1">
            <select value={newKind} onChange={(e) => setNewKind(e.target.value)} className="w-full px-2 py-1.5 rounded-md border border-[var(--border)] bg-white text-xs" data-testid="new-role-kind">
              <option value="role">New Role</option>
              <option value="permission_set">New permission set</option>
            </select>
            <div className="flex gap-1">
              <input value={newName} onChange={(e) => setNewName(e.target.value)} placeholder="Name…" className="flex-1 min-w-0 px-2 py-1.5 rounded-md border border-[var(--border)] text-xs" data-testid="new-role-name" />
              <button onClick={createRole} disabled={creating} className="p-1.5 rounded-md bg-[var(--brand)] text-white disabled:opacity-50" data-testid="new-role-create" aria-label="Create"><Plus size={13} /></button>
            </div>
          </div>
        </div>

        {!selectedId && (
          <div className="bg-[var(--surface)] border border-blue-100/80 rounded-2xl p-5 flex items-center justify-center text-center min-h-[240px]">
            <div className="text-sm text-[var(--ink-3)]">
              {roles.length === 0
                ? "No roles defined yet — create one on the left to start assigning permissions."
                : "Select a Role or permission set on the left to edit it."}
            </div>
          </div>
        )}

        {selectedId && (
          <div className="bg-[var(--surface)] border border-blue-100/80 rounded-2xl p-5">
            <div className="mb-4 flex flex-wrap gap-4">
              <div>
                <label className="text-[11px] font-semibold uppercase tracking-wider text-[var(--ink-3)] block mb-1">{kindWord} name</label>
                <input value={name} onChange={(e) => setName(e.target.value)} className="px-3 py-2 rounded-lg border border-[var(--border)] bg-white text-sm outline-none focus:border-[var(--brand)] w-64 max-w-full" data-testid="role-name" />
              </div>
              <div className="flex-1 min-w-[200px]">
                <label className="text-[11px] font-semibold uppercase tracking-wider text-[var(--ink-3)] block mb-1">Description</label>
                <input value={description} onChange={(e) => setDescription(e.target.value)} placeholder={isSet ? "e.g. Stock viewing for the showroom team" : "e.g. Furniture sales executives"}
                       className="px-3 py-2 rounded-lg border border-[var(--border)] bg-white text-sm outline-none focus:border-[var(--brand)] w-full" data-testid="role-description" />
              </div>
            </div>
            {isSet && (
              <p className="text-xs text-[var(--ink-3)] mb-4 -mt-2" data-testid="set-help">
                A permission set only adds: whatever it ticks is added to each holder's Role, and the wider record scope wins. It never takes anything away, and divisions stay with the Role.
              </p>
            )}
            {!isSet && <div className="mb-4" data-testid="role-divisions">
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
                  : `People with this role see and make visitors, leads, quotations and sales orders for ${roleDivisions.join(", ")} only (and ones with no division yet). Tick several for a team that covers more than one. A person ticked "Works in every division" on Users isn't limited by this.`}
              </p>
            </div>}
            {!isSet && <div className="mb-4" data-testid="role-phone-tabs">
              <div className="text-[11px] font-semibold uppercase tracking-wider text-[var(--ink-3)] mb-1">Phone tabs</div>
              <div className="grid grid-cols-2 sm:grid-cols-4 gap-2">
                {Array.from({ length: MAX_PHONE_TABS }, (_, n) => (
                  <select key={n} value={mobileTabs[n] || ""} aria-label={`Phone tab ${n + 1}`} data-testid={`role-phone-tab-${n}`}
                          onChange={(e) => setMobileTabs((p) => { const next = [...p]; next[n] = e.target.value; return next; })}
                          className="px-2 py-2 rounded-lg border border-[var(--border)] bg-white text-sm outline-none focus:border-[var(--brand)] min-w-0">
                    <option value="">{n === 0 ? "Automatic" : "—"}</option>
                    {phonePages.map((p) => <option key={p.id} value={p.id}>{p.label}</option>)}
                  </select>
                ))}
              </div>
              <p className="text-xs text-[var(--ink-3)] mt-1.5">
                The bottom bar on phones for people with this role, with Menu for everything else. Leave blank to pick automatically from what the role opens (sales: Home, Leads, Store walk, Quotes; accounts: Home, Outstanding, Invoices, Payments; stock and delivery their own). A tab the person can't open is skipped.
              </p>
            </div>}
            <div className="mb-5" data-testid="role-special">
              <div className="text-[11px] font-semibold uppercase tracking-wider text-[var(--ink-3)] mb-1">Special access</div>
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-2">
                {SPECIAL_ACCESS.map((sa) => {
                  const on = special.includes(sa.id);
                  // Landing prices and cash count only on a permission set (permissions.py GUARDED_SPECIAL). A Role
                  // can only take one off, never put one on.
                  const setOnly = !isSet && GUARDED_SPECIAL.includes(sa.id);
                  const switched = setOnly && isPromoter;
                  const locked = switched || (setOnly && !on);
                  return (
                    <label key={sa.id} className={`flex items-start gap-2 px-3 py-2 rounded-lg border text-sm ${locked ? "opacity-60 cursor-not-allowed" : "cursor-pointer"} ${on ? "border-[var(--brand)] bg-[var(--brand-soft)]" : "border-[var(--border)] bg-white"}`}>
                      <input type="checkbox" checked={on} disabled={locked} className="accent-[var(--brand)] mt-0.5" data-testid={`special-${sa.id}`}
                             onChange={() => setSpecial((p) => (on ? p.filter((x) => x !== sa.id) : [...p, sa.id]))} />
                      <span>{sa.label}<span className="block text-xs text-[var(--ink-3)]">
                        {switched ? `${on ? "On" : "Off"}: turned on or off for promoters on Users → Promoter access.`
                          : setOnly ? (on ? "Ticked on this Role, but it no longer counts here. Untick it, and give a permission set instead." : "Only on a permission set given to the person by name.") : sa.hint}
                      </span></span>
                    </label>
                  );
                })}
              </div>
              <p className="text-xs text-[var(--ink-3)] mt-1.5">
                Fields and jobs a module tick can't express. Administrators always have all of these. Landing prices, cash amounts and the payment split come only from a permission set, so the people who see them are a short named list.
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
                {MODULE_GROUPS.map((group) => (
                <tbody key={group.label}>
                  <tr><td colSpan={ACTIONS.length + 2} className="pt-4 pb-1 text-[11px] font-semibold uppercase tracking-wider text-[var(--brand)]">{group.label}</td></tr>
                  {perms.filter((row) => group.modules.includes(row.module)).map((row) => (
                    <tr key={row.module} className="border-t border-[var(--border-light)]">
                      <td className="py-2 pr-3 font-medium">{MODULE_LABELS[row.module] || row.module}</td>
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
                ))}
              </table>
            </div>
            <p className="text-xs text-[var(--ink-3)] mt-3" data-testid="role-scope-help">
              Scope decides whose records the ticks cover. <b>Own records only</b> shows a person just the leads, quotations, orders
              and tasks in their own name, which is why a Role can have every box ticked and still show an almost empty list.
              Choose <b>Everyone's</b> for people who must see the whole company's records, or <b>Their team's</b> once they are in a team.
            </p>
            <div className="mt-5"><ScreenTicks value={screens} onChange={setScreens} isSet={isSet} /></div>
            <button onClick={save} disabled={saving} className="btn-primary mt-4 disabled:opacity-60" data-testid="roles-save">
              <Save size={14} /> {saving ? "Saving…" : "Save"}
            </button>
          </div>
        )}
        <div className="lg:col-start-2" id="people-and-access">
          <AccessPanel roleId={selectedId} roleName={name} isSet={isSet} version={accessVersion}
            onChanged={async () => { const { data } = await api.get("/roles", { skipCache: true }); setRoles(data); refreshRoles?.(); }} />
        </div>
      </div>
    </>
  );
}

function ListHeading({ title, hint }) {
  return (
    <div className="px-3 pt-2 pb-1">
      <div className="text-[11px] font-semibold uppercase tracking-wider text-[var(--ink-3)]">{title}</div>
      <div className="text-[11px] text-[var(--ink-3)]">{hint}</div>
    </div>
  );
}

function RoleButton({ r, selectedId, onSelect, onRemove }) {
  return (
    <button type="button" onClick={() => onSelect(r)}
      className={`w-full text-left px-3 py-2 rounded-lg text-sm flex items-center justify-between group ${selectedId === r.id ? "bg-[var(--brand-soft)] text-[var(--brand)] font-semibold" : "hover:bg-[var(--surface-hover)]"}`}
      data-testid={`role-${r.id}`}>
      <span className="truncate">{r.name}{r.active === false && <span className="text-xs text-[var(--ink-3)] font-normal"> (off)</span>}</span>
      <Trash2 size={12} className="shrink-0 opacity-0 group-hover:opacity-60 hover:!opacity-100" onClick={(e) => { e.stopPropagation(); onRemove(r); }} />
    </button>
  );
}
