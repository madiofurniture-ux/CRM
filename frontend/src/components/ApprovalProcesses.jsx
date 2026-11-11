import { useEffect, useMemo, useState } from "react";
import api, { formatApiError } from "@/lib/api";
import { toast } from "sonner";
import { Plus, Trash2, ChevronUp, ChevronDown, Save, Edit2, X, ShieldCheck } from "lucide-react";
import { fieldCls, inputCls, labelCls, ConditionsEditor, StepEditor } from "@/components/FlowSteps";

/**
 * Admin: Approval processes (Flows → Approval processes). A process is a chain of up to five approval steps for one
 * kind of record, with entry conditions and the actions that run when it is approved or rejected. People send a
 * record through it from the record's page; the approvers decide in "Items to Approve". See backend/approvals.py
 * and docs/APPROVALS.md.
 */
const blankProcess = (entity = "quote") => ({
  name: "", description: "", entity, active: true, conditions: [], match: "all",
  steps: [{ name: "Manager", approver: { type: "admin" } }],
  on_approve: [], on_reject: [], allow_recall: true,
});

export default function ApprovalProcesses({ processes, setProcesses, flowMeta, users }) {
  const [meta, setMeta] = useState(null);
  const [editing, setEditing] = useState(null);

  useEffect(() => {
    api.get("/approval-processes/meta", { skipCache: true }).then(({ data }) => setMeta(data)).catch(() => setMeta(null));
  }, []);

  const toggle = async (p) => {
    try {
      const { data } = await api.post(`/approval-processes/${p.id}/toggle`, { active: !p.active });
      setProcesses((ps) => ps.map((x) => (x.id === p.id ? data : x)));
      toast.success(data.active ? "Approval process switched on" : "Approval process switched off");
    } catch (e) { toast.error(formatApiError(e.response?.data?.detail) || "Couldn't change it"); }
  };
  const remove = async (p) => {
    if (!window.confirm(`Delete "${p.name}"? Requests already sent through it carry on and finish as planned.`)) return;
    try {
      await api.delete(`/approval-processes/${p.id}`);
      setProcesses((ps) => ps.filter((x) => x.id !== p.id));
      toast.success("Approval process deleted");
    } catch (e) { toast.error(formatApiError(e.response?.data?.detail) || "Couldn't delete it"); }
  };

  if (!meta) return <div className="text-sm text-[var(--color-text-muted)]">Loading…</div>;
  return (
    <div className="space-y-3" data-testid="approval-processes">
      <div className="flex items-start gap-3">
        <p className="text-sm text-[var(--color-text-muted)] flex-1">
          A record is sent for approval from its own page. Each step names who decides; when the last step approves (or any step rejects)
          the actions you set here run. Approvers see their requests under “Items to Approve” and in their Daily Planner.
        </p>
        <button type="button" className="btn-primary shrink-0" onClick={() => setEditing(blankProcess())} data-testid="approval-process-new">
          <Plus size={14} /> New approval process
        </button>
      </div>
      {processes.length === 0 && (
        <div className="rounded-[var(--radius-lg)] border border-dashed border-[var(--color-border)] p-5 bg-[var(--color-surface)] text-sm text-[var(--color-text-muted)]">
          No approval processes yet. For example: a quotation over ₹5,00,000 needs the sales manager, then an administrator.
        </div>
      )}
      <ul className="grid gap-3 md:grid-cols-2">
        {processes.map((p) => (
          <li key={p.id} className="rounded-[var(--radius-lg)] border border-[var(--color-border)] bg-[var(--color-surface)] p-4" data-testid={`approval-process-${p.id}`}>
            <div className="flex items-start gap-3">
              <ShieldCheck size={16} className="mt-0.5 text-[var(--color-text-muted)]" />
              <div className="flex-1 min-w-0">
                <div className="font-semibold truncate">{p.name}</div>
                <div className="text-sm text-[var(--color-text-muted)]">{p.summary}</div>
                {p.description && <div className="text-xs text-[var(--color-text-muted)] mt-1">{p.description}</div>}
                <div className="text-xs text-[var(--color-text-muted)] mt-2">{p.request_count || 0} sent</div>
              </div>
              <label className="flex items-center gap-1.5 text-xs shrink-0 cursor-pointer">
                <input type="checkbox" checked={!!p.active} onChange={() => toggle(p)} aria-label={`${p.name} on or off`} data-testid={`approval-process-toggle-${p.id}`} />
                {p.active ? "On" : "Off"}
              </label>
            </div>
            <div className="flex gap-2 mt-3">
              <button type="button" className="btn-ghost text-xs" onClick={() => setEditing(p)} data-testid={`approval-process-edit-${p.id}`}><Edit2 size={12} /> Edit</button>
              <button type="button" className="btn-ghost text-xs text-[var(--color-danger)]" onClick={() => remove(p)}><Trash2 size={12} /> Delete</button>
            </div>
          </li>
        ))}
      </ul>
      {editing && (
        <ProcessEditor initial={editing} meta={meta} flowMeta={flowMeta} users={users} processes={processes}
                       onClose={() => setEditing(null)}
                       onSaved={(saved) => {
                         setProcesses((ps) => (ps.some((x) => x.id === saved.id) ? ps.map((x) => (x.id === saved.id ? saved : x)) : [saved, ...ps]));
                         setEditing(null);
                       }} />
      )}
    </div>
  );
}

