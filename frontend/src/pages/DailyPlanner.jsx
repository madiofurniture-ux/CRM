import { useEffect, useMemo, useState } from "react";
import { Link } from "react-router-dom";
import Topbar from "@/components/Topbar";
import PlannerTabs from "@/components/PlannerTabs";
import EmptyState from "@/components/EmptyState";
import Dialog from "@/components/ui/Dialog";
import { Skeleton } from "@/components/ui/skeleton";
import api, { formatApiError } from "@/lib/api";
import { fmtDate, inrFull, todayIST } from "@/lib/format";
import { toast } from "sonner";
import { ChevronLeft, ChevronRight, Calendar, RotateCcw, Plus, PartyPopper, ListTodo, History, FileText, CalendarClock, Snowflake, Bell, PhoneCall } from "lucide-react";
import { dueLabel } from "@/lib/leadResponse";
import {
  PRIORITIES, shiftDate, dayLabel, hourLabel, hourOf, pad, isDone, nowHourIST, TaskCard, MeetCard, StockCard, Stat,
} from "@/components/schedule/cards";

/**
 * Daily Planner = the signed-in person's whole day (docs/WORK_SCHEDULER.md "My day"): their tasks and lead follow-ups
 * by the hour, meetings, quotation follow-ups due, goods to receive and deliveries to make, and what is still open from
 * earlier days. GET /my-day; tasks are added with /daily-planner and moved with /work-schedule/tasks/{id}.
 */
const emptyForm = { title: "", priority: "Medium", time: "", notes: "", remind: true };

