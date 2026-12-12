import { useEffect, useRef, useState, useMemo } from "react";
import { EmptyTip } from "@/components/guide/GuideProvider";
import Topbar from "@/components/Topbar";
import PlannerTabs from "@/components/PlannerTabs";
import StageBadge from "@/components/StageBadge";
import { dueState } from "@/lib/statusColors";
import api from "@/lib/api";
import { useAuth } from "@/context/AuthContext";
import { fmtDate, todayIST } from "@/lib/format";
import { Check, Calendar, User, Trash2, X, Pencil, FolderKanban, Search, MapPin, CalendarPlus } from "lucide-react";
import { toast } from "sonner";
import { Link, useSearchParams } from "react-router-dom";
import CustomerProjectPicker from "@/components/CustomerProjectPicker";
import StaffPicker from "@/components/StaffPicker";
import PicklistSelect from "@/components/PicklistSelect";
import SearchSelect from "@/components/SearchSelect";
import { useTenantConfig } from "@/context/TenantConfigContext";
import { googleCalendarUrl, meetTimeProblem } from "@/lib/calendar";

const REMIND = [["", "No reminder"], [0, "At the time"], [5, "5 minutes before"], [10, "10 minutes before"],
  [15, "15 minutes before"], [30, "30 minutes before"], [60, "1 hour before"], [120, "2 hours before"]];
const PRIORITIES = ["Low", "Medium", "High"];
// What a task is about: a customer (and optionally one of their projects), any project, or an architect.
const LINK_MODES = [["customer", "Customer"], ["project", "Project"], ["architect", "Architect"]];
const modeFor = (t) => (t.architect_id ? "architect" : t.project_id && !t.customer_id ? "project" : "customer");

