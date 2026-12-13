import { Plus, Trash2, ChevronUp, ChevronDown } from "lucide-react";

/**
 * The step and condition editors shared by Flows (Admin → Flows) and Approval processes: one step list with its
 * per-type fields, including Decision (if / else) branches that hold their own conditions and steps. See
 * backend/flows.py and docs/FLOWS.md.
 */
export const fieldCls = "px-2.5 py-1.5 rounded-[var(--radius-sm)] border border-[var(--color-border-strong,var(--color-border))] bg-[var(--color-surface)] text-sm outline-none focus:border-[var(--color-primary)]";
export const inputCls = `${fieldCls} w-full`;
export const labelCls = "block text-[11px] font-semibold uppercase tracking-wide text-[var(--color-text-muted)] mb-1";

const blankBranch = (n) => ({
  name: `Branch ${n}`, match: "all", conditions: [{ field: "stage", op: "equals", value: "" }],
  steps: [],
});

export const blankStep = (type) => ({
  create_task: { type, title: "Follow up on {record}", due_in_days: 1, priority: "Medium", assign_to: "owner" },
  alert_user: { type, user: "", message: "{record} needs your attention" },
  set_field: { type, field: "", value: "" },
  set_stage: { type, stage: "" },
  update_related: { type, related: "", field: "", value: "" },
  assign_owner: { type, mode: "user", user: "", users: [] },
  notify_customer: { type, event: "follow_up" },
  whatsapp_template: { type, template_id: "", values: [], skip_if_chatting: true },
  submit_for_approval: { type, process_id: "" },
  decision: { type, name: "", branches: [blankBranch(1)], else_steps: [] },
  wait: { type, days: 1 },
}[type]);

/** Field comparisons. `prefix` keeps the test ids the Flow editor has always had ("flow-cond-0", "flow-add-cond"). */
export function ConditionsEditor({ conditions, onChange, fields, operators, max, prefix = "flow" }) {
  const setCond = (i, patch) => onChange(conditions.map((c, j) => (j === i ? { ...c, ...patch } : c)));
  return (
    <div className="space-y-2">
      {conditions.map((c, i) => {
        const op = operators.find((o) => o.key === c.op);
        return (
          <div key={i} className="flex flex-wrap gap-2 items-center" data-testid={`${prefix}-cond-${i}`}>
            <select className={`${fieldCls} flex-1 min-w-[8rem]`} value={c.field} onChange={(e) => setCond(i, { field: e.target.value })} aria-label="Field">
              <option value="stage">Stage</option>
              {fields.map((f) => <option key={f.key} value={f.key}>{f.label}</option>)}
            </select>
            <select className={fieldCls} value={c.op} onChange={(e) => setCond(i, { op: e.target.value })} aria-label="Comparison">
              {operators.map((o) => <option key={o.key} value={o.key}>{o.label}</option>)}
            </select>
            {op?.needs_value !== false && (
              <input className={`${fieldCls} flex-1 min-w-[6rem]`} value={c.value} onChange={(e) => setCond(i, { value: e.target.value })} aria-label="Value" />
            )}
            <button type="button" aria-label="Remove condition" className="p-1.5 text-[var(--color-danger)]"
                    onClick={() => onChange(conditions.filter((_, j) => j !== i))}><Trash2 size={14} /></button>
          </div>
        );
      })}
      {conditions.length < max && (
        <button type="button" className="btn-ghost text-xs" data-testid={`${prefix}-add-cond`}
                onClick={() => onChange([...conditions, { field: fields[0]?.key || "stage", op: "equals", value: "" }])}>
          <Plus size={12} /> Add condition
        </button>
      )}
    </div>
  );
}

/**
 * An ordered list of steps. `types` = the step kinds on offer (a branch can't hold a wait or another Decision);
 * `min` = fewest steps (a flow needs one, a branch may be empty). `ctx` = { meta, ent, users, processes }.
 */
