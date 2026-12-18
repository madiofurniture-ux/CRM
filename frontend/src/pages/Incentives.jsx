import { useEffect, useMemo, useState } from "react";
import { Link } from "react-router-dom";
import Topbar from "@/components/Topbar";
import api, { formatApiError } from "@/lib/api";
import { inrFull } from "@/lib/format";
import { toast } from "sonner";
import EmptyState from "@/components/EmptyState";
import { HandCoins, Check, Handshake } from "lucide-react";

const STATUS_TONE = {
  Draft: "bg-[var(--surface-2)] text-[var(--ink-2)]",
  "No Rule": "bg-[var(--surface-2)] text-[var(--ink-3)]",
  Earned: "bg-amber-100 text-amber-700",
  Approved: "bg-[var(--brand-soft)] text-[var(--brand)]",
  Paid: "bg-emerald-100 text-emerald-700",
};

export default function Incentives() {
  const [period, setPeriod] = useState(new Date().toISOString().slice(0, 7));
  const [rows, setRows] = useState([]);
  const [loading, setLoading] = useState(true);
  const [typeFilter, setTypeFilter] = useState("All");
  const [payeeFilter, setPayeeFilter] = useState("All");
  const [acting, setActing] = useState(null);
  const [view, setView] = useState("payouts");

  const load = () => {
    setLoading(true);
    api.get("/analytics/commissions", { params: { period } }).then(({ data }) => setRows(data)).finally(() => setLoading(false));
  };
  useEffect(load, [period]); // eslint-disable-line

  const payees = useMemo(() => Array.from(new Set(rows.map((r) => r.payee))).sort(), [rows]);
  const filtered = useMemo(() => rows.filter((r) =>
    (typeFilter === "All" || (typeFilter === "Architect" ? r.payee_type === "architect" : r.payee_type !== "architect"))
    && (payeeFilter === "All" || r.payee === payeeFilter)
  ), [rows, typeFilter, payeeFilter]);

  const approve = async (row) => {
    setActing(row.id || row.payee);
    try {
      if (row.id) {
        await api.patch(`/commission-payouts/${row.id}/approve`, {});
      } else {
        await api.post("/analytics/commissions/approve", row);
      }
      toast.success("Payout approved");
      load();
    } catch (e) { toast.error(formatApiError(e.response?.data?.detail)); }
    finally { setActing(null); }
  };

  return (
    <>
      <Topbar title="Incentives" subtitle="Sales rep and architect commission payouts" />
      <div className="p-4 sm:p-6 space-y-4" data-testid="incentives-page">
        <div className="flex gap-1" role="tablist">
          {[["payouts", "Payouts"], ["referrals", "Referral shares"]].map(([k, label]) => (
            <button key={k} type="button" role="tab" aria-selected={view === k} onClick={() => setView(k)} data-testid={`incentives-tab-${k}`}
              className={`text-sm px-3 py-1.5 rounded-lg border ${view === k ? "border-[var(--brand)] text-[var(--brand)] font-semibold" : "border-[var(--border)] text-[var(--ink-2)]"}`}>{label}</button>
          ))}
        </div>
        {view === "referrals" ? <ReferralShares onApprove={approve} acting={acting} /> : <>
        <div className="flex flex-wrap gap-2">
          <input type="month" value={period} onChange={(e) => setPeriod(e.target.value)}
            className="px-3 py-2 rounded-lg border border-[var(--border)] bg-white text-sm" data-testid="incentives-period" />
          <select value={typeFilter} onChange={(e) => setTypeFilter(e.target.value)}
            className="px-3 py-2 rounded-lg border border-[var(--border)] bg-white text-sm">
            <option>All</option>
            <option>Sales Rep</option>
            <option>Architect</option>
          </select>
          <select value={payeeFilter} onChange={(e) => setPayeeFilter(e.target.value)}
            className="px-3 py-2 rounded-lg border border-[var(--border)] bg-white text-sm">
            <option>All</option>
            {payees.map((p) => <option key={p}>{p}</option>)}
          </select>
        </div>

        <div className="bg-[var(--surface)] border border-blue-100/80 rounded-2xl overflow-hidden">
          <div className="overflow-x-auto">
            <table className="w-full text-sm">
              <thead className="bg-[var(--surface-2)]">
                <tr className="text-[11px] uppercase tracking-wider text-[var(--ink-3)]">
                  <th className="text-left font-semibold px-4 py-2.5">Payee</th>
                  <th className="text-left font-semibold px-4 py-2.5">Type</th>
                  <th className="text-left font-semibold px-4 py-2.5">Division</th>
                  <th className="text-right font-semibold px-4 py-2.5">Base Amount</th>
                  <th className="text-right font-semibold px-4 py-2.5">Rate</th>
                  <th className="text-right font-semibold px-4 py-2.5">Commission</th>
                  <th className="text-left font-semibold px-4 py-2.5">Status</th>
                  <th className="px-4 py-2.5" />
                </tr>
              </thead>
              <tbody>
                {!loading && filtered.map((r, i) => (
                  <tr key={r.id || `${r.payee}-${i}`} className="border-t border-[var(--border-light)]">
                    <td className="px-4 py-3 font-medium">{r.payee}</td>
                    <td className="px-4 py-3 text-[var(--ink-2)]">{r.payee_type === "architect" ? "Architect" : "Sales Rep"}</td>
                    <td className="px-4 py-3 text-[var(--ink-2)]">{r.division || "—"}</td>
                    <td className="px-4 py-3 text-right font-mono">{inrFull(r.base_amount)}</td>
                    <td className="px-4 py-3 text-right font-mono text-[var(--ink-2)]">{r.rate_pct}%{r.flat_amount ? ` +${inrFull(r.flat_amount)}` : ""}</td>
                    <td className="px-4 py-3 text-right font-mono font-semibold">{inrFull(r.commission_amount)}</td>
                    <td className="px-4 py-3">
                      <span className={`text-[10px] px-1.5 py-0.5 rounded font-semibold uppercase ${STATUS_TONE[r.status] || STATUS_TONE.Draft}`}>{r.status}</span>
                    </td>
                    <td className="px-4 py-3 text-right">
                      {(r.status === "Draft" || r.status === "Earned") && (
                        <button onClick={() => approve(r)} disabled={acting === (r.id || r.payee)}
                          className="inline-flex items-center gap-1 text-xs px-2 py-1 rounded-md border border-[var(--border)] hover:bg-[var(--surface-hover)] disabled:opacity-60"
                          data-testid={`approve-payout-${r.id || r.payee}`}>
                          <Check size={12} /> Approve Payout
                        </button>
                      )}
                    </td>
                  </tr>
                ))}
                {!loading && filtered.length === 0 && (
                  <tr><td colSpan={8}>
                    <EmptyState icon={HandCoins} title="No incentives for this period" hint="Payouts appear here once a deal is won or a commission rule matches a cleared payment." />
                  </td></tr>
                )}
              </tbody>
            </table>
          </div>
        </div>
        </>}
      </div>
    </>
  );
}

