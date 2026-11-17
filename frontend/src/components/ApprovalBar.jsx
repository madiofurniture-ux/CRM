import { useCallback, useEffect, useState } from "react";
import api, { formatApiError } from "@/lib/api";
import { fmtDate } from "@/lib/format";
import { toast } from "sonner";
import { ShieldCheck, Check, X, Undo2, Send, Loader2, AlertTriangle } from "lucide-react";

/**
 * Approval processes on a record: the bar a record's page shows (status of its latest request, Approve / Reject for
 * the person whose turn it is, Recall for the sender, "Send for approval" when an active process fits), plus the
 * pieces the Approvals inbox reuses. See backend/approvals.py and docs/APPROVALS.md.
 */
const TONE = {
  pending: "bg-amber-50 text-amber-800 border-amber-200",
  approved: "bg-emerald-50 text-emerald-800 border-emerald-200",
  rejected: "bg-red-50 text-red-800 border-red-200",
  recalled: "bg-slate-100 text-slate-700 border-slate-200",
};
const WORD = { submitted: "Sent for approval", approved: "Approved", rejected: "Rejected", recalled: "Recalled" };

export function StatusChip({ req }) {
  return (
    <span className={`inline-flex items-center px-2 py-0.5 text-xs font-medium rounded-full border ${TONE[req.status] || TONE.recalled}`}
      data-testid={`approval-status-${req.status}`}>
      {req.status === "pending" ? req.progress : req.progress || req.status}
    </span>
  );
}

export function ApprovalTimeline({ req }) {
  return (
    <ol className="space-y-1.5 text-xs" data-testid="approval-timeline">
      {(req.history || []).map((h, i) => (
        <li key={i} className="flex gap-2">
          <span className="text-[var(--ink-3)] w-28 shrink-0">{fmtDate(String(h.at || "").slice(0, 10))}</span>
          <span>
            <strong>{h.by}</strong> {String(WORD[h.action] || h.action).toLowerCase()}
            {h.step_name ? ` (${h.step_name})` : ""}
            {h.as_admin ? " as administrator" : ""}{h.self_approved ? " (their own request)" : ""}
            {h.comment ? <span className="text-[var(--ink-2)]"> — “{h.comment}”</span> : null}
          </span>
        </li>
      ))}
      {(req.notes || []).map((n, i) => <li key={`n${i}`} className="text-[var(--ink-3)] italic">{n}</li>)}
    </ol>
  );
}

/** Approve / Reject (a reason is needed to reject) and Recall for one request. `onDone(req)` gets the updated request. */
export function DecideBox({ req, onDone, compact }) {
  const [comment, setComment] = useState("");
  const [busy, setBusy] = useState(false);
  const act = async (path, body, okMsg) => {
    if (busy) return;
    setBusy(true);
    try {
      const { data } = await api.post(`/approvals/${req.id}/${path}`, body);
      toast.success(okMsg);
      setComment("");
      onDone?.(data);
    } catch (e) {
      toast.error(formatApiError(e.response?.data?.detail) || "Couldn't save that");
      if (e.response?.status === 409) onDone?.(null);
    } finally {
      setBusy(false);
    }
  };
  if (!req.can_decide && !req.can_recall) return null;
  return (
    <div className="space-y-2" data-testid="approval-decide">
      <textarea value={comment} onChange={(e) => setComment(e.target.value)} rows={compact ? 1 : 2}
        placeholder={req.can_decide ? "Comment (needed to reject)" : "Why are you taking it back? (optional)"}
        aria-label="Comment" className="w-full px-2.5 py-1.5 text-sm border border-[var(--border)] rounded-lg"
        data-testid="approval-comment" />
      <div className="flex flex-wrap gap-2">
        {req.can_decide && (
          <>
            <button disabled={busy} onClick={() => act("decide", { decision: "approve", comment }, "Approved")}
              className="btn-primary text-sm inline-flex items-center gap-1.5" data-testid="approval-approve">
              {busy ? <Loader2 size={14} className="animate-spin" /> : <Check size={14} />} Approve
            </button>
            <button disabled={busy}
              onClick={() => {
                if (!comment.trim()) { toast.error("Say why you are rejecting it"); return; }
                act("decide", { decision: "reject", comment }, "Rejected");
              }}
              className="btn-ghost text-sm inline-flex items-center gap-1.5 text-red-700" data-testid="approval-reject">
              <X size={14} /> Reject
            </button>
          </>
        )}
        {req.can_recall && (
          <button disabled={busy} onClick={() => act("recall", { comment }, "Taken back")}
            className="btn-ghost text-sm inline-flex items-center gap-1.5" data-testid="approval-recall">
            <Undo2 size={14} /> Take it back
          </button>
        )}
      </div>
    </div>
  );
}