export default function Tasks() {
  // Buttons follow the person's Role (docs/ROLE_ACCESS.md); the server refuses the rest anyway.
  const { canDo } = useAuth();
  const canCreate = canDo("tasks", "create"), canEdit = canDo("tasks", "edit"), canDelete = canDo("tasks", "delete");
  const [rows, setRows] = useState([]);
  const [filter, setFilter] = useState("Open"); // Open / Done / All
  const [division, setDivision] = useState("All");
  const [editing, setEditing] = useState(null);     // the task being edited, or null for a new one
  const { divisions } = useTenantConfig();
  const [show, setShow] = useState(false);
  const [saving, setSaving] = useState(false);
  const empty = { title: "", priority: "Medium", due_date: todayIST(), due_time: "", end_time: "", location: "", remind_minutes: 15, assigned_to: "", category: "General", division: "", notes: "", done: false,
                  customer_id: "", project_id: "", ref: "", ref_type: "", linked_entity_name: "", architect_id: "", architect_name: "" };
  const [form, setForm] = useState(empty);
  const [linkMode, setLinkMode] = useState("customer");
  const [architects, setArchitects] = useState(null);     // loaded the first time the Architect link is used
  useEffect(() => {
    if (!show || linkMode !== "architect" || architects) return;
    api.get("/architects").then(({ data }) => setArchitects(data || [])).catch(() => setArchitects([]));
  }, [show, linkMode, architects]);
  const architectOptions = useMemo(() => (architects || []).map((a) => ({
    id: a.id, label: (a.type === "Architect" ? "Ar. " : "") + a.name, sub: [a.firm, a.phone].filter(Boolean).join(" · "),
  })), [architects]);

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
    setLinkMode(project_id && !customer_id ? "project" : "customer");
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
    linked_entity_name: customer?.name || "", architect_id: "", architect_name: "",
  }));
  // Any project, whether or not it has a customer yet; the server fills the customer from the project.
  const onPickProject = (p) => setForm((f) => ({
    ...f, project_id: p?.id || "", customer_id: "", ref: p?.id || "", ref_type: p ? "project" : "",
    linked_entity_name: p ? (p.customer || p.project_name || p.project_no || "") : "", architect_id: "", architect_name: "",
  }));
  const onPickArchitect = (id, opt) => setForm((f) => ({
    ...f, architect_id: id || "", architect_name: opt?.label || "",
    ...(id ? { customer_id: "", project_id: "", ref: "", ref_type: "", linked_entity_name: "" } : {}),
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
    const timeProblem = meetTimeProblem(form.due_time, form.end_time);
    if (timeProblem) { toast.error(timeProblem); return; }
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
    setLinkMode(modeFor(t));
    setShow(true);
  };
  const close = () => { setShow(false); setEditing(null); };
  const remove = async (id) => { if (!window.confirm("Delete task?")) return; await api.delete(`/tasks/${id}`); load(); };

  return (
    <>
      <Topbar
        title="Tasks"
        subtitle={`${counts.open} open · ${counts.overdue} overdue · ${counts.today} due today`}
        onAdd={canCreate ? () => { setEditing(null); setForm(empty); setLinkMode("customer"); setShow(true); } : undefined}
        addLabel="New Task"
      />
      <PlannerTabs />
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
            const due = dueState(t.due_date, today, { closed: Boolean(t.done) });
            return (
              <div key={t.id} className={`bg-[var(--surface)] border border-blue-100/80 rounded-2xl p-4 flex items-start gap-3 hover:shadow-sm transition ${due === "overdue" || due === "today" ? `row-flag--${due}` : ""}`} data-due={due} data-testid={`task-${t.id}`}>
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
                    <span className={`flex items-center gap-1 due--${due}`}>
                      <Calendar size={11} />{fmtDate(t.due_date)}{t.due_time ? `, ${t.due_time}${t.end_time ? `–${t.end_time}` : ""}` : ""}{t.due_time && t.remind_minutes != null ? " · reminder on" : ""}
                    </span>
                    {t.location && <span className="flex items-center gap-1"><MapPin size={11} />{t.location}</span>}
                    {t.assigned_to && <span className="flex items-center gap-1"><User size={11} />{t.assigned_to}</span>}
                    <span className="px-1.5 py-0.5 rounded bg-[var(--surface-2)] text-[var(--ink-2)]">{t.category}</span>
                    {t.division && <span className="px-1.5 py-0.5 rounded bg-[var(--surface-2)] text-[var(--ink-2)]">{t.division}</span>}
                    {t.customer_id && <Link to={`/customers/${t.customer_id}`} className="text-[var(--brand)] hover:underline">{t.linked_entity_name || "Customer"}</Link>}
                    {(t.project_id || (t.ref_type === "project" && t.ref)) && <Link to={`/projects/${t.project_id || t.ref}`} className="text-[var(--brand)] hover:underline">Project</Link>}
                    {t.architect_id && <Link to="/architects" className="text-[var(--brand)] hover:underline" data-testid={`task-architect-${t.id}`}>{t.architect_name || "Architect"}</Link>}
                  </div>
                </div>
                <StageBadge stage={t.priority} />
                {t.end_time && googleCalendarUrl({ title: t.title, date: t.due_date, start_time: t.due_time, end_time: t.end_time, location: t.location, agenda: t.notes }) && (
                  <a href={googleCalendarUrl({ title: t.title, date: t.due_date, start_time: t.due_time, end_time: t.end_time, location: t.location, agenda: t.notes })}
                     target="_blank" rel="noopener noreferrer" title="Add to Google Calendar" aria-label={`Add ${t.title} to Google Calendar`}
                     className="p-1.5 rounded-md hover:bg-[var(--surface-2)] text-[var(--brand)]" data-testid={`task-gcal-${t.id}`}>
                    <CalendarPlus size={13} />
                  </a>
                )}
                {canEdit && <button onClick={() => openEdit(t)} aria-label={`Edit task ${t.title}`} className="p-1.5 rounded-md hover:bg-[var(--surface-2)] text-[var(--ink-2)]" data-testid={`task-edit-${t.id}`}><Pencil size={13} /></button>}
                {canDelete && <button onClick={() => remove(t.id)} aria-label={`Delete task ${t.title}`} className="p-1.5 rounded-md hover:bg-[var(--danger-soft)] text-[var(--danger)]"><Trash2 size={13} /></button>}
              </div>
            );
          })}
          {filtered.length === 0 && (
            <div className="text-center py-12 text-[var(--ink-3)]">
              All clear ✨
              <EmptyTip tour="task">Tap “New Task” to plan something. Give it a time to get a reminder pop-up.</EmptyTip>
            </div>
          )}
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
                <div className="flex flex-wrap items-center justify-between gap-2 mb-1.5">
                  <span className="text-[11px] font-semibold uppercase tracking-wider text-[var(--ink-3)]">Linked to (optional)</span>
                  <div role="tablist" aria-label="Link the task to" className="inline-flex rounded-lg bg-[var(--surface-2)] p-0.5">
                    {LINK_MODES.map(([m, label]) => (
                      <button key={m} type="button" role="tab" aria-selected={linkMode === m} onClick={() => setLinkMode(m)}
                              className={`px-2.5 py-1 text-xs rounded-md font-medium ${linkMode === m ? "bg-white shadow-sm text-[var(--ink)]" : "text-[var(--ink-2)]"}`}
                              data-testid={`task-link-${m}`}>{label}</button>
                    ))}
                  </div>
                </div>
                {linkMode === "customer" && (
                  <CustomerProjectPicker customerId={form.customer_id} projectId={form.project_id} onChange={onPick} testid="task-cpp" compact
                                         onProjectWithoutCustomer={(p) => { onPickProject(p); setLinkMode("project"); }} />
                )}
                {linkMode === "project" && <ProjectSearch projectId={form.project_id} onPick={onPickProject} />}
                {linkMode === "architect" && (
                  architects === null ? <div className="text-xs text-[var(--ink-3)] py-2">Loading architects…</div> : (
                    <SearchSelect options={architectOptions} value={form.architect_id} onChange={onPickArchitect}
                                  placeholder="Pick an architect" emptyLabel="No architect matches" testId="task-architect" />
                  )
                )}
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
              <div className="col-span-2 sm:col-span-1">
                <label className="text-[11px] font-semibold uppercase tracking-wider text-[var(--ink-3)] block mb-1">Due date</label>
                <div className="flex gap-2">
                  <input type="date" value={form.due_date} onChange={(e) => setForm({ ...form, due_date: e.target.value })} className="flex-1 min-w-0 px-3 py-2 rounded-lg border border-[var(--border)] bg-white text-sm" aria-label="Due date" />
                  <input type="time" value={form.due_time || ""} onChange={(e) => setForm({ ...form, due_time: e.target.value })} className="w-28 px-2 py-2 rounded-lg border border-[var(--border)] bg-white text-sm" aria-label="Due time" data-testid="task-due-time" />
                </div>
              </div>
              <div className="col-span-2 sm:col-span-1">
                <label className="text-[11px] font-semibold uppercase tracking-wider text-[var(--ink-3)] block mb-1">Ends at (optional — makes this a timed appointment)</label>
                <input type="time" value={form.end_time || ""} onChange={(e) => setForm({ ...form, end_time: e.target.value })} className="w-28 px-2 py-2 rounded-lg border border-[var(--border)] bg-white text-sm" aria-label="End time" data-testid="task-end-time" />
                {meetTimeProblem(form.due_time, form.end_time) && (
                  <div className="text-[11px] text-[var(--danger)] mt-1" role="alert" data-testid="task-time-error">{meetTimeProblem(form.due_time, form.end_time)}</div>
                )}
              </div>
              {form.end_time && (
                <div className="col-span-2">
                  <label className="text-[11px] font-semibold uppercase tracking-wider text-[var(--ink-3)] block mb-1">Location</label>
                  <input value={form.location || ""} onChange={(e) => setForm({ ...form, location: e.target.value })}
                         className="w-full px-3 py-2 rounded-lg border border-[var(--border)] bg-white text-sm" data-testid="task-location" />
                </div>
              )}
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
              <button className="btn-primary disabled:opacity-60" onClick={save} disabled={saving || !form.title.trim() || !!meetTimeProblem(form.due_time, form.end_time)} data-testid="task-save">{saving ? "Saving…" : editing ? "Save" : "Create"}</button>
            </div>
          </div>
        </div>
      )}
    </>
  );
}


