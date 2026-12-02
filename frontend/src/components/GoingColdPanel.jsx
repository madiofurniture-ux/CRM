import { useCallback, useEffect, useMemo, useState } from "react";
import { Link } from "react-router-dom";
import { CheckCircle2, MessageCircle, Phone, Settings2, Snowflake } from "lucide-react";
import { toast } from "sonner";
import EmptyState from "@/components/EmptyState";
import { useWhyLost } from "@/components/LostReasonDialog";
import { useAuth } from "@/context/AuthContext";
import useWorkflow, { stageErrorMessage } from "@/hooks/useWorkflow";
import api, { formatApiError } from "@/lib/api";
import { fmtDate, inrFull, isoDateIST } from "@/lib/format";
import { telHref } from "@/lib/phone";

/**
 * Going Cold (GET /followups/going-cold, docs/FOLLOWUPS.md): open leads and quotations without meaningful activity
 * (a timeline note or call, a stage change, a revised offer, a completed follow-up task) for the company's three steps
 * (needs attention / going cold / at risk). A lead with open quotations is listed by its quotations. Each card can be
 * acted on in place: log a call or note (the record's timeline), book a follow-up (the lead's date / the quotation's
 * next follow-up, which also puts it on the owner's day), or change the stage (server-checked, Lost asks why).
 * Nothing is sent to a customer and no stage changes by itself.
 */
const STEPS = ["needs_attention", "going_cold", "at_risk"];
const STEP_TONE = {
  needs_attention: "text-amber-800 bg-amber-50 border-amber-200",
  going_cold: "text-blue-800 bg-blue-50 border-blue-200",
  at_risk: "text-red-800 bg-red-50 border-red-200",
};
const LOG_KINDS = [
  ["call", "Call: spoke", "Call: "],
  ["call", "Call: no answer", "Call, no answer: "],
  ["whatsapp", "WhatsApp sent", "WhatsApp: "],
  ["customer-reply", "Customer replied", "Customer replied: "],
  ["visit", "Visit / meeting", "Visit: "],
  ["note", "Note", ""],
];
const SORTS = { idle: "Most days quiet", value: "Highest value", name: "Name" };
const ctl = "px-2.5 py-1.5 rounded-lg border border-[var(--border)] bg-white text-sm";

const plusDays = (n) => {
  const d = new Date();
  d.setDate(d.getDate() + n);
  return isoDateIST(d);
};
const waLink = (phone) => `https://wa.me/91${String(phone || "").replace(/\D/g, "").slice(-10)}`;
const recordLink = (r) => (r.kind === "lead" ? `/leads/${r.id}` : `/quotes/ws/${r.id}`);
const entityOf = (r) => (r.kind === "lead" ? "leads" : "quotes");

