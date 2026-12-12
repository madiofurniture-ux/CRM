import { useEffect, useMemo, useRef, useState } from "react";
import { useNavigate } from "react-router-dom";
import ColumnFilters from "@/components/ColumnFilters";
import useColumnFilters from "@/hooks/useColumnFilters";

const COLUMNS = [
  { key: "date", label: "Date", type: "date" },
  { key: "name", label: "Name", type: "text" },
  { key: "phone", label: "Phone", type: "text" },
  { key: "company", label: "Company", type: "text" },
  { key: "location", label: "Location", type: "text" },
  { key: "division", label: "Division", type: "select" },
  { key: "call_type", label: "Call type", type: "select" },
  { key: "outcome", label: "Outcome", type: "select" },
  { key: "by_user", label: "Caller", type: "select" },
  { key: "follow_up_date", label: "Follow-up", type: "date", get: (r) => r.follow_up_date || r.callback_date || "" },
  { key: "converted", label: "Lead", type: "select", get: (r) => (r.lead_id ? "Converted" : "Not converted"), options: ["Converted", "Not converted"] },
];
import Topbar from "@/components/Topbar";
import SectionTabs from "@/components/SectionTabs";
import EmptyState from "@/components/EmptyState";
import ErrorState from "@/components/ErrorState";
import { Skeleton } from "@/components/ui/skeleton";
import { useAuth } from "@/context/AuthContext";
import { latestOnly, peopleSearchUrl } from "@/lib/peopleSearch";
import api, { formatApiError } from "@/lib/api";
import { fmtDate, todayIST, isoDateIST } from "@/lib/format";
import { toast } from "sonner";
import { PhoneOutgoing, UserPlus, Trash2, ArrowUpRight } from "lucide-react";
import { useTenantConfig } from "@/context/TenantConfigContext";
import usePicklists from "@/hooks/usePicklists";
import { telHref, displayPhone, matchesSearch } from "@/lib/phone";

/**
 * Call log: reps record every cold call (and follow-up / inbound call) as they
 * make it. Built for speed: number, name, one tap for the outcome, save, next.
 * An interested caller becomes a lead with one click ("Convert to lead"),
 * which links to an existing lead instead if the number is already one.
 */
const OUTCOMES = ["Interested", "Callback", "Not interested", "No answer", "Busy", "Wrong number"];
const CONNECTED = new Set(["Interested", "Callback", "Not interested"]);
const TYPES = ["Cold call", "Follow-up", "Inbound"];
// Follow-up booked with the call (a task: the lead's follow-up, else a call-back for the caller). Days from today.
const FOLLOW_UPS = [["", "None"], [1, "Tomorrow"], [3, "In 3 days"], [7, "Next week"]];
// What each outcome suggests until the caller picks one themselves.
const SUGGESTED_FOLLOW_UP = { Interested: 3, Callback: 1, "No answer": 1, Busy: 1 };
const daysFromToday = (n) => { const d = new Date(); d.setDate(d.getDate() + Number(n)); return isoDateIST(d); };
const DEFAULT_NOTES = ["Sent catalogue on WhatsApp", "Will visit the showroom", "Wants a quotation", "Site visit needed",
  "Budget discussed", "Call after a week", "Bought elsewhere"];
const OUTCOME_TONE = {
  Interested: "bg-[var(--moss-soft)] text-[var(--color-success)]",
  Callback: "bg-[var(--color-primary-soft)] text-[var(--color-primary)]",
  "Not interested": "bg-[var(--color-surface-muted)] text-[var(--color-text-muted)]",
  "No answer": "bg-[var(--warn-soft)] text-[var(--color-warning)]",
  Busy: "bg-[var(--warn-soft)] text-[var(--color-warning)]",
  "Wrong number": "bg-[var(--danger-soft)] text-[var(--color-danger)]",
};
const RANGES = [["today", "Today"], ["7", "Last 7 days"], ["30", "Last 30 days"], ["all", "All"]];

const field = "px-2.5 py-2 rounded-[var(--radius-sm)] border border-[var(--color-border-strong,var(--color-border))] bg-[var(--color-surface)] text-sm outline-none focus:border-[var(--color-primary)]";

const blank = (division = "Furniture") => ({
  phone: "", name: "", company: "", location: "", division, customer_id: "", call_type: "Cold call",
  outcome: "", notes: "", callback_date: "", follow_up_date: "", follow_up_set: false,
});

