import { useCallback, useEffect, useMemo, useState } from "react";
import { Search } from "lucide-react";
import { toast } from "sonner";
import Topbar from "@/components/Topbar";
import api, { formatApiError } from "@/lib/api";
import { fmtDate, inrFull } from "@/lib/format";
import { countOpen, flagsFor } from "@/lib/billMatching";

/** Bill matching (GET /finance/matching, docs/BILL_MATCHING.md): vendor bills against purchase orders, goods received
 * and payments; Tally purchase bills against POs; customer receipts against sales orders; and entries made twice.
 * Nothing here changes a bill or a payment: a person marks each item checked or being fixed, and a Tally bill can be
 * linked to its PO. Cash parts and cash payments appear only for the administrator and the promoters. */

const SIDES = [["vendor", "Vendors"], ["customer", "Customers"], ["all", "All"]];
const STATUS_LABEL = { ok: "Checked, fine", fixing: "Being fixed" };

function ReviewBox({ flag, onSaved }) {
  const [note, setNote] = useState(flag.review?.note || "");
  const [busy, setBusy] = useState(false);
  const save = (status) => {
    setBusy(true);
    api.post("/finance/matching/review", { key: flag.key, status, note })
      .then(() => { toast.success(status === "open" ? "Opened again" : STATUS_LABEL[status]); onSaved(); })
      .catch((e) => toast.error(formatApiError(e?.response?.data?.detail) || "Could not save"))
      .finally(() => setBusy(false));
  };
  return (
    <div className="flex flex-wrap items-center gap-2 mt-2">
      <input value={note} onChange={(e) => setNote(e.target.value)} placeholder="Note (optional)" maxLength={500}
             className="flex-1 min-w-[10rem] px-2 py-1 text-sm rounded-md border border-[var(--border)]"
             data-testid={`bm-note-${flag.key}`} />
      <button type="button" disabled={busy} onClick={() => save("ok")} data-testid={`bm-ok-${flag.key}`}
              className="px-2.5 py-1 text-xs rounded-md bg-emerald-50 text-emerald-700 font-medium">Checked, fine</button>
      <button type="button" disabled={busy} onClick={() => save("fixing")} data-testid={`bm-fixing-${flag.key}`}
              className="px-2.5 py-1 text-xs rounded-md bg-amber-50 text-amber-700 font-medium">Being fixed</button>
      {flag.review && (
        <button type="button" disabled={busy} onClick={() => save("open")} data-testid={`bm-open-${flag.key}`}
                className="px-2.5 py-1 text-xs rounded-md bg-[var(--surface-2)] text-[var(--ink-2)] font-medium">Open again</button>
      )}
    </div>
  );
}

function Row({ flag, onSaved }) {
  const [open, setOpen] = useState(false);
  const link = (po) => api.post("/finance/matching/tally-link", { tally_id: flag.ref_id, po_id: po.po_id })
    .then(() => { toast.success(`Linked to ${po.po_no}`); onSaved(); })
    .catch((e) => toast.error(formatApiError(e?.response?.data?.detail) || "Could not link"));
  return (
    <li className="p-3 rounded-lg border border-[var(--border)] bg-white" data-testid={`bm-row-${flag.check}`}>
      <div className="flex flex-wrap items-start justify-between gap-2">
        <div className="min-w-0">
          <div className="text-sm font-medium text-[var(--ink)]">{flag.title}</div>
          <div className="text-xs text-[var(--ink-2)] mt-0.5">{flag.detail}</div>
          <div className="text-[11px] text-[var(--ink-3)] mt-1">
            {[flag.party_name, flag.date && fmtDate(flag.date), ...flag.records.map((r) => r.label)].filter(Boolean).join(" · ")}
          </div>
        </div>
        <div className="flex items-center gap-2 shrink-0">
          {flag.review && (
            <span className={`text-[11px] px-2 py-0.5 rounded-full ${flag.review.status === "ok" ? "bg-emerald-50 text-emerald-700" : "bg-amber-50 text-amber-700"}`}
                  title={[flag.review.by, flag.review.note].filter(Boolean).join(": ")}>
              {STATUS_LABEL[flag.review.status] || flag.review.status}
            </span>
          )}
          <span className="text-sm font-mono">{inrFull(Number(flag.amount))}</span>
          <button type="button" onClick={() => setOpen(!open)} className="text-xs text-[var(--accent)] font-medium"
                  data-testid={`bm-review-${flag.key}`}>{open ? "Close" : "Review"}</button>
        </div>
      </div>
      {flag.suggestions.length > 0 && (
        <div className="mt-2 flex flex-wrap gap-2">
          {flag.suggestions.map((s) => (
            <span key={s.po_id || s.sale_id} className="inline-flex items-center gap-2 text-xs px-2 py-1 rounded-md bg-[var(--surface-2)]">
              {s.po_no ? `${s.po_no} · ${inrFull(Number(s.unbilled || s.total))} unbilled` : `${s.sale_no} · ${inrFull(Number(s.balance))} due`}
              {flag.check === "tally_bill_no_po" && s.po_id && (
                <button type="button" onClick={() => link(s)} className="font-medium text-[var(--accent)]"
                        data-testid={`bm-link-${s.po_id}`}>Link</button>
              )}
            </span>
          ))}
        </div>
      )}
      {open && <ReviewBox flag={flag} onSaved={() => { setOpen(false); onSaved(); }} />}
    </li>
  );
}

