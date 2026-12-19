import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import {
  Phone, MessageCircle, Pencil, FilePlus2, FolderPlus, FileText, FolderKanban, Paperclip, UserRound, Footprints,
  ShoppingBag, PhoneCall, Sparkles,
} from "lucide-react";
import RecordPage, { RelatedCard, RelatedRecords, DetailSection } from "@/components/record/RecordPage";
import StagePath from "@/components/StagePath";
import ApprovalBar from "@/components/ApprovalBar";
import ActivityTimeline from "@/components/ActivityTimeline";
import WhatsAppComposer from "@/components/WhatsAppComposer";
import RemarksTimeline from "@/components/RemarksTimeline";
import AttachmentPanel from "@/components/AttachmentPanel";
import ShortlistPanel from "@/components/products/ShortlistPanel";
import { RecordList, Timeline, GROUPS } from "@/components/ContextRecords";
import StageBadge from "@/components/StageBadge";
import VendorQuotesCard from "@/components/procurement/VendorQuotesCard";
import ExpensesCard from "@/components/finance/ExpensesCard";
import ContactRolesCard from "@/components/record/ContactRolesCard";
import OpportunitiesCard from "@/components/record/OpportunitiesCard";
import { SamplesCard } from "@/components/samples/sampleKit";
import { divisionsOf } from "@/components/DivisionPicker";
import { useWhyLost } from "@/components/LostReasonDialog";
import useWorkflow, { stageErrorMessage } from "@/hooks/useWorkflow";
import useCustomFields from "@/hooks/useCustomFields";
import { useAuth } from "@/context/AuthContext";
import { useTenantConfig } from "@/context/TenantConfigContext";
import api, { formatApiError } from "@/lib/api";
import { fmtDate, fmtDateTime, inrFull, todayIST } from "@/lib/format";
import { toast } from "sonner";
import { telHref, displayPhone } from "@/lib/phone";
import { LeadScoreCard, LeadScoreChip } from "@/components/LeadScore";
import QuoteDraftDialog from "@/components/QuoteDraftDialog";

const DEFAULT_STAGES = ["New", "Contacted", "Qualified", "Quoted", "Negotiation", "Won", "Lost"];
// Linked records the Related tab lists, in this order (each only when there are some).
const RELATED = ["quotes", "sales", "projects", "invoices", "purchase_orders", "tasks", "calls", "visitors"];

export const leadTitle = (l) => {
  const name = String(l?.name || "").trim();
  const location = String(l?.location || "").trim();
  return location ? `${name} - ${location}` : name;
};

/** One lead as a Lightning record page (GET /leads/{id}/context): highlights,
 * the lead workflow's Path, Activity / Details / Related tabs, related lists beside. */
