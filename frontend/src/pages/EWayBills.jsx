import { useCallback, useEffect, useMemo, useState } from "react";
import { Search } from "lucide-react";
import EWayBillDialog, { EwayChip } from "@/components/EWayBillDialog";
import Topbar from "@/components/Topbar";
import api from "@/lib/api";
import { fmtDate } from "@/lib/format";
import { matchesSearch } from "@/lib/phone";
import { inTab } from "@/lib/ewayRegister";

/** One register of every e-way bill this person may see, on tax invoices and delivery challans (GET /eway-bills?kind=all).
 * Opens on what needs doing: bills expiring or expired with goods still on the way, and files downloaded but not yet
 * generated on the portal. Each row opens the same dialog as the invoice or challan. docs/EWAY_BILL.md */

const TABS = ["Needs action", "On the way", "Drafts", "Generated", "Cancelled", "All"];
const ist = (iso) => (iso ? new Date(iso).toLocaleString("en-IN", { timeZone: "Asia/Kolkata", dateStyle: "medium", timeStyle: "short" }) : "");

function why(r) {
  if (r.status === "JSON Exported") return "File downloaded. Upload it on the portal and type the number back.";
  if (r.expiry?.state === "Expired") return r.expiry.can_extend ? "Expired. The portal still lets you extend it for a few hours." : "Expired while the goods were on the way.";
  if (r.expiry?.state === "Expiring soon") return `Expires in about ${Math.max(0, Math.round(r.expiry.hours_left))} hours. Extend it on the portal if the goods are still moving.`;
  return "";
}

export default function EWayBills() {
  const [rows, setRows] = useState(null);
  // Ctrl K opens a bill as /eway-bills?q=<EWB no.>: show it whichever tab it sits in.
  const [q, setQ] = useState(() => new URLSearchParams(window.location.search).get("q") || "");
  const [tab, setTab] = useState(() => (new URLSearchParams(window.location.search).get("q") ? "All" : "Needs action"));
  const [open, setOpen] = useState(null);           // { kind, id }

  const load = useCallback(() => api.get("/eway-bills", { params: { kind: "all" }, skipCache: true })
    .then(({ data }) => setRows(data || [])).catch(() => setRows([])), []);
  useEffect(() => { load(); }, [load]);

  const all = rows || [];
  const count = (t) => all.filter((r) => inTab(r, t)).length;
  const shown = useMemo(() => {
    const s = q.trim().toLowerCase();
    return (rows || []).filter((r) => inTab(r, tab) && matchesSearch(s, [r.doc_no, r.ewb_no, r.customer, r.vehicle_no], []))
      .sort((a, b) => String(b.updated_at || "").localeCompare(String(a.updated_at || "")));
  }, [rows, tab, q]);

  return (
    <>
      <Topbar title="E-way bills" subtitle={rows === null ? "Loading…" : `${count("Needs action")} need action · ${count("On the way")} on the way`} />
      <div className="p-3 sm:p-6 space-y-3" data-testid="eway-register">
        <div className="flex flex-wrap items-center gap-2">
          <div className="flex gap-1 bg-[var(--surface-2)] rounded-lg p-0.5 overflow-x-auto max-w-full">
            {TABS.map((t) => (
              <button key={t} type="button" onClick={() => setTab(t)} data-testid={`ewr-tab-${t}`}
                      className={`px-3 py-1.5 text-sm rounded-md font-medium whitespace-nowrap ${tab === t ? "bg-white shadow-sm text-[var(--ink)]" : "text-[var(--ink-2)]"}`}>
                {t} <span className="ml-1 text-[10px] font-mono text-[var(--ink-3)]">{count(t)}</span>
              </button>
            ))}
          </div>
          <div className="flex items-center gap-2 px-3 py-2 rounded-lg border border-[var(--border)] bg-white w-full sm:w-72">
            <Search size={14} className="text-[var(--ink-3)]" />
            <input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Invoice, challan, EWB no., customer, vehicle…"
                   className="flex-1 outline-none text-sm min-w-0" data-testid="ewr-search" />
          </div>
        </div>

        {rows !== null && shown.length === 0 && (
          <div className="text-sm text-[var(--ink-3)] py-10 text-center" data-testid="ewr-empty">
            {tab === "Needs action" ? "Nothing needs doing on e-way bills right now." : "No e-way bills here."}
          </div>
        )}
        <div className="space-y-2">
          {shown.map((r) => {
            const id = r.invoice_id || r.challan_id;
            const note = why(r);
            return (
              <button key={`${r.doc_kind}-${id}`} type="button" onClick={() => setOpen({ kind: r.doc_kind, id })}
                      className="w-full text-left bg-[var(--surface)] border border-[var(--border)] rounded-2xl p-3 sm:p-4 hover:border-[var(--brand)]"
                      data-testid={`ewr-row-${id}`}>
                <div className="flex flex-wrap items-start justify-between gap-2">
                  <div className="min-w-0">
                    <div className="flex flex-wrap items-center gap-2 text-sm">
                      <span className="font-mono font-semibold">{r.doc_no || "—"}</span>
                      <span className="text-[10px] uppercase tracking-wider text-[var(--ink-3)]">{r.doc_kind === "challan" ? "Delivery challan" : "Tax invoice"}</span>
                      {r.doc_date && <span className="text-xs text-[var(--ink-3)]">{fmtDate(r.doc_date)}</span>}
                    </div>
                    <div className="text-sm font-medium truncate">{r.customer || "—"}</div>
                    <div className="text-xs text-[var(--ink-3)] mt-0.5">
                      {[r.vehicle_no, r.distance_km ? `${r.distance_km} km` : "", r.status === "Generated" && r.valid_until ? `valid until ${ist(r.valid_until)}` : "",
                        r.extended ? `extended ${r.extended}×` : "", r.earlier_bills ? `${r.earlier_bills} earlier bill${r.earlier_bills > 1 ? "s" : ""} cancelled` : ""]
                        .filter(Boolean).join(" · ")}
                    </div>
                    {note && <div className={`text-xs mt-1 ${r.expiry?.state === "Expired" ? "text-[var(--danger)]" : "text-amber-700"} font-medium`}>{note}</div>}
                  </div>
                  <EwayChip row={r} />
                </div>
              </button>
            );
          })}
        </div>
      </div>
      {open && (
        <EWayBillDialog {...(open.kind === "challan" ? { challan: { id: open.id } } : { invoice: { id: open.id } })}
                        onClose={() => setOpen(null)} onChanged={load} />
      )}
    </>
  );
}
