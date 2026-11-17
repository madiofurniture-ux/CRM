import { useState } from "react";
import Topbar from "@/components/Topbar";
import api, { formatApiError } from "@/lib/api";
import { fmtDate, todayIST } from "@/lib/format";
import { toast } from "sonner";
import { Upload, FileSpreadsheet, AlertTriangle, CheckCircle2, UserPlus, Loader2, Copy, X } from "lucide-react";

/**
 * Admin screen: Staff import. Upload the Employee Data sheet (and add anyone who isn't on it), check what each person
 * turns into, then save: their details go on their account, the Role for their designation is made if the company has
 * none and given to them, and a new login is made for anyone without one. Helpers are never read. Nothing is saved
 * until "Save" is pressed. See backend/staff_import.py and docs/STAFF_IMPORT.md.
 */
const BASIS = {
  match: { label: "Account found", tone: "text-[var(--color-success,#0a8a4a)]" },
  likely: { label: "Possible match", tone: "text-amber-700" },
  ambiguous: { label: "Several possible", tone: "text-amber-700" },
  none: { label: "No account", tone: "text-[var(--ink-3)]" },
};
const ROLE_NOTE = {
  new: "New Role for a new login",
  assign: "Gets this Role",
  same: "Already has this Role",
  change: "Different Role today",
  admin: "Administrator: Role left alone",
  "no role for this designation": "No Role for this designation",
};

function AddPerson({ onAdd }) {
  const [f, setF] = useState({ name: "", designation: "Sales Executive", joining_date: todayIST() });
  const set = (k) => (e) => setF((p) => ({ ...p, [k]: e.target.value }));
  const add = () => {
    if (!f.name.trim()) { toast.error("Type the person's name"); return; }
    onAdd({ ...f, name: f.name.trim() });
    setF((p) => ({ ...p, name: "" }));
  };
  return (
    <div className="border border-[var(--border)] rounded-xl p-3 space-y-2" data-testid="staffimport-add">
      <div className="text-xs font-semibold text-[var(--ink-2)] flex items-center gap-1"><UserPlus size={13} /> Someone who isn't on the sheet</div>
      <div className="flex flex-wrap gap-2">
        <input value={f.name} onChange={set("name")} placeholder="Full name" aria-label="Name"
          className="flex-1 min-w-[11rem] px-2.5 py-1.5 text-sm border border-[var(--border)] rounded-lg" data-testid="staffimport-add-name" />
        <select value={f.designation} onChange={set("designation")} aria-label="Designation"
          className="px-2 py-1.5 text-sm border border-[var(--border)] rounded-lg bg-white" data-testid="staffimport-add-designation">
          {["Manager", "Sales Executive", "Finance Executive", "Accountant", "Receptionist", "Associate", "Watchman"]
            .map((d) => <option key={d}>{d}</option>)}
        </select>
        <label className="text-xs text-[var(--ink-3)] flex items-center gap-1.5">Joined
          <input type="date" value={f.joining_date} onChange={set("joining_date")}
            className="px-2 py-1.5 text-sm border border-[var(--border)] rounded-lg" data-testid="staffimport-add-joined" />
        </label>
        <button onClick={add} className="btn-ghost text-sm" data-testid="staffimport-add-button">Add to the list</button>
      </div>
    </div>
  );
}