export function StepEditor({ steps, onChange, types, min = 0, max, ctx, prefix = "flow-step", addLabel = "Add step" }) {
  const setStep = (i, patch) => onChange(steps.map((s, j) => (j === i ? { ...s, ...patch } : s)));
  const move = (i, by) => {
    const j = i + by;
    if (j < 0 || j >= steps.length) return;
    const next = [...steps];
    [next[i], next[j]] = [next[j], next[i]];
    onChange(next);
  };
  const offered = ctx.meta.steps.filter((t) => types.includes(t.key));
  return (
    <>
      <ol className="space-y-2">
        {steps.map((s, i) => (
          <li key={i} className="rounded-[var(--radius-sm)] border border-[var(--color-border)] p-3 bg-[var(--color-surface)]" data-testid={`${prefix}-${i}`}>
            <div className="flex items-center gap-1 mb-2">
              <span className="text-xs font-mono text-[var(--color-text-muted)]">{i + 1}</span>
              <select className={`${fieldCls} flex-1 min-w-0`} value={s.type} onChange={(e) => onChange(steps.map((x, j) => (j === i ? blankStep(e.target.value) : x)))}
                      aria-label={`Step ${i + 1} type`}>
                {offered.map((t) => <option key={t.key} value={t.key}>{t.label}</option>)}
              </select>
              <button type="button" aria-label="Move up" className="p-1" onClick={() => move(i, -1)} disabled={i === 0}><ChevronUp size={14} /></button>
              <button type="button" aria-label="Move down" className="p-1" onClick={() => move(i, 1)} disabled={i === steps.length - 1}><ChevronDown size={14} /></button>
              <button type="button" aria-label="Remove step" className="p-1 text-[var(--color-danger)]" disabled={steps.length <= min}
                      onClick={() => onChange(steps.filter((_, j) => j !== i))}><Trash2 size={14} /></button>
            </div>
            <StepFields step={s} onChange={(patch) => setStep(i, patch)} ctx={ctx} prefix={`${prefix}-${i}`} />
          </li>
        ))}
      </ol>
      {steps.length < max && (
        <button type="button" className="btn-ghost text-xs mt-2" data-testid={`${prefix}-add`}
                onClick={() => onChange([...steps, blankStep(types.includes("create_task") ? "create_task" : types[0])])}>
          <Plus size={12} /> {addLabel}
        </button>
      )}
    </>
  );
}

function userOptions(users, value) {
  return (
    <>
      <option value="">Pick a person…</option>
      {users.map((u) => <option key={u.id} value={u.name}>{u.name}</option>)}
      {value && !users.some((u) => u.name === value) && <option value={value}>{value}</option>}
    </>
  );
}

function BranchEditor({ branch, onChange, onRemove, ctx, prefix }) {
  const { meta, ent } = ctx;
  return (
    <div className="rounded-[var(--radius-sm)] border border-dashed border-[var(--color-border)] p-2.5 space-y-2" data-testid={prefix}>
      <div className="flex items-center gap-2">
        <input className={`${fieldCls} flex-1`} value={branch.name} onChange={(e) => onChange({ name: e.target.value })} aria-label="Branch name" />
        {branch.conditions.length > 1 && (
          <select className={fieldCls} value={branch.match} onChange={(e) => onChange({ match: e.target.value })} aria-label="Match">
            <option value="all">All hold</option>
            <option value="any">Any holds</option>
          </select>
        )}
        <button type="button" aria-label="Remove branch" className="p-1 text-[var(--color-danger)]" onClick={onRemove}><Trash2 size={14} /></button>
      </div>
      <div className="text-[11px] font-semibold uppercase tracking-wide text-[var(--color-text-muted)]">If</div>
      <ConditionsEditor conditions={branch.conditions} onChange={(conditions) => onChange({ conditions })}
                        fields={ent?.fields || []} operators={meta.operators} max={meta.limits.conditions} prefix={`${prefix}-if`} />
      <div className="text-[11px] font-semibold uppercase tracking-wide text-[var(--color-text-muted)]">Then</div>
      <StepEditor steps={branch.steps} onChange={(steps) => onChange({ steps })} types={meta.branch_steps}
                  max={meta.limits.branch_steps} ctx={ctx} prefix={`${prefix}-step`} />
    </div>
  );
}