export default function LeadPage() {
  const { id } = useParams();
  const nav = useNavigate();
  const { user, canDo } = useAuth();
  const { divisionLabel } = useTenantConfig();
  const lw = useWorkflow("lead", DEFAULT_STAGES);
  const withWhyLost = useWhyLost();
  const { defs: customDefs } = useCustomFields("lead");
  const [data, setData] = useState(null);
  const [error, setError] = useState(null);
  const [converting, setConverting] = useState("");
  const [composing, setComposing] = useState(false);
  const [drafting, setDrafting] = useState(false);
  const canEdit = canDo("leads", "edit");
  // As the server asks: a quotation needs Leads edit + Quotations create; a project Leads edit + Projects create.
  const canQuote = canEdit && canDo("quotes", "create");
  const canProject = canEdit && canDo("projects", "create");

  const load = useCallback(() => {
    setError(null);
    return api.get(`/leads/${id}/context`, { skipCache: true })
      .then(({ data }) => setData(data))
      .catch((e) => setError(e?.response?.status === 404 ? "missing" : e?.response?.status === 403 ? "unauthorized" : "error"));
  }, [id]);
  useEffect(() => { setData(null); load(); }, [load]);

  const lead = data?.lead;
  // Opening the lead page puts the lead at the top of Leads → "Recently viewed" (docs/LIST_VIEWS.md).
  const viewedId = lead?.id;
  useEffect(() => {
    if (!viewedId) return;
    try { Promise.resolve(api.post("/recent-views", { entity: "leads", record_id: viewedId })).catch(() => {}); } catch { /* a convenience only */ }
  }, [viewedId]);
  const records = data?.records || {};
  const patchLead = (patch) => setData((d) => (d ? { ...d, lead: { ...d.lead, ...patch } } : d));

  // Same save as the Leads list: the server checks the workflow's gates; moving to Lost asks why first.
  const updateStage = async (stage) => {
    let res;
    try {
      res = await withWhyLost((extra) => api.put(`/leads/${lead.id}`, { stage, ...extra }));
    } catch (e) {
      toast.error(stageErrorMessage(e));
      throw e;
    }
    if (!res) throw new Error("cancelled");
    const d = res.data;
    patchLead({ stage: d.stage, stage_history: d.stage_history, stage_entered_at: d.stage_entered_at,
                lost_reason: d.lost_reason, lost_note: d.lost_note });
  };

  const convert = async (kind) => {
    if (converting) return;
    setConverting(kind);
    try {
      if (kind === "quote") {
        const { data: q } = await api.post(`/convert/lead-to-quote/${lead.id}`);
        toast.success(`Quotation ${q.quote_no || ""} created`);
        nav(q.id ? `/quotes/ws/${q.id}` : "/quotes");
      } else {
        const { data: p } = await api.post(`/leads/${lead.id}/start-project`);
        toast.success(`Project ${p.project_no} ready`);
        nav(`/projects/${p.id}`);
      }
    } catch (e) {
      toast.error(formatApiError(e.response?.data?.detail) || "Conversion failed");
    } finally {
      setConverting("");
    }
  };

  // A remark is appended to the lead's history; the server stamps who wrote it and when. Remarks save one after
  // another, each on top of the history the last save returned, so a second remark typed quickly never drops the first.
  const remarkChain = useRef(Promise.resolve());
  const remarkHistory = useRef(null);
  useEffect(() => { remarkHistory.current = null; }, [id]);
  const addRemark = (entry) => {
    remarkChain.current = remarkChain.current.then(async () => {
      const base = remarkHistory.current || lead.remarks_history || [];
      const history = [...base, { id: entry.id, text: entry.text }];
      try {
        const { data: saved } = await api.put(`/leads/${lead.id}`, { remarks_history: history });
        remarkHistory.current = saved.remarks_history || history;
        patchLead({ remarks_history: remarkHistory.current });
      } catch (e) {
        toast.error(formatApiError(e.response?.data?.detail) || "Couldn't add the remark");
      }
    });
    return remarkChain.current;
  };

  const showTab = (tab) => nav({ search: `?tab=${tab}` }, { replace: true });

  const highlights = useMemo(() => {
    if (!lead) return [];
    const overdue = lead.follow_up_date && lead.follow_up_date < todayIST() && !lw.stageOf(lead.stage)?.terminal;
    return [
      { label: "Stage", value: <StageBadge stage={lead.stage || "New"} wf={lw} />, testid: "lead-hl-stage" },
      lead.smart_score && { label: "Score", value: <LeadScoreChip score={lead.smart_score} testid="lead-hl-score" /> },
      { label: "Phone", value: lead.phone ? <a href={telHref(lead.phone, lead.phone_country_code)} className="text-[var(--color-primary)] hover:underline">{displayPhone(lead.phone, lead.phone_country_code)}</a> : "", testid: "lead-hl-phone" },
      { label: divisionLabel || "Division", value: divisionsOf(lead).join(", ") },
      { label: "Owner", value: lead.assigned_to },
      { label: "Value", value: lead.value ? inrFull(lead.value) : "" },
      { label: "Follow up", value: lead.follow_up_date
        ? <span className={overdue ? "text-[var(--color-danger)] font-semibold" : ""}>{fmtDate(lead.follow_up_date)}{overdue ? " (overdue)" : ""}</span> : "",
        testid: "lead-hl-followup" },
      { label: "Source", value: [lead.source, lead.reference].filter(Boolean).join(" · ") },
      lead.priority && { label: "Priority", value: lead.priority },
    ];
  }, [lead, lw, divisionLabel]);

  if (error) {
    const msg = error === "missing" ? "This lead doesn't exist, or it isn't one you can see"
      : error === "unauthorized" ? "You don't have access to leads" : "Couldn't load this lead";
    return <RecordPage objectId="leads" objectLabel="Lead" breadcrumb={{ label: "Leads", to: "/leads" }}
                       error={msg} onRetry={error === "error" ? load : undefined} testid="lead-page" />;
  }

  const actions = lead && (
    <>
      {lead.phone && <a href={telHref(lead.phone, lead.phone_country_code)} className="lx-btn" data-testid="lead-call"><Phone size={14} /> Call</a>}
      <button type="button" className="lx-btn" onClick={() => setComposing(true)} data-testid="lead-whatsapp"><MessageCircle size={14} /> WhatsApp</button>
      {canEdit && <Link to={`/leads?edit=${lead.id}&back=1`} className="lx-btn" data-testid="lead-edit"><Pencil size={14} /> Edit</Link>}
      {canQuote && <button type="button" className="lx-btn" disabled={!!converting} onClick={() => convert("quote")} data-testid="lead-to-quote">
        <FilePlus2 size={14} /> {converting === "quote" ? "Creating…" : "Create quotation"}</button>}
      {canQuote && <button type="button" className="lx-btn" onClick={() => setDrafting(true)} data-testid="lead-draft-quote"
                           title="Type or say what the customer wants; the CRM drafts the quotation for you to check">
        <Sparkles size={14} /> Draft from notes</button>}
      {canProject && <button type="button" className="lx-btn lx-btn-brand" disabled={!!converting} onClick={() => convert("project")} data-testid="lead-to-project">
        <FolderPlus size={14} /> {converting === "project" ? "Starting…" : "Start project"}</button>}
    </>
  );

  const path = lead && (
    <>
      <StagePath wf={lw} value={lead.stage} record={lead} canEdit={canEdit} onChange={updateStage} />
      <ApprovalBar entity="lead" recordId={lead.id} />
      {lead.lost_reason && (
        <p className="text-sm rounded border border-[var(--color-border)] px-3 py-2" data-testid="lead-lost-reason">
          <span className="font-medium">Lost: {lead.lost_reason}</span>
          {lead.lost_note && <span className="text-[var(--color-text-muted)]"> — {lead.lost_note}</span>}
        </p>
      )}
    </>
  );

  const relatedKinds = RELATED.filter((k) => (records[k] || []).length);
  const relatedCount = relatedKinds.reduce((n, k) => n + records[k].length, 0);
  const customValues = lead?.custom_fields || {};

  const tabs = lead ? [
    {
      id: "activity", label: "Activity",
      content: (
        <div className="space-y-5">
          <ActivityTimeline
            entity="lead" record={lead}
            onLogAppended={(log, rec) => patchLead({ log, ...(rec?.follow_up_date !== undefined ? { follow_up_date: rec.follow_up_date } : {}) })}
          />
          <div>
            <h3 className="rec-section-title">History</h3>
            <Timeline rows={data.timeline} testid="lead-timeline" />
          </div>
        </div>
      ),
    },
    {
      id: "details", label: "Details",
      content: (
        <div data-testid="lead-details">
          <DetailSection title="Lead information" testid="lead-details-info" fields={[
            { label: "Name", value: [lead.first_name, lead.surname].filter(Boolean).join(" ") || lead.name },
            { label: "Lead date", value: fmtDate(lead.date) },
            { label: "Stage", value: lead.stage || "New" },
            { label: "Priority", value: lead.priority },
            { label: "Source", value: lead.source },
            { label: "Reference", value: lead.reference },
            { label: "Architect", value: lead.architect_name ? (
              <>
                {lead.architect_id ? <Link to={`/architects/${lead.architect_id}`} className="text-[var(--color-primary)] hover:underline">{lead.architect_name}</Link> : lead.architect_name}
                {lead.architect_came ? " (came to the store with the customer)" : ""}
              </>
            ) : "" },
            { label: "Attended by", value: lead.attended_by },
            { label: "Owner", value: lead.assigned_to },
            { label: "Value", value: lead.value ? inrFull(lead.value) : "" },
            { label: "Confidence", value: lead.confidence_level },
            { label: "Check with manager", value: lead.check_with_manager ? "Yes" : "" },
          ]} />
          <DetailSection title="Contact" testid="lead-details-contact" fields={[
            { label: "Phone", value: displayPhone(lead.phone, lead.phone_country_code) },
            { label: "WhatsApp", value: lead.whatsapp },
            { label: "Email", value: lead.email },
            { label: "Location", value: lead.location },
            { label: "Address", value: lead.address, wide: true },
            lead.map_link && { label: "Map", value: <a href={lead.map_link} target="_blank" rel="noreferrer" className="text-[var(--color-primary)] hover:underline">Open map</a> },
          ]} />
          <DetailSection title="Requirement and next step" testid="lead-details-next" fields={[
            { label: divisionLabel || "Division", value: divisionsOf(lead).join(", ") },
            { label: "Next action", value: lead.next_action },
            { label: "Follow-up date", value: fmtDate(lead.follow_up_date) },
            { label: "Lost reason", value: [lead.lost_reason, lead.lost_note].filter(Boolean).join(" — ") },
            { label: "Requirement", value: lead.requirement, wide: true },
          ]} />
          {customDefs.length > 0 && (
            <DetailSection title="More fields" testid="lead-details-custom" fields={customDefs.map((d) => ({
              label: d.label, value: Array.isArray(customValues[d.key]) ? customValues[d.key].join(", ") : String(customValues[d.key] ?? ""),
            }))} />
          )}
          <DetailSection title="Remarks" testid="lead-details-remarks">
            {canEdit
              ? <RemarksTimeline entries={lead.remarks_history || []} onAdd={addRemark} authorName={user?.name || ""} testPrefix="lead-remark" />
              : (lead.remarks_history || []).map((r) => <p key={r.id} className="text-sm py-1">{r.text} <span className="text-xs text-[var(--color-text-muted)]">· {r.author_name} {fmtDateTime(r.created_at)}</span></p>)}
          </DetailSection>
          <DetailSection title="System information" testid="lead-details-system" fields={[
            { label: "Created", value: fmtDateTime(lead.created_at) },
            { label: "Last changed", value: fmtDateTime(lead.updated_at) },
          ]} />
        </div>
      ),
    },
    {
      id: "related", label: "Related", count: relatedCount,
      content: (
        <div className="space-y-5" data-testid="lead-related">
          {relatedKinds.length === 0 && (
            <p className="text-sm text-[var(--color-text-muted)] py-4 text-center">Nothing has come from this lead yet. Create a quotation or start a project from the buttons above.</p>
          )}
          {relatedKinds.map((k) => (
            <div key={k}>
              <h3 className="rec-section-title">{GROUPS[k].label} ({records[k].length})</h3>
              <RecordList kind={k} rows={records[k]} testid={`lead-related-${k}`} />
            </div>
          ))}
          <div>
            <h3 className="rec-section-title">Shortlisted products</h3>
            <ShortlistPanel kind="lead" record={lead} onChange={(shortlist) => patchLead({ shortlist })} />
          </div>
        </div>
      ),
    },
  ] : [];

  const customer = data?.customer;
  const side = lead && (
    <>
      {customer && (
        <RelatedCard title="Customer" icon={UserRound} testid="lead-side-customer">
          <Link to={`/customers/${customer.public_id || customer.id}`} className="block rounded px-1 py-1.5 hover:bg-[var(--color-surface-muted)]">
            <div className="text-sm font-medium text-[var(--color-primary)]">{customer.name}{customer.code ? ` · ${customer.code}` : ""}</div>
            <div className="text-xs text-[var(--color-text-muted)]">{[displayPhone(customer.phone, customer.phone_country_code), customer.stage].filter(Boolean).join(" · ")}</div>
          </Link>
        </RelatedCard>
      )}
      <LeadScoreCard score={lead.smart_score} />
      <OpportunitiesCard leadId={lead.id} testid="lead-side-opportunities" />
      <ContactRolesCard entity="lead" id={lead.id} testid="lead-side-contacts" />
      <SamplesCard refType="lead" refId={lead.id} name={lead.name} testid="lead-side-samples" />
      {customer && (
        <RelatedRecords kind="leads" rows={data?.other_leads || []} icon={Sparkles} title="Customer's other leads"
          testid="lead-side-other-leads"
          action={canDo("leads", "create")
            ? <button type="button" className="lx-btn" onClick={() => nav(`/leads?new=1&customer_id=${customer.id}`)}
                      data-testid="lead-new-for-customer">New</button> : null} />
      )}
      {records.quotes && <RelatedRecords kind="quotes" rows={records.quotes} icon={FileText} onViewAll={() => showTab("related")} testid="lead-side-quotes"
        action={canQuote ? <button type="button" className="lx-btn" disabled={!!converting} onClick={() => convert("quote")}>New</button> : null} />}
      {(records.projects || []).length > 0 && <RelatedRecords kind="projects" rows={records.projects} icon={FolderKanban} onViewAll={() => showTab("related")} testid="lead-side-projects" />}
      {(records.sales || []).length > 0 && <RelatedRecords kind="sales" rows={records.sales} icon={ShoppingBag} onViewAll={() => showTab("related")} testid="lead-side-sales" />}
      {(records.calls || []).length > 0 && <RelatedRecords kind="calls" rows={records.calls} icon={PhoneCall} onViewAll={() => showTab("related")} testid="lead-side-calls" />}
      {(records.visitors || []).length > 0 && <RelatedRecords kind="visitors" rows={records.visitors} icon={Footprints} onViewAll={() => showTab("related")} testid="lead-side-visitors" />}
      <VendorQuotesCard field="lead_id" id={lead.id} testid="lead-side-vendor-quotes" />
      <ExpensesCard entity="lead" id={lead.id} label={lead.name} testid="lead-side-expenses" />
      <RelatedCard title="Files" icon={Paperclip} testid="lead-side-files">
        <AttachmentPanel entity="lead" itemId={lead.id} />
      </RelatedCard>
    </>
  );

  return (
    <>
      {composing && lead && (
        <WhatsAppComposer recordType="lead" recordId={lead.id} onClose={() => setComposing(false)} onSent={load} />
      )}
      {drafting && lead && (
        <QuoteDraftDialog onClose={() => setDrafting(false)}
                          lead={{ ...lead, division: divisionsOf(lead)[0] || lead.division }} />
      )}
      <RecordPage
        objectId="leads" objectLabel="Lead" breadcrumb={{ label: "Leads", to: "/leads" }}
        title={lead ? leadTitle(lead) : ""} loading={!lead}
        subtitle={lead ? [lead.lead_id, lead.created_at && `Created ${fmtDate(lead.created_at)}`].filter(Boolean).join(" · ") : ""}
        highlights={highlights} actions={actions} path={path} tabs={tabs} side={side} testid="lead-page"
      />
    </>
  );
}
