import { useCallback, useEffect, useMemo, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import {
  Pencil, Trash2, Ban, UserPlus, MessageCircle, Send, FilePlus2, Trophy, XCircle, Factory, FileText, Target,
  FolderKanban, UserRound, Paperclip, Check, Copy,
} from "lucide-react";
import { toast } from "sonner";
import RecordPage, { RelatedCard, DetailSection } from "@/components/record/RecordPage";
import AttachmentPanel from "@/components/AttachmentPanel";
import { Timeline } from "@/components/ContextRecords";
import RequestForm from "@/components/procurement/RequestForm";
import { RecordQuoteDialog, AwardDialog } from "@/components/procurement/QuoteDialogs";
import { waNumber } from "@/components/products/productText";
import { useAuth } from "@/context/AuthContext";
import { useTenantConfig } from "@/context/TenantConfigContext";
import api, { formatApiError } from "@/lib/api";
import { fmtDate, fmtDateTime, inrFull } from "@/lib/format";
import {
  REQUEST_STAGES, REQUEST_TONE, OPEN_REQUEST, QUOTED, StatusPill, vendorName, fmtQty, lineSize,
} from "@/lib/procurement";

/** One quotation request (Procurement) as a Lightning record page (GET /vendor-rfqs/{id}/context): its Path, the
 * side-by-side comparison of the vendors' quotes, each vendor's answer with its actions (send on WhatsApp, record the
 * quote, decline, choose), the items asked for, and the quotation / lead / project / vendor order it belongs to.
 * docs/VENDOR_RFQ.md. */
export default function ProcurementRequestPage() {
  const { id } = useParams();
  const nav = useNavigate();
  const { canDo } = useAuth();
  const { divisionLabel } = useTenantConfig();
  const canEdit = canDo("vendor-orders", "edit");
  const canCreate = canDo("vendor-orders", "create");
  const canDelete = canDo("vendor-orders", "delete");
  const [data, setData] = useState(null);
  const [error, setError] = useState(null);
  const [editing, setEditing] = useState(false);
  const [quoting, setQuoting] = useState(null);      // a response
  const [awarding, setAwarding] = useState(null);    // a response
  const [adding, setAdding] = useState(false);

  const load = useCallback(() => {
    setError(null);
    return api.get(`/vendor-rfqs/${id}/context`, { skipCache: true })
      .then(({ data }) => setData(data))
      .catch((e) => setError(e?.response?.status === 404 ? "missing" : e?.response?.status === 403 ? "unauthorized" : "error"));
  }, [id]);
  useEffect(() => { load(); }, [load]);

  const r = data?.rfq;
  const contacts = data?.vendors || {};
  const open = r && OPEN_REQUEST.has(r.status);
  const label = (resp) => vendorName(resp, contacts);

  const act = async (fn, ok) => {
    try { await fn(); if (ok) toast.success(ok); await load(); }
    catch (e) { toast.error(formatApiError(e.response?.data?.detail) || "That didn't work"); }
  };
  const sendWhatsApp = (resp) => {
    const phone = waNumber(contacts[resp.vendor_id]?.phone);
    if (!phone) { toast.error("This vendor has no phone number. Add it in Master Data → Vendors, or copy the message."); return; }
    window.open(`https://wa.me/${phone}?text=${encodeURIComponent(data.message)}`, "_blank", "noopener");
    act(() => api.post(`/vendor-rfqs/${r.id}/vendors/${resp.id}/sent`, { via: "WhatsApp" }));
  };
  const copyMessage = async () => {
    try { await navigator.clipboard.writeText(data.message); toast.success("Request copied"); }
    catch { toast.error("Couldn't copy. Select the text and copy it."); }
  };
  const decline = (resp) => {
    const reason = window.prompt(`Why is ${label(resp)} out? (optional)`, "");
    if (reason === null) return;
    act(() => api.post(`/vendor-rfqs/${r.id}/vendors/${resp.id}/decline`, { reason }), "Marked declined");
  };
  const close = () => {
    const reason = window.prompt("Close this request without an order? Say why (optional).", "");
    if (reason === null) return;
    act(() => api.post(`/vendor-rfqs/${r.id}/close`, { reason }), "Request closed");
  };
  const remove = async () => {
    if (!window.confirm(`Delete ${r.rfq_no}? This can't be undone.`)) return;
    try { await api.delete(`/vendor-rfqs/${r.id}`); toast.success("Request deleted"); nav("/procurement"); }
    catch (e) { toast.error(formatApiError(e.response?.data?.detail) || "Delete failed"); }
  };

  const highlights = useMemo(() => {
    if (!r) return [];
    return [
      { label: "Status", value: <StatusPill status={r.status} tone={REQUEST_TONE} />, testid: "rfq-hl-status" },
      { label: "Vendors asked", value: r.vendors_asked },
      { label: "Quotes in", value: r.quotes_in, testid: "rfq-hl-quotes" },
      { label: r.status === "Awarded" ? "Chosen" : "Lowest quote", value: r.status === "Awarded" ? inrFull(r.awarded_total) : r.lowest_total != null ? inrFull(r.lowest_total) : "—", testid: "rfq-hl-best" },
      { label: "Quotes wanted by", value: fmtDate(r.respond_by) },
      r.site_location && { label: "Site", value: r.site_location },
    ];
  }, [r]);

  if (error) {
    const msg = error === "missing" ? "This request doesn't exist, or it isn't one you can see"
      : error === "unauthorized" ? "You don't have access to procurement" : "Couldn't load this request";
    return <RecordPage objectId="procurement" objectLabel="Quotation Request" breadcrumb={{ label: "Procurement", to: "/procurement" }}
      error={msg} onRetry={error === "error" ? load : undefined} testid="rfq-page" />;
  }

  const actions = r && (
    <>
      {canEdit && open && <button type="button" className="lx-btn" onClick={() => setEditing(true)} data-testid="rfq-edit"><Pencil size={14} /> Edit</button>}
      {canEdit && open && <button type="button" className="lx-btn" onClick={() => setAdding(true)} data-testid="rfq-add-vendors"><UserPlus size={14} /> Add vendors</button>}
      {canEdit && open && <button type="button" className="lx-btn" onClick={close} data-testid="rfq-close"><Ban size={14} /> Close without order</button>}
      {canDelete && r.status !== "Awarded" && <button type="button" className="lx-btn" onClick={remove} data-testid="rfq-delete"><Trash2 size={14} /> Delete</button>}
    </>
  );

  const path = r && (
    <>
      <RequestPath status={r.status} />
      {r.status === "Awarded" && data.order && (
        <p className="text-sm rounded border border-emerald-300 bg-emerald-50 px-3 py-2" data-testid="rfq-awarded-banner">
          Chosen: {label(r.responses.find((x) => x.id === r.awarded_response_id) || {})}. Vendor order{" "}
          <Link className="font-semibold text-[var(--color-primary)] hover:underline" to={`/manufacturer-orders/${data.order.id}`}>{data.order.order_code}</Link> ({data.order.status}).
        </p>
      )}
      {r.status === "Closed" && <p className="text-sm rounded border px-3 py-2">Closed without an order{r.closed_reason ? `: ${r.closed_reason}` : ""}.</p>}
    </>
  );

  const responses = r?.responses || [];
  const tabs = r ? [
    {
      id: "compare", label: "Compare quotes", count: r.quotes_in || undefined,
      content: <Comparison data={data} label={label} canAward={canCreate && canEdit && open} onAward={setAwarding} />,
    },
    {
      id: "vendors", label: "Vendors", count: responses.length,
      content: (
        <div className="space-y-3" data-testid="rfq-vendors-tab">
          {open && (
            <div className="rounded-lg border bg-[var(--color-surface-muted)] p-3">
              <div className="flex items-center justify-between gap-2 mb-1">
                <h3 className="rec-section-title !mb-0">Message to the vendors</h3>
                <button type="button" className="text-xs text-[var(--color-primary)] inline-flex items-center gap-1" onClick={copyMessage} data-testid="rfq-copy-message"><Copy size={12} /> Copy</button>
              </div>
              <pre className="text-xs whitespace-pre-wrap font-sans" data-testid="rfq-message">{data.message}</pre>
              <p className="text-[11px] text-[var(--color-text-muted)] mt-1">No customer name, phone or price is in it.</p>
            </div>
          )}
          {responses.length === 0 && <p className="text-sm text-[var(--color-text-muted)]">No vendors on this request yet.</p>}
          {responses.map((resp) => (
            <div key={resp.id} className="rounded-lg border p-3" data-testid={`rfq-response-${resp.vendor_code}`}>
              <div className="flex flex-wrap items-start justify-between gap-2">
                <div className="min-w-0">
                  <div className="font-medium">{label(resp)} <StatusPill status={resp.status} testid={`rfq-response-status-${resp.vendor_code}`} /></div>
                  <div className="text-xs text-[var(--color-text-muted)]">
                    {[resp.vendor_name ? resp.vendor_code : "", contacts[resp.vendor_id]?.contact_person, contacts[resp.vendor_id]?.phone,
                      resp.sent_at && `Sent ${fmtDateTime(resp.sent_at)}${resp.sent_via ? ` by ${resp.sent_via}` : ""}`].filter(Boolean).join(" · ")}
                  </div>
                </div>
                {QUOTED.has(resp.status) && (
                  <div className="text-right">
                    <div className="font-mono font-semibold">{inrFull(resp.final_total)}</div>
                    <div className="text-xs text-[var(--color-text-muted)]">{inrFull(resp.actual_amount)} + GST {inrFull(resp.tax_amount)}</div>
                  </div>
                )}
              </div>
              {QUOTED.has(resp.status) && (
                <div className="text-xs text-[var(--color-text-muted)] mt-1">
                  {[resp.vendor_ref && `Their ref ${resp.vendor_ref}`, resp.lead_time_days ? `${resp.lead_time_days} days` : "",
                    resp.valid_until && `valid till ${fmtDate(resp.valid_until)}`, resp.billing_pct != null && resp.billing_pct < 100 ? `${resp.billing_pct}% billed` : ""].filter(Boolean).join(" · ")}
                  {resp.terms && <div className="mt-0.5">{resp.terms}</div>}
                </div>
              )}
              {resp.status === "Declined" && resp.decline_reason && <div className="text-xs text-[var(--color-text-muted)] mt-1">{resp.decline_reason}</div>}
              {canEdit && open && (
                <div className="flex flex-wrap gap-2 mt-2">
                  {["Not sent", "Requested"].includes(resp.status) && (
                    <button type="button" className="lx-btn" onClick={() => sendWhatsApp(resp)} data-testid={`rfq-wa-${resp.vendor_code}`}><MessageCircle size={14} /> {resp.status === "Requested" ? "Remind on WhatsApp" : "Send on WhatsApp"}</button>
                  )}
                  {resp.status === "Not sent" && (
                    <button type="button" className="lx-btn" onClick={() => act(() => api.post(`/vendor-rfqs/${r.id}/vendors/${resp.id}/sent`, { via: "Other" }), "Marked as sent")} data-testid={`rfq-sent-${resp.vendor_code}`}><Send size={14} /> Mark sent</button>
                  )}
                  {resp.status !== "Declined" && (
                    <button type="button" className="lx-btn lx-btn-brand" onClick={() => setQuoting(resp)} data-testid={`rfq-record-${resp.vendor_code}`}><FilePlus2 size={14} /> {QUOTED.has(resp.status) ? "Edit quote" : "Record quote"}</button>
                  )}
                  {canCreate && ["Received", "Expired"].includes(resp.status) && (
                    <button type="button" className="lx-btn" onClick={() => setAwarding(resp)} data-testid={`rfq-choose-${resp.vendor_code}`}><Trophy size={14} /> Choose</button>
                  )}
                  {resp.status !== "Declined" && (
                    <button type="button" className="lx-btn" onClick={() => decline(resp)} data-testid={`rfq-decline-${resp.vendor_code}`}><XCircle size={14} /> Declined</button>
                  )}
                  {["Not sent", "Requested"].includes(resp.status) && (
                    <button type="button" className="lx-btn" onClick={() => act(() => api.delete(`/vendor-rfqs/${r.id}/vendors/${resp.id}`), "Vendor removed")} aria-label={`Remove ${label(resp)}`}><Trash2 size={14} /></button>
                  )}
                </div>
              )}
            </div>
          ))}
        </div>
      ),
    },
    {
      id: "items", label: "Items", count: (r.lines || []).length || undefined,
      content: (
        <div data-testid="rfq-items">
          {(r.lines || []).length === 0 ? <p className="text-sm text-[var(--color-text-muted)] py-2">No separate items: the scope says what is wanted.</p> : (
            <table className="w-full text-sm">
              <thead className="text-[11px] text-[var(--color-text-muted)]"><tr><th className="text-left py-1">#</th><th className="text-left py-1">Item</th><th className="text-left py-1">Size</th><th className="text-right py-1">Qty</th></tr></thead>
              <tbody>
                {r.lines.map((l, i) => (
                  <tr key={l.id} className="border-t border-[var(--color-border)]">
                    <td className="py-1.5">{i + 1}</td>
                    <td className="py-1.5">{l.description}{l.specs && <span className="block text-xs text-[var(--color-text-muted)]">{l.specs}</span>}</td>
                    <td className="py-1.5">{lineSize(l)}</td>
                    <td className="py-1.5 text-right">{fmtQty(l.qty)} {l.unit}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </div>
      ),
    },
    {
      id: "details", label: "Details",
      content: (
        <div data-testid="rfq-details">
          <DetailSection title="Request" fields={[
            { label: "Request no.", value: r.rfq_no },
            { label: "Date", value: fmtDate(r.date) },
            { label: "Status", value: r.status },
            { label: divisionLabel || "Division", value: r.division },
            { label: "Site", value: r.site_location },
            { label: "Client", value: r.client_name },
            { label: "Quotes wanted by", value: fmtDate(r.respond_by) },
            { label: "Goods needed by", value: fmtDate(r.required_by) },
            { label: "Scope", value: r.description, wide: true },
            { label: "Internal notes", value: r.notes, wide: true },
            { label: "Raised by", value: r.by_user },
          ]} />
          <DetailSection title="Decision" fields={[
            { label: "Chosen by", value: r.awarded_by },
            { label: "Chosen on", value: fmtDateTime(r.awarded_at) },
            { label: "Closed by", value: r.closed_by },
            { label: "Closed on", value: fmtDateTime(r.closed_at) },
            { label: "Reason", value: r.closed_reason },
          ]} />
          <DetailSection title="System information" fields={[
            { label: "Created", value: fmtDateTime(r.created_at) },
            { label: "Last changed", value: fmtDateTime(r.updated_at) },
          ]} />
        </div>
      ),
    },
    { id: "history", label: "History", content: <Timeline rows={data.timeline} testid="rfq-timeline" /> },
  ] : [];

  const side = r && (
    <>
      {data.order && <LinkCard title="Vendor order" icon={Factory} to={`/manufacturer-orders/${data.order.id}`} main={data.order.order_code} sub={[data.order.status, data.order.final_total != null ? inrFull(data.order.final_total) : ""].filter(Boolean).join(" · ")} testid="rfq-side-order" />}
      {data.quote && <LinkCard title="Customer quotation" icon={FileText} to={`/quotes/${data.quote.id}`} main={data.quote.display_no || data.quote.quote_no} sub={[data.quote.customer, data.quote.stage, data.quote.grand_total ? inrFull(data.quote.grand_total) : ""].filter(Boolean).join(" · ")} testid="rfq-side-quote" />}
      {data.lead && <LinkCard title="Lead" icon={Target} to={`/leads/${data.lead.id}`} main={data.lead.name} sub={[data.lead.lead_id, data.lead.stage].filter(Boolean).join(" · ")} testid="rfq-side-lead" />}
      {data.project && <LinkCard title="Project" icon={FolderKanban} to={`/projects/${data.project.id}`} main={data.project.project_no} sub={[data.project.customer, data.project.stage].filter(Boolean).join(" · ")} testid="rfq-side-project" />}
      {data.customer && <LinkCard title="Customer" icon={UserRound} to={`/customers/${data.customer.public_id || data.customer.id}`} main={data.customer.name} sub={[data.customer.code, data.customer.phone].filter(Boolean).join(" · ")} testid="rfq-side-customer" />}
      <RelatedCard title="Files (vendors' quotations)" icon={Paperclip} testid="rfq-side-files">
        <AttachmentPanel entity="vendor_rfq" itemId={r.id} />
      </RelatedCard>
    </>
  );

  return (
    <>
      <RecordPage
        objectId="procurement" objectLabel="Quotation Request" breadcrumb={{ label: "Procurement", to: "/procurement" }}
        title={r ? `${r.rfq_no} · ${r.title}` : ""} loading={!r}
        subtitle={r ? [r.client_name, r.date && `Raised ${fmtDate(r.date)}`, r.by_user].filter(Boolean).join(" · ") : ""}
        highlights={highlights} actions={actions} path={path} tabs={tabs} side={side} testid="rfq-page"
      />
      {editing && <RequestForm request={r} onClose={() => setEditing(false)} onSaved={() => { setEditing(false); load(); }} />}
      {quoting && <RecordQuoteDialog rfq={r} response={quoting} label={label(quoting)} onClose={() => setQuoting(null)} onDone={() => { setQuoting(null); load(); }} />}
      {awarding && <AwardDialog rfq={r} response={awarding} label={label(awarding)} onClose={() => setAwarding(null)} onDone={() => { setAwarding(null); load(); }} />}
      {adding && <AddVendorsDialog rfq={r} onClose={() => setAdding(false)} onDone={() => { setAdding(false); load(); }} />}
    </>
  );
}

/** Draft → Sent → Quotes in → Awarded (or Closed), read-only: the request moves by what happens on it. */
function RequestPath({ status }) {
  const steps = status === "Closed" ? [...REQUEST_STAGES.slice(0, 3), "Closed"] : REQUEST_STAGES;
  const at = steps.indexOf(status);
  return (
    <ol className="flex w-full overflow-x-auto rounded-lg border text-xs sm:text-sm" data-testid="rfq-path">
      {steps.map((s, i) => (
        <li key={s} aria-current={i === at ? "step" : undefined}
          className={`flex-1 min-w-[90px] px-3 py-2 text-center font-medium whitespace-nowrap ${i < at ? "bg-emerald-50 text-emerald-800" : i === at ? (s === "Closed" ? "bg-slate-200 text-slate-700" : "bg-[var(--color-primary)] text-white") : "text-[var(--color-text-muted)]"} ${i ? "border-l" : ""}`}>
          {i < at && <Check size={12} className="inline mr-1" />}{s}
        </li>
      ))}
    </ol>
  );
}

/** The vendors' quotes side by side: totals, lead time, validity, and each item's rate with the lowest marked. */
function Comparison({ data, label, canAward, onAward }) {
  const { comparison: c, rfq: r } = data;
  if (!c.vendors.length) {
    return <p className="text-sm text-[var(--color-text-muted)] py-4 text-center" data-testid="rfq-compare-empty">No quotes yet. Send the request to the vendors from the Vendors tab, then record each quote as it comes in.</p>;
  }
  const head = (v) => (
    <div>
      <div className="font-semibold">{label(v)}</div>
      <StatusPill status={v.status} />
      {v.id === c.lowest_id && <span className="ml-1 text-[10px] font-semibold text-emerald-700">LOWEST</span>}
      {v.id === c.fastest_id && <span className="ml-1 text-[10px] font-semibold text-sky-700">FASTEST</span>}
    </div>
  );
  const row = (title, fn, cls = "") => (
    <tr className="border-t border-[var(--color-border)]">
      <th scope="row" className="text-left py-1.5 pr-3 font-normal text-[var(--color-text-muted)] whitespace-nowrap">{title}</th>
      {c.vendors.map((v) => <td key={v.id} className={`py-1.5 px-2 text-right ${cls} ${v.id === c.lowest_id ? "bg-emerald-50" : ""}`}>{fn(v)}</td>)}
    </tr>
  );
  return (
    <div className="overflow-x-auto" data-testid="rfq-compare">
      <table className="w-full text-sm min-w-[480px]">
        <thead><tr><th />{c.vendors.map((v) => <th key={v.id} className="text-right px-2 py-1 align-bottom">{head(v)}</th>)}</tr></thead>
        <tbody>
          {row("Total (with GST)", (v) => inrFull(v.final_total), "font-mono font-semibold")}
          {row("Before GST", (v) => inrFull(v.actual_amount), "font-mono")}
          {row("GST", (v) => `${inrFull(v.tax_amount)}${v.billing_pct != null && v.billing_pct < 100 ? ` (${v.billing_pct}% billed)` : ""}`, "font-mono")}
          {row("Lead time", (v) => (v.lead_time_days ? `${v.lead_time_days} days` : "—"))}
          {row("Valid until", (v) => (v.valid_until ? fmtDate(v.valid_until) : "—"))}
          {row("Their quote no.", (v) => v.vendor_ref || "—")}
          {c.lines.map((ln, i) => (
            <tr key={ln.id} className={`border-t border-[var(--color-border)] ${i === 0 ? "border-t-2" : ""}`}>
              <th scope="row" className="text-left py-1.5 pr-3 font-normal max-w-[220px]">
                <span className="line-clamp-2">{ln.description}</span>
                <span className="block text-[11px] text-[var(--color-text-muted)]">{fmtQty(ln.qty)} {ln.unit} {lineSize(ln) && `· ${lineSize(ln)}`}</span>
              </th>
              {c.vendors.map((v) => {
                const rate = ln.rates[v.id];
                return <td key={v.id} className={`py-1.5 px-2 text-right font-mono ${rate && rate === ln.lowest && c.vendors.length > 1 ? "text-emerald-700 font-semibold" : ""}`}>{rate ? inrFull(rate) : "—"}</td>;
              })}
            </tr>
          ))}
          {canAward && (
            <tr className="border-t border-[var(--color-border)]">
              <th />
              {c.vendors.map((v) => (
                <td key={v.id} className="py-2 px-2 text-right">
                  {["Received", "Expired"].includes(v.status) && (
                    <button type="button" className="lx-btn lx-btn-brand" onClick={() => onAward(r.responses.find((x) => x.id === v.id))} data-testid={`rfq-compare-choose-${v.vendor_code}`}><Trophy size={14} /> Choose</button>
                  )}
                </td>
              ))}
            </tr>
          )}
        </tbody>
      </table>
    </div>
  );
}

function AddVendorsDialog({ rfq, onClose, onDone }) {
  const [vendors, setVendors] = useState([]);
  const [ids, setIds] = useState([]);
  const [q, setQ] = useState("");
  const have = new Set((rfq.responses || []).map((x) => x.vendor_id));
  useEffect(() => { api.get("/vendors").then(({ data }) => setVendors((data || []).filter((v) => v.active !== false))).catch(() => setVendors([])); }, []);
  const shown = vendors.filter((v) => !have.has(v.id) && `${v.name || ""} ${v.code} ${v.vendor_type || ""}`.toLowerCase().includes(q.trim().toLowerCase()));
  const save = async () => {
    try { await api.post(`/vendor-rfqs/${rfq.id}/vendors`, { vendor_ids: ids }); toast.success("Vendors added"); onDone(); }
    catch (e) { toast.error(formatApiError(e.response?.data?.detail) || "Could not add vendors"); }
  };
  return (
    <div className="fixed inset-0 bg-black/40 z-50 flex items-center justify-center p-2 sm:p-4" onClick={onClose}>
      <div role="dialog" aria-modal="true" aria-label="Add vendors" className="bg-white rounded-xl border w-full max-w-md p-5 space-y-3" onClick={(e) => e.stopPropagation()} data-testid="rfq-add-vendors-dialog">
        <h3 className="font-heading font-semibold text-lg">Add vendors</h3>
        <input className="w-full px-3 py-2 rounded-lg border text-sm" placeholder="Search vendors…" value={q} onChange={(e) => setQ(e.target.value)} />
        <div className="max-h-64 overflow-y-auto border rounded-lg divide-y">
          {shown.length === 0 && <p className="text-xs text-[var(--ink-3)] p-3">No other vendors.</p>}
          {shown.map((v) => (
            <label key={v.id} className="flex items-center gap-2 px-3 py-2 text-sm cursor-pointer">
              <input type="checkbox" checked={ids.includes(v.id)} onChange={(e) => setIds((x) => (e.target.checked ? [...x, v.id] : x.filter((y) => y !== v.id)))} />
              <span className="font-medium">{v.name || v.code}</span><span className="text-xs text-[var(--ink-3)]">{[v.name ? v.code : "", v.vendor_type].filter(Boolean).join(" · ")}</span>
            </label>
          ))}
        </div>
        <div className="flex justify-end gap-2">
          <button type="button" className="btn-ghost" onClick={onClose}>Cancel</button>
          <button type="button" className="btn-primary" disabled={!ids.length} onClick={save}>Add {ids.length || ""}</button>
        </div>
      </div>
    </div>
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
