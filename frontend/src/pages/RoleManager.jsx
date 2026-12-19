import { useEffect, useState } from "react";
import Topbar from "@/components/Topbar";
import api, { formatApiError } from "@/lib/api";
import CurrencyInput from "@/components/CurrencyInput";
import { passwordProblem } from "@/lib/password";
import { useAuth, PAGE_MODULES } from "@/context/AuthContext";
import { isPersonScreen } from "@/lib/screens";
import { ALL_PAGES } from "@/lib/nav";
import { GATED_MODULES, SPECIAL_LABELS, rolesOnly, permissionSetsOnly, specialAccess, setUntil, setEnded, todayIndia,
  copyAccessFrom } from "@/lib/access";
import AccessTabs from "@/components/AccessTabs";
import PromoterAccess, { usePromoterInfo } from "@/components/PromoterAccess";
import { toast } from "sonner";
import { Shield, Trash2, X, Plus } from "lucide-react";

const COLORS = ["#C85A32", "#4A5D4E", "#D48B30", "#B24040", "#1A1D1A", "#5C7AA1"];

export default function RoleManager() {
  const { user: me, tenant, roles: allRoles, refreshRoles } = useAuth();
  const [promoter, reloadPromoter] = usePromoterInfo();
  // Roles are each person's base access (one each); permission sets add to it (lib/access.js).
  const roles = rolesOnly(allRoles);
  const sets = permissionSetsOnly(allRoles);
  const [users, setUsers] = useState([]);
  const [teams, setTeams] = useState([]);
  const [show, setShow] = useState(false);
  // A disabled module can't be granted to anyone — no point offering it here.
  const pages = tenant?.enabled_modules
    ? ALL_PAGES.filter((p) => tenant.enabled_modules.includes(p.id))
    : ALL_PAGES;
  // With a Role, the Role decides every page it has a module for; the page ticks only matter for the rest.
  const otherPages = pages.filter((p) => !GATED_MODULES.includes(p.id) && !PAGE_MODULES[p.id]);
  const empty = { username: "", name: "", email: "", password: "", role: "user", icon: "U", color: "#C85A32", pages: pages.map((p) => p.id), team_id: "", role_id: "", reports_to: "", active: true, shared_login: false, can_view_cost: false, all_divisions: true, landing_page: "", permission_set_ids: [], permission_set_until: {},
                  pay_model: "monthly", base_pay_rate: 0, overtime_eligible: false, overtime_rate_multiplier: 1 };
  const [form, setForm] = useState(empty);
  const [editing, setEditing] = useState(null);
  const [saving, setSaving] = useState(false);

  const load = async () => {
    const { data } = await api.get("/auth/users");
    setUsers(data);
    const { data: t } = await api.get("/teams");
    setTeams(t);
  };
  useEffect(() => { load(); }, []);

  const teamName = (id) => teams.find((t) => t.id === id)?.name || "";
  const roleName = (id) => allRoles.find((r) => r.id === id)?.name || "";
  const toggleSet = (id) => setForm((f) => {
    const on = f.permission_set_ids.includes(id);
    const until = { ...(f.permission_set_until || {}) };
    if (on) delete until[id];                       // taking a set away takes its end date with it
    return { ...f, permission_set_ids: on ? f.permission_set_ids.filter((x) => x !== id) : [...f.permission_set_ids, id],
      permission_set_until: until };
  });
  const setSetUntil = (id, day) => setForm((f) => {
    const until = { ...(f.permission_set_until || {}) };
    if (day) until[id] = day; else delete until[id];
    return { ...f, permission_set_until: until };
  });
  // "Copy access from": the same Role, permission sets, team and divisions as someone already set up. Landing
  // prices and cash are never copied: they are given by name (lib/access.js copyAccessFrom).
  const copyFrom = (id) => {
    const from = users.find((x) => x.id === id);
    if (!from) return;
    const { fields, skipped } = copyAccessFrom(from, allRoles);
    setForm((f) => ({ ...f, ...fields }));
    toast.success(`Copied ${from.name}'s Role, permission sets, team and divisions. Check them, then save.`);
    if (skipped.length) toast.message(`Not copied, as it shows landing prices or cash: ${skipped.join(", ")}. Give it by name if this person should have it.`);
  };

  const openNew = () => { setEditing(null); setForm(empty); setShow(true); };
  const openEdit = (u) => {
    setEditing(u);
    setForm({
      username: u.username, name: u.name, email: u.email || "", password: "", role: u.role, icon: u.icon, color: u.color,
      pages: u.pages ?? pages.map((p) => p.id), team_id: u.team_id || "", role_id: u.role_id || "",
      reports_to: u.reports_to || "", active: u.active !== false, shared_login: !!u.shared_login, can_view_cost: !!u.can_view_cost, all_divisions: !!u.all_divisions,
      landing_page: u.landing_page || "", permission_set_ids: u.permission_set_ids || [], screens_in_sets: !!u.screens_in_sets,
      permission_set_until: u.permission_set_until || {},
      pay_model: u.pay_model || "monthly", base_pay_rate: u.base_pay_rate || 0,
      overtime_eligible: !!u.overtime_eligible, overtime_rate_multiplier: u.overtime_rate_multiplier || 1,
    });
    setShow(true);
  };

  const togglePage = (id) => {
    setForm((f) => ({ ...f, pages: f.pages.includes(id) ? f.pages.filter((x) => x !== id) : [...f.pages, id] }));
  };

  const save = async () => {
    if (saving) return;
    setSaving(true);
    try {
      if (editing) {
        const payload = {
          name: form.name, role: form.role, icon: form.icon, color: form.color,
          pages: form.role === "admin" ? null : form.pages,
          team_id: form.team_id, role_id: form.role_id, reports_to: form.reports_to, active: form.active,
          shared_login: form.shared_login, can_view_cost: form.can_view_cost, all_divisions: !!form.all_divisions, landing_page: form.landing_page,
          permission_set_ids: form.role === "admin" ? [] : form.permission_set_ids,
          permission_set_until: form.role === "admin" ? {} : (form.permission_set_until || {}),
          email: form.email.trim(),
          pay_model: form.pay_model, base_pay_rate: form.base_pay_rate,
          overtime_eligible: form.overtime_eligible, overtime_rate_multiplier: form.overtime_rate_multiplier,
        };
        if (form.password) {
          const problem = passwordProblem(form.password);
          if (problem) { toast.error(`Temporary password: ${problem}`); return; }
          payload.password = form.password;
        }
        await api.put(`/auth/users/${editing.id}`, payload);
        toast.success("User updated");
      } else {
        const problem = passwordProblem(form.password);
        if (problem) { toast.error(`Temporary password: ${problem}`); return; }
        await api.post("/auth/users", { ...form, email: form.email.trim(), pages: form.role === "admin" ? null : form.pages });
        toast.success("User created");
      }
      setShow(false);
      load();
    } catch (e) {
      toast.error(formatApiError(e.response?.data?.detail) || "Save failed");
    } finally {
      setSaving(false);
    }
  };

  const signOutEverywhere = async (u) => {
    if (!window.confirm(`Sign ${u.name} out on every phone and computer now?`)) return;
    try {
      const { data } = await api.post(`/auth/users/${u.id}/sign-out-everywhere`);
      toast.success(`${u.name} signed out${data.ended ? ` on ${data.ended} device${data.ended === 1 ? "" : "s"}` : ""}`);
    } catch (e) {
      toast.error(formatApiError(e.response?.data?.detail) || "Couldn't sign them out");
    }
  };

  // A person with no working Role opens nothing (permissions.has_valid_role): say so on their card.
  const noRole = (u) => u.role !== "admin" && !roles.some((r) => r.id === u.role_id && r.active !== false);
  const promoterId = promoter?.role?.active ? promoter.role.id : "";
  const afterPromoterChange = () => { reloadPromoter(); refreshRoles?.(); load(); };
  const makePromoter = async (u) => {
    const on = promoter.role;
    const extra = [on.landing_prices && "landing prices", on.cash && "cash amounts"].filter(Boolean).join(" and ");
    if (!window.confirm(`Put ${u.name} on the ${on.name} role? It replaces their current Role and opens every module, `
      + `company-wide${extra ? `, with ${extra}` : ""}.`)) return;
    try {
      await api.post("/admin/access/assign", { user_ids: [u.id], role_id: on.id });
      toast.success(`${u.name} is now on the ${on.name} role`);
      afterPromoterChange();
    } catch (e) {
      toast.error(formatApiError(e.response?.data?.detail) || "Couldn't change their Role");
    }
  };

  const remove = async (u) => {
    if (u.id === me.id) { toast.error("Can't delete yourself"); return; }
    if (!window.confirm(`Delete user "${u.name}"?`)) return;
    await api.delete(`/auth/users/${u.id}`);
    toast.success("Deleted");
    load();
  };

  return (
    <>
      <Topbar title="Users" subtitle="Each person: account type, Role, permission sets" onAdd={openNew} addLabel="Add User" />
      <div className="p-6" data-testid="roles-page">
        <AccessTabs active="users" />
        <SignInSecurity />
        <PromoterAccess info={promoter} onChange={afterPromoterChange} />
        <div className="grid grid-cols-1 md:grid-cols-2 xl:grid-cols-3 gap-4">
          {users.map((u) => (
            <div key={u.id} className="bg-[var(--surface)] border border-blue-100/80 rounded-2xl p-5" data-testid={`user-${u.id}`}>
              <div className="flex items-start justify-between mb-4">
                <div className="flex items-center gap-3">
                  <div className="w-12 h-12 rounded-xl flex items-center justify-center text-white font-heading font-bold" style={{ background: u.color }}>{u.icon}</div>
                  <div>
                    <div className="font-heading font-semibold text-[var(--ink)]">{u.name}</div>
                    <div className="text-xs font-mono text-[var(--ink-3)]">@{u.username}</div>
                    {u.employee?.designation && (
                      <div className="text-xs text-[var(--ink-2)]" data-testid={`user-designation-${u.id}`}>
                        {u.employee.designation}{u.employee.employee_id ? ` · ${u.employee.employee_id}` : ""}
                      </div>
                    )}
                  </div>
                </div>
                <div className="flex flex-col items-end gap-1">
                  {u.role === "admin" && (
                    <span className="flex items-center gap-1 text-[10px] uppercase tracking-wider font-bold text-[var(--brand)]">
                      <Shield size={11} /> Admin
                    </span>
                  )}
                  {u.role === "accountant" && (
                    <span className="flex items-center gap-1 text-[10px] uppercase tracking-wider font-bold text-[var(--moss)]">
                      <Shield size={11} /> Accountant
                    </span>
                  )}
                  {u.active === false && (
                    <span className="text-[10px] uppercase tracking-wider font-bold text-[var(--danger)]">Inactive</span>
                  )}
                  {u.has_password === false && u.active !== false && (
                    <span className="text-[10px] uppercase tracking-wider font-bold text-[var(--warn)]" title="Still on a PIN: they choose a password at their next sign-in" data-testid={`pin-only-${u.id}`}>PIN only</span>
                  )}
                  {u.google_linked && (
                    <span className="text-[10px] uppercase tracking-wider font-bold text-[var(--moss)]" title="Has signed in with Google">Google</span>
                  )}
                  {noRole(u) && (
                    <span className="text-[10px] uppercase tracking-wider font-bold text-white bg-[var(--danger)] px-1.5 py-0.5 rounded"
                          title="No working Role, so every module is closed to this person. Edit them and pick a Role."
                          data-testid={`no-role-${u.id}`}>No Role: opens nothing</span>
                  )}
                  {u.shared_login && (
                    <span className="text-[10px] uppercase tracking-wider font-bold text-[var(--warn)]" title="A role login shared by several people — not listed as a staff member">Shared login</span>
                  )}
                </div>
              </div>
              {(u.team_id || u.role_id || (u.permission_set_ids || []).length > 0) && (
                <div className="flex flex-wrap gap-1 mb-2">
                  {u.team_id && <span className="text-[10px] px-1.5 py-0.5 rounded bg-[var(--surface-2)] text-[var(--ink-2)]">Team: {teamName(u.team_id)}</span>}
                  {u.role_id && <span className="text-[10px] px-1.5 py-0.5 rounded bg-[var(--brand-soft)] text-[var(--brand)]" title="Role (base access)">{roleName(u.role_id) || "Role deleted"}</span>}
                  {(u.permission_set_ids || []).map((id) => (
                    <span key={id} className={`text-[10px] px-1.5 py-0.5 rounded border ${setEnded(u, id)
                      ? "border-[var(--border)] text-[var(--ink-3)] line-through" : "border-[var(--brand)]/40 text-[var(--brand)]"}`}
                          title={setEnded(u, id) ? `Ended after ${setUntil(u, id)}: adds nothing now` : "Permission set (adds access)"}
                          data-testid={`user-set-${u.id}-${id}`}>+ {roleName(id) || "Set deleted"}
                      {setUntil(u, id) && !setEnded(u, id) ? ` · until ${setUntil(u, id)}` : ""}</span>
                  ))}
                </div>
              )}
              {u.role !== "admin" && specialAccess(u, allRoles).length > 0 && (
                <div className="text-[11px] text-[var(--ink-2)] mb-2" data-testid={`user-special-${u.id}`}>
                  <span className="uppercase tracking-wider text-[var(--ink-3)] font-semibold">Special access: </span>
                  {specialAccess(u, allRoles).map((k) => SPECIAL_LABELS[k] || k).join(" · ")}
                </div>
              )}
              <div className="text-[11px] uppercase tracking-wider text-[var(--ink-3)] font-semibold mb-2">{u.role_id ? "Other pages" : "Pages"}</div>
              <div className="flex flex-wrap gap-1">
                {u.role === "admin" || u.pages == null ? (
                  <span className="text-xs px-2 py-1 rounded bg-[var(--brand-soft)] text-[var(--brand)] font-medium">All pages</span>
                ) : (
                  u.pages.filter((p) => !u.role_id || otherPages.some((o) => o.id === p)).map((p) => (
                    <span key={p} className="text-[10px] px-1.5 py-0.5 rounded bg-[var(--surface-2)] text-[var(--ink-2)] font-medium">{p}</span>
                  ))
                )}
              </div>
              <div className="mt-4 pt-3 border-t border-[var(--border-light)] flex gap-2">
                <button onClick={() => openEdit(u)} className="btn-ghost text-xs flex-1" data-testid={`edit-${u.id}`}>Edit</button>
                {promoterId && u.role !== "admin" && u.role_id !== promoterId && u.active !== false && (
                  <button onClick={() => makePromoter(u)} className="btn-ghost text-xs" data-testid={`make-promoter-${u.id}`}>
                    Make promoter
                  </button>
                )}
                <button onClick={() => remove(u)} className="p-2 rounded-lg hover:bg-[var(--danger-soft)] text-[var(--danger)]"><Trash2 size={14} /></button>
              </div>
            </div>
          ))}
        </div>
      </div>

      {show && (
        <div className="fixed inset-0 bg-black/40 z-50 flex items-center justify-center p-4" onClick={() => setShow(false)}>
          <div className="bg-white rounded-xl border w-full max-w-xl max-h-[85vh] flex flex-col" onClick={(e) => e.stopPropagation()}>
            <div className="flex items-center justify-between px-5 py-4 border-b">
              <h3 className="font-heading font-semibold text-lg">{editing ? "Edit User" : "Add User"}</h3>
              <button onClick={() => setShow(false)} className="p-1.5 rounded-md hover:bg-[var(--surface-hover)]"><X size={16} /></button>
            </div>
            <div className="p-5 grid grid-cols-2 gap-4 overflow-y-auto">
              <F l="Username" v={form.username} oc={(v) => setForm({ ...form, username: v })} disabled={!!editing} t2="ru-username" />
              <F l="Full name" v={form.name} oc={(v) => setForm({ ...form, name: v })} t2="ru-name" />
              <div>
                <F l={editing ? "Temporary password (blank = keep)" : "Temporary password"} v={form.password}
                   oc={(v) => setForm({ ...form, password: v })} t="text" t2="ru-password" />
                <p className="text-[11px] text-[var(--ink-3)] mt-1">10+ letters and numbers. They choose their own at the next sign-in.</p>
              </div>
              <div>
                <F l="Email (for Sign in with Google)" v={form.email} oc={(v) => setForm({ ...form, email: v })} t="email" t2="ru-email" />
                <p className="text-[11px] text-[var(--ink-3)] mt-1">Their Gmail address; they can also type it to sign in.</p>
              </div>
              <F l="Avatar label (2 chars)" v={form.icon} oc={(v) => setForm({ ...form, icon: v.slice(0, 2).toUpperCase() })} />
              <div>
                <label className="text-[11px] font-semibold uppercase tracking-wider text-[var(--ink-3)] block mb-1" htmlFor="rm-account-type">Account type</label>
                <select id="rm-account-type" value={form.role} onChange={(e) => setForm({ ...form, role: e.target.value })} className="w-full px-3 py-2 rounded-lg border border-[var(--border)] bg-white text-sm" data-testid="ru-account-type">
                  <option value="user">Standard user</option>
                  <option value="accountant">Accountant</option>
                  <option value="admin">Administrator</option>
                </select>
                <p className="text-[11px] text-[var(--ink-3)] mt-1">
                  {form.role === "admin" ? "Full access to everything, and runs this setup."
                    : form.role === "accountant" ? "Their Role decides the pages; Accountant also brings all special access (landing price, supplier names, project money, payroll, attendance)."
                      : "Their Role and permission sets decide everything."}
                </p>
              </div>
              <div>
                <label className="text-[11px] font-semibold uppercase tracking-wider text-[var(--ink-3)] block mb-1">Color</label>
                <div className="flex items-center gap-2">
                  {COLORS.map((c) => (
                    <button key={c} type="button" onClick={() => setForm({ ...form, color: c })} className={`w-7 h-7 rounded-md ${form.color === c ? "ring-2 ring-offset-2 ring-[var(--ink)]" : ""}`} style={{ background: c }} title={c} />
                  ))}
                  {/* Full palette, as an extra option beyond the 6 presets above — a
                      native color input is the simplest reliable cross-browser swatch
                      picker, and it still writes the same hex string into form.color. */}
                  <label className={`relative w-7 h-7 rounded-md border border-dashed border-[var(--ink-3)] flex items-center justify-center cursor-pointer overflow-hidden ${!COLORS.includes(form.color) ? "ring-2 ring-offset-2 ring-[var(--ink)]" : ""}`}
                    style={!COLORS.includes(form.color) ? { background: form.color } : undefined} title="Pick any color">
                    {COLORS.includes(form.color) && <Plus size={13} className="text-[var(--ink-3)]" />}
                    <input type="color" value={form.color} onChange={(e) => setForm({ ...form, color: e.target.value })}
                      className="absolute inset-0 w-full h-full opacity-0 cursor-pointer" data-testid="ru-color-custom" />
                  </label>
                </div>
              </div>
              <div>
                <label className="text-[11px] font-semibold uppercase tracking-wider text-[var(--ink-3)] block mb-1">Team</label>
                <select value={form.team_id} onChange={(e) => setForm({ ...form, team_id: e.target.value })} className="w-full px-3 py-2 rounded-lg border border-[var(--border)] bg-white text-sm">
                  <option value="">— None —</option>
                  {teams.map((t) => <option key={t.id} value={t.id}>{t.name}</option>)}
                </select>
              </div>
              <div>
                <label className="text-[11px] font-semibold uppercase tracking-wider text-[var(--ink-3)] block mb-1" htmlFor="rm-reports-to">Reports to</label>
                <select id="rm-reports-to" value={form.reports_to} onChange={(e) => setForm({ ...form, reports_to: e.target.value })} className="w-full px-3 py-2 rounded-lg border border-[var(--border)] bg-white text-sm">
                  <option value="">— No manager (finance approves) —</option>
                  {users.filter((u) => u.id !== editing?.id && u.active !== false).map((u) => <option key={u.id} value={u.id}>{u.name}</option>)}
                </select>
                <p className="text-[11px] text-[var(--ink-3)] mt-1">First approver of this person's money requests.</p>
              </div>
              {form.role !== "admin" && (
                <div className="col-span-2">
                  <label className="text-[11px] font-semibold uppercase tracking-wider text-[var(--ink-3)] block mb-1" htmlFor="rm-copy-from">Copy access from</label>
                  <select id="rm-copy-from" value="" onChange={(e) => copyFrom(e.target.value)} data-testid="ru-copy-from"
                          className="w-full px-3 py-2 rounded-lg border border-[var(--border)] bg-white text-sm">
                    <option value="">— Pick someone who does the same job —</option>
                    {users.filter((x) => x.role !== "admin" && x.active !== false && x.role_id && x.id !== editing?.id)
                      .map((x) => <option key={x.id} value={x.id}>{x.name}{x.role_id ? ` (${roleName(x.role_id)})` : ""}</option>)}
                  </select>
                  <p className="text-[11px] text-[var(--ink-3)] mt-1">Fills in their Role, permission sets, team and divisions for you to check. Landing prices and cash are never copied.</p>
                </div>
              )}
              {form.role !== "admin" && (
                <div>
                  <label className="text-[11px] font-semibold uppercase tracking-wider text-[var(--ink-3)] block mb-1" htmlFor="rm-role">Role (base access)</label>
                  <select id="rm-role" value={form.role_id} onChange={(e) => setForm({ ...form, role_id: e.target.value })} className="w-full px-3 py-2 rounded-lg border border-[var(--border)] bg-white text-sm" data-testid="ru-role">
                    <option value="">— No Role (opens nothing) —</option>
                    {roles.map((r) => <option key={r.id} value={r.id} disabled={r.active === false}>{r.name}{r.active === false ? " (switched off)" : ""}</option>)}
                  </select>
                </div>
              )}
              {form.role !== "admin" && (
                <div className="col-span-2" data-testid="ru-permission-sets">
                  <label className="text-[11px] font-semibold uppercase tracking-wider text-[var(--ink-3)] block mb-1">Permission sets (add to the Role)</label>
                  {sets.length === 0 ? (
                    <p className="text-xs text-[var(--ink-3)]">None yet. Make one under Roles &amp; permission sets to give one person more than their Role without changing it for everyone.</p>
                  ) : (
                    <div className="flex flex-wrap gap-2">
                      {sets.map((ps) => {
                        const on = form.permission_set_ids.includes(ps.id);
                        return (
                          <label key={ps.id} className={`inline-flex items-center gap-1.5 px-3 py-1.5 rounded-full border text-sm cursor-pointer ${on
                            ? "border-[var(--brand)] bg-[var(--brand-soft)] text-[var(--brand)]" : "border-[var(--border)] bg-white"}`} title={ps.description || ""}>
                            <input type="checkbox" checked={on} onChange={() => toggleSet(ps.id)} className="accent-[var(--brand)]" data-testid={`ru-set-${ps.id}`} />
                            {ps.name}{ps.active === false ? " (off)" : ""}
                          </label>
                        );
                      })}
                    </div>
                  )}
                  {form.permission_set_ids.length > 0 && (
                    <div className="mt-2 space-y-1.5" data-testid="ru-set-until">
                      <div className="text-[11px] text-[var(--ink-3)]">Until (optional): the last day the set counts. It stops by itself after that day.</div>
                      {form.permission_set_ids.map((id) => {
                        const until = (form.permission_set_until || {})[id] || "";
                        const ended = !!until && until < todayIndia();
                        return (
                          <div key={id} className="flex items-center gap-2 text-sm">
                            <span className="flex-1 truncate">{roleName(id) || "Set deleted"}</span>
                            <input type="date" value={until} min={ended ? undefined : todayIndia()}
                                   onChange={(e) => setSetUntil(id, e.target.value)} data-testid={`ru-set-until-${id}`}
                                   className="px-2 py-1 rounded-md border border-[var(--border)] bg-white text-sm" />
                            {until ? (
                              <button type="button" onClick={() => setSetUntil(id, "")} className="text-xs text-[var(--ink-3)] underline">No end date</button>
                            ) : <span className="text-xs text-[var(--ink-3)] w-[74px]">No end date</span>}
                            {ended && <span className="text-xs text-[var(--warn)]">Ended</span>}
                          </div>
                        );
                      })}
                    </div>
                  )}
                  {!form.role_id && form.permission_set_ids.length > 0 && (
                    <p className="text-xs text-[var(--warn)] mt-1">Permission sets only add to a Role: pick a Role too.</p>
                  )}
                </div>
              )}
              <div>
                <label className="text-[11px] font-semibold uppercase tracking-wider text-[var(--ink-3)] block mb-1" htmlFor="rm-landing-page">Launch page</label>
                <select id="rm-landing-page" data-testid="user-landing-page" value={form.landing_page} onChange={(e) => setForm({ ...form, landing_page: e.target.value })} className="w-full px-3 py-2 rounded-lg border border-[var(--border)] bg-white text-sm">
                  <option value="">— Default (first page their Role opens) —</option>
                  {pages.map((p) => <option key={p.id} value={p.id}>{p.label}</option>)}
                </select>
                <p className="text-[11px] text-[var(--ink-3)] mt-1">Where they land after signing in. If their Role no longer opens this page, they fall back to the default.</p>
              </div>
              {editing && (
                <label className="flex items-center gap-2 text-sm col-span-2">
                  <input type="checkbox" checked={form.active} onChange={(e) => setForm({ ...form, active: e.target.checked })} className="accent-[var(--brand)]" />
                  Active
                </label>
              )}
              {form.role !== "admin" && (
                <label className="flex items-start gap-2 text-sm col-span-2">
                  <input type="checkbox" checked={!!form.all_divisions} onChange={(e) => setForm({ ...form, all_divisions: e.target.checked })} className="accent-[var(--brand)] mt-0.5" data-testid="user-all-divisions" />
                  <span>Works in every division (all teams)
                    <span className="block text-xs text-[var(--ink-3)]">Sees and makes walk-ins, leads, quotations and sales orders for Furniture, MAP and Doors &amp; Windows alike, whatever their Role's divisions say, and counts the whole company as their team (a Role's "team" reach shows everyone's records). Untick to keep them to their Role's divisions and their own team.</span>
                  </span>
                </label>
              )}
              {/* The old per-person tick no longer grants anything (permissions.py GUARDED_SPECIAL). Shown only while
                  still on, so an administrator can clear it. */}
              {form.role !== "admin" && !!form.can_view_cost && (
                <label className="flex items-start gap-2 text-sm col-span-2">
                  <input type="checkbox" checked={!!form.can_view_cost} onChange={(e) => setForm({ ...form, can_view_cost: e.target.checked })} className="accent-[var(--brand)] mt-0.5" data-testid="user-can-view-cost" />
                  <span>Old "Can see landing price" tick
                    <span className="block text-xs text-[var(--ink-3)]">This no longer shows landing prices. Only administrators and people given the "Landing prices and cash" permission set see them. Untick to tidy up.</span>
                  </span>
                </label>
              )}
              <div className="col-span-2">
                <label className="text-[11px] font-semibold uppercase tracking-wider text-[var(--ink-3)] block mb-2">Salary (for Payroll)</label>
                <div className="grid grid-cols-2 gap-3">
                  <select value={form.pay_model} onChange={(e) => setForm({ ...form, pay_model: e.target.value })}
                          className="w-full px-3 py-2 rounded-lg border border-[var(--border)] bg-white text-sm" data-testid="user-pay-model">
                    <option value="monthly">Monthly salary</option>
                    <option value="daily">Daily wage</option>
                  </select>
                  <CurrencyInput value={form.base_pay_rate} onChange={(n) => setForm({ ...form, base_pay_rate: n })}
                                 className="w-full px-3 py-2 rounded-lg border border-[var(--border)] bg-white text-sm" data-testid="user-base-pay-rate" />
                </div>
                <p className="text-[11px] text-[var(--ink-3)] mt-1">
                  {form.pay_model === "monthly" ? "Gross per month — the daily rate for Payroll follows from the period's working days." : "Gross per worked day."}
                </p>
                <label className="flex items-center gap-2 text-sm mt-2">
                  <input type="checkbox" checked={!!form.overtime_eligible} onChange={(e) => setForm({ ...form, overtime_eligible: e.target.checked })} className="accent-[var(--brand)]" data-testid="user-overtime-eligible" />
                  Overtime eligible
                </label>
                {form.overtime_eligible && (
                  <div className="mt-2 max-w-[10rem]">
                    <label className="text-[11px] text-[var(--ink-3)] block mb-1">Overtime rate × base</label>
                    <input type="number" step="0.1" min="1" value={form.overtime_rate_multiplier}
                           onChange={(e) => setForm({ ...form, overtime_rate_multiplier: parseFloat(e.target.value) || 1 })}
                           className="w-full px-3 py-2 rounded-lg border border-[var(--border)] bg-white text-sm" data-testid="user-overtime-multiplier" />
                  </div>
                )}
              </div>
              <label className="flex items-start gap-2 text-sm col-span-2">
                <input type="checkbox" checked={!!form.shared_login} onChange={(e) => setForm({ ...form, shared_login: e.target.checked, ...(editing ? {} : { all_divisions: !e.target.checked }) })} className="accent-[var(--brand)] mt-0.5" data-testid="user-shared-login" />
                <span>Shared login (not a person)
                  <span className="block text-xs text-[var(--ink-3)]">Shared role logins are left out of "Attended by" / "Handled by" / "Assigned to" lists. Give each person their own login, promoters and partners included, so they can be picked.</span>
                </span>
              </label>
              {form.role !== "admin" && (
                <div className="col-span-2">
                  <label className="text-[11px] font-semibold uppercase tracking-wider text-[var(--ink-3)] block mb-1">{form.role_id ? "Other pages" : "Page access"}</label>
                  {form.role_id && (
                    <p className="text-xs text-[var(--ink-3)] mb-2" data-testid="ru-other-pages-help">
                      {form.screens_in_sets
                        ? "This person's screens now come from their Role and permission sets (Roles & Permissions → Screens), so there is nothing to tick here for them."
                        : "Leads, quotations, stock, finance and the other modules follow the Role and permission sets. These ticks only open the pages no Role covers."}
                    </p>
                  )}
                  <div className="grid grid-cols-2 gap-2">
                    {(form.role_id ? otherPages.filter((p) => !(form.screens_in_sets && isPersonScreen(p.id))) : pages).map((p) => (
                      <label key={p.id} className="flex items-center gap-2 px-3 py-2 rounded-lg border border-[var(--border)] cursor-pointer hover:bg-[var(--surface-2)] text-sm">
                        <input type="checkbox" checked={form.pages.includes(p.id)} onChange={() => togglePage(p.id)} className="accent-[var(--brand)]" />
                        {p.label}
                      </label>
                    ))}
                  </div>
                </div>
              )}
            </div>
            <div className="px-5 py-4 border-t flex flex-wrap justify-end gap-2">
              {editing && (
                <button type="button" className="mr-auto text-xs px-3 min-h-[36px] rounded-lg border border-[var(--danger)]/40 text-[var(--danger)] hover:bg-[var(--danger-soft)]"
                        onClick={() => signOutEverywhere(editing)} data-testid="ru-signout-everywhere"
                        title="For a lost phone or someone leaving: ends every sign-in of this person now">
                  Sign out everywhere
                </button>
              )}
              <button className="btn-ghost" onClick={() => setShow(false)}>Cancel</button>
              <button className="btn-primary disabled:opacity-60" onClick={save} disabled={saving} data-testid="ru-save">{saving ? "Saving…" : editing ? "Save" : "Create"}</button>
            </div>
          </div>
        </div>
      )}
    </>
  );
}
/** Company sign-in settings: how long a shared computer (ticked at sign-in) may sit unused before it signs out. */
function SignInSecurity() {
  const [hours, setHours] = useState("");
  const [saved, setSaved] = useState("");
  useEffect(() => {
    api.get("/admin/security-settings", { skipCache: true })
      .then(({ data }) => { setHours(String(data.idle_signout_hours)); setSaved(String(data.idle_signout_hours)); })
      .catch(() => {});
  }, []);
  const save = async () => {
    try {
      const { data } = await api.put("/admin/security-settings", { idle_signout_hours: Number(hours) });
      setSaved(String(data.idle_signout_hours));
      setHours(String(data.idle_signout_hours));
      toast.success("Saved");
    } catch (e) {
      toast.error(formatApiError(e.response?.data?.detail) || "Use a number of hours from 1 to 24");
    }
  };
  if (!saved) return null;
  return (
    <div className="mb-5 bg-[var(--surface)] border border-[var(--border)] rounded-2xl p-4 flex flex-wrap items-end gap-3" data-testid="signin-security">
      <div className="min-w-0 flex-1">
        <div className="font-heading font-semibold text-sm">Shared computers</div>
        <p className="text-xs text-[var(--ink-3)] mt-0.5">
          When someone ticks "This is a shared computer" at sign-in (the showroom counter PC), they are signed out after this
          long without use. Each person can see and sign out their devices from the account menu.
        </p>
      </div>
      <label className="text-xs text-[var(--ink-2)] flex items-center gap-2">
        Sign out after
        <input type="number" min={1} max={24} value={hours} onChange={(e) => setHours(e.target.value)}
               className="w-16 px-2 py-1.5 rounded-lg border border-[var(--border)] bg-white text-sm" data-testid="idle-hours" />
        hours
      </label>
      <button type="button" className="btn-primary text-sm disabled:opacity-50" disabled={hours === saved} onClick={save}>Save</button>
    </div>
  );
}

function F({ l, v, oc, t = "text", disabled, t2 }) {
  return (
    <div>
      <label className="text-[11px] font-semibold uppercase tracking-wider text-[var(--ink-3)] block mb-1">{l}</label>
      <input disabled={disabled} type={t} value={v} onChange={(e) => oc(e.target.value)} className="w-full px-3 py-2 rounded-lg border border-[var(--border)] bg-white text-sm outline-none focus:border-[var(--brand)] disabled:bg-[var(--surface-2)] disabled:text-[var(--ink-3)]" data-testid={t2} />
    </div>
  );
}
