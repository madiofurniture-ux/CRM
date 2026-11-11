import { useCallback, useEffect, useState } from "react";
import { Link } from "react-router-dom";
import Topbar from "@/components/Topbar";
import EmptyState from "@/components/EmptyState";
import { StatusChip, ApprovalTimeline, DecideBox } from "@/components/ApprovalBar";
import api, { formatApiError } from "@/lib/api";
import { fmtDate } from "@/lib/format";
import { toast } from "sonner";
import { CheckCircle2, AlertTriangle, ChevronDown, ChevronUp } from "lucide-react";

/**
 * Approvals inbox: the requests waiting for me, the ones I sent, and the history. A request moves one step at a
 * time through its process; the person whose turn it is approves or rejects (a reason is needed to reject) and the
 * process's own actions run when it ends. Everyone with a login sees their own; an administrator can see all.
 * See backend/approvals.py and docs/APPROVALS.md.
 */
const TABS = [["waiting", "Waiting for me"], ["submitted", "I sent"], ["all", "All"]];
const KIND = {
  visitor: "Visitor", lead: "Lead", customer: "Customer", quote: "Quotation", sale: "Sales Order", project: "Project",
  vendor_order: "Vendor Order", purchase_order: "Purchase Order", invoice: "Invoice", product: "Product", task: "Task",
};
const PATH = {
  visitor: "/visitors", lead: "/leads", customer: "/customers", quote: "/quotes", sale: "/sales", project: "/projects",
  vendor_order: "/manufacturer-orders", purchase_order: "/purchase-orders", invoice: "/invoices", product: "/inventory",
  task: "/tasks",
};
const link = (r) => (["customer", "project"].includes(r.entity) ? `${PATH[r.entity]}/${r.record_id}` : PATH[r.entity] || "/");

function Row({ req, onChanged }) {
  const [open, setOpen] = useState(req.can_decide);
  return (
    <div className="bg-[var(--surface)] border border-[var(--border)] rounded-xl p-3 space-y-2" data-testid={`approval-row-${req.id}`}>
      <div className="flex flex-wrap items-center gap-2">
        <div className="min-w-0">
          <div className="text-sm font-semibold truncate">
            <span className="text-[var(--ink-3)] font-normal">{KIND[req.entity] || req.entity} · </span>
            <Link to={link(req)} className="hover:underline">{req.record_title || "Open the record"}</Link>
          </div>
          <div className="text-xs text-[var(--ink-3)]">
            {req.process_name} · sent by {req.submitted_by} on {fmtDate(String(req.submitted_at || "").slice(0, 10))}
            {req.status === "pending" && req.eligible?.length ? ` · waiting for ${req.eligible.map((e) => e.name).join(", ")}` : ""}
          </div>
        </div>
        <span className="ml-auto"><StatusChip req={req} /></span>
        <button onClick={() => setOpen((v) => !v)} className="p-1 text-[var(--ink-3)]" aria-label={open ? "Hide details" : "Show details"}>
          {open ? <ChevronUp size={16} /> : <ChevronDown size={16} />}
        </button>
      </div>
      {req.status === "pending" && (req.edited_since || req.record_missing) && (
        <div className="text-xs text-amber-800 bg-amber-50 border border-amber-200 rounded-lg px-2 py-1 flex items-center gap-1.5" data-testid="approval-edited">
          <AlertTriangle size={12} />
          {req.record_missing ? "The record can't be found any more." : "The record was edited after it was sent. Have a look before you decide."}
        </div>
      )}
      {req.comment && <div className="text-xs text-[var(--ink-2)]">“{req.comment}”</div>}
      {open && (
        <div className="space-y-3 pt-1">
          <ApprovalTimeline req={req} />
          {req.status !== "pending" && (req.action_log || []).length > 0 && (
            <ul className="text-xs text-[var(--ink-3)] space-y-0.5" data-testid="approval-action-log">
              {req.action_log.map((a, i) => (
                <li key={i} className={a.ok ? "" : "text-red-700"}>{a.step}: {a.result}</li>
              ))}
            </ul>
          )}
          <DecideBox req={req} onDone={onChanged} />
        </div>
      )}
    </div>
  );
}

export default function Approvals() {
  const [tab, setTab] = useState("waiting");
  const [status, setStatus] = useState("");
  const [rows, setRows] = useState(null);

  const load = useCallback(async () => {
    try {
      // Decisions are live: never from the GET cache (which also ignores `params`).
      const q = `view=${tab}${tab !== "waiting" && status ? `&status=${status}` : ""}`;
      const { data } = await api.get(`/approvals/mine?${q}`, { skipCache: true });
      setRows(data);
    } catch (e) {
      toast.error(formatApiError(e.response?.data?.detail) || "Couldn't load approvals");
      setRows([]);
    }
  }, [tab, status]);
  useEffect(() => { setRows(null); load(); }, [load]);

  return (
    <>
      <Topbar title="Items to Approve" subtitle="Records waiting for your decision, and the ones you sent for approval" />
      <div className="p-4 sm:p-6 space-y-4 max-w-4xl" data-testid="approvals-page">
        <div className="flex flex-wrap items-center gap-2">
          <div className="inline-flex rounded-lg border border-[var(--border)] overflow-hidden" role="tablist">
            {TABS.map(([k, l]) => (
              <button key={k} role="tab" aria-selected={tab === k} onClick={() => setTab(k)} data-testid={`approvals-tab-${k}`}
                className={`px-3 py-1.5 text-sm ${tab === k ? "bg-[var(--brand)] text-white" : "bg-white text-[var(--ink-2)]"}`}>
                {l}{k === "waiting" && rows && tab === "waiting" ? ` (${rows.length})` : ""}
              </button>
            ))}
          </div>
          {tab !== "waiting" && (
            <select value={status} onChange={(e) => setStatus(e.target.value)} aria-label="Status"
              className="px-2 py-1.5 text-sm border border-[var(--border)] rounded-lg bg-white" data-testid="approvals-status">
              <option value="">Any status</option>
              {["pending", "approved", "rejected", "recalled"].map((s) => <option key={s} value={s}>{s[0].toUpperCase() + s.slice(1)}</option>)}
            </select>
          )}
        </div>
        {rows === null ? (
          <div className="text-sm text-[var(--ink-3)]">Loading…</div>
        ) : rows.length === 0 ? (
          <EmptyState icon={CheckCircle2}
            title={tab === "waiting" ? "Nothing is waiting for you" : "No approvals here yet"}
            hint={tab === "waiting" ? "When someone sends you a request it will show here, and in your Daily Planner."
              : "Open a quotation, order or lead and use “Send for approval”."} />
        ) : (
          <div className="space-y-2.5">{rows.map((r) => <Row key={r.id} req={r} onChanged={load} />)}</div>
        )}
      </div>
    </>
  );
}
