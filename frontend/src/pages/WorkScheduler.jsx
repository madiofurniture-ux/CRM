import { useEffect, useMemo, useState } from "react";
import { Link } from "react-router-dom";
import Topbar from "@/components/Topbar";
import Dialog from "@/components/ui/Dialog";
import EmptyState from "@/components/EmptyState";
import { Skeleton } from "@/components/ui/skeleton";
import api from "@/lib/api";
import { fmtDate, todayIST, isoDateIST } from "@/lib/format";
import { toast } from "sonner";
import {
  ChevronLeft, ChevronRight, Calendar, Plus, CheckCircle2, Circle, Users, CalendarClock, LayoutGrid, List,
  Search, History, GripVertical,
} from "lucide-react";

/**
 * Work Scheduler (docs/WORK_SCHEDULER.md): one day, everyone's tasks and meetings by hour. Admin (and Roles with
 * "all" task scope) see everyone, a team manager their team, anyone else their own day. Drag a task to another
 * person or hour, tap it to change it, tap an empty hour to give someone a task. GET/POST/PATCH /work-schedule.
 */
const PRIORITIES = ["Urgent", "High", "Medium", "Low"];
const PRIORITY_TONE = {
  Urgent: "border-l-[var(--danger)]",
  High: "border-l-[#D97706]",
  Medium: "border-l-[var(--brand)]",
  Low: "border-l-[var(--border)]",
};
const ATTENDANCE = {
  in: { label: "In", cls: "bg-emerald-50 text-emerald-700" },
  out: { label: "Left", cls: "bg-slate-100 text-slate-600" },
  leave: { label: "On leave", cls: "bg-amber-50 text-amber-700" },
};

const shiftDate = (iso, days) => {
  const d = new Date(iso + "T00:00:00");
  d.setDate(d.getDate() + days);
  return isoDateIST(d);
};
const dayLabel = (iso) => {
  const today = todayIST();
  if (iso === today) return "Today";
  if (iso === shiftDate(today, -1)) return "Yesterday";
  if (iso === shiftDate(today, 1)) return "Tomorrow";
  return fmtDate(iso);
};
const hourLabel = (h) => (h === 0 ? "12 am" : h < 12 ? `${h} am` : h === 12 ? "12 pm" : `${h - 12} pm`);
const hourOf = (t) => (t ? Number(t.slice(0, 2)) : null);
const pad = (h) => `${String(h).padStart(2, "0")}:00`;
const isDone = (t) => t.done || t.status === "Completed";
const isCarried = (t) => t.status === "Rolled Over";
const nowHourIST = () => Number(new Intl.DateTimeFormat("en-GB", { hour: "2-digit", hour12: false, timeZone: "Asia/Kolkata" }).format(new Date()));

function useNarrow() {
  const q = "(max-width: 767px)";
  const [narrow, setNarrow] = useState(() => typeof window !== "undefined" && window.matchMedia?.(q).matches);
  useEffect(() => {
    const m = window.matchMedia?.(q);
    if (!m) return undefined;
    const on = () => setNarrow(m.matches);
    m.addEventListener?.("change", on);
    return () => m.removeEventListener?.("change", on);
  }, []);
  return narrow;
}