/** Find any project by name, number, customer, phone or site and link the task to it. */
function ProjectSearch({ projectId, onPick }) {
  const [q, setQ] = useState("");
  const [rows, setRows] = useState([]);
  const [open, setOpen] = useState(false);
  const [picked, setPicked] = useState(null);
  const timer = useRef(null);

  useEffect(() => {                       // editing: show the linked project's name
    if (!projectId) { setPicked(null); return; }
    if (picked?.id === projectId) return;
    api.get(`/projects/${projectId}/context`)
      .then(({ data }) => setPicked({ id: projectId, ...(data.project || {}) }))
      .catch(() => setPicked({ id: projectId, project_name: "Linked project" }));
  }, [projectId]); // eslint-disable-line react-hooks/exhaustive-deps

  const search = (v) => {
    setQ(v);
    clearTimeout(timer.current);
    if (!v.trim()) { setRows([]); setOpen(false); return; }
    timer.current = setTimeout(() => {
      api.get(`/projects/search?q=${encodeURIComponent(v.trim())}`)
        .then(({ data }) => { setRows((data || []).slice(0, 12)); setOpen(true); })
        .catch(() => { setRows([]); setOpen(true); });
    }, 250);
  };

  if (picked && projectId) {
    return (
      <div className="rounded-lg border border-[var(--border)] px-3 py-2 flex items-center justify-between gap-2" data-testid="task-project-selected">
        <div className="min-w-0">
          <div className="text-sm font-medium truncate"><FolderKanban size={12} className="inline mr-1 -mt-0.5" />{picked.project_name || picked.project_no || "Project"}
            {picked.project_no && <span className="ml-2 text-[11px] font-mono text-[var(--ink-3)]">{picked.project_no}</span>}</div>
          <div className="text-xs text-[var(--ink-3)] truncate">{[picked.customer, picked.site_address].filter(Boolean).join(" · ") || "No customer linked yet"}</div>
        </div>
        <button type="button" onClick={() => { setPicked(null); onPick(null); }} aria-label="Remove project" className="text-[var(--ink-3)] hover:text-[var(--ink)]" data-testid="task-project-clear"><X size={14} /></button>
      </div>
    );
  }
  return (
    <div className="relative">
      <div className="rounded-lg border border-[var(--border)] flex items-center gap-2 px-3 py-2">
        <Search size={14} className="text-[var(--ink-3)]" />
        <input value={q} onChange={(e) => search(e.target.value)} placeholder="Project — name, number, customer, site…"
               className="flex-1 bg-transparent outline-none text-sm min-w-0" aria-label="Search project" data-testid="task-project-search" />
      </div>
      {open && (
        <div className="absolute z-30 mt-1 w-full max-h-64 overflow-y-auto rounded-lg border border-[var(--border)] bg-white shadow-lg">
          {rows.length === 0 && <div className="p-3 text-xs text-[var(--ink-3)]">No project matches “{q}”.</div>}
          {rows.map((p) => (
            <button key={p.id} type="button" onClick={() => { setPicked(p); setOpen(false); setQ(""); onPick(p); }}
                    className="w-full text-left px-3 py-2 hover:bg-[var(--surface-2)]" data-testid={`task-project-${p.id}`}>
              <span className="block text-sm truncate"><FolderKanban size={12} className="inline mr-1 -mt-0.5" />{p.project_name || p.project_no} <span className="text-[11px] font-mono text-[var(--ink-3)]">{p.project_no}</span></span>
              <span className="block text-xs text-[var(--ink-3)] truncate">{[p.customer, p.site_address, p.stage].filter(Boolean).join(" · ")}</span>
            </button>
          ))}
        </div>
      )}
    </div>
  );
}