export default function DailyPlanner() {
  const [date, setDate] = useState(todayIST());
  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(true);
  const [quickTitle, setQuickTitle] = useState("");
  const [adding, setAdding] = useState(false);
  const [showCreate, setShowCreate] = useState(false);
  const [form, setForm] = useState(emptyForm);
  const [editing, setEditing] = useState(null);
  const [rollingOver, setRollingOver] = useState(false);
  const [teams, setTeams] = useState([]);
  const [teammates, setTeammates] = useState([]);

  const load = () => {
    setLoading(true);
    api.get("/my-day", { params: { date } }).then(({ data }) => setData(data))
      .catch(() => { toast.error("Couldn't load your day"); setData(null); })
      .finally(() => setLoading(false));
  };
  useEffect(load, [date]); // eslint-disable-line
  useEffect(() => {
    api.get("/teams").then(({ data }) => setTeams(data)).catch(() => {});
    api.get("/users/directory").then(({ data }) => setTeammates(data)).catch(() => {});
  }, []);

  const me = data?.me;
  const tasks = useMemo(() => me?.tasks || [], [me]);
  const hours = data ? Array.from({ length: data.end_hour - data.start_hour }, (_, i) => data.start_hour + i) : [];
  const done = tasks.filter(isDone).length;
  const rate = tasks.length ? Math.round((done / tasks.length) * 100) : 0;
  const nothing = data && !tasks.length && !me?.meetings?.length && !data.stock.length && !data.quote_followups.length;

  // A cold deal booked for tomorrow: the lead's date (its one Follow-up task, for the lead's owner) or the quotation's
  // next follow-up. It leaves "going cold" and shows on tomorrow's day; booking is a plan, not contact.
  const bookColdFollowUp = async (r) => {
    const when = shiftDate(todayIST(), 1);
    try {
      await (r.kind === "lead" ? api.put(`/leads/${r.id}`, { follow_up_date: when })
                               : api.put(`/quotes/${r.id}`, { next_follow_up: when }));
      toast.success(`${r.name}: follow-up booked for tomorrow`);
      load();
    } catch (e) {
      toast.error(formatApiError(e.response?.data?.detail) || "Couldn't book the follow-up");
    }
  };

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
  const toggle = async (task) => {
    try { await api.patch(`/daily-planner/${task.id}/toggle`, {}); } catch { toast.error("Couldn't update task"); }
    load();
  };
  const quickAdd = async (e) => {
    e.preventDefault();
    const title = quickTitle.trim();
    if (!title || adding) return;
    setAdding(true);
    try {
      await api.post("/daily-planner", { title, date, priority: "Medium" });
      setQuickTitle("");
      load();
    } catch { toast.error("Couldn't add task"); }
    finally { setAdding(false); }
  };
  const openCreate = (time = "") => { setForm({ ...emptyForm, time }); setShowCreate(true); };
  const createFull = async () => {
    if (!form.title.trim() || adding) return;
    setAdding(true);
    try {
      await api.post("/daily-planner", {
        title: form.title, priority: form.priority, notes: form.notes, date, time_slot: form.time,
        remind_minutes: form.time && form.remind ? 15 : null,
      });
      toast.success("Task added");
      setShowCreate(false);
      load();
    } catch { toast.error("Couldn't add task"); }
    finally { setAdding(false); }
  };
  const rollover = async () => {
    setRollingOver(true);
    try {
      const { data } = await api.post("/daily-planner/rollover", {});
      toast.success(data.rolled_over > 0 ? `Rolled over ${data.rolled_over} task${data.rolled_over === 1 ? "" : "s"}` : "Nothing to roll over");
      load();
    } catch { toast.error("Rollover failed"); }
    finally { setRollingOver(false); }
  };

  // Everything with a time goes in its hour; the rest under "Any time".
  const slot = (h) => ({
    meetings: (me?.meetings || []).filter((m) => hourOf(m.time) === h),
    tasks: tasks.filter((t) => hourOf(t.time) === h),
    quotes: (data?.quote_followups || []).filter((q) => hourOf(q.time) === h && !q.late),
  });
  const anyTime = {
    meetings: (me?.meetings || []).filter((m) => !m.time),
    tasks: tasks.filter((t) => !t.time),
    quotes: (data?.quote_followups || []).filter((q) => !q.time || q.late),
  };
  const nowH = data?.is_today ? nowHourIST() : -1;

  return (
    <>
      <Topbar title="Daily Planner" subtitle={`${dayLabel(date)} · your day`} />
      <PlannerTabs />
      <div className="p-4 md:p-6 grid grid-cols-1 lg:grid-cols-[minmax(0,1fr)_300px] gap-6 items-start" data-testid="daily-planner-page">
        <div className="space-y-4 min-w-0">
          <div className="flex flex-wrap items-center gap-2">
            <button onClick={() => setDate(shiftDate(date, -1))} aria-label="Previous day" className="p-2 rounded-lg border border-[var(--border)] hover:bg-[var(--surface-hover)]" data-testid="dp-prev-day">
              <ChevronLeft size={16} />
            </button>
            <button onClick={() => setDate(todayIST())} className="px-3 py-2 rounded-lg border border-[var(--border)] text-sm font-medium hover:bg-[var(--surface-hover)]" data-testid="dp-today">Today</button>
            <button onClick={() => setDate(shiftDate(date, 1))} aria-label="Next day" className="p-2 rounded-lg border border-[var(--border)] hover:bg-[var(--surface-hover)]" data-testid="dp-next-day">
              <ChevronRight size={16} />
            </button>
            <div className="relative">
              <input type="date" value={date} onChange={(e) => e.target.value && setDate(e.target.value)} aria-label="Day"
                className="pl-8 pr-3 py-2 rounded-lg border border-[var(--border)] text-sm bg-white" data-testid="dp-date-picker" />
              <Calendar size={14} className="absolute left-2.5 top-1/2 -translate-y-1/2 text-[var(--ink-3)] pointer-events-none" />
            </div>
            <button onClick={rollover} disabled={rollingOver}
              className="ml-auto flex items-center gap-1.5 px-3 py-2 rounded-lg border border-[var(--border)] text-sm hover:bg-[var(--surface-hover)] disabled:opacity-60"
              data-testid="dp-rollover" title="Copy yesterday's unfinished tasks to today">
              <RotateCcw size={14} /> {rollingOver ? "Rolling over…" : "Bring yesterday's unfinished"}
            </button>
          </div>

          {data && (
            <div className="grid grid-cols-2 sm:grid-cols-4 gap-2" data-testid="dp-stats">
              <div className="rounded-xl border border-[var(--border)] bg-white px-3 py-2 col-span-2 sm:col-span-1">
                <div className="text-[11px] uppercase tracking-wider text-[var(--ink-3)] font-semibold">Tasks done</div>
                <div className="flex items-center gap-1.5 text-lg font-heading font-semibold">
                  {done}/{tasks.length}{rate === 100 && tasks.length > 0 && <PartyPopper size={15} className="text-[var(--moss)]" />}
                </div>
                <div className="h-1.5 rounded-full bg-[var(--surface-2)] overflow-hidden mt-1">
                  <div className={`h-full ${rate === 100 ? "bg-[var(--moss)]" : "bg-[var(--brand)]"}`} style={{ width: `${rate}%` }} />
                </div>
              </div>
              <Stat label="Meetings" value={me?.stats?.meetings} />
              <Stat label="Quote follow-ups" value={data.quote_followups.length} />
              <Stat label="Goods in / out" value={data.stock.length} />
            </div>
          )}

          <form onSubmit={quickAdd} className="flex gap-2">
            <input value={quickTitle} onChange={(e) => setQuickTitle(e.target.value)} aria-label="Quick add a task"
              placeholder="Quick-add a task and press Enter…"
              className="flex-1 px-3 py-2.5 rounded-lg border border-[var(--border)] bg-white text-sm outline-none focus:border-[var(--brand)]"
              data-testid="dp-quick-add" />
            <button type="button" onClick={() => openCreate("")} className="px-3 py-2.5 rounded-lg border border-[var(--border)] hover:bg-[var(--surface-hover)]" title="Add with a time" aria-label="Add a task with a time" data-testid="dp-open-create">
              <Plus size={16} />
            </button>
          </form>

          {loading && !data ? (
            <div className="space-y-2">{Array.from({ length: 4 }).map((_, i) => <Skeleton key={i} className="h-12 w-full rounded-lg" />)}</div>
          ) : !data ? (
            <EmptyState icon={CalendarClock} title="Your day couldn't be loaded" action={<button className="btn-secondary" onClick={load}>Try again</button>} />
          ) : (
            <>
              {data.stock.length > 0 && (
                <section className="rounded-xl border border-[var(--border)] bg-white p-3" data-testid="dp-stock">
                  <h2 className="text-[11px] font-semibold uppercase tracking-wider text-[var(--ink-3)] mb-2">Goods to receive and deliver</h2>
                  <div className="grid grid-cols-1 sm:grid-cols-2 gap-1.5">{data.stock.map((i) => <StockCard key={`${i.kind}${i.id}`} item={i} />)}</div>
                </section>
              )}
              {nothing && <EmptyState icon={ListTodo} title="Nothing planned yet" hint="Add a task above, or tap an hour below to plan it at that time." />}
              <section className="rounded-xl border border-[var(--border)] bg-white divide-y divide-[var(--border)]" data-testid="dp-timeline">
                <Slot label="Any time" items={anyTime} onToggle={toggle} onOpen={setEditing} onAdd={() => openCreate("")} testid="dp-slot-any" />
                {hours.map((h) => (
                  <Slot key={h} label={hourLabel(h)} now={h === nowH} items={slot(h)} onToggle={toggle} onOpen={setEditing}
                    onAdd={() => openCreate(pad(h))} testid={`dp-slot-${h}`} />
                ))}
              </section>
              {(me?.overdue || []).length > 0 && (
                <section className="rounded-xl border border-[var(--border)] bg-white" data-testid="dp-earlier">
                  <div className="px-4 py-3 border-b border-[var(--border)] flex items-center gap-2">
                    <History size={15} className="text-[var(--danger)]" />
                    <h2 className="text-sm font-semibold">Still open from earlier days ({me.overdue.length})</h2>
                  </div>
                  <ul className="divide-y divide-[var(--border)]">
                    {me.overdue.map((t) => (
                      <li key={t.id} className="px-4 py-2.5 flex flex-wrap items-center gap-2 text-sm">
                        <span className="font-medium">{t.title}</span>
                        <span className="text-xs text-[var(--ink-3)]">was for {fmtDate(t.day)}</span>
                        <button className="ml-auto btn-secondary text-xs" data-testid={`dp-plan-${t.id}`}
                          onClick={() => change(t, { date, time: "" }, `Planned for ${dayLabel(date).toLowerCase()}`)}>
                          Plan for {dayLabel(date).toLowerCase()}
                        </button>
                      </li>
                    ))}
                  </ul>
                </section>
              )}
              {data.alerts?.count > 0 && (
                <section className="rounded-xl border border-[var(--border)] bg-white" data-testid="dp-alerts">
                  <div className="px-4 py-3 border-b border-[var(--border)] flex items-center gap-2">
                    <Bell size={15} className="text-[var(--danger)]" />
                    <h2 className="text-sm font-semibold">Due today & overdue ({data.alerts.count})</h2>
                    <span className="text-xs text-[var(--ink-3)]">your own follow-ups, orders and quotes</span>
                    <Link to="/alerts" className="ml-auto text-xs text-[var(--brand)] font-medium">See all →</Link>
                  </div>
                  <ul className="divide-y divide-[var(--border)]">
                    {data.alerts.rows.map((r, i) => (
                      <li key={i} className="px-4 py-2.5 flex flex-wrap items-center gap-2 text-sm">
                        <span className={r.group === "overdue" ? "text-[var(--danger)]" : ""}>{r.icon}</span>
                        <span className="font-medium">{r.title}</span>
                        <span className="text-xs text-[var(--ink-3)]">{r.detail}</span>
                      </li>
                    ))}
                  </ul>
                </section>
              )}
              {data.not_contacted?.count > 0 && (
                <section className="rounded-xl border border-[var(--border)] bg-white" data-testid="dp-not-contacted">
                  <div className="px-4 py-3 border-b border-[var(--border)] flex items-center gap-2">
                    <PhoneCall size={15} className="text-red-600" />
                    <h2 className="text-sm font-semibold">Your new leads not contacted yet ({data.not_contacted.count})</h2>
                    <span className="text-xs text-[var(--ink-3)]">no call, message or visit since they came in</span>
                  </div>
                  <ul className="divide-y divide-[var(--border)]">
                    {data.not_contacted.rows.map((r) => (
                      <li key={r.id} className="px-4 py-2.5 flex flex-wrap items-center gap-2 text-sm" data-testid={`dp-not-contacted-${r.id}`}>
                        <Link to={`/leads/${r.id}`} className="font-medium hover:underline">{r.name}</Link>
                        <span className="text-xs text-[var(--ink-3)]">{[r.phone, r.source].filter(Boolean).join(" · ")}</span>
                        <span className={`ml-auto text-xs font-semibold ${r.state === "overdue" ? "text-[var(--danger)]" : r.state === "due_soon" ? "text-amber-700" : "text-[var(--ink-3)]"}`}>
                          {r.state === "overdue" ? `Was due by ${dueLabel(r.response_due_at)}` : `Contact by ${dueLabel(r.response_due_at)}`}
                        </span>
                      </li>
                    ))}
                  </ul>
                </section>
              )}
              {data.going_cold?.count > 0 && (
                <section className="rounded-xl border border-[var(--border)] bg-white" data-testid="dp-going-cold">
                  <div className="px-4 py-3 border-b border-[var(--border)] flex items-center gap-2">
                    <Snowflake size={15} className="text-blue-600" />
                    <h2 className="text-sm font-semibold">Your deals going cold ({data.going_cold.count})</h2>
                    <span className="text-xs text-[var(--ink-3)]">no call, note or stage change for {data.going_cold.thresholds.needs_attention}+ days</span>
                    <Link to="/follow-ups?bucket=going_cold" className="ml-auto text-xs text-[var(--brand)] font-medium">See all →</Link>
                  </div>
                  <ul className="divide-y divide-[var(--border)]">
                    {data.going_cold.rows.map((r) => (
                      <li key={`${r.kind}-${r.id}`} className="px-4 py-2.5 flex flex-wrap items-center gap-2 text-sm">
                        <Link to={r.kind === "lead" ? `/leads/${r.id}` : `/quotes/ws/${r.id}`} className="font-medium hover:underline">
                          {r.name}
                        </Link>
                        <span className="text-xs text-[var(--ink-3)]">
                          {[r.kind === "lead" ? "Lead" : `Quotation ${r.ref}`, r.division, r.value ? inrFull(r.value) : ""].filter(Boolean).join(" · ")}
                        </span>
                        <span className={`ml-auto text-xs font-semibold ${r.bucket === "at_risk" ? "text-[var(--danger)]" : "text-blue-700"}`}>
                          {r.idle_days} days quiet
                        </span>
                        <button className="btn-secondary text-xs" data-testid={`dp-cold-plan-${r.id}`}
                          onClick={() => bookColdFollowUp(r)}>Follow up tomorrow</button>
                        <div className="basis-full text-xs text-[var(--ink-3)]">Next: {r.next_action}</div>
                      </li>
                    ))}
                  </ul>
                </section>
              )}
            </>
          )}
        </div>

        <div className="bg-[var(--surface)] border border-blue-100/80 rounded-2xl p-4 lg:sticky lg:top-20">
          <h2 className="font-heading font-bold text-[var(--ink)] tracking-tight mb-1">Team follow-through</h2>
          <p className="text-xs text-[var(--ink-3)] mb-3">See everyone's day in the <Link to="/work-schedule" className="underline">Work Scheduler</Link>.</p>
          {teammates.length === 0 || !teams.some((t) => t.active && teammates.some((u) => u.team_id === t.id)) ? (
            <div className="text-sm text-[var(--ink-3)]">No teammates assigned to a team yet.</div>
          ) : (
            <div className="space-y-3">
              {teams.filter((t) => t.active).map((team) => {
                const members = teammates.filter((u) => u.team_id === team.id);
                if (members.length === 0) return null;
                return (
                  <div key={team.id}>
                    <div className="text-[11px] uppercase tracking-wider text-[var(--ink-3)] font-semibold mb-1.5">{team.name}</div>
                    <div className="space-y-1.5">
                      {members.map((m) => (
                        <div key={m.id} className="flex items-center gap-2">
                          <div className="w-7 h-7 rounded-full flex items-center justify-center text-white text-[11px] font-heading font-bold shrink-0" style={{ background: m.color || "#0062D2" }}>
                            {m.icon || m.name?.[0]}
                          </div>
                          <span className="text-sm text-[var(--ink-2)] truncate">{m.name}</span>
                        </div>
                      ))}
                    </div>
                  </div>
                );
              })}
            </div>
          )}
        </div>
      </div>

      {showCreate && (
        <Dialog title={`New task · ${dayLabel(date)}`} onClose={() => setShowCreate(false)} size="sm"
          footer={<><button className="btn-secondary" onClick={() => setShowCreate(false)}>Cancel</button>
            <button onClick={createFull} disabled={adding || !form.title.trim()} className="btn-primary" data-testid="dp-form-save">{adding ? "Adding…" : "Add task"}</button></>}>
          <div className="space-y-3">
            <Field id="dp-title" label="What is to be done *">
              <input id="dp-title" autoFocus value={form.title} onChange={(e) => setForm({ ...form, title: e.target.value })} className={input} data-testid="dp-form-title" />
            </Field>
            <div className="grid grid-cols-2 gap-2">
              <Field id="dp-time" label="Time (optional)">
                <input id="dp-time" type="time" value={form.time} onChange={(e) => setForm({ ...form, time: e.target.value })} className={input} data-testid="dp-form-time" />
              </Field>
              <Field id="dp-priority" label="Priority">
                <select id="dp-priority" value={form.priority} onChange={(e) => setForm({ ...form, priority: e.target.value })} className={input}>
                  {PRIORITIES.map((p) => <option key={p}>{p}</option>)}
                </select>
              </Field>
            </div>
            <Field id="dp-notes" label="Notes (optional)">
              <input id="dp-notes" value={form.notes} onChange={(e) => setForm({ ...form, notes: e.target.value })} className={input} />
            </Field>
            {form.time && (
              <label className="flex items-center gap-2 text-sm">
                <input type="checkbox" checked={form.remind} onChange={(e) => setForm({ ...form, remind: e.target.checked })} />
                Remind me 15 minutes before
              </label>
            )}
          </div>
        </Dialog>
      )}
      {editing && <MoveDialog task={editing} onClose={() => setEditing(null)}
        onSave={async (body) => { if (await change(editing, body, "Saved")) setEditing(null); }} />}
    </>
  );
}