export default function WorkScheduler() {
  const [date, setDate] = useState(todayIST());
  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(true);
  const narrow = useNarrow();
  const [view, setView] = useState(null);           // null = timeline on wide screens, list on phones
  const [query, setQuery] = useState("");
  const [adding, setAdding] = useState(null);       // {person, time}
  const [editing, setEditing] = useState(null);     // a task
  const [dragId, setDragId] = useState("");
  const [over, setOver] = useState("");

  const load = () => {
    setLoading(true);
    api.get("/work-schedule", { params: { date } })
      .then(({ data }) => setData(data))
      .catch((e) => { toast.error(e?.response?.data?.detail || "Couldn't load the schedule"); setData(null); })
      .finally(() => setLoading(false));
  };
  useEffect(load, [date]); // eslint-disable-line

  const shown = view || (narrow ? "list" : "timeline");
  const people = useMemo(() => {
    const q = query.trim().toLowerCase();
    return (data?.people || []).filter((p) => !q || p.name.toLowerCase().includes(q));
  }, [data, query]);
  const choices = useMemo(() => (data?.people || []).filter((p) => p.id).map((p) => p.name), [data]);
  const earlier = useMemo(() => (data?.people || []).flatMap((p) => p.overdue.map((t) => ({ ...t, person: p.name }))), [data]);
  const hours = data ? Array.from({ length: data.end_hour - data.start_hour }, (_, i) => data.start_hour + i) : [];
  const stats = data?.stats || {};
  // A team of one (or no team) is just "your day": no team words, no "nothing planned" count.
  const scope = data && choices.length <= 1 ? "own" : data?.scope || "own";

  const change = async (task, body, message) => {
    try {
      await api.patch(`/work-schedule/tasks/${task.id}`, body);
      if (message) toast.success(message);
      load();
      return true;
    } catch (e) {
      toast.error(e?.response?.data?.detail || "Couldn't change that task");
      return false;
    }
  };
  const dropOn = (person, hour) => {
    const id = dragId;
    setDragId(""); setOver("");
    const from = (data?.people || []).find((p) => [...p.tasks, ...p.overdue].some((t) => t.id === id));
    const task = from && [...from.tasks, ...from.overdue].find((t) => t.id === id);
    if (!task || isCarried(task)) return;
    const samePerson = from.id === person.id;
    const time = hour === null ? "" : pad(hour);
    const sameTime = task.day === date && hourOf(task.time) === hour;
    if (samePerson && sameTime) return;
    // Same row keeps the stored name (a "Not assigned" row also holds names that match nobody, e.g. a shared login).
    change(task, { date, ...(samePerson ? {} : { assigned_to: person.id ? person.name : "" }), ...(sameTime ? {} : { time }) },
      `${person.id ? person.name : "Not assigned"} · ${hour === null ? "any time" : hourLabel(hour)}`);
  };
  const toggle = (task) => change(task, { done: !isDone(task) });

  const subtitle = `${dayLabel(date)} · ${scope === "all" ? "everyone" : scope === "team" ? "your team" : "your day"}`;
  return (
    <>
      <Topbar title="Work Scheduler" subtitle={subtitle} onAdd={() => setAdding({ person: choices.length === 1 ? choices[0] : "", time: "" })} addLabel="Add task" />
      <div className="p-4 md:p-6 space-y-4 min-w-0" data-testid="work-schedule-page">
        <div className="flex flex-wrap items-center gap-2">
          <button onClick={() => setDate(shiftDate(date, -1))} aria-label="Previous day" className="p-2 rounded-lg border border-[var(--border)] hover:bg-[var(--surface-hover)]" data-testid="ws-prev-day">
            <ChevronLeft size={16} />
          </button>
          <button onClick={() => setDate(todayIST())} className="px-3 py-2 rounded-lg border border-[var(--border)] text-sm font-medium hover:bg-[var(--surface-hover)]" data-testid="ws-today">Today</button>
          <button onClick={() => setDate(shiftDate(date, 1))} aria-label="Next day" className="p-2 rounded-lg border border-[var(--border)] hover:bg-[var(--surface-hover)]" data-testid="ws-next-day">
            <ChevronRight size={16} />
          </button>
          <div className="relative">
            <input type="date" value={date} onChange={(e) => e.target.value && setDate(e.target.value)} aria-label="Day"
              className="pl-8 pr-3 py-2 rounded-lg border border-[var(--border)] text-sm bg-white" data-testid="ws-date-picker" />
            <Calendar size={14} className="absolute left-2.5 top-1/2 -translate-y-1/2 text-[var(--ink-3)] pointer-events-none" />
          </div>
          {(data?.people || []).length > 3 && (
            <div className="relative">
              <input value={query} onChange={(e) => setQuery(e.target.value)} placeholder="Find a person" aria-label="Find a person"
                className="pl-8 pr-3 py-2 rounded-lg border border-[var(--border)] text-sm bg-white w-40" data-testid="ws-search" />
              <Search size={14} className="absolute left-2.5 top-1/2 -translate-y-1/2 text-[var(--ink-3)] pointer-events-none" />
            </div>
          )}
          <div className="ml-auto inline-flex rounded-lg border border-[var(--border)] overflow-hidden" role="group" aria-label="View">
            <button onClick={() => setView("timeline")} aria-pressed={shown === "timeline"} data-testid="ws-view-timeline"
              className={`px-3 py-2 text-sm flex items-center gap-1.5 ${shown === "timeline" ? "bg-[var(--brand)] text-white" : "hover:bg-[var(--surface-hover)]"}`}>
              <LayoutGrid size={14} /> By hour
            </button>
            <button onClick={() => setView("list")} aria-pressed={shown === "list"} data-testid="ws-view-list"
              className={`px-3 py-2 text-sm flex items-center gap-1.5 ${shown === "list" ? "bg-[var(--brand)] text-white" : "hover:bg-[var(--surface-hover)]"}`}>
              <List size={14} /> By person
            </button>
          </div>
        </div>

        {data && (
          <div className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-6 gap-2" data-testid="ws-stats">
            <Stat label="Tasks" value={stats.total} />
            <Stat label="Done" value={`${stats.done}${stats.total ? ` · ${Math.round(stats.completion_rate)}%` : ""}`} tone="text-emerald-700" />
            <Stat label="Still open" value={stats.open} />
            <Stat label="From earlier days" value={stats.overdue} tone={stats.overdue ? "text-[var(--danger)]" : ""} />
            <Stat label="Meetings" value={stats.meetings} />
            {scope !== "own" && <Stat label="Nothing planned" value={stats.free} hint="people with no task or meeting" />}
          </div>
        )}

        {loading && !data ? (
          <div className="space-y-2">{[0, 1, 2, 3].map((i) => <Skeleton key={i} className="h-16 w-full" />)}</div>
        ) : !data ? (
          <EmptyState icon={CalendarClock} title="The schedule couldn't be loaded" action={<button className="btn-secondary" onClick={load}>Try again</button>} />
        ) : people.length === 0 ? (
          <EmptyState icon={Users} title="Nobody matches" hint="Clear the search to see everyone." />
        ) : shown === "timeline" ? (
          <div className="rounded-xl border border-[var(--border)] bg-white overflow-x-auto" data-testid="ws-timeline">
            <div className="grid" style={{ gridTemplateColumns: `160px 170px repeat(${hours.length}, minmax(112px, 1fr))`, minWidth: 330 + hours.length * 112 }}>
              <div className="sticky left-0 z-10 bg-[var(--surface-2,#F8FAFC)] px-3 py-2 text-[11px] font-semibold uppercase tracking-wider text-[var(--ink-3)] border-b border-[var(--border)]">Person</div>
              <div className="bg-[var(--surface-2,#F8FAFC)] px-3 py-2 text-[11px] font-semibold uppercase tracking-wider text-[var(--ink-3)] border-b border-l border-[var(--border)]">Any time</div>
              {hours.map((h) => (
                <div key={h} className={`px-3 py-2 text-[11px] font-semibold uppercase tracking-wider border-b border-l border-[var(--border)] ${data.is_today && h === nowHourIST() ? "bg-[var(--brand-soft)] text-[var(--brand)]" : "bg-[var(--surface-2,#F8FAFC)] text-[var(--ink-3)]"}`}>
                  {hourLabel(h)}
                </div>
              ))}
              {people.map((p) => (
                <Row key={p.id || "nobody"} person={p} hours={hours} dragId={dragId} over={over} setOver={setOver}
                  onDrop={dropOn} onDragStart={setDragId} onOpen={setEditing} onToggle={toggle} isToday={data.is_today}
                  onAdd={(time) => setAdding({ person: p.id ? p.name : "", time })} />
              ))}
            </div>
          </div>
        ) : (
          <div className="grid grid-cols-1 md:grid-cols-2 xl:grid-cols-3 gap-3" data-testid="ws-list">
            {people.map((p) => (
              <PersonCard key={p.id || "nobody"} person={p} onOpen={setEditing} onToggle={toggle}
                onAdd={() => setAdding({ person: p.id ? p.name : "", time: "" })} />
            ))}
          </div>
        )}

        {earlier.length > 0 && (
          <section className="rounded-xl border border-[var(--border)] bg-white" data-testid="ws-earlier">
            <div className="px-4 py-3 border-b border-[var(--border)] flex items-center gap-2">
              <History size={15} className="text-[var(--danger)]" />
              <h2 className="text-sm font-semibold">Still open from earlier days ({earlier.length})</h2>
              <span className="text-xs text-[var(--ink-3)] hidden sm:inline">Drag one onto the board, or plan it for {dayLabel(date).toLowerCase()}.</span>
            </div>
            <ul className="divide-y divide-[var(--border)]">
              {earlier.map((t) => (
                <li key={t.id} className="px-4 py-2.5 flex flex-wrap items-center gap-2 text-sm" draggable
                  onDragStart={(e) => { e.dataTransfer.setData("text/plain", t.id); setDragId(t.id); }} onDragEnd={() => { setDragId(""); setOver(""); }}>
                  <GripVertical size={14} className="text-[var(--ink-3)] hidden md:block cursor-grab" aria-hidden="true" />
                  <button className="font-medium text-left hover:underline" onClick={() => setEditing(t)}>{t.title}</button>
                  <span className="text-xs text-[var(--ink-3)]">{t.person} · was for {fmtDate(t.day)}</span>
                  <button className="ml-auto btn-secondary text-xs" data-testid={`ws-plan-${t.id}`}
                    onClick={() => change(t, { date, time: "" }, `Planned for ${dayLabel(date).toLowerCase()}`)}>
                    Plan for {dayLabel(date).toLowerCase()}
                  </button>
                </li>
              ))}
            </ul>
          </section>
        )}
        {data && scope === "own" && (
          <p className="text-xs text-[var(--ink-3)]">You see your own day here. Admins and team managers see everyone they look after.</p>
        )}
      </div>

      {adding && (
        <AddDialog initial={adding} date={date} choices={choices} canUnassign={data?.scope === "all"} onClose={() => setAdding(null)}
          onSaved={() => { setAdding(null); load(); }} />
      )}
      {editing && (
        <EditDialog task={editing} choices={choices} canUnassign={data?.scope === "all"} onClose={() => setEditing(null)}
          onSave={async (body) => { if (await change(editing, body, "Saved")) setEditing(null); }} />
      )}
    </>
  );
}

