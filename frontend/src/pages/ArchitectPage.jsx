import { useCallback, useEffect, useMemo, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import {
  Phone, MessageCircle, Pencil, CalendarPlus, Sparkles, Footprints, Users, FileText, ShoppingBag, FolderKanban,
  Wallet, ListChecks, Paperclip, Receipt,
} from "lucide-react";
import RecordPage, { RelatedCard, RelatedRecords, DetailSection } from "@/components/record/RecordPage";
import { RecordList, Timeline, GROUPS } from "@/components/ContextRecords";
import StageBadge from "@/components/StageBadge";
import AttachmentPanel from "@/components/AttachmentPanel";
import PersonProfilePanel from "@/components/PersonProfilePanel";
import { waNumber } from "@/components/products/productText";
import { useAuth } from "@/context/AuthContext";
import SendBrochureButton from "@/components/SendBrochureButton";
import api from "@/lib/api";
import { toast } from "sonner";
import { fmtDate, fmtDateTime, inrFull } from "@/lib/format";
import { telHref, displayPhone } from "@/lib/phone";
import { SamplesCard } from "@/components/samples/sampleKit";

const pct = (v) => (v === null || v === undefined ? "—" : `${v}%`);

/** A KPI tile on the Overview tab (a Salesforce dashboard component in miniature). */
function Metric({ label, value, sub, testid }) {
  return (
    <div className="rounded-lg border border-[var(--color-border)] bg-[var(--color-surface)] p-3" data-testid={testid}>
      <div className="text-[11px] uppercase tracking-wide text-[var(--color-text-muted)]">{label}</div>
      <div className="text-lg font-semibold font-mono leading-tight">{value}</div>
      {sub && <div className="text-xs text-[var(--color-text-muted)] mt-0.5">{sub}</div>}
    </div>
  );
}

/** A plain related-list table: column headings, then one row per record. */
function Table({ cols, rows, empty, testid }) {
  if (!rows?.length) return <p className="text-sm text-[var(--color-text-muted)] py-6 text-center" data-testid={`${testid}-empty`}>{empty}</p>;
  return (
    <div className="overflow-x-auto" data-testid={testid}>
      <table className="w-full text-sm">
        <thead>
          <tr className="text-left text-[11px] uppercase tracking-wide text-[var(--color-text-muted)] border-b border-[var(--color-border)]">
            {cols.map((c) => <th key={c.label} className={`py-2 px-2 font-semibold ${c.num ? "text-right" : ""}`}>{c.label}</th>)}
          </tr>
        </thead>
        <tbody className="divide-y divide-[var(--color-border)]">
          {rows.map((r, i) => (
            <tr key={r.id || i} data-testid={`${testid}-row`}>
              {cols.map((c) => <td key={c.label} className={`py-2 px-2 align-top ${c.num ? "text-right font-mono whitespace-nowrap" : ""}`}>{c.cell(r)}</td>)}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

/** One architect / designer as a Lightning record page (GET /architects/{id}/context): what they bring — walk-ins,
 * referred customers, leads, quotations, sales — and their OC (commission) payments. See docs/ARCHITECT_360.md. */
export default function ArchitectPage() {
  const { id } = useParams();
  const nav = useNavigate();
  const { canDo } = useAuth();
  const [data, setData] = useState(null);
  const [error, setError] = useState(null);

  const load = useCallback(() => {
    setError(null);
    return api.get(`/architects/${id}/context`, { skipCache: true })
      .then(({ data }) => setData(data))
      .catch((e) => setError(e?.response?.status === 404 ? "missing" : e?.response?.status === 403 ? "unauthorized" : "error"));
  }, [id]);
  useEffect(() => { setData(null); load(); }, [load]);

  const a = data?.architect;
  const t = useMemo(() => data?.totals || {}, [data]);
  const r = data?.records || {};
  const customers = data?.customers || [];
  const payouts = data?.payouts || [];
  const seePayouts = !!data?.can_see_payouts;
  const canApprove = !!data?.can_approve_payouts;
  const [acting, setActing] = useState("");
  const advance = async (p) => {
    setActing(p.id);
    try {
      await api.patch(`/commission-payouts/${p.id}/approve`, {});
      toast.success(p.status === "Approved" ? "Marked paid" : "OC approved");
      await load();
    } catch (e) {
      toast.error(e?.response?.data?.detail || "Couldn't update this OC payment");
    } finally {
      setActing("");
    }
  };
  const showTab = (tab) => nav({ search: `?tab=${tab}` }, { replace: true });

  const highlights = useMemo(() => {
    if (!a) return [];
    return [
      { label: "Type", value: a.type },
      { label: "Firm", value: a.firm },
      { label: "Phone", value: a.phone ? <a href={telHref(a.phone, a.phone_country_code)} className="text-[var(--color-primary)] hover:underline">{displayPhone(a.phone, a.phone_country_code)}</a> : "" },
      { label: "Relationship owner", value: a.assigned_to },
      { label: "Walk-ins", value: t.walkins ?? 0, testid: "arch-hl-walkins" },
      { label: "Leads", value: t.leads ?? 0, testid: "arch-hl-leads" },
      { label: "Quoted", value: inrFull(t.quoted_value), testid: "arch-hl-quoted" },
      { label: "Sales", value: inrFull(t.sales_value), testid: "arch-hl-sales" },
      seePayouts && { label: "OC pending", value: inrFull(t.oc_pending), testid: "arch-hl-oc" },
    ];
  }, [a, t, seePayouts]);

  if (error) {
    const msg = error === "missing" ? "This architect doesn't exist (it may have been deleted)"
      : error === "unauthorized" ? "You don't have access to architects" : "Couldn't load this architect";
    return <RecordPage objectId="architects" objectLabel="Architect" breadcrumb={{ label: "Architects", to: "/architects" }}
                       error={msg} onRetry={error === "error" ? load : undefined} testid="architect-page" />;
  }

  const wa = a?.phone ? waNumber(a.phone, a.phone_country_code || "+91") : "";
  const actions = a && (
    <>
      {a.phone && <a href={telHref(a.phone, a.phone_country_code)} className="lx-btn" data-testid="arch-call"><Phone size={14} /> Call</a>}
      {wa && <a href={`https://wa.me/${wa}`} target="_blank" rel="noreferrer" className="lx-btn" data-testid="arch-whatsapp"><MessageCircle size={14} /> WhatsApp</a>}
      <SendBrochureButton architect={{ id: a.id, name: a.name }} testid="arch-send-brochure" />
      {canDo("architects", "edit") && <Link to={`/architects?edit=${a.id}`} className="lx-btn" data-testid="arch-page-edit"><Pencil size={14} /> Edit</Link>}
      {canDo("meetplan", "create") && <button type="button" className="lx-btn" onClick={() => nav(`/meets?new=1&architect_id=${a.id}`)} data-testid="arch-page-meet"><CalendarPlus size={14} /> New meeting</button>}
    </>
  );

  const walkinCols = [
    { label: "Date", cell: (v) => fmtDate(v.date) },
    { label: "Visitor", cell: (v) => v.name },
    { label: "Type", cell: (v) => <span className="text-xs px-1.5 py-0.5 rounded bg-[var(--color-surface-muted)]">{v.walkin_type}</span> },
    { label: "Requirement", cell: (v) => [((v.divisions || []).join(", ") || v.division), v.requirement].filter(Boolean).join(" · ") },
    { label: "Lead", cell: (v) => (v.converted_lead_id ? <Link to={`/leads/${v.converted_lead_id}`} className="text-[var(--color-primary)] hover:underline">Open lead</Link> : "") },
  ];
  const customerCols = [
    { label: "Customer", cell: (c) => (c.id
      ? <Link to={`/customers/${c.public_id || c.id}`} className="text-[var(--color-primary)] hover:underline font-medium">{c.name}</Link>
      : <span className="font-medium">{c.name}</span>) },
    { label: "Phone", cell: (c) => c.phone },
    { label: "First", cell: (c) => fmtDate(c.first_date) },
    { label: "Walk-ins", num: true, cell: (c) => c.walkins },
    { label: "Leads", num: true, cell: (c) => c.leads },
    { label: "Quoted", num: true, cell: (c) => (c.quoted_value ? inrFull(c.quoted_value) : "") },
    { label: "Sales", num: true, cell: (c) => (c.sales_value ? inrFull(c.sales_value) : "") },
  ];
  // One row per OC payment, with the order it is for: what the customer has paid so far, the share due on that money
  // and what can be paid out now (docs/REFERRAL_SHARE.md). Same figures as Incentives > Referral shares.
  const payoutCols = [
    { label: "Order", cell: (p) => (p.sale_id
      ? <Link to={`/sales/${p.sale_id}`} className="text-[var(--color-primary)] hover:underline">{p.sale_no || "Order"}</Link>
      : (p.period || fmtDate(p.created_at))) },
    { label: "Customer", cell: (p) => p.customer || "" },
    { label: "Division", cell: (p) => p.division },
    { label: "Rate", num: true, cell: (p) => [p.rate_pct ? `${p.rate_pct}%` : "", p.flat_amount ? `+ ${inrFull(p.flat_amount)}` : ""].filter(Boolean).join(" ") },
    { label: "On", num: true, cell: (p) => (p.base_amount
      ? <span title={p.base_kind === "before_gst" ? "Order value before GST" : "Order value with GST"}>{inrFull(p.base_amount)}{p.base_kind === "before_gst" ? "" : " incl. GST"}</span>
      : "") },
    { label: "OC amount", num: true, cell: (p) => inrFull(p.commission_amount) },
    { label: "Customer paid", num: true, cell: (p) => (p.value ? `${inrFull(p.collected)} of ${inrFull(p.value)}` : "") },
    { label: "Due so far", num: true, cell: (p) => inrFull(p.due_so_far) },
    { label: "Payable now", num: true, cell: (p) => inrFull(p.payable_now) },
    { label: "Status", cell: (p) => <StageBadge stage={p.status} /> },
    { label: "Paid on", cell: (p) => fmtDate(p.paid_at) },
    canApprove && { label: "", cell: (p) => (p.status === "Earned" || p.status === "Approved" ? (
      <button type="button" className="lx-btn !py-0.5 !px-2 text-xs" disabled={acting === p.id} onClick={() => advance(p)}
              data-testid={`arch-oc-advance-${p.id}`}>
        {p.status === "Earned" ? "Approve" : "Mark paid"}
      </button>) : "") },
  ].filter(Boolean);
  const divisionCols = [
    { label: "Division", cell: (d) => d.division },
    { label: "Walk-ins", num: true, cell: (d) => d.walkins },
    { label: "Leads", num: true, cell: (d) => d.leads },
    { label: "Quotations", num: true, cell: (d) => d.quotes },
    { label: "Quoted", num: true, cell: (d) => inrFull(d.quoted_value) },
    { label: "Orders", num: true, cell: (d) => d.orders },
    { label: "Sales", num: true, cell: (d) => inrFull(d.sales_value) },
  ];

  const list = (kind, label) => (r[kind] ? (
    <div key={kind}>
      <h3 className="rec-section-title">{label || GROUPS[kind].label} ({r[kind].length})</h3>
      <RecordList kind={kind} rows={r[kind]} testid={`arch-${kind}`} />
    </div>
  ) : null);

  const tabs = a ? [
    {
      id: "overview", label: "Overview",
      content: (
        <div className="space-y-5" data-testid="arch-overview">
          <section>
            <h3 className="rec-section-title">Footfall</h3>
            <div className="grid grid-cols-2 sm:grid-cols-4 gap-3">
              <Metric label="Walk-ins" value={t.walkins ?? 0} sub={`${t.customer_walkins ?? 0} with customers`} testid="arch-kpi-walkins" />
              {(t.walkins_by_type || []).map((w) => <Metric key={w.type} label={w.type} value={w.count} />)}
            </div>
          </section>
          <section>
            <h3 className="rec-section-title">Business brought in</h3>
            <div className="grid grid-cols-2 sm:grid-cols-4 gap-3">
              <Metric label="Referred customers" value={t.referred_customers ?? 0} testid="arch-kpi-customers" />
              <Metric label="Leads" value={t.leads ?? 0} sub={`${t.leads_open ?? 0} open · ${t.leads_won ?? 0} won · ${t.leads_lost ?? 0} lost`} testid="arch-kpi-leads" />
              <Metric label="Quotations" value={t.quotes ?? 0} sub={`${inrFull(t.quoted_value)} quoted · ${inrFull(t.quotes_open_value)} open`} testid="arch-kpi-quotes" />
              <Metric label="Sales" value={inrFull(t.sales_value)} sub={`${t.orders ?? 0} orders · avg ${inrFull(t.avg_order_value)}`} testid="arch-kpi-sales" />
              <Metric label="Received" value={inrFull(t.received)} sub={`Balance ${inrFull(t.balance)}`} testid="arch-kpi-received" />
              <Metric label="Projects" value={t.projects ?? 0} />
              <Metric label="Walk-in → lead" value={pct(t.walkin_to_lead_pct)} sub="customer walk-ins that became leads" />
              <Metric label="Lead → order" value={pct(t.lead_to_order_pct)} sub={`quotation win rate ${pct(t.quote_win_pct)}`} testid="arch-kpi-conversion" />
            </div>
          </section>
          {seePayouts && (
            <section>
              <h3 className="rec-section-title">OC payments</h3>
              <div className="grid grid-cols-2 sm:grid-cols-4 gap-3">
                <Metric label="OC agreed" value={inrFull(t.oc_earned)} sub={`${t.oc_count ?? 0} orders`} testid="arch-kpi-oc-earned" />
                <Metric label="Due so far" value={inrFull(t.oc_due_so_far)} sub="on money customers have paid" testid="arch-kpi-oc-due" />
                <Metric label="OC paid" value={inrFull(t.oc_paid)} testid="arch-kpi-oc-paid" />
                <Metric label="Payable now" value={inrFull(t.oc_payable_now)} sub={`${inrFull(t.oc_pending)} not paid yet`} testid="arch-kpi-oc-pending" />
              </div>
            </section>
          )}
          <section>
            <h3 className="rec-section-title">By division</h3>
            <Table cols={divisionCols} rows={data.by_division} empty="No business from this architect yet." testid="arch-by-division" />
          </section>
          <p className="text-xs text-[var(--color-text-muted)]">
            {t.first_business ? `Business since ${fmtDate(t.first_business)}, latest ${fmtDate(t.last_business)}.` : "No walk-ins, leads or quotations linked to this architect yet."}
            {" "}Counts cover the records you can open.
          </p>
        </div>
      ),
    },
    r.visitors && { id: "walkins", label: "Walk-ins", count: r.visitors.length,
      content: <Table cols={walkinCols} rows={r.visitors} empty="No walk-ins linked to this architect yet." testid="arch-walkins" /> },
    { id: "customers", label: "Customers", count: customers.length,
      content: <Table cols={customerCols} rows={customers} empty="No referred customers yet." testid="arch-customers" /> },
    (r.leads || r.quotes) && { id: "pipeline", label: "Leads & quotations", count: (r.leads || []).length + (r.quotes || []).length,
      content: <div className="space-y-5">{list("leads", "Leads")}{list("quotes")}</div> },
    (r.sales || r.invoices || r.payments) && { id: "sales", label: "Sales", count: (r.sales || []).length,
      content: <div className="space-y-5">{list("sales")}{list("invoices")}{list("payments", "Customer payments")}{list("projects")}</div> },
    seePayouts && { id: "oc", label: "OC payments", count: payouts.length,
      content: <Table cols={payoutCols} rows={payouts} empty="No OC payments for this architect yet." testid="arch-oc" /> },
    {
      id: "details", label: "Details",
      content: (
        <div data-testid="arch-details">
          <DetailSection title="Architect information" fields={[
            { label: "Name", value: a.name }, { label: "Firm", value: a.firm }, { label: "Type", value: a.type },
            { label: "Location", value: a.location }, { label: "Relationship owner", value: a.assigned_to },
            { label: "Visited the store", value: a.visited ? "Yes" : "" }, { label: "Last contact", value: fmtDate(a.last_contact) },
          ]} />
          <DetailSection title="Contact" fields={[
            { label: "Phone", value: displayPhone(a.phone, a.phone_country_code) },
            { label: "Email", value: a.email },
            { label: "Other contacts", wide: true, value: (a.alternate_contacts || []).map((c) => [c.name, c.phone].filter(Boolean).join(" · ")).join("; ") },
            { label: "Remarks", wide: true, value: a.remarks },
          ]} />
          <DetailSection title="Personal">
            <PersonProfilePanel kind="architect" id={a.id} name={a.name} canEdit={canDo("architects", "edit")} testid="arch-page-profile" />
          </DetailSection>
          <DetailSection title="System information" fields={[
            { label: "Created", value: fmtDateTime(a.created_at) }, { label: "Last changed", value: fmtDateTime(a.updated_at) },
          ]} />
        </div>
      ),
    },
    {
      id: "history", label: "History",
      content: (
        <div className="space-y-5">
          {list("meets")}{list("tasks")}
          <div><h3 className="rec-section-title">History</h3><Timeline rows={data.timeline} testid="arch-timeline" /></div>
        </div>
      ),
    },
  ].filter(Boolean) : [];

  const side = a && (
    <>
      <RelatedCard title="Referred customers" count={customers.length} icon={Users} testid="arch-side-customers"
                   viewAll={customers.length > 4 ? <button type="button" className="text-xs text-[var(--color-primary)] hover:underline" onClick={() => showTab("customers")}>View all</button> : null}>
        {customers.length === 0 ? <p className="text-sm text-[var(--color-text-muted)] py-3 text-center">None yet.</p> : (
          <div className="divide-y divide-[var(--color-border)]">
            {customers.slice(0, 4).map((c, i) => (
              <div key={c.id || i} className="py-2 px-1 flex items-center justify-between gap-2">
                <div className="min-w-0">
                  {c.id ? <Link to={`/customers/${c.public_id || c.id}`} className="text-sm font-medium text-[var(--color-primary)] hover:underline truncate block">{c.name}</Link>
                    : <span className="text-sm font-medium truncate block">{c.name}</span>}
                  <div className="text-xs text-[var(--color-text-muted)] truncate">{[displayPhone(c.phone, c.phone_country_code), c.first_date && `since ${fmtDate(c.first_date)}`].filter(Boolean).join(" · ")}</div>
                </div>
                {c.sales_value ? <span className="text-sm font-mono shrink-0">{inrFull(c.sales_value)}</span> : null}
              </div>
            ))}
          </div>
        )}
      </RelatedCard>
      {r.leads && <RelatedRecords kind="leads" title="Leads" rows={r.leads} icon={Sparkles} onViewAll={() => showTab("pipeline")} testid="arch-side-leads" />}
      {r.quotes && <RelatedRecords kind="quotes" rows={r.quotes} icon={FileText} onViewAll={() => showTab("pipeline")} testid="arch-side-quotes" />}
      {(r.sales || []).length > 0 && <RelatedRecords kind="sales" rows={r.sales} icon={ShoppingBag} onViewAll={() => showTab("sales")} testid="arch-side-sales" />}
      {(r.projects || []).length > 0 && <RelatedRecords kind="projects" rows={r.projects} icon={FolderKanban} onViewAll={() => showTab("sales")} testid="arch-side-projects" />}
      {a?.id && <SamplesCard refType="architect" refId={a.id} name={a.name} testid="arch-side-samples" />}
      {seePayouts && (
        <RelatedCard title="OC payments" count={payouts.length} icon={Wallet} testid="arch-side-oc"
                     viewAll={payouts.length ? <button type="button" className="text-xs text-[var(--color-primary)] hover:underline" onClick={() => showTab("oc")}>View all</button> : null}>
          <dl className="grid grid-cols-3 gap-2 text-center py-1">
            {[["Earned", t.oc_earned], ["Paid", t.oc_paid], ["Pending", t.oc_pending]].map(([k, v]) => (
              <div key={k}><dt className="text-[11px] text-[var(--color-text-muted)]">{k}</dt><dd className="text-sm font-mono font-semibold">{inrFull(v)}</dd></div>
            ))}
          </dl>
        </RelatedCard>
      )}
      {(r.visitors || []).length > 0 && (
        <RelatedCard title="Latest walk-ins" count={r.visitors.length} icon={Footprints} testid="arch-side-walkins"
                     viewAll={<button type="button" className="text-xs text-[var(--color-primary)] hover:underline" onClick={() => showTab("walkins")}>View all</button>}>
          <div className="divide-y divide-[var(--color-border)]">
            {r.visitors.slice(0, 4).map((v) => (
              <div key={v.id} className="py-2 px-1">
                <div className="text-sm font-medium truncate">{v.name}</div>
                <div className="text-xs text-[var(--color-text-muted)]">{fmtDate(v.date)} · {v.walkin_type}</div>
              </div>
            ))}
          </div>
        </RelatedCard>
      )}
      {((r.tasks || []).length > 0 || (r.meets || []).length > 0) && (
        <RelatedCard title="Meetings & tasks" count={(r.tasks || []).length + (r.meets || []).length} icon={ListChecks} testid="arch-side-activity"
                     viewAll={<button type="button" className="text-xs text-[var(--color-primary)] hover:underline" onClick={() => showTab("history")}>View all</button>}>
          <RecordList kind={(r.meets || []).length ? "meets" : "tasks"} rows={((r.meets || []).length ? r.meets : r.tasks).slice(0, 3)} testid="arch-side-activity-list" />
        </RelatedCard>
      )}
      {(r.invoices || []).length > 0 && <RelatedRecords kind="invoices" rows={r.invoices} icon={Receipt} onViewAll={() => showTab("sales")} testid="arch-side-invoices" />}
      <RelatedCard title="Files" icon={Paperclip} testid="arch-side-files">
        <AttachmentPanel entity="architect" itemId={a.id} />
      </RelatedCard>
    </>
  );

  return (
    <RecordPage
      objectId="architects" objectLabel={a?.type || "Architect"} breadcrumb={{ label: "Architects", to: "/architects" }}
      title={a?.name || ""} loading={!a}
      subtitle={a ? [a.firm, a.location].filter(Boolean).join(" · ") : ""}
      highlights={highlights} actions={actions} tabs={tabs} side={side} testid="architect-page"
    />
  );
}
