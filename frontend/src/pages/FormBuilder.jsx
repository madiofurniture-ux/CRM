import { useCallback, useEffect, useMemo, useState } from "react";
import { toast } from "sonner";
import Topbar from "@/components/Topbar";
import Button from "@/components/ui/Button";
import Alert from "@/components/ui/Alert";
import DynamicForm from "@/components/forms/DynamicForm";
import api, { formatApiError } from "@/lib/api";
import { initialValues, moveItem } from "@/lib/forms";

const DIVISIONS = ["", "Furniture", "D&W", "MAP"];
const OPS = [["eq", "is"], ["ne", "is not"], ["in", "is one of"], ["nonblank", "has a value"], ["blank", "is empty"]];
const input = "px-2 py-1.5 rounded-md border border-[var(--color-border)] bg-[var(--color-surface)] text-sm";

const newField = (c, section) => ({ key: c.key, source: "builtin", label: c.label, help: "", type: c.type, quick: false, detail: true,
  required: c.required_by_model, section, order: 0, default: c.default ?? null, options: [], readonly: false, enabled: true,
  visible_roles: [], edit_roles: [], show_if: null, required_if: null });
const newCustom = (d, section) => ({ key: `custom:${d.key}`, source: "custom", label: d.label, help: "", type: d.type === "select" ? "select" : d.type,
  quick: false, detail: true, required: false, section, order: 0, default: null, options: [], readonly: false, enabled: true,
  visible_roles: [], edit_roles: [], show_if: null, required_if: null });

function Condition({ label, value, fields, onChange }) {
  const cond = value || { field: "", op: "eq", value: "" };
  const set = (patch) => onChange(patch.field === "" ? null : { ...cond, ...patch });
  return (
    <div className="flex flex-wrap items-center gap-2 text-sm">
      <span className="w-24 text-[var(--color-text-muted)]">{label}</span>
      <select aria-label={`${label}: field`} className={input} value={cond.field} onChange={(e) => set({ field: e.target.value })}>
        <option value="">Always</option>
        {fields.map((f) => <option key={f.key} value={f.key}>{f.label}</option>)}
      </select>
      {value && (
        <>
          <select aria-label={`${label}: test`} className={input} value={cond.op} onChange={(e) => set({ op: e.target.value, value: e.target.value === "in" ? [] : "" })}>
            {OPS.map(([o, t]) => <option key={o} value={o}>{t}</option>)}
          </select>
          {["eq", "ne", "in"].includes(cond.op) && (
            <input aria-label={`${label}: value`} className={input} placeholder={cond.op === "in" ? "a, b, c" : "value"}
                   value={Array.isArray(cond.value) ? cond.value.join(", ") : cond.value ?? ""}
                   onChange={(e) => set({ value: cond.op === "in" ? e.target.value.split(",").map((x) => x.trim()).filter(Boolean) : e.target.value })} />
          )}
        </>
      )}
    </div>
  );
}

function Roles({ label, roles, value, onChange }) {
  return (
    <fieldset className="text-sm">
      <legend className="text-[var(--color-text-muted)]">{label} <span className="text-xs">(none ticked = everyone)</span></legend>
      <div className="flex flex-wrap gap-3">
        {roles.map((r) => (
          <label key={r.id} className="flex items-center gap-1.5">
            <input type="checkbox" checked={value.includes(r.id)} onChange={(e) => onChange(e.target.checked ? [...value, r.id] : value.filter((x) => x !== r.id))} />{r.name}
          </label>
        ))}
        {!roles.length && <span className="text-xs text-[var(--color-text-muted)]">No Roles defined.</span>}
      </div>
    </fieldset>
  );
}