export default function ApprovalBar({ entity, recordId, onChange }) {
  const [info, setInfo] = useState(null);
  const [choosing, setChoosing] = useState(false);
  const [processId, setProcessId] = useState("");
  const [comment, setComment] = useState("");
  const [busy, setBusy] = useState(false);

  const load = useCallback(async () => {
    if (!recordId) { setInfo(null); return; }
    try {
      const { data } = await api.get(`/approvals/record/${entity}/${recordId}`, { skipCache: true });
      setInfo(data);
    } catch {
      setInfo(null);                    // no access to the record's module, or nothing to show: stay out of the way
    }
  }, [entity, recordId]);
  useEffect(() => { load(); }, [load]);

  if (!info) return null;
  const latest = info.requests[0];
  const usable = info.processes.filter((p) => p.can_submit);
  if (!latest && !info.processes.length) return null;

  const send = async () => {
    const pid = processId || usable[0]?.id;
    if (!pid || busy) return;
    setBusy(true);
    try {
      await api.post("/approvals/submit", { entity, record_id: recordId, process_id: pid, comment });
      toast.success("Sent for approval");
      setChoosing(false);
      setComment("");
      await load();
      onChange?.();
    } catch (e) {
      toast.error(formatApiError(e.response?.data?.detail) || "Couldn't send it");
    } finally {
      setBusy(false);
    }
  };
  const refresh = async () => { await load(); onChange?.(); };

  return (
    <div className="border border-[var(--border)] rounded-xl p-3 bg-[var(--surface)] space-y-2.5" data-testid="approval-bar">
      <div className="flex flex-wrap items-center gap-2">
        <ShieldCheck size={16} className="text-[var(--ink-3)]" />
        <span className="text-sm font-semibold">Approval</span>
        {latest && <StatusChip req={latest} />}
        {latest && <span className="text-xs text-[var(--ink-3)]">{latest.process_name}</span>}
        {!info.pending && usable.length > 0 && !choosing && (
          <button onClick={() => { setChoosing(true); setProcessId(usable[0].id); }}
            className="btn-ghost text-sm ml-auto inline-flex items-center gap-1.5" data-testid="approval-send">
            <Send size={14} /> Send for approval
          </button>
        )}
      </div>
      {latest?.status === "pending" && (
        <div className="text-xs text-[var(--ink-2)]">
          Waiting for {(latest.eligible || []).map((e) => e.name).join(", ") || "an administrator"}.
        </div>
      )}
      {choosing && (
        <div className="space-y-2" data-testid="approval-send-form">
          {usable.length > 1 && (
            <select value={processId} onChange={(e) => setProcessId(e.target.value)} aria-label="Approval process"
              className="px-2 py-1.5 text-sm border border-[var(--border)] rounded-lg bg-white" data-testid="approval-process-select">
              {usable.map((p) => <option key={p.id} value={p.id}>{p.name} — {p.steps.join(" → ")}</option>)}
            </select>
          )}
          {usable.length === 1 && (
            <div className="text-xs text-[var(--ink-2)]">{usable[0].name}: {usable[0].steps.join(" → ")}</div>
          )}
          <textarea value={comment} onChange={(e) => setComment(e.target.value)} rows={2} aria-label="Note for the approvers"
            placeholder="A note for the approvers (optional)" className="w-full px-2.5 py-1.5 text-sm border border-[var(--border)] rounded-lg"
            data-testid="approval-send-comment" />
          <div className="flex gap-2">
            <button disabled={busy} onClick={send} className="btn-primary text-sm inline-flex items-center gap-1.5" data-testid="approval-send-confirm">
              {busy ? <Loader2 size={14} className="animate-spin" /> : <Send size={14} />} Send
            </button>
            <button onClick={() => setChoosing(false)} className="btn-ghost text-sm">Cancel</button>
          </div>
        </div>
      )}
      {!info.pending && !usable.length && info.processes.length > 0 && !latest && (
        <div className="text-xs text-[var(--ink-3)] flex items-center gap-1.5">
          <AlertTriangle size={12} /> {info.processes[0].why || "No approval process fits this record."}
        </div>
      )}
      {latest?.can_decide || latest?.can_recall ? <DecideBox req={latest} onDone={refresh} compact /> : null}
      {latest && <ApprovalTimeline req={latest} />}
    </div>
  );
}