function Stat({ label, value, tone = "", hint }) {
  return (
    <div className="rounded-xl border border-[var(--border)] bg-white px-3 py-2" title={hint}>
      <div className="text-[11px] uppercase tracking-wider text-[var(--ink-3)] font-semibold">{label}</div>
      <div className={`text-lg font-heading font-semibold ${tone}`}>{value ?? 0}</div>
    </div>
  );
}

function Attendance({ state }) {
  const a = ATTENDANCE[state];
  return a ? <span className={`text-[10px] font-semibold px-1.5 py-0.5 rounded ${a.cls}`}>{a.label}</span> : null;
}

function Row({ person, hours, dragId, over, setOver, onDrop, onDragStart, onOpen, onToggle, onAdd, isToday }) {
  const key = person.id || "nobody";
  const untimed = person.tasks.filter((t) => !t.time);
  const at = (h) => person.tasks.filter((t) => hourOf(t.time) === h);
  const meetsAt = (h) => person.meetings.filter((m) => hourOf(m.time) === h);
  const untimedMeets = person.meetings.filter((m) => !m.time);
  const cell = (id, hour, children, addTime) => (
    <div key={id} data-testid={`ws-cell-${key}-${hour === null ? "any" : hour}`}
      className={`group relative border-b border-l border-[var(--border)] p-1.5 min-h-[64px] space-y-1 ${over === id ? "bg-[var(--brand-soft)]" : ""} ${person.attendance === "leave" ? "bg-amber-50/40" : ""}`}
      onDragOver={(e) => { if (dragId) { e.preventDefault(); if (over !== id) setOver(id); } }}
      onDragLeave={() => over === id && setOver("")}
      onDrop={(e) => { e.preventDefault(); onDrop(person, hour); }}>
      {children}
      <button type="button" onClick={() => onAdd(addTime)} aria-label={`Add a task for ${person.name}${hour === null ? "" : ` at ${hourLabel(hour)}`}`}
        className="absolute bottom-1 right-1 p-1 rounded text-[var(--ink-3)] opacity-0 group-hover:opacity-100 focus:opacity-100 hover:bg-[var(--surface-hover)]">
        <Plus size={13} />
      </button>
    </div>
  );
  return (
    <>
      <div className="sticky left-0 z-10 bg-white border-b border-[var(--border)] px-3 py-2 flex flex-col justify-center gap-1" data-testid={`ws-row-${key}`}>
        <div className="flex items-center gap-1.5 min-w-0">
          <span className={`text-sm font-medium truncate ${person.id ? "" : "italic text-[var(--ink-3)]"}`}>{person.name}</span>
          {isToday && <Attendance state={person.attendance} />}
        </div>
        <div className="text-[11px] text-[var(--ink-3)]">
          {person.stats.total ? `${person.stats.done}/${person.stats.total} done` : "Nothing planned"}
          {person.stats.meetings ? ` · ${person.stats.meetings} meeting${person.stats.meetings > 1 ? "s" : ""}` : ""}
          {person.stats.overdue ? <span className="text-[var(--danger)]"> · {person.stats.overdue} earlier</span> : null}
        </div>
      </div>
      {cell(`${key}|any`, null, <>
        {untimedMeets.map((m) => <MeetCard key={m.id} meet={m} />)}
        {untimed.map((t) => <TaskCard key={t.id} task={t} onOpen={onOpen} onToggle={onToggle} onDragStart={onDragStart} />)}
      </>, "")}
      {hours.map((h) => cell(`${key}|${h}`, h, <>
        {meetsAt(h).map((m) => <MeetCard key={m.id} meet={m} />)}
        {at(h).map((t) => <TaskCard key={t.id} task={t} onOpen={onOpen} onToggle={onToggle} onDragStart={onDragStart} />)}
      </>, pad(h)))}
    </>
  );
}