export default function GoingColdPanel({ onCount }) {
  const { user, canDo } = useAuth();
  // The two workflows' stages, loaded once for every card's "Change stage" list.
  const stageLabels = { lead: useWorkflow("lead").labels, quote: useWorkflow("quote").labels };
  const [showBooked, setShowBooked] = useState(false);
  const [showLapsed, setShowLapsed] = useState(false);
  const [data, setData] = useState(null);
  const [failed, setFailed] = useState(false);
  const [f, setF] = useState({ q: "", step: "", division: "", owner: "", kind: "", stage: "", sort: "idle" });
  const set = (k) => (v) => setF((p) => ({ ...p, [k]: v }));

  const load = useCallback(async () => {
    setFailed(false);
    try {
      const { data: d } = await api.get("/followups/going-cold",
        { params: { include_scheduled: showBooked, include_expired: showLapsed }, skipCache: true });
      setData(d);
      if (!showBooked && !showLapsed) onCount?.(d.counts.total);
    } catch {
      setFailed(true);
    }
  }, [showBooked, showLapsed, onCount]);
  useEffect(() => { load(); }, [load]);

  const rows = useMemo(() => {
    if (!data) return [];
    const q = f.q.trim().toLowerCase();
    const out = data.rows.filter((r) => (!f.step || r.bucket === f.step)
      && (!f.division || (r.divisions.length ? r.divisions : ["No division"]).includes(f.division))
      && (!f.owner || (r.owner || "Unassigned") === f.owner)
      && (!f.kind || r.kind === f.kind)
      && (!f.stage || r.stage === f.stage)
      && (!q || [r.name, r.ref, r.phone, r.owner].some((v) => String(v || "").toLowerCase().includes(q))));
    const by = { idle: (a, b) => b.idle_days - a.idle_days || b.value - a.value,
                 value: (a, b) => b.value - a.value || b.idle_days - a.idle_days,
                 name: (a, b) => a.name.localeCompare(b.name) };
    return [...out].sort(by[f.sort]);
  }, [data, f]);

  if (failed) {
    return (
      <div className="text-center py-10">
        <div className="text-sm text-[var(--danger)] mb-2">Couldn't load the deals going cold.</div>
        <button className="btn-ghost" onClick={load}>Retry</button>
      </div>
    );
  }
  if (!data) return <div className="h-24 rounded-2xl bg-black/5 animate-pulse" aria-busy="true" />;

  const th = data.thresholds;
  const stages = [...new Set(data.rows.map((r) => r.stage).filter(Boolean))].sort();
  const filtered = Object.entries(f).some(([k, v]) => k !== "sort" && v);

  return (
    <div data-testid="going-cold">
      <div className="flex flex-wrap items-center gap-2 mb-3 text-sm text-[var(--ink-2)]">
        <Snowflake size={15} className="text-blue-600" />
        <span>Open deals with no call, note, stage change or revised offer for {th.needs_attention}+ days and no follow-up booked.</span>
        {user?.role === "admin" && <ThresholdEditor th={th} labels={data.labels} onSaved={load} />}
      </div>

      <div className="grid grid-cols-3 gap-2 mb-3">
        {STEPS.map((s) => (
          <button key={s} onClick={() => set("step")(f.step === s ? "" : s)} data-testid={`cold-step-${s}`}
            className={`rounded-2xl border p-3 text-left ${STEP_TONE[s]} ${f.step === s ? "ring-2 ring-[var(--brand)]" : ""}`}>
            <div className="text-[10px] uppercase tracking-wider font-bold">{data.labels[s]} · {th[s]}+ days</div>
            <div className="font-heading font-bold text-2xl">{data.by_bucket[s].count}</div>
            <div className="text-[11px]">{data.by_bucket[s].leads} leads · {data.by_bucket[s].quotes} quotations · {inrFull(data.by_bucket[s].value)}</div>
          </button>
        ))}
      </div>

      <div className="flex flex-wrap gap-2 mb-3" aria-label="Filters">
        <input value={f.q} onChange={(e) => set("q")(e.target.value)} placeholder="Search name, number, phone" aria-label="Search"
               className={`${ctl} flex-1 min-w-[160px]`} data-testid="cold-search" />
        <select value={f.division} onChange={(e) => set("division")(e.target.value)} aria-label="Division" className={ctl} data-testid="cold-division">
          <option value="">All divisions</option>
          {data.by_division.map((d) => <option key={d.name} value={d.name}>{d.name} ({d.count})</option>)}
        </select>
        <select value={f.owner} onChange={(e) => set("owner")(e.target.value)} aria-label="Salesperson" className={ctl} data-testid="cold-owner">
          <option value="">Everyone</option>
          {data.by_owner.map((o) => <option key={o.name} value={o.name}>{o.name} ({o.count})</option>)}
        </select>
        <select value={f.kind} onChange={(e) => set("kind")(e.target.value)} aria-label="Leads or quotations" className={ctl} data-testid="cold-kind">
          <option value="">Leads and quotations</option>
          <option value="lead">Leads</option>
          <option value="quote">Quotations</option>
        </select>
        <select value={f.stage} onChange={(e) => set("stage")(e.target.value)} aria-label="Stage" className={ctl} data-testid="cold-stage">
          <option value="">Any stage</option>
          {stages.map((s) => <option key={s} value={s}>{s}</option>)}
        </select>
        <select value={f.sort} onChange={(e) => set("sort")(e.target.value)} aria-label="Sort" className={ctl} data-testid="cold-sort">
          {Object.entries(SORTS).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
        </select>
        <label className="inline-flex items-center gap-1.5 text-xs text-[var(--ink-2)]">
          <input type="checkbox" checked={showBooked} onChange={(e) => setShowBooked(e.target.checked)} data-testid="cold-show-booked" />
          Show ones with a follow-up booked
        </label>
        <label className="inline-flex items-center gap-1.5 text-xs text-[var(--ink-2)]">
          <input type="checkbox" checked={showLapsed} onChange={(e) => setShowLapsed(e.target.checked)} data-testid="cold-show-lapsed" />
          Show quotations past their validity
        </label>
      </div>

      <Summary data={data} />

      {rows.length === 0 ? (
        <EmptyState icon={CheckCircle2} title={filtered ? "Nothing matches these filters" : "Nothing going cold"}
          hint={filtered ? "Clear a filter to see more." : `Every open deal has had a call, note or stage change in the last ${th.needs_attention} days, or has a follow-up booked.`} />
      ) : (
        <div className="space-y-2">
          <div className="text-xs text-[var(--ink-3)]">{rows.length} of {data.counts.total} deals</div>
          {rows.map((r) => <ColdCard key={`${r.kind}-${r.id}`} r={r} labels={data.labels} stages={stageLabels[r.kind]}
                                   canDo={canDo} onDone={load} />)}
        </div>
      )}
    </div>
  );
}

function Summary({ data }) {
  const lost = data.lost || { leads: [], quotes: [], days: 90 };
  const table = (rows, cols) => (
    <table className="w-full text-xs">
      <thead><tr className="text-[var(--ink-3)]">{cols.map(([, h]) => <th key={h} className="text-left font-medium py-1">{h}</th>)}</tr></thead>
      <tbody>
        {rows.map((r) => (
          <tr key={r.name} className="border-t border-[var(--border)]">
            {cols.map(([k, h, fmt]) => <td key={h} className="py-1">{fmt ? fmt(r[k]) : r[k]}</td>)}
          </tr>
        ))}
      </tbody>
    </table>
  );
  const deals = [["name", "Name"], ["leads", "Leads"], ["quotes", "Quotations"], ["value", "Value", inrFull]];
  const reasons = [["name", "Reason"], ["count", "Deals"], ["value", "Value", inrFull]];
  return (
    <details className="mb-3 rounded-2xl border border-[var(--border)] bg-white p-3" data-testid="cold-summary">
      <summary className="text-sm font-semibold cursor-pointer">Totals by division and salesperson · past lost reasons</summary>
      <div className="grid md:grid-cols-2 gap-4 mt-3">
        <div>
          <h3 className="text-xs font-semibold mb-1">Going cold by division</h3>
          {table(data.by_division, deals)}
          <p className="text-[11px] text-[var(--ink-3)] mt-1">A lead wanting several divisions is counted in each; its value only in its main division.</p>
        </div>
        <div>
          <h3 className="text-xs font-semibold mb-1">Going cold by salesperson</h3>
          {table(data.by_owner, deals)}
        </div>
        <div className="md:col-span-2">
          <h3 className="text-xs font-semibold mb-1">Why deals were lost in the last {lost.days} days</h3>
          <p className="text-[11px] text-[var(--ink-3)] mb-1">Past losses, for context. They don't tell you why the deals above went quiet.</p>
          <div className="grid md:grid-cols-2 gap-4">
            <div><div className="text-[11px] font-medium">Leads</div>{lost.leads.length ? table(lost.leads, reasons) : <p className="text-xs text-[var(--ink-3)]">None lost.</p>}</div>
            <div><div className="text-[11px] font-medium">Quotations</div>{lost.quotes.length ? table(lost.quotes, reasons) : <p className="text-xs text-[var(--ink-3)]">None lost.</p>}</div>
          </div>
        </div>
      </div>
    </details>
  );
}

function ColdCard({ r, labels, stages, canDo, onDone }) {
  const withWhyLost = useWhyLost();
  const canEdit = canDo(entityOf(r), "edit");
  const [busy, setBusy] = useState(false);
  const [logOpen, setLogOpen] = useState(false);
  const [kind, setKind] = useState(0);
  const [text, setText] = useState("");
  const [next, setNext] = useState("");

  // -> true when saved. `null` from fn = the person closed the "why lost" question: nothing saved, nothing said.
  const act = async (fn, ok, errorText = (e) => formatApiError(e.response?.data?.detail) || "That didn't save") => {
    setBusy(true);
    try {
      if (await fn() === null) return false;
      toast.success(ok);
      onDone();
      return true;
    } catch (e) {
      toast.error(errorText(e));
      return false;
    } finally {
      setBusy(false);
    }
  };
  // Booking a date is a plan, not contact: it takes the deal off the list (and onto the owner's day) without
  // counting as activity. A lead's date makes/moves its one Follow-up task; a quotation's shows on Quote Follow-ups.
  const book = (n) => {
    const when = plusDays(n);
    return act(() => (r.kind === "lead" ? api.put(`/leads/${r.id}`, { follow_up_date: when })
                                        : api.put(`/quotes/${r.id}`, { next_follow_up: when })),
               `Follow-up booked for ${fmtDate(when)}`);
  };
  const saveLog = (e) => {
    e.preventDefault();
    const [k, , prefix] = LOG_KINDS[kind];
    if (!text.trim() && k === "note") return toast.error("Write the note first");
    const body = { text: `${prefix}${text.trim()}`.trim().replace(/:$/, "") || LOG_KINDS[kind][1], kind: k,
                   request_id: `cold-${r.id}-${Date.now()}` };
    if (next && canEdit) body.next_follow_up = next;
    return act(() => api.post(`/log/${r.kind}/${r.id}`, body), "Saved on the timeline").then((saved) => {
      if (saved) { setLogOpen(false); setText(""); setNext(""); }
    });
  };
  const moveStage = (stage) => stage && stage !== r.stage
    && act(() => withWhyLost((extra) => api.put(`/${entityOf(r)}/${r.id}`, { stage, ...extra })), `Moved to ${stage}`,
           stageErrorMessage);

  return (
    <div className="bg-white border border-[var(--border)] rounded-2xl p-3" data-testid={`cold-${r.id}`}>
      <div className="flex items-start justify-between gap-2">
        <div className="min-w-0">
          <Link to={recordLink(r)} className="font-semibold text-[var(--ink)] hover:underline">{r.name || "—"}</Link>
          <span className="ml-2 text-[10px] px-1.5 py-0.5 rounded bg-[var(--surface-2)] text-[var(--ink-3)] align-middle">
            {r.kind === "lead" ? `Lead${r.ref ? ` ${r.ref}` : ""}` : `Quotation ${r.ref}`}
          </span>
          <span className={`ml-1 text-[10px] px-1.5 py-0.5 rounded border align-middle ${STEP_TONE[r.bucket]}`}>{labels[r.bucket]}</span>
          {r.expired && <span className="ml-1 text-[10px] px-1.5 py-0.5 rounded bg-amber-50 text-amber-700 align-middle">offer lapsed</span>}
          <div className="text-xs text-[var(--ink-3)] mt-0.5">
            {[r.divisions.join(" + ") || "No division", r.owner || "Unassigned", r.stage, r.value ? inrFull(r.value) : ""].filter(Boolean).join(" · ")}
          </div>
          <div className="text-xs mt-1">
            <b>{r.idle_days} days quiet</b>
            <span className="text-[var(--ink-3)]"> · last: {r.last_what.toLowerCase()} on {fmtDate(r.last_activity)}</span>
            {r.scheduled && <span className="text-[var(--moss,#2f6f4f)]"> · follow-up booked {fmtDate(r.next_follow_up)}</span>}
            {r.follow_up_overdue && <span className="text-[var(--danger)]"> · follow-up was due {fmtDate(r.next_follow_up)}</span>}
          </div>
          <div className="text-xs mt-1 text-[var(--ink-2)]" data-testid={`cold-next-${r.id}`}>Next: {r.next_action}</div>
        </div>
        <div className="flex gap-1.5 shrink-0">
          {r.phone && <a href={telHref(r.phone, r.phone_country_code)} className="p-2.5 rounded-lg border border-[var(--border)]" aria-label={`Call ${r.name}`}><Phone size={15} /></a>}
          {r.phone && <a href={waLink(r.phone)} target="_blank" rel="noreferrer" className="p-2.5 rounded-lg border border-emerald-200 text-emerald-700" aria-label={`WhatsApp ${r.name}`}><MessageCircle size={15} /></a>}
        </div>
      </div>

      <div className="flex flex-wrap items-center gap-1.5 mt-2">
        <button disabled={busy} onClick={() => setLogOpen((v) => !v)} data-testid={`cold-log-${r.id}`}
          className="px-2.5 py-1.5 rounded-lg border border-[var(--border)] text-xs font-medium hover:bg-[var(--surface-2)]">Log call / note</button>
        {canEdit && [["Tomorrow", 1], ["+3 days", 3], ["+1 week", 7]].map(([label, n]) => (
          <button key={label} disabled={busy} onClick={() => book(n)} data-testid={`cold-plan-${r.id}-${n}`}
            className="px-2.5 py-1.5 rounded-lg border border-[var(--border)] text-xs font-medium hover:bg-[var(--surface-2)] disabled:opacity-50">
            Follow up {label === "Tomorrow" ? "tomorrow" : label}
          </button>
        ))}
        {canEdit && (
          <select value="" onChange={(e) => moveStage(e.target.value)} disabled={busy} aria-label={`Change stage of ${r.name}`}
                  className="px-2 py-1.5 rounded-lg border border-[var(--border)] text-xs bg-white" data-testid={`cold-stage-${r.id}`}>
            <option value="">Change stage…</option>
            {stages.filter((s) => s !== r.stage).map((s) => <option key={s} value={s}>{s}</option>)}
          </select>
        )}
        <Link to={recordLink(r)} className="text-xs text-[var(--brand)] font-medium px-1">Open {r.kind === "lead" ? "lead" : "quotation"}</Link>
        {r.customer_id && <Link to={`/customers/${r.customer_id}`} className="text-xs text-[var(--brand)] font-medium px-1">Customer history</Link>}
      </div>

      {logOpen && (
        <form onSubmit={saveLog} className="flex flex-wrap gap-2 mt-2" data-testid={`cold-logform-${r.id}`}>
          <select value={kind} onChange={(e) => setKind(Number(e.target.value))} aria-label="What happened" className={ctl}>
            {LOG_KINDS.map(([, label], i) => <option key={label} value={i}>{label}</option>)}
          </select>
          <input value={text} onChange={(e) => setText(e.target.value)} placeholder="What was said / agreed" aria-label="Note"
                 className={`${ctl} flex-1 min-w-[160px]`} />
          {canEdit && (
            <label className="inline-flex items-center gap-1 text-xs">Next follow-up
              <input type="date" value={next} min={plusDays(0)} onChange={(e) => setNext(e.target.value)} className={ctl} aria-label="Next follow-up" />
            </label>
          )}
          <button type="submit" className="btn-primary" disabled={busy}>Save</button>
        </form>
      )}
    </div>
  );
}

function ThresholdEditor({ th, labels, onSaved }) {
  const [open, setOpen] = useState(false);
  const [v, setV] = useState(th);
  useEffect(() => setV(th), [th]);
  const save = async (e) => {
    e.preventDefault();
    try {
      await api.put("/followups/going-cold/settings", { thresholds: Object.fromEntries(STEPS.map((s) => [s, Number(v[s])])) });
      toast.success("Steps saved");
      setOpen(false);
      onSaved();
    } catch (err) {
      toast.error(formatApiError(err.response?.data?.detail) || "Couldn't save the steps");
    }
  };
  if (!open) {
    return (
      <button onClick={() => setOpen(true)} className="ml-auto inline-flex items-center gap-1 text-xs text-[var(--brand)]" data-testid="cold-steps-edit">
        <Settings2 size={13} /> Change the steps
      </button>
    );
  }
  return (
    <form onSubmit={save} className="w-full flex flex-wrap items-center gap-2 rounded-xl border border-[var(--border)] bg-white p-2" data-testid="cold-steps-form">
      {STEPS.map((s) => (
        <label key={s} className="inline-flex items-center gap-1 text-xs">{labels[s]} after
          <input type="number" min={1} max={365} value={v[s]} onChange={(e) => setV((p) => ({ ...p, [s]: e.target.value }))}
                 className="w-16 px-2 py-1 rounded border border-[var(--border)]" aria-label={`${labels[s]} after days`} /> days
        </label>
      ))}
      <button type="submit" className="btn-primary">Save</button>
      <button type="button" className="btn-ghost" onClick={() => setOpen(false)}>Cancel</button>
    </form>
  );
}
