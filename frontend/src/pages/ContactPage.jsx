import { useCallback, useEffect, useMemo, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import {
  Phone, MessageCircle, Pencil, Sparkles, FileText, Footprints, FolderKanban, ShoppingBag, UserRound, ListChecks, Link2,
  Users, UserPlus, X,
} from "lucide-react";
import { toast } from "sonner";
import RecordPage, { RelatedCard, RelatedRecords, DetailSection } from "@/components/record/RecordPage";
import { RecordList, Timeline, GROUPS } from "@/components/ContextRecords";
import PersonProfilePanel from "@/components/PersonProfilePanel";
import ChangeToArchitectDialog from "@/components/ChangeToArchitectDialog";
import { waNumber } from "@/components/products/productText";
import { useAuth } from "@/context/AuthContext";
import api, { formatApiError } from "@/lib/api";
import { fmtDate, fmtDateTime, inrFull } from "@/lib/format";
import { ContactForm, AddRole, ArchitectRole, RoleChips, ROLE_LABELS } from "./Contacts";
import { RECORD_HREF, RECORD_LABEL } from "@/components/record/ContactRolesCard";
import { telHref, displayPhone } from "@/lib/phone";

// A "Related to" row: a customer / architect (their card, else their page) or a record the person was added to.
const relatedHref = (x) => (RECORD_HREF[x.type] ? RECORD_HREF[x.type](x.id)
  : x.contact_id ? `/contacts/${x.contact_id}` : x.type === "customer" ? `/customers/${x.public_id || x.id}` : `/architects/${x.id}`);
const MODULE_OF = { customer: "customers", architect: "architects", lead: "leads", quote: "quotes", sale: "sales", project: "projects", visitor: "visitors" };

// Which related lists the Related tab shows, in this order (only those with records).
const RELATED = ["leads", "quotes", "visitors", "sales", "projects", "invoices", "payments", "calls", "meets", "tasks",
                 "service_tickets"];

/**
 * One person as a Lightning record page (GET /contacts/{id}/context, docs/CONTACTS.md "Contact record page"):
 * highlights, then Related (every lead, quotation, walk-in, order, project … on the person), Activity (history) and
 * Details (the card's own fields, each role, birthdays and links). The card is the one place the person's name, phone,
 * email and company are edited; their customer and architect records follow it.
 */
export default function ContactPage() {
  const { id } = useParams();
  const nav = useNavigate();
  const { canDo } = useAuth();
  const [data, setData] = useState(null);
  const [error, setError] = useState(null);
  const [editing, setEditing] = useState(false);
  const [relating, setRelating] = useState(false);
  const [toArchitect, setToArchitect] = useState(false);   // Change record type: customer → architect

  const load = useCallback(() => {
    setError(null);
    return api.get(`/contacts/${id}/context`, { skipCache: true })
      .then(({ data }) => setData(data))
      .catch((e) => setError(e?.response?.status === 404 ? "missing" : e?.response?.status === 403 ? "unauthorized" : "error"));
  }, [id]);
  useEffect(() => { setData(null); load(); }, [load]);

  const c = data?.contact;
  const links = c?.links || {};
  const r = data?.records || {};
  const t = data?.totals || {};
  const showTab = (tab) => nav({ search: `?tab=${tab}` }, { replace: true });
  // Other people on this person's customer / architect record (Salesforce Account Contact Relationship), and the
  // records this person is related to (docs/CONTACTS.md "Related contacts").
  const relatedContacts = data?.related_contacts || [];
  const relatedTo = data?.related_to || [];
  const relTarget = links.customer && canDo("customers", "edit")
    ? { type: "customer", id: links.customer.id, name: c?.name }
    : links.architect && canDo("architects", "edit") ? { type: "architect", id: links.architect.id, name: c?.name } : null;
  const unrelate = async (contactId, type, recId) => {
    const url = RECORD_HREF[type] ? `/records/${type}/${recId}/contact-roles/${contactId}` : `/contacts/${contactId}/relations/${type}/${recId}`;
    try { await api.delete(url); toast.success("Relation removed"); load(); }
    catch (e) { toast.error(formatApiError(e?.response?.data?.detail) || "Couldn't remove it"); }
  };

  const highlights = useMemo(() => {
    if (!c) return [];
    return [
      { label: "Roles", value: <RoleChips roles={c.roles} />, testid: "contact-hl-roles" },
      { label: "Phone", value: c.phone ? <a href={telHref(c.phone, c.phone_country_code)} className="text-[var(--color-primary)] hover:underline">{displayPhone(c.phone, c.phone_country_code)}</a> : "" },
      { label: "Email", value: c.email ? <a href={`mailto:${c.email}`} className="text-[var(--color-primary)] hover:underline">{c.email}</a> : "" },
      { label: "Company", value: c.company },
      links.customer && { label: "Customer", value: [links.customer.code, links.customer.stage || "Prospect"].filter(Boolean).join(" · "), testid: "contact-hl-customer" },
      links.customer && { label: "Lifetime value", value: inrFull(links.customer.lifetime_value) },
      links.architect && { label: "Architect", value: [links.architect.type, links.architect.firm].filter(Boolean).join(" · ") },
    ].filter(Boolean);
  }, [c, links.customer, links.architect]);

  if (error) {
    const msg = error === "missing" ? "This contact doesn't exist (it may have been merged or deleted)"
      : error === "unauthorized" ? "You don't have access to contacts" : "Couldn't load this contact";
    return <RecordPage objectId="contacts" objectLabel="Contact" breadcrumb={{ label: "Contacts", to: "/contacts" }}
                       error={msg} onRetry={error === "error" ? load : undefined} testid="contact-page" />;
  }

  const canEdit = canDo("customers", "edit") || canDo("architects", "edit");
  const wa = c?.phone ? waNumber(c.phone, c.phone_country_code || "+91") : "";
  const actions = c && (
    <>
      {c.phone && <a href={telHref(c.phone, c.phone_country_code)} className="lx-btn" data-testid="contact-call"><Phone size={14} /> Call</a>}
      {wa && <a href={`https://wa.me/${wa}`} target="_blank" rel="noreferrer" className="lx-btn" data-testid="contact-whatsapp"><MessageCircle size={14} /> WhatsApp</a>}
      {canEdit && <button type="button" className="lx-btn" onClick={() => setEditing(true)} data-testid="contact-edit"><Pencil size={14} /> Edit</button>}
      {canDo("leads", "create") && links.customer && (
        <button type="button" className="lx-btn" onClick={() => nav(`/leads?new=1&customer_id=${links.customer.id}`)} data-testid="contact-new-lead"><Sparkles size={14} /> New lead</button>
      )}
      {/* Saved as a customer but really an architect: change the record type, links kept (docs/CONTACTS.md). */}
      {canEdit && links.customer && !links.architect && (
        <button type="button" className="lx-btn" onClick={() => setToArchitect(true)} data-testid="contact-change-to-architect">Change to architect</button>
      )}
    </>
  );

  const related = RELATED.filter((k) => (r[k] || []).length);
  const tabs = c ? [
    {
      id: "related", label: "Related", count: related.reduce((n, k) => n + r[k].length, 0),
      content: related.length ? (
        <div className="space-y-5" data-testid="contact-related">
          {related.map((k) => (
            <div key={k}>
              <h3 className="rec-section-title">{GROUPS[k].label} ({r[k].length})</h3>
              <RecordList kind={k} rows={r[k]} testid={`contact-${k}`} />
            </div>
          ))}
        </div>
      ) : <p className="text-sm text-[var(--color-text-muted)] py-6 text-center" data-testid="contact-related-empty">Nothing linked to this person yet.</p>,
    },
    { id: "activity", label: "Activity", content: <Timeline rows={data.timeline} testid="contact-timeline" /> },
    {
      id: "details", label: "Details",
      content: (
        <div data-testid="contact-details">
          <DetailSection title="Contact information" fields={[
            { label: "Name", value: c.name }, { label: "Company / firm", value: c.company },
            { label: "Mobile", value: displayPhone(c.phone, c.phone_country_code) }, { label: "Email", value: c.email },
            { label: "Area / city", value: c.location }, { label: "Address", value: c.address },
            { label: "Notes", value: c.notes, wide: true },
          ]} />
          <DetailSection title="Roles">
            <div className="space-y-2">
              {links.customer && (
                <Link to={`/customers/${links.customer.public_id || links.customer.id}`} className="flex items-center justify-between rounded-lg border p-2.5 text-sm hover:bg-[var(--surface-hover)]" data-testid="contact-link-customer">
                  <span><b>Customer</b> {links.customer.code} · {links.customer.stage || "Prospect"} · {links.customer.division}</span>
                  <Link2 size={14} />
                </Link>
              )}
              {links.architect && <ArchitectRole contact={c} architect={links.architect} onSaved={load} />}
              {links.vendor && (
                <div className="rounded-lg border p-2.5 text-sm"><b>Vendor contact</b> · {links.vendor.name || links.vendor.code}{c.vendor_title ? ` · ${c.vendor_title}` : ""}</div>
              )}
              {c.roles?.includes("referrer") && (
                <div className="rounded-lg border p-2.5 text-sm"><b>Referrer</b>{c.referrer_note ? ` · ${c.referrer_note}` : ""}</div>
              )}
              <AddRole contact={c} onDone={load} />
            </div>
          </DetailSection>
          <DetailSection title="Related contacts">
            <div className="space-y-2" data-testid="contact-related-contacts">
              {relatedContacts.map((p) => (
                <div key={`${p.type}-${p.id}`} className="flex items-center justify-between rounded-lg border p-2.5 text-sm">
                  <Link to={`/contacts/${p.id}`} className="hover:underline min-w-0">
                    <b>{p.name}</b>{p.role ? ` · ${p.role}` : ""}{p.phone ? ` · ${displayPhone(p.phone, p.phone_country_code)}` : ""}
                  </Link>
                  {canDo(p.type === "customer" ? "customers" : "architects", "edit") && (
                    <button type="button" className="p-1 text-[var(--color-text-muted)] hover:text-[var(--color-danger)]" title="Remove relation"
                            aria-label={`Remove ${p.name}`} onClick={() => unrelate(p.id, p.type, p.type === "customer" ? links.customer?.id : links.architect?.id)}><X size={14} /></button>
                  )}
                </div>
              ))}
              {!relatedContacts.length && <p className="text-sm text-[var(--color-text-muted)]">No other people on this {links.customer ? "customer" : links.architect ? "architect" : "contact"} yet.</p>}
              {relTarget && (
                <button type="button" className="lx-btn" onClick={() => setRelating(true)} data-testid="contact-add-related"><UserPlus size={14} /> Add related contact</button>
              )}
            </div>
          </DetailSection>
          {relatedTo.length > 0 && (
            <DetailSection title="Related to">
              <div className="space-y-2" data-testid="contact-related-to">
                {relatedTo.map((r) => (
                  <div key={`${r.type}-${r.id}`} className="flex items-center justify-between rounded-lg border p-2.5 text-sm">
                    <Link to={relatedHref(r)} className="hover:underline">
                      <b>{r.name}</b> · {RECORD_LABEL[r.type] || (r.type === "customer" ? `Customer ${r.code || ""}` : `Architect${r.firm ? ` · ${r.firm}` : ""}`)}{r.role ? ` · ${r.role}` : ""}
                    </Link>
                    {canDo(MODULE_OF[r.type] || "architects", "edit") && (
                      <button type="button" className="p-1 text-[var(--color-text-muted)] hover:text-[var(--color-danger)]" title="Remove relation"
                              aria-label={`Remove relation to ${r.name}`} onClick={() => unrelate(c.id, r.type, r.id)}><X size={14} /></button>
                    )}
                  </div>
                ))}
              </div>
            </DetailSection>
          )}
          {/* Birthdays, anniversaries, photo and family / partner links: kept on the customer (else architect) record. */}
          {(links.customer || links.architect) && (
            <DetailSection title="Personal">
              <PersonProfilePanel kind={links.customer ? "customer" : "architect"} id={(links.customer || links.architect).id} name={c.name}
                                  canEdit={canDo(links.customer ? "customers" : "architects", "edit")} testid="contact-profile" />
            </DetailSection>
          )}
          <DetailSection title="System information" fields={[
            { label: "Created", value: fmtDateTime(c.created_at) }, { label: "Created by", value: c.created_by },
            { label: "Last changed", value: fmtDateTime(c.updated_at) },
          ]} />
        </div>
      ),
    },
  ] : [];

  const side = c && (
    <>
      <RelatedCard title="Roles" count={(c.roles || []).length} icon={UserRound} testid="contact-side-roles">
        <div className="divide-y divide-[var(--color-border)]">
          {links.customer && (
            <Link to={`/customers/${links.customer.public_id || links.customer.id}`} className="block py-2 px-1 hover:underline" data-testid="contact-side-customer">
              <div className="text-sm font-medium text-[var(--color-primary)]">Customer {links.customer.code}</div>
              <div className="text-xs text-[var(--color-text-muted)]">{[links.customer.stage || "Prospect", links.customer.division, Number(links.customer.balance) > 0 && `balance ${inrFull(links.customer.balance)}`].filter(Boolean).join(" · ")}</div>
            </Link>
          )}
          {links.architect && (
            <Link to={`/architects/${links.architect.id}`} className="block py-2 px-1 hover:underline" data-testid="contact-side-architect">
              <div className="text-sm font-medium text-[var(--color-primary)]">{links.architect.type || "Architect"}{links.architect.firm ? ` · ${links.architect.firm}` : ""}</div>
              <div className="text-xs text-[var(--color-text-muted)]">{[links.architect.assigned_to && `Handled by ${links.architect.assigned_to}`, links.architect.last_contact && `last in touch ${fmtDate(links.architect.last_contact)}`].filter(Boolean).join(" · ") || "Architect 360"}</div>
            </Link>
          )}
          {links.vendor && <div className="py-2 px-1 text-sm">{ROLE_LABELS.vendor} · {links.vendor.name || links.vendor.code}</div>}
          {c.roles?.includes("referrer") && <div className="py-2 px-1 text-sm">{ROLE_LABELS.referrer}{c.referrer_note ? ` · ${c.referrer_note}` : ""}</div>}
          {!(c.roles || []).length && (
            <p className="text-sm text-[var(--color-text-muted)] py-3 text-center">
              No role yet. <button type="button" className="text-[var(--color-primary)] hover:underline" onClick={() => showTab("details")}>Add one</button>
            </p>
          )}
        </div>
      </RelatedCard>
      {(relatedContacts.length > 0 || relatedTo.length > 0 || relTarget) && (
        <RelatedCard title="Related contacts" count={relatedContacts.length + relatedTo.length} icon={Users} testid="contact-side-related"
                     action={relTarget ? <button type="button" className="text-xs text-[var(--color-primary)] hover:underline" onClick={() => setRelating(true)}>New</button> : null}>
          <div className="divide-y divide-[var(--color-border)]">
            {relatedContacts.map((p) => (
              <Link key={`rc-${p.id}`} to={`/contacts/${p.id}`} className="block py-2 px-1 hover:underline">
                <div className="text-sm font-medium text-[var(--color-primary)]">{p.name}</div>
                <div className="text-xs text-[var(--color-text-muted)]">{[p.role, p.phone].filter(Boolean).join(" · ") || "Related contact"}</div>
              </Link>
            ))}
            {relatedTo.map((x) => (
              <Link key={`rt-${x.type}-${x.id}`} to={relatedHref(x)} className="block py-2 px-1 hover:underline">
                <div className="text-sm font-medium text-[var(--color-primary)]">{x.name}</div>
                <div className="text-xs text-[var(--color-text-muted)]">{[x.role, RECORD_LABEL[x.type] || (x.type === "customer" ? "Customer" : "Architect")].filter(Boolean).join(" · ")}</div>
              </Link>
            ))}
            {!relatedContacts.length && !relatedTo.length && <p className="text-sm text-[var(--color-text-muted)] py-3 text-center">No related contacts yet.</p>}
          </div>
        </RelatedCard>
      )}
      {r.leads && <RelatedRecords kind="leads" title="Leads" rows={r.leads} icon={Sparkles} onViewAll={() => showTab("related")} testid="contact-side-leads" />}
      {r.quotes && <RelatedRecords kind="quotes" rows={r.quotes} icon={FileText} onViewAll={() => showTab("related")} testid="contact-side-quotes" />}
      {r.visitors && <RelatedRecords kind="visitors" title="Walk-ins" rows={r.visitors} icon={Footprints} onViewAll={() => showTab("related")} testid="contact-side-walkins" />}
      {r.sales && <RelatedRecords kind="sales" rows={r.sales} icon={ShoppingBag} onViewAll={() => showTab("related")} testid="contact-side-sales" />}
      {r.projects && <RelatedRecords kind="projects" rows={r.projects} icon={FolderKanban} onViewAll={() => showTab("related")} testid="contact-side-projects" />}
      {(r.tasks || r.meets) && (
        <RelatedRecords kind={r.meets ? "meets" : "tasks"} title="Meetings & tasks" rows={r.meets || r.tasks} icon={ListChecks}
                        onViewAll={() => showTab("related")} testid="contact-side-activity" />
      )}
      {links.customer && (t.order_value || t.received || t.pending) ? (
        <RelatedCard title="Money" icon={ShoppingBag} testid="contact-side-money">
          <dl className="grid grid-cols-3 gap-2 text-center py-1">
            {[["Ordered", t.order_value], ["Received", t.received], ["Pending", t.pending]].map(([k, v]) => (
              <div key={k}><dt className="text-[11px] text-[var(--color-text-muted)]">{k}</dt><dd className="text-sm font-mono font-semibold">{inrFull(v)}</dd></div>
            ))}
          </dl>
        </RelatedCard>
      ) : null}
    </>
  );

  return (
    <>
      <RecordPage
        objectId="contacts" objectLabel="Contact" breadcrumb={{ label: "Contacts", to: "/contacts" }}
        title={c?.name || ""} loading={!c}
        subtitle={c ? [c.company, c.location].filter(Boolean).join(" · ") : ""}
        highlights={highlights} actions={actions} tabs={tabs} side={side} testid="contact-page"
      />
      {toArchitect && c && links.customer && (
        <ChangeToArchitectDialog customer={{ ...links.customer, name: c.name, company: c.company }}
                                 onClose={() => setToArchitect(false)} onDone={() => { setToArchitect(false); load(); }} />
      )}
      {editing && c && <ContactForm initial={c} onClose={() => setEditing(false)} onSaved={() => { setEditing(false); load(); }} />}
      {relating && relTarget && (
        <ContactForm initial={{}} relatedTo={relTarget} onClose={() => setRelating(false)} onSaved={() => { setRelating(false); load(); }} />
      )}
    </>
  );
}
