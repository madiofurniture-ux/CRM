import { useCallback, useEffect, useRef, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { toast } from "sonner";
import { CheckCircle2, Circle, Lock, LockOpen, Plus, Trash2, Users, History, CalendarDays, ListChecks } from "lucide-react";
import Topbar from "@/components/Topbar";
import api, { formatApiError } from "@/lib/api";
import { fmtDate } from "@/lib/format";
import { useAuth } from "@/context/AuthContext";

// The promoters' weekly meeting (docs/PROMOTER_MEETINGS.md). One shared screen: minutes, topics, decisions and
// action items, each promoter present agrees from their own login. Everyone's screen reads the meeting again every
// few seconds, so all four see the same thing during the meeting.
export const POLL_MS = 4000;

const SECTIONS = [
  { kind: "note", title: "Minutes", hint: "Add a point from the discussion", empty: "No points yet." },
  { kind: "topic", title: "Topics", hint: "Add a topic", empty: "No topics yet." },
  { kind: "decision", title: "Decisions", hint: "Add a decision", empty: "No decisions yet." },
  { kind: "action", title: "Action items", hint: "What has to be done", empty: "No action items yet." },
];
const TOPIC_STATES = [["agreed", "Agreed"], ["open", "Still open"], ["parked", "Parked"]];
const TOPIC_TONE = { agreed: "tone-pill--won", open: "tone-pill--working", parked: "tone-pill--hold" };

// The CRM's usual field look (Tasks, Leads), and a smaller one for the controls under each item.
const INPUT = "px-3 py-2 rounded-lg border border-[var(--border)] bg-white text-sm disabled:opacity-60";
const INPUT_SM = "px-2 py-0.5 rounded-lg border border-[var(--border)] bg-white text-xs";

const errText = (e, fallback) => formatApiError(e?.response?.data?.detail) || fallback;

export default function PromoterMeetings() {
  const { user } = useAuth();
  const [params, setParams] = useSearchParams();
  const selectedId = params.get("id") || "";
  const [list, setList] = useState([]);
  const [meeting, setMeeting] = useState(null);
  const [people, setPeople] = useState([]);
  const lastSeen = useRef(null);

  const loadList = useCallback(async () => {
    try {
      const { data } = await api.get("/promoter-meetings", { skipCache: true, background: true });
      setList(Array.isArray(data) ? data : []);
    } catch { /* the list refreshes on the next round */ }
  }, []);

  // A fresh copy of the meeting from the server. If my agreement was there and isn't now, someone changed the minutes.
  const apply = useCallback((m) => {
    const before = lastSeen.current;
    if (before && m && before.id === m.id && before.me?.agreed && !m.me?.agreed && m.status === "Draft") {
      toast.info("The minutes changed, so the agreements were cleared. Read them again and agree.");
    }
    lastSeen.current = m;
    setMeeting(m);
  }, []);

  const loadMeeting = useCallback(async (id) => {
    if (!id) return;
    try {
      const { data } = await api.get(`/promoter-meetings/${id}`, { skipCache: true, background: true });
      apply(data);
    } catch (e) {
      if (e?.response?.status === 404) { setMeeting(null); setParams({}); }
    }
  }, [apply, setParams]);

  useEffect(() => {
    loadList();
    api.get("/promoter-meetings/people", { skipCache: true }).then(({ data }) => setPeople(data || [])).catch(() => {});
  }, [loadList]);

  // Open the newest meeting when none is picked.
  useEffect(() => {
    if (!selectedId && list.length) setParams({ id: list[0].id }, { replace: true });
  }, [selectedId, list, setParams]);

  useEffect(() => {
    lastSeen.current = null;
    setMeeting(null);
    if (!selectedId) return undefined;
    loadMeeting(selectedId);
    const t = setInterval(() => {
      if (typeof document !== "undefined" && document.hidden) return;
      loadMeeting(selectedId);
      loadList();
    }, POLL_MS);
    return () => clearInterval(t);
  }, [selectedId, loadMeeting, loadList]);

  // Every change goes through here: the answer is the meeting as it now stands.
  const send = async (method, path, body, ok) => {
    try {
      const { data } = await api[method](`/promoter-meetings/${meeting.id}${path}`, body);
      apply(data);
      if (ok) toast.success(ok);
      loadList();
      return true;
    } catch (e) {
      toast.error(errText(e, "That didn't save. Try again."));
      loadMeeting(meeting.id);
      return false;
    }
  };

  // Close (or reopen) an agreed action's task from this screen: a promoter may not have the Tasks screen.
  const closeAction = async (meetingId, itemId, done) => {
    try {
      const { data } = await api.post(`/promoter-meetings/${meetingId}/items/${itemId}/done`, { done });
      if (meetingId === meeting?.id) apply(data); else loadMeeting(selectedId);
      toast.success(done ? "Marked done" : "Opened again");
    } catch (e) {
      toast.error(errText(e, "That didn't save. Try again."));
    }
  };

  const createMeeting = async () => {
    try {
      const { data } = await api.post("/promoter-meetings", {});
      await loadList();
      setParams({ id: data.id });
      toast.success("New meeting started");
    } catch (e) {
      toast.error(errText(e, "Couldn't start a meeting"));
    }
  };

  return (
    <div className="flex flex-col min-h-screen">
      <Topbar title="Promoters' Meeting" subtitle="Weekly minutes, agreed by every promoter"
        actions={<button type="button" className="btn-primary flex items-center gap-1.5" onClick={createMeeting}
          data-testid="pm-new"><Plus size={14} /> New meeting</button>} />
      <div className="flex flex-col lg:flex-row gap-4 p-3 sm:p-4">
        <aside className="lg:w-64 shrink-0" data-testid="pm-list">
          {list.length === 0 && (
            <div className="bg-white rounded-xl border border-[var(--border)] p-4 text-sm text-[var(--ink-2)]">No meetings yet. Start one with New meeting.</div>
          )}
          <ul className="space-y-1.5">
            {list.map((r) => (
              <li key={r.id}>
                <button type="button" onClick={() => setParams({ id: r.id })} data-testid={`pm-row-${r.id}`}
                  className={`w-full text-left bg-white rounded-xl border border-[var(--border)] px-3 py-2 ${r.id === selectedId ? "ring-2 ring-[var(--brand)]" : ""}`}>
                  <div className="text-sm font-semibold text-[var(--ink)] truncate">{r.title}</div>
                  <div className="text-xs text-[var(--ink-2)] flex items-center gap-2">
                    <span>{fmtDate(r.date)}</span>
                    {r.status === "Agreed"
                      ? <span className="tone-pill--won px-1.5 rounded">Agreed</span>
                      : <span>{r.agreed}/{r.needed} agreed</span>}
                  </div>
                </button>
              </li>
            ))}
          </ul>
        </aside>
        <main className="flex-1 min-w-0">
          {meeting && <MeetingView meeting={meeting} me={user} people={people} send={send} closeAction={closeAction} />}
        </main>
      </div>
    </div>
  );
}

function MeetingView({ meeting, me, people, send, closeAction }) {
  const canClose = (ownerId) => me?.role === "admin" || (ownerId && ownerId === me?.id);
  const locked = meeting.status === "Agreed";
  const present = (meeting.attendees || []).filter((a) => a.present);
  const agreedIds = new Set((meeting.signoffs || []).map((s) => s.user_id));
  const hasItems = (meeting.items || []).length > 0;
  const [reopening, setReopening] = useState(false);
  const [reason, setReason] = useState("");

  const agree = () => send("post", "/agree", { version: meeting.version }, "You agreed to these minutes");
  const withdraw = () => send("post", "/withdraw", {}, "Your agreement is withdrawn");
  const reopen = async () => {
    if (await send("post", "/reopen", { reason }, "The minutes are open for changes")) { setReopening(false); setReason(""); }
  };

  return (
    <div className="space-y-4" data-testid="pm-meeting">
      <HeaderCard meeting={meeting} locked={locked} send={send} />

      <section className="bg-white rounded-xl border border-[var(--border)] p-3 sm:p-4" data-testid="pm-agreement">
        <div className="flex items-center gap-2 mb-2">
          {locked ? <Lock size={16} /> : <Users size={16} />}
          <h2 className="font-heading text-base text-[var(--ink)]">
            {locked ? "Agreed by everyone present" : `Agreement: ${agreedIds.size} of ${present.length}`}
          </h2>
        </div>
        <div className="flex flex-wrap gap-2 mb-3">
          {(meeting.attendees || []).map((a) => {
            const done = agreedIds.has(a.user_id);
            return (
              <span key={a.user_id} data-testid={`pm-person-${a.user_id}`}
                className={`flex items-center gap-1 text-xs px-2 py-1 rounded-full border border-[var(--border)] ${
                  !a.present ? "opacity-50 line-through" : done ? "tone-pill--won" : ""}`}>
                {done ? <CheckCircle2 size={13} /> : <Circle size={13} />}
                {a.name}{!a.present && " (away)"}
                {!locked && (
                  <button type="button" className="ml-1 underline" data-testid={`pm-present-${a.user_id}`}
                    onClick={() => send("patch", "", { attendees: [{ user_id: a.user_id, present: !a.present }] })}>
                    {a.present ? "mark away" : "mark present"}
                  </button>
                )}
              </span>
            );
          })}
        </div>
        {locked ? (
          <div className="space-y-2">
            <p className="text-sm text-[var(--ink-2)]">
              Locked on {fmtDate((meeting.agreed_at || "").slice(0, 10))}. Each action item is now a task for its owner.
            </p>
            {!reopening ? (
              <button type="button" className="btn-ghost flex items-center gap-1.5" onClick={() => setReopening(true)}
                data-testid="pm-reopen"><LockOpen size={14} /> Reopen to change</button>
            ) : (
              <div className="flex flex-col sm:flex-row gap-2">
                <input className={`${INPUT} flex-1`} placeholder="Why are you reopening the minutes?" value={reason}
                  onChange={(e) => setReason(e.target.value)} data-testid="pm-reopen-reason" />
                <button type="button" className="btn-primary" onClick={reopen} disabled={!reason.trim()}
                  data-testid="pm-reopen-confirm">Reopen</button>
                <button type="button" className="btn-ghost" onClick={() => setReopening(false)}>Cancel</button>
              </div>
            )}
          </div>
        ) : meeting.me?.present ? (
          meeting.me?.agreed ? (
            <div className="flex flex-wrap items-center gap-2">
              <span className="text-sm text-[var(--ink)] flex items-center gap-1"><CheckCircle2 size={15} /> You agreed.</span>
              {meeting.waiting_on?.length > 0 && (
                <span className="text-sm text-[var(--ink-2)]">
                  Waiting on {meeting.waiting_on.map((id) => present.find((a) => a.user_id === id)?.name || id).join(", ")}.
                </span>
              )}
              <button type="button" className="btn-ghost" onClick={withdraw} data-testid="pm-withdraw">Withdraw</button>
            </div>
          ) : (
            <div className="flex flex-wrap items-center gap-2">
              <button type="button" className="btn-primary flex items-center gap-1.5" onClick={agree} disabled={!hasItems}
                data-testid="pm-agree"><CheckCircle2 size={15} /> I agree to these minutes</button>
              <span className="text-xs text-[var(--ink-2)]">
                {hasItems ? "Any change after you agree clears the agreements, so everyone agrees to the same words."
                  : "Add the minutes first."}
              </span>
            </div>
          )
        ) : (
          <p className="text-sm text-[var(--ink-2)]">
            {(meeting.attendees || []).some((a) => a.user_id === me?.id)
              ? "You're marked away, so your agreement isn't needed." : "You're not one of this meeting's promoters."}
          </p>
        )}
      </section>

      {(meeting.earlier_open_actions || []).length > 0 && (
        <section className="bg-white rounded-xl border border-[var(--border)] p-3 sm:p-4" data-testid="pm-earlier">
          <div className="flex items-center gap-2 mb-2">
            <ListChecks size={16} />
            <h2 className="font-heading text-base text-[var(--ink)]">Open actions from earlier meetings</h2>
          </div>
          <ul className="space-y-1 text-sm">
            {meeting.earlier_open_actions.map((a) => (
              <li key={a.task_id} className="flex flex-wrap gap-x-2">
                <span className="text-[var(--ink)]">{a.text}</span>
                <span className="text-[var(--ink-2)]">{a.owner}{a.due_date ? `, due ${fmtDate(a.due_date)}` : ""} · {a.task_status}</span>
                {canClose(a.owner_id) && a.item_id && (
                  <button type="button" className="underline text-[var(--brand)]" data-testid={`pm-earlier-done-${a.item_id}`}
                    onClick={() => closeAction(a.meeting_id, a.item_id, true)}>Mark done</button>
                )}
              </li>
            ))}
          </ul>
        </section>
      )}

      <div className="grid gap-4 xl:grid-cols-2">
        {SECTIONS.map((s) => (
          <ItemSection key={s.kind} section={s} meeting={meeting} people={meeting.attendees || people}
            locked={locked} send={send} canClose={canClose} closeAction={closeAction} />
        ))}
      </div>

      <HistoryCard meeting={meeting} />
    </div>
  );
}

function HeaderCard({ meeting, locked, send }) {
  const [form, setForm] = useState({ title: "", date: "", start_time: "", location: "" });
  const [editing, setEditing] = useState(null);
  useEffect(() => {
    // Keep what someone else changed, but never overwrite the field this person is typing in.
    setForm((f) => {
      const next = { ...f };
      for (const k of ["title", "date", "start_time", "location"]) if (k !== editing) next[k] = meeting[k] || "";
      return next;
    });
  }, [meeting, editing]);
  const save = (k) => {
    setEditing(null);
    if ((meeting[k] || "") !== form[k]) send("patch", "", { [k]: form[k] });
  };
  const field = (k, props) => (
    <input className={INPUT} value={form[k]} disabled={locked} data-testid={`pm-${k}`}
      onFocus={() => setEditing(k)} onBlur={() => save(k)}
      onChange={(e) => setForm({ ...form, [k]: e.target.value })} {...props} />
  );
  return (
    <section className="bg-white rounded-xl border border-[var(--border)] p-3 sm:p-4 space-y-2">
      {field("title", { className: "px-3 py-2 rounded-lg border border-[var(--border)] bg-white disabled:opacity-60 w-full font-heading text-lg" })}
      <div className="flex flex-wrap gap-2 items-center text-sm">
        <CalendarDays size={15} />
        {field("date", { type: "date" })}
        {field("start_time", { type: "time" })}
        {field("location", { placeholder: "Where (showroom, call…)" })}
      </div>
    </section>
  );
}

function ItemSection({ section, meeting, people, locked, send, canClose, closeAction }) {
  const items = (meeting.items || []).filter((i) => i.kind === section.kind);
  const promoters = people.filter((p) => p.user_id);
  const [text, setText] = useState("");
  const [owner, setOwner] = useState("");
  const [due, setDue] = useState("");
  const isAction = section.kind === "action";

  const add = async (e) => {
    e?.preventDefault();
    if (!text.trim()) return;
    if (isAction && !owner) { toast.error("Pick who will do it"); return; }
    const body = { kind: section.kind, text };
    if (isAction) Object.assign(body, { owner_id: owner, due_date: due });
    if (await send("post", "/items", body)) { setText(""); setDue(""); }
  };

  return (
    <section className="bg-white rounded-xl border border-[var(--border)] p-3 sm:p-4" data-testid={`pm-section-${section.kind}`}>
      <h2 className="font-heading text-base text-[var(--ink)] mb-2">{section.title}
        <span className="text-xs text-[var(--ink-2)] ml-2">{items.length || ""}</span></h2>
      {items.length === 0 && <p className="text-sm text-[var(--ink-2)] mb-2">{section.empty}</p>}
      <ul className="space-y-2 mb-3">
        {items.map((i) => (
          <ItemRow key={i.id} item={i} kind={section.kind} promoters={promoters} locked={locked} send={send}
            canClose={canClose(i.owner_id)} onDone={(done) => closeAction(meeting.id, i.id, done)} />
        ))}
      </ul>
      {!locked && (
        <form onSubmit={add} className="flex flex-col sm:flex-row gap-2">
          <input className={`${INPUT} flex-1`} placeholder={section.hint} value={text} onChange={(e) => setText(e.target.value)}
            data-testid={`pm-add-${section.kind}`} />
          {isAction && (
            <>
              <select className={INPUT} value={owner} onChange={(e) => setOwner(e.target.value)} data-testid="pm-add-owner">
                <option value="">Who</option>
                {promoters.map((p) => <option key={p.user_id} value={p.user_id}>{p.name}</option>)}
              </select>
              <input className={INPUT} type="date" value={due} onChange={(e) => setDue(e.target.value)} data-testid="pm-add-due" />
            </>
          )}
          <button type="submit" className="btn-primary flex items-center gap-1" data-testid={`pm-add-${section.kind}-btn`}>
            <Plus size={14} /> Add
          </button>
        </form>
      )}
    </section>
  );
}

function ItemRow({ item, kind, promoters, locked, send, canClose, onDone }) {
  const [draft, setDraft] = useState(null);           // the text while this person edits it
  const [outcome, setOutcome] = useState(null);       // what came of a topic, while this person edits it
  const path = `/items/${item.id}`;
  const saveText = async () => {
    const t = draft;
    setDraft(null);
    if (t != null && t.trim() && t !== item.text) await send("patch", path, { text: t });
  };
  const saveOutcome = async () => {
    const t = outcome;
    setOutcome(null);
    if (t != null && t !== (item.outcome || "")) await send("patch", path, { outcome: t });
  };
  return (
    <li className="border border-[var(--border)] rounded-lg p-2" data-testid={`pm-item-${item.id}`}>
      <div className="flex items-start gap-2">
        {locked ? (
          <p className="flex-1 text-sm text-[var(--ink)] whitespace-pre-wrap">{item.text}</p>
        ) : (
          <textarea className={`${INPUT} flex-1 min-h-[2.25rem]`} rows={1} value={draft ?? item.text}
            onFocus={() => setDraft(item.text)} onChange={(e) => setDraft(e.target.value)} onBlur={saveText}
            data-testid={`pm-text-${item.id}`} />
        )}
        {!locked && (
          <button type="button" aria-label="Remove" className="text-[var(--ink-2)] p-1" data-testid={`pm-del-${item.id}`}
            onClick={() => send("delete", path)}><Trash2 size={14} /></button>
        )}
      </div>
      <div className="flex flex-wrap items-center gap-2 mt-1 text-xs text-[var(--ink-2)]">
        {kind === "topic" && (
          locked ? <span className={`px-1.5 rounded ${TOPIC_TONE[item.state] || ""}`}>
            {(TOPIC_STATES.find(([v]) => v === item.state) || [])[1]}</span>
            : (
              <select className={INPUT_SM} value={item.state} data-testid={`pm-state-${item.id}`}
                onChange={(e) => send("patch", path, { state: e.target.value })}>
                {TOPIC_STATES.map(([v, l]) => <option key={v} value={v}>{l}</option>)}
              </select>
            )
        )}
        {kind === "action" && (
          locked ? (
            <>
              <span>{item.owner}{item.due_date ? `, due ${fmtDate(item.due_date)}` : ""}
                {item.task_status ? ` · Task: ${item.task_status}` : ""}</span>
              {canClose && item.task_status && (
                <button type="button" className="underline text-[var(--brand)]" data-testid={`pm-done-${item.id}`}
                  onClick={() => onDone(item.task_status !== "Completed")}>
                  {item.task_status === "Completed" ? "Open again" : "Mark done"}
                </button>
              )}
            </>
          ) : (
            <>
              <select className={INPUT_SM} value={item.owner_id} data-testid={`pm-owner-${item.id}`}
                onChange={(e) => send("patch", path, { owner_id: e.target.value })}>
                {promoters.map((p) => <option key={p.user_id} value={p.user_id}>{p.name}</option>)}
              </select>
              <input className={INPUT_SM} type="date" value={item.due_date || ""} data-testid={`pm-due-${item.id}`}
                onChange={(e) => send("patch", path, { due_date: e.target.value })} />
              {item.task_status && <span>Task: {item.task_status}</span>}
            </>
          )
        )}
        <span>by {item.edited_by || item.added_by}</span>
      </div>
      {kind === "topic" && (locked ? (
        item.outcome ? <p className="mt-1 text-sm text-[var(--ink)]"><span className="text-[var(--ink-2)]">Outcome: </span>{item.outcome}</p> : null
      ) : (
        <input className={`${INPUT_SM} w-full mt-1`} placeholder="What came of it (optional)" value={outcome ?? item.outcome ?? ""}
          onFocus={() => setOutcome(item.outcome || "")} onChange={(e) => setOutcome(e.target.value)} onBlur={saveOutcome}
          data-testid={`pm-outcome-${item.id}`} />
      ))}
    </li>
  );
}

function HistoryCard({ meeting }) {
  const [open, setOpen] = useState(false);
  const rows = [...(meeting.history || [])].reverse();
  return (
    <section className="bg-white rounded-xl border border-[var(--border)] p-3 sm:p-4">
      <button type="button" className="flex items-center gap-2 text-sm font-semibold text-[var(--ink)]"
        onClick={() => setOpen(!open)} data-testid="pm-history-toggle">
        <History size={15} /> History ({rows.length})
      </button>
      {open && (
        <ul className="mt-2 space-y-1 text-xs text-[var(--ink-2)]" data-testid="pm-history">
          {rows.map((h, n) => (
            <li key={`${h.at}-${n}`}>
              {new Date(h.at).toLocaleString("en-IN", { dateStyle: "medium", timeStyle: "short" })} · {h.by}: {h.what}
              {h.detail ? ` (${h.detail})` : ""}
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