function TaskCard({ task, onOpen, onToggle, onDragStart, showTime = false }) {
  const done = isDone(task);
  const carried = isCarried(task);
  return (
    <div data-testid={`ws-task-${task.id}`} draggable={!carried && !!onDragStart}
      onDragStart={(e) => { e.dataTransfer.setData("text/plain", task.id); onDragStart?.(task.id); }}
      className={`flex items-start gap-1.5 rounded-md border border-[var(--border)] border-l-4 ${PRIORITY_TONE[task.priority] || PRIORITY_TONE.Medium} bg-white px-1.5 py-1 text-xs shadow-sm ${carried ? "opacity-50" : ""} ${onDragStart && !carried ? "cursor-grab" : ""}`}>
      <button type="button" disabled={carried} onClick={() => onToggle(task)} aria-label={done ? `Mark "${task.title}" not done` : `Mark "${task.title}" done`}
        className="mt-px shrink-0 text-[var(--ink-3)] hover:text-emerald-600 disabled:cursor-default">
        {done ? <CheckCircle2 size={14} className="text-emerald-600" /> : <Circle size={14} />}
      </button>
      <button type="button" onClick={() => onOpen(task)} className="text-left min-w-0 flex-1">
        <span className={`block leading-snug break-words ${done ? "line-through text-[var(--ink-3)]" : "text-[var(--ink-1,#0F172A)]"}`}>
          {showTime && task.time ? <span className="font-semibold mr-1">{task.time}</span> : null}{task.title}
        </span>
        {(task.linked_entity_name || carried) && (
          <span className="block text-[10px] text-[var(--ink-3)] truncate">{carried ? "Carried to a later day" : task.linked_entity_name}</span>
        )}
      </button>
    </div>
  );
}