/** Every architect / interior designer payout with its order (GET /referral-payouts): the share, what the customer
 * has paid, what is due so far in step with that money, and what is payable now. */
function ReferralShares({ onApprove, acting }) {
  const [data, setData] = useState(null);
  const [status, setStatus] = useState("");
  const load = () => api.get("/referral-payouts", { params: status ? { status } : {}, skipCache: true })
    .then(({ data: d }) => setData(d)).catch((e) => { setData({ rows: [], totals: {} }); toast.error(formatApiError(e.response?.data?.detail)); });
  useEffect(() => { load(); }, [status]); // eslint-disable-line
  const approve = async (r) => { await onApprove(r); load(); };
  const t = data?.totals || {};
  return (
    <div className="space-y-3" data-testid="referral-shares">
      <div className="flex flex-wrap items-center gap-2">
        <select value={status} onChange={(e) => setStatus(e.target.value)} data-testid="referral-shares-status"
          className="px-3 py-2 rounded-lg border border-[var(--border)] bg-white text-sm">
          <option value="">All statuses</option>
          <option>Earned</option><option>Approved</option><option>Paid</option>
        </select>
        {data && (
          <span className="text-sm text-[var(--ink-2)]" data-testid="referral-shares-totals">
            {data.count} shares · {inrFull(t.share)} in all · {inrFull(t.due_so_far)} due so far · {inrFull(t.paid_out)} paid out · <span className="font-semibold">{inrFull(t.payable_now)} payable now</span>
          </span>
        )}
      </div>
      <div className="bg-[var(--surface)] border border-blue-100/80 rounded-2xl overflow-hidden">
        <div className="overflow-x-auto">
          <table className="w-full text-sm">
            <thead className="bg-[var(--surface-2)]">
              <tr className="text-[11px] uppercase tracking-wider text-[var(--ink-3)]">
                <th className="text-left font-semibold px-4 py-2.5">Referred by</th>
                <th className="text-left font-semibold px-4 py-2.5">Order</th>
                <th className="text-right font-semibold px-4 py-2.5">Rate</th>
                <th className="text-right font-semibold px-4 py-2.5">Share</th>
                <th className="text-right font-semibold px-4 py-2.5">Collected</th>
                <th className="text-right font-semibold px-4 py-2.5">Due so far</th>
                <th className="text-right font-semibold px-4 py-2.5">Payable now</th>
                <th className="text-left font-semibold px-4 py-2.5">Status</th>
                <th className="px-4 py-2.5" />
              </tr>
            </thead>
            <tbody>
              {(data?.rows || []).map((r) => (
                <tr key={r.id} className="border-t border-[var(--border-light)]" data-testid={`referral-row-${r.id}`}>
                  <td className="px-4 py-3 font-medium">{r.payee || "—"}</td>
                  <td className="px-4 py-3 text-[var(--ink-2)]">
                    {r.sale_id ? <Link to={`/sales/${r.sale_id}`} className="text-[var(--color-primary)] hover:underline">{r.sale_no || "Order"}</Link> : "—"}
                    {r.customer ? <span className="block text-xs">{r.customer}{r.division ? ` · ${r.division}` : ""}</span> : null}
                  </td>
                  <td className="px-4 py-3 text-right font-mono text-[var(--ink-2)]">{r.rate_pct}%{r.base_kind === "before_gst" ? "" : " incl. GST"}</td>
                  <td className="px-4 py-3 text-right font-mono font-semibold">{inrFull(r.share)}</td>
                  <td className="px-4 py-3 text-right font-mono">{inrFull(r.collected)}<span className="block text-[11px] text-[var(--ink-3)]">of {inrFull(r.value)}</span></td>
                  <td className="px-4 py-3 text-right font-mono">{inrFull(r.due_so_far)}</td>
                  <td className="px-4 py-3 text-right font-mono font-semibold">{inrFull(r.payable_now)}</td>
                  <td className="px-4 py-3">
                    <span className={`text-[10px] px-1.5 py-0.5 rounded font-semibold uppercase ${STATUS_TONE[r.status] || STATUS_TONE.Draft}`}>{r.status}</span>
                  </td>
                  <td className="px-4 py-3 text-right">
                    {r.status === "Earned" && (
                      <button onClick={() => approve(r)} disabled={acting === r.id} data-testid={`approve-referral-${r.id}`}
                        className="inline-flex items-center gap-1 text-xs px-2 py-1 rounded-md border border-[var(--border)] hover:bg-[var(--surface-hover)] disabled:opacity-60">
                        <Check size={12} /> Approve
                      </button>
                    )}
                  </td>
                </tr>
              ))}
              {data && data.rows.length === 0 && (
                <tr><td colSpan={9}>
                  <EmptyState icon={Handshake} title="No referral shares yet" hint="Set a referral share on a quotation or sales order, and the architect's payout shows here." />
                </td></tr>
              )}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  );
}
