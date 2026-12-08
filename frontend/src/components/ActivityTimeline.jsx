import { useCallback, useEffect, useRef, useState } from "react";
import api from "@/lib/api";
import { toast } from "sonner";
import { CheckCircle2, Circle, Flag, ListTodo, MessageCircle, MessageSquareText, Phone, StickyNote } from "lucide-react";
import StarRating, { starsFromPct } from "@/components/StarRating";
import { useAuth } from "@/context/AuthContext";
import { fmtDate, fmtRelativeDateTime, todayIST } from "@/lib/format";
import { newRequestId } from "@/lib/requestId";

const NOTE_KINDS = ["Note", "Phone", "WhatsApp", "Email", "Meeting", "Site Visit",
  "Price Discussion", "Design Discussion", "Negotiation", "Payment", "Order Confirmation", "Other"];
const CALL_TYPES = ["Follow-up", "Inbound", "Cold call"];
const CALL_OUTCOMES = ["Interested", "Callback", "Not interested", "No answer", "Busy", "Wrong number"];

const TYPE_LOOK = {
  note: { icon: StickyNote, label: "Notes", tone: "bg-amber-100 text-amber-700" },
  remark: { icon: MessageSquareText, label: "Remarks", tone: "bg-slate-100 text-slate-600" },
  stage: { icon: Flag, label: "Stage changes", tone: "bg-violet-100 text-violet-700" },
  call: { icon: Phone, label: "Calls", tone: "bg-emerald-100 text-emerald-700" },
  task: { icon: ListTodo, label: "Tasks", tone: "bg-blue-100 text-blue-700" },
  whatsapp: { icon: MessageCircle, label: "WhatsApp", tone: "bg-green-100 text-green-700" },
};
const FILTERS = ["all", "note", "call", "task", "whatsapp", "stage", "remark"];

const field = "px-2.5 py-1.5 rounded-lg border border-[var(--border)] bg-white text-sm outline-none focus:border-[var(--brand)]";

/**
 * One activity timeline for a lead, quotation or project (docs/ACTIVITY_TIMELINE.md): notes, remarks, stage
 * changes, calls, tasks and WhatsApp messages, newest first, read from GET /activity/{entity}/{id}. Open tasks sit
 * apart under "Upcoming & overdue". Writes go through the normal routes: a note through POST /log (as before), a
 * call through POST /calls, a task through POST /tasks (linked by ref / ref_type), ticking a task through the Daily
 * Planner toggle. Each action shows only when the person's Role allows it.
 *
 * Usage: <ActivityTimeline entity="lead" record={lead} onLogAppended={(log, record) => ...} />
 */
