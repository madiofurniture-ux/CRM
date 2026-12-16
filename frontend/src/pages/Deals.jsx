import { useCallback, useEffect, useMemo, useState } from "react";
import { Link } from "react-router-dom";
import { toast } from "sonner";
import { Clock, GripVertical, LayoutGrid, List as ListIcon, Star } from "lucide-react";
import Topbar from "@/components/Topbar";
import SectionTabs from "@/components/SectionTabs";
import EmptyState from "@/components/EmptyState";
import ErrorState from "@/components/ErrorState";
import Dialog from "@/components/ui/Dialog";
import { Skeleton } from "@/components/ui/skeleton";
import ColorKey from "@/components/ColorKey";
import { useWhyLost } from "@/components/LostReasonDialog";
import useWorkflow from "@/hooks/useWorkflow";
import { useAuth } from "@/context/AuthContext";
import { useTenantConfig } from "@/context/TenantConfigContext";
import api, { formatApiError } from "@/lib/api";
import { inr, fmtDate } from "@/lib/format";
import { toneOf, toneAccentClass, toneDotClass } from "@/lib/statusColors";

/**
 * Deals board (docs/DEALS_BOARD.md): one card per deal (an opportunity: a lead and a division), not per quotation, so a
 * customer with three quotations for one sofa is one card worth its primary quotation. Dragging a card saves the
 * primary quotation at the new stage on the server, with every rule a quotation save has (the lost-reason question
 * included). Like Salesforce's Opportunities Kanban and Dynamics' opportunity board.
 */
const DEFAULT_STAGES = ["New", "Qualified", "Quoted", "Negotiation", "Won", "Lost"];
const STATUSES = ["Open", "Won", "Lost"];

export const weighted = (value, pct) => Math.round((Number(value) || 0) * (Number(pct) || 0) / 100);

/** Count, total and weighted total of the deals in one column. */
export function columnTotals(deals, probabilityOf) {
  return deals.reduce((t, d) => ({
    count: t.count + 1,
    total: t.total + (Number(d.value) || 0),
    weighted: t.weighted + weighted(d.value, probabilityOf(d)),
  }), { count: 0, total: 0, weighted: 0 });
}

/** "5d in stage" / "3d over" for a deal the server timed (stage_timing.py); "" when it wasn't timed. */
export function stageAge(d) {
  if (!Number.isFinite(d?.days_in_stage)) return null;
  const over = (Number(d.over_by) || 0) > 0;
  return {
    over,
    label: over ? `${d.over_by}d over` : `${d.days_in_stage}d in stage`,
    title: `${d.days_in_stage} day${d.days_in_stage === 1 ? "" : "s"} in ${d.stage} since ${fmtDate(d.stage_since)}; expected ${d.expected_days} day${d.expected_days === 1 ? "" : "s"}`,
  };
}

