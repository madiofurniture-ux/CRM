import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { ClipboardSignature } from "lucide-react";
import { RelatedCard } from "@/components/record/RecordPage";
import { useAuth } from "@/context/AuthContext";
import api from "@/lib/api";
import { inrFull } from "@/lib/format";
import { REQUEST_TONE, StatusPill } from "@/lib/procurement";

/** "Vendor quotes" on a quotation or lead page: its Procurement requests and a link to start one. Shown only to
 * people with the Vendor Orders grant, since vendors' prices are landing prices (docs/VENDOR_RFQ.md). */
export default function VendorQuotesCard({ field, id, testid = "side-vendor-quotes" }) {
  const { canDo } = useAuth();
  const canView = canDo("vendor-orders", "view");
  const canCreate = canDo("vendor-orders", "create");
  const [rows, setRows] = useState(null);
  useEffect(() => {
    if (!canView || !id) return;
    api.get(`/vendor-rfqs?${field}=${encodeURIComponent(id)}`, { skipCache: true })
      .then(({ data }) => setRows(Array.isArray(data) ? data : [])).catch(() => setRows([]));
  }, [canView, field, id]);
  if (!canView) return null;
  const list = rows || [];
  return (
    <RelatedCard title="Vendor quotes" count={list.length} icon={ClipboardSignature} testid={testid}
      action={canCreate && <Link to={`/procurement?new=1&${field}=${encodeURIComponent(id)}`} className="text-xs text-[var(--color-primary)] hover:underline" data-testid={`${testid}-new`}>Request vendor quotes</Link>}>
      {rows && list.length === 0 && <p className="text-xs text-[var(--color-text-muted)] py-2">No vendors asked yet.</p>}
      <ul className="divide-y divide-[var(--color-border)]">
        {list.slice(0, 6).map((r) => {
          const best = r.status === "Awarded" ? r.awarded_total : r.lowest_total;
          return (
            <li key={r.id}>
              <Link to={`/procurement/${r.id}`} className="flex justify-between gap-2 py-1.5 px-1 text-sm rounded hover:bg-[var(--color-surface-muted)]">
                <span className="min-w-0"><span className="font-mono text-xs font-semibold">{r.rfq_no}</span> <span className="truncate">{r.title}</span>
                  <span className="block text-xs text-[var(--color-text-muted)]">{r.quotes_in} of {r.vendors_asked} quoted</span></span>
                <span className="text-right shrink-0"><StatusPill status={r.status} tone={REQUEST_TONE} />
                  {best != null && <span className="block font-mono text-xs">{inrFull(best)}</span>}</span>
              </Link>
            </li>
          );
        })}
      </ul>
    </RelatedCard>
  );
}
