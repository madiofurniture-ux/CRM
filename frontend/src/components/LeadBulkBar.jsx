import { useEffect, useMemo, useState } from "react";
import { toast } from "sonner";
import api from "@/lib/api";
import BulkActionBar from "@/components/BulkActionBar";
import PicklistSelect from "@/components/PicklistSelect";
import { resultLine, runBulk } from "@/lib/bulk";
import { leadsQuery } from "@/lib/leadsPaging";
import useBulkStaff from "@/hooks/useBulkStaff";

const box = "min-h-[36px] px-2 rounded border border-[var(--color-border)] bg-[var(--color-surface)]";
const CLEAR_DATE = "__clear__";                   // the follow-up action's "no date" choice

/**
 * Bulk actions on the Leads list (docs/BULK_ACTIONS.md): change owner, change stage, set follow-up date, set team for
 * the ticked leads, through POST /leads/bulk. `query` is the list's own filters, for "Select all N that match"
 * (left out on a page that already shows every match, like Follow-ups). `only` limits the actions a page offers.
 */
export default function LeadBulkBar({
  selected, setSelected, pageIds, total, query, staffOptions: given, stages = [], stageOf = () => null, onDone, only,
  testId = "lead-bulk",
}) {
  const [teams, setTeams] = useState(null);
  const [selecting, setSelecting] = useState(false);
  const [allMatching, setAllMatching] = useState(null);       // {capped} once "select all that match" was used
  const count = selected.size;
  const staffOptions = useBulkStaff(given, count > 0);

  useEffect(() => { if (!count) setAllMatching(null); }, [count]);
  useEffect(() => {
    if (!count || teams || (only && !only.includes("team"))) return;
    api.get("/teams").then(({ data }) => setTeams((data || []).filter((t) => t.active !== false))).catch(() => setTeams([]));
  }, [count, teams, only]);

  const staffName = (id) => staffOptions.find((s) => s.id === id)?.label || "";
  const teamName = (id) => (teams || []).find((t) => t.id === id)?.name || "";
  const lostStage = (s) => { const st = stageOf(s); return !!st && st.terminal && !st.won; };
  const leads = (c) => `${c.toLocaleString("en-IN")} lead${c === 1 ? "" : "s"}`;

  const actions = useMemo(() => [
    {
      key: "owner", label: "Change owner",
      Input: ({ value, onChange }) => (
        <select value={value || ""} onChange={(e) => onChange(e.target.value)} className={box} aria-label="New owner"
                data-testid="lead-bulk-owner">
          <option value="">Choose a person…</option>
          {staffOptions.map((s) => <option key={s.id} value={s.id}>{s.label}</option>)}
        </select>
      ),
      ready: (v) => !!v,
      describe: (v, c) => `Give ${leads(c)} to ${staffName(v)}? Their open tasks on these leads move too.`,
    },
    {
      key: "stage", label: "Change stage",
      Input: ({ value, onChange }) => {
        const v = value || {};
        return (
          <>
            <select value={v.stage || ""} onChange={(e) => onChange({ stage: e.target.value })} className={box}
                    aria-label="New stage" data-testid="lead-bulk-stage">
              <option value="">Choose a stage…</option>
              {stages.map((s) => <option key={s} value={s}>{s}</option>)}
            </select>
            {v.stage && lostStage(v.stage) && (
              <PicklistSelect list="lost_reasons" value={v.lost_reason || ""} required placeholder="Why lost?"
                              onChange={(r) => onChange({ ...v, lost_reason: r })} className={box}
                              testId="lead-bulk-lost-reason" ariaLabel="Lost reason" />
            )}
          </>
        );
      },
      ready: (v) => !!v?.stage && (!lostStage(v.stage) || !!v.lost_reason),
      describe: (v, c) => `Move ${leads(c)} to ${v?.stage}${v?.lost_reason ? ` (${v.lost_reason})` : ""}?`
        + " Leads the stage rules don't allow are skipped and listed.",
    },
    {
      key: "follow_up", label: "Set follow-up date",
      Input: ({ value, onChange }) => (
        <>
          <input type="date" value={value === CLEAR_DATE ? "" : (value || "")} disabled={value === CLEAR_DATE}
                 onChange={(e) => onChange(e.target.value)} className={box}
                 aria-label="Follow-up date" data-testid="lead-bulk-date" />
          <label className="inline-flex items-center gap-1 text-sm">
            <input type="checkbox" checked={value === CLEAR_DATE} onChange={(e) => onChange(e.target.checked ? CLEAR_DATE : "")}
                   data-testid="lead-bulk-date-clear" />
            No follow-up date
          </label>
        </>
      ),
      ready: (v) => !!v,
      describe: (v, c) => (v === CLEAR_DATE
        ? `Clear the follow-up date of ${leads(c)}? Their follow-up reminders are removed.`
        : `Set the follow-up date of ${leads(c)} to ${v}?`),
    },
    {
      key: "team", label: "Set team",
      Input: ({ value, onChange }) => (
        <select value={value || ""} onChange={(e) => onChange(e.target.value)} className={box} aria-label="Team"
                data-testid="lead-bulk-team">
          <option value="">Choose a team…</option>
          {(teams || []).map((t) => <option key={t.id} value={t.id}>{t.name}</option>)}
        </select>
      ),
      ready: (v) => !!v,
      describe: (v, c) => `Put ${leads(c)} in the team ${teamName(v)}?`,
    },
  ].filter((a) => !only || only.includes(a.key)), [staffOptions, stages, teams, only]); // eslint-disable-line react-hooks/exhaustive-deps

  const selectAllMatching = async () => {
    setSelecting(true);
    try {
      const { data } = await api.get(`/leads?${leadsQuery({ ...query, page: 1 })}&ids_only=1`, { skipCache: true });
      setSelected(new Set(data?.ids || []));
      setAllMatching({ capped: !!data?.capped });
    } catch {
      toast.error("Couldn't select the matching leads");
    } finally { setSelecting(false); }
  };

  const run = async (action, value, onProgress) => {
    const send = action === "follow_up" && value === CLEAR_DATE ? "" : value;   // "" clears the date on the server
    const res = await runBulk((body) => api.post("/leads/bulk", body).then(({ data }) => data),
      [...selected], action, send, onProgress);
    const line = resultLine(res, "leads");
    if (res.error) toast.error(line); else if (res.skipped_count) toast.warning(line); else toast.success(line);
    const done = new Set((res.done || []).map((d) => d.id));
    setSelected((s) => new Set([...s].filter((id) => !done.has(id))));
    onDone?.();
    return res;
  };

  return (
    <BulkActionBar count={count} noun="leads" pageCount={pageIds.length} matchTotal={total}
                   allMatching={!!allMatching} capped={!!allMatching?.capped} selecting={selecting}
                   onSelectAllMatching={query ? selectAllMatching : undefined} onClear={() => setSelected(new Set())}
                   actions={actions} onRun={run} testId={testId} />
  );
}
