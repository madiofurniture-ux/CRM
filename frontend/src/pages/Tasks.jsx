import { useEffect, useState, useMemo } from "react";
import Topbar from "@/components/Topbar";
import StageBadge from "@/components/StageBadge";
import api from "@/lib/api";
import { fmtDate, todayIST } from "@/lib/format";
import { Check, Calendar, User, Trash2, X, Pencil } from "lucide-react";
import { toast } from "sonner";
import { Link, useSearchParams } from "react-router-dom";
import CustomerProjectPicker from "@/components/CustomerProjectPicker";
import StaffPicker from "@/components/StaffPicker";
import PicklistSelect from "@/components/PicklistSelect";
import { useTenantConfig } from "@/context/TenantConfigContext";

const REMIND = [["", "No reminder"], [0, "At the time"], [5, "5 minutes before"], [10, "10 minutes before"],
  [15, "15 minutes before"], [30, "30 minutes before"], [60, "1 hour before"], [120, "2 hours before"]];
const PRIORITIES = ["Low", "Medium", "High"];

export default function Tasks() {
  const [rows, setRows] = useState([]);
  const [filter, setFilter] = useState("Open"); // Open / Done / All
  const [division, setDivision] = useState("All");
  const [editing, setEditing] = useState(null);     // the task being edited, or null for a new one
  const { divisions } = useTenantConfig();
  const [show, setShow] = useState(false);
  const [saving, setSaving] = useState(false);
  const empty = { title: "", priority: "Medium", due_date: todayIST(), due_time: "", remind_minutes: 15, assigned_to: "", category: "General", division: "", notes: "", done: false,
                  customer_id: "", project_id: "", ref: "", ref_type: "", linked_entity_name: "" };
  const [form, setForm] = useState(empty);

  const [searchParams, setSearchParams] = useSearchParams();
  const load = async () => { const { data } = await api.get("/tasks"); setRows(data); };
  useEffect(() => { load(); }, []);

  // /tasks?new=1&customer_id=…&project_id=… (customer / project page)
  useEffect(() => {
    if (searchParams.get("new") !== "1") return;
    const customer_id = searchParams.get("customer_id") || "";
    const project_id = searchParams.get("project_id") || "";
    ["new", "customer_id", "project_id"].forEach((k) => searchParams.delete(k));
    setSearchParams(searchParams, { replace: true });
    setForm({ ...empty, customer_id, project_id, ...(project_id ? { ref: project_id, ref_type: "project" } : {}) });
    setShow(true);
    if (project_id && !customer_id) {
      api.get(`/projects/${project_id}/context`).then(({ data }) => setForm((f) => ({
        ...f, customer_id: data.customer?.id || "", linked_entity_name: data.customer?.name || data.project?.customer || "",
      }))).catch(() => {});
    }
  }, [searchParams]); // eslint-disable-line react-hooks/exhaustive-deps

  const onPick = ({ customer, project }) => setForm((f) => ({
    ...f, customer_id: customer?.id || "", project_id: project?.id || "",
    ref: project?.id || "", ref_type: project ? "project" : "",
    linked_entity_name: customer?.name || "",
  }));

  const filtered = useMemo(() => {
    const byDiv = division === "All" ? rows : rows.filter((r) => (r.division || "") === division);
    if (filter === "Open") return byDiv.filter((r) => !r.done);
    if (filter === "Done") return byDiv.filter((r) => r.done);
    return byDiv;
  }, [rows, filter, division]);

  const today = todayIST();

  const counts = {
    open: rows.filter((r) => !r.done).length,
    done: rows.filter((r) => r.done).length,
    overdue: rows.filter((r) => !r.done && r.due_date && r.due_date < today).length,
    today: rows.filter((r) => !r.done && r.due_date === today).length,
  };

  const toggle = async (t) => {
    await api.put(`/tasks/${t.id}`, { ...t, done: !t.done });
    setRows((p) => p.map((x) => x.id === t.id ? { ...x, done: !x.done } : x));
  };
  const save = async () => {
    if (saving) return;
    setSaving(true);
    try {
      if (editing) { await api.put(`/tasks/${editing.id}`, { ...editing, ...form }); toast.success("Task updated"); }
      else { await api.post("/tasks", form); toast.success("Task added"); }
      setShow(false); setEditing(null); setForm(empty); load();
    } catch (e) { toast.error(e?.response?.data?.detail || "Save failed"); }
    finally { setSaving(false); }
  };
  const openEdit = (t) => {
    setEditing(t);
    setForm({ ...empty, ...Object.fromEntries(Object.keys(empty).map((k) => [k, t[k] ?? empty[k]])) });
    setShow(true);
  };
  const close = () => { setShow(false); setEditing(null); };
  const remove = async (id) => { if (!window.confirm("Delete task?")) return; await api.delete(`/tasks/${id}`); load(); };

  return (
    <>
      <Topbar
        title="Tasks"
        subtitle={`${counts.open} open · ${counts.overdue} overdue · ${counts.today} due today`}
        onAdd={() => { setEditing(null); setForm(empty); setShow(true); }}
        addLabel="New Task"
      />
      <div className="p-6" data-testid="tasks-page">
        <div className="flex flex-wrap items-center gap-2 mb-4">
        <div className="flex items-center gap-1 bg-[var(--surface-2)] inline-flex rounded-lg p-0.5">
          {["Open", "Done", "All"].map((f) => (
            <button
              key={f}
              onClick={() => setFilter(f)}
              className={`px-3 py-1.5 text-sm rounded-md font-medium transition ${filter === f ? "bg-white shadow-sm text-[var(--ink)]" : "text-[var(--ink-2)]"}`}
              data-testid={`task-filter-${f}`}
            >
              {f}
              <span className="ml-1.5 text-[10px] font-mono text-[var(--ink-3)]">
                {f === "Open" ? counts.open : f === "Done" ? counts.done : rows.length}
              </span>
            </button>
          ))}
        </div>
          <select aria-label="Division" value={division} onChange={(e) => setDivision(e.target.value)}
                  className="px-3 py-1.5 rounded-lg border border-[var(--border)] bg-white text-sm" data-testid="task-division-filter">
            <option value="All">All divisions</option>
            {divisions.map((d) => <option key={d.id || d.slug} value={d.slug}>{d.slug}</option>)}
          </select>
        </div>

        <div className="space-y-2">
          {filtered.map((t) => {
            const overdue = t.due_date && t.due_date < today && !t.done;
            return (
              <div key={t.id} className="bg-[var(--surface)] border border-blue-100/80 rounded-2xl p-4 flex items-start gap-3 hover:shadow-sm transition" data-testid={`task-${t.id}`}>
                <button
                  onClick={() => toggle(t)}
                  aria-label={t.done ? `Mark "${t.title}" not done` : `Mark "${t.title}" done`}
                  aria-pressed={Boolean(t.done)}
                  className={`w-5 h-5 rounded-md border-2 flex items-center justify-center shrink-0 mt-0.5 transition ${t.done ? "bg-[var(--moss)] border-[var(--moss)]" : "border-[var(--border)] hover:border-[var(--brand)]"}`}
                  data-testid={`task-toggle-${t.id}`}
                >
                  {t.done && <Check size={12} className="text-white" />}
                </button>
                <div className="flex-1 min-w-0">
                  <div className={`text-sm font-medium ${t.done ? "line-through text-[var(--ink-3)]" : "text-[var(--ink)]"}`}>{t.title}</div>
                  <div className="flex flex-wrap items-center gap-3 mt-1.5 text-[11px] text-[var(--ink-3)]">
                    <span className={`flex items-center gap-1 ${overdue ? "text-[var(--danger)] font-semibold" : ""}`}>
                      <Calendar size={11} />{fmtDate(t.due_date)}{t.due_time ? `, ${t.due_time}` : ""}{t.due_time && t.remind_minutes != null ? " · reminder on" : ""}
                    </span>
                    {t.assigned_to && <span className="flex items-center gap-1"><User size={11} />{t.assigned_to}</span>}
                    <span className="px-1.5 py-0.5 rounded bg-[var(--surface-2)] text-[var(--ink-2)]">{t.category}</span>
                    {t.division && <span className="px-1.5 py-0.5 rounded bg-[var(--surface-2)] text-[var(--ink-2)]">{t.division}</span>}
                    {t.customer_id && <Link to={`/customers/${t.customer_id}`} className="text-[var(--brand)] hover:underline">{t.linked_entity_name || "Customer"}</Link>}
                    {(t.project_id || (t.ref_type === "project" && t.ref)) && <Link to={`/projects/${t.project_id || t.ref}`} className="text-[var(--brand)] hover:underline">Project</Link>}
                  </div>
                </div>
                <StageBadge stage={t.priority} />
                <button onClick={() => openEdit(t)} aria-label={`Edit task ${t.title}`} className="p-1.5 rounded-md hover:bg-[var(--surface-2)] text-[var(--ink-2)]" data-testid={`task-edit-${t.id}`}><Pencil size={13} /></button>
                <button onClick={() => remove(t.id)} aria-label={`Delete task ${t.title}`} className="p-1.5 rounded-md hover:bg-[var(--danger-soft)] text-[var(--danger)]"><Trash2 size={13} /></button>
              </div>
            );
          })}
          {filtered.length === 0 && <div className="text-center py-12 text-[var(--ink-3)]">All clear ✨</div>}
        </div>
      </div>

      {show && (
        <div className="fixed inset-0 bg-black/40 z-50 flex items-center justify-center p-4" onClick={close}>
          <div className="bg-white rounded-xl border w-full max-w-xl max-h-[92vh] overflow-y-auto" onClick={(e) => e.stopPropagation()}>
            <div className="flex items-center justify-between px-5 py-4 border-b">
              <h3 className="font-heading font-semibold text-lg">{editing ? "Edit Task" : "New Task"}</h3>
              <button onClick={close} aria-label="Close" className="p-1.5 rounded-md hover:bg-[var(--surface-hover)]"><X size={16} /></button>
            </div>
            <div className="p-5 grid grid-cols-2 gap-4">
              <div className="col-span-2">
                <label className="text-[11px] font-semibold uppercase tracking-wider text-[var(--ink-3)] block mb-1">Title</label>
                <input value={form.title} onChange={(e) => setForm({ ...form, title: e.target.value })} className="w-full px-3 py-2 rounded-lg border border-[var(--border)] bg-white text-sm outline-none focus:border-[var(--brand)]" data-testid="task-title" />
              </div>
              <div className="col-span-2">
                <label className="text-[11px] font-semibold uppercase tracking-wider text-[var(--ink-3)] block mb-1">Customer &amp; project (optional)</label>
                <CustomerProjectPicker customerId={form.customer_id} projectId={form.project_id} onChange={onPick} testid="task-cpp" compact />
              </div>
              <div>
                <label className="text-[11px] font-semibold uppercase tracking-wider text-[var(--ink-3)] block mb-1">Priority</label>
                <select aria-label="Priority" value={form.priority} onChange={(e) => setForm({ ...form, priority: e.target.value })} className="w-full px-3 py-2 rounded-lg border border-[var(--border)] bg-white text-sm">{PRIORITIES.map((p) => <option key={p}>{p}</option>)}</select>
              </div>
              <div>
                <label className="text-[11px] font-semibold uppercase tracking-wider text-[var(--ink-3)] block mb-1">Category</label>
                <PicklistSelect list="task_categories" required value={form.category} onChange={(v) => setForm((f) => ({ ...f, category: v }))} className="w-full px-3 py-2 rounded-lg border border-[var(--border)] bg-white text-sm" testId="task-category" />
              </div>
              <div>
                <label className="text-[11px] font-semibold uppercase tracking-wider text-[var(--ink-3)] block mb-1">Division</label>
                <select aria-label="Task division" value={form.division || ""} onChange={(e) => setForm({ ...form, division: e.target.value })}
                        className="w-full px-3 py-2 rounded-lg border border-[var(--border)] bg-white text-sm" data-testid="task-division">
                  <option value="">Any division</option>
                  {divisions.map((d) => <option key={d.id || d.slug} value={d.slug}>{d.slug}</option>)}
                </select>
              </div>
              {editing && (
                <div>
                  <label className="text-[11px] font-semibold uppercase tracking-wider text-[var(--ink-3)] block mb-1">Status</label>
                  <select aria-label="Task status" value={form.done ? "Done" : "Open"} onChange={(e) => setForm({ ...form, done: e.target.value === "Done" })}
                          className="w-full px-3 py-2 rounded-lg border border-[var(--border)] bg-white text-sm" data-testid="task-status">
                    <option>Open</option><option>Done</option>
                  </select>
                </div>
              )}
              <div className="col-span-2">
                <label className="text-[11px] font-semibold uppercase tracking-wider text-[var(--ink-3)] block mb-1">Notes</label>
                <textarea rows={2} value={form.notes || ""} onChange={(e) => setForm({ ...form, notes: e.target.value })}
                          className="w-full px-3 py-2 rounded-lg border border-[var(--border)] bg-white text-sm" data-testid="task-notes" />
              </div>
              <div>
                <label className="text-[11px] font-semibold uppercase tracking-wider text-[var(--ink-3)] block mb-1">Due date</label>
                <div className="flex gap-2">
                  <input type="date" value={form.due_date} onChange={(e) => setForm({ ...form, due_date: e.target.value })} className="flex-1 min-w-0 px-3 py-2 rounded-lg border border-[var(--border)] bg-white text-sm" aria-label="Due date" />
                  <input type="time" value={form.due_time || ""} onChange={(e) => setForm({ ...form, due_time: e.target.value })} className="w-28 px-2 py-2 rounded-lg border border-[var(--border)] bg-white text-sm" aria-label="Due time" data-testid="task-due-time" />
                </div>
              </div>
              <div>
                <label className="text-[11px] font-semibold uppercase tracking-wider text-[var(--ink-3)] block mb-1">Remind me</label>
                <select value={form.remind_minutes ?? ""} disabled={!form.due_time}
                        onChange={(e) => setForm({ ...form, remind_minutes: e.target.value === "" ? null : Number(e.target.value) })}
                        className="w-full px-3 py-2 rounded-lg border border-[var(--border)] bg-white text-sm disabled:opacity-50" data-testid="task-remind"
                        title={form.due_time ? "" : "Set a due time to get a reminder"}>
                  {REMIND.map(([v, l]) => <option key={l} value={v}>{l}</option>)}
                </select>
              </div>
              <div>
                <label className="text-[11px] font-semibold uppercase tracking-wider text-[var(--ink-3)] block mb-1">Assign to</label>
                <StaffPicker value={form.assigned_to} onChange={(name) => setForm((f) => ({ ...f, assigned_to: name }))} testId="task-assign" />
              </div>
            </div>
            <div className="px-5 py-4 border-t flex justify-end gap-2">
              <button className="btn-ghost" onClick={close}>Cancel</button>
              <button className="btn-primary disabled:opacity-60" onClick={save} disabled={saving || !form.title.trim()} data-testid="task-save">{saving ? "Saving…" : editing ? "Save" : "Create"}</button>
            </div>
          </div>
        </div>
      )}
    </>
  );
}