function MeetCard({ meet, showTime = false }) {
  return (
    <Link to="/meets" className="block rounded-md bg-violet-50 border border-violet-200 px-1.5 py-1 text-xs text-violet-900 hover:bg-violet-100">
      <span className="font-semibold">{showTime || meet.time ? `${meet.time || ""}${meet.end_time ? `–${meet.end_time}` : ""} ` : ""}</span>
      {meet.title}
      {meet.with_person && <span className="block text-[10px] text-violet-700 truncate">with {meet.with_person}</span>}
    </Link>
  );
}

function PersonCard({ person, onOpen, onToggle, onAdd }) {
  const items = [
    ...person.meetings.map((m) => ({ kind: "meet", time: m.time, m })),
    ...person.tasks.map((t) => ({ kind: "task", time: t.time, t })),
  ].sort((a, b) => (a.time || "99:99").localeCompare(b.time || "99:99"));
  return (
    <div className="rounded-xl border border-[var(--border)] bg-white" data-testid={`ws-person-${person.id || "nobody"}`}>
      <div className="px-3 py-2.5 border-b border-[var(--border)] flex items-center gap-2">
        <span className={`font-medium text-sm ${person.id ? "" : "italic text-[var(--ink-3)]"}`}>{person.name}</span>
        <Attendance state={person.attendance} />
        <span className="ml-auto text-[11px] text-[var(--ink-3)]">{person.stats.total ? `${person.stats.done}/${person.stats.total} done` : ""}</span>
        <button type="button" onClick={onAdd} aria-label={`Add a task for ${person.name}`} className="p-1.5 rounded hover:bg-[var(--surface-hover)]"><Plus size={14} /></button>
      </div>
      <div className="p-2 space-y-1.5">
        {items.length === 0 && <div className="text-xs text-[var(--ink-3)] px-1 py-2">Nothing planned{person.stats.overdue ? ` · ${person.stats.overdue} still open from earlier` : ""}</div>}
        {items.map((it) => (it.kind === "meet"
          ? <MeetCard key={`m${it.m.id}`} meet={it.m} showTime />
          : <TaskCard key={it.t.id} task={it.t} onOpen={onOpen} onToggle={onToggle} showTime />))}
      </div>
    </div>
  );
}

