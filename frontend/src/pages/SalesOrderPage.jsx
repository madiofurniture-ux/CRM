import { useCallback, useEffect, useMemo, useState } from "react";
import { Link, useNavigate, useParams, useSearchParams } from "react-router-dom";
import {
  FileText, IndianRupee, Truck, FolderKanban, UserRound, ClipboardList, Receipt, Factory, Target, FileDown, PencilLine,
  MessageCircle,
} from "lucide-react";
import { toast } from "sonner";
import RecordPage, { RelatedCard, RelatedRecords, DetailSection } from "@/components/record/RecordPage";
import StagePath from "@/components/StagePath";
import StageBadge from "@/components/StageBadge";
import ActivityTimeline from "@/components/ActivityTimeline";
import AttachmentPanel from "@/components/AttachmentPanel";
import RecordPaymentModal from "@/components/RecordPaymentModal";
import AmendOrderDialog from "@/components/AmendOrderDialog";
import WhatsAppComposer from "@/components/WhatsAppComposer";
import ContactRolesCard from "@/components/record/ContactRolesCard";
import GstDetailsCard from "@/components/record/GstDetailsCard";
import PaymentSplitCard from "@/components/record/PaymentSplitCard";
import ReferralShareCard from "@/components/record/ReferralShareCard";
import ExpensesCard from "@/components/finance/ExpensesCard";
import StockSiteCard from "@/components/stock/StockSiteCard";
import { RecordList, Timeline } from "@/components/ContextRecords";
import useWorkflow, { stageErrorMessage } from "@/hooks/useWorkflow";
import { useAuth } from "@/context/AuthContext";
import { useTenantConfig } from "@/context/TenantConfigContext";
import api, { formatApiError } from "@/lib/api";
import { fmtDate, fmtDateTime, inrFull } from "@/lib/format";
import { displayPhone, telHref } from "@/lib/phone";

const STAGES = ["Confirmed", "In Progress", "Delivered", "Completed", "Cancelled"];
const FULFILMENT = {
  awaiting_procurement: "Awaiting procurement", partially_ready: "Partly ready", ready_for_dispatch: "Ready to dispatch",
  dispatched: "Dispatched", installed: "Installed",
};

/** One sales order as a Lightning record page (Salesforce Order; GET /sales/{id}/context): highlights with the money,
 * the order's Path, Order products / Related / Activity / Details tabs, and its customer, quotation, project, contacts
 * and expenses beside. docs/SALES_ORDERS.md. */