export default function Calls() {
  const nav = useNavigate();
  const { canDo } = useAuth();
  const canCreate = canDo("calls", "create");
  const canEdit = canDo("calls", "edit");
  const canDelete = canDo("calls", "delete");

  const [rows, setRows] = useState([]);
  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState(null);
  const [form, setForm] = useState(blank());
  const [saving, setSaving] = useState(false);
  const [converting, setConverting] = useState(null);
  const [range, setRange] = useState("today");
  const [fOutcome, setFOutcome] = useState("All");
  const [fCaller, setFCaller] = useState("All");
  const [search, setSearch] = useState("");
  const phoneRef = useRef(null);
  const { values: pickValues } = usePicklists();
  const quickNotes = (pickValues("call_notes").length ? pickValues("call_notes") : DEFAULT_NOTES);
  const pickOutcome = (o) => setForm((f) => ({
    ...f, outcome: o,
    // the follow-up follows the outcome until the caller chooses one
    follow_up_date: f.follow_up_set ? f.follow_up_date : (SUGGESTED_FOLLOW_UP[o] ? daysFromToday(SUGGESTED_FOLLOW_UP[o]) : ""),
  }));
  const addNote = (n) => setForm((f) => {
    const cur = f.notes.trim();
    if (cur.toLowerCase().includes(n.toLowerCase())) return f;
    return { ...f, notes: cur ? `${cur.replace(/[.;,]\s*$/, "")}; ${n}` : n };
  });
  // Who the typed number is and what the call will be linked to (GET /calls/lookup), and people matching a typed
  // name (the Log Visitor search), so a known customer is never typed in again.
  const [who, setWho] = useState(null);
  const [nameHits, setNameHits] = useState([]);
  const lookupTimer = useRef(null);
  const nameTimer = useRef(null);
  const nameLine = useRef(null);                 // newest name search only, quietly (lib/peopleSearch.js)
  if (!nameLine.current) nameLine.current = latestOnly();
  const phoneDigits = form.phone.replace(/\D/g, "");
  useEffect(() => {
    clearTimeout(lookupTimer.current);
    if (phoneDigits.length < 10) { setWho(null); return undefined; }
    let live = true;
    lookupTimer.current = setTimeout(async () => {
      try {
        const { data } = await api.get(`/calls/lookup?phone=${phoneDigits.slice(-10)}`, { skipCache: true, background: true });
        if (!live) return;
        setWho(data);
        const p = data?.person;
        if (p) {
          setForm((f) => ({
            ...f,
            name: f.name.trim() ? f.name : p.name || "",
            company: f.company.trim() ? f.company : p.location || "",
            location: f.location || p.location || "",
            division: p.division && divisions.some((d) => d.slug === p.division) ? p.division : f.division,
            customer_id: p.customer_id || "",
          }));
        }
      } catch { if (live) setWho(null); }
    }, 300);
    return () => { live = false; };
  }, [phoneDigits]); // eslint-disable-line react-hooks/exhaustive-deps

  const typeName = (v) => {
    setForm((f) => ({ ...f, name: v }));
    clearTimeout(nameTimer.current);
    if (phoneDigits.length >= 10 || v.trim().length < 3) { setNameHits([]); return; }
    nameTimer.current = setTimeout(async () => {
      try {
        const { data, stale } = await nameLine.current.run(peopleSearchUrl(v, { includeWalkIns: true }));
        if (!stale) setNameHits((data || []).filter((c) => c.phone).slice(0, 6));
      } catch { setNameHits([]); }
    }, 250);
  };
  const pickName = (c) => {
    setNameHits([]);
    setForm((f) => ({ ...f, name: c.name || f.name, phone: c.phone || f.phone, customer_id: c.id || "" }));
  };

  const load = async () => {
    setLoading(true);
    setLoadError(null);
    try {
      const { data } = await api.get("/calls", { skipCache: true });
      setRows(data);
    } catch (e) {
      setLoadError(formatApiError(e.response?.data?.detail));
    } finally {
      setLoading(false);
    }
  };
  useEffect(() => { load(); }, []);

  const since = useMemo(() => {
    if (range === "all") return "";
    if (range === "today") return todayIST();
    const d = new Date();
    d.setDate(d.getDate() - (Number(range) - 1));
    return isoDateIST(d);
  }, [range]);

  const callers = useMemo(() => [...new Set(rows.map((r) => r.by_user).filter(Boolean))].sort(), [rows]);

  const cf = useColumnFilters("calls", COLUMNS);
  const { divisions } = useTenantConfig();
  const applyColumns = cf.apply;
  const filtered = useMemo(() => {
    const q = search.trim().toLowerCase();
    return applyColumns(rows.filter((r) =>
      (!since || String(r.date || "") >= since)
      && (fOutcome === "All" || r.outcome === fOutcome)
      && (fCaller === "All" || r.by_user === fCaller)
      && matchesSearch(q, [r.name, r.phone, r.company, r.location, r.notes], [r.phone])));
  }, [rows, since, fOutcome, fCaller, search, applyColumns]);

  const stats = useMemo(() => {
    const total = filtered.length;
    const connected = filtered.filter((r) => CONNECTED.has(r.outcome)).length;
    const interested = filtered.filter((r) => r.outcome === "Interested").length;
    const converted = filtered.filter((r) => r.lead_id).length;
    return { total, connected, interested, converted,
      connectRate: total ? Math.round((connected / total) * 100) : 0 };
  }, [filtered]);

  const save = async (e) => {
    e?.preventDefault();
    if (!form.phone.trim()) { toast.error("Enter the phone number"); return; }
    if (!form.outcome) { toast.error("Pick how the call went"); return; }
    setSaving(true);
    try {
      const { follow_up_set, ...body } = form; // eslint-disable-line no-unused-vars
      const { data } = await api.post("/calls", { ...body, date: todayIST(),
        callback_date: form.outcome === "Callback" ? form.follow_up_date : "" });
      setRows((p) => [data, ...p]);
      toast.success(data.follow_up_date
        ? `Call logged · follow-up task for ${fmtDate(data.follow_up_date)}${data.lead_id ? " on the lead" : ""}`
        : "Call logged");
      setForm(blank(form.division));       // keep the division for the next call
      setWho(null);
      phoneRef.current?.focus();
    } catch (err) {
      toast.error(formatApiError(err.response?.data?.detail));
    } finally {
      setSaving(false);
    }
  };

  const convert = async (r) => {
    setConverting(r.id);
    try {
      const { data } = await api.post(`/calls/${r.id}/convert`);
      setRows((p) => p.map((x) => (x.id === r.id ? { ...x, lead_id: data.lead_id } : x)));
      toast.success(data.created ? `Lead created for ${data.lead.name}` : `Linked to existing lead ${data.lead.name}`);
    } catch (err) {
      toast.error(formatApiError(err.response?.data?.detail));
    } finally {
      setConverting(null);
    }
  };

  const setOutcome = async (r, outcome) => {
    try {
      const { data } = await api.put(`/calls/${r.id}`, { outcome });
      setRows((p) => p.map((x) => (x.id === r.id ? { ...x, ...data } : x)));
    } catch (err) {
      toast.error(formatApiError(err.response?.data?.detail));
    }
  };

  const remove = async (r) => {
    if (!window.confirm(`Delete the call to ${r.name || r.phone}?`)) return;
    try {
      await api.delete(`/calls/${r.id}`);
      setRows((p) => p.filter((x) => x.id !== r.id));
    } catch (err) {
      toast.error(formatApiError(err.response?.data?.detail));
    }
  };

  return (
    <>
      <Topbar title="Call Log" subtitle="Log every call as you make it, and convert interested callers to leads" />
      <SectionTabs group="leads" />
      <div className="p-4 md:p-6 space-y-5" data-testid="calls-page">
        {canCreate && (
          <form onSubmit={save} className="rounded-[var(--radius-lg)] border border-[var(--color-border)] bg-[var(--color-surface)] p-4 space-y-3" data-testid="call-form">
            <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-[1fr_1fr_1fr_9rem_9rem]">
              <input ref={phoneRef} className={field} placeholder="Phone number" inputMode="tel" aria-label="Phone number"
                     value={form.phone} onChange={(e) => setForm({ ...form, phone: e.target.value })} data-testid="call-phone" />
              <div className="relative">
                <input className={`${field} w-full`} placeholder="Name" aria-label="Name"
                       value={form.name} onChange={(e) => typeName(e.target.value)} data-testid="call-name" />
                {nameHits.length > 0 && (
                  <div className="absolute z-20 mt-1 w-full max-h-60 overflow-y-auto rounded-lg border border-[var(--color-border)] bg-[var(--color-surface)] shadow-lg" data-testid="call-name-hits">
                    {nameHits.map((c) => (
                      <button key={c.id || `${c.kind}-${c.source_id}`} type="button" onClick={() => pickName(c)}
                              className="w-full text-left px-3 py-2 text-sm hover:bg-[var(--color-surface-muted)]">
                        <span className="font-medium">{c.name}</span>
                        <span className="ml-2 text-xs text-[var(--color-text-muted)]">{c.phone}{c.code ? ` · ${c.code}` : c.kind ? ` · ${c.kind === "lead" ? "Lead" : "Walk-in"}` : ""}</span>
                      </button>
                    ))}
                  </div>
                )}
              </div>
              <input className={field} placeholder="Company or area (optional)" aria-label="Company or area"
                     value={form.company} onChange={(e) => setForm({ ...form, company: e.target.value })} />
              <select className={field} aria-label="Division" value={form.division}
                      onChange={(e) => setForm({ ...form, division: e.target.value })}>
                {divisions.map((d) => <option key={d.id} value={d.slug}>{d.slug}</option>)}
              </select>
              <select className={field} aria-label="Call type" value={form.call_type}
                      onChange={(e) => setForm({ ...form, call_type: e.target.value })}>
                {TYPES.map((t) => <option key={t}>{t}</option>)}
              </select>
            </div>
            {who && (who.person || who.lead || who.visitor) && (
              <div className="text-xs rounded-md bg-[var(--color-surface-muted)] px-3 py-2 flex flex-wrap items-center gap-x-3 gap-y-1" data-testid="call-who">
                <span className="font-medium text-[var(--color-text)]">
                  {who.person?.name || "Known number"}{who.person?.code ? ` · ${who.person.code}` : ""}
                </span>
                <span className="text-[var(--color-text-muted)]">This call will be linked to:</span>
                {who.visitor && <span data-testid="call-who-visitor">Walk-in {fmtDate(who.visitor.date)}</span>}
                {who.lead
                  ? <span data-testid="call-who-lead">Lead · {who.lead.stage || "Open"}</span>
                  : <span className="text-[var(--color-text-muted)]">no open lead (convert after the call if interested)</span>}
                {who.quote && <span data-testid="call-who-quote">Quotation {who.quote.quote_no}{who.quote.stage ? ` · ${who.quote.stage}` : ""}</span>}
              </div>
            )}
            <fieldset>
              <legend className="sr-only">Outcome</legend>
              <div className="flex flex-wrap gap-2" data-testid="call-outcomes">
                {OUTCOMES.map((o) => (
                  <button key={o} type="button" aria-pressed={form.outcome === o}
                          onClick={() => pickOutcome(o)}
                          className={`px-3 py-1.5 rounded-full text-sm border ${form.outcome === o
                            ? "border-[var(--color-primary)] bg-[var(--color-primary)] text-white"
                            : "border-[var(--color-border-strong,var(--color-border))] text-[var(--color-text)] hover:bg-[var(--color-surface-muted)]"}`}>
                    {o}
                  </button>
                ))}
              </div>
            </fieldset>
            <div className="flex flex-wrap gap-1.5" data-testid="call-quick-notes" aria-label="Quick notes">
              {quickNotes.map((n) => (
                <button key={n} type="button" onClick={() => addNote(n)}
                        className="px-2.5 py-1 rounded-full text-xs border border-dashed border-[var(--color-border-strong,var(--color-border))] text-[var(--color-text-muted)] hover:bg-[var(--color-surface-muted)] hover:text-[var(--color-text)]">
                  + {n}
                </button>
              ))}
            </div>
            <div className="flex flex-wrap items-center gap-2 text-sm" data-testid="call-follow-up" role="group" aria-label="Follow up">
              <span className="text-[var(--color-text-muted)]">Follow up:</span>
              {FOLLOW_UPS.map(([n, label]) => {
                const d = n === "" ? "" : daysFromToday(n);
                const on = form.follow_up_date === d;
                return (
                  <button key={label} type="button" aria-pressed={on}
                          onClick={() => setForm((f) => ({ ...f, follow_up_date: d, follow_up_set: true }))}
                          className={`px-3 py-1 rounded-full text-xs border ${on
                            ? "border-[var(--color-primary)] bg-[var(--color-primary)] text-white"
                            : "border-[var(--color-border-strong,var(--color-border))] hover:bg-[var(--color-surface-muted)]"}`}>
                    {label}
                  </button>
                );
              })}
              <input type="date" className={`${field} py-1`} aria-label="Follow-up date" min={todayIST()}
                     value={form.follow_up_date} data-testid="call-follow-up-date"
                     onChange={(e) => setForm((f) => ({ ...f, follow_up_date: e.target.value, follow_up_set: true }))} />
              {form.follow_up_date && (
                <span className="text-xs text-[var(--color-text-muted)]">
                  {who?.lead ? "moves the lead's follow-up (task)" : "adds a call-back task for you"}
                </span>
              )}
            </div>
            <div className="grid gap-3 sm:grid-cols-[1fr_auto] items-start">
              <input className={field} placeholder="Notes: what they need, budget, best time to call" aria-label="Notes"
                     value={form.notes} onChange={(e) => setForm({ ...form, notes: e.target.value })} data-testid="call-notes" />
              <button type="submit" className="btn-primary justify-center" disabled={saving} data-testid="call-save">
                <PhoneOutgoing size={14} /> {saving ? "Saving…" : "Log call"}
              </button>
            </div>
          </form>
        )}

        <div className="grid grid-cols-2 lg:grid-cols-5 gap-3" data-testid="call-stats">
          {[
            ["Calls", stats.total],
            ["Connected", stats.connected],
            ["Connect rate", `${stats.connectRate}%`],
            ["Interested", stats.interested],
            ["Converted to leads", stats.converted],
          ].map(([label, value]) => (
            <div key={label} className="rounded-[var(--radius-lg)] border border-[var(--color-border)] bg-[var(--color-surface)] px-4 py-3">
              <div className="text-xs text-[var(--color-text-muted)]">{label}</div>
              <div className="text-2xl font-heading font-bold text-[var(--color-text)] tabular-nums">{value}</div>
            </div>
          ))}
        </div>

        <div className="flex flex-wrap gap-2 items-center">
          <div role="group" aria-label="Date range" className="inline-flex max-w-full overflow-x-auto rounded-[var(--radius-sm)] border border-[var(--color-border-strong,var(--color-border))]">
            {RANGES.map(([k, label]) => (
              <button key={k} type="button" aria-pressed={range === k} onClick={() => setRange(k)}
                      className={`px-3 py-1.5 text-sm whitespace-nowrap ${range === k ? "bg-[var(--color-primary)] text-white" : "bg-[var(--color-surface)] hover:bg-[var(--color-surface-muted)]"}`}>
                {label}
              </button>
            ))}
          </div>
          <select className={field} aria-label="Outcome filter" value={fOutcome} onChange={(e) => setFOutcome(e.target.value)}>
            <option value="All">All outcomes</option>
            {OUTCOMES.map((o) => <option key={o}>{o}</option>)}
          </select>
          <select className={field} aria-label="Caller filter" value={fCaller} onChange={(e) => setFCaller(e.target.value)}>
            <option value="All">All callers</option>
            {callers.map((c) => <option key={c}>{c}</option>)}
          </select>
          <input className={`${field} flex-1 min-w-[12rem]`} placeholder="Search name, number, notes" aria-label="Search calls"
                 value={search} onChange={(e) => setSearch(e.target.value)} />
          <ColumnFilters filters={cf} rows={rows} shown={filtered.length} testid="calls-filters" />
        </div>

        {loadError ? (
          <ErrorState hint={loadError} onRetry={load} />
        ) : loading ? (
          <div className="space-y-2">{[0, 1, 2].map((i) => <Skeleton key={i} className="h-12 w-full" />)}</div>
        ) : !filtered.length ? (
          <div className="rounded-[var(--radius-lg)] border border-[var(--color-border)] bg-[var(--color-surface)]">
            <EmptyState icon={PhoneOutgoing} title={rows.length ? "No calls match these filters" : "No calls logged yet"}
                        hint={rows.length ? "Try a wider date range." : "Log your first call above. It takes a few seconds."}
                        tip={rows.length ? "" : "Type the phone number, tap what happened, add a note, Save."} tour="call" />
          </div>
        ) : (
          <div className="rounded-[var(--radius-lg)] border border-[var(--color-border)] bg-[var(--color-surface)] overflow-x-auto">
            <table className="w-full text-sm">
              <thead className="text-left text-xs text-[var(--color-text-muted)] border-b border-[var(--color-border)]">
                <tr>
                  <th className="px-4 py-2.5 font-medium">Date</th>
                  <th className="px-4 py-2.5 font-medium">Contact</th>
                  <th className="px-4 py-2.5 font-medium">Outcome</th>
                  <th className="px-4 py-2.5 font-medium hidden md:table-cell">Notes</th>
                  <th className="px-4 py-2.5 font-medium hidden sm:table-cell">Caller</th>
                  <th className="px-4 py-2.5 font-medium text-right">Lead</th>
                </tr>
              </thead>
              <tbody>
                {filtered.map((r) => (
                  <tr key={r.id} className="border-b border-[var(--color-border)] last:border-0 align-top" data-testid={`call-row-${r.id}`}>
                    <td className="px-4 py-2.5 whitespace-nowrap text-[var(--color-text-muted)]">
                      {fmtDate(r.date)}
                      <div className="text-xs">{r.call_type}</div>
                    </td>
                    <td className="px-4 py-2.5">
                      <div className="font-medium text-[var(--color-text)]">{r.name || "Unknown"}</div>
                      <div className="text-xs text-[var(--color-text-muted)]">
                        <a href={telHref(r.phone, r.phone_country_code)} className="hover:underline">{displayPhone(r.phone, r.phone_country_code)}</a>
                        {r.company ? ` · ${r.company}` : ""}{r.division ? ` · ${r.division}` : ""}
                      </div>
                    </td>
                    <td className="px-4 py-2.5">
                      {canEdit ? (
                        <select aria-label={`Outcome for ${r.name || r.phone}`} value={r.outcome}
                                onChange={(e) => setOutcome(r, e.target.value)}
                                className={`px-2 py-1 rounded-full text-xs font-medium border-0 ${OUTCOME_TONE[r.outcome] || ""}`}>
                          {OUTCOMES.map((o) => <option key={o}>{o}</option>)}
                        </select>
                      ) : (
                        <span className={`px-2 py-1 rounded-full text-xs font-medium ${OUTCOME_TONE[r.outcome] || ""}`}>{r.outcome}</span>
                      )}
                      {(r.follow_up_date || (r.outcome === "Callback" && r.callback_date)) && (
                        <div className="text-xs text-[var(--color-text-muted)] mt-1">
                          Follow up {fmtDate(r.follow_up_date || r.callback_date)}
                          {r.task_id && <button type="button" onClick={() => nav("/tasks")} className="ml-1 text-[var(--color-primary)] hover:underline">Task →</button>}
                        </div>
                      )}
                    </td>
                    <td className="px-4 py-2.5 hidden md:table-cell text-[var(--color-text-muted)] max-w-xs">{r.notes}</td>
                    <td className="px-4 py-2.5 hidden sm:table-cell text-[var(--color-text-muted)]">{r.by_user}</td>
                    <td className="px-4 py-2.5 text-right whitespace-nowrap">
                      {r.lead_id ? (
                        <span className="inline-flex items-center gap-3" data-testid={`call-links-${r.id}`}>
                          {r.visitor_id && (
                            <span className="text-xs text-[var(--color-text-muted)]" title="Their walk-in is linked">Walk-in ✓</span>
                          )}
                          <button type="button" onClick={() => nav(`/leads/${r.lead_id}`)}
                                  className="inline-flex items-center gap-1 text-[var(--color-primary)] hover:underline text-sm">
                            Lead <ArrowUpRight size={13} />
                          </button>
                          {r.quote_id && (
                            <button type="button" onClick={() => nav(`/quotes/${r.quote_id}`)}
                                    className="inline-flex items-center gap-1 text-[var(--color-primary)] hover:underline text-sm">
                              Quote <ArrowUpRight size={13} />
                            </button>
                          )}
                        </span>
                      ) : canEdit && ["Interested", "Callback"].includes(r.outcome) ? (
                        <button type="button" className="btn-ghost text-xs" disabled={converting === r.id}
                                onClick={() => convert(r)} data-testid={`call-convert-${r.id}`}>
                          <UserPlus size={13} /> {converting === r.id ? "Converting…" : "Convert to lead"}
                        </button>
                      ) : null}
                      {canDelete && (
                        <button type="button" aria-label={`Delete call to ${r.name || r.phone}`} onClick={() => remove(r)}
                                className="ml-1 p-1.5 rounded text-[var(--color-danger)] hover:bg-[var(--danger-soft)] align-middle">
                          <Trash2 size={13} />
                        </button>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>
    </>
  );
}
