import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { Target } from "lucide-react";
import { RelatedCard } from "@/components/record/RecordPage";
import StageBadge from "@/components/StageBadge";
import { useAuth } from "@/context/AuthContext";
import api from "@/lib/api";
import { fmtDate, inrFull } from "@/lib/format";

/** "Opportunities" on a lead page: one deal per division (GET /opportunities?lead_id=), with its stage, value and the
 * primary quotation it shows (docs/DATA_MODEL_FIXES.md "Opportunities"). Deals follow their quotations, so there is
 * nothing to edit here. Needs the Quotations view grant. */
export default function OpportunitiesCard({ leadId, testid = "side-opportunities" }) {
  const { canDo } = useAuth();
  const canView = canDo("quotes", "view");
  const [rows, setRows] = useState(null);
  useEffect(() => {
    if (!canView || !leadId) return;
    api.get(`/opportunities?lead_id=${encodeURIComponent(leadId)}`, { skipCache: true })
      .then(({ data }) => setRows(Array.isArray(data) ? data : [])).catch(() => setRows([]));
  }, [canView, leadId]);
  if (!canView) return null;
  const list = [...(rows || [])].sort((a, b) => String(a.division || "").localeCompare(String(b.division || "")));
  return (
    <RelatedCard title="Opportunities" count={list.length} icon={Target} testid={testid}>
      {rows && list.length === 0 && (
        <p className="text-xs text-[var(--color-text-muted)] py-2">No quotation yet: a deal opens with the first quotation in a division.</p>
      )}
      <ul className="divide-y divide-[var(--color-border)]">
        {list.map((o) => (
          <li key={o.id} className="py-2 px-1 text-sm" data-testid={`${testid}-${o.division_key || "none"}`}>
            <div className="flex items-center justify-between gap-2">
              <span className="font-semibold">{o.division || "No division"}</span>
              <span className="font-mono text-xs">{inrFull(o.value || 0)}</span>
            </div>
            <div className="flex items-center justify-between gap-2 mt-1">
              <span className="flex items-center gap-1.5 min-w-0">
                <StageBadge stage={o.status === "Open" ? (o.stage || "Open") : o.status} />
                {o.status === "Open" && o.expected_close && (
                  <span className="text-xs text-[var(--color-text-muted)]">closes {fmtDate(o.expected_close)}</span>
                )}
                {o.status !== "Open" && o.closed_at && (
                  <span className="text-xs text-[var(--color-text-muted)]">{fmtDate(o.closed_at)}</span>
                )}
              </span>
              {o.primary_quote_id && (
                <Link to={`/quotes/${o.primary_quote_id}`} className="text-xs text-[var(--color-primary)] hover:underline shrink-0"
                  data-testid={`${testid}-${o.division_key || "none"}-quote`}>
                  {o.primary_quote_no || "Quotation"}{o.quote_count > 1 ? ` +${o.quote_count - 1}` : ""}
                </Link>
              )}
            </div>
            {o.owner && <span className="block text-xs text-[var(--color-text-muted)] mt-0.5">{o.owner}</span>}
          </li>
        ))}
      </ul>
    </RelatedCard>
  );
}
