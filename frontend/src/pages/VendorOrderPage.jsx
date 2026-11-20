import { useCallback, useEffect, useMemo, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { Pencil, Wallet, Trash2, Factory, FolderKanban, UserRound, FileText, ShoppingBag, Truck, Paperclip, IndianRupee, ListOrdered } from "lucide-react";
import { toast } from "sonner";
import RecordPage, { RelatedCard, DetailSection } from "@/components/record/RecordPage";
import StagePath from "@/components/StagePath";
import StageBadge from "@/components/StageBadge";
import ActivityTimeline from "@/components/ActivityTimeline";
import AttachmentPanel from "@/components/AttachmentPanel";
import { Timeline } from "@/components/ContextRecords";
import VendorOrderForm from "@/components/vendorOrders/VendorOrderForm";
import { OrderPaymentDialog, PayVendorDialog } from "@/components/vendorOrders/PaymentDialogs";
import useWorkflow, { stageErrorMessage } from "@/hooks/useWorkflow";
import { useAuth } from "@/context/AuthContext";
import { usePrivacyMode } from "@/context/PrivacyModeContext";
import { useTenantConfig } from "@/context/TenantConfigContext";
import api, { formatApiError } from "@/lib/api";
import { fmtDate, fmtDateTime, inrFull } from "@/lib/format";
import { STATUSES, MODE_LABEL, MASK, money, pct, deliveryNote, SETTLEMENT_TONE, vendorLabel } from "@/lib/vendorOrders";

/** One vendor order as a Lightning record page (GET /manufacturer-orders/{id}/context): highlights, the vendor-order
 * workflow's Path, Money / Activity / Details / History tabs, and its vendor, project, customer, quotation, sales order,
 * PO, the vendor's other open orders and files beside. docs/VENDOR_ORDERS.md. */
export default function VendorOrderPage() {
  const { id } = useParams();
  const nav = useNavigate();
  const { canDo } = useAuth();
  const { isOtherHidden, requestUnlock } = usePrivacyMode();
  const { divisionLabel } = useTenantConfig();
  const wf = useWorkflow("vendor_order", STATUSES);
  const canEdit = canDo("vendor-orders", "edit");
  const canDelete = canDo("vendor-orders", "delete");
  const [data, setData] = useState(null);
  const [error, setError] = useState(null);
  const [editing, setEditing] = useState(false);
  const [paying, setPaying] = useState(false);
  const [payingVendor, setPayingVendor] = useState(false);
  const [preview, setPreview] = useState(false);

  const load = useCallback(() => {
    setError(null);
    return api.get(`/manufacturer-orders/${id}/context?mask_other=${isOtherHidden}`, { skipCache: true })
      .then(({ data }) => setData(data))
      .catch((e) => setError(e?.response?.status === 404 ? "missing" : e?.response?.status === 403 ? "unauthorized" : "error"));
  }, [id, isOtherHidden]);
  useEffect(() => { load(); }, [load]);
  useEffect(() => {
    if (id) api.post("/recent-views", { entity: "manufacturer_orders", record_id: id }).catch(() => {});
  }, [id]);

  const o = data?.order;
  const updateStage = async (status) => {
    try {
      await api.put(`/manufacturer-orders/${o.id}?mask_other=${isOtherHidden}`, { status });
    } catch (e) { toast.error(stageErrorMessage(e)); throw e; }
    await load();
  };
  const remove = async () => {
    if (!window.confirm(`Delete ${o.order_code}? This can't be undone.`)) return;
    try { await api.delete(`/manufacturer-orders/${o.id}`); toast.success("Order deleted"); nav("/manufacturer-orders"); }
    catch (e) { toast.error(formatApiError(e.response?.data?.detail) || "Delete failed"); }
  };

  const highlights = useMemo(() => {
    if (!o) return [];
    const dn = deliveryNote(o);
    return [
      { label: "Status", value: <StageBadge stage={o.status} />, testid: "vo-hl-status" },
      { label: "Vendor", value: vendorLabel(o) },
      { label: "Site", value: o.site_location },
      { label: "Final total", value: money(o.final_total), testid: "vo-hl-final" },
      { label: "Outstanding", value: <span className={o.total_balance_due > 0 ? "text-[var(--color-danger)] font-semibold" : ""}>{money(o.total_balance_due)}</span>, testid: "vo-hl-due" },
      { label: "Settlement", value: o.settlement_status == null ? MASK
        : <span className={`text-xs font-semibold px-1.5 py-0.5 rounded ${SETTLEMENT_TONE[o.settlement_status] || ""}`}>{o.settlement_status}</span>, testid: "vo-hl-settlement" },
      dn && { label: dn.late ? "Delivery (late)" : "Delivery", value: <span className={dn.late ? "text-[var(--color-danger)] font-semibold" : ""}>{dn.text}</span> },
    ];
  }, [o]);

  if (error) {
    const msg = error === "missing" ? "This vendor order doesn't exist, or it isn't one you can see"
      : error === "unauthorized" ? "You don't have access to vendor orders" : "Couldn't load this vendor order";
    return <RecordPage objectId="manufacturer-orders" objectLabel="Vendor Order" breadcrumb={{ label: "Vendor Orders", to: "/manufacturer-orders" }}
      error={msg} onRetry={error === "error" ? load : undefined} testid="vo-page" />;
  }

  const actions = o && (
    <>
      {canEdit && <button type="button" className="lx-btn" onClick={() => setEditing(true)} data-testid="vo-edit"><Pencil size={14} /> Edit</button>}
      {canEdit && !["Quoted", "Cancelled"].includes(o.status) && (
        <button type="button" className="lx-btn lx-btn-brand" onClick={() => setPaying(true)} data-testid="vo-record-payment"><Wallet size={14} /> Record payment</button>
      )}
      {canDelete && <button type="button" className="lx-btn" onClick={remove} data-testid="vo-delete"><Trash2 size={14} /> Delete</button>}
    </>
  );

  const path = o && (
    <>
      <StagePath wf={wf} value={o.status} record={o} canEdit={canEdit} onChange={updateStage} />
      {o.status === "Cancelled" && <p className="text-sm rounded border px-3 py-2">Cancelled: nothing is owed on this order and it is left out of the project's cost.</p>}
    </>
  );

  const payments = o?.payments || [];
  const tabs = o ? [
    {
      id: "money", label: "Money", count: payments.length || undefined,
      content: <MoneyTab o={o} payments={payments} masked={isOtherHidden} onUnlock={requestUnlock} />,
    },
    {
      id: "activity", label: "Activity",
      content: <ActivityTimeline entity="vendor_order" record={o} onLogAppended={() => load()} />,
    },
    {
      id: "details", label: "Details",
      content: (
        <div data-testid="vo-details">
          <DetailSection title="Order" fields={[
            { label: "Order no.", value: o.order_code },
            { label: "Sheet order ID", value: o.import_ref },
            { label: "Order date", value: fmtDate(o.date) },
            { label: "Status", value: o.status },
            { label: divisionLabel || "Division", value: o.division },
            { label: "Vendor", value: vendorLabel(o) },
            { label: "Site", value: o.site_location },
            { label: "Client / party", value: o.client_name },
            { label: "Project / description", value: o.description, wide: true },
            { label: "Quote no", value: o.quote_no },
            { label: "Raised by", value: o.by_user },
          ]} />
          <DetailSection title="Delivery" fields={[
            { label: "Promised", value: fmtDate(o.promised_date) },
            { label: "Delivered", value: fmtDate(o.delivered_date) },
          ]} />
          <DetailSection title="Notes" fields={[{ label: "Notes", value: o.notes, wide: true }]} />
          {o.image_url && (
            <section className="mb-5">
              <h3 className="rec-section-title">Picture</h3>
              <button type="button" onClick={() => setPreview(true)}><img src={o.image_url} alt="Order" className="max-h-40 rounded-lg border" /></button>
            </section>
          )}
          <DetailSection title="System information" fields={[
            { label: "Created", value: fmtDateTime(o.created_at) },
            { label: "Last changed", value: fmtDateTime(o.updated_at) },
          ]} />
        </div>
      ),
    },
    {
      id: "history", label: "History",
      content: <Timeline rows={data.timeline} testid="vo-timeline" />,
    },
  ] : [];

  const side = o && (
    <>
      <RelatedCard title="Vendor" icon={Factory} testid="vo-side-vendor"
        action={canEdit && <button type="button" className="text-xs text-[var(--color-primary)] hover:underline" onClick={() => setPayingVendor(true)} data-testid="vo-side-pay-vendor">Pay vendor</button>}>
        <div className="text-sm py-1">
          <div className="font-medium">{data.vendor?.name || o.vendor_code}</div>
          <div className="text-xs text-[var(--color-text-muted)]">{[data.vendor?.code, data.vendor?.vendor_type, data.vendor?.phone].filter(Boolean).join(" · ")}</div>
        </div>
      </RelatedCard>
      {data.project && <LinkCard title="Project" icon={FolderKanban} to={`/projects/${data.project.id}`} main={data.project.project_no} sub={[data.project.customer, data.project.stage].filter(Boolean).join(" · ")} testid="vo-side-project" />}
      {data.customer && <LinkCard title="Customer" icon={UserRound} to={`/customers/${data.customer.public_id || data.customer.id}`} main={data.customer.name} sub={[data.customer.code, data.customer.phone].filter(Boolean).join(" · ")} testid="vo-side-customer" />}
      {data.quote && <LinkCard title="Quotation" icon={FileText} to={`/quotes/${data.quote.id}`} main={data.quote.display_no || data.quote.quote_no} sub={[data.quote.stage, data.quote.grand_total ? inrFull(data.quote.grand_total) : ""].filter(Boolean).join(" · ")} testid="vo-side-quote" />}
      {data.sale && <LinkCard title="Sales order" icon={ShoppingBag} to={`/sales?q=${encodeURIComponent(data.sale.sale_no || "")}`} main={data.sale.sale_no} sub={[data.sale.stage || data.sale.status, data.sale.value ? inrFull(data.sale.value) : ""].filter(Boolean).join(" · ")} testid="vo-side-sale" />}
      {data.purchase_order && <LinkCard title="Purchase order" icon={Truck} to="/purchase-orders" main={data.purchase_order.po_no} sub={[data.purchase_order.status, data.purchase_order.grand_total ? inrFull(data.purchase_order.grand_total) : ""].filter(Boolean).join(" · ")} testid="vo-side-po" />}
      <RelatedCard title="Other open orders with this vendor" count={data.other_orders.length} icon={ListOrdered} testid="vo-side-others">
        {data.other_orders.length === 0 ? <p className="text-xs text-[var(--color-text-muted)] py-2">None.</p> : (
          <ul className="divide-y divide-[var(--color-border)]">
            {data.other_orders.slice(0, 6).map((x) => (
              <li key={x.id}><Link to={`/manufacturer-orders/${x.id}`} className="flex justify-between gap-2 py-1.5 text-sm hover:bg-[var(--color-surface-muted)] px-1 rounded">
                <span className="min-w-0"><span className="font-mono text-xs font-semibold">{x.order_code}</span> <span className="truncate">{x.site_location}</span>
                  <span className="block text-xs text-[var(--color-text-muted)]">{x.status}</span></span>
                <span className="font-mono text-xs text-right shrink-0">{money(x.total_balance_due)}</span>
              </Link></li>
            ))}
          </ul>
        )}
      </RelatedCard>
      <RelatedCard title="Files" icon={Paperclip} testid="vo-side-files">
        <AttachmentPanel entity="vendor_order" itemId={o.id} />
      </RelatedCard>
    </>
  );

  return (
    <>
      <RecordPage
        objectId="manufacturer-orders" objectLabel="Vendor Order" breadcrumb={{ label: "Vendor Orders", to: "/manufacturer-orders" }}
        title={o ? `${o.order_code}${o.site_location ? ` · ${o.site_location}` : ""}` : ""} loading={!o}
        subtitle={o ? [vendorLabel(o), o.date && `Ordered ${fmtDate(o.date)}`, o.description].filter(Boolean).join(" · ") : ""}
        highlights={highlights} actions={actions} path={path} tabs={tabs} side={side} testid="vo-page"
      />
      {editing && <VendorOrderForm order={o} onClose={() => setEditing(false)} onSaved={() => { setEditing(false); load(); }} />}
      {paying && <OrderPaymentDialog order={o} masked={isOtherHidden} onUnlock={requestUnlock} onClose={() => setPaying(false)} onDone={() => { setPaying(false); load(); }} />}
      {payingVendor && <PayVendorDialog vendors={[{ id: o.vendor_id, label: vendorLabel(o), sub: o.vendor_code }]} defaultVendorId={o.vendor_id}
        masked={isOtherHidden} onClose={() => setPayingVendor(false)} onDone={() => { setPayingVendor(false); load(); }} />}
      {preview && o?.image_url && (
        <div className="fixed inset-0 bg-black/70 z-[60] flex items-center justify-center p-6" onClick={() => setPreview(false)} role="dialog" aria-label="Picture">
          <img src={o.image_url} alt="Order" className="max-h-[90vh] max-w-full rounded-xl" />
        </div>
      )}
    </>
  );
}

function LinkCard({ title, icon, to, main, sub, testid }) {
  return (
    <RelatedCard title={title} icon={icon} testid={testid}>
      <Link to={to} className="block rounded px-1 py-1.5 hover:bg-[var(--color-surface-muted)]">
        <div className="text-sm font-medium text-[var(--color-primary)]">{main}</div>
        {sub && <div className="text-xs text-[var(--color-text-muted)]">{sub}</div>}
      </Link>
    </RelatedCard>
  );
}

/** The tracking sheet's money columns for this order, then each payment. */
function MoneyTab({ o, payments, masked, onUnlock }) {
  const half = o.billing_pct != null && o.billing_pct < 100;
  const rateShare = o.billing_pct == null ? o.tax_rate : Math.round((o.tax_rate || 0) * (o.billing_pct ?? 100)) / 100;
  return (
    <div className="space-y-5" data-testid="vo-money">
      <DetailSection title="Amounts" fields={[
        { label: "Actual (before GST)", value: inrFull(o.actual_amount) },
        { label: `GST ${o.tax_rate ?? 18}% (reference)`, value: inrFull(Math.round((o.actual_amount || 0) * (o.tax_rate || 0)) / 100) },
        { label: "Billing", value: o.billing_pct == null ? (masked ? MASK : "Typed split") : `${o.billing_pct}% billed with GST${half ? ", the rest in cash" : ""}` },
        { label: `Add ${o.billing_pct == null && masked ? "" : `${rateShare}% `}GST`, value: money(o.tax_amount) },
        { label: "Final total", value: money(o.final_total) },
        { label: "Cash part", value: money(o.other_part) },
        { label: "BT part", value: money(o.bank_part) },
      ]} />
      <DetailSection title="Settlement" fields={[
        { label: "Cash due", value: money(o.other_due) },
        { label: "BT due", value: money(o.bank_due) },
        { label: "Paid", value: money(o.total_paid) },
        { label: "Outstanding", value: money(o.total_balance_due) },
        { label: "% settled", value: pct(o.pct_settled) },
        { label: "Settlement", value: o.settlement_status == null ? MASK : o.settlement_status },
      ]} />
      {masked && <p className="text-xs text-[var(--color-text-muted)]">Cash figures are hidden. <button type="button" className="text-blue-600 underline" onClick={onUnlock}>Unlock</button></p>}
      <section>
        <h3 className="rec-section-title inline-flex items-center gap-1.5"><IndianRupee size={13} /> Payments ({payments.length})</h3>
        {payments.length === 0 ? <p className="text-sm text-[var(--color-text-muted)] py-2">{masked ? "Hidden while cash figures are locked." : "No payments yet."}</p> : (
          <table className="w-full text-sm" data-testid="vo-payments">
            <thead className="text-[11px] text-[var(--color-text-muted)]"><tr><th className="text-left py-1">Date</th><th className="text-left py-1">Paid by</th><th className="text-left py-1">Reference</th><th className="text-left py-1">By</th><th className="text-right py-1">Amount</th></tr></thead>
            <tbody>
              {[...payments].sort((a, b) => String(b.date).localeCompare(String(a.date))).map((p) => (
                <tr key={p.id} className="border-t border-[var(--color-border)]">
                  <td className="py-1">{fmtDate(p.date)}</td><td className="py-1">{MODE_LABEL[p.mode] || p.mode}{p.batch_id ? <span className="text-[10px] text-[var(--color-text-muted)]"> · vendor payment</span> : null}</td>
                  <td className="py-1">{p.reference_no || "—"}</td><td className="py-1">{p.by_user}</td><td className="py-1 text-right font-mono">{inrFull(p.amount)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </section>
    </div>
  );
}
