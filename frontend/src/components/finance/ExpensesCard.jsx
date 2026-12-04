import { useCallback, useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { Receipt, Plus } from "lucide-react";
import { RelatedCard } from "@/components/record/RecordPage";
import { useAuth } from "@/context/AuthContext";
import { usePrivacyMode } from "@/context/PrivacyModeContext";
import api from "@/lib/api";
import { inrFull, fmtDate } from "@/lib/format";
import QuickExpenseSheet from "@/components/finance/QuickExpenseSheet";

const HIDDEN = "••••";
const money = (v) => (v == null ? HIDDEN : inrFull(v));
const TONE = { Approved: "tone-won", Rejected: "tone-lost" };

/** "Expenses" related list on a Project, Quotation, Sales order or Lead page (Salesforce related list): petty cash
 * spends and open money requests tagged to the deal, approved and waiting totals, and "Log spend" with this record
 * already picked (GET /records/{entity}/{id}/expenses). Shown with the wallets grant (Cashbook view); the spend is
 * counted in the deal's Profit & Loss. */
export default function ExpensesCard({ entity, id, label, testid = "side-expenses", limit = 5 }) {
  const { canDo } = useAuth();
  const { isOtherHidden } = usePrivacyMode();
  const canView = canDo("cashbook", "view");
  const canLog = canDo("cashbook", "create");
  const [data, setData] = useState(null);
  const [logging, setLogging] = useState(false);
  const [all, setAll] = useState(false);

  const load = useCallback(() => {
    if (!canView || !id) return;
    api.get(`/records/${entity}/${id}/expenses?mask_other=${isOtherHidden}`, { skipCache: true })
      .then(({ data }) => setData(data)).catch(() => setData({ rows: [], count: 0 }));
  }, [canView, entity, id, isOtherHidden]);
  useEffect(() => { load(); }, [load]);

  if (!canView && !canLog) return null;
  const rows = data?.rows || [];
  const shown = all ? rows : rows.slice(0, limit);
  const pnl = entity === "lead" ? null : `/finance/pnl?${entity === "quote" ? "quote_id" : entity === "sale" ? "sale_id" : "project_id"}=${id}`;

  return (
    <RelatedCard title="Expenses" count={canView ? (data?.count ?? 0) : undefined} icon={Receipt} testid={testid}
      action={canLog && entity !== "lead" && (
        <button type="button" onClick={() => setLogging(true)} className="text-xs text-[var(--color-primary)] hover:underline inline-flex items-center gap-1" data-testid={`${testid}-new`}>
          <Plus size={12} /> Log spend
        </button>
      )}
      viewAll={canView && (rows.length > limit || pnl) ? (
        <span className="flex justify-between gap-2 text-xs">
          {rows.length > limit ? <button type="button" className="text-[var(--color-primary)] hover:underline" onClick={() => setAll((v) => !v)}>{all ? "Show less" : `View all ${rows.length}`}</button> : <span />}
          {pnl && <Link to={pnl} className="text-[var(--color-primary)] hover:underline">Deal P&L</Link>}
        </span>
      ) : null}>
      {canView && data && (
        <div className="grid grid-cols-2 gap-2 mb-2 text-center" data-testid={`${testid}-totals`}>
          <div className="rounded-lg bg-[var(--color-surface-muted)] py-1.5">
            <div className="font-mono text-sm font-semibold">{money(data.approved)}</div>
            <div className="text-[10px] uppercase tracking-wide text-[var(--color-text-muted)]">Spent</div>
          </div>
          <div className="rounded-lg bg-[var(--color-surface-muted)] py-1.5">
            <div className="font-mono text-sm font-semibold">{money(data.waiting)}</div>
            <div className="text-[10px] uppercase tracking-wide text-[var(--color-text-muted)]">Waiting approval</div>
          </div>
        </div>
      )}
      {canView && data && rows.length === 0 && <p className="text-xs text-[var(--color-text-muted)] py-2">No spends on this deal yet.</p>}
      {!canView && <p className="text-xs text-[var(--color-text-muted)] py-2">Log what you spent for this {label || "record"}; accounts approve it.</p>}
      <ul className="divide-y divide-[var(--color-border)]" data-testid={`${testid}-list`}>
        {shown.map((r) => (
          <li key={`${r.kind}-${r.id}`} className="flex justify-between gap-2 py-1.5 px-1 text-sm">
            <Link to={r.kind === "request" ? "/money-requests" : `/cashbook?book=${r.wallet_id}`} className="min-w-0 hover:underline">
              <span className="block truncate">{r.category}{r.note ? ` · ${r.note}` : ""}</span>
              <span className="block text-xs text-[var(--color-text-muted)] truncate">
                {fmtDate(r.date)} · {r.kind === "request" ? `Money request ${r.request_no || ""}` : r.wallet}{r.by ? ` · ${r.by}` : ""}{r.has_receipt ? " · receipt" : ""}
              </span>
            </Link>
            <span className="text-right shrink-0">
              <span className="block font-mono text-xs font-semibold">{money(r.amount)}</span>
              <span className={`inline-block text-[10px] px-1.5 rounded ${TONE[r.status] || "tone-working"}`}>{r.status}</span>
            </span>
          </li>
        ))}
      </ul>
      {logging && (
        <QuickExpenseSheet link={{ kind: entity, id, label: label || "This record" }} onClose={() => setLogging(false)}
          onSaved={() => { setLogging(false); load(); }} />
      )}
    </RelatedCard>
  );
}