export default function ActivityTimeline({ entity, record, onLogAppended }) {
  const { canDo } = useAuth();
  const id = record?.id;
  const [data, setData] = useState({ items: [], upcoming: [], counts: {} });
  const [loaded, setLoaded] = useState(false);
  const [filter, setFilter] = useState("all");
  const actions = [
    { key: "note", label: "Note" },
    ...(canDo("calls", "create") ? [{ key: "call", label: "Log a call" }] : []),
    ...(canDo("tasks", "create") ? [{ key: "task", label: "New task" }] : []),
  ];
  const [action, setAction] = useState("note");
  const canTick = canDo("tasks", "edit");

  const load = useCallback(() => {
    if (!id) return;
    api.get(`/activity/${entity}/${id}`, { skipCache: true })
      .then(({ data: d }) => setData({ items: d.items || [], upcoming: d.upcoming || [], counts: d.counts || {} }))
      .catch(() => setData({ items: [], upcoming: [], counts: {} }))
      .finally(() => setLoaded(true));
  }, [entity, id]);
  useEffect(load, [load]);

  const toggle = async (task) => {
    try { await api.patch(`/daily-planner/${task.meta.task_id}/toggle`, {}); load(); }
    catch { toast.error("Couldn't update the task"); }
  };

  const shown = filter === "all" ? data.items : data.items.filter((i) => i.type === filter);
  const showUpcoming = filter === "all" || filter === "task";

  return (
    <div className="bg-[var(--surface)] border border-blue-100/80 rounded-2xl p-4 space-y-3" data-testid="activity-timeline">
      <div className="flex items-center justify-between gap-2 flex-wrap">
        <div className="text-sm font-semibold text-[var(--ink)]">Activity</div>
        <div className="flex gap-1" role="tablist">
          {actions.map((a) => (
            <button key={a.key} type="button" role="tab" aria-selected={action === a.key} onClick={() => setAction(a.key)}
              className={`px-2.5 py-1 rounded-md text-xs font-medium border ${action === a.key
                ? "bg-[var(--brand)] text-white border-[var(--brand)]" : "bg-white text-[var(--ink-2)] border-[var(--border)]"}`}
              data-testid={`activity-action-${a.key}`}>
              {a.label}
            </button>
          ))}
        </div>
      </div>

      {action === "note" && <NoteComposer entity={entity} id={id} onSaved={(log, rec) => { onLogAppended?.(log, rec); load(); }} />}
      {action === "call" && <CallComposer entity={entity} record={record} onSaved={load} />}
      {action === "task" && <TaskComposer entity={entity} record={record} onSaved={load} />}

      <div className="flex gap-1.5 flex-wrap" data-testid="activity-filters">
        {FILTERS.filter((f) => f === "all" || data.counts[f]).map((f) => (
          <button key={f} type="button" onClick={() => setFilter(f)}
            className={`px-2 py-0.5 rounded-full text-[11px] border ${filter === f
              ? "border-[var(--brand)] text-[var(--brand)] bg-[var(--brand-soft)]" : "border-[var(--border)] text-[var(--ink-3)]"}`}
            data-testid={`activity-filter-${f}`}>
            {f === "all" ? "All" : TYPE_LOOK[f].label} {f !== "all" && <span>({data.counts[f]})</span>}
          </button>
        ))}
      </div>

      {showUpcoming && data.upcoming.length > 0 && (
        <section data-testid="activity-upcoming">
          <div className="text-[11px] uppercase tracking-wider text-[var(--ink-3)] font-semibold mb-1.5">Upcoming &amp; overdue</div>
          <div className="space-y-1.5">
            {data.upcoming.map((t) => {
              const due = t.meta.due_date;
              const late = due && due < todayIST();
              return (
                <div key={t.id} className="flex items-start gap-2" data-testid={`activity-${t.id}`}>
                  <button type="button" disabled={!canTick} onClick={() => toggle(t)} title={canTick ? "Mark done" : ""}
                    className="mt-0.5 shrink-0 disabled:opacity-50" data-testid={`activity-tick-${t.meta.task_id}`}>
                    <Circle size={16} className="text-[var(--ink-3)]" />
                  </button>
                  <div className="min-w-0 flex-1">
                    <div className="text-sm text-[var(--ink)]">{t.title}</div>
                    <div className="text-[11px] text-[var(--ink-3)]">
                      {due && <span className={late ? "text-[var(--danger)] font-semibold" : ""}>{late ? "Overdue · " : "Due "}{fmtDate(due)}{t.meta.due_time ? ` ${t.meta.due_time}` : ""}</span>}
                      {t.meta.assigned_to && <span> · {t.meta.assigned_to}</span>}
                    </div>
                  </div>
                </div>
              );
            })}
          </div>
        </section>
      )}

      <section>
        {data.upcoming.length > 0 && showUpcoming && (
          <div className="text-[11px] uppercase tracking-wider text-[var(--ink-3)] font-semibold mb-1.5">History</div>
        )}
        {loaded && shown.length === 0 && <div className="text-sm text-[var(--ink-3)] py-2">No activity yet.</div>}
        <ol className="relative space-y-3">
          {shown.map((it) => <ActivityItem key={it.id} it={it} canTick={canTick} onToggle={toggle} />)}
        </ol>
      </section>
    </div>
  );
}

