import { useCallback, useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { CheckCircle2, MessageCircle, Phone, Snowflake } from "lucide-react";
import { toast } from "sonner";
import EmptyState from "@/components/EmptyState";
import api, { formatApiError } from "@/lib/api";
import { fmtDate, inrFull, isoDateIST } from "@/lib/format";

/**
 * Going cold (GET /followups/going-cold): open leads and quotations nobody has touched — no timeline note, stage
 * change or call — for N days, with no follow-up booked from today on. A lead with open quotations is listed by its
 * quotations. Booking a follow-up takes a deal off the list (it is planned, not forgotten).
 */
const DAY_CHOICES = [7, 14, 30];

const plusDays = (n) => {
  const d = new Date();
  d.setDate(d.getDate() + n);
  return isoDateIST(d);
};
const waLink = (phone) => `https://wa.me/91${String(phone || "").replace(/\D/g, "").slice(-10)}`;
const chip = (on) => `px-3 py-1.5 rounded-full text-xs font-semibold border whitespace-nowrap ${on
  ? "bg-[var(--ink)] text-white border-[var(--ink)]" : "bg-white border-[var(--border)] text-[var(--ink-2)]"}`;

export default function GoingColdPanel({ onCount }) {
  const [days, setDays] = useState(14);
  const [owner, setOwner] = useState("");
  const [division, setDivision] = useState("");
  const [data, setData] = useState(null);
  const [failed, setFailed] = useState(false);
  const [busy, setBusy] = useState("");

  const load = useCallback(async () => {
    setFailed(false);
    try {
      const { data: d } = await api.get("/followups/going-cold", { params: { days }, skipCache: true });
      setData(d);
      onCount?.(d.counts.total);
    } catch {
      setFailed(true);
    }
  }, [days, onCount]);
  useEffect(() => { load(); }, [load]);

  const plan = async (r, n) => {
    const when = plusDays(n);
    setBusy(r.id);
    try {
      if (r.kind === "lead") {
        await api.put(`/leads/${r.id}`, { follow_up_date: when });
      } else {
        // A quotation's next follow-up comes from its timeline.
        await api.post(`/log/quote/${r.id}`, { text: `Follow-up planned for ${fmtDate(when)}`, next_follow_up: when,
                                                request_id: `cold-${r.id}-${when}` });
      }
      toast.success(`Follow-up booked for ${fmtDate(when)}`);
      load();
    } catch (e) {
      toast.error(formatApiError(e.response?.data?.detail) || "Couldn't book the follow-up");
    } finally {
      setBusy("");
    }
  };

  if (failed) {
    return (
      <div className="text-center py-10">
        <div className="text-sm text-[var(--danger)] mb-2">Couldn't load the deals going cold.</div>
        <button className="btn-ghost" onClick={load}>Retry</button>
      </div>
    );
  }
  if (!data) return <div className="h-24 rounded-2xl bg-black/5 animate-pulse" aria-busy="true" />;

  const rows = data.rows.filter((r) => (!owner || (r.owner || "Unassigned") === owner)
    && (!division || (r.division || "No division") === division));

  return (
    <div data-testid="going-cold">
      <div className="flex flex-wrap items-center gap-2 mb-3 text-sm">
        <Snowflake size={15} className="text-blue-600" />
        <span>Open deals with no note, stage change or call for</span>
        <select value={days} onChange={(e) => setDays(Number(e.target.value))} aria-label="Days without activity"
                className="px-2 py-1 rounded-lg border border-[var(--border)] bg-white" data-testid="cold-days">
          {DAY_CHOICES.map((d) => <option key={d} value={d}>{d}+ days</option>)}
        </select>
        <span className="text-[var(--ink-3)]">and no follow-up booked · {data.counts.total} deals · {inrFull(data.counts.value)}</span>
      </div>
      {data.counts.total > 0 && (
        <div className="space-y-2 mb-4">
          <div className="flex gap-2 overflow-x-auto pb-1" aria-label="By owner">
            <button className={chip(!owner)} onClick={() => setOwner("")}>Everyone</button>
            {data.by_owner.map((o) => (
              <button key={o.name} className={chip(owner === o.name)} onClick={() => setOwner(owner === o.name ? "" : o.name)}>
                {o.name} ({o.count})
              </button>
            ))}
          </div>
          <div className="flex gap-2 overflow-x-auto pb-1" aria-label="By division">
            <button className={chip(!division)} onClick={() => setDivision("")}>All divisions</button>
            {data.by_division.map((d) => (
              <button key={d.name} className={chip(division === d.name)} onClick={() => setDivision(division === d.name ? "" : d.name)}>
                {d.name} ({d.count} · {inrFull(d.value)})
              </button>
            ))}
          </div>
        </div>
      )}
      {rows.length === 0 ? (
        <EmptyState icon={CheckCircle2} title="Nothing going cold" hint={`Every open deal has been touched in the last ${days} days or has a follow-up booked.`} />
      ) : (
        <div className="space-y-2">
          {rows.map((r) => (
            <div key={`${r.kind}-${r.id}`} className="bg-white border border-[var(--border)] rounded-2xl p-3" data-testid={`cold-${r.id}`}>
              <div className="flex items-start justify-between gap-2">
                <div className="min-w-0">
                  <Link to={r.kind === "lead" ? `/leads?open=${r.id}` : `/quotes/ws/${r.id}`}
                        className="font-semibold text-[var(--ink)] hover:underline">{r.name}</Link>
                  <span className="ml-2 text-[10px] px-1.5 py-0.5 rounded bg-[var(--surface-2)] text-[var(--ink-3)] align-middle">
                    {r.kind === "lead" ? "Lead" : `Quotation ${r.ref}`}
                  </span>
                  {r.expired && <span className="ml-1 text-[10px] px-1.5 py-0.5 rounded bg-amber-50 text-amber-700 align-middle">offer expired</span>}
                  <div className="text-xs text-[var(--ink-3)]">
                    {[r.stage, r.division, r.owner || "Unassigned", r.value ? inrFull(r.value) : ""].filter(Boolean).join(" · ")}
                  </div>
                  <div className="text-xs mt-1">
                    <b className="text-blue-700">{r.idle_days} days quiet</b>
                    <span className="text-[var(--ink-3)]"> · last: {r.last_what.toLowerCase()} {fmtDate(r.last_activity)}</span>
                    {r.follow_up_overdue && <span className="text-[var(--danger)]"> · follow-up was due {fmtDate(r.follow_up)}</span>}
                  </div>
                </div>
                <div className="flex gap-1.5 shrink-0">
                  {r.phone && <a href={`tel:${r.phone}`} className="p-2.5 rounded-lg border border-[var(--border)]" aria-label={`Call ${r.name}`}><Phone size={15} /></a>}
                  {r.phone && <a href={waLink(r.phone)} target="_blank" rel="noreferrer" className="p-2.5 rounded-lg border border-emerald-200 text-emerald-700" aria-label={`WhatsApp ${r.name}`}><MessageCircle size={15} /></a>}
                </div>
              </div>
              <div className="flex flex-wrap items-center gap-1.5 mt-2">
                <span className="text-xs text-[var(--ink-3)] mr-1">Book a follow-up:</span>
                {[["Tomorrow", 1], ["+3 days", 3], ["+1 week", 7]].map(([label, n]) => (
                  <button key={label} disabled={busy === r.id} onClick={() => plan(r, n)} data-testid={`cold-plan-${r.id}-${n}`}
                          className="px-2.5 py-1.5 rounded-lg border border-[var(--border)] text-xs font-medium hover:bg-[var(--surface-2)] disabled:opacity-50">
                    {label}
                  </button>
                ))}
              </div>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}