const field = "w-full px-3 py-2 rounded-lg border border-[var(--border)] bg-white text-sm";
const labelCls = "text-[11px] font-semibold uppercase tracking-wider text-[var(--ink-3)] block mb-1";

function PersonSelect({ id, value, onChange, choices, canUnassign, testid }) {
  return (
    <select id={id} value={value} onChange={(e) => onChange(e.target.value)} className={field} data-testid={testid}>
      {(canUnassign || !value) && <option value="">{canUnassign ? "Not assigned" : "Me"}</option>}
      {choices.map((n) => <option key={n} value={n}>{n}</option>)}
    </select>
  );
}

function AddDialog({ initial, date, choices, canUnassign, onClose, onSaved }) {
  const [form, setForm] = useState({ title: "", assigned_to: initial.person || "", date, time: initial.time || "", priority: "Medium", notes: "", remind: true });
  const [saving, setSaving] = useState(false);
  const set = (k) => (v) => setForm((f) => ({ ...f, [k]: v }));
  const save = async () => {
    if (!form.title.trim() || saving) return;
    setSaving(true);
    try {
      await api.post("/work-schedule/tasks", { ...form, remind_minutes: form.remind ? 15 : null });
      toast.success(form.assigned_to ? `Task given to ${form.assigned_to}` : "Task added");
      onSaved();
    } catch (e) {
      toast.error(e?.response?.data?.detail || "Couldn't add the task");
    } finally { setSaving(false); }
  };
  return (
    <Dialog title="Add a task" onClose={onClose} size="sm"
      footer={<><button className="btn-secondary" onClick={onClose}>Cancel</button>
        <button className="btn-primary" onClick={save} disabled={saving || !form.title.trim()} data-testid="ws-form-save">{saving ? "Adding…" : "Add task"}</button></>}>
      <div className="space-y-3">
        <div>
          <label htmlFor="ws-title" className={labelCls}>What is to be done *</label>
          <input id="ws-title" autoFocus value={form.title} onChange={(e) => set("title")(e.target.value)} onKeyDown={(e) => e.key === "Enter" && save()}
            className={field} data-testid="ws-form-title" placeholder="e.g. Call Mr Rao about the sofa" />
        </div>
        <div>
          <label htmlFor="ws-person" className={labelCls}>Who does it</label>
          <PersonSelect id="ws-person" value={form.assigned_to} onChange={set("assigned_to")} choices={choices} canUnassign={canUnassign} testid="ws-form-person" />
        </div>
        <div className="grid grid-cols-2 gap-2">
          <div>
            <label htmlFor="ws-date" className={labelCls}>Day</label>
            <input id="ws-date" type="date" value={form.date} onChange={(e) => set("date")(e.target.value)} className={field} />
          </div>
          <div>
            <label htmlFor="ws-time" className={labelCls}>Time (optional)</label>
            <input id="ws-time" type="time" value={form.time} onChange={(e) => set("time")(e.target.value)} className={field} data-testid="ws-form-time" />
          </div>
        </div>
        <div>
          <label htmlFor="ws-priority" className={labelCls}>Priority</label>
          <select id="ws-priority" value={form.priority} onChange={(e) => set("priority")(e.target.value)} className={field}>
            {PRIORITIES.map((p) => <option key={p}>{p}</option>)}
          </select>
        </div>
        <div>
          <label htmlFor="ws-notes" className={labelCls}>Notes (optional)</label>
          <input id="ws-notes" value={form.notes} onChange={(e) => set("notes")(e.target.value)} className={field} />
        </div>
        {form.time && (
          <label className="flex items-center gap-2 text-sm">
            <input type="checkbox" checked={form.remind} onChange={(e) => set("remind")(e.target.checked)} />
            Remind them 15 minutes before
          </label>
        )}
      </div>
    </Dialog>
  );
}