function ProcessEditor({ initial, meta, flowMeta, users, processes, onClose, onSaved }) {
  const [draft, setDraft] = useState(() => JSON.parse(JSON.stringify(initial)));
  const [saving, setSaving] = useState(false);
  const ent = useMemo(() => flowMeta.entities.find((e) => e.entity === draft.entity) || flowMeta.entities[0], [flowMeta, draft.entity]);
  const ctx = { meta: flowMeta, ent, users, processes };
  const actionTypes = meta.action_types.map((t) => t.key);
  const set = (patch) => setDraft((d) => ({ ...d, ...patch }));
  const setStep = (i, patch) => set({ steps: draft.steps.map((s, j) => (j === i ? { ...s, ...patch } : s)) });
  const setApprover = (i, patch) => setStep(i, { approver: { ...draft.steps[i].approver, ...patch } });
  const move = (i, by) => {
    const j = i + by;
    if (j < 0 || j >= draft.steps.length) return;
    const steps = [...draft.steps];
    [steps[i], steps[j]] = [steps[j], steps[i]];
    set({ steps });
  };

  const save = async () => {
    if (saving) return;
    setSaving(true);
    try {
      const { data } = draft.id ? await api.put(`/approval-processes/${draft.id}`, draft) : await api.post("/approval-processes", draft);
      toast.success(draft.id ? "Approval process saved" : "Approval process created");
      onSaved(data);
    } catch (e) {
      toast.error(formatApiError(e.response?.data?.detail) || "Couldn't save it");
    } finally { setSaving(false); }
  };

  return (
    <div className="fixed inset-0 bg-black/40 z-50 flex justify-end" onClick={onClose}>
      <div className="bg-[var(--color-surface)] w-full max-w-2xl h-full overflow-y-auto shadow-xl" onClick={(e) => e.stopPropagation()}
           role="dialog" aria-label={draft.id ? "Edit approval process" : "New approval process"} data-testid="approval-process-editor">
        <div className="sticky top-0 z-10 flex items-center justify-between px-5 py-3 border-b border-[var(--color-border)] bg-[var(--color-surface)]">
          <h2 className="font-semibold">{draft.id ? "Edit approval process" : "New approval process"}</h2>
          <button type="button" onClick={onClose} aria-label="Close" className="p-1.5 rounded hover:bg-[var(--color-surface-muted)]"><X size={16} /></button>
        </div>
        <div className="p-5 space-y-5">
          <section className="grid gap-3 sm:grid-cols-2">
            <div className="sm:col-span-2">
              <label className={labelCls} htmlFor="ap-name">Name</label>
              <input id="ap-name" className={inputCls} value={draft.name} onChange={(e) => set({ name: e.target.value })}
                     placeholder="e.g. Large quotation sign-off" data-testid="approval-process-name" />
            </div>
            <div>
              <label className={labelCls} htmlFor="ap-entity">Approves</label>
              <select id="ap-entity" className={inputCls} value={draft.entity} disabled={!!draft.id}
                      onChange={(e) => setDraft({ ...blankProcess(e.target.value), name: draft.name, description: draft.description })}
                      data-testid="approval-process-entity">
                {meta.entities.map((e) => <option key={e.key} value={e.key}>{e.singular}</option>)}
              </select>
            </div>
            <div>
              <label className={labelCls} htmlFor="ap-desc">Notes (optional)</label>
              <input id="ap-desc" className={inputCls} value={draft.description || ""} onChange={(e) => set({ description: e.target.value })} />
            </div>
          </section>

          <section>
            <div className="flex items-center justify-between mb-2">
              <h3 className="font-semibold text-sm">1. Can be sent only if <span className="font-normal text-[var(--color-text-muted)]">(optional)</span></h3>
              {draft.conditions.length > 1 && (
                <select className={fieldCls} value={draft.match} onChange={(e) => set({ match: e.target.value })} aria-label="Match">
                  <option value="all">All conditions hold</option>
                  <option value="any">Any condition holds</option>
                </select>
              )}
            </div>
            <ConditionsEditor conditions={draft.conditions} onChange={(conditions) => set({ conditions })} fields={ent?.fields || []}
                              operators={flowMeta.operators} max={flowMeta.limits.conditions} prefix="ap" />
          </section>

          <section>
            <h3 className="font-semibold text-sm mb-2">2. Who approves, in order</h3>
            <ol className="space-y-2">
              {draft.steps.map((s, i) => (
                <li key={i} className="rounded-[var(--radius-sm)] border border-[var(--color-border)] p-3 space-y-2" data-testid={`approval-step-${i}`}>
                  <div className="flex items-center gap-1">
                    <span className="text-xs font-mono text-[var(--color-text-muted)]">{i + 1}</span>
                    <input className={`${fieldCls} flex-1 min-w-0`} value={s.name} onChange={(e) => setStep(i, { name: e.target.value })} aria-label="Step name" />
                    <button type="button" aria-label="Move up" className="p-1" onClick={() => move(i, -1)} disabled={i === 0}><ChevronUp size={14} /></button>
                    <button type="button" aria-label="Move down" className="p-1" onClick={() => move(i, 1)} disabled={i === draft.steps.length - 1}><ChevronDown size={14} /></button>
                    <button type="button" aria-label="Remove step" className="p-1 text-[var(--color-danger)]" disabled={draft.steps.length === 1}
                            onClick={() => set({ steps: draft.steps.filter((_, j) => j !== i) })}><Trash2 size={14} /></button>
                  </div>
                  <div className="grid gap-2 sm:grid-cols-2">
                    <select className={inputCls} value={s.approver.type} aria-label="Who approves" data-testid={`approval-step-${i}-type`}
                            onChange={(e) => setStep(i, { approver: { type: e.target.value } })}>
                      {meta.approver_types.filter((t) => t.key !== "owner_manager" || ent?.owner_field).map((t) => <option key={t.key} value={t.key}>{t.label}</option>)}
                    </select>
                    {s.approver.type === "user" && (
                      <select className={inputCls} value={s.approver.user || ""} onChange={(e) => setApprover(i, { user: e.target.value })} aria-label="Person" data-testid={`approval-step-${i}-user`}>
                        <option value="">Pick a person…</option>
                        {users.map((u) => <option key={u.id} value={u.name}>{u.name}</option>)}
                      </select>
                    )}
                    {s.approver.type === "role" && (
                      <select className={inputCls} value={s.approver.role_id || ""} onChange={(e) => setApprover(i, { role_id: e.target.value })} aria-label="Role" data-testid={`approval-step-${i}-role`}>
                        <option value="">Pick a Role…</option>
                        {meta.roles.map((r) => <option key={r.id} value={r.id}>{r.name}</option>)}
                      </select>
                    )}
                  </div>
                </li>
              ))}
            </ol>
            {draft.steps.length < meta.limits.steps && (
              <button type="button" className="btn-ghost text-xs mt-2" data-testid="approval-add-step"
                      onClick={() => set({ steps: [...draft.steps, { name: `Step ${draft.steps.length + 1}`, approver: { type: "admin" } }] })}>
                <Plus size={12} /> Add approval step
              </button>
            )}
            <p className="text-xs text-[var(--color-text-muted)] mt-2">
              If no one can be found for a step (for example a manager that isn't set), the administrators are asked, and the request says so.
              Any administrator can decide any step.
            </p>
          </section>

          <section>
            <h3 className="font-semibold text-sm mb-2">3. When it is approved, then</h3>
            <StepEditor steps={draft.on_approve} onChange={(on_approve) => set({ on_approve })} types={actionTypes}
                        max={meta.limits.actions} ctx={ctx} prefix="approval-approve" addLabel="Add action" />
          </section>
          <section>
            <h3 className="font-semibold text-sm mb-2">4. When it is rejected, then</h3>
            <StepEditor steps={draft.on_reject} onChange={(on_reject) => set({ on_reject })} types={actionTypes}
                        max={meta.limits.actions} ctx={ctx} prefix="approval-reject" addLabel="Add action" />
          </section>
          <label className="flex items-center gap-2 text-sm">
            <input type="checkbox" checked={draft.allow_recall !== false} onChange={(e) => set({ allow_recall: e.target.checked })} />
            The person who sent it can take it back while it is waiting
          </label>
        </div>
        <div className="sticky bottom-0 flex items-center justify-between gap-2 px-5 py-3 border-t border-[var(--color-border)] bg-[var(--color-surface)]">
          <label className="flex items-center gap-2 text-sm">
            <input type="checkbox" checked={draft.active !== false} onChange={(e) => set({ active: e.target.checked })} /> Switched on
          </label>
          <div className="flex gap-2">
            <button type="button" className="btn-ghost" onClick={onClose}>Cancel</button>
            <button type="button" className="btn-primary disabled:opacity-60" onClick={save} disabled={saving} data-testid="approval-process-save">
              <Save size={14} /> {saving ? "Saving…" : "Save"}
            </button>
          </div>
        </div>
      </div>
    </div>
  );
}