function ActivityItem({ it, canTick, onToggle }) {
  const look = TYPE_LOOK[it.type] || TYPE_LOOK.note;
  const Icon = look.icon;
  const stars = it.type === "note" ? starsFromPct(it.meta?.confidence_level) : 0;
  return (
    <li className="flex items-start gap-2.5" data-testid={`activity-${it.id}`}>
      <span className={`shrink-0 w-7 h-7 rounded-full flex items-center justify-center ${look.tone}`}><Icon size={14} /></span>
      <div className="min-w-0 flex-1">
        <div className="flex items-baseline justify-between gap-2">
          <span className="text-sm font-medium text-[var(--ink)] truncate">
            {it.type === "task" && (
              <button type="button" disabled={!canTick} onClick={() => onToggle(it)} title={canTick ? "Reopen" : ""}
                className="mr-1 align-[-2px] disabled:opacity-50">
                <CheckCircle2 size={14} className="text-[var(--moss)]" />
              </button>
            )}
            {it.title}
          </span>
          <span className="text-[10px] text-[var(--ink-3)] shrink-0">{fmtRelativeDateTime(it.at)}</span>
        </div>
        {it.text && <div className="text-sm text-[var(--ink-2)] break-words whitespace-pre-wrap">{it.text}</div>}
        <div className="text-[11px] text-[var(--ink-3)] flex gap-2 flex-wrap">
          {it.by && <span>{it.by}</span>}
          {it.type === "call" && it.meta.duration_min > 0 && <span>{it.meta.duration_min} min</span>}
          {it.type === "call" && it.meta.callback_date && <span>Call back {fmtDate(it.meta.callback_date)}</span>}
          {stars > 0 && <span className="text-[var(--brand)] font-semibold" title={`Confidence ${it.meta.confidence_level}%`}>{"★".repeat(stars)}</span>}
        </div>
      </div>
    </li>
  );
}

/** A dated note on the record's own log (POST /log), with an optional next follow-up on leads and quotations. */
function NoteComposer({ entity, id, onSaved }) {
  const [text, setText] = useState("");
  const [confidence, setConfidence] = useState(null);
  const [kind, setKind] = useState("Note");
  const [nextFollowUp, setNextFollowUp] = useState("");
  const [busy, setBusy] = useState(false);
  const scheduling = entity === "quote" || entity === "lead";
  const inFlight = useRef(false);                 // state alone cannot stop two clicks in the same tick
  const attempt = useRef(null);                   // one id per entry, kept across retries so the server saves it once

  const add = async () => {
    if (!text.trim() || busy || inFlight.current) return;
    inFlight.current = true;
    setBusy(true);
    if (!attempt.current) attempt.current = newRequestId();
    try {
      const { data } = await api.post(`/log/${entity}/${id}`, {
        text: text.trim(), kind, confidence_level: confidence, request_id: attempt.current,
        ...(scheduling ? { next_follow_up: nextFollowUp } : {}),
      });
      attempt.current = null;
      setText(""); setConfidence(null); setNextFollowUp("");
      onSaved?.(data.log || [], data);
    } catch (e) {
      const d = e?.response?.data?.detail;       // the text and date stay in the box so nothing typed is lost
      toast.error(typeof d === "string" ? d : "Couldn't save the note");
    } finally { inFlight.current = false; setBusy(false); }
  };

  return (
    <div className="flex gap-2 items-start flex-wrap" data-testid="activity-note">
      <textarea value={text} onChange={(e) => setText(e.target.value)} rows={2}
        placeholder="Add a dated follow-up / remark…" className={`flex-1 min-w-[200px] ${field}`} />
      <div className="flex flex-col gap-2 shrink-0 w-36">
        <select value={kind} onChange={(e) => setKind(e.target.value)} className={`${field} text-xs`}>
          {NOTE_KINDS.map((k) => <option key={k}>{k}</option>)}
        </select>
        <StarRating label="" testId="log-confidence" value={confidence} onChange={setConfidence} />
        {scheduling && (
          <input type="date" value={nextFollowUp} onChange={(e) => setNextFollowUp(e.target.value)}
            title="Next follow-up date" className={`${field} text-xs`} />
        )}
        <button type="button" onClick={add} disabled={busy || !text.trim()} className="btn-primary text-xs py-1.5 disabled:opacity-50">
          {busy ? "Saving…" : "Add entry"}
        </button>
      </div>
    </div>
  );
}

const linkFields = (entity, record) => ({
  customer_id: record.customer_id || "",
  project_id: entity === "project" ? record.id : (record.project_id || ""),
  division: record.division || "",
});