export default function SalesOrderPage() {
  const { id } = useParams();
  const nav = useNavigate();
  const { user, canDo, canAccess, hasSpecial } = useAuth();
  const { divisionLabel } = useTenantConfig();
  const wf = useWorkflow("sale", STAGES);
  const canEdit = canDo("sales", "edit");
  // Amending a converted order (docs/SALE_AMENDMENTS.md): Sales edit plus "Amend sales orders" (or "Convert quotations").
  const canAmend = canEdit && (user?.role === "admin" || !!hasSpecial?.("amend_sales") || !!hasSpecial?.("convert_quotes"));
  const [params, setParams] = useSearchParams();
  const [data, setData] = useState(null);
  const [error, setError] = useState(null);
  const [paying, setPaying] = useState(false);
  const [composing, setComposing] = useState(false);
  const [busy, setBusy] = useState(false);
  const amending = params.get("amend") === "1";
  const setAmending = (on) => {
    const next = new URLSearchParams(params);
    if (on) next.set("amend", "1"); else next.delete("amend");
    setParams(next, { replace: true });
  };

  const load = useCallback(() => {
    setError(null);
    return api.get(`/sales/${id}/context`, { skipCache: true })
      .then(({ data }) => setData(data))
      .catch((e) => setError(e?.response?.status === 404 ? "missing" : e?.response?.status === 403 ? "unauthorized" : "error"));
  }, [id]);
  useEffect(() => { setData(null); load(); }, [load]);
  useEffect(() => {
    if (id) api.post("/recent-views", { entity: "sales", record_id: id }).catch(() => {});
  }, [id]);

  const s = data?.sale;
  const m = useMemo(() => data?.money || {}, [data]);
  const r = data?.records || {};
  const challans = data?.challans || [];

  const updateStage = async (stage) => {
    try { await api.put(`/sales/${s.id}`, { stage }); }
    catch (e) { toast.error(stageErrorMessage(e)); throw e; }
    await load();
  };
  const raiseInvoice = async () => {
    if (busy) return;
    setBusy(true);
    try {
      const { data: inv } = await api.post(`/invoices/from-sale/${s.id}`);
      toast.success(`Invoice ${inv.invoice_no} ready`);
      // Straight to the new invoice (the list opens searched for it), not the whole list.
      nav(inv.invoice_no ? `/invoices?q=${encodeURIComponent(inv.invoice_no)}` : "/invoices");
    } catch (e) { toast.error(formatApiError(e.response?.data?.detail) || "Couldn't create the invoice"); }
    finally { setBusy(false); }
  };

  const highlights = useMemo(() => {
    if (!s) return [];
    return [
      { label: "Stage", value: <StageBadge stage={s.stage} />, testid: "so-hl-stage" },
      { label: "Order value", value: inrFull(m.value), testid: "so-hl-value" },
      { label: "Received", value: inrFull(m.paid), testid: "so-hl-paid" },
      { label: "Balance", value: <span className={m.balance > 0 ? "text-[var(--color-danger)] font-semibold" : ""}>{inrFull(m.balance)}</span>, testid: "so-hl-balance" },
      m.to_invoice != null && { label: "Still to invoice", value: inrFull(m.to_invoice), testid: "so-hl-to-invoice" },
      s.delivery_status && { label: "Delivery", value: s.delivery_status, testid: "so-hl-delivery" },
      { label: "Sold by", value: s.by_user },
    ];
  }, [s, m]);

  if (error) {
    const msg = error === "missing" ? "This sales order doesn't exist, or it isn't one you can see"
      : error === "unauthorized" ? "You don't have access to sales orders" : "Couldn't load this sales order";
    return <RecordPage objectId="sales" objectLabel="Sales Order" breadcrumb={{ label: "Sales Register", to: "/sales" }}
                       error={msg} onRetry={error === "error" ? load : undefined} testid="so-page" />;
  }

  const actions = s && (
    <>
      {canAccess("outstanding") && m.balance > 0 && (
        <button type="button" className="lx-btn" onClick={() => setPaying(true)} data-testid="so-record-payment"><IndianRupee size={14} /> Record payment</button>
      )}
      {canAccess("invoice-gen") && (
        <button type="button" className="lx-btn" disabled={busy} onClick={raiseInvoice} data-testid="so-invoice"><FileText size={14} /> Tax invoice</button>
      )}
      {canAmend && (s.line_items || []).length > 0 && String(s.stage || "").toLowerCase() !== "cancelled" && (
        <button type="button" className="lx-btn" onClick={() => setAmending(true)} data-testid="so-amend"><PencilLine size={14} /> Amend order</button>
      )}
      <button type="button" className="lx-btn" onClick={() => setComposing(true)} data-testid="so-whatsapp"><MessageCircle size={14} /> WhatsApp</button>
      <Link to={`/delivery-challans?sale=${s.id}`} className="lx-btn" data-testid="so-challan"><Truck size={14} /> Delivery challan</Link>
      {s.quote_id && <Link to={`/quotes/${s.quote_id}`} className="lx-btn lx-btn-brand" data-testid="so-quote"><FileDown size={14} /> Quotation</Link>}
    </>
  );

  const path = s && (
    <>
      <StagePath wf={wf} value={s.stage} record={s} canEdit={canEdit} onChange={updateStage} />
      {s.fulfilment_status && (
        <p className="text-xs text-[var(--color-text-muted)]" data-testid="so-fulfilment">
          Fulfilment: <span className="font-medium text-[var(--color-text)]">{FULFILMENT[s.fulfilment_status] || s.fulfilment_status}</span>
        </p>
      )}
    </>
  );

  const lines = s?.line_items || [];
  const related = ["invoices", "payments", "purchase_orders", "manufacturer_orders", "tasks"].filter((k) => (r[k] || []).length);
  const relatedCount = related.reduce((n, k) => n + r[k].length, 0) + challans.length;

  const tabs = s ? [
    { id: "lines", label: "Order products", count: lines.length || undefined, content: <LinesTab lines={lines} money={m} /> },
    {
      id: "related", label: "Related", count: relatedCount || undefined,
      content: (
        <div className="space-y-5" data-testid="so-related">
          <section>
            <h3 className="rec-section-title inline-flex items-center gap-1.5"><Truck size={13} /> Delivery challans ({challans.length})</h3>
            <ChallanList rows={challans} saleId={s.id} />
          </section>
          {related.map((k) => (
            <section key={k}>
              <RecordList kind={k} rows={r[k]} testid={`so-${k}`} />
            </section>
          ))}
          {!relatedCount && <p className="text-sm text-[var(--color-text-muted)]">No invoices, payments, purchase orders or challans yet.</p>}
        </div>
      ),
    },
    { id: "activity", label: "Activity", content: <ActivityTimeline entity="sale" record={s} onLogAppended={() => load()} /> },
    { id: "amendments", label: "Amendments", count: s.amendment_count || undefined, content: <AmendmentsTab saleId={s.id} /> },
    {
      id: "details", label: "Details",
      content: (
        <div data-testid="so-details">
          <DetailSection title="Order" fields={[
            { label: "Order no.", value: s.sale_no },
            { label: "Order date", value: fmtDate(s.date) },
            { label: "Stage", value: s.stage },
            { label: divisionLabel || "Division", value: s.division },
            { label: "Customer", value: s.customer },
            { label: "Quotation", value: s.quote_ref },
            { label: "Sold by", value: s.by_user },
            { label: "Architect", value: s.architect_id ? <Link to={`/architects/${s.architect_id}`} className="text-[var(--color-primary)] hover:underline">{s.architect_name || "Open"}</Link> : "" },
            { label: "Remarks", value: s.remarks, wide: true },
          ]} />
          <DetailSection title="Money" fields={[
            { label: "Order value (with GST)", value: inrFull(m.value) },
            { label: "GST in it", value: inrFull(m.tax_total) },
            { label: "Invoiced", value: m.to_invoice == null ? "" : inrFull(m.invoiced) },
            { label: "Received", value: inrFull(m.paid) },
            { label: "Balance", value: inrFull(m.balance) },
          ]} />
          <DetailSection title="System information" fields={[
            { label: "Created", value: fmtDateTime(s.created_at) },
            { label: "Last changed", value: fmtDateTime(s.updated_at) },
          ]} />
        </div>
      ),
    },
    { id: "history", label: "History", content: <Timeline rows={data.timeline} testid="so-timeline" /> },
  ] : [];

  const c = data?.customer;
  const side = s && (
    <>
      <RelatedCard title="Customer" icon={UserRound} testid="so-side-customer">
        {c ? (
          <div className="text-sm py-1">
            <Link to={`/customers/${c.public_id || c.id}`} className="font-medium text-[var(--color-primary)] hover:underline">{c.name}</Link>
            <div className="text-xs text-[var(--color-text-muted)]">{[c.code, c.company].filter(Boolean).join(" · ")}</div>
            {c.phone && <a href={telHref(c.phone, c.phone_country_code)} className="text-xs">{displayPhone(c.phone, c.phone_country_code)}</a>}
          </div>
        ) : <p className="text-sm py-1">{s.customer || "—"}</p>}
      </RelatedCard>
      {(r.quotes || []).length > 0 && <RelatedRecords kind="quotes" rows={r.quotes} icon={FileText} title="Quotation" testid="so-side-quote" />}
      {(r.projects || []).length > 0 && <RelatedRecords kind="projects" rows={r.projects} icon={FolderKanban} title="Project" testid="so-side-project" />}
      {(r.leads || []).length > 0 && <RelatedRecords kind="leads" rows={r.leads} icon={Target} title="Lead" testid="so-side-lead" />}
      <StockSiteCard saleId={s.id} stockSite={data.stock_site} canEdit={canEdit} />
      <GstDetailsCard entity="sale" record={s} taxTotal={m.tax_total} canEdit={canEdit} onSaved={load} testid="so-gst" />
      <PaymentSplitCard saleId={s.id} refreshKey={`${m.paid}-${m.value}`} testid="so-split" />
      <ReferralShareCard entity="sale" id={s.id} refreshKey={`${m.paid}-${m.value}`} testid="so-referral" />
      <ContactRolesCard entity="sale" id={s.id} testid="so-contacts" />
      <ExpensesCard entity="sale" id={s.id} label={[s.sale_no, s.customer].filter(Boolean).join(" · ")} testid="so-expenses" />
      {(r.purchase_orders || []).length > 0 && <RelatedRecords kind="purchase_orders" rows={r.purchase_orders} icon={ClipboardList} testid="so-side-pos" />}
      {(r.manufacturer_orders || []).length > 0 && <RelatedRecords kind="manufacturer_orders" rows={r.manufacturer_orders} icon={Factory} testid="so-side-vos" />}
      {(r.invoices || []).length > 0 && <RelatedRecords kind="invoices" rows={r.invoices} icon={Receipt} testid="so-side-invoices" />}
      <RelatedCard title="Files" icon={FileText} testid="so-side-files">
        <AttachmentPanel entity="sale" itemId={s.id} />
      </RelatedCard>
    </>
  );

  return (
    <>
      <RecordPage
        objectId="sales" objectLabel="Sales Order" breadcrumb={{ label: "Sales Register", to: "/sales" }}
        title={s ? `${s.sale_no}${s.customer ? ` · ${s.customer}` : ""}` : ""} loading={!s}
        subtitle={s ? [s.division, s.date && `Ordered ${fmtDate(s.date)}`, s.quote_ref && `from ${s.quote_ref}`].filter(Boolean).join(" · ") : ""}
        highlights={highlights} actions={actions} path={path} tabs={tabs} side={side} testid="so-page"
      />
      {amending && s && canAmend && (
        <AmendOrderDialog saleId={s.id} onClose={() => setAmending(false)} onSaved={() => { setAmending(false); load(); }} />
      )}
      {composing && s && <WhatsAppComposer recordType="sale" recordId={s.id} onClose={() => setComposing(false)} onSent={load} />}
      {paying && <RecordPaymentModal target={{ kind: "sale", record: s }} onClose={() => setPaying(false)} onSaved={() => { setPaying(false); load(); }} />}
    </>
  );
}