const input = "w-full px-3 py-2 rounded-lg border border-[var(--border)] bg-white text-sm";

function Field({ id, label, children }) {
  return (
    <div>
      <label htmlFor={id} className="text-[11px] font-semibold uppercase tracking-wider text-[var(--ink-3)] block mb-1">{label}</label>
      {children}
    </div>
  );
}

function Slot({ label, items, now = false, onToggle, onOpen, onAdd, testid }) {
  const empty = !items.meetings.length && !items.tasks.length && !items.quotes.length;
  return (
    <div className={`group flex gap-3 px-3 ${empty ? "py-1.5" : "py-2.5"} ${now ? "bg-[var(--brand-soft)]" : ""}`} data-testid={testid}>
      <div className={`w-16 shrink-0 text-xs pt-0.5 ${now ? "text-[var(--brand)] font-semibold" : "text-[var(--ink-3)]"}`}>{label}</div>
      <div className="flex-1 min-w-0 space-y-1.5">
        {items.meetings.map((m) => <MeetCard key={m.id} meet={m} showTime />)}
        {items.quotes.map((q) => (
          <Link key={q.id} to={q.link} className="flex items-start gap-1.5 rounded-md border border-sky-200 bg-sky-50 px-1.5 py-1 text-xs text-sky-900 hover:bg-sky-100" data-testid={`dp-quote-${q.id}`}>
            <FileText size={14} className="mt-px shrink-0" aria-hidden="true" />
            <span>Follow up quotation {q.quote_no} · {q.customer}{q.late && <span className="text-[var(--danger)] font-semibold"> · was due {fmtDate(q.date)}</span>}</span>
          </Link>
        ))}
        {items.tasks.map((t) => <TaskCard key={t.id} task={t} onOpen={onOpen} onToggle={onToggle} showTime />)}
      </div>
      <button type="button" onClick={onAdd} aria-label={`Add a task ${label === "Any time" ? "" : `at ${label}`}`.trim()}
        className="self-start p-1 rounded text-[var(--ink-3)] opacity-40 group-hover:opacity-100 focus:opacity-100 hover:bg-[var(--surface-hover)]">
        <Plus size={14} />
      </button>
    </div>
  );
}

