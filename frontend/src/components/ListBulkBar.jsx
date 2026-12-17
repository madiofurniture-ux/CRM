import { useMemo } from "react";
import { toast } from "sonner";
import api from "@/lib/api";
import BulkActionBar from "@/components/BulkActionBar";
import PicklistSelect from "@/components/PicklistSelect";
import useBulkStaff from "@/hooks/useBulkStaff";
import { resultLine, runBulk } from "@/lib/bulk";

const box = "min-h-[36px] px-2 rounded border border-[var(--color-border)] bg-[var(--color-surface)]";

/**
 * Bulk actions on Walk-ins and Quotations (docs/BULK_ACTIONS.md): change the owner or the stage of the ticked rows
 * through `endpoint` (POST /visitors/bulk, /quotes/bulk). These lists load whole, so the page's own tick box already
 * selects every row that matches. `stages` are the stage labels the bar offers (Quotations leaves Won out: Convert
 * to Sale makes the sale), `stageOf` the workflow stage for a label. `asksWhyLost`: the record keeps a lost reason
 * (quotations do, walk-ins don't), so a move to a lost stage asks for one.
 */
export default function ListBulkBar({
  selected, setSelected, pageIds, endpoint, noun, one, testId, ownerLabel = "Change owner",
  staffOptions, stages, stageOf, onDone, asksWhyLost = true,
}) {
  const count = selected.size;
  const staff = useBulkStaff(staffOptions, count > 0);
  const staffName = (id) => staff.find((s) => s.id === id)?.label || "";
  const lostStage = (s) => { const st = stageOf(s); return asksWhyLost && !!st && st.terminal && !st.won; };
  const many = (c) => `${c.toLocaleString("en-IN")} ${c === 1 ? one : noun}`;

  const actions = useMemo(() => [
    {
      key: "owner", label: ownerLabel,
      Input: ({ value, onChange }) => (
        <select value={value || ""} onChange={(e) => onChange(e.target.value)} className={box} aria-label="New owner"
                data-testid={`${testId}-owner`}>
          <option value="">Choose a person…</option>
          {staff.map((s) => <option key={s.id} value={s.id}>{s.label}</option>)}
        </select>
      ),
      ready: (v) => !!v,
      describe: (v, c) => `Give ${many(c)} to ${staffName(v)}?`,
    },
    {
      key: "stage", label: "Change stage",
      Input: ({ value, onChange }) => {
        const v = value || {};
        return (
          <>
            <select value={v.stage || ""} onChange={(e) => onChange({ stage: e.target.value })} className={box}
                    aria-label="New stage" data-testid={`${testId}-stage`}>
              <option value="">Choose a stage…</option>
              {stages.map((s) => <option key={s} value={s}>{s}</option>)}
            </select>
            {v.stage && lostStage(v.stage) && (
              <PicklistSelect list="lost_reasons" value={v.lost_reason || ""} required placeholder="Why lost?"
                              onChange={(r) => onChange({ ...v, lost_reason: r })} className={box}
                              testId={`${testId}-lost-reason`} ariaLabel="Lost reason" />
            )}
          </>
        );
      },
      ready: (v) => !!v?.stage && (!lostStage(v.stage) || !!v.lost_reason),
      describe: (v, c) => `Move ${many(c)} to ${v?.stage}${v?.lost_reason ? ` (${v.lost_reason})` : ""}?`
        + ` Ones the stage rules don't allow are skipped and listed.`,
    },
  ], [staff, stages, ownerLabel, asksWhyLost]); // eslint-disable-line react-hooks/exhaustive-deps

  const run = async (action, value, onProgress) => {
    const res = await runBulk((body) => api.post(endpoint, body).then(({ data }) => data),
      [...selected], action, value, onProgress);
    const line = resultLine(res, noun);
    if (res.error) toast.error(line); else if (res.skipped_count) toast.warning(line); else toast.success(line);
    const done = new Set((res.done || []).map((d) => d.id));
    setSelected((s) => new Set([...s].filter((id) => !done.has(id))));
    onDone?.();
    return res;
  };

  return (
    <BulkActionBar count={count} noun={noun} pageCount={pageIds.length} matchTotal={pageIds.length}
                   onClear={() => setSelected(new Set())} actions={actions} onRun={run} testId={testId} />
  );
}