export default function StaffImport() {
  const [file, setFile] = useState(null);
  const [extra, setExtra] = useState([]);
  const [preview, setPreview] = useState(null);
  const [picks, setPicks] = useState({});       // row index -> { user_id, apply, set_role, create_login }
  const [busy, setBusy] = useState(false);
  const [saved, setSaved] = useState(null);

  const runPreview = async (people = extra, f = file) => {
    if (!f && !people.length) { toast.error("Choose the sheet, or add a person"); return; }
    setBusy(true);
    setSaved(null);
    try {
      const form = new FormData();
      if (f) form.append("file", f);
      form.append("extra", JSON.stringify(people));
      const { data } = await api.post("/admin/staff-import/preview", form);
      setPreview(data);
      setPicks(Object.fromEntries(data.rows.map((r, i) => [i, { user_id: r.account.user_id, ...r.defaults }])));
    } catch (e) {
      toast.error(formatApiError(e.response?.data?.detail) || "Couldn't read that");
    } finally {
      setBusy(false);
    }
  };

  const addPerson = (p) => { const next = [...extra, p]; setExtra(next); runPreview(next); };
  const removePerson = (i) => { const next = extra.filter((_, j) => j !== i); setExtra(next); if (preview) runPreview(next); };
  const pick = (i, patch) => setPicks((p) => ({ ...p, [i]: { ...p[i], ...patch } }));

  const rows = preview?.rows || [];
  const chosen = rows.filter((_, i) => {
    const p = picks[i] || {};
    return (p.user_id && (p.apply || p.set_role)) || (!p.user_id && p.create_login);
  });

  const save = async () => {
    if (!chosen.length || busy) return;
    const logins = chosen.filter((r) => !(picks[rows.indexOf(r)] || {}).user_id).length;
    if (!window.confirm(`Save ${chosen.length} ${chosen.length === 1 ? "person" : "people"}`
      + (logins ? `, including ${logins} new login${logins === 1 ? "" : "s"}` : "") + "?")) return;
    setBusy(true);
    try {
      const body = rows.map((r, i) => {
        const p = picks[i] || {};
        return {
          name: r.name, designation: r.designation, employee_id: r.employee_id, birth_date: r.birth_date,
          joining_date: r.joining_date, blood_group: r.blood_group, documents: r.documents,
          user_id: p.user_id || "", apply: !!p.apply, set_role: !!p.set_role, create_login: !!p.create_login && !p.user_id,
        };
      });
      const { data } = await api.post("/admin/staff-import/apply", { rows: body });
      setSaved(data);
      setPreview(null);
      toast.success("Staff import saved");
    } catch (e) {
      toast.error(formatApiError(e.response?.data?.detail) || "Couldn't save");
    } finally {
      setBusy(false);
    }
  };

  const copyLogins = async () => {
    const text = saved.created.map((c) => `${c.name}\t${c.username}\t${c.temporary_password}`).join("\n");
    try { await navigator.clipboard.writeText(text); toast.success("Copied"); } catch { toast.error("Couldn't copy: select the text instead"); }
  };

  return (
    <>
      <Topbar title="Staff import" subtitle="Employee details and Roles, from the Employee Data sheet" />
      <div className="p-4 sm:p-6 space-y-5 max-w-6xl" data-testid="staffimport-page">
        <div className="bg-[var(--surface)] border border-[var(--border)] rounded-2xl p-4 space-y-3">
          <label className="flex flex-col items-center justify-center gap-1.5 p-5 border-2 border-dashed border-[var(--border)] rounded-xl cursor-pointer hover:border-[var(--brand)]">
            <Upload size={20} className="text-[var(--ink-3)]" />
            <span className="text-sm font-medium">{file ? file.name : "Choose the Employee Data sheet (.xlsx)"}</span>
            <span className="text-xs text-[var(--ink-3)] text-center">Helpers are skipped. Nothing is saved until you press Save below.</span>
            <input type="file" className="sr-only" data-testid="staffimport-file"
              accept=".xlsx,application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
              onChange={(e) => { const f = e.target.files?.[0] || null; setFile(f); setPreview(null); setSaved(null); }} />
          </label>
          <AddPerson onAdd={addPerson} />
          {extra.length > 0 && (
            <div className="flex flex-wrap gap-1.5" data-testid="staffimport-extra">
              {extra.map((p, i) => (
                <span key={`${p.name}-${i}`} className="inline-flex items-center gap-1 text-xs px-2 py-1 rounded-full bg-[var(--surface-2)]">
                  {p.name} · {p.designation} · joined {fmtDate(p.joining_date)}
                  <button onClick={() => removePerson(i)} aria-label={`Remove ${p.name}`}><X size={11} /></button>
                </span>
              ))}
            </div>
          )}
          <button onClick={() => runPreview()} disabled={busy || (!file && !extra.length)}
            className="btn-primary text-sm disabled:opacity-60" data-testid="staffimport-preview">
            {busy && !saved ? <Loader2 size={14} className="animate-spin" /> : <FileSpreadsheet size={14} />} Preview
          </button>
        </div>

        {preview && (
          <div className="bg-[var(--surface)] border border-[var(--border)] rounded-2xl p-4 space-y-3" data-testid="staffimport-preview-panel">
            <div className="text-sm text-[var(--ink-2)]">
              {rows.length} {rows.length === 1 ? "person" : "people"} found
              {preview.helpers_skipped ? `; ${preview.helpers_skipped} helper row${preview.helpers_skipped === 1 ? "" : "s"} skipped` : ""}.
              {preview.roles_to_create.length > 0 && (
                <span data-testid="staffimport-roles-new"> Roles that will be made: <b>{preview.roles_to_create.join(", ")}</b> (copied from the closest standard Role; change them in Roles &amp; Permissions).</span>
              )}
            </div>
            {preview.warnings.length > 0 && (
              <ul className="text-xs text-amber-800 bg-amber-50 rounded-lg p-2 space-y-0.5">
                {preview.warnings.map((w) => <li key={w} className="flex gap-1"><AlertTriangle size={12} className="shrink-0 mt-0.5" /> {w}</li>)}
              </ul>
            )}
            <div className="overflow-x-auto">
              <table className="w-full text-sm" data-testid="staffimport-table">
                <thead>
                  <tr className="text-left text-[11px] uppercase tracking-wider text-[var(--ink-3)]">
                    <th className="py-2 pr-3">Person</th><th className="pr-3">Details</th><th className="pr-3">Account</th>
                    <th className="pr-3">Role</th><th>Save</th>
                  </tr>
                </thead>
                <tbody>
                  {rows.map((r, i) => {
                    const p = picks[i] || {};
                    const basis = BASIS[r.account.status];
                    const hasAccount = !!p.user_id;
                    return (
                      <tr key={`${r.name}-${r.employee_id}-${i}`} className="border-t border-[var(--border-light)] align-top" data-testid={`staffimport-row-${i}`}>
                        <td className="py-2 pr-3">
                          <div className="font-medium">{r.name}</div>
                          <div className="text-xs text-[var(--ink-3)]">{r.designation}{r.employee_id ? ` · ${r.employee_id}` : ""}</div>
                          {r.warnings.map((w) => <div key={w} className="text-[11px] text-amber-700 max-w-[16rem]">{w}</div>)}
                        </td>
                        <td className="pr-3 text-xs text-[var(--ink-2)] whitespace-nowrap">
                          <div>Born {r.birth_date ? fmtDate(r.birth_date) : "—"}</div>
                          <div>Joined {r.joining_date ? fmtDate(r.joining_date) : "—"}</div>
                          <div>Blood {r.blood_group || "—"}</div>
                        </td>
                        <td className="pr-3 text-xs">
                          <div className={basis.tone}>{basis.label}</div>
                          {r.account.name && <div className="text-[var(--ink-2)]">{r.account.name} <span className="font-mono text-[var(--ink-3)]">@{r.account.username}</span></div>}
                          {r.account.status === "ambiguous" && (
                            <div className="text-[var(--ink-3)] max-w-[12rem]">
                              {r.account.candidates.length === 1
                                ? `${r.account.candidates[0]} could be more than one person on the sheet, so no account was chosen.`
                                : `Could be: ${r.account.candidates.join(", ")}.`} Pick the account on the right if you know it.
                            </div>
                          )}
                        </td>
                        <td className="pr-3 text-xs">
                          <div>{r.role.name || "—"}{r.role.name && !r.role.exists ? " (will be made)" : ""}</div>
                          <div className="text-[var(--ink-3)]">
                            {r.role.change === "change" ? `Has “${r.role.current}” today` : ROLE_NOTE[r.role.change] || ""}
                          </div>
                        </td>
                        <td className="text-xs space-y-1">
                          {hasAccount ? (
                            <>
                              <label className="flex items-center gap-1.5"><input type="checkbox" checked={!!p.apply} onChange={(e) => pick(i, { apply: e.target.checked })}
                                data-testid={`staffimport-apply-${i}`} /> Save details</label>
                              {r.role.name && r.role.change !== "admin" && (
                                <label className="flex items-center gap-1.5"><input type="checkbox" checked={!!p.set_role} onChange={(e) => pick(i, { set_role: e.target.checked })}
                                  data-testid={`staffimport-role-${i}`} /> {r.role.change === "change" ? "Change Role" : "Give Role"}</label>
                              )}
                            </>
                          ) : (
                            <label className={`flex items-center gap-1.5 ${r.role.name ? "" : "opacity-50"}`}>
                              <input type="checkbox" checked={!!p.create_login} disabled={!r.role.name}
                                onChange={(e) => pick(i, { create_login: e.target.checked })} data-testid={`staffimport-login-${i}`} /> Make a login
                            </label>
                          )}
                          {r.account.status === "ambiguous" && !hasAccount && <div className="text-[var(--ink-3)]">Left out unless you pick an account</div>}
                          {r.account.status !== "match" && (
                            <select value={p.user_id || ""} aria-label={`Account for ${r.name}`} data-testid={`staffimport-pick-${i}`}
                              className="block max-w-[11rem] px-1.5 py-1 border border-[var(--border)] rounded-md bg-white"
                              onChange={(e) => {
                                const acc = (preview.accounts || []).find((a) => a.id === e.target.value);
                                pick(i, acc
                                  ? { user_id: acc.id, apply: true, set_role: !acc.role && !acc.admin, create_login: false }
                                  : { user_id: "", apply: false, set_role: false, create_login: r.defaults.create_login });
                              }}>
                              <option value="">{r.account.status === "none" ? "Use an existing account…" : "Pick an account…"}</option>
                              {(preview.accounts || []).map((a) => <option key={a.id} value={a.id}>{a.name}{a.role ? ` (${a.role})` : ""}</option>)}
                            </select>
                          )}
                          {r.account.status === "likely" && !hasAccount && (
                            <button className="text-[var(--brand)] hover:underline" data-testid={`staffimport-use-${i}`}
                              onClick={() => pick(i, { user_id: r.account.user_id, apply: true, set_role: r.role.change !== "change", create_login: false })}>
                              It's {r.account.name}
                            </button>
                          )}
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
            <div className="flex flex-wrap items-center gap-3 pt-1">
              <button onClick={save} disabled={busy || !chosen.length} className="btn-primary text-sm disabled:opacity-60" data-testid="staffimport-save">
                {busy ? <Loader2 size={14} className="animate-spin" /> : <CheckCircle2 size={14} />} Save {chosen.length || ""}
              </button>
              <span className="text-xs text-[var(--ink-3)]">
                Existing accounts keep their password and name; a Role is only changed where you tick it. A new login gets a temporary password, shown once after saving.
              </span>
            </div>
          </div>
        )}

        {saved && (
          <div className="bg-[var(--surface)] border border-[var(--border)] rounded-2xl p-4 space-y-3" data-testid="staffimport-result">
            <div className="text-sm font-semibold flex items-center gap-1.5"><CheckCircle2 size={16} className="text-[var(--color-success,#0a8a4a)]" /> Saved</div>
            <ul className="text-sm text-[var(--ink-2)] space-y-0.5">
              <li>{saved.updated.length} account{saved.updated.length === 1 ? "" : "s"} updated{saved.roles_created.length ? `; Roles made: ${saved.roles_created.join(", ")}` : ""}.</li>
              {saved.skipped.map((s) => <li key={`${s.name}-${s.reason}`} className="text-xs text-[var(--ink-3)]">{s.name}: {s.reason}</li>)}
            </ul>
            {saved.created.length > 0 && (
              <div className="border border-amber-200 bg-amber-50 rounded-xl p-3 space-y-2" data-testid="staffimport-logins">
                <div className="text-sm font-semibold">New logins: give each person their temporary password now</div>
                <div className="text-xs text-amber-900">It is not shown again. They choose their own password when they first sign in.</div>
                <table className="text-sm"><tbody>
                  {saved.created.map((c) => (
                    <tr key={c.username}><td className="pr-4 py-0.5">{c.name}</td><td className="pr-4 font-mono">{c.username}</td>
                      <td className="pr-4 font-mono" data-testid={`staffimport-pw-${c.username}`}>{c.temporary_password}</td><td className="text-xs text-[var(--ink-3)]">{c.role}</td></tr>
                  ))}
                </tbody></table>
                <button onClick={copyLogins} className="btn-ghost text-xs"><Copy size={12} /> Copy</button>
              </div>
            )}
          </div>
        )}
      </div>
    </>
  );
}
