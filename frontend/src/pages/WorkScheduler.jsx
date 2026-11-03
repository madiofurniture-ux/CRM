import { useEffect, useMemo, useState } from "react";
import { Link } from "react-router-dom";
import Topbar from "@/components/Topbar";
import PlannerTabs from "@/components/PlannerTabs";
import Dialog from "@/components/ui/Dialog";
import EmptyState from "@/components/EmptyState";
import { Skeleton } from "@/components/ui/skeleton";
import api from "@/lib/api";
import { fmtDate, todayIST } from "@/lib/format";
import {
  PRIORITIES, ATTENDANCE, shiftDate, dayLabel, hourLabel, hourOf, pad, isDone, isCarried, nowHourIST,
  TaskCard, MeetCard, StockCard, Stat, Attendance,
} from "@/components/schedule/cards";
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
  const [mode, setMode] = useState("day");          // day | week
  const [week, setWeek] = useState(null);

  const load = () => {
    setLoading(true);
    const req = mode === "week"
      ? api.get("/work-schedule/week", { params: { start: date } }).then(({ data }) => setWeek(data))
      : api.get("/work-schedule", { params: { date } }).then(({ data }) => setData(data));
    req.catch((e) => { toast.error(e?.response?.data?.detail || "Couldn't load the schedule"); if (mode === "week") setWeek(null); else setData(null); })
      .finally(() => setLoading(false));
  };
  useEffect(load, [date, mode]); // eslint-disable-line
  const step = mode === "week" ? 7 : 1;

  const shown = view || (narrow ? "list" : "timeline");
  const people = useMemo(() => {
    const q = query.trim().toLowerCase();
    return (data?.people || []).filter((p) => !q || p.name.toLowerCase().includes(q));
  }, [data, query]);
  const board = mode === "week" ? week : data;
  const choices = useMemo(() => (board?.people || []).filter((p) => p.id).map((p) => p.name), [board]);
  const weekPeople = useMemo(() => {
    const q = query.trim().toLowerCase();
    return (week?.people || []).filter((p) => !q || p.name.toLowerCase().includes(q));
  }, [week, query]);
  const earlier = useMemo(() => (data?.people || []).flatMap((p) => p.overdue.map((t) => ({ ...t, person: p.name }))), [data]);
  const hours = data ? Array.from({ length: data.end_hour - data.start_hour }, (_, i) => data.start_hour + i) : [];
  const stats = data?.stats || {};
  // A team of one (or no team) is just "your day": no team words, no "nothing planned" count.
  const scope = board && choices.length <= 1 ? "own" : board?.scope || "own";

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
  const dropOnDay = (person, day) => {
    const id = dragId;
    setDragId(""); setOver("");
    let from = null; let task = null;
    (week?.people || []).forEach((p) => Object.values(p.days).forEach((c) => {
      const t = c.tasks.find((x) => x.id === id);
      if (t) { from = p; task = t; }
    }));
    if (!task || isCarried(task)) return;
    const samePerson = from.id === person.id;
    if (samePerson && task.day === day) return;
    change(task, { date: day, ...(samePerson ? {} : { assigned_to: person.id ? person.name : "" }) },
      `${person.id ? person.name : "Not assigned"} · ${dayLabel(day)}`);
  };

  const who = scope === "all" ? "everyone" : scope === "team" ? "your team" : mode === "week" ? "your week" : "your day";
  const subtitle = `${mode === "week" && week ? `Week of ${fmtDate(week.start)}` : dayLabel(date)} · ${who}`;
  return (
    <>
      <Topbar title="Work Scheduler" subtitle={subtitle} onAdd={() => setAdding({ person: choices.length === 1 ? choices[0] : "", time: "" })} addLabel="Add task" />
      <PlannerTabs />
      <div className="p-4 md:p-6 space-y-4 min-w-0" data-testid="work-schedule-page">
        <div className="flex flex-wrap items-center gap-2">
          <button onClick={() => setDate(shiftDate(date, -step))} aria-label={mode === "week" ? "Previous week" : "Previous day"} className="p-2 rounded-lg border border-[var(--border)] hover:bg-[var(--surface-hover)]" data-testid="ws-prev-day">
            <ChevronLeft size={16} />
          </button>
          <button onClick={() => setDate(todayIST())} className="px-3 py-2 rounded-lg border border-[var(--border)] text-sm font-medium hover:bg-[var(--surface-hover)]" data-testid="ws-today">Today</button>
          <button onClick={() => setDate(shiftDate(date, step))} aria-label={mode === "week" ? "Next week" : "Next day"} className="p-2 rounded-lg border border-[var(--border)] hover:bg-[var(--surface-hover)]" data-testid="ws-next-day">
            <ChevronRight size={16} />
          </button>
          <div className="relative">
            <input type="date" value={date} onChange={(e) => e.target.value && setDate(e.target.value)} aria-label="Day"
              className="pl-8 pr-3 py-2 rounded-lg border border-[var(--border)] text-sm bg-white" data-testid="ws-date-picker" />
            <Calendar size={14} className="absolute left-2.5 top-1/2 -translate-y-1/2 text-[var(--ink-3)] pointer-events-none" />
          </div>
          {(board?.people || []).length > 3 && (
            <div className="relative">
              <input value={query} onChange={(e) => setQuery(e.target.value)} placeholder="Find a person" aria-label="Find a person"
                className="pl-8 pr-3 py-2 rounded-lg border border-[var(--border)] text-sm bg-white w-40" data-testid="ws-search" />
              <Search size={14} className="absolute left-2.5 top-1/2 -translate-y-1/2 text-[var(--ink-3)] pointer-events-none" />
            </div>
          )}
          <div className="ml-auto inline-flex rounded-lg border border-[var(--border)] overflow-hidden" role="group" aria-label="Day or week">
            {[["day", "Day"], ["week", "Week"]].map(([k, label]) => (
              <button key={k} onClick={() => setMode(k)} aria-pressed={mode === k} data-testid={`ws-mode-${k}`}
                className={`px-3 py-2 text-sm ${mode === k ? "bg-[var(--brand)] text-white" : "hover:bg-[var(--surface-hover)]"}`}>{label}</button>
            ))}
          </div>
          {mode === "day" && <div className="inline-flex rounded-lg border border-[var(--border)] overflow-hidden" role="group" aria-label="View">
            <button onClick={() => setView("timeline")} aria-pressed={shown === "timeline"} data-testid="ws-view-timeline"
              className={`px-3 py-2 text-sm flex items-center gap-1.5 ${shown === "timeline" ? "bg-[var(--brand)] text-white" : "hover:bg-[var(--surface-hover)]"}`}>
              <LayoutGrid size={14} /> By hour
            </button>
            <button onClick={() => setView("list")} aria-pressed={shown === "list"} data-testid="ws-view-list"
              className={`px-3 py-2 text-sm flex items-center gap-1.5 ${shown === "list" ? "bg-[var(--brand)] text-white" : "hover:bg-[var(--surface-hover)]"}`}>
              <List size={14} /> By person
            </button>
          </div>}
        </div>

        {mode === "week" ? (
          <WeekView week={week} loading={loading} people={weekPeople} load={load} dragId={dragId} over={over} setOver={setOver}
            onDrop={dropOnDay} onDragStart={setDragId} onOpen={setEditing} onToggle={toggle}
            onAdd={(person, day) => setAdding({ person: person.id ? person.name : "", time: "", date: day })} />
        ) : (<>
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

        {data?.stock?.length > 0 && (
          <section className="rounded-xl border border-[var(--border)] bg-white p-3" data-testid="ws-stock-lane">
            <h2 className="text-[11px] font-semibold uppercase tracking-wider text-[var(--ink-3)] mb-2">Goods in &amp; out</h2>
            <div className="grid grid-cols-1 sm:grid-cols-2 xl:grid-cols-4 gap-1.5">
              {data.stock.map((i) => <StockCard key={`${i.kind}${i.id}`} item={i} showPerson />)}
            </div>
          </section>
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
        </>)}
        {board && scope === "own" && (
          <p className="text-xs text-[var(--ink-3)]">You see your own {mode === "week" ? "week" : "day"} here. Admins and team managers see everyone they look after.</p>
        )}
      </div>

      {adding && (
        <AddDialog initial={adding} date={adding.date || date} choices={choices} canUnassign={board?.scope === "all"} onClose={() => setAdding(null)}
          onSaved={() => { setAdding(null); load(); }} />
      )}
      {editing && (
        <EditDialog task={editing} choices={choices} canUnassign={board?.scope === "all"} onClose={() => setEditing(null)}
          onSave={async (body) => { if (await change(editing, body, "Saved")) setEditing(null); }} />
      )}
    </>
  );
}

const DAY_NAME = new Intl.DateTimeFormat("en-IN", { weekday: "short", day: "numeric", timeZone: "UTC" });

function WeekView({ week, loading, people, load, dragId, over, setOver, onDrop, onDragStart, onOpen, onToggle, onAdd }) {
  if (loading && !week) return <div className="space-y-2">{[0, 1, 2, 3].map((i) => <Skeleton key={i} className="h-16 w-full" />)}</div>;
  if (!week) return <EmptyState icon={CalendarClock} title="The week couldn't be loaded" action={<button className="btn-secondary" onClick={load}>Try again</button>} />;
  const st = week.stats;
  const hasStock = week.days.some((d) => (week.stock[d] || []).length);
  const cell = "border-b border-l border-[var(--border)] p-1.5 min-h-[72px] space-y-1";
  return (
    <>
      <div className="grid grid-cols-2 sm:grid-cols-4 gap-2" data-testid="ws-stats">
        <Stat label="Tasks this week" value={st.total} />
        <Stat label="Done" value={`${st.done}${st.total ? ` · ${Math.round(st.completion_rate)}%` : ""}`} tone="text-emerald-700" />
        <Stat label="Still open" value={st.open} />
        <Stat label="Meetings" value={st.meetings} />
      </div>
      {people.length === 0 ? <EmptyState icon={Users} title="Nobody matches" hint="Clear the search to see everyone." /> : (
        <div className="rounded-xl border border-[var(--border)] bg-white overflow-x-auto" data-testid="ws-week">
          <div className="grid" style={{ gridTemplateColumns: "150px repeat(7, minmax(140px, 1fr))", minWidth: 150 + 7 * 140 }}>
            <div className="sticky left-0 z-10 bg-[var(--surface-2,#F8FAFC)] px-3 py-2 text-[11px] font-semibold uppercase tracking-wider text-[var(--ink-3)] border-b border-[var(--border)]">Person</div>
            {week.days.map((d) => (
              <div key={d} className={`px-3 py-2 border-b border-l border-[var(--border)] ${d === week.today ? "bg-[var(--brand-soft)] text-[var(--brand)]" : "bg-[var(--surface-2,#F8FAFC)] text-[var(--ink-3)]"}`}>
                <div className="text-[11px] font-semibold uppercase tracking-wider">{DAY_NAME.format(new Date(d + "T00:00:00Z"))}</div>
                <div className="text-[10px]">{week.per_day[d].total ? `${week.per_day[d].done}/${week.per_day[d].total} done` : "—"}{week.per_day[d].meetings ? ` · ${week.per_day[d].meetings} mtg` : ""}</div>
              </div>
            ))}
            {hasStock && (
              <>
                <div className="sticky left-0 z-10 bg-white border-b border-[var(--border)] px-3 py-2 text-sm font-medium">Goods in &amp; out</div>
                {week.days.map((d) => (
                  <div key={d} className={cell} data-testid={`ws-week-stock-${d}`}>
                    {(week.stock[d] || []).map((i) => <StockCard key={`${i.kind}${i.id}`} item={i} showPerson />)}
                  </div>
                ))}
              </>
            )}
            {people.map((p) => {
              const key = p.id || "nobody";
              return (
                <WeekRow key={key} person={p} days={week.days} cell={cell} dragId={dragId} over={over} setOver={setOver}
                  onDrop={onDrop} onDragStart={onDragStart} onOpen={onOpen} onToggle={onToggle} onAdd={onAdd} />
              );
            })}
          </div>
        </div>
      )}
    </>
  );
}

function WeekRow({ person, days, cell, dragId, over, setOver, onDrop, onDragStart, onOpen, onToggle, onAdd }) {
  const key = person.id || "nobody";
  return (
    <>
      <div className="sticky left-0 z-10 bg-white border-b border-[var(--border)] px-3 py-2 flex flex-col justify-center" data-testid={`ws-week-row-${key}`}>
        <span className={`text-sm font-medium truncate ${person.id ? "" : "italic text-[var(--ink-3)]"}`}>{person.name}</span>
        <span className="text-[11px] text-[var(--ink-3)]">{person.stats.total ? `${person.stats.done}/${person.stats.total} done` : "Nothing planned"}</span>
      </div>
      {days.map((d) => {
        const c = person.days[d];
        const id = `${key}|${d}`;
        return (
          <div key={d} data-testid={`ws-week-cell-${key}-${d}`}
            className={`group relative ${cell} ${over === id ? "bg-[var(--brand-soft)]" : c.leave ? "bg-amber-50/60" : ""}`}
            onDragOver={(e) => { if (dragId) { e.preventDefault(); if (over !== id) setOver(id); } }}
            onDragLeave={() => over === id && setOver("")}
            onDrop={(e) => { e.preventDefault(); onDrop(person, d); }}>
            {c.leave && <div className="text-[10px] font-semibold text-amber-700">On leave</div>}
            {c.meetings.map((m) => <MeetCard key={m.id} meet={m} showTime />)}
            {c.tasks.map((t) => <TaskCard key={t.id} task={t} onOpen={onOpen} onToggle={onToggle} onDragStart={onDragStart} showTime />)}
            <button type="button" onClick={() => onAdd(person, d)} aria-label={`Add a task for ${person.name} on ${dayLabel(d)}`}
              className="absolute bottom-1 right-1 p-1 rounded text-[var(--ink-3)] opacity-0 group-hover:opacity-100 focus:opacity-100 hover:bg-[var(--surface-hover)]">
              <Plus size={13} />
            </button>
          </div>
        );
      })}
    </>
  );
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