/** Log a call against this record's customer (POST /calls: matched to the record by phone, customer and project). */
function CallComposer({ entity, record, onSaved }) {
  const [form, setForm] = useState({ call_type: "Follow-up", outcome: "Interested", notes: "", duration_min: "", callback_date: "" });
  const [busy, setBusy] = useState(false);
  const phone = record.phone || "";
  const set = (k) => (e) => setForm((f) => ({ ...f, [k]: e.target.value }));

  const save = async () => {
    if (busy || !phone) return;
    setBusy(true);
    try {
      await api.post("/calls", {
        ...linkFields(entity, record),
        // the deal this call is about (the server also links the lead's quotation / the quotation's lead)
        ...(entity === "lead" ? { lead_id: record.id } : entity === "quote" ? { quote_id: record.id, lead_id: record.lead_id || "" } : {}),
        phone, name: record.name || record.customer || "",
        date: todayIST(), call_type: form.call_type, outcome: form.outcome, notes: form.notes.trim(),
        duration_min: Number(form.duration_min) || 0,
        callback_date: form.outcome === "Callback" ? form.callback_date : "",
      });
      setForm((f) => ({ ...f, notes: "", duration_min: "", callback_date: "" }));
      toast.success("Call logged");
      onSaved?.();
    } catch (e) {
      const d = e?.response?.data?.detail;
      toast.error(typeof d === "string" ? d : "Couldn't log the call");
    } finally { setBusy(false); }
  };

  if (!phone) return <div className="text-sm text-[var(--ink-3)]" data-testid="activity-call">Add a phone number to this record to log calls.</div>;
  return (
    <div className="space-y-2" data-testid="activity-call">
      <div className="grid grid-cols-2 sm:grid-cols-4 gap-2">
        <select value={form.call_type} onChange={set("call_type")} className={field} aria-label="Call type" data-testid="activity-call-type">
          {CALL_TYPES.map((t) => <option key={t}>{t}</option>)}
        </select>
        <select value={form.outcome} onChange={set("outcome")} className={field} aria-label="Outcome" data-testid="activity-call-outcome">
          {CALL_OUTCOMES.map((o) => <option key={o}>{o}</option>)}
        </select>
        <input type="number" min="0" value={form.duration_min} onChange={set("duration_min")} placeholder="Minutes" className={field} aria-label="Minutes" />
        {form.outcome === "Callback" && (
          <input type="date" value={form.callback_date} onChange={set("callback_date")} title="Call back on" className={field} aria-label="Call back on" />
        )}
      </div>
      <div className="flex gap-2">
        <input value={form.notes} onChange={set("notes")} placeholder={`What was said on the call to ${phone}…`}
          className={`flex-1 ${field}`} data-testid="activity-call-notes" />
        <button type="button" onClick={save} disabled={busy} className="btn-primary text-xs disabled:opacity-50" data-testid="activity-call-save">
          {busy ? "Saving…" : "Log call"}
        </button>
      </div>
    </div>
  );
}

/** A task linked to this record (POST /tasks with ref / ref_type), the creator's unless given to someone else later. */
function TaskComposer({ entity, record, onSaved }) {
  const [form, setForm] = useState({ title: "", due_date: todayIST(), due_time: "", priority: "Medium" });
  const [busy, setBusy] = useState(false);
  const set = (k) => (e) => setForm((f) => ({ ...f, [k]: e.target.value }));

  const save = async (e) => {
    e?.preventDefault();
    const title = form.title.trim();
    if (!title || busy) return;
    setBusy(true);
    try {
      await api.post("/tasks", {
        ...linkFields(entity, record),
        title, due_date: form.due_date, date: form.due_date, due_time: form.due_time, priority: form.priority,
        remind_minutes: form.due_time ? 15 : null,
        ref: record.id, ref_type: entity,
        linked_entity_name: record.name || record.customer || record.quote_no || "",
      });
      setForm((f) => ({ ...f, title: "", due_time: "" }));
      toast.success("Task added");
      onSaved?.();
    } catch (err) {
      const d = err?.response?.data?.detail;
      toast.error(typeof d === "string" ? d : "Couldn't add the task");
    } finally { setBusy(false); }
  };

  return (
    <form onSubmit={save} className="space-y-2" data-testid="activity-task">
      <input value={form.title} onChange={set("title")} placeholder="What needs doing?" className={`w-full ${field}`}
        data-testid="activity-task-title" />
      <div className="flex gap-2 flex-wrap">
        <input type="date" value={form.due_date} onChange={set("due_date")} className={field} aria-label="Due date" />
        <input type="time" value={form.due_time} onChange={set("due_time")} className={field} aria-label="Due time" />
        <select value={form.priority} onChange={set("priority")} className={field} aria-label="Priority">
          {["Low", "Medium", "High", "Urgent"].map((p) => <option key={p}>{p}</option>)}
        </select>
        <button type="submit" disabled={busy || !form.title.trim()} className="btn-primary text-xs disabled:opacity-50 ml-auto"
          data-testid="activity-task-save">
          {busy ? "Saving…" : "Add task"}
        </button>
      </div>
    </form>
  );
}