export default function BillMatching() {
  const [data, setData] = useState(null);
  const [error, setError] = useState("");
  const [side, setSide] = useState("vendor");
  const [check, setCheck] = useState("");
  const [showReviewed, setShowReviewed] = useState(false);
  const [q, setQ] = useState("");

  const load = useCallback(() => api.get("/finance/matching", { skipCache: true })
    .then(({ data: d }) => { setData(d); setError(""); })
    .catch((e) => setError(formatApiError(e?.response?.data?.detail) || "Could not load")), []);
  useEffect(() => { load(); }, [load]);

  const checks = useMemo(() => (data?.checks || []).filter((c) => side === "all" || c.side === side), [data, side]);
  const shown = useMemo(() => flagsFor(data?.flags || [], { side, check, showReviewed, q }), [data, side, check, showReviewed, q]);
  const open = countOpen(data?.flags || []);

  return (
    <>
      <Topbar title="Bill matching" subtitle={data ? `${open} to check · since ${fmtDate(data.since)}` : "Loading…"} />
      <div className="p-3 sm:p-6 space-y-3" data-testid="bill-matching">
        {error && <div className="p-3 rounded-lg bg-red-50 text-red-700 text-sm">{error}</div>}
        <div className="flex flex-wrap items-center gap-2">
          <div className="flex gap-1 bg-[var(--surface-2)] rounded-lg p-0.5">
            {SIDES.filter(([id]) => id !== "customer" || data?.customers_shown !== false).map(([id, label]) => (
              <button key={id} type="button" onClick={() => { setSide(id); setCheck(""); }} data-testid={`bm-side-${id}`}
                      className={`px-3 py-1.5 text-sm rounded-md font-medium ${side === id ? "bg-white shadow-sm text-[var(--ink)]" : "text-[var(--ink-2)]"}`}>
                {label}
              </button>
            ))}
          </div>
          <div className="flex items-center gap-2 px-3 py-2 rounded-lg border border-[var(--border)] bg-white w-full sm:w-72">
            <Search size={14} className="text-[var(--ink-3)]" />
            <input value={q} onChange={(e) => setQ(e.target.value)} placeholder="PO, bill, order, vendor, customer…"
                   className="flex-1 outline-none text-sm min-w-0" data-testid="bm-search" />
          </div>
          <label className="flex items-center gap-1.5 text-sm text-[var(--ink-2)]">
            <input type="checkbox" checked={showReviewed} onChange={(e) => setShowReviewed(e.target.checked)} data-testid="bm-show-reviewed" />
            Show reviewed
          </label>
        </div>
        <div className="flex flex-wrap gap-1.5">
          <button type="button" onClick={() => setCheck("")}
                  className={`px-2.5 py-1 text-xs rounded-full border ${check === "" ? "bg-[var(--ink)] text-white border-[var(--ink)]" : "border-[var(--border)] text-[var(--ink-2)]"}`}>
            Everything
          </button>
          {checks.map((c) => (
            <button key={c.id} type="button" onClick={() => setCheck(c.id)} title={c.help} data-testid={`bm-check-${c.id}`}
                    className={`px-2.5 py-1 text-xs rounded-full border ${check === c.id ? "bg-[var(--ink)] text-white border-[var(--ink)]" : "border-[var(--border)] text-[var(--ink-2)]"}`}>
              {c.label} <span className="font-mono">{data?.summary?.[c.id]?.open || 0}</span>
            </button>
          ))}
        </div>
        {data && shown.length === 0 && (
          <div className="p-6 text-center text-sm text-[var(--ink-3)]" data-testid="bm-empty">Nothing to check here.</div>
        )}
        <ul className="space-y-2">
          {shown.map((f) => <Row key={f.key} flag={f} onSaved={load} />)}
        </ul>
        {data?.definition && <p className="text-[11px] text-[var(--ink-3)]">{data.definition}</p>}
      </div>
    </>
  );
}