/** The order's lines as sold (Salesforce Order Products): no landing prices, the server leaves those out. */
function LinesTab({ lines, money }) {
  if (!lines.length) return <p className="text-sm text-[var(--color-text-muted)] py-4">This order carries no lines (it was typed in as a total).</p>;
  const amount = (l) => Number(l.amount ?? (Number(l.qty || 0) * Number(l.rate || 0))) || 0;
  return (
    <div className="overflow-x-auto" data-testid="so-lines">
      <table className="w-full text-sm">
        <thead className="text-[11px] text-[var(--color-text-muted)] uppercase tracking-wide">
          <tr><th className="text-left py-1.5">Product</th><th className="text-right py-1.5">Qty</th><th className="text-right py-1.5">Rate</th><th className="text-right py-1.5">Amount</th></tr>
        </thead>
        <tbody>
          {lines.map((l, i) => (
            <tr key={l.id || i} className="border-t border-[var(--color-border)] align-top">
              <td className="py-1.5 pr-2">
                <div className="font-medium">{l.description || l.name || l.product || "Item"}</div>
                <div className="text-xs text-[var(--color-text-muted)]">{[l.sku, l.group, l.size].filter(Boolean).join(" · ")}</div>
              </td>
              <td className="py-1.5 text-right font-mono">{l.qty ?? ""} {l.unit || ""}</td>
              <td className="py-1.5 text-right font-mono">{inrFull(l.rate)}</td>
              <td className="py-1.5 text-right font-mono">{inrFull(amount(l))}</td>
            </tr>
          ))}
        </tbody>
        <tfoot>
          <tr className="border-t-2 border-[var(--color-border)] font-semibold">
            <td className="py-2" colSpan={3}>Order value (GST {inrFull(money.tax_total)} included)</td>
            <td className="py-2 text-right font-mono">{inrFull(money.value)}</td>
          </tr>
        </tfoot>
      </table>
    </div>
  );
}

