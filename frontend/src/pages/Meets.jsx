import { useEffect, useState, useMemo } from "react";
import Topbar from "@/components/Topbar";
import PlannerTabs from "@/components/PlannerTabs";
import api, { formatApiError } from "@/lib/api";
import { toast } from "sonner";
import { ChevronLeft, ChevronRight, MapPin, Users as UsersIcon, X, Trash2, CalendarPlus } from "lucide-react";
import { todayIST, isoDateIST } from "@/lib/format";
import { Link, useSearchParams } from "react-router-dom";
import CustomerProjectPicker from "@/components/CustomerProjectPicker";
import ArchitectPicker from "@/components/ArchitectPicker";
import { googleCalendarUrl, meetTimeProblem } from "@/lib/calendar";
import { useAuth } from "@/context/AuthContext";

const REMIND = [["", "No reminder"], [0, "At the time"], [5, "5 minutes before"], [10, "10 minutes before"],
  [15, "15 minutes before"], [30, "30 minutes before"], [60, "1 hour before"], [120, "2 hours before"]];
const HOURS = Array.from({ length: 12 }, (_, i) => 8 + i); // 8..19
// Who a meeting is with. Leads are prospect customers, so they're picked as customers.
const WITH = [["customer", "Customer"], ["architect", "Architect"], ["internal", "Internal"]];
const withOf = (m) => (m.architect_id || m.ref_type === "Architect" ? "architect"
  : m.customer_id || ["Customer", "Lead"].includes(m.ref_type) ? "customer" : "internal");

function startOfWeek(d) {
  const dt = new Date(d);
  const day = dt.getDay(); // 0=Sun
  const diff = day === 0 ? -6 : 1 - day; // week starts Monday
  dt.setDate(dt.getDate() + diff);
  dt.setHours(0, 0, 0, 0);
  return dt;
}

