import { useEffect, useState } from "react";
import { Warehouse } from "lucide-react";
import { toast } from "sonner";
import { RelatedCard } from "@/components/record/RecordPage";
import api, { formatApiError } from "@/lib/api";

/**
 * The site a sales order's stock goes out from (docs/STOCK_SITES.md "Orders and goods received"; Dynamics 365 keeps a
 * site / warehouse on the order header). Shown only when the company has more than one site: its invoices take the
 * pieces from here, and the card lists anything held for the order that this site doesn't have, so it can be moved
 * across first. `stockSite` is GET /sales/{id}/context's `stock_site`.
 */
export default function StockSiteCard({ saleId, stockSite, canEdit, testid = "so-site" }) {
  const [site, setSite] = useState(stockSite);
  const [busy, setBusy] = useState(false);
  useEffect(() => { setSite(stockSite); }, [stockSite]);
  if (!site) return null;

  const change = async (siteId) => {
    if (siteId === site.site_id) return;
    setBusy(true);
    try {
      const { data } = await api.put(`/sales/${saleId}/site`, { site_id: siteId });
      if (data?.stock_site) setSite(data.stock_site);
      toast.success(`Stock for this order now goes out from ${data?.stock_site?.name || "the chosen site"}`);
    } catch (e) {
      toast.error(formatApiError(e.response?.data?.detail) || "Couldn't change the site");
    } finally { setBusy(false); }
  };

  const short = site.short || [];
  return (
    <RelatedCard title="Stock from" icon={Warehouse} testid={testid}>
      <div className="text-sm py-1 space-y-2">
        {canEdit ? (
          <select value={site.site_id} disabled={busy} onChange={(e) => change(e.target.value)} aria-label="Site the stock goes out from"
                  className="w-full px-2 py-1.5 rounded border border-[var(--border)] bg-[var(--surface)]" data-testid={`${testid}-select`}>
            {(site.sites || []).map((x) => <option key={x.id} value={x.id}>{x.name}{x.default ? " (main)" : ""}</option>)}
          </select>
        ) : (
          <div className="font-medium" data-testid={`${testid}-name`}>{site.name}</div>
        )}
        {short.length ? (
          <ul className="text-xs text-[var(--color-danger)] space-y-0.5" data-testid={`${testid}-short`}>
            {short.map((s) => (
              <li key={s.sku}>{s.name || s.sku}: {s.wanted} held for this order, {s.there} at {site.name}</li>
            ))}
          </ul>
        ) : (
          <p className="text-xs text-[var(--color-text-muted)]" data-testid={`${testid}-ok`}>
            Invoices for this order take the pieces from here.
          </p>
        )}
      </div>
    </RelatedCard>
  );
}
