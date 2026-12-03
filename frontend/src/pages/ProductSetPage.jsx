import { useCallback, useEffect, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { toast } from "sonner";
import { Pencil, Trash2, ShoppingBag, Package } from "lucide-react";
import RecordPage, { RelatedCard, DetailSection } from "@/components/record/RecordPage";
import StageBadge from "@/components/StageBadge";
import SetForm from "@/components/stock/SetForm";
import { useAuth } from "@/context/AuthContext";
import api from "@/lib/api";
import { fmtDate, fmtDateTime, inrFull } from "@/lib/format";

/**
 * A product set's record page (docs/PRODUCT_SETS_AND_SAMPLES.md "Sets"): highlights (sets free now, price, the
 * piece that runs out first), Pieces with each one's stock, Details and History tabs; Orders carrying it on the side.
 * GET /product-sets/{id}/context.
 */
const num = (v) => (v === null || v === undefined ? "—" : Number(v).toLocaleString("en-IN", { maximumFractionDigits: 3 }));

export default function ProductSetPage() {
  const { id } = useParams();
  const nav = useNavigate();
  const { canDo } = useAuth();
  const [ctx, setCtx] = useState(null);
  const [error, setError] = useState(null);
  const [editing, setEditing] = useState(false);

  const load = useCallback(() => {
    setError(null);
    return api.get(`/product-sets/${id}/context`, { skipCache: true }).then(({ data }) => setCtx(data))
      .catch((e) => setError(e?.response?.status === 404 ? "This set isn't there, or you can't open it." : "Couldn't load this set"));
  }, [id]);
  useEffect(() => { setCtx(null); load(); }, [load]);

  const s = ctx?.set || {};
  const pieces = s.components || [];
  const orders = ctx?.orders || [];
  const short = pieces.filter((c) => (s.short || []).includes(c.sku)).map((c) => c.label || c.name);
  const remove = async () => {
    // eslint-disable-next-line no-alert
    if (!window.confirm(`Delete ${s.sku}? The pieces stay in Stock.`)) return;
    try { await api.delete(`/product-sets/${id}`); toast.success("Set deleted"); nav("/product-sets"); }
    catch (e) { toast.error(e?.response?.data?.detail || "Couldn't delete"); }
  };

  return (
    <>
      {editing && <SetForm initial={s} onClose={() => setEditing(false)} onSaved={() => { setEditing(false); load(); }} />}
      <RecordPage
        objectId="product-sets" objectLabel="Product set" breadcrumb={{ label: "Product Sets", to: "/product-sets" }}
        title={s.name} subtitle={[s.sku, s.configuration, s.category].filter(Boolean).join(" · ")}
        loading={!ctx && !error} error={error} onRetry={load} testid="set-page"
        actions={<>
          {canDo("inventory", "edit") && <button className="btn-ghost text-sm" onClick={() => setEditing(true)} data-testid="set-edit"><Pencil size={14} /> Edit</button>}
          {canDo("inventory", "delete") && <button className="btn-ghost text-sm" onClick={remove}><Trash2 size={14} /> Delete</button>}
        </>}
        highlights={[
          { label: "Status", value: s.status ? <StageBadge stage={s.status} /> : "" },
          { label: "Sets free to sell", value: num(s.available), testid: "set-available" },
          { label: "Sets on hand", value: num(s.on_hand) },
          { label: "Set price", value: inrFull(s.mrp || 0) },
          s.saving ? { label: "Less than the pieces", value: inrFull(s.saving) } : null,
          short.length && pieces.length > 1 ? { label: "Runs out first", value: short.join(", ") } : null,
        ].filter(Boolean)}
        tabs={[
          { id: "pieces", label: "Pieces", count: pieces.length, content: (
            <div className="overflow-x-auto" data-testid="set-pieces-table">
              <table className="w-full text-sm">
                <thead>
                  <tr className="text-[11px] uppercase tracking-wider text-[var(--color-text-muted)] text-left">
                    <th className="py-2 pr-3 font-semibold">Piece</th><th className="py-2 pr-3 font-semibold text-right">In one set</th>
                    <th className="py-2 pr-3 font-semibold text-right">On hand</th><th className="py-2 pr-3 font-semibold text-right">Held by orders</th>
                    <th className="py-2 font-semibold text-right">Free</th>
                  </tr>
                </thead>
                <tbody>
                  {pieces.map((c) => (
                    <tr key={c.sku} className="border-t border-[var(--color-border,#e5e7eb)]">
                      <td className="py-2 pr-3">
                        {c.item_id ? <Link to={`/inventory/${c.item_id}`} className="hover:underline">{c.label || c.name}</Link> : c.label || c.name}
                        <div className="text-xs font-mono text-[var(--color-text-muted)]">{c.sku}</div>
                      </td>
                      <td className="py-2 pr-3 text-right font-mono">{c.qty}</td>
                      <td className="py-2 pr-3 text-right font-mono">{num(c.on_hand)}</td>
                      <td className="py-2 pr-3 text-right font-mono">{num(c.reserved)}</td>
                      <td className={`py-2 text-right font-mono ${(s.short || []).includes(c.sku) ? "font-semibold" : ""}`}>{num(c.available)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          ) },
          { id: "details", label: "Details", content: (
            <>
              <DetailSection title="Set" fields={[
                { label: "Code", value: s.sku }, { label: "Name", value: s.name },
                { label: "Configuration", value: s.configuration }, { label: "Category", value: s.category },
                { label: "Division", value: s.division }, { label: "Material / finish", value: s.material_finish },
                { label: "Size on the tag", value: s.dimensions }, { label: "Description", value: s.description, wide: true },
              ]} />
              <DetailSection title="Pricing (before GST)" fields={[
                { label: "Set price", value: inrFull(s.mrp || 0) }, { label: "Pieces bought one by one", value: inrFull(s.pieces_mrp || 0) },
                "pieces_cost" in s ? { label: "Landing cost of the pieces", value: inrFull(s.pieces_cost || 0) } : null,
              ]} />
              <DetailSection title="System" fields={[
                { label: "Created", value: `${fmtDate(s.created_at)}${s.by_user ? ` by ${s.by_user}` : ""}` },
                { label: "Last modified", value: fmtDate(s.updated_at) },
              ]} />
            </>
          ) },
          { id: "history", label: "History", count: ctx?.history?.length, content: (
            <ul className="divide-y text-sm">
              {(ctx?.history || []).map((h) => (
                <li key={h.id} className="py-2 flex justify-between gap-3"><span>{h.note || h.action}</span>
                  <span className="text-xs text-[var(--color-text-muted)] whitespace-nowrap">{h.by_user} · {fmtDateTime(h.at)}</span></li>
              ))}
            </ul>
          ) },
        ]}
        side={
          <RelatedCard title="Orders" count={orders.length} icon={ShoppingBag} testid="set-orders">
            {orders.length ? (
              <ul className="divide-y text-sm">
                {orders.map((o) => (
                  <li key={o.id} className="py-1.5 flex justify-between gap-2">
                    <span className="truncate">{o.no || "Order"}{o.customer_name ? ` · ${o.customer_name}` : ""}</span>
                    <span className="font-mono shrink-0">×{num(o.qty)}</span>
                  </li>
                ))}
              </ul>
            ) : <div className="text-sm text-[var(--color-text-muted)] flex items-center gap-1"><Package size={14} /> No order carries this set yet.</div>}
          </RelatedCard>
        }
      />
    </>
  );
}