function MoveDialog({ task, onClose, onSave }) {
  const [f, setF] = useState({ date: task.day || task.date || "", time: task.time || "", done: isDone(task) });
  const save = () => {
    const body = {};
    if (f.date && f.date !== (task.day || task.date)) body.date = f.date;
    if (f.time !== (task.time || "")) body.time = f.time;
    if (f.done !== isDone(task)) body.done = f.done;
    if (!Object.keys(body).length) { onClose(); return; }
    onSave(body);
  };
  return (
    <Dialog title={task.title} onClose={onClose} size="sm"
      footer={<><Link to="/tasks" className="btn-secondary mr-auto">Open Tasks</Link>
        <button className="btn-secondary" onClick={onClose}>Close</button>
        <button className="btn-primary" onClick={save} data-testid="dp-move-save">Save</button></>}>
      <div className="space-y-3">
        <div className="grid grid-cols-2 gap-2">
          <Field id="dp-m-date" label="Day"><input id="dp-m-date" type="date" value={f.date} onChange={(e) => setF({ ...f, date: e.target.value })} className={input} /></Field>
          <Field id="dp-m-time" label="Time"><input id="dp-m-time" type="time" value={f.time} onChange={(e) => setF({ ...f, time: e.target.value })} className={input} /></Field>
        </div>
        <label className="flex items-center gap-2 text-sm">
          <input type="checkbox" checked={f.done} onChange={(e) => setF({ ...f, done: e.target.checked })} /> Done
        </label>
        {(task.linked_entity_name || task.notes) && (
          <div className="text-xs text-[var(--ink-3)] space-y-1">
            {task.linked_entity_name && <div>About: {task.linked_entity_name}</div>}
            {task.notes && <div>Notes: {task.notes}</div>}
          </div>
        )}
      </div>
    </Dialog>
  );
}
