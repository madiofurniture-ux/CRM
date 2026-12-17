import { useCallback, useEffect, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { Pencil, PackageX, Tag, ShoppingBag, MapPin, Clock, Package, Truck, Receipt, Warehouse } from "lucide-react";
import { toast } from "sonner";
import RecordPage, { RelatedCard, DetailSection } from "@/components/record/RecordPage";
import StageBadge from "@/components/StageBadge";
import StockPictures from "@/components/stock/StockPictures";
import SoldOutDialog from "@/components/stock/SoldOutDialog";
import { stockPlaces } from "@/components/stock/PlacesEditor";
import { useAuth } from "@/context/AuthContext";
import api, { formatApiError } from "@/lib/api";
import { downloadPdf } from "@/lib/pdf";
import { fmtDate, inrFull } from "@/lib/format";

// The item's record page (docs/STOCK_SOLD_OUT.md "Item record page"): highlights with where its stock stands
// (on hand / held by orders / free to sell), Details, Stock movements and Pictures tabs, and the orders holding it.
// Everything comes from GET /inventory/{id}/context; editing stays on the Inventory form (/inventory?edit=<id>).

const num = (v) => (v === null || v === undefined ? "—" : Number(v).toLocaleString("en-IN", { maximumFractionDigits: 3 }));
const mm = (v) => (v === null || v === undefined || v === "" ? "" : `${+v} mm`);
const SIGN = { Receipt: 1, Return: 1, Issue: -1, Transfer: -1 };     // lifecycle._MOVE_SIGN; Adjustment / Reservation keep their own

function Movements({ rows, total }) {
  if (!rows.length) return <div className="text-sm text-[var(--color-text-muted)]">No stock movements for this item yet.</div>;
  return (
    <div className="overflow-x-auto" data-testid="item-movements">
      <table className="w-full text-sm">
        <thead>
          <tr className="text-[11px] uppercase tracking-wider text-[var(--color-text-muted)] text-left">
            <th className="py-2 pr-3 font-semibold">Date</th>
            <th className="py-2 pr-3 font-semibold">No.</th>
            <th className="py-2 pr-3 font-semibold">Type</th>
            <th className="py-2 pr-3 font-semibold text-right">Qty</th>
            <th className="py-2 pr-3 font-semibold">Reason / reference</th>
            <th className="py-2 font-semibold">By</th>
          </tr>
        </thead>
        <tbody>
          {rows.map((m) => {
            const q = Number(m.qty) || 0;
            const signed = SIGN[m.type] ? SIGN[m.type] * Math.abs(q) : q;
            return (
              <tr key={m.id} className="border-t border-[var(--color-border,#e5e7eb)] align-top">
                <td className="py-2 pr-3 whitespace-nowrap">{fmtDate(m.date)}</td>
                <td className="py-2 pr-3 font-mono text-xs">{m.movement_no || "—"}</td>
                <td className="py-2 pr-3">{m.type === "Reservation" ? (q < 0 ? "Released" : "Held for order") : m.type}</td>
                <td className={`py-2 pr-3 text-right font-mono ${signed < 0 ? "text-[var(--danger,#c23934)]" : ""}`}>
                  {signed > 0 ? "+" : ""}{num(signed)}
                </td>
                <td className="py-2 pr-3 text-[var(--color-text-muted)]">{m.reason || m.reference || m.notes || "—"}</td>
                <td className="py-2 text-[var(--color-text-muted)]">{m.by_user || "—"}</td>
              </tr>
            );
          })}
        </tbody>
      </table>
      {total > rows.length && <div className="text-xs text-[var(--color-text-muted)] mt-2">Showing the latest {rows.length} of {total}. The Stock Ledger has them all.</div>}
    </div>
  );
}

export default function InventoryItemPage() {
  const { id } = useParams();
  const { canDo } = useAuth();
  const canEdit = canDo("inventory", "edit");
  const [ctx, setCtx] = useState(null);
  const [error, setError] = useState(null);
  const [soldOut, setSoldOut] = useState(false);

  const load = useCallback(() => {
    setError(null);
    return api.get(`/inventory/${id}/context`, { skipCache: true })
      .then(({ data }) => setCtx(data))
      .catch((e) => setError(e?.response?.status === 404 ? "This item isn't there, or you can't open it."
        : formatApiError(e?.response?.data?.detail) || "Couldn't load this item"));
  }, [id]);
  useEffect(() => { setCtx(null); load(); }, [load]);

  const it = ctx?.item || {};
  const pos = ctx?.position || {};
  const soldOutNow = it.status === "Sold" && !Number(it.qty);
  const tag = async () => {
    try { await downloadPdf(`/inventory/${it.id}/price-tag.pdf`, `Price tag ${it.sku || it.name || ""}`); }
    catch { toast.error("Could not generate the price tag"); }
  };

  const actions = (
    <>
      {canEdit && <Link to={`/inventory?edit=${id}`} className="btn-ghost text-sm" data-testid="item-edit"><Pencil size={14} /> Edit</Link>}
      {canEdit && !soldOutNow && (
        <button type="button" className="btn-ghost text-sm" onClick={() => setSoldOut(true)} data-testid="item-page-sold-out">
          <PackageX size={14} /> Mark sold out
        </button>
      )}
      <button type="button" className="btn-ghost text-sm" onClick={tag}><Tag size={14} /> Price tag</button>
    </>
  );

  const places = ctx ? stockPlaces(it) : [];
  const orders = ctx?.orders || [];
  const days = ctx?.days_untouched;

  return (
    <>
      {soldOut && <SoldOutDialog ids={[id]} onClose={() => setSoldOut(false)} onDone={load} />}
      <RecordPage
        objectId="inventory" objectLabel="Stock item" breadcrumb={{ label: "Inventory", to: "/inventory" }}
        title={it.name} subtitle={[it.sku, it.model_no, it.category].filter(Boolean).join(" · ")}
        loading={!ctx && !error} error={error} onRetry={load} testid="item-page" actions={actions}
        highlights={[
          { label: "Status", value: it.status ? <StageBadge stage={it.status} /> : "" },
          { label: "On hand", value: num(pos.on_hand), testid: "item-on-hand" },
          { label: "Held by orders", value: num(pos.reserved), testid: "item-reserved" },
          { label: "Free to sell", value: <span className={pos.available < 0 ? "text-[var(--danger,#c23934)]" : ""}>{num(pos.available)}</span>, testid: "item-available" },
          { label: "MRP", value: inrFull(it.mrp || 0) },
          "cost" in it ? { label: "Landing cost", value: inrFull(it.cost || 0) } : null,
          { label: "Last touched", value: ctx?.last_touched ? `${fmtDate(ctx.last_touched)}${days ? ` (${days} days)` : ""}` : "Never", testid: "item-last-touched" },
        ]}
        path={
          <>
            {soldOutNow && it.sold_out_at && (
              <div className="rec-card px-3 py-2 text-sm flex items-center gap-2" data-testid="item-sold-out-banner">
                <PackageX size={15} /> Marked sold out on {fmtDate(it.sold_out_at)}{it.sold_out_by ? ` by ${it.sold_out_by}` : ""}
                {it.sold_out_reason ? ` — ${it.sold_out_reason}` : ""}.
              </div>
            )}
            {it.status === "Sold" && it.sold_by_orders && Number(it.qty) > 0 && (
              <div className="rec-card px-3 py-2 text-sm flex items-center gap-2" data-testid="item-sold-by-orders-banner">
                <PackageX size={15} /> Sold: every piece is held by {orders.filter((o) => o.so_no).map((o) => o.so_no).join(", ") || "a sales order"}.
                {" "}The stock leaves when the invoice is issued, and the item goes back on sale if the order is cancelled.
              </div>
            )}
            {!soldOutNow && !it.sold_by_orders && days >= 90 && Number(it.qty) > 0 && (
              <div className="rec-card px-3 py-2 text-sm flex items-center gap-2 bg-amber-50" data-testid="item-stale-banner">
                <Clock size={15} /> Nobody has touched this item in {days} days. If it was sold, mark it sold out.
              </div>
            )}
          </>
        }
        tabs={[
          { id: "details", label: "Details", content: (
            <>
              <DetailSection title="Product" testid="item-details-product" fields={[
                { label: "Product code (SKU)", value: it.sku },
                { label: "Name", value: it.name },
                { label: "Model no", value: it.model_no },
                { label: "Category", value: it.category },
                { label: "Division", value: it.division },
                { label: "Vendor", value: [it.vendor_code, it.vendor].filter(Boolean).join(" · ") },
                { label: "Material / finish", value: it.material_finish },
                { label: "HSN / GST", value: [it.hsn, it.gst_pct != null ? `${it.gst_pct}%` : ""].filter(Boolean).join(" · ") },
              ]} />
              <DetailSection title="Pricing" fields={[
                { label: "MRP", value: inrFull(it.mrp || 0) },
                "cost" in it ? { label: "Landing cost", value: inrFull(it.cost || 0) } : null,
                "margin" in it ? { label: "Margin", value: `${Number(it.margin || 0).toFixed(0)}%` } : null,
                (it.price_tiers || []).length ? { label: "Quantity prices", wide: true,
                  value: it.price_tiers.map((t) => `${t.min_qty}+ @ ${inrFull(t.price)}`).join(" · ") } : null,
              ]} />
              <DetailSection title="Stock" fields={[
                { label: "Quantity (on hand)", value: num(it.qty) },
                { label: "Unit", value: it.unit },
                { label: "Reorder level", value: it.reorder_level ?? "Not watched" },
                { label: "Reorder qty", value: it.reorder_qty },
                it.tally_qty != null ? { label: "Tally closing stock", value: num(it.tally_qty) } : null,
                { label: "Main location", value: it.location },
              ]} />
              <DetailSection title="Size" fields={[
                { label: "Width", value: mm(it.width_mm) }, { label: "Height", value: mm(it.height_mm) },
                { label: "Depth", value: mm(it.depth_mm) }, { label: "On the price tag", value: it.dimensions },
              ]} />
              <DetailSection title="System" fields={[
                { label: "Created", value: fmtDate(it.created_at) },
                { label: "Last modified", value: fmtDate(it.updated_at) },
              ]} />
            </>
          ) },
          { id: "movements", label: "Stock movements", count: ctx?.movement_count, content: <Movements rows={ctx?.movements || []} total={ctx?.movement_count || 0} /> },
          { id: "pictures", label: "Pictures", count: it.picture_count, content: <StockPictures itemId={id} canEdit={canEdit} onChange={() => {}} /> },
        ]}
        side={
          <>
            <RelatedCard title="Held by orders" count={orders.length} icon={ShoppingBag} testid="item-orders">
              {orders.length ? (
                <ul className="divide-y text-sm">
                  {orders.map((o, i) => (
                    <li key={o.sale_id || `held-${i}`} className="py-1.5 flex justify-between gap-2">
                      <span className="truncate">{o.so_no || "A sales order"}{o.customer_name ? ` · ${o.customer_name}` : ""}</span>
                      <span className="font-mono shrink-0">{num(o.qty)}</span>
                    </li>
                  ))}
                </ul>
              ) : <div className="text-sm text-[var(--color-text-muted)]">No open order holds this item.</div>}
            </RelatedCard>
            <RelatedCard title="Bought on" count={(ctx?.purchases || []).length} icon={Truck} testid="item-purchases">
              {(ctx?.purchases || []).length ? (
                <ul className="divide-y text-sm">
                  {ctx.purchases.map((p) => (
                    <li key={p.id} className="py-1.5">
                      <div className="flex justify-between gap-2">
                        <span className="truncate">{p.po_no || "A purchase order"} · received {fmtDate(p.received_on)}</span>
                        <span className="font-mono shrink-0">+{num(p.received)}</span>
                      </div>
                      {p.payment && (
                        <div className="text-xs flex items-center gap-2 mt-0.5" data-testid={`item-po-paid-${p.id}`}>
                          <StageBadge stage={p.payment} />
                          {p.balance > 0 && <span className="text-[var(--color-text-muted)]">{inrFull(p.balance)} still to pay the vendor</span>}
                        </div>
                      )}
                    </li>
                  ))}
                </ul>
              ) : <div className="text-sm text-[var(--color-text-muted)]">Not received on a purchase order in the CRM.</div>}
            </RelatedCard>
            <RelatedCard title="Sold on invoices" count={(ctx?.sales || []).length} icon={Receipt} testid="item-invoices">
              {(ctx?.sales || []).length ? (
                <ul className="divide-y text-sm">
                  {ctx.sales.map((v, i) => (
                    <li key={v.id || `inv-${i}`} className="py-1.5 flex justify-between gap-2">
                      <span className="truncate">{v.invoice_no || "An invoice"}{v.customer_name ? ` · ${v.customer_name}` : ""} · {fmtDate(v.date)}</span>
                      <span className="font-mono shrink-0">−{num(v.qty)}</span>
                    </li>
                  ))}
                </ul>
              ) : <div className="text-sm text-[var(--color-text-muted)]">No issued invoice has taken it out yet.</div>}
            </RelatedCard>
            {(ctx.by_site?.length > 1 || ctx.in_transit > 0) && (
              <RelatedCard title="Stock by site" icon={Warehouse} testid="item-sites-card">
                <ul className="divide-y text-sm">
                  {(ctx.by_site || []).map((s) => (
                    <li key={s.site_id} className="py-1.5 flex justify-between gap-2"><span>{s.name}</span><span className="font-mono">{num(s.qty)}</span></li>
                  ))}
                  {ctx.in_transit > 0 && (
                    <li className="py-1.5 flex justify-between gap-2"><span>On the way between sites</span><span className="font-mono">{num(ctx.in_transit)}</span></li>
                  )}
                </ul>
                <Link to="/stock-transfers" className="text-xs text-[var(--color-brand)] hover:underline">Move stock between sites</Link>
              </RelatedCard>
            )}
            <RelatedCard title="Where it is" count={places.length || undefined} icon={MapPin} testid="item-places-card">
              {places.length ? (
                <ul className="divide-y text-sm">
                  {places.map((p) => (
                    <li key={p.location} className="py-1.5 flex justify-between gap-2"><span>{p.location}</span><span className="font-mono">{num(p.qty)}</span></li>
                  ))}
                </ul>
              ) : <div className="text-sm text-[var(--color-text-muted)] flex items-center gap-1"><Package size={14} /> {it.location || "No location set"}</div>}
            </RelatedCard>
          </>
        }
      />
    </>
  );
}
