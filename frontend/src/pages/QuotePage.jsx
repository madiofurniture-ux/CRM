import { useCallback, useEffect, useMemo, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import {
  MessageCircle, Pencil, FileDown, GitBranch, ArrowRightCircle, UserRound, Target, FolderKanban, ShoppingBag,
  Receipt, Truck, Paperclip, IndianRupee, GitCompare, DraftingCompass, Star, Copy,
} from "lucide-react";
import RecordPage, { RelatedCard, RelatedRecords, DetailSection } from "@/components/record/RecordPage";
import StagePath from "@/components/StagePath";
import ApprovalBar from "@/components/ApprovalBar";
import ActivityTimeline from "@/components/ActivityTimeline";
import WhatsAppComposer, { QuoteShareLinks } from "@/components/WhatsAppComposer";
import SendBrochureButton from "@/components/SendBrochureButton";
import AttachmentPanel from "@/components/AttachmentPanel";
import PdfPreviewModal from "@/components/PdfPreviewModal";
import { RecordList, Timeline, GROUPS } from "@/components/ContextRecords";
import StageBadge from "@/components/StageBadge";
import VendorQuotesCard from "@/components/procurement/VendorQuotesCard";
import ExpensesCard from "@/components/finance/ExpensesCard";
import { useWhyLost } from "@/components/LostReasonDialog";
import useWorkflow, { stageErrorMessage } from "@/hooks/useWorkflow";
import { useAuth } from "@/context/AuthContext";
import { canOpenOrder } from "@/lib/openOrder";
import { useTenantConfig } from "@/context/TenantConfigContext";
import ContactRolesCard from "@/components/record/ContactRolesCard";
import GstDetailsCard from "@/components/record/GstDetailsCard";
import ReferralShareCard from "@/components/record/ReferralShareCard";
import FinishSelectionsCard from "@/components/finishes/FinishSelectionsCard";
import { quoteGstLabel } from "@/lib/gst";
import ChangeOwnerDialog from "@/components/quotes/ChangeOwnerDialog";
import CopyQuoteDialog, { CopiedFrom } from "@/components/quotes/CopyQuoteDialog";
import QuoteInsight, { HealthPill } from "@/components/quotes/QuoteInsight";
import api, { formatApiError } from "@/lib/api";
import { fmtDate, fmtDateTime, inrFull } from "@/lib/format";
import { toast } from "sonner";
import { displayPhone } from "@/lib/phone";

const DEFAULT_STAGES = ["New", "Qualified", "Quoted", "Negotiation", "Won", "Lost"];
// Linked records the Related tab lists, in this order (each only when there are some).
const RELATED = ["leads", "sales", "projects", "invoices", "purchase_orders"];
const FIELD_LABEL = { description: "Description", sku: "Product code", group: "Room", qty: "Qty", rate: "Rate", discount_pct: "Discount %",
                      w: "Width", h: "Height", amount: "Amount" };
const MONEY = new Set(["rate", "amount"]);
// What the quotation page traces back to (GET /quotes/{id}/context `trace`), in this order.
const TRACE = [["visitors", "Showroom visits"], ["quotes", "Other quotations"], ["sales", "Orders"], ["meets", "Meetings"]];
const REF_KIND = { architect: "Architect", partner: "Referral partner", customer: "Referred by a customer", staff: "Referred by staff", contact: "Referrer" };

/** Where the quotation's architect / referral opens, when the person may open it. */
export const referencePath = (ref) => {
  if (!ref?.openable) return "";
  if (ref.contact_id) return `/contacts/${ref.contact_id}`;
  if (ref.type === "architect") return `/architects?q=${encodeURIComponent(ref.name || "")}`;
  if (ref.type === "customer") return `/customers/${ref.public_id || ref.id}`;
  return "";
};

function ReferenceValue({ refLink, fallback }) {
  if (!refLink) return fallback || "";
  const to = referencePath(refLink);
  const name = refLink.name || fallback || "";
  return (
    <span data-testid="quote-reference">
      {to ? <Link to={to} className="text-[var(--color-primary)] hover:underline">{name}</Link> : name}
      <span className="text-xs text-[var(--color-text-muted)]"> · {REF_KIND[refLink.type] || "Reference"}</span>
    </span>
  );
}

/** Builder quotations (sections, no lines) are edited in the Quote Builder; the rest in the line workspace. */
export const quoteEditPath = (q) => ((q?.sections || []).length ? `/quotes/builder/${q.id}` : `/quotes/ws/${q.id}`);

/** One quotation as a Lightning record page (GET /quotes/{id}/context): highlights, the quote workflow's Path,
 * Line items / Activity / Versions / Details / Related tabs, and the deal's connected records beside. */
export default function QuotePage() {
  const { id } = useParams();
  const nav = useNavigate();
  const { user, canDo, hasSpecial } = useAuth();
  const { divisionLabel } = useTenantConfig();
  const qw = useWorkflow("quote", DEFAULT_STAGES);
  const withWhyLost = useWhyLost();
  const [data, setData] = useState(null);
  const [error, setError] = useState(null);
  const [busy, setBusy] = useState(false);
  const [exporting, setExporting] = useState(0);        // 0 = closed; else the version to open (current = its number)
  const [filesKey, setFilesKey] = useState(0);
  const [composing, setComposing] = useState(false);
  const [sentKey, setSentKey] = useState(0);
  const [changingOwner, setChangingOwner] = useState(false);
  const [copying, setCopying] = useState(false);
  const canEdit = canDo("quotes", "edit");
  const canCreate = canDo("quotes", "create");
  const isAdmin = user?.role === "admin";
  // Convert to sale: an admin, or a Role / permission set with "Convert quotations to sales" (the Sales Manager).
  const canConvert = isAdmin || !!hasSpecial?.("convert_quotes");

  const load = useCallback(() => {
    setError(null);
    return api.get(`/quotes/${id}/context`, { skipCache: true })
      .then(({ data }) => setData(data))
      .catch((e) => setError(e?.response?.status === 404 ? "missing" : e?.response?.status === 403 ? "unauthorized" : "error"));
  }, [id]);
  useEffect(() => { setData(null); load(); }, [load]);

  const q = data?.quote;
  const records = data?.records || {};
  const patchQuote = (patch) => setData((d) => (d ? { ...d, quote: { ...d.quote, ...patch } } : d));

  const updateStage = async (stage) => {
    let res;
    try {
      res = await withWhyLost((extra) => api.put(`/quotes/${q.id}`, { stage, ...extra }));
    } catch (e) {
      toast.error(stageErrorMessage(e));
      throw e;
    }
    if (!res) throw new Error("cancelled");
    await load();
  };

  const pending = q && (q.approval === "pending" || q.approval === "rejected");
  const revise = async () => {
    if (busy || !window.confirm("Start a new revision? Current lines are copied forward.")) return;
    setBusy(true);
    try {
      const { data: r } = await api.post(`/quotes/${q.id}/revise`);
      toast.success(`Now v${r.version}. v${r.version - 1}'s PDF is saved in Files.`);
      setFilesKey((n) => n + 1);
      await load();
    } catch (e) { toast.error(formatApiError(e.response?.data?.detail) || "Couldn't revise"); }
    finally { setBusy(false); }
  };
  // One primary quotation per lead: only it counts in the pipeline (docs/LEAD_TO_CASH.md).
  const makePrimary = async () => {
    if (busy) return;
    setBusy(true);
    try {
      await api.post(`/quotes/${q.id}/make-primary`);
      toast.success(`${q.quote_no} is now the lead's primary quotation`);
      await load();
    } catch (e) { toast.error(formatApiError(e.response?.data?.detail) || "Couldn't make it primary"); }
    finally { setBusy(false); }
  };

  const convert = async () => {
    if (busy) return;
    if (pending) { toast.error("Approve the discount before converting"); return; }
    if (!window.confirm(`Convert ${q.quote_no} to a sale?`)) return;
    setBusy(true);
    try {
      const { data: s } = await api.post(`/convert/quote-to-sale/${q.id}`);
      toast.success(`Sale ${s.sale_no} created`);
      // Straight to the new order (its next steps, advance and payment split, are there) when this person can read it.
      if (await canOpenOrder(api, canDo, s.id)) nav(`/sales/${s.id}`);
      else await load();
    } catch (e) { toast.error(formatApiError(e.response?.data?.detail) || "Couldn't convert"); }
    finally { setBusy(false); }
  };

  const showTab = (tab) => nav({ search: `?tab=${tab}` }, { replace: true });
  const totals = data?.totals || {};
  const deal = data?.deal || {};

  const highlights = useMemo(() => {
    if (!q) return [];
    return [
      { label: "Status", value: <StageBadge stage={q.derived_status || q.stage} wf={qw} />, testid: "quote-hl-status" },
      data?.health && { label: "Deal health", value: <HealthPill health={data.health} />, testid: "quote-hl-health" },
      { label: "Customer", value: q.customer_id && data?.customer
        ? <Link to={`/customers/${data.customer.public_id || q.customer_id}`} className="text-[var(--color-primary)] hover:underline">{q.customer}</Link>
        : q.customer },
      { label: divisionLabel || "Division", value: q.division },
      (data?.reference_link || q.reference) && { label: data?.reference_link?.type === "architect" ? "Architect" : "Architect / Referral",
        value: <ReferenceValue refLink={data?.reference_link} fallback={q.reference} />, testid: "quote-hl-reference" },
      { label: "Grand total", value: inrFull(data?.totals?.grand_total || 0), testid: "quote-hl-total" },
      { label: "Valid until", value: q.valid_until
        ? <span className={q.expired ? "text-[var(--color-danger)] font-semibold" : ""}>{fmtDate(q.valid_until)}{q.expired ? " (expired)" : ""}</span> : "",
        testid: "quote-hl-valid" },
      { label: "Prepared by", value: q.by_user, testid: "quote-hl-owner" },
      { label: "Version", value: `v${q.version || 1}` },
      data?.primary && data.primary.open_on_lead > 1 && { label: "Pipeline", testid: "quote-hl-primary",
        value: data.primary.is_primary ? "Primary quotation" : "Option (not in pipeline)" },
      q.next_follow_up && { label: "Next follow-up", value: fmtDate(q.next_follow_up) },
    ];
  }, [q, data, divisionLabel, qw]);

  if (error) {
    const msg = error === "missing" ? "This quotation doesn't exist, or it isn't one you can see"
      : error === "unauthorized" ? "You don't have access to quotations" : "Couldn't load this quotation";
    return <RecordPage objectId="quotes" objectLabel="Quotation" breadcrumb={{ label: "Quotations", to: "/quotes" }}
                       error={msg} onRetry={error === "error" ? load : undefined} testid="quote-page" />;
  }

  const sale = data?.sale;
  const actions = q && (
    <>
      <button type="button" className="lx-btn" onClick={() => setComposing(true)} data-testid="quote-whatsapp"><MessageCircle size={14} /> WhatsApp</button>
      <button type="button" className="lx-btn" onClick={() => setExporting(q.version || 1)} data-testid="quote-page-pdf"><FileDown size={14} /> Preview / Export</button>
      <SendBrochureButton division={q.division} testid="quote-send-brochure"
                          customer={q.customer_id ? { id: q.customer_id, name: q.customer, phone: q.phone } : undefined}
                          recipient={q.customer_id ? undefined : { recipient_name: q.customer || "", recipient_phone: q.phone || "" }} />
      {canEdit && <button type="button" className="lx-btn" onClick={() => setChangingOwner(true)} data-testid="quote-page-change-owner"><UserRound size={14} /> Change owner</button>}
      {canEdit && !sale && data?.primary && !data.primary.is_primary && data.primary.open_on_lead > 1 && (
        <button type="button" className="lx-btn" disabled={busy} onClick={makePrimary} data-testid="quote-page-make-primary"
                title="Count this quotation in the pipeline instead of the lead's other open one"><Star size={14} /> Make primary</button>
      )}
      {canEdit && <Link to={quoteEditPath(q)} className="lx-btn" data-testid="quote-page-edit"><Pencil size={14} /> Edit lines</Link>}
      {canEdit && !sale && !(q.sections || []).length && <button type="button" className="lx-btn" disabled={busy} onClick={revise} data-testid="quote-page-revise"><GitBranch size={14} /> Revise</button>}
      {canCreate && <button type="button" className="lx-btn" disabled={busy} onClick={() => setCopying(true)} data-testid="quote-page-copy"
                            title="Start a new quotation from this one, for this customer or another"><Copy size={14} /> Copy</button>}
      {sale
        ? <>
            <Link to={`/sales/${sale.id}?amend=1`} className="lx-btn" data-testid="quote-page-amend"
                  title="The quotation stays as offered; changes are made on the order and recorded"><Pencil size={14} /> Amend order</Link>
            <Link to={`/sales/${sale.id}`} className="lx-btn lx-btn-brand" data-testid="quote-page-sale"><ArrowRightCircle size={14} /> Sale {sale.sale_no}</Link>
          </>
        : canConvert && (q.derived_status || q.stage) !== "Lost" && <button type="button" className="lx-btn lx-btn-brand" disabled={busy || pending} onClick={convert} data-testid="quote-page-convert"
                             title={pending ? "Approve the discount first" : undefined}><ArrowRightCircle size={14} /> Convert to sale</button>}
    </>
  );

  const discounts = data?.discounts || {};
  const path = q && (
    <>
      <StagePath wf={qw} value={q.stage} record={q} canEdit={canEdit} onChange={updateStage} />
      <QuoteInsight health={data?.health} nextStep={data?.next_step} readiness={data?.readiness} />
      <ApprovalBar entity="quote" recordId={q.id} />
      {pending && (
        <p className="text-sm rounded border border-[var(--color-warning,#b45309)] bg-[var(--color-warning-soft,#fef3c7)] px-3 py-2" data-testid="quote-page-approval">
          {q.approval === "rejected" ? "The discount was rejected. Change it and save, or ask for approval again." : "The discount needs approval (an admin, or a Role that approves quotations) before this quotation can become a sale."}
          {" "}<Link to={quoteEditPath(q)} className="text-[var(--color-primary)] hover:underline">Open the lines</Link>
        </p>
      )}
      {!sale && !canConvert && !pending && (
        <p className="text-xs text-[var(--color-text-muted)]" data-testid="quote-page-convert-note">Ask an admin to convert this quotation to a sale.</p>
      )}
      {q.lost_reason && (
        <p className="text-sm rounded border border-[var(--color-border)] px-3 py-2" data-testid="quote-lost-reason">
          <span className="font-medium">Lost: {q.lost_reason}</span>
          {q.lost_note && <span className="text-[var(--color-text-muted)]"> — {q.lost_note}</span>}
        </p>
      )}
    </>
  );

  const trace = data?.trace || {};
  const traceKinds = TRACE.filter(([k]) => k in trace);
  const traceCount = traceKinds.reduce((n, [k]) => n + trace[k].length, 0);
  const relatedKinds = RELATED.filter((k) => (records[k] || []).length);
  const relatedCount = relatedKinds.reduce((n, k) => n + records[k].length, 0);
  const versions = data?.version_list || [];

  const tabs = q ? [
    {
      id: "lines", label: "Line items", count: (data.lines || []).length,
      content: <LinesTab data={data} quote={q} canEdit={canEdit} />,
    },
    {
      id: "activity", label: "Activity",
      content: (
        <div className="space-y-5">
          <ActivityTimeline entity="quote" record={q} onLogAppended={(log, rec) => patchQuote({ ...(rec || {}), log })} />
          <QuoteShareLinks quoteId={q.id} refreshKey={sentKey} />
          <div>
            <h3 className="rec-section-title">History</h3>
            <Timeline rows={data.timeline} testid="quote-timeline" />
          </div>
        </div>
      ),
    },
    {
      id: "versions", label: "Versions", count: versions.length > 1 ? versions.length : undefined,
      content: <VersionsTab quote={q} versions={versions} onOpen={(v) => setExporting(v)} />,
    },
    {
      id: "details", label: "Details",
      content: (
        <div data-testid="quote-details">
          <DetailSection title="Quotation" fields={[
            { label: "Quotation no.", value: q.display_no || q.quote_no },
            { label: "Date", value: fmtDate(q.date) },
            { label: "Stage", value: q.stage },
            { label: "Status", value: q.derived_status },
            { label: divisionLabel || "Division", value: q.division },
            { label: "Prepared by", value: (
              <span data-testid="quote-details-owner">
                {q.by_user || "—"}
                {canEdit && <> · <button type="button" className="text-[var(--color-primary)] hover:underline" onClick={() => setChangingOwner(true)}
                                         data-testid="quote-details-change-owner">Change</button></>}
              </span>) },
            { label: "Valid until", value: fmtDate(q.valid_until) },
            { label: "Confidence", value: q.confidence_level },
            { label: "Next follow-up", value: fmtDate(q.next_follow_up) },
            { label: "Architect / Reference", value: <ReferenceValue refLink={data.reference_link} fallback={q.reference} /> },
            { label: "Lost reason", value: [q.lost_reason, q.lost_note].filter(Boolean).join(" — ") },
          ]} />
          <DetailSection title="Customer as issued" fields={[
            { label: "Name", value: q.customer },
            { label: "Phone", value: q.phone },
            { label: "Email", value: q.email },
            { label: "Address", value: q.address, wide: true },
          ]} />
          <DetailSection title="Pricing" testid="quote-details-pricing" fields={[
            { label: "Lines total", value: inrFull(totals.subtotal || 0) },
            { label: "Discount", value: totals.deal_price > 0
                ? `Deal price ${inrFull(totals.deal_price)} ${totals.deal_basis === "excl" ? "excl." : "incl."} GST${totals.discount ? ` (${inrFull(totals.discount)} off, ${totals.deal_discount_pct}%)` : ""}`
                : totals.discount ? `${inrFull(totals.discount)}${totals.discount_pct ? ` (${totals.discount_pct}%)` : ""}` : "" },
            { label: "Saved by line discounts", value: discounts.saved > 0 ? inrFull(discounts.saved) : "" },
            { label: "Transport", value: totals.transport ? inrFull(totals.transport) : "" },
            { label: quoteGstLabel(q.tax_pct), value: inrFull(totals.tax_total || 0) },
            { label: "Grand total", value: inrFull(totals.grand_total || 0) },
            { label: "Discount approval", value: q.approval ? `${q.approval}${q.approved_by ? ` by ${q.approved_by}` : ""}` : "" },
          ]} />
          {data.cost_summary && (
            <DetailSection title="Margin (landing-price holders only)" testid="quote-details-margin" fields={[
              { label: "Cost", value: inrFull(data.cost_summary.cost) },
              { label: "Margin", value: data.cost_summary.lines_costed ? `${inrFull(data.cost_summary.margin)} (${data.cost_summary.margin_pct}%)` : "No line has a cost yet" },
              { label: "Lines costed", value: `${data.cost_summary.lines_costed} of ${data.cost_summary.lines}` },
            ]} />
          )}
          {(data.payment_schedule || []).length > 0 && (
            <DetailSection title="Payment plan" fields={data.payment_schedule.map((s) => ({ label: `${s.label} (${s.pct}%)`, value: inrFull(s.amount) }))} />
          )}
          <DetailSection title="System information" fields={[
            { label: "Created", value: fmtDateTime(q.created_at) },
            { label: "Last changed", value: fmtDateTime(q.updated_at) },
            { label: "Revised", value: fmtDateTime(q.revised_at) },
            ...(data.copied_from ? [{ label: "Copied from", value: <CopiedFrom from={data.copied_from} /> }] : []),
          ]} />
        </div>
      ),
    },
    {
      id: "history", label: "Customer history", count: traceCount || undefined,
      content: (
        <div className="space-y-5" data-testid="quote-trace">
          <p className="text-xs text-[var(--color-text-muted)]">
            {q.customer_id ? "This customer's" : q.phone ? "Records on this phone number:" : "Records under this name and enquiry:"} showroom visits,
            other quotations, orders and meetings{q.architect_id ? ", and meetings with the architect" : ""}.
          </p>
          {traceKinds.map(([k, label]) => (
            <div key={k}>
              <h3 className="rec-section-title">{label} ({trace[k].length})</h3>
              <RecordList kind={k} rows={k === "meets" ? trace[k].map((r) => (r.with_architect ? { ...r, with_person: r.with_person || "With the architect" } : r)) : trace[k]}
                          empty={`No ${label.toLowerCase()} found.`} testid={`quote-trace-${k}`} />
            </div>
          ))}
          {traceKinds.length === 0 && <p className="text-sm text-[var(--color-text-muted)] py-4 text-center">Your access doesn't include visits, orders or meetings.</p>}
        </div>
      ),
    },
    {
      id: "related", label: "Related", count: relatedCount,
      content: (
        <div className="space-y-5" data-testid="quote-related">
          {relatedKinds.length === 0 && (
            <p className="text-sm text-[var(--color-text-muted)] py-4 text-center">Nothing is linked to this quotation yet. Its order, project, invoices and vendor POs appear here once it becomes a sale.</p>
          )}
          {relatedKinds.map((k) => (
            <div key={k}>
              <h3 className="rec-section-title">{GROUPS[k].label} ({records[k].length})</h3>
              <RecordList kind={k} rows={records[k]} testid={`quote-related-${k}`} />
            </div>
          ))}
        </div>
      ),
    },
  ] : [];

  const customer = data?.customer;
  const side = q && (
    <>
      {deal.ordered !== undefined && (
        <RelatedCard title="Deal money" icon={IndianRupee} testid="quote-side-money">
          <dl className="grid grid-cols-2 gap-x-3 gap-y-1 text-sm py-1">
            <dt className="text-[var(--color-text-muted)]">Quoted</dt><dd className="text-right font-medium">{inrFull(deal.quoted)}</dd>
            <dt className="text-[var(--color-text-muted)]">Ordered</dt><dd className="text-right font-medium">{inrFull(deal.ordered)}</dd>
            <dt className="text-[var(--color-text-muted)]">Received</dt><dd className="text-right font-medium">{inrFull(deal.received)}</dd>
            <dt className="text-[var(--color-text-muted)]">Balance</dt>
            <dd className={`text-right font-semibold ${deal.balance > 0 ? "text-[var(--color-danger)]" : ""}`} data-testid="quote-side-balance">{inrFull(deal.balance)}</dd>
          </dl>
        </RelatedCard>
      )}
      {customer && (
        <RelatedCard title="Customer" icon={UserRound} testid="quote-side-customer">
          <Link to={`/customers/${customer.public_id || customer.id}`} className="block rounded px-1 py-1.5 hover:bg-[var(--color-surface-muted)]">
            <div className="text-sm font-medium text-[var(--color-primary)]">{customer.name}{customer.code ? ` · ${customer.code}` : ""}</div>
            <div className="text-xs text-[var(--color-text-muted)]">{[displayPhone(customer.phone, customer.phone_country_code), customer.stage].filter(Boolean).join(" · ")}</div>
          </Link>
        </RelatedCard>
      )}
      <GstDetailsCard entity="quote" record={q} taxTotal={totals.tax_total} canEdit={canEdit} lockedTo={sale} onSaved={load} testid="quote-side-gst" />
      <ContactRolesCard entity="quote" id={q.id} testid="quote-side-contacts" />
      {/map|plaster/i.test(q.division || "") && !sale && (
        <FinishSelectionsCard quoteId={q.id} canApply={canEdit} onApplied={load} testid="quote-side-finishes" />
      )}
      <ReferralShareCard entity="quote" id={q.id} refreshKey={`${totals.grand_total}-${q.architect_id || ""}`} testid="quote-side-referral" />
      {data?.reference_link && (
        <RelatedCard title={data.reference_link.type === "architect" ? "Architect" : "Referred by"} icon={DraftingCompass} testid="quote-side-reference">
          <div className="px-1 py-1.5">
            <div className="text-sm font-medium"><ReferenceValue refLink={data.reference_link} fallback={q.reference} /></div>
            {(data.reference_link.firm || data.reference_link.phone) && (
              <div className="text-xs text-[var(--color-text-muted)]">{[data.reference_link.firm, data.reference_link.phone].filter(Boolean).join(" · ")}</div>
            )}
          </div>
        </RelatedCard>
      )}
      {(records.leads || []).length > 0 && <RelatedRecords kind="leads" rows={records.leads} icon={Target} onViewAll={() => showTab("related")} testid="quote-side-lead" />}
      {(records.sales || []).length > 0 && <RelatedRecords kind="sales" rows={records.sales} icon={ShoppingBag} onViewAll={() => showTab("related")} testid="quote-side-sales" />}
      {(records.projects || []).length > 0 && <RelatedRecords kind="projects" rows={records.projects} icon={FolderKanban} onViewAll={() => showTab("related")} testid="quote-side-projects" />}
      {(records.invoices || []).length > 0 && <RelatedRecords kind="invoices" rows={records.invoices} icon={Receipt} onViewAll={() => showTab("related")} testid="quote-side-invoices" />}
      {(records.purchase_orders || []).length > 0 && <RelatedRecords kind="purchase_orders" rows={records.purchase_orders} icon={Truck} onViewAll={() => showTab("related")} testid="quote-side-pos" />}
      <VendorQuotesCard field="quote_id" id={q.id} testid="quote-side-vendor-quotes" />
      <ExpensesCard entity="quote" id={q.id} label={[q.quote_no, q.customer].filter(Boolean).join(" · ")} testid="quote-side-expenses" />
      <RelatedCard title="Files" icon={Paperclip} testid="quote-side-files">
        <AttachmentPanel key={filesKey} entity="quote" itemId={q.id} />
      </RelatedCard>
    </>
  );

  const current = q?.version || 1;
  return (
    <>
      {exporting > 0 && q && (
        <PdfPreviewModal path={`/quotes/${q.id}/pdf${exporting !== current ? `?version=${exporting}` : ""}`}
                         excelPath={`/quotes/${q.id}/xlsx${exporting !== current ? `?version=${exporting}` : ""}`}
                         filename={`Quotation ${q.display_no || q.quote_no || q.id}${exporting !== current ? ` v${exporting}` : ""}`}
                         saveTo={{ entity_type: "quote", entity_id: q.id, category: "Quotation" }}
                         onSaved={() => setFilesKey((n) => n + 1)} onClose={() => setExporting(0)} />
      )}
      {copying && q && (
        <CopyQuoteDialog quote={q} onClose={() => setCopying(false)}
                         onCopied={(made) => made?.id && nav(`/quotes/${made.id}`)} />
      )}
      {changingOwner && q && (
        <ChangeOwnerDialog quote={q} onClose={() => setChangingOwner(false)}
                           onSaved={(saved) => { patchQuote({ by_user: saved?.by_user ?? "" }); load(); }} />
      )}
      {composing && q && (
        <WhatsAppComposer recordType="quote" recordId={q.id} onClose={() => setComposing(false)}
                          onSent={() => { setSentKey((n) => n + 1); load(); }} />
      )}
      <RecordPage
        objectId="quotes" objectLabel="Quotation" breadcrumb={{ label: "Quotations", to: "/quotes" }}
        title={q ? `${q.display_no || q.quote_no}${q.customer ? ` · ${q.customer}` : ""}` : ""} loading={!q}
        subtitle={q ? [q.date && `Dated ${fmtDate(q.date)}`, (q.version || 1) > 1 && `Version ${q.version}`].filter(Boolean).join(" · ") : ""}
        highlights={highlights} actions={actions} path={path} tabs={tabs} side={side} testid="quote-page"
      />
    </>
  );
}

/** The current version's lines, read-only, grouped by room with subtotals, then the totals. Editing is in the workspace. */
function LinesTab({ data, quote, canEdit }) {
  const lines = data.lines || [];
  const totals = data.totals || {};
  const groups = [];
  const byName = {};
  lines.forEach((l) => {
    const name = String(l.group || "").trim();
    if (!byName[name]) { byName[name] = { name, rows: [] }; groups.push(byName[name]); }
    byName[name].rows.push(l);
  });
  if (!lines.length) {
    return (
      <div className="text-sm text-[var(--color-text-muted)] py-6 text-center" data-testid="quote-lines-empty">
        {(quote.sections || []).length ? "This quotation is built in sections. Open it in the Quote Builder to see them." : "No line items yet."}
        {canEdit && <> <Link to={quoteEditPath(quote)} className="text-[var(--color-primary)] hover:underline">Add them</Link></>}
      </div>
    );
  }
  const subtotal = (rows) => rows.reduce((n, l) => n + (Number(l.amount) || 0), 0);
  return (
    <div data-testid="quote-lines">
      <div className="overflow-x-auto">
        <table className="w-full text-sm">
          <thead className="text-[11px] uppercase tracking-wider text-[var(--color-text-muted)] border-b border-[var(--color-border)]">
            <tr>
              <th className="text-left font-semibold py-2 pr-2">Item</th>
              <th className="text-right font-semibold py-2 px-2">Qty / area</th>
              <th className="text-right font-semibold py-2 px-2">Rate</th>
              <th className="text-right font-semibold py-2 pl-2">Amount</th>
            </tr>
          </thead>
          <tbody>
            {groups.map((g) => [
              g.name && groups.length > 0 && (
                <tr key={`g-${g.name}`} className="bg-[var(--color-surface-muted)]">
                  <td colSpan={3} className="py-1.5 px-1 font-semibold">{g.name}</td>
                  <td className="py-1.5 pl-2 text-right font-semibold">{inrFull(subtotal(g.rows))}</td>
                </tr>
              ),
              ...g.rows.map((l) => (
                <tr key={l.id} className="border-b border-[var(--color-border)] align-top" data-testid={`quote-line-${l.id}`}>
                  <td className="py-2 pr-2">
                    <div className="flex gap-2">
                      {l.image_url && <img src={l.image_url} alt="" className="w-10 h-10 object-cover rounded border border-[var(--color-border)]" />}
                      <div className="min-w-0">
                        <div className="font-medium break-words">{l.description || "—"}</div>
                        <div className="text-xs text-[var(--color-text-muted)]">
                          {[l.sku, l.w && l.h ? `${l.w} × ${l.h}` : "", Number(l.discount_pct) > 0 ? `${l.discount_pct}% off ${inrFull(l.mrp)}` : ""].filter(Boolean).join(" · ")}
                        </div>
                      </div>
                    </div>
                  </td>
                  <td className="py-2 px-2 text-right whitespace-nowrap">{Number(l.sft) > 0 ? `${l.sft} sft` : l.qty}</td>
                  <td className="py-2 px-2 text-right whitespace-nowrap">{inrFull(l.rate || 0)}</td>
                  <td className="py-2 pl-2 text-right whitespace-nowrap font-medium">{inrFull(l.amount || 0)}</td>
                </tr>
              )),
            ])}
          </tbody>
        </table>
      </div>
      <dl className="mt-4 ml-auto max-w-xs text-sm grid grid-cols-2 gap-y-1" data-testid="quote-lines-totals">
        <dt className="text-[var(--color-text-muted)]">Lines total</dt><dd className="text-right">{inrFull(totals.subtotal || 0)}</dd>
        {Number(totals.discount) > 0 && <><dt className="text-[var(--color-text-muted)]">{totals.deal_price > 0 ? "Special discount (deal price)" : "Discount"}</dt><dd className="text-right">− {inrFull(totals.discount)}</dd></>}
        {Number(totals.transport) > 0 && <><dt className="text-[var(--color-text-muted)]">Transport</dt><dd className="text-right">{inrFull(totals.transport)}</dd></>}
        <dt className="text-[var(--color-text-muted)]" data-testid="quote-gst-label">{quoteGstLabel(quote.tax_pct)}</dt><dd className="text-right">{inrFull(totals.tax_total || 0)}</dd>
        {Number(totals.round_off) !== 0 && totals.round_off !== undefined && <><dt className="text-[var(--color-text-muted)]">Round off</dt><dd className="text-right">{inrFull(totals.round_off)}</dd></>}
        <dt className="font-semibold">Grand total</dt><dd className="text-right font-semibold">{inrFull(totals.grand_total || 0)}</dd>
      </dl>
      {canEdit && <div className="mt-3 text-right"><Link to={quoteEditPath(quote)} className="text-sm text-[var(--color-primary)] hover:underline">Edit lines, discounts and GST →</Link></div>}
    </div>
  );
}

/** Every version with its lines' total and PDF, and a compare of any two (GET /quotes/{id}/versions/compare). */
function VersionsTab({ quote, versions, onOpen }) {
  const nums = versions.map((v) => v.version);
  const [older, setOlder] = useState(nums[1] || 0);
  const [newer, setNewer] = useState(nums[0] || 0);
  const [diff, setDiff] = useState(null);
  const [loading, setLoading] = useState(false);
  const runCompare = async () => {
    setLoading(true);
    try {
      const { data } = await api.get(`/quotes/${quote.id}/versions/compare?older=${older}&newer=${newer}`, { skipCache: true });
      setDiff(data);
    } catch (e) { toast.error(formatApiError(e.response?.data?.detail) || "Couldn't compare those versions"); }
    finally { setLoading(false); }
  };
  return (
    <div className="space-y-5" data-testid="quote-versions-tab">
      <ul className="divide-y divide-[var(--color-border)] border border-[var(--color-border)] rounded">
        {versions.map((v) => (
          <li key={v.version} className="flex flex-wrap items-center justify-between gap-2 px-3 py-2" data-testid={`quote-version-${v.version}`}>
            <div>
              <div className="text-sm font-medium">Version {v.version}{v.current ? " (current)" : ""}</div>
              <div className="text-xs text-[var(--color-text-muted)]">
                {[`${v.lines} line${v.lines === 1 ? "" : "s"}`, `lines total ${inrFull(v.lines_total)}`, v.started_at && `started ${fmtDate(v.started_at)}`].filter(Boolean).join(" · ")}
              </div>
            </div>
            <button type="button" className="lx-btn" onClick={() => onOpen(v.version)}><FileDown size={13} /> PDF / Excel</button>
          </li>
        ))}
      </ul>
      {nums.length > 1 ? (
        <div>
          <h3 className="rec-section-title">Compare versions</h3>
          <div className="flex flex-wrap items-center gap-2 text-sm">
            <select value={older} onChange={(e) => setOlder(Number(e.target.value))} className="px-2 py-1 rounded border border-[var(--color-border)] bg-[var(--color-surface)]" aria-label="Older version" data-testid="quote-compare-older">
              {nums.map((n) => <option key={n} value={n}>v{n}</option>)}
            </select>
            <span>to</span>
            <select value={newer} onChange={(e) => setNewer(Number(e.target.value))} className="px-2 py-1 rounded border border-[var(--color-border)] bg-[var(--color-surface)]" aria-label="Newer version" data-testid="quote-compare-newer">
              {nums.map((n) => <option key={n} value={n}>v{n}</option>)}
            </select>
            <button type="button" className="lx-btn" disabled={loading || older === newer} onClick={runCompare} data-testid="quote-compare-run"><GitCompare size={13} /> {loading ? "Comparing…" : "Compare"}</button>
          </div>
          {diff && <VersionDiff diff={diff} />}
        </div>
      ) : (
        <p className="text-sm text-[var(--color-text-muted)]">There is one version. "Revise" keeps this one's PDF and starts the next, and you can then compare them here.</p>
      )}
    </div>
  );
}

function VersionDiff({ diff }) {
  const t = diff.totals || {};
  const up = t.difference > 0;
  const nothing = !diff.added.length && !diff.removed.length && !diff.changed.length;
  return (
    <div className="mt-3 space-y-3" data-testid="quote-compare-result">
      <p className="text-sm">
        Lines total v{diff.older} {inrFull(t.older)} → v{diff.newer} {inrFull(t.newer)}{" "}
        <span className={`font-semibold ${t.difference ? (up ? "text-[var(--color-success,#15803d)]" : "text-[var(--color-danger)]") : ""}`} data-testid="quote-compare-difference">
          ({t.difference ? `${up ? "+" : "−"}${inrFull(Math.abs(t.difference))}` : "no change"})
        </span>
      </p>
      {nothing && <p className="text-sm text-[var(--color-text-muted)]">The lines are the same in both versions.</p>}
      {diff.changed.length > 0 && (
        <DiffList title={`Changed (${diff.changed.length})`} testid="quote-compare-changed" rows={diff.changed.map((c, i) => (
          <li key={i} className="py-1.5">
            <div className="font-medium">{c.after.description || c.before.description}{c.after.group ? <span className="text-xs text-[var(--color-text-muted)]"> · {c.after.group}</span> : null}</div>
            <div className="text-xs text-[var(--color-text-muted)]">
              {c.changes.map((ch) => `${FIELD_LABEL[ch.field] || ch.field}: ${MONEY.has(ch.field) ? inrFull(ch.before) : ch.before || "—"} → ${MONEY.has(ch.field) ? inrFull(ch.after) : ch.after || "—"}`).join(" · ")}
            </div>
          </li>
        ))} />
      )}
      {diff.added.length > 0 && (
        <DiffList title={`Added (${diff.added.length})`} testid="quote-compare-added" rows={diff.added.map((l, i) => (
          <li key={i} className="py-1.5 flex justify-between gap-2"><span>{l.description || l.sku || "—"}{l.group ? <span className="text-xs text-[var(--color-text-muted)]"> · {l.group}</span> : null}</span><span className="whitespace-nowrap">+ {inrFull(l.amount)}</span></li>
        ))} />
      )}
      {diff.removed.length > 0 && (
        <DiffList title={`Removed (${diff.removed.length})`} testid="quote-compare-removed" rows={diff.removed.map((l, i) => (
          <li key={i} className="py-1.5 flex justify-between gap-2 text-[var(--color-text-muted)]"><span className="line-through">{l.description || l.sku || "—"}</span><span className="whitespace-nowrap">− {inrFull(l.amount)}</span></li>
        ))} />
      )}
      {diff.unchanged.length > 0 && <p className="text-xs text-[var(--color-text-muted)]">{diff.unchanged.length} line{diff.unchanged.length === 1 ? "" : "s"} the same in both.</p>}
    </div>
  );
}

function DiffList({ title, rows, testid }) {
  return (
    <div data-testid={testid}>
      <div className="text-xs font-semibold uppercase tracking-wider text-[var(--color-text-muted)]">{title}</div>
      <ul className="divide-y divide-[var(--color-border)] text-sm">{rows}</ul>
    </div>
  );
}