export default function FormBuilder() {
  const [modules, setModules] = useState([]);
  const [module, setModule] = useState("lead");
  const [division, setDivision] = useState("");
  const [info, setInfo] = useState(null);
  const [cfg, setCfg] = useState(null);
  const [roles, setRoles] = useState([]);
  const [open, setOpen] = useState(null);
  const [busy, setBusy] = useState(false);
  const [dirty, setDirty] = useState(false);
  const [error, setError] = useState("");

  const load = useCallback(async () => {
    setError("");
    try {
      const { data } = await api.get(`/forms/${module}/admin?division=${encodeURIComponent(division)}`, { skipCache: true });
      setInfo(data);
      setCfg(JSON.parse(JSON.stringify((data.draft || data.published || { config: data.default }).config)));
      setDirty(false);
    } catch (e) { setError(formatApiError(e.response?.data?.detail) || "Could not load"); }
  }, [module, division]);

  useEffect(() => { api.get("/forms/modules").then(({ data }) => setModules(data)).catch(() => {}); api.get("/roles").then(({ data }) => setRoles(data.filter((r) => r.kind !== "permission_set"))).catch(() => {}); }, []);
  useEffect(() => { load(); }, [load]);

  const edit = (fn) => { setCfg((c) => { const n = JSON.parse(JSON.stringify(c)); fn(n); return n; }); setDirty(true); };
  const patch = (i, p) => edit((c) => Object.assign(c.fields[i], p));
  const withOrder = (c) => ({ ...c, sections: c.sections.map((s, i) => ({ ...s, order: i })), fields: c.fields.map((f, i) => ({ ...f, order: i })) });

  const run = async (fn, ok) => {
    if (busy) return;
    setBusy(true); setError("");
    try { await fn(); toast.success(ok); await load(); } catch (e) { setError(formatApiError(e.response?.data?.detail) || "Failed"); } finally { setBusy(false); }
  };
  const saveDraft = () => run(() => api.put(`/forms/${module}/draft`, { division, config: withOrder(cfg) }), "Draft saved");
  const publish = () => run(async () => { await api.put(`/forms/${module}/draft`, { division, config: withOrder(cfg) }); await api.post(`/forms/${module}/publish?division=${encodeURIComponent(division)}`); }, "Published");
  const discard = () => run(() => api.delete(`/forms/${module}/draft?division=${encodeURIComponent(division)}`), "Draft discarded");
  const restore = (v) => run(() => api.post(`/forms/${module}/restore?version=${v}&division=${encodeURIComponent(division)}`), `Version ${v} copied into the draft — publish to make it live`);

  const present = useMemo(() => new Set((cfg?.fields || []).map((f) => f.key)), [cfg]);
  const preview = useCallback((mode) => (cfg?.fields || [])
    .filter((f) => f.enabled && (mode === "quick" ? f.quick || f.auto : f.detail || f.quick))
    .map((f) => ({ ...f, editable: !f.readonly, hidden: mode === "quick" && !f.quick })), [cfg]);

  if (!cfg) return <><Topbar title="Form Builder" />{error ? <div className="p-6"><Alert tone="danger">{error}</Alert></div> : <p className="p-6 text-sm" role="status">Loading…</p>}</>;
  const fields = cfg.fields;
  const addable = [...info.catalog.filter((c) => !present.has(c.key)).map((c) => ({ id: c.key, label: c.label, make: () => newField(c, cfg.sections[0]?.id)})),
    ...info.custom_fields.filter((d) => !present.has(`custom:${d.key}`)).map((d) => ({ id: `custom:${d.key}`, label: `${d.label} (custom)`, make: () => newCustom(d, cfg.sections[0]?.id) }))];

  return (
    <>
      <Topbar title="Form Builder" subtitle="Arrange Quick Add and Detailed Edit. Rules are enforced on the server when you publish." />
      <div className="p-4 sm:p-6 space-y-5 max-w-5xl">
        <div className="flex flex-wrap items-end gap-3">
          <label className="text-sm">Module<select className={`${input} block mt-1`} value={module} onChange={(e) => setModule(e.target.value)}>
            {(modules.length ? modules : [{ module: "lead", label: "Leads" }]).map((m) => <option key={m.module} value={m.module}>{m.label}</option>)}</select></label>
          <label className="text-sm">Division<select className={`${input} block mt-1`} value={division} onChange={(e) => setDivision(e.target.value)}>
            {DIVISIONS.map((d) => <option key={d} value={d}>{d || "All divisions"}</option>)}</select></label>
          <p className="text-sm text-[var(--color-text-muted)]">
            {info.published ? `Live: version ${info.published.version}` : "Nothing published — the built-in form is in use."}{info.draft ? " · unpublished draft" : ""}{dirty ? " · unsaved changes" : ""}
          </p>
        </div>
        {error && <Alert tone="danger">{error}</Alert>}
        <Alert tone="info">Who can see a field here only changes the screens. Protected data (stage, owner, links, prices, margins) cannot be added to a form.</Alert>

        <section aria-labelledby="fb-sections">
          <h2 id="fb-sections" className="font-heading font-semibold mb-2">Sections</h2>
          <ul className="space-y-2">
            {cfg.sections.map((s, i) => (
              <li key={s.id} className="flex items-center gap-2">
                <input aria-label={`Section ${i + 1} name`} className={`${input} flex-1`} value={s.label} onChange={(e) => edit((c) => { c.sections[i].label = e.target.value; })} />
                <Button size="sm" variant="secondary" aria-label={`Move section ${s.label} up`} disabled={i === 0} onClick={() => edit((c) => { c.sections = moveItem(c.sections, i, -1); })}>↑</Button>
                <Button size="sm" variant="secondary" aria-label={`Move section ${s.label} down`} disabled={i === cfg.sections.length - 1} onClick={() => edit((c) => { c.sections = moveItem(c.sections, i, 1); })}>↓</Button>
              </li>
            ))}
          </ul>
          <Button size="sm" variant="secondary" className="mt-2" onClick={() => edit((c) => { c.sections.push({ id: `s${Date.now().toString(36)}`, label: "New section", order: c.sections.length }); })}>Add section</Button>
        </section>

        <section aria-labelledby="fb-fields">
          <h2 id="fb-fields" className="font-heading font-semibold mb-2">Fields</h2>
          <ul className="space-y-2">
            {fields.map((f, i) => (
              <li key={f.key} className="border border-[var(--color-border)] rounded-lg p-3 bg-[var(--color-surface)]">
                <div className="flex flex-wrap items-center gap-3">
                  <input aria-label={`Label for ${f.key}`} className={`${input} w-48`} value={f.label} onChange={(e) => patch(i, { label: e.target.value })} />
                  <label className="flex items-center gap-1.5 text-sm"><input type="checkbox" checked={f.enabled} onChange={(e) => patch(i, { enabled: e.target.checked })} />On</label>
                  <label className="flex items-center gap-1.5 text-sm"><input type="checkbox" checked={f.quick} onChange={(e) => patch(i, { quick: e.target.checked })} />Quick Add</label>
                  <label className="flex items-center gap-1.5 text-sm"><input type="checkbox" checked={f.detail} onChange={(e) => patch(i, { detail: e.target.checked })} />Detailed</label>
                  <label className="flex items-center gap-1.5 text-sm"><input type="checkbox" checked={f.required} onChange={(e) => patch(i, { required: e.target.checked })} />Required</label>
                  <select aria-label={`Section for ${f.label}`} className={input} value={f.section} onChange={(e) => patch(i, { section: e.target.value })}>
                    {cfg.sections.map((s) => <option key={s.id} value={s.id}>{s.label}</option>)}
                  </select>
                  <span className="ml-auto flex gap-1">
                    <Button size="sm" variant="secondary" aria-label={`Move ${f.label} up`} disabled={i === 0} onClick={() => edit((c) => { c.fields = moveItem(c.fields, i, -1); })}>↑</Button>
                    <Button size="sm" variant="secondary" aria-label={`Move ${f.label} down`} disabled={i === fields.length - 1} onClick={() => edit((c) => { c.fields = moveItem(c.fields, i, 1); })}>↓</Button>
                    <Button size="sm" variant="ghost" aria-expanded={open === f.key} onClick={() => setOpen(open === f.key ? null : f.key)}>{open === f.key ? "Less" : "More"}</Button>
                  </span>
                </div>
                {open === f.key && (
                  <div className="mt-3 space-y-3 border-t border-[var(--color-border)] pt-3">
                    <div className="grid sm:grid-cols-2 gap-3">
                      <label className="text-sm">Help text<input className={`${input} block w-full mt-1`} value={f.help} onChange={(e) => patch(i, { help: e.target.value })} /></label>
                      <label className="text-sm">Default<input className={`${input} block w-full mt-1`} value={f.default ?? ""} onChange={(e) => patch(i, { default: e.target.value })} /></label>
                      <label className="text-sm">Choices (comma separated)<input className={`${input} block w-full mt-1`} value={(f.options || []).join(", ")}
                        onChange={(e) => patch(i, { options: e.target.value.split(",").map((x) => x.trim()).filter(Boolean) })} /></label>
                      <label className="flex items-center gap-2 text-sm mt-6"><input type="checkbox" checked={f.readonly} onChange={(e) => patch(i, { readonly: e.target.checked })} />Read-only for everyone</label>
                    </div>
                    <Roles label="Visible to" roles={roles} value={f.visible_roles || []} onChange={(v) => patch(i, { visible_roles: v })} />
                    <Roles label="Editable by" roles={roles} value={f.edit_roles || []} onChange={(v) => patch(i, { edit_roles: v })} />
                    <Condition label="Show when" value={f.show_if} fields={fields.filter((x) => x.key !== f.key)} onChange={(v) => patch(i, { show_if: v })} />
                    <Condition label="Required when" value={f.required_if} fields={fields.filter((x) => x.key !== f.key)} onChange={(v) => patch(i, { required_if: v })} />
                  </div>
                )}
              </li>
            ))}
          </ul>
          {addable.length > 0 && (
            <label className="block mt-3 text-sm">Add a field
              <select className={`${input} block mt-1`} value="" onChange={(e) => { const a = addable.find((x) => x.id === e.target.value); if (a) edit((c) => { c.fields.push(a.make()); }); }}>
                <option value="">— Choose —</option>
                {addable.map((a) => <option key={a.id} value={a.id}>{a.label}</option>)}
              </select>
            </label>
          )}
        </section>

        <section aria-labelledby="fb-preview" className="grid md:grid-cols-2 gap-5">
          {["quick", "detail"].map((mode) => (
            <div key={mode} className="border border-[var(--color-border)] rounded-lg p-4 bg-[var(--color-surface)]">
              <h2 id={mode === "quick" ? "fb-preview" : undefined} className="font-heading font-semibold mb-3">Preview — {mode === "quick" ? "Quick Add" : "Detailed Edit"}</h2>
              <DynamicForm fields={preview(mode).map((f) => ({ ...f, editable: false }))} sections={cfg.sections} values={initialValues(preview(mode))} onChange={() => {}} />
            </div>
          ))}
        </section>

        <div className="flex flex-wrap gap-2">
          <Button variant="secondary" onClick={saveDraft} loading={busy} disabled={!dirty && !!info.draft}>Save draft</Button>
          <Button onClick={publish} loading={busy} disabled={!dirty && !info.draft}>Publish</Button>
          {info.draft && <Button variant="danger-outline" onClick={discard} disabled={busy}>Discard draft</Button>}
        </div>

        {info.history.length > 0 && (
          <section aria-labelledby="fb-history">
            <h2 id="fb-history" className="font-heading font-semibold mb-2">Versions</h2>
            <ul className="text-sm space-y-1">
              {info.history.map((h) => (
                <li key={h.id} className="flex items-center gap-3">
                  <span>v{h.version} · {h.status}{h.published_at ? ` · ${h.published_at.slice(0, 10)}` : ""}{h.created_by ? ` · ${h.created_by}` : ""}</span>
                  {h.status === "superseded" && <Button size="sm" variant="ghost" onClick={() => restore(h.version)} disabled={busy}>Restore as draft</Button>}
                </li>
              ))}
            </ul>
          </section>
        )}
      </div>
    </>
  );
}