function EditDialog({ task, choices, canUnassign, onClose, onSave }) {
  const carried = isCarried(task);
  const initial = useMemo(() => {
    const raw = String(task.assigned_to || "").trim();
    return {
      title: task.title || "", assigned_to: choices.find((n) => n.toLowerCase() === raw.toLowerCase()) || raw,
      date: task.day || task.date || "", time: task.time || "", priority: task.priority || "Medium", done: isDone(task),
    };
  }, [task, choices]);
  const [form, setForm] = useState(initial);
  const set = (k) => (v) => setForm((f) => ({ ...f, [k]: v }));
  // Someone outside the list (a shared login, a past employee): shown, and only sent if changed.
  const people = initial.assigned_to && !choices.includes(initial.assigned_to) ? [initial.assigned_to, ...choices] : choices;
  const save = () => {
    const body = {};
    Object.keys(initial).forEach((k) => { if (form[k] !== initial[k] && !(k === "date" && !form.date)) body[k] = form[k]; });
    if (!Object.keys(body).length) { onClose(); return; }
    onSave(body);
  };
  return (
    <Dialog title={carried ? "Carried to a later day" : "Change task"} onClose={onClose} size="sm"
      footer={<>
        <Link to="/tasks" className="btn-secondary mr-auto">Open Tasks</Link>
        <button className="btn-secondary" onClick={onClose}>Close</button>
        {!carried && <button className="btn-primary" onClick={save} disabled={!form.title.trim()} data-testid="ws-edit-save">Save</button>}
      </>}>
      {carried ? (
        <p className="text-sm text-[var(--ink-2)]">"{task.title}" was not finished on {fmtDate(task.day)} and was copied to a later day. Change the newer copy instead.</p>
      ) : (
        <div className="space-y-3">
          <div>
            <label htmlFor="ws-e-title" className={labelCls}>Task</label>
            <input id="ws-e-title" value={form.title} onChange={(e) => set("title")(e.target.value)} className={field} data-testid="ws-edit-title" />
          </div>
          <div>
            <label htmlFor="ws-e-person" className={labelCls}>Who does it</label>
            <PersonSelect id="ws-e-person" value={form.assigned_to} onChange={set("assigned_to")} choices={people} canUnassign={canUnassign} testid="ws-edit-person" />
          </div>
          <div className="grid grid-cols-2 gap-2">
            <div>
              <label htmlFor="ws-e-date" className={labelCls}>Day</label>
              <input id="ws-e-date" type="date" value={form.date} onChange={(e) => set("date")(e.target.value)} className={field} data-testid="ws-edit-date" />
            </div>
            <div>
              <label htmlFor="ws-e-time" className={labelCls}>Time</label>
              <input id="ws-e-time" type="time" value={form.time} onChange={(e) => set("time")(e.target.value)} className={field} data-testid="ws-edit-time" />
            </div>
          </div>
          <div>
            <label htmlFor="ws-e-priority" className={labelCls}>Priority</label>
            <select id="ws-e-priority" value={form.priority} onChange={(e) => set("priority")(e.target.value)} className={field}>
              {PRIORITIES.map((p) => <option key={p}>{p}</option>)}
            </select>
          </div>
          <label className="flex items-center gap-2 text-sm">
            <input type="checkbox" checked={form.done} onChange={(e) => set("done")(e.target.checked)} data-testid="ws-edit-done" />
            Done
          </label>
          {(task.notes || task.linked_entity_name) && (
            <div className="text-xs text-[var(--ink-3)] space-y-1">
              {task.linked_entity_name && <div>About: {task.linked_entity_name}</div>}
              {task.notes && <div>Notes: {task.notes}</div>}
            </div>
          )}
        </div>
      )}
    </Dialog>
  );
}
