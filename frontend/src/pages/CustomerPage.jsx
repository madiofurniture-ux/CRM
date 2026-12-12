import { useCallback, useEffect, useMemo, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { BookOpen, ChevronRight, FilePlus2, Sparkles, FolderPlus, CalendarPlus, ListPlus, Pencil, Phone, MessageCircle, Mail, Contact, Compass, ListChecks, Ruler, ScrollText } from "lucide-react";
import Topbar from "@/components/Topbar";
import ErrorState from "@/components/ErrorState";
import { Skeleton } from "@/components/ui/skeleton";
import { RecordList, Timeline, GROUPS } from "@/components/ContextRecords";
import { NewProjectForm } from "@/components/CustomerProjectPicker";
import ShareDialog, { SharedLinks } from "@/components/CatalogueShare";
import WhatsAppComposer from "@/components/WhatsAppComposer";
import PersonProfilePanel from "@/components/PersonProfilePanel";
import JourneyDrawer from "@/components/JourneyDrawer";
import ChangeToArchitectDialog from "@/components/ChangeToArchitectDialog";
import CustomerStatement from "@/components/finance/CustomerStatement";
import { useAuth } from "@/context/AuthContext";
import api from "@/lib/api";
import { inrFull } from "@/lib/format";
import { telHref, displayPhone } from "@/lib/phone";

const TABS = ["timeline", "projects", "quotes", "sales", "payments", "invoices", "meets", "tasks", "leads", "calls",
              "visitors", "service_tickets", "purchase_orders", "manufacturer_orders"];
const ALWAYS = new Set(["timeline", "leads", "projects", "quotes"]);

/** One customer and everything linked to them (GET /customers/{id}/context). */
export default function CustomerPage() {
  const { id } = useParams();
  const nav = useNavigate();
  const { canDo } = useAuth();
  const [data, setData] = useState(null);
  const [error, setError] = useState(null);
  const [tab, setTab] = useState("timeline");
  const [addingProject, setAddingProject] = useState(false);
  const [sharing, setSharing] = useState(false);
  const [composing, setComposing] = useState(false);
  const [journey, setJourney] = useState(false);
  const [statement, setStatement] = useState(false);   // the customer's statement of account (Tally ledger style)
  const [toArchitect, setToArchitect] = useState(false);   // Change record type: customer → architect   // Customer 360 drawer (notification log, agent chats)
  const [shares, setShares] = useState(null);
  const canCatalogues = canDo("quotes", "view");
  const loadShares = useCallback(() => {
    if (!canCatalogues) return;
    api.get(`/catalogue-shares?customer_id=${id}`, { skipCache: true })
      .then(({ data }) => setShares(data || [])).catch(() => setShares([]));
  }, [id, canCatalogues]);
  useEffect(loadShares, [loadShares]);

  const load = useCallback(() => {
    setError(null);
    api.get(`/customers/${id}/context`, { skipCache: true })
      .then(({ data }) => setData(data))
      .catch((e) => setError(e?.response?.status === 404 ? "missing" : e?.response?.status === 403 ? "unauthorized" : "error"));
  }, [id]);
  useEffect(() => { setData(null); load(); }, [load]);
  // Opening the customer page puts the customer at the top of Customers → "Recently viewed" (docs/LIST_VIEWS.md).
  const viewedId = data?.customer?.id;
  useEffect(() => {
    if (viewedId) api.post("/recent-views", { entity: "customers", record_id: viewedId }).catch(() => {});
  }, [viewedId]);

  const tabs = useMemo(() => TABS.filter((t) => ALWAYS.has(t) || (data?.records?.[t] || []).length), [data]);

  if (error) {
    return (
      <>
        <Topbar title="Customer" />
        <div className="p-6">
          <ErrorState
            title={error === "missing" ? "This customer doesn't exist (it may have been deleted)" : error === "unauthorized" ? "You don't have access to customers" : "Couldn't load this customer"}
            onRetry={error === "error" ? load : undefined}
          />
          <Link to="/customers" className="text-sm text-[var(--color-primary)]">← All customers</Link>
        </div>
      </>
    );
  }

  const c = data?.customer;
  const t = data?.totals || {};
  const r = data?.records || {};
  const btn = "inline-flex items-center gap-1.5 px-3 py-2 rounded-lg border border-[var(--color-border)] bg-[var(--color-surface)] text-sm hover:bg-[var(--color-surface-muted)]";

  return (
    <>
      <Topbar title={c?.name || "Customer"} subtitle={c ? [c.code, c.stage, c.company].filter(Boolean).join(" · ") : "Loading…"} />
      <div className="p-4 sm:p-6 space-y-4" data-testid="customer-page">
        <nav className="text-xs text-[var(--color-text-muted)] flex items-center gap-1" aria-label="Breadcrumb">
          <Link to="/customers" className="hover:underline">Customers</Link> <ChevronRight size={12} /> <span className="text-[var(--color-text)]">{c?.name || "…"}</span>
        </nav>

        {!data ? <Skeleton className="h-40 w-full" /> : (
          <>
            <div className="grid grid-cols-1 lg:grid-cols-3 gap-4">
              <div className="lg:col-span-2 rounded-xl border border-[var(--color-border)] bg-[var(--color-surface)] p-4 space-y-3">
                <div className="flex flex-wrap items-start justify-between gap-2">
                  <div>
                    <div className="text-lg font-semibold">{c.name} {c.code && <span className="ml-1 text-xs font-mono px-1.5 py-0.5 rounded bg-[var(--color-surface-muted)] text-[var(--color-text-muted)]">{c.code}</span>}</div>
                    <div className="text-sm text-[var(--color-text-muted)]">{[c.company, c.division, c.stage].filter(Boolean).join(" · ")}</div>
                  </div>
                  <div className="flex gap-2">
                    {/* The person's one card (name, phone, email shared with their architect record, every role). */}
                    {c.contact_id && <Link to={`/contacts/${c.contact_id}`} className={btn} data-testid="customer-contact-card"><Contact size={14} /> Contact card</Link>}
                    {canDo("customers", "edit") && (
                      <Link to={`/customers?edit=${c.public_id || c.id}`} className={btn} data-testid="customer-edit"><Pencil size={14} /> Edit</Link>
                    )}
                    {canDo("customers", "edit") && (
                      <Link to={`/customers?details=${c.public_id || c.id}`} className={btn} data-testid="customer-detailed-edit"><ListChecks size={14} /> Detailed edit</Link>
                    )}
                    {c.phone && <button type="button" className={btn} onClick={() => setJourney(true)} data-testid="customer-360"><Compass size={14} /> Customer 360</button>}
                    {/* Anyone who keeps contact information (Customers or Architects edit) can fix a person saved as the wrong kind. */}
                    {c.record_type !== "architect" && (canDo("customers", "edit") || canDo("architects", "edit")) && (
                      <button type="button" className={btn} onClick={() => setToArchitect(true)} data-testid="customer-change-to-architect"><Ruler size={14} /> Change to architect</button>
                    )}
                  </div>
                </div>
                {c.record_type === "architect" && (
                  <div className="rounded-lg border border-[var(--color-border)] bg-[var(--color-surface-muted)] px-3 py-2 text-sm" data-testid="customer-is-architect">
                    This person is an architect{c.record_type_changed_by ? ` (changed by ${c.record_type_changed_by}${c.record_type_changed_at ? ` on ${String(c.record_type_changed_at).slice(0, 10)}` : ""})` : ""}.
                    Their earlier leads, quotations and sales stay here.{" "}
                    {c.architect_id && canDo("architects", "view") && <Link to={`/architects/${c.architect_id}`} className="text-[var(--color-primary)] hover:underline">Open architect record</Link>}
                  </div>
                )}
                <div className="flex flex-wrap gap-x-5 gap-y-1 text-sm">
                  {c.phone && <a href={telHref(c.phone, c.phone_country_code)} className="inline-flex items-center gap-1.5"><Phone size={13} /> {displayPhone(c.phone, c.phone_country_code)}</a>}
                  <button type="button" onClick={() => setComposing(true)} className="inline-flex items-center gap-1.5 text-[var(--color-success)]" data-testid="customer-whatsapp"><MessageCircle size={13} /> WhatsApp</button>
                  {c.email && <a href={`mailto:${c.email}`} className="inline-flex items-center gap-1.5"><Mail size={13} /> {c.email}</a>}
                </div>
                {c.address && <div className="text-sm text-[var(--color-text-muted)]">{c.address}</div>}
                {/* Other people on this customer: their own Contact cards, related with a role (docs/CONTACTS.md
                    "Related contacts"); added on the customer's Contact card. */}
                {(data.related_contacts || []).length > 0 && (
                  <div className="text-xs text-[var(--color-text-muted)] flex flex-wrap gap-x-2 gap-y-1" data-testid="customer-related-contacts">
                    <span>Related contacts:</span>
                    {data.related_contacts.map((x) => (
                      <Link key={x.id} to={`/contacts/${x.id}`} className="text-[var(--color-primary)] hover:underline">
                        {[x.name, x.role, x.phone].filter(Boolean).join(" · ")}
                      </Link>
                    ))}
                  </div>
                )}
                <div className="flex flex-wrap gap-2 pt-1">
                  {canDo("leads", "create") && <button className={btn} onClick={() => nav(`/leads?new=1&customer_id=${c.id}`)} data-testid="customer-new-lead"><Sparkles size={14} /> New lead</button>}
                  {canDo("quotes", "create") && <button className={btn} onClick={() => nav(`/quotes?new=1&customer_id=${c.id}`)} data-testid="customer-new-quote"><FilePlus2 size={14} /> New quotation</button>}
                  {canDo("projects", "create") && <button className={btn} onClick={() => setAddingProject((v) => !v)} data-testid="customer-new-project"><FolderPlus size={14} /> New project</button>}
                  {canDo("meetplan", "create") && <button className={btn} onClick={() => nav(`/meets?new=1&customer_id=${c.id}`)} data-testid="customer-new-meet"><CalendarPlus size={14} /> New meeting</button>}
                  {canDo("tasks", "create") && <button className={btn} onClick={() => nav(`/tasks?new=1&customer_id=${c.id}`)} data-testid="customer-new-task"><ListPlus size={14} /> New task</button>}
                  {canCatalogues && <button className={btn} onClick={() => setSharing(true)} data-testid="customer-share-catalogue"><BookOpen size={14} /> Share catalogue</button>}
                  {(canDo("sales", "view") || canDo("invoice-gen", "view") || canDo("cashbook", "view")) && (
                    <button className={btn} onClick={() => setStatement(true)} data-testid="customer-statement-open"><ScrollText size={14} /> Statement</button>
                  )}
                </div>
                {addingProject && (
                  <NewProjectForm customer={c} division={c.division || "Furniture"} testid="customer-np"
                                  onCancel={() => setAddingProject(false)}
                                  onCreated={(p) => { setAddingProject(false); nav(`/projects/${p.id}`); }} />
                )}
              </div>
              <div className="grid grid-cols-2 gap-3 content-start">
                {[["Order value", inrFull(t.order_value)], ["Received", inrFull(t.received)], ["Pending", inrFull(t.pending)],
                  ["Leads", t.leads || 0], ["Projects", t.projects || 0], ["Quotations", t.quotes || 0], ["Open service", t.open_service_tickets || 0]].map(([k, v]) => (
                  <div key={k} className="rounded-xl border border-[var(--color-border)] bg-[var(--color-surface)] p-3">
                    <div className="text-[11px] uppercase tracking-wide text-[var(--color-text-muted)]">{k}</div>
                    <div className="text-base font-semibold font-mono">{v}</div>
                  </div>
                ))}
              </div>
            </div>

            <div className="rounded-xl border border-[var(--color-border)] bg-[var(--color-surface)] p-4">
              <PersonProfilePanel kind="customer" id={c.id} name={c.name} canEdit={canDo("customers", "edit")} testid="customer-profile" />
            </div>

            <div className="rounded-xl border border-[var(--color-border)] bg-[var(--color-surface)]">
              <div className="flex gap-1 overflow-x-auto border-b border-[var(--color-border)] px-2" role="tablist">
                {tabs.map((k) => (
                  <button key={k} role="tab" aria-selected={tab === k} onClick={() => setTab(k)}
                          className={`px-3 py-2.5 text-sm whitespace-nowrap border-b-2 -mb-px ${tab === k ? "border-[var(--color-primary)] text-[var(--color-primary)] font-medium" : "border-transparent text-[var(--color-text-muted)]"}`}
                          data-testid={`customer-tab-${k}`}>
                    {k === "timeline" ? "Timeline" : GROUPS[k].label}
                    {k !== "timeline" && <span className="ml-1 text-xs opacity-70">{(r[k] || []).length}</span>}
                  </button>
                ))}
              </div>
              <div className="p-3 sm:p-4">
                {tab === "timeline" ? <Timeline rows={data.timeline} testid="customer-timeline" />
                  : <RecordList kind={tab} rows={r[tab]} testid={`customer-${tab}`} />}
              </div>
            </div>

            {canCatalogues && shares?.length > 0 && (
              <div className="rounded-xl border border-[var(--color-border)] bg-[var(--color-surface)] p-4" data-testid="customer-catalogues">
                <div className="flex items-center justify-between mb-1">
                  <h2 className="font-semibold text-sm inline-flex items-center gap-1.5"><BookOpen size={14} /> Catalogues shared</h2>
                  <Link to="/catalogues" className="text-xs text-[var(--color-primary)]">All catalogues</Link>
                </div>
                <SharedLinks rows={shares} onChanged={loadShares} showCatalogue testid="customer-catalogue-shares" />
              </div>
            )}
          </>
        )}
      </div>
      {toArchitect && c && (
        <ChangeToArchitectDialog customer={c} onClose={() => setToArchitect(false)}
                                 onDone={() => { setToArchitect(false); load(); }} />
      )}
      {statement && c && <CustomerStatement customerId={c.public_id || c.id} onClose={() => setStatement(false)} />}
      {journey && c && <JourneyDrawer phone={c.phone} name={c.name} onClose={() => setJourney(false)} />}
      {composing && c && <WhatsAppComposer recordType="customer" recordId={c.id} onClose={() => setComposing(false)} onSent={load} />}
      {sharing && c && <ShareDialog customer={c} onClose={() => { setSharing(false); loadShares(); load(); }} />}
    </>
  );
}