export default function Deals() {
  const qw = useWorkflow("quote", DEFAULT_STAGES);
  const STAGES = qw.labels;
  const { canDo, user } = useAuth();
  const isAdmin = user?.role === "admin";
  const [overOnly, setOverOnly] = useState(false);
  const [timingOpen, setTimingOpen] = useState(false);
  const canEdit = canDo("quotes", "edit");
  const { divisions } = useTenantConfig();
  const withWhyLost = useWhyLost();
  const [deals, setDeals] = useState([]);
  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState(null);
  const [status, setStatus] = useState("Open");
  const [division, setDivision] = useState("");
  const [owner, setOwner] = useState("");
  const [view, setView] = useState("board");
  const [dragId, setDragId] = useState(null);
  const [openId, setOpenId] = useState(null);

  const load = useCallback(async () => {
    setLoading(true);
    setLoadError(null);
    try {
      const params = new URLSearchParams();
      if (status) params.set("status", status);
      if (division) params.set("division", division);
      const { data } = await api.get(`/opportunities${params.toString() ? `?${params}` : ""}`);
      setDeals(Array.isArray(data) ? data : []);
    } catch (e) {
      setLoadError(e?.response?.status === 401 || e?.response?.status === 403 ? "unauthorized" : "error");
    } finally {
      setLoading(false);
    }
  }, [status, division]);
  useEffect(() => { load(); }, [load]);

  const probabilityOf = (d) => (Number.isFinite(d?.probability) ? d.probability : (qw.probabilityOf(d?.stage) ?? 0));
  const stageTone = (s) => toneOf(s, qw.stageOf(s));
  const owners = useMemo(() => [...new Set(deals.map((d) => d.owner).filter(Boolean))].sort(), [deals]);
  const shown = deals.filter((d) => (!owner || d.owner === owner) && (!overOnly || (Number(d.over_by) || 0) > 0));
  const overCount = deals.filter((d) => (!owner || d.owner === owner) && (Number(d.over_by) || 0) > 0).length;
  // A deal whose stage the workflow no longer lists still shows, in a column of its own at the end.
  const columns = [...STAGES, ...[...new Set(shown.map((d) => d.stage).filter((s) => s && !STAGES.includes(s)))]];
  const movable = (d) => canEdit && d.status === "Open" && !!d.primary_quote_id;

  const onDrop = async (stage) => {
    const d = deals.find((x) => x.id === dragId);
    setDragId(null);
    if (!d || !movable(d) || d.stage === stage) return;
    try {
      // Dropped on a lost stage: the server asks why first; closing the question leaves the card where it was.
      const res = await withWhyLost((extra) => api.post(`/opportunities/${d.id}/stage`, { stage, ...extra }));
      if (!res) return;
      // The deal follows its primary quotation, except when the quotation closed and another open one took over.
      const opp = res.data?.opportunity;
      if (opp && opp.status === "Open" && opp.stage && opp.stage !== stage) {
        toast.info(`${d.name || "Deal"}: its quotation moved to ${stage}, but another open quotation keeps the deal open at ${opp.stage}`);
      } else {
        toast.success(`${d.name || "Deal"} moved to ${stage}`);
      }
      load();
    } catch (e) {
      toast.error(formatApiError(e.response?.data?.detail) || "Couldn't move the deal");
    }
  };

  const filters = (
    <div className="flex flex-wrap items-center gap-2 mb-4" data-testid="deals-filters">
      <div className="inline-flex rounded-lg bg-[var(--surface-2)] p-0.5" role="group" aria-label="Status">
        {STATUSES.map((s) => (
          <button key={s} type="button" onClick={() => setStatus(s)} aria-pressed={status === s}
                  className={`px-3 py-1.5 text-sm rounded-md font-medium ${status === s ? "bg-white shadow-sm" : "text-[var(--ink-2)]"}`}
                  data-testid={`deals-status-${s}`}>{s}</button>
        ))}
      </div>
      <select value={division} onChange={(e) => setDivision(e.target.value)} aria-label="Division"
              className="px-3 py-1.5 text-sm rounded-lg border border-[var(--color-border)] bg-[var(--color-surface)]"
              data-testid="deals-division">
        <option value="">All divisions</option>
        {divisions.map((d) => <option key={d.id} value={d.slug}>{d.slug}</option>)}
      </select>
      <select value={owner} onChange={(e) => setOwner(e.target.value)} aria-label="Owner"
              className="px-3 py-1.5 text-sm rounded-lg border border-[var(--color-border)] bg-[var(--color-surface)]"
              data-testid="deals-owner">
        <option value="">Everyone</option>
        {owners.map((o) => <option key={o} value={o}>{o}</option>)}
      </select>
      {status === "Open" && (
        <button type="button" onClick={() => setOverOnly((v) => !v)} aria-pressed={overOnly}
                title="Deals that have stayed in their stage longer than expected"
                className={`inline-flex items-center gap-1.5 px-3 py-1.5 text-sm rounded-lg border ${overOnly
                  ? "bg-[var(--color-danger)] border-[var(--color-danger)] text-white"
                  : "border-[var(--color-border)] bg-[var(--color-surface)]"}`}
                data-testid="deals-over-only">
          <Clock size={14} /> Over time{overCount ? ` (${overCount})` : ""}
        </button>
      )}
      {isAdmin && (
        <button type="button" className="px-3 py-1.5 text-sm rounded-lg border border-[var(--color-border)] bg-[var(--color-surface)]"
                onClick={() => setTimingOpen(true)} data-testid="deals-stage-days">Expected days</button>
      )}
      <div className="ml-auto hidden md:inline-flex rounded-lg bg-[var(--surface-2)] p-0.5" role="group" aria-label="View">
        <button type="button" onClick={() => setView("board")} aria-pressed={view === "board"} title="Board"
                className={`p-1.5 rounded-md ${view === "board" ? "bg-white shadow-sm" : ""}`} data-testid="deals-view-board">
          <LayoutGrid size={16} />
        </button>
        <button type="button" onClick={() => setView("list")} aria-pressed={view === "list"} title="List"
                className={`p-1.5 rounded-md ${view === "list" ? "bg-white shadow-sm" : ""}`} data-testid="deals-view-list">
          <ListIcon size={16} />
        </button>
      </div>
    </div>
  );

  const card = (d) => {
    const age = stageAge(d);
    return (
    <div key={d.id}
         draggable={movable(d)}
         onDragStart={() => movable(d) && setDragId(d.id)}
         onDragEnd={() => setDragId(null)}
         onClick={() => setOpenId(d.id)}
         className={`group bg-[var(--color-surface)] border border-[var(--color-border)] ${toneAccentClass(stageTone(d.stage))} rounded-[var(--radius-lg)] p-3 cursor-pointer hover:shadow-md transition-shadow ${movable(d) ? "active:cursor-grabbing" : ""} ${dragId === d.id ? "kanban-card-dragging" : ""}`}
         data-testid={`deal-card-${d.id}`}>
      <div className="flex items-start justify-between gap-2 mb-1.5">
        <div className="font-semibold text-sm text-[var(--color-text)] leading-tight">{d.name || "Unnamed deal"}</div>
        {movable(d) && <GripVertical size={14} className="text-[var(--color-text-muted)] shrink-0" />}
      </div>
      <div className="flex items-center justify-between gap-2">
        <span className="text-[10px] uppercase tracking-wider text-[var(--color-text-muted)] font-semibold truncate">{d.division}</span>
        <div className="flex items-center gap-1.5 shrink-0">
          <span className="text-[10px] font-semibold px-1.5 py-0.5 rounded-full bg-[var(--color-surface-muted)] text-[var(--color-text-muted)]"
                title="Probability of closing" data-testid={`deal-probability-${d.id}`}>{probabilityOf(d)}%</span>
          <span className="font-mono text-xs font-semibold text-[var(--color-text)]">{inr(d.value)}</span>
        </div>
      </div>
      <div className="mt-2 pt-2 border-t border-[var(--color-border)] flex items-center justify-between gap-2 text-[10px] text-[var(--color-text-muted)]">
        <span className="truncate">{d.owner || "No owner"}{d.expected_close ? ` · closes ${fmtDate(d.expected_close)}` : ""}</span>
        {(d.quote_count || 0) > 1 && (
          <span className="shrink-0 px-1.5 py-0.5 rounded-full bg-blue-50 text-blue-700 font-semibold" data-testid={`deal-quotes-${d.id}`}>
            {d.quote_count} quotations
          </span>
        )}
        {d.status !== "Open" && <span className="shrink-0 font-semibold">{d.status}</span>}
      </div>
      {age && (
        <div className={`mt-1.5 inline-flex items-center gap-1 text-[10px] font-semibold px-1.5 py-0.5 rounded-full ${age.over
          ? "bg-red-50 text-red-700" : "bg-[var(--color-surface-muted)] text-[var(--color-text-muted)]"}`}
             title={age.title} data-testid={`deal-age-${d.id}`}>
          <Clock size={10} aria-hidden="true" /> {age.label}
        </div>
      )}
    </div>
    );
  };

  const list = (
    <div className="overflow-x-auto rounded-[var(--radius-lg)] border border-[var(--color-border)]">
      <table className="w-full text-sm" data-testid="deals-list">
        <thead className="bg-[var(--color-surface-muted)] text-left text-xs text-[var(--color-text-muted)]">
          <tr>
            <th className="px-3 py-2">Deal</th><th className="px-3 py-2">Division</th><th className="px-3 py-2">Stage</th>
            <th className="px-3 py-2 text-right">Value</th><th className="px-3 py-2 text-right">Probability</th>
            <th className="px-3 py-2">Owner</th><th className="px-3 py-2">In stage</th><th className="px-3 py-2">Expected close</th><th className="px-3 py-2 text-right">Quotations</th>
          </tr>
        </thead>
        <tbody>
          {shown.map((d) => (
            <tr key={d.id} onClick={() => setOpenId(d.id)} className="border-t border-[var(--color-border)] cursor-pointer hover:bg-[var(--color-surface-muted)]"
                data-testid={`deal-row-${d.id}`}>
              <td className="px-3 py-2 font-medium">{d.name || "Unnamed deal"}</td>
              <td className="px-3 py-2">{d.division}</td>
              <td className="px-3 py-2">{d.status === "Open" ? d.stage : `${d.status} (${d.stage})`}</td>
              <td className="px-3 py-2 text-right font-mono">{inr(d.value)}</td>
              <td className="px-3 py-2 text-right">{probabilityOf(d)}%</td>
              <td className="px-3 py-2">{d.owner}</td>
              <td className={`px-3 py-2 ${(Number(d.over_by) || 0) > 0 ? "text-red-700 font-semibold" : ""}`} title={stageAge(d)?.title}>
                {Number.isFinite(d.days_in_stage) ? `${d.days_in_stage}d${d.over_by ? ` (${d.over_by}d over)` : ""}` : ""}
              </td>
              <td className="px-3 py-2">{d.expected_close ? fmtDate(d.expected_close) : ""}</td>
              <td className="px-3 py-2 text-right">{d.quote_count || 0}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );

  const board = (
    <div className="flex gap-4 overflow-x-auto pb-4" data-testid="deals-board">
      {columns.map((s) => {
        const items = shown.filter((d) => d.stage === s);
        const t = columnTotals(items, probabilityOf);
        const late = items.filter((d) => (Number(d.over_by) || 0) > 0).length;
        return (
          <div key={s} onDragOver={(e) => e.preventDefault()} onDrop={() => onDrop(s)}
               className={`w-[290px] shrink-0 bg-[var(--color-surface-muted)] rounded-2xl p-3 min-h-[400px] ${toneAccentClass(stageTone(s))}`}
               data-testid={`deals-col-${s}`}>
            <div className="px-1 mb-3">
              <div className="flex items-center justify-between">
                <div className="flex items-center gap-2">
                  <span className={toneDotClass(stageTone(s))} aria-hidden="true" />
                  <span className="font-heading font-semibold text-sm">{s}</span>
                  <span className="text-xs text-[var(--color-text-muted)] font-mono" data-testid={`deals-count-${s}`}>{t.count}</span>
                </div>
                <span className="text-[11px] font-mono font-semibold" data-testid={`deals-total-${s}`}>{inr(t.total)}</span>
              </div>
              <div className="flex items-center justify-between text-[10px] text-[var(--color-text-muted)]">
                <span className={late ? "text-red-700 font-semibold" : ""} data-testid={`deals-late-${s}`}>
                  {late ? `${late} over time` : ""}
                </span>
                <span title="Each deal's value times its probability" data-testid={`deals-weighted-${s}`}>
                  weighted {inr(t.weighted)}
                </span>
              </div>
            </div>
            <div className="space-y-2">
              {items.map(card)}
              {items.length === 0 && (
                <div className="text-center text-[11px] text-[var(--color-text-muted)] py-6 border border-dashed border-[var(--color-border)] rounded-lg">
                  {canEdit && status === "Open" ? "Drop deals here" : "No deals"}
                </div>
              )}
            </div>
          </div>
        );
      })}
    </div>
  );

  return (
    <>
      <Topbar title="Deals" subtitle="One card per deal, worth its primary quotation" actions={<ColorKey />} />
      <SectionTabs group="quotes" />
      <div className="p-6" data-testid="deals-page">
        {filters}
        {loadError ? (
          <ErrorState
            title={loadError === "unauthorized" ? "You don't have access to Deals" : "Couldn't load the deals"}
            hint={loadError === "unauthorized" ? undefined : "The deal list didn't load. Check your connection and try again."}
            onRetry={loadError === "unauthorized" ? undefined : load}
          />
        ) : loading ? (
          <div className="flex gap-4 overflow-x-auto pb-4">
            {STAGES.map((s) => (
              <div key={s} className="w-[290px] shrink-0 bg-[var(--color-surface-muted)] rounded-2xl p-3 min-h-[300px]">
                <Skeleton className="h-4 w-20 mb-3" /><Skeleton className="h-20 w-full mb-2" /><Skeleton className="h-20 w-full" />
              </div>
            ))}
          </div>
        ) : shown.length === 0 ? (
          <EmptyState title={status === "Open" ? "No open deals" : `No ${status.toLowerCase()} deals`}
                      hint="A lead becomes a deal once it has a quotation. Leads without a quotation stay on the Leads board." />
        ) : (
          <>
            <div className="hidden md:block">{view === "board" ? board : list}</div>
            <div className="md:hidden space-y-2">{shown.map(card)}</div>
          </>
        )}
      </div>
      {openId && <DealDialog id={openId} canEdit={canEdit} onClose={() => setOpenId(null)} onChanged={load} />}
      {timingOpen && <StageDaysDialog onClose={() => setTimingOpen(false)} onSaved={() => { setTimingOpen(false); load(); }} />}
    </>
  );
}

function DealDialog({ id, canEdit, onClose, onChanged }) {
  const [deal, setDeal] = useState(null);
  const [error, setError] = useState(false);
  const [busy, setBusy] = useState("");

  const load = useCallback(async () => {
    try {
      const { data } = await api.get(`/opportunities/${id}`);
      setDeal(data);
      setError(false);
    } catch {
      setError(true);
    }
  }, [id]);
  useEffect(() => { load(); }, [load]);

  const makePrimary = async (q) => {
    setBusy(q.id);
    try {
      await api.post(`/opportunities/${id}/primary`, { quote_id: q.id });
      toast.success(`${q.quote_no || "Quotation"} is now the one this deal counts`);
      await load();
      onChanged();
    } catch (e) {
      toast.error(formatApiError(e.response?.data?.detail) || "Couldn't change the primary quotation");
    } finally {
      setBusy("");
    }
  };

  return (
    <Dialog title={deal?.name || "Deal"} onClose={onClose} size="md" drawer>
      {error ? (
        <p className="text-sm text-[var(--color-text-muted)]">This deal couldn't be loaded.</p>
      ) : !deal ? (
        <Skeleton className="h-24 w-full" />
      ) : (
        <div className="space-y-4" data-testid="deal-dialog">
          <dl className="grid grid-cols-2 gap-3 text-sm">
            <div><dt className="text-xs text-[var(--color-text-muted)]">Stage</dt><dd>{deal.stage} ({deal.status})</dd></div>
            <div><dt className="text-xs text-[var(--color-text-muted)]">Value</dt><dd className="font-mono">{inr(deal.value)}</dd></div>
            <div><dt className="text-xs text-[var(--color-text-muted)]">Division</dt><dd>{deal.division}</dd></div>
            <div><dt className="text-xs text-[var(--color-text-muted)]">Owner</dt><dd>{deal.owner}</dd></div>
            {deal.expected_close && <div><dt className="text-xs text-[var(--color-text-muted)]">Expected close</dt><dd>{fmtDate(deal.expected_close)}</dd></div>}
            {deal.lost_reason && <div><dt className="text-xs text-[var(--color-text-muted)]">Lost because</dt><dd>{deal.lost_reason}</dd></div>}
          </dl>
          <div>
            <h4 className="text-sm font-semibold mb-2">Quotations</h4>
            <ul className="space-y-2">
              {(deal.quotes || []).map((q) => {
                const primary = q.id === deal.primary_quote_id;
                return (
                  <li key={q.id} className="flex items-center justify-between gap-2 border border-[var(--color-border)] rounded-lg p-2 text-sm"
                      data-testid={`deal-quote-${q.id}`}>
                    <div className="min-w-0">
                      <Link to={`/quotes/${q.id}`} className="font-mono font-semibold hover:underline">{q.quote_no || "Quotation"}</Link>
                      <span className="text-xs text-[var(--color-text-muted)]"> · {q.stage} · {fmtDate(q.date)}</span>
                    </div>
                    <div className="flex items-center gap-2 shrink-0">
                      <span className="font-mono text-xs">{inr(q.value)}</span>
                      {primary ? (
                        <span className="inline-flex items-center gap-1 text-xs font-semibold text-[var(--color-success)]"><Star size={12} /> Primary</span>
                      ) : canEdit && deal.status === "Open" && (q.open ?? !["Won", "Lost", "Expired"].includes(q.status)) ? (
                        <button type="button" className="btn-ghost text-xs px-2 py-1" disabled={busy === q.id}
                                onClick={() => makePrimary(q)} data-testid={`deal-make-primary-${q.id}`}>
                          {busy === q.id ? "Saving…" : "Make primary"}
                        </button>
                      ) : null}
                    </div>
                  </li>
                );
              })}
            </ul>
          </div>
        </div>
      )}
    </Dialog>
  );
}

/** Admin: how many days a deal is expected to stay in each open stage (docs/DEALS_BOARD.md "Time in stage"). */
function StageDaysDialog({ onClose, onSaved }) {
  const [rows, setRows] = useState(null);
  const [saving, setSaving] = useState(false);
  useEffect(() => {
    api.get("/deals/stage-days", { skipCache: true })
      .then(({ data }) => setRows((data.stages || []).map((r) => ({ ...r, days: String(r.days) }))))
      .catch(() => setRows([]));
  }, []);
  const save = async () => {
    setSaving(true);
    try {
      const targets = Object.fromEntries((rows || []).filter((r) => Number(r.days) >= 1).map((r) => [r.stage, Number(r.days)]));
      await api.put("/deals/stage-days", { targets });
      toast.success("Expected days saved");
      onSaved();
    } catch (e) {
      toast.error(formatApiError(e?.response?.data?.detail) || "Couldn't save");
    } finally {
      setSaving(false);
    }
  };
  const footer = (
    <>
      <button type="button" className="lx-btn" onClick={onClose}>Cancel</button>
      <button type="button" className="lx-btn lx-btn-brand" onClick={save} disabled={saving || !rows} data-testid="stage-days-save">
        {saving ? "Saving…" : "Save"}
      </button>
    </>
  );
  return (
    <Dialog title="Expected days in each stage" onClose={onClose} footer={footer} size="sm">
      {!rows ? <Skeleton className="h-24 w-full" /> : (
        <div className="space-y-2" data-testid="stage-days-dialog">
          <p className="text-xs text-[var(--color-text-muted)]">A deal that stays in a stage longer than this is marked "over time" on the board.</p>
          {rows.map((r, i) => (
            <label key={r.stage} className="flex items-center justify-between gap-3 text-sm">
              <span>{r.stage}</span>
              <span className="flex items-center gap-1.5">
                <input type="number" min="1" max="365" value={r.days} aria-label={`Days in ${r.stage}`}
                       onChange={(e) => setRows(rows.map((x, j) => (j === i ? { ...x, days: e.target.value } : x)))}
                       className="w-20 px-2 py-1 rounded-lg border border-[var(--color-border)] bg-[var(--color-surface)] text-right"
                       data-testid={`stage-days-${r.stage}`} />
                <span className="text-xs text-[var(--color-text-muted)]">days</span>
              </span>
            </label>
          ))}
        </div>
      )}
    </Dialog>
  );
}