const TERM_LABELS = { discount: "Discount", discount_pct: "Discount %", transport: "Transport", deal_price: "Deal price",
                      deal_price_basis: "Deal price basis" };

/** Every amendment of the order, newest first (GET /sales/{id}/amendments): who, when, why, the value before and
 * after, and line by line what changed. The order as it was before each one is kept on the server. */
function AmendmentsTab({ saleId }) {
  const [rows, setRows] = useState(null);
  useEffect(() => {
    api.get(`/sales/${saleId}/amendments`, { skipCache: true })
      .then(({ data }) => setRows(Array.isArray(data?.amendments) ? data.amendments : []))
      .catch(() => setRows([]));
  }, [saleId]);
  if (rows === null) return <p className="text-sm text-[var(--color-text-muted)] py-4">Loading…</p>;
  if (!rows.length) {
    return <p className="text-sm text-[var(--color-text-muted)] py-4" data-testid="so-amendments-empty">This order hasn't been amended. Its lines are as converted from the quotation.</p>;
  }
  const fmt = (k, v) => (["description", "unit"].includes(k) ? String(v ?? "") : Number(v || 0).toLocaleString("en-IN"));
  return (
    <ol className="space-y-4" data-testid="so-amendments">
      {rows.map((a) => (
        <li key={a.id} className="border border-[var(--color-border)] rounded-lg p-3">
          <div className="flex flex-wrap justify-between gap-2 text-sm">
            <span className="font-semibold">Amendment {a.amendment_no}</span>
            <span className="text-xs text-[var(--color-text-muted)]">{[a.by, fmtDateTime(a.at)].filter(Boolean).join(" · ")}</span>
          </div>
          <p className="text-sm mt-1">Order value {inrFull(a.before?.value)} → <span className="font-semibold">{inrFull(a.after?.value)}</span></p>
          {a.reason && <p className="text-xs text-[var(--color-text-muted)] mt-0.5">Reason: {a.reason}</p>}
          <ul className="mt-2 text-xs space-y-0.5">
            {(a.changes || []).map((c) => (
              <li key={`${c.kind}-${c.line_id}`}>
                {c.kind === "added" && <>Added <b>{c.label}</b>: {c.after?.qty} × {inrFull(c.after?.rate)}</>}
                {c.kind === "removed" && <>Removed <b>{c.label}</b> (was {c.before?.qty} × {inrFull(c.before?.rate)})</>}
                {c.kind === "changed" && <><b>{c.label}</b>: {Object.entries(c.fields || {}).filter(([k]) => k !== "amount")
                  .map(([k, [from, to]]) => `${k === "description" ? "name" : k} ${fmt(k, from)} → ${fmt(k, to)}`).join(", ")}</>}
              </li>
            ))}
            {Object.entries(a.term_changes || {}).map(([k, [from, to]]) => (
              <li key={k}>{TERM_LABELS[k] || k}: {fmt(k === "deal_price_basis" ? "unit" : k, from)} → {fmt(k === "deal_price_basis" ? "unit" : k, to)}</li>
            ))}
          </ul>
        </li>
      ))}
    </ol>
  );
}

function ChallanList({ rows, saleId }) {
  if (!rows.length) {
    return <p className="text-sm text-[var(--color-text-muted)] py-2">None yet. <Link to={`/delivery-challans?sale=${saleId}`} className="text-[var(--color-primary)] hover:underline">Raise a delivery challan</Link></p>;
  }
  return (
    <ul className="divide-y divide-[var(--color-border)]" data-testid="so-challans">
      {rows.map((c) => (
        <li key={c.id}>
          <Link to={`/delivery-challans?sale=${saleId}`} className="flex justify-between gap-2 py-2 px-1 rounded hover:bg-[var(--color-surface-muted)]">
            <span className="min-w-0">
              <span className="font-mono text-xs font-semibold">{c.dc_no}</span>
              <span className="block text-xs text-[var(--color-text-muted)]">{[fmtDate(c.date), c.vehicle_no, c.received_by && `received by ${c.received_by}`].filter(Boolean).join(" · ")}</span>
            </span>
            <StageBadge stage={c.status} />
          </Link>
        </li>
      ))}
    </ul>
  );
}