export function StepFields({ step, onChange, ctx, prefix = "step" }) {
  const { meta, ent, users, processes = [] } = ctx;
  const settable = (ent?.fields || []).filter((f) => f.settable);
  const userOpts = (v) => userOptions(users, v);
  if (step.type === "create_task") {
    return (
      <div className="grid gap-2 sm:grid-cols-4">
        <input className={`${inputCls} sm:col-span-4`} value={step.title} onChange={(e) => onChange({ title: e.target.value })} aria-label="Task title" />
        <label className="text-xs">Due in (days)
          <input type="number" min="0" className={inputCls} value={step.due_in_days} onChange={(e) => onChange({ due_in_days: parseInt(e.target.value, 10) || 0 })} />
        </label>
        <label className="text-xs">Priority
          <select className={inputCls} value={step.priority} onChange={(e) => onChange({ priority: e.target.value })}>
            {meta.priorities.map((p) => <option key={p}>{p}</option>)}
          </select>
        </label>
        <label className="text-xs sm:col-span-2">Assign to
          <select className={inputCls} value={step.assign_to} onChange={(e) => onChange({ assign_to: e.target.value })}>
            <option value="owner">The record's owner</option>
            <option value="actor">Whoever made the change</option>
            {userOpts(["owner", "actor"].includes(step.assign_to) ? "" : step.assign_to)}
          </select>
        </label>
      </div>
    );
  }
  if (step.type === "alert_user") {
    return (
      <div className="grid gap-2 sm:grid-cols-3">
        <select className={inputCls} value={step.user} onChange={(e) => onChange({ user: e.target.value })} aria-label="Who to alert">{userOpts(step.user)}</select>
        <input className={`${inputCls} sm:col-span-2`} value={step.message} onChange={(e) => onChange({ message: e.target.value })} aria-label="Alert message" />
        <p className="sm:col-span-3 text-xs text-[var(--color-text-muted)]">Arrives as a high-priority task due today in their task list.</p>
      </div>
    );
  }
  if (step.type === "set_field") {
    return (
      <div className="grid gap-2 sm:grid-cols-2">
        <select className={inputCls} value={step.field} onChange={(e) => onChange({ field: e.target.value })} aria-label="Field">
          <option value="">Pick a field…</option>
          {settable.map((f) => <option key={f.key} value={f.key}>{f.label}</option>)}
        </select>
        <input className={inputCls} value={step.value ?? ""} onChange={(e) => onChange({ value: e.target.value })} aria-label="New value" />
      </div>
    );
  }
  if (step.type === "set_stage") {
    return (
      <div className="space-y-1">
        <select className={inputCls} value={step.stage} onChange={(e) => onChange({ stage: e.target.value })} aria-label="Stage to move to" data-testid={`${prefix}-stage`}>
          <option value="">Pick a stage…</option>
          {(ent?.stages || []).map((s) => <option key={s.key} value={s.key}>{s.label}</option>)}
        </select>
        <p className="text-xs text-[var(--color-text-muted)]">Follows the stage rules: a move your Workflow doesn't allow, or one that needs a reason or a field first, is skipped and noted in the run log.</p>
      </div>
    );
  }
  if (step.type === "update_related") {
    const rels = ent?.related || [];
    const rel = rels.find((r) => r.key === step.related);
    return rels.length === 0 ? (
      <p className="text-xs text-[var(--color-text-muted)]">This kind of record isn't linked to a customer, project or lead.</p>
    ) : (
      <div className="grid gap-2 sm:grid-cols-3">
        <select className={inputCls} value={step.related} onChange={(e) => onChange({ related: e.target.value, field: "", value: "" })} aria-label="Related record" data-testid={`${prefix}-related`}>
          <option value="">Which related record…</option>
          {rels.map((r) => <option key={r.key} value={r.key}>The {r.label.toLowerCase()} it is linked to</option>)}
        </select>
        <select className={inputCls} value={step.field} onChange={(e) => onChange({ field: e.target.value })} aria-label="Field to set" disabled={!rel}>
          <option value="">Pick a field…</option>
          {(rel?.fields || []).map((f) => <option key={f.key} value={f.key}>{f.label}</option>)}
        </select>
        <input className={inputCls} value={step.value ?? ""} onChange={(e) => onChange({ value: e.target.value })} aria-label="New value" disabled={!rel} />
      </div>
    );
  }
  if (step.type === "assign_owner") {
    const mode = step.mode || "user";
    const pool = step.users || [];
    return (
      <div className="space-y-2">
        <select className={inputCls} value={mode} onChange={(e) => onChange({ mode: e.target.value })} aria-label="How to choose the owner" data-testid={`${prefix}-mode`}>
          {(meta.assign_modes || [{ key: "user", label: "One person" }]).map((m) => <option key={m.key} value={m.key}>{m.label}</option>)}
        </select>
        {mode === "user" ? (
          <select className={inputCls} value={step.user || ""} onChange={(e) => onChange({ user: e.target.value })} aria-label="New owner">{userOpts(step.user)}</select>
        ) : (
          <div className="rounded-[var(--radius-sm)] border border-[var(--color-border)] p-2 max-h-40 overflow-y-auto grid sm:grid-cols-2 gap-1" data-testid={`${prefix}-pool`}>
            {users.map((u) => (
              <label key={u.id} className="text-xs flex items-center gap-1.5">
                <input type="checkbox" checked={pool.includes(u.name)}
                       onChange={(e) => onChange({ users: e.target.checked ? [...pool, u.name] : pool.filter((n) => n !== u.name) })} />
                {u.name}
              </label>
            ))}
            <p className="sm:col-span-2 text-xs text-[var(--color-text-muted)]">Each new record goes to the next person in turn. Pick at least two. People whose login is switched off are passed over.</p>
          </div>
        )}
      </div>
    );
  }
  if (step.type === "notify_customer") {
    return (
      <select className={inputCls} value={step.event} onChange={(e) => onChange({ event: e.target.value })} aria-label="Message template">
        {meta.message_templates.map((t) => <option key={t} value={t}>{t.replace(/_/g, " ")}</option>)}
      </select>
    );
  }
  if (step.type === "whatsapp_template") {
    const tpls = meta.wa_templates || [];
    const tpl = tpls.find((t) => t.id === step.template_id);
    const vals = step.values || [];
    if (!tpls.length) {
      return <p className="text-xs text-[var(--color-text-muted)]">No approved WhatsApp template yet. Add one under WhatsApp Campaigns → Templates; once Meta approves it, it shows here.</p>;
    }
    return (
      <div className="space-y-2" data-testid={`${prefix}-wa`}>
        <select className={inputCls} value={step.template_id} aria-label="WhatsApp template" data-testid={`${prefix}-wa-template`}
                onChange={(e) => { const t = tpls.find((x) => x.id === e.target.value); onChange({ template_id: e.target.value, values: Array.from({ length: t?.params || 0 }, (_, i) => vals[i] || (i === 0 ? "{name}" : "")) }); }}>
          <option value="">Pick an approved template…</option>
          {tpls.map((t) => <option key={t.id} value={t.id}>{t.name} ({t.category ? t.category.toLowerCase() : "template"})</option>)}
        </select>
        {tpl && <p className="text-xs whitespace-pre-wrap rounded-[var(--radius-sm)] bg-[var(--color-surface-2,var(--color-surface))] p-2 text-[var(--color-text-muted)]">{tpl.body}</p>}
        {tpl && Array.from({ length: tpl.params }, (_, i) => (
          <label key={i} className="text-xs flex items-center gap-2">{`{{${i + 1}}}`}
            <input className={`${fieldCls} flex-1`} value={vals[i] || ""} placeholder="{name}, {stage} or fixed words"
                   onChange={(e) => { const next = Array.from({ length: tpl.params }, (_, j) => vals[j] || ""); next[i] = e.target.value; onChange({ values: next }); }} />
          </label>
        ))}
        <label className="text-xs flex items-center gap-2">
          <input type="checkbox" checked={step.skip_if_chatting !== false} onChange={(e) => onChange({ skip_if_chatting: e.target.checked })} />
          Skip when they wrote to us in the last 24 hours (a person answers them instead)
        </label>
        <p className="text-xs text-[var(--color-text-muted)]">Marketing templates skip anyone who replied STOP. Meta charges for each template message it delivers.</p>
      </div>
    );
  }
  if (step.type === "submit_for_approval") {
    const options = processes.filter((p) => p.entity === ctx.ent?.entity);
    return (
      <div className="space-y-1">
        <select className={inputCls} value={step.process_id} onChange={(e) => onChange({ process_id: e.target.value })} aria-label="Approval process" data-testid={`${prefix}-process`}>
          <option value="">Pick an approval process…</option>
          {options.map((p) => <option key={p.id} value={p.id}>{p.name}{p.active ? "" : " (off)"}</option>)}
        </select>
        <p className="text-xs text-[var(--color-text-muted)]">
          {options.length ? "The flow carries on after sending it; the process's own actions run when it is decided."
            : "No approval process for this kind of record yet. Make one on the Approval processes tab."}
        </p>
      </div>
    );
  }
  if (step.type === "decision") {
    const setBranch = (i, patch) => onChange({ branches: step.branches.map((b, j) => (j === i ? { ...b, ...patch } : b)) });
    return (
      <div className="space-y-2" data-testid={`${prefix}-decision`}>
        <input className={inputCls} value={step.name || ""} onChange={(e) => onChange({ name: e.target.value })} placeholder="Name this decision (optional)" aria-label="Decision name" />
        {step.branches.map((b, i) => (
          <BranchEditor key={i} branch={b} ctx={ctx} prefix={`${prefix}-branch-${i}`}
                        onChange={(patch) => setBranch(i, patch)}
                        onRemove={() => onChange({ branches: step.branches.filter((_, j) => j !== i) })} />
        ))}
        {step.branches.length < meta.limits.branches && (
          <button type="button" className="btn-ghost text-xs" data-testid={`${prefix}-add-branch`}
                  onClick={() => onChange({ branches: [...step.branches, blankBranch(step.branches.length + 1)] })}>
            <Plus size={12} /> Add branch
          </button>
        )}
        <div className="rounded-[var(--radius-sm)] border border-dashed border-[var(--color-border)] p-2.5">
          <div className="text-[11px] font-semibold uppercase tracking-wide text-[var(--color-text-muted)] mb-1.5">Otherwise (when no branch fits)</div>
          <StepEditor steps={step.else_steps || []} onChange={(else_steps) => onChange({ else_steps })} types={meta.branch_steps}
                      max={meta.limits.branch_steps} ctx={ctx} prefix={`${prefix}-else`} />
        </div>
      </div>
    );
  }
  if (step.type === "wait") {
    return (
      <label className="text-xs flex items-center gap-2">Wait
        <input type="number" min="1" max={meta.limits.wait_days} className={`${fieldCls} w-24`} value={step.days}
               onChange={(e) => onChange({ days: parseInt(e.target.value, 10) || 1 })} /> days, then carry on with the next step
      </label>
    );
  }
  return null;
}