export default function Meets() {
  const { user } = useAuth();
  const isAdmin = user?.role === "admin";
  const [rows, setRows] = useState([]);
  const [weekStart, setWeekStart] = useState(() => startOfWeek(new Date()));
  const [view, setView] = useState("week"); // week / list
  const [show, setShow] = useState(false);
  const [editing, setEditing] = useState(null);
  const [saving, setSaving] = useState(false);
  const [merging, setMerging] = useState(false);
  const empty = { title: "", date: todayIST(), start_time: "10:00", end_time: "11:00", location: "", with_person: "", ref_type: "Customer", ref_name: "", agenda: "", status: "Scheduled", attendees: [], customer_id: "", project_id: "", architect_id: "", remind_minutes: 15 };
  const [form, setForm] = useState(empty);

  const [searchParams, setSearchParams] = useSearchParams();
  const load = async () => { const { data } = await api.get("/meets"); setRows(data); };
  useEffect(() => { load(); }, []);

  // /meets?new=1&customer_id=…&project_id=… (customer / project page) or
  // ?new=1&architect_id=… (Architects) opens a new meeting already for them.
  useEffect(() => {
    if (searchParams.get("new") !== "1") return;
    const customer_id = searchParams.get("customer_id") || "";
    const project_id = searchParams.get("project_id") || "";
    const architect_id = searchParams.get("architect_id") || "";
    ["new", "customer_id", "project_id", "architect_id"].forEach((k) => searchParams.delete(k));
    setSearchParams(searchParams, { replace: true });
    setEditing(null);
    setForm({ ...empty, customer_id, project_id, architect_id, ref_type: architect_id ? "Architect" : "Customer" });
    setShow(true);
    if (architect_id) {
      api.get("/architects").then(({ data }) => {
        const a = (data || []).find((x) => x.id === architect_id);
        if (a) pickArchitect({ id: a.id, name: a.name, row: a });
      }).catch(() => {});
    }
    if (project_id && !customer_id) {
      api.get(`/projects/${project_id}/context`).then(({ data }) => setForm((f) => ({
        ...f, customer_id: data.customer?.id || "", ref_name: data.customer?.name || data.project?.customer || "",
        location: f.location || data.project?.site_address || "",
        title: f.title || `Meeting · ${data.project?.project_name || data.project?.project_no || ""}`,
      }))).catch(() => {});
    }
  }, [searchParams]); // eslint-disable-line react-hooks/exhaustive-deps

  const onPick = ({ customer, project }) => setForm((f) => {
    // For an architect meeting the customer is who it's about; the meeting stays the architect's.
    const architect = withOf(f) === "architect";
    return {
      ...f, customer_id: customer?.id || "", project_id: project?.id || "",
      ref_type: architect ? "Architect" : "Customer",
      ref_name: architect ? f.ref_name : (customer ? customer.name : ""),
      location: f.location || project?.site_address || "",
    };
  });
  const pickArchitect = (a) => setForm((f) => ({
    ...f, architect_id: a?.id || "", ref_type: "Architect", ref_name: a?.name || "",
    with_person: f.with_person || a?.name || "",
    location: f.location || a?.row?.location || "",
    title: f.title || (a?.name ? `Meeting with ${a.row?.type === "Architect" ? "Ar. " : ""}${a.name}` : ""),
  }));
  const setWith = (mode) => setForm((f) => {
    if (mode === withOf(f)) return f;
    if (mode === "internal") return { ...f, ref_type: "Internal", ref_name: "", architect_id: "", customer_id: "", project_id: "" };
    if (mode === "architect") return { ...f, ref_type: "Architect", ref_name: "", architect_id: "" };
    return { ...f, ref_type: "Customer", ref_name: "", architect_id: "" };
  });
  const mode = withOf(form);

  const days = useMemo(() => Array.from({ length: 7 }, (_, i) => {
    const d = new Date(weekStart); d.setDate(d.getDate() + i); return d;
  }), [weekStart]);

  const shiftWeek = (delta) => {
    const d = new Date(weekStart); d.setDate(d.getDate() + delta * 7); setWeekStart(d);
  };

  const byDay = useMemo(() => {
    const map = {};
    for (const m of rows) map[m.date] = [...(map[m.date] || []), m];
    return map;
  }, [rows]);

  const openNew = (dateStr, startHour) => {
    setEditing(null);
    setForm({ ...empty, date: dateStr, start_time: `${String(startHour).padStart(2, "0")}:00`, end_time: `${String(startHour + 1).padStart(2, "0")}:00` });
    setShow(true);
  };
  const openEdit = (m) => { setEditing(m); setForm(m); setShow(true); };
  const save = async () => {
    if (saving) return;
    if (withOf(form) === "architect" && !form.architect_id && !form.ref_name) { toast.error("Pick the architect"); return; }
    const timeProblem = meetTimeProblem(form.start_time, form.end_time);
    if (timeProblem) { toast.error(timeProblem); return; }
    setSaving(true);
    try {
      if (editing) { await api.put(`/meets/${editing.id}`, form); toast.success("Meet updated"); }
      else { await api.post("/meets", form); toast.success("Meet scheduled"); }
      setShow(false); load();
    } catch (e) { toast.error(formatApiError(e.response?.data?.detail) || "Save failed"); }
    finally { setSaving(false); }
  };
  const remove = async (id) => { if (!window.confirm("Delete meeting?")) return; await api.delete(`/meets/${id}`); load(); };

  // Tasks now carries end_time/location, so a meeting is just a timed task — move everything there in one go.
  // Admin-only, reviewable first, and reversible with "Undo last merge" (the originals are archived, not deleted).
  const mergeIntoTasks = async () => {
    if (merging) return;
    try {
      const { data } = await api.get("/meets/merge-into-tasks/preview", { skipCache: true });
      if (!data.count) { toast.success("Nothing to move — Meet Planner is already empty"); return; }
      if (!window.confirm(`Move all ${data.count} meeting(s) into Tasks? They'll show there with their time, location and reminder. You can undo this right after.`)) return;
      setMerging(true);
      const { data: result } = await api.post("/meets/merge-into-tasks", {});
      toast.success(`Moved ${result.merged} meeting(s) into Tasks`);
      load();
    } catch (e) { toast.error(formatApiError(e.response?.data?.detail) || "Couldn't move meetings into Tasks"); }
    finally { setMerging(false); }
  };
  const undoMerge = async () => {
    if (merging || !window.confirm("Undo the last merge and bring these meetings back here?")) return;
    setMerging(true);
    try {
      const { data } = await api.post("/meets/merge-into-tasks/undo", {});
      toast.success(`Restored ${data.restored} meeting(s)`);
      load();
    } catch (e) { toast.error(formatApiError(e.response?.data?.detail) || "Couldn't undo"); }
    finally { setMerging(false); }
  };

  const upcoming = useMemo(() => {
    const today = todayIST();
    return rows.filter((m) => m.date >= today).sort((a, b) => (a.date + a.start_time).localeCompare(b.date + b.start_time)).slice(0, 20);
  }, [rows]);

  const label = (d) => d.toLocaleDateString("en-IN", { weekday: "short", day: "numeric", month: "short" });
  const isToday = (d) => d.toDateString() === new Date().toDateString();

  return (
    <>
      <Topbar
        title="Meet Planner"
        subtitle={`${rows.length} meetings · ${upcoming.length} upcoming`}
        onAdd={() => openNew(todayIST(), 10)}
        addLabel="Schedule"
        actions={
          <div className="hidden md:flex items-center bg-[var(--surface-2)] border border-[var(--border)] rounded-lg p-0.5">
            <button onClick={() => setView("week")} className={`px-3 py-1 rounded text-xs font-medium ${view === "week" ? "bg-white shadow-sm" : "text-[var(--ink-2)]"}`}>Week</button>
            <button onClick={() => setView("list")} className={`px-3 py-1 rounded text-xs font-medium ${view === "list" ? "bg-white shadow-sm" : "text-[var(--ink-2)]"}`}>List</button>
          </div>
        }
      />
      <PlannerTabs />
      {isAdmin && (
        <div className="px-4 md:px-6 -mt-2 mb-3 flex flex-wrap items-center gap-2" data-testid="meets-merge-bar">
          <span className="text-xs text-[var(--ink-3)]">Tasks can now hold a time, location and reminder too — the same thing a meeting is.</span>
          <button type="button" className="btn-ghost text-xs disabled:opacity-50" disabled={merging} onClick={mergeIntoTasks} data-testid="meets-merge">
            {merging ? "Working…" : "Move all meetings into Tasks"}
          </button>
          <button type="button" className="btn-ghost text-xs disabled:opacity-50" disabled={merging} onClick={undoMerge} data-testid="meets-merge-undo">
            Undo last merge
          </button>
        </div>
      )}
      <div className="p-4 md:p-6" data-testid="meets-page">
        {view === "week" ? (
          <>
            <div className="flex items-center justify-between mb-4">
              <button onClick={() => shiftWeek(-1)} className="btn-ghost text-xs" data-testid="week-prev"><ChevronLeft size={14} />Prev week</button>
              <div className="font-heading font-semibold text-[var(--ink)]">
                {days[0].toLocaleDateString("en-IN", { day: "numeric", month: "short" })} — {days[6].toLocaleDateString("en-IN", { day: "numeric", month: "short", year: "numeric" })}
              </div>
              <button onClick={() => shiftWeek(1)} className="btn-ghost text-xs" data-testid="week-next">Next<ChevronRight size={14} /></button>
            </div>
            <div className="bg-[var(--surface)] border border-blue-100/80 rounded-2xl overflow-hidden">
              <div className="overflow-x-auto">
                <div className="grid grid-cols-[60px_repeat(7,minmax(140px,1fr))] min-w-[900px]">
                  <div className="bg-[var(--surface-2)] border-b border-[var(--border)]" />
                  {days.map((d) => (
                    <div key={d.toISOString()} className={`bg-[var(--surface-2)] border-b border-l border-[var(--border)] px-3 py-2 text-center ${isToday(d) ? "bg-[var(--brand-soft)]" : ""}`}>
                      <div className="text-[10px] uppercase tracking-wider text-[var(--ink-3)] font-semibold">{d.toLocaleDateString("en-IN", { weekday: "short" })}</div>
                      <div className={`font-heading font-bold text-lg ${isToday(d) ? "text-[var(--brand)]" : "text-[var(--ink)]"}`}>{d.getDate()}</div>
                    </div>
                  ))}
                  {HOURS.map((h) => (
                    <>
                      <div key={`h-${h}`} className="text-[10px] font-mono text-[var(--ink-3)] text-right pr-2 py-6 border-t border-[var(--border-light)]">{String(h).padStart(2, "0")}:00</div>
                      {days.map((d) => {
                        const dateStr = isoDateIST(d);
                        const meets = (byDay[dateStr] || []).filter((m) => {
                          const start = parseInt(m.start_time.split(":")[0], 10);
                          return start === h;
                        });
                        return (
                          <div
                            key={`${dateStr}-${h}`}
                            className="border-t border-l border-[var(--border-light)] min-h-[52px] p-1 hover:bg-[var(--surface-2)]/50 cursor-pointer relative"
                            onClick={() => meets.length === 0 && openNew(dateStr, h)}
                            data-testid={`meet-slot-${dateStr}-${h}`}
                          >
                            {meets.map((m) => (
                              <div
                                key={m.id}
                                onClick={(e) => { e.stopPropagation(); openEdit(m); }}
                                className="text-[11px] px-1.5 py-1 rounded bg-[var(--brand-soft)] text-[var(--brand)] mb-0.5 border-l-2 border-[var(--brand)] cursor-pointer hover:brightness-95"
                                data-testid={`meet-${m.id}`}
                              >
                                <div className="font-semibold truncate">{m.title}</div>
                                <div className="text-[10px] text-[var(--ink-3)] truncate">{m.start_time}–{m.end_time}{(m.ref_name || m.with_person) ? ` · ${m.ref_name || m.with_person}` : ""}</div>
                              </div>
                            ))}
                          </div>
                        );
                      })}
                    </>
                  ))}
                </div>
              </div>
            </div>
          </>
        ) : (
          <div className="space-y-2">
            {upcoming.map((m) => (
              <div key={m.id} className="bg-[var(--surface)] border border-blue-100/80 rounded-2xl p-4 flex items-start gap-4 hover:shadow-sm" onClick={() => openEdit(m)}>
                <div className="text-center min-w-[60px]">
                  <div className="text-[10px] uppercase tracking-wider text-[var(--ink-3)]">{new Date(m.date).toLocaleDateString("en-IN", { month: "short" })}</div>
                  <div className="font-heading font-bold text-2xl text-[var(--brand)]">{new Date(m.date).getDate()}</div>
                </div>
                <div className="flex-1 min-w-0">
                  <div className="font-heading font-semibold text-[var(--ink)]">{m.title}</div>
                  <div className="flex flex-wrap gap-3 mt-1 text-xs text-[var(--ink-2)]">
                    <span className="font-mono">{m.start_time}–{m.end_time}</span>
                    {m.location && <span className="flex items-center gap-1"><MapPin size={11} />{m.location}</span>}
                    {m.with_person && <span className="flex items-center gap-1"><UsersIcon size={11} />{m.with_person}</span>}
                    {m.architect_id && <span className="px-1.5 rounded bg-[var(--brand-soft)] text-[var(--brand)]" title="From Architects & Designers" data-testid={`meet-architect-${m.id}`}>{m.ref_name}</span>}
                    {m.customer_id && <Link to={`/customers/${m.customer_id}`} onClick={(e) => e.stopPropagation()} className="text-[var(--brand)] hover:underline">{m.architect_id ? "Customer" : (m.ref_name || "Customer")}</Link>}
                    {m.project_id && <Link to={`/projects/${m.project_id}`} onClick={(e) => e.stopPropagation()} className="text-[var(--brand)] hover:underline">Project</Link>}
                  </div>
                  {m.agenda && <div className="text-xs text-[var(--ink-3)] mt-1.5 line-clamp-2">{m.agenda}</div>}
                </div>
                {googleCalendarUrl(m) && (
                <a href={googleCalendarUrl(m)} target="_blank" rel="noopener noreferrer" onClick={(e) => e.stopPropagation()}
                   title="Add to Google Calendar" aria-label={`Add ${m.title} to Google Calendar`}
                   className="p-1.5 rounded-md hover:bg-[var(--surface-2)] text-[var(--brand)]" data-testid={`meet-gcal-${m.id}`}>
                  <CalendarPlus size={13} />
                </a>
                )}
                <button onClick={(e) => { e.stopPropagation(); remove(m.id); }} className="p-1.5 rounded-md hover:bg-[var(--danger-soft)] text-[var(--danger)]"><Trash2 size={13} /></button>
              </div>
            ))}
            {upcoming.length === 0 && <div className="text-center py-12 text-[var(--ink-3)]">No upcoming meetings</div>}
          </div>
        )}
      </div>

      {show && (
        <div className="fixed inset-0 bg-black/40 z-50 flex items-center justify-center p-3" onClick={() => setShow(false)}>
          <div className="bg-white rounded-xl border w-full max-w-xl max-h-[92vh] overflow-y-auto" onClick={(e) => e.stopPropagation()}>
            <div className="flex items-center justify-between px-5 py-4 border-b">
              <h3 className="font-heading font-semibold text-lg">{editing ? "Edit Meeting" : "Schedule Meeting"}</h3>
              <button onClick={() => setShow(false)} className="p-1.5 rounded-md hover:bg-[var(--surface-hover)]"><X size={16} /></button>
            </div>
            <div className="p-5 grid grid-cols-2 gap-4">
              <F l="Title" v={form.title} oc={(v) => setForm({ ...form, title: v })} cls="col-span-2" t2="meet-title" />
              <div className="col-span-2 space-y-2">
                <div className="flex items-center gap-2">
                  <span className="text-[11px] font-semibold uppercase tracking-wider text-[var(--ink-3)]">Meeting with</span>
                  <div className="inline-flex rounded-lg border border-[var(--border)] overflow-hidden text-sm" role="radiogroup" aria-label="Meeting with">
                    {WITH.map(([k, l]) => (
                      <button key={k} type="button" role="radio" aria-checked={mode === k} onClick={() => setWith(k)}
                              className={`px-3 py-1.5 ${mode === k ? "bg-[var(--brand)] text-white" : "bg-white"}`} data-testid={`meet-with-${k}`}>{l}</button>
                    ))}
                  </div>
                </div>
                {mode === "architect" && (
                  <div>
                    <ArchitectPicker id={form.architect_id} name={form.architect_id ? "" : form.ref_name} onChange={pickArchitect} testId="meet-architect" />
                    <label className="text-[11px] font-semibold uppercase tracking-wider text-[var(--ink-3)] block mt-2 mb-1">About a client's project (optional)</label>
                  </div>
                )}
                {mode !== "internal" && (
                  <CustomerProjectPicker customerId={form.customer_id} projectId={form.project_id} onChange={onPick} testid="meet-cpp" compact />
                )}
              </div>
              <F l="Date" t="date" v={form.date} oc={(v) => setForm({ ...form, date: v })} />
              <div className="grid grid-cols-2 gap-2">
                <F l="Start" t="time" v={form.start_time} oc={(v) => setForm({ ...form, start_time: v })} />
                <F l="End" t="time" v={form.end_time} oc={(v) => setForm({ ...form, end_time: v })} />
                {meetTimeProblem(form.start_time, form.end_time) && (
                  <div className="col-span-2 text-[11px] text-[var(--danger)]" role="alert" data-testid="meet-time-error">
                    {meetTimeProblem(form.start_time, form.end_time)}
                  </div>
                )}
              </div>
              <div className="col-span-2 sm:col-span-1">
                <label className="text-[11px] font-semibold uppercase tracking-wider text-[var(--ink-3)] block mb-1">Remind me</label>
                <select value={form.remind_minutes ?? ""} onChange={(e) => setForm({ ...form, remind_minutes: e.target.value === "" ? null : Number(e.target.value) })}
                        className="w-full px-3 py-2 rounded-lg border border-[var(--border)] bg-white text-sm" data-testid="meet-remind">
                  {REMIND.map(([v, l]) => <option key={l} value={v}>{l}</option>)}
                </select>
              </div>
              <F l="Location" v={form.location} oc={(v) => setForm({ ...form, location: v })} />
              <F l="People you're meeting" v={form.with_person} oc={(v) => setForm({ ...form, with_person: v })} cls="col-span-2 sm:col-span-1" t2="meet-with-person" />
              <div className="col-span-2">
                <label className="text-[11px] font-semibold uppercase tracking-wider text-[var(--ink-3)] block mb-1">Agenda</label>
                <textarea value={form.agenda} onChange={(e) => setForm({ ...form, agenda: e.target.value })} rows="3" className="w-full px-3 py-2 rounded-lg border border-[var(--border)] text-sm resize-none focus:border-[var(--brand)] outline-none" />
              </div>
            </div>
            <div className="px-5 py-4 border-t flex justify-between">
              <div className="flex gap-2">
                {editing ? <button onClick={() => { remove(editing.id); setShow(false); }} className="btn-ghost text-[var(--danger)]"><Trash2 size={13} />Delete</button> : null}
                {googleCalendarUrl(form) && !meetTimeProblem(form.start_time, form.end_time) && (
                  <a href={googleCalendarUrl(form)} target="_blank" rel="noopener noreferrer" className="btn-ghost" data-testid="meet-gcal">
                    <CalendarPlus size={13} />Google Calendar
                  </a>
                )}
              </div>
              <div className="flex gap-2">
                <button className="btn-ghost" onClick={() => setShow(false)}>Cancel</button>
                <button className="btn-primary disabled:opacity-60" onClick={save} disabled={saving || !!meetTimeProblem(form.start_time, form.end_time)} data-testid="meet-save">{saving ? "Saving…" : editing ? "Save" : "Schedule"}</button>
              </div>
            </div>
          </div>
        </div>
      )}
    </>
  );
}
function F({ l, v, oc, t = "text", cls = "", t2 }) {
  return (
    <div className={cls}>
      <label className="text-[11px] font-semibold uppercase tracking-wider text-[var(--ink-3)] block mb-1">{l}</label>
      <input type={t} value={v} onChange={(e) => oc(e.target.value)} className="w-full px-3 py-2 rounded-lg border border-[var(--border)] bg-white text-sm outline-none focus:border-[var(--brand)]" data-testid={t2} />
    </div>
  );
}
