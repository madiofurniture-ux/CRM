import { useCallback, useEffect, useMemo, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import Topbar from "@/components/Topbar";
import SectionTabs from "@/components/SectionTabs";
import api, { formatApiError } from "@/lib/api";
import { validatePhoneForCountry, displayPhone } from "@/lib/phone";
import PhoneField from "@/components/PhoneField";
import { useAuth } from "@/context/AuthContext";
import { toast } from "sonner";
import { X, Search, UserPlus, Link2 } from "lucide-react";
import StaffPicker from "@/components/StaffPicker";
import { fmtDate, inr, todayIST } from "@/lib/format";
import BulkChangeToArchitectDialog from "@/components/BulkChangeToArchitectDialog";

/**
 * Contacts (docs/CONTACTS.md): one card per person, with the roles they play for the company — customer, architect /
 * interior designer, vendor contact, referrer. Customers and architects made anywhere get their card by themselves;
 * here a person is found (a Lightning list view); a row opens their record page (ContactPage.jsx), where they are
 * edited once for every role and given a new role. The Customers and Architects screens stay as they are.
 */
export const ROLE_LABELS = { customer: "Customer", architect: "Architect / Designer", vendor: "Vendor contact", referrer: "Referrer" };
const ROLE_STYLE = {
  customer: "bg-indigo-50 text-indigo-700", architect: "bg-amber-50 text-amber-800",
  vendor: "bg-slate-100 text-slate-700", referrer: "bg-emerald-50 text-emerald-700",
};
const EMPTY = { name: "", phone: "", phone_country_code: "+91", email: "", company: "", address: "", location: "", notes: "" };

export function RoleChips({ roles }) {
  if (!roles?.length) return <span className="text-[11px] text-[var(--ink-3)]">No role yet</span>;
  return (
    <span className="inline-flex flex-wrap gap-1">
      {roles.map((r) => (
        <span key={r} className={`text-[10px] font-semibold px-1.5 py-0.5 rounded ${ROLE_STYLE[r] || ""}`} data-testid={`role-${r}`}>
          {ROLE_LABELS[r] || r}
        </span>
      ))}
    </span>
  );
}

export function ContactForm({ initial, onSaved, onClose, relatedTo }) {
  const { canDo } = useAuth();
  const [form, setForm] = useState({ ...EMPTY, ...initial });
  // `relatedTo` {type, id, name}: a new person related to that customer / architect with a role (Salesforce Account
  // Contact Relationship, docs/CONTACTS.md "Related contacts"). A number that already has a card relates that card.
  const [relRole, setRelRole] = useState("");
  const [saving, setSaving] = useState(false);
  // A new person and what they are to us in one save (step 2b): customer and / or architect, made through the same
  // checks as their own screens.
  const isNew = !initial?.id;
  const [asCustomer, setAsCustomer] = useState(false);
  const [asArchitect, setAsArchitect] = useState(false);
  const [division, setDivision] = useState("Furniture");
  const [archType, setArchType] = useState("Architect");
  const phoneCheck = useMemo(() => validatePhoneForCountry(form.phone, form.phone_country_code), [form.phone, form.phone_country_code]);
  const set = (k) => (e) => setForm((f) => ({ ...f, [k]: e.target.value }));
  const save = async () => {
    if (!form.name.trim()) { toast.error("A contact needs a name"); return; }
    if (!phoneCheck.valid) { toast.error(phoneCheck.message); return; }
    setSaving(true);
    try {
      if (isNew && asCustomer && !form.phone.trim()) { toast.error("A customer needs a mobile number"); setSaving(false); return; }
      const body = Object.fromEntries(Object.keys(EMPTY).map((k) => [k, form[k] ?? ""]));
      if (isNew) {
        body.roles = [asCustomer && { role: "customer", division }, asArchitect && { role: "architect", type: archType }].filter(Boolean);
        if (relatedTo) body.related_to = { type: relatedTo.type, id: relatedTo.id, role: relRole.trim() };
      }
      const { data } = initial?.id ? await api.put(`/contacts/${initial.id}`, body) : await api.post("/contacts", body);
      if (data.problems?.length) toast.warning(`Contact added, but: ${data.problems.join("; ")}`);
      else toast.success(initial?.id ? "Saved" : "Contact added");
      onSaved(data);
    } catch (e) {
      const d = e?.response?.data?.detail;
      if (relatedTo && isNew && e?.response?.status === 409 && d?.existing_id) {
        try {
          const { data } = await api.post(`/contacts/${d.existing_id}/relations`, { type: relatedTo.type, id: relatedTo.id, role: relRole.trim() });
          toast.success(`${d.existing_name || "That person"} already had a contact card: related it`);
          onSaved(data);
        } catch (e2) { toast.error(formatApiError(e2?.response?.data?.detail) || "Couldn't relate the contact"); }
        return;
      }
      toast.error((d && d.message) || formatApiError(d) || "Couldn't save");
    } finally { setSaving(false); }
  };
  const field = (k, label, extra = {}) => (
    <label className="block text-xs text-[var(--ink-2)]">{label}
      <input className="input mt-1 w-full" value={form[k] || ""} onChange={set(k)} data-testid={`contact-${k}`} {...extra} />
    </label>
  );
  return (
    <div className="fixed inset-0 bg-black/40 z-50 flex items-end sm:items-center justify-center sm:p-4" onClick={onClose}>
      <div role="dialog" aria-modal="true" className="bg-white rounded-t-2xl sm:rounded-xl w-full max-w-lg p-5 space-y-3" onClick={(e) => e.stopPropagation()}>
        <div className="flex items-center justify-between">
          <h3 className="font-heading font-semibold">{initial?.id ? "Edit contact" : relatedTo ? `New related contact · ${relatedTo.name || ""}` : "New contact"}</h3>
          <button onClick={onClose} aria-label="Close"><X size={16} /></button>
        </div>
        {initial?.roles?.length ? (
          <p className="text-xs text-[var(--ink-3)]">Name, phone, email and company also change on the person's customer and architect records.</p>
        ) : null}
        <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
          {field("name", "Name *")}
          <div className="block text-xs text-[var(--ink-2)]">Mobile
            <div className="mt-1"><PhoneField value={form.phone} code={form.phone_country_code} invalid={!phoneCheck.valid} testId="contact-phone"
              onChange={(phone) => setForm((f) => ({ ...f, phone }))} onCodeChange={(c) => setForm((f) => ({ ...f, phone_country_code: c || "+91" }))} /></div>
          </div>
          {field("email", "Email", { type: "email" })}
          {field("company", "Company / firm")}
          {field("location", "Area / city")}
          {field("address", "Address")}
        </div>
        {relatedTo && isNew && (
          <label className="block text-xs text-[var(--ink-2)]">Role at {relatedTo.name || "this record"} (e.g. Wife, Site engineer)
            <input className="input mt-1 w-full" value={relRole} onChange={(e) => setRelRole(e.target.value)} maxLength={80} data-testid="contact-relation-role" />
          </label>
        )}
        <label className="block text-xs text-[var(--ink-2)]">Notes
          <textarea className="input mt-1 w-full" rows={2} value={form.notes || ""} onChange={set("notes")} />
        </label>
        {isNew && !relatedTo && (canDo("customers", "create") || canDo("architects", "create")) && (
          <div className="rounded-lg bg-[var(--surface-2)] p-3 space-y-2" data-testid="contact-new-roles">
            <div className="text-xs font-semibold text-[var(--ink-2)]">This person is a…</div>
            {canDo("customers", "create") && (
              <label className="flex flex-wrap items-center gap-2 text-sm">
                <input type="checkbox" checked={asCustomer} onChange={(e) => setAsCustomer(e.target.checked)} data-testid="contact-new-customer" />
                Customer
                {asCustomer && (
                  <select className="input py-1 text-xs" value={division} onChange={(e) => setDivision(e.target.value)} aria-label="Main division">
                    {["Furniture", "MAP", "D&W"].map((d) => <option key={d}>{d}</option>)}
                  </select>
                )}
              </label>
            )}
            {canDo("architects", "create") && (
              <label className="flex flex-wrap items-center gap-2 text-sm">
                <input type="checkbox" checked={asArchitect} onChange={(e) => setAsArchitect(e.target.checked)} data-testid="contact-new-architect" />
                Architect / Interior designer
                {asArchitect && (
                  <select className="input py-1 text-xs" value={archType} onChange={(e) => setArchType(e.target.value)} aria-label="Type">
                    {["Architect", "Designer", "Builder", "Vendor"].map((d) => <option key={d}>{d}</option>)}
                  </select>
                )}
              </label>
            )}
          </div>
        )}
        {!phoneCheck.valid && <p className="text-xs text-red-600">{phoneCheck.message}</p>}
        <div className="flex justify-end gap-2">
          <button className="btn-ghost" onClick={onClose}>Cancel</button>
          <button className="btn-primary disabled:opacity-60" onClick={save} disabled={saving} data-testid="contact-save">{saving ? "Saving…" : "Save"}</button>
        </div>
      </div>
    </div>
  );
}

export function AddRole({ contact, onDone }) {
  const { canDo, user } = useAuth();
  const [role, setRole] = useState("");
  const [extra, setExtra] = useState({ division: "Furniture", type: "Architect", vendor_id: "", vendor_title: "", referrer_note: "" });
  const [vendors, setVendors] = useState([]);
  const [busy, setBusy] = useState(false);
  const isMoney = ["admin", "accountant"].includes(user?.role);
  const has = new Set(contact.roles || []);
  const options = [
    !has.has("customer") && canDo("customers", "create") && "customer",
    !has.has("architect") && canDo("architects", "create") && "architect",
    isMoney && "vendor",
    !has.has("referrer") && "referrer",
  ].filter(Boolean);
  useEffect(() => { if (role === "vendor" && !vendors.length) api.get("/vendors").then(({ data }) => setVendors(data || [])).catch(() => {}); }, [role, vendors.length]);
  if (!options.length) return null;
  const go = async () => {
    setBusy(true);
    try {
      const { data } = await api.post(`/contacts/${contact.id}/roles`, { role, ...extra });
      toast.success(`Added as ${ROLE_LABELS[role].toLowerCase()}`);
      setRole("");
      onDone(data);
    } catch (e) {
      toast.error(formatApiError(e?.response?.data?.detail) || "Couldn't add the role");
    } finally { setBusy(false); }
  };
  return (
    <div className="border border-dashed border-[var(--border)] rounded-lg p-3 space-y-2" data-testid="contact-add-role">
      <div className="text-xs font-semibold text-[var(--ink-2)] flex items-center gap-1"><UserPlus size={13} /> Add a role</div>
      <div className="flex flex-wrap gap-1.5">
        {options.map((r) => (
          <button key={r} onClick={() => setRole(r)} data-testid={`add-role-${r}`}
            className={`text-xs px-2.5 py-1 rounded-full border ${role === r ? "bg-[var(--ink)] text-white border-[var(--ink)]" : "border-[var(--border)]"}`}>
            {ROLE_LABELS[r]}
          </button>
        ))}
      </div>
      {role === "customer" && (
        <label className="block text-xs text-[var(--ink-2)]">Main division
          <select className="input mt-1" value={extra.division} onChange={(e) => setExtra({ ...extra, division: e.target.value })}>
            {["Furniture", "MAP", "D&W"].map((d) => <option key={d}>{d}</option>)}
          </select>
        </label>
      )}
      {role === "architect" && (
        <label className="block text-xs text-[var(--ink-2)]">Type
          <select className="input mt-1" value={extra.type} onChange={(e) => setExtra({ ...extra, type: e.target.value })}>
            {["Architect", "Designer", "Builder", "Vendor"].map((d) => <option key={d}>{d}</option>)}
          </select>
        </label>
      )}
      {role === "vendor" && (
        <div className="grid grid-cols-1 sm:grid-cols-2 gap-2">
          <label className="block text-xs text-[var(--ink-2)]">Vendor
            <select className="input mt-1 w-full" value={extra.vendor_id} onChange={(e) => setExtra({ ...extra, vendor_id: e.target.value })} data-testid="add-role-vendor-id">
              <option value="">Choose…</option>
              {vendors.map((v) => <option key={v.id} value={v.id}>{v.name || v.code}</option>)}
            </select>
          </label>
          <label className="block text-xs text-[var(--ink-2)]">Their job there
            <input className="input mt-1 w-full" value={extra.vendor_title} onChange={(e) => setExtra({ ...extra, vendor_title: e.target.value })} />
          </label>
        </div>
      )}
      {role === "referrer" && (
        <label className="block text-xs text-[var(--ink-2)]">Who they are to us
          <input className="input mt-1 w-full" placeholder="e.g. friend of the owner, past client" value={extra.referrer_note}
                 onChange={(e) => setExtra({ ...extra, referrer_note: e.target.value })} />
        </label>
      )}
      {role && (
        <button className="btn-primary text-sm disabled:opacity-60" disabled={busy || (role === "vendor" && !extra.vendor_id)} onClick={go} data-testid="add-role-save">
          {busy ? "Adding…" : `Add as ${ROLE_LABELS[role].toLowerCase()}`}
        </button>
      )}
    </div>
  );
}

/** The architect role's own fields, edited on the card through the Architects record (PUT /architects/{id}). */
export function ArchitectRole({ contact, architect, onSaved }) {
  const { canDo } = useAuth();
  // The record page sends the architect's own fields; the older card sent only a summary, so look it up then.
  const full = architect && "visited" in architect;
  const pick = (a) => ({ type: a.type || "Architect", assigned_to: a.assigned_to || "", assigned_to_id: a.assigned_to_id || "",
    last_contact: a.last_contact || "", visited: !!a.visited, remarks: a.remarks || "" });
  const [f, setF] = useState(() => (full ? pick(architect) : null));
  useEffect(() => {
    if (full) return undefined;
    let live = true;
    api.get("/architects", { skipCache: false }).then(({ data }) => {
      const a = (data || []).find((x) => x.id === architect.id);
      if (live && a) setF(pick(a));
    }).catch(() => {});
    return () => { live = false; };
  }, [architect.id, full]); // eslint-disable-line react-hooks/exhaustive-deps
  const [saving, setSaving] = useState(false);
  const canEdit = canDo("architects", "edit");
  const save = async () => {
    setSaving(true);
    try {
      await api.put(`/architects/${architect.id}`, f);
      toast.success("Saved");
      onSaved?.();
    } catch (e) { toast.error(formatApiError(e?.response?.data?.detail) || "Couldn't save"); }
    finally { setSaving(false); }
  };
  return (
    <div className="rounded-lg border p-2.5 text-sm space-y-2" data-testid="contact-role-architect">
      <div className="flex items-center justify-between">
        <b>{(f && f.type) || architect.type || "Architect"}{architect.firm ? ` · ${architect.firm}` : ""}</b>
        <Link to={`/architects/${architect.id}`} className="text-xs text-[var(--color-primary)] inline-flex items-center gap-1" data-testid="contact-link-architect"><Link2 size={12} /> Architect 360</Link>
      </div>
      {f && canEdit ? (
        <div className="grid grid-cols-2 gap-2">
          <label className="text-xs text-[var(--ink-2)]">Type
            <select className="input mt-1 w-full" value={f.type} onChange={(e) => setF({ ...f, type: e.target.value })}>
              {["Architect", "Designer", "Builder", "Vendor"].map((d) => <option key={d}>{d}</option>)}
            </select>
          </label>
          <label className="text-xs text-[var(--ink-2)]">Last in touch
            <input type="date" className="input mt-1 w-full" value={f.last_contact} max={todayIST()} onChange={(e) => setF({ ...f, last_contact: e.target.value })} />
          </label>
          <div className="col-span-2 text-xs text-[var(--ink-2)]">Handled by
            <div className="mt-1"><StaffPicker value={f.assigned_to} onChange={(name, u) => setF({ ...f, assigned_to: name, assigned_to_id: u?.id || "" })} testId="contact-architect-owner" /></div>
          </div>
          <label className="col-span-2 flex items-center gap-2 text-xs"><input type="checkbox" checked={f.visited} onChange={(e) => setF({ ...f, visited: e.target.checked })} /> Has visited the showroom</label>
          <label className="col-span-2 text-xs text-[var(--ink-2)]">Remarks
            <textarea className="input mt-1 w-full" rows={2} value={f.remarks} onChange={(e) => setF({ ...f, remarks: e.target.value })} />
          </label>
          <div className="col-span-2 flex justify-end">
            <button className="btn-primary text-xs disabled:opacity-60" disabled={saving} onClick={save} data-testid="contact-architect-save">{saving ? "Saving…" : "Save architect details"}</button>
          </div>
        </div>
      ) : (
        <div className="text-xs text-[var(--ink-3)]">
          {[architect.assigned_to && `Handled by ${architect.assigned_to}`, architect.last_contact && `last in touch ${fmtDate(architect.last_contact)}`].filter(Boolean).join(" · ") || ""}
        </div>
      )}
    </div>
  );
}

/** Admin: give every existing customer and architect a contact card (exact phone matches only), preview first. */
function LinkExisting({ onDone }) {
  const [preview, setPreview] = useState(null);
  const [busy, setBusy] = useState(false);
  const look = async () => {
    setBusy(true);
    try { setPreview((await api.get("/contacts-backfill", { skipCache: true })).data); }
    catch (e) { toast.error(formatApiError(e?.response?.data?.detail) || "Couldn't check"); }
    finally { setBusy(false); }
  };
  const apply = async () => {
    setBusy(true);
    try {
      const { data } = await api.post("/contacts-backfill");
      toast.success(`${data.created} contact${data.created === 1 ? "" : "s"} made, ${data.linked} record${data.linked === 1 ? "" : "s"} linked`
        + (data.visitors_linked ? `, ${data.visitors_linked} walk-in${data.visitors_linked === 1 ? "" : "s"} linked` : ""));
      setPreview(null);
      onDone();
    } catch (e) { toast.error(formatApiError(e?.response?.data?.detail) || "Couldn't link them"); }
    finally { setBusy(false); }
  };
  return (
    <div className="card p-3 text-sm space-y-2" data-testid="contacts-link-existing">
      {!preview ? (
        <div className="flex flex-wrap items-center justify-between gap-2">
          <span className="text-[var(--ink-2)]">Customers and architects added before Contacts existed need a card once.</span>
          <button className="btn-ghost text-sm" onClick={look} disabled={busy} data-testid="contacts-backfill-preview">{busy ? "Checking…" : "Link existing people"}</button>
        </div>
      ) : (
        <>
          <p>
            <b>{preview.create}</b> new card{preview.create === 1 ? "" : "s"} for <b>{preview.link}</b> customer / architect record{preview.link === 1 ? "" : "s"}
            {preview.both ? <>, of which <b>{preview.both}</b> {preview.both === 1 ? "person is" : "people are"} both a customer and an architect (same number)</> : null}
            {preview.visitors ? <>; <b data-testid="contacts-backfill-visitors">{preview.visitors}</b> walk-in{preview.visitors === 1 ? "" : "s"} to link to their card</> : null}.
            Only exact phone matches are joined; nothing else changes.
          </p>
          {preview.check?.length > 0 && (
            <div className="text-xs text-amber-800 bg-amber-50 rounded p-2">
              Left for you to look at ({preview.check.length}): {preview.check.slice(0, 8).map((x) => `${x.name} (${x.why})`).join("; ")}
            </div>
          )}
          <div className="flex gap-2">
            <button className="btn-primary text-sm" onClick={apply} disabled={busy || (!preview.create && !preview.link && !preview.visitors)} data-testid="contacts-backfill-apply">{busy ? "Linking…" : "Link them"}</button>
            <button className="btn-ghost text-sm" onClick={() => setPreview(null)}>Cancel</button>
          </div>
        </>
      )}
    </div>
  );
}

/** Admin, step 2: one id per person (the card, the customer and the architect share it). Preview, run, undo. */
function OneIdPerPerson({ onDone }) {
  const [preview, setPreview] = useState(null);
  const [busy, setBusy] = useState(false);
  const call = async (fn, ok) => {
    setBusy(true);
    try { await fn(); if (ok) toast.success(ok); }
    catch (e) { toast.error(formatApiError(e?.response?.data?.detail) || "Couldn't do that"); }
    finally { setBusy(false); }
  };
  const look = () => call(async () => setPreview((await api.get("/contacts-align", { skipCache: true })).data));
  const apply = () => call(async () => {
    const { data } = await api.post("/contacts-align");
    toast.success(`${data.moved} ${data.moved === 1 ? "person" : "people"} now on one id`);
    setPreview(null); onDone();
  });
  const undo = () => call(async () => {
    const { data } = await api.post("/contacts-align/undo");
    toast.success(`Put back ${data.restored}`);
    setPreview(null); onDone();
  });
  const todo = preview ? preview.cards + preview.architects : 0;
  return (
    <div className="card p-3 text-sm space-y-2" data-testid="contacts-one-id">
      {!preview ? (
        <div className="flex flex-wrap items-center justify-between gap-2">
          <span className="text-[var(--ink-2)]">Step 2: give each person one id across their card, customer and architect records.</span>
          <button className="btn-ghost text-sm" onClick={look} disabled={busy} data-testid="contacts-align-preview">{busy ? "Checking…" : "Check"}</button>
        </div>
      ) : (
        <>
          <p>
            {todo ? <><b>{preview.cards}</b> card{preview.cards === 1 ? "" : "s"} and <b>{preview.architects}</b> architect record{preview.architects === 1 ? "" : "s"} will
              take the person's customer id; every lead, walk-in, project, task, meeting, survey, attachment and link that points at a
              moved architect follows. Customer ids, quotations, orders and payments don't change.</> : "Everyone is already on one id."}
          </p>
          {preview.people?.length > 0 && <p className="text-xs text-[var(--ink-3)]">{preview.people.slice(0, 10).map((p) => p.name).join(", ")}{preview.people.length > 10 ? "…" : ""}</p>}
          {preview.check?.length > 0 && (
            <div className="text-xs text-amber-800 bg-amber-50 rounded p-2">
              Skipped, to look at ({preview.check.length}): {preview.check.slice(0, 8).map((x) => `${x.name} (${x.why})`).join("; ")}
            </div>
          )}
          <p className="text-xs text-[var(--ink-3)]">Take a backup first. The last run can be undone exactly.</p>
          <div className="flex flex-wrap gap-2">
            <button className="btn-primary text-sm disabled:opacity-50" onClick={apply} disabled={busy || !todo} data-testid="contacts-align-apply">{busy ? "Working…" : "Give them one id"}</button>
            {preview.last_run && <button className="btn-ghost text-sm" onClick={undo} disabled={busy} data-testid="contacts-align-undo">Undo last run ({preview.last_run.count})</button>}
            <button className="btn-ghost text-sm" onClick={() => setPreview(null)}>Close</button>
          </div>
        </>
      )}
    </div>
  );
}

/** Admin: a customer's alternate contact, an architect's other contacts and the "People" rows become their own contact
 * cards related to the customer / architect with a role (docs/CONTACTS.md "Related contacts"). Old fields are kept.
 * Preview, run, undo. */
function MoveRelatedPeople({ onDone }) {
  const [preview, setPreview] = useState(null);
  const [busy, setBusy] = useState(false);
  const call = async (fn) => {
    setBusy(true);
    try { await fn(); }
    catch (e) { toast.error(formatApiError(e?.response?.data?.detail) || "Couldn't do that"); }
    finally { setBusy(false); }
  };
  const look = () => call(async () => setPreview((await api.get("/contacts-related", { skipCache: true })).data));
  const apply = () => call(async () => {
    const { data } = await api.post("/contacts-related");
    toast.success(`${data.related} related, ${data.made} new card${data.made === 1 ? "" : "s"}`);
    setPreview(null); onDone();
  });
  const undo = () => call(async () => {
    const { data } = await api.post("/contacts-related/undo");
    toast.success(`Took back ${data.restored}`);
    setPreview(null); onDone();
  });
  return (
    <div className="card p-3 text-sm space-y-2" data-testid="contacts-related-tool">
      {!preview ? (
        <div className="flex flex-wrap items-center justify-between gap-2">
          <span className="text-[var(--ink-2)]">Move alternate contacts and "People" onto their own contact cards, related to the customer or architect.</span>
          <button className="btn-ghost text-sm" onClick={look} disabled={busy} data-testid="contacts-related-preview">{busy ? "Checking…" : "Check"}</button>
        </div>
      ) : (
        <>
          <p data-testid="contacts-related-summary">
            {preview.links ? <><b>{preview.links}</b> {preview.links === 1 ? "person" : "people"} to relate: <b>{preview.new_cards}</b> new
              card{preview.new_cards === 1 ? "" : "s"}, {preview.existing_cards} already on a card
              {preview.by_source?.length ? ` (${preview.by_source.map((b) => `${b.label}: ${b.count}`).join(", ")})` : ""}.
              The old fields stay as they are.</> : "Everyone is already on a contact card."}
          </p>
          {preview.people?.length > 0 && (
            <p className="text-xs text-[var(--ink-3)]">
              {preview.people.slice(0, 10).map((p) => `${p.name}${p.role ? ` (${p.role})` : ""} → ${p.related_to}`).join("; ")}{preview.people.length > 10 ? "…" : ""}
            </p>
          )}
          {preview.check?.length > 0 && (
            <div className="text-xs text-amber-800 bg-amber-50 rounded p-2">
              Skipped, to look at ({preview.check.length}): {preview.check.slice(0, 8).map((x) => `${x.name} (${x.why})`).join("; ")}
            </div>
          )}
          <div className="flex flex-wrap gap-2">
            <button className="btn-primary text-sm disabled:opacity-50" onClick={apply} disabled={busy || !preview.links} data-testid="contacts-related-apply">{busy ? "Working…" : "Move them"}</button>
            {preview.last_run && <button className="btn-ghost text-sm" onClick={undo} disabled={busy} data-testid="contacts-related-undo">Undo last run ({preview.last_run.count})</button>}
            <button className="btn-ghost text-sm" onClick={() => setPreview(null)}>Close</button>
          </div>
        </>
      )}
    </div>
  );
}

/** Admin: find and merge duplicates (the same card twice, two cards for one person, two customers for one number:
 * mostly Tally debtors under another name). Preview with a tick per customer pair, run, undo. docs/CONTACTS.md. */
function CleanUpDuplicates({ onDone }) {
  const [preview, setPreview] = useState(null);
  const [picked, setPicked] = useState({});
  const [busy, setBusy] = useState(false);
  const call = async (fn) => {
    setBusy(true);
    try { await fn(); }
    catch (e) { toast.error(formatApiError(e?.response?.data?.detail) || "Couldn't do that"); }
    finally { setBusy(false); }
  };
  const look = () => call(async () => {
    const { data } = await api.get("/contacts-dedupe", { skipCache: true });
    setPreview(data);
    setPicked(Object.fromEntries((data.customers || []).map((g) => [g.key, !!g.suggest])));
  });
  const ticked = Object.keys(picked).filter((k) => picked[k]);
  const apply = () => call(async () => {
    const { data } = await api.post("/contacts-dedupe", { customer_keys: ticked });
    toast.success(`${data.customers} customer${data.customers === 1 ? "" : "s"} merged, ${data.copies + data.cards} card${data.copies + data.cards === 1 ? "" : "s"} folded`);
    setPreview(null); onDone();
  });
  const undo = () => call(async () => {
    await api.post("/contacts-dedupe/undo");
    toast.success("Last clean-up put back");
    setPreview(null); onDone();
  });
  const cardsTodo = preview ? preview.copies + preview.cards_removed : 0;
  return (
    <div className="card p-3 text-sm space-y-2" data-testid="contacts-dedupe">
      {!preview ? (
        <div className="flex flex-wrap items-center justify-between gap-2">
          <span className="text-[var(--ink-2)]">Duplicates: the same person on two cards, or one customer twice (often from Tally).</span>
          <button className="btn-ghost text-sm" onClick={look} disabled={busy} data-testid="contacts-dedupe-preview">{busy ? "Checking…" : "Find duplicates"}</button>
        </div>
      ) : (
        <>
          <p>
            <b>{preview.copies}</b> repeated card{preview.copies === 1 ? "" : "s"} and <b>{preview.cards_removed}</b> extra
            card{preview.cards_removed === 1 ? "" : "s"} for {preview.card_merges} {preview.card_merges === 1 ? "person" : "people"} will be folded into one card each.
          </p>
          {preview.customers?.length > 0 && (
            <div className="space-y-1">
              <p><b>{preview.customer_groups}</b> phone number{preview.customer_groups === 1 ? " has" : "s have"} more than one customer. Ticked ones are merged into the first:
                every quotation, order, invoice, payment, project and lead follows, and it takes over the Tally ledger.</p>
              <ul className="max-h-72 overflow-auto divide-y divide-[var(--line)] border border-[var(--line)] rounded" data-testid="dedupe-groups">
                {preview.customers.map((g) => (
                  <li key={g.key} className="p-2 flex items-start gap-2">
                    <input type="checkbox" className="mt-1" checked={!!picked[g.key]} aria-label={`Merge ${g.keep.name}`}
                           onChange={(e) => setPicked((p) => ({ ...p, [g.key]: e.target.checked }))} />
                    <div className="min-w-0">
                      <div><b>{g.keep.name}</b>{g.keep.code ? ` (${g.keep.code})` : ""} · {g.keep.records} record{g.keep.records === 1 ? "" : "s"} <span className="text-[var(--ink-3)]">kept</span></div>
                      {g.drop.map((d) => (
                        <div key={d.id} className="text-[var(--ink-2)]">← {d.name}{d.source === "tally" ? " (Tally)" : ""} · {d.records} record{d.records === 1 ? "" : "s"}</div>
                      ))}
                      <div className={`text-xs ${g.suggest ? "text-[var(--ink-3)]" : "text-amber-700"}`}>{g.key} · {g.why}</div>
                    </div>
                  </li>
                ))}
              </ul>
            </div>
          )}
          {preview.check?.length > 0 && (
            <div className="text-xs text-amber-800 bg-amber-50 rounded p-2">
              Left for you to look at ({preview.check.length}): {preview.check.slice(0, 8).map((x) => `${x.name} (${x.why})`).join("; ")}
            </div>
          )}
          <p className="text-xs text-[var(--ink-3)]">Take a backup first. The last clean-up can be undone exactly.</p>
          <div className="flex flex-wrap gap-2">
            <button className="btn-primary text-sm disabled:opacity-50" onClick={apply} disabled={busy || (!cardsTodo && !ticked.length)} data-testid="contacts-dedupe-apply">
              {busy ? "Working…" : `Clean up${ticked.length ? ` (${ticked.length} customer${ticked.length === 1 ? "" : "s"})` : ""}`}</button>
            {preview.last_run && <button className="btn-ghost text-sm" onClick={undo} disabled={busy} data-testid="contacts-dedupe-undo">Undo last clean-up</button>}
            <button className="btn-ghost text-sm" onClick={() => setPreview(null)}>Close</button>
          </div>
        </>
      )}
    </div>
  );
}

// A customer who isn't an architect yet can be ticked for the mass "Change to architect".
const tickable = (r) => (r.roles || []).includes("customer") && !(r.roles || []).includes("architect");

export default function Contacts() {
  const { canDo, user } = useAuth();
  const nav = useNavigate();
  const [rows, setRows] = useState([]);
  const [q, setQ] = useState("");
  // ?role=customer / architect opens a role's view (links from elsewhere in the app).
  const [role, setRole] = useState(() => {
    const r = new URLSearchParams(window.location.search).get("role") || "";
    return Object.keys(ROLE_LABELS).includes(r) ? r : "";
  });
  const [counts, setCounts] = useState(null);
  const [adding, setAdding] = useState(false);
  const [loading, setLoading] = useState(true);

  const load = useCallback(() => {
    const params = new URLSearchParams();
    if (q.trim()) params.set("q", q.trim());
    if (role) params.set("role", role);
    const qs = params.toString();
    setLoading(true);
    return api.get(`/contacts${qs ? `?${qs}` : ""}`, { skipCache: true })
      .then(({ data }) => setRows(data || [])).catch(() => setRows([])).finally(() => setLoading(false));
  }, [q, role]);
  useEffect(() => { const t = setTimeout(load, 250); return () => clearTimeout(t); }, [load]);
  const loadCounts = useCallback(() => api.get("/contacts-summary", { skipCache: true })
    .then(({ data }) => setCounts(data)).catch(() => setCounts(null)), []);
  useEffect(() => { loadCounts(); }, [loadCounts]);

  const canCreate = canDo("customers", "create") || canDo("architects", "create");
  // Mass "Change to architect" (Salesforce list view: tick rows → action). Only customers who aren't architects yet
  // can be ticked; whoever may edit contact information may run it (same rule as the card's own button).
  const canChange = canDo("customers", "edit") || canDo("architects", "edit");
  const [selected, setSelected] = useState(() => new Set());
  const [bulk, setBulk] = useState(false);
  const shownTickable = useMemo(() => rows.filter(tickable), [rows]);
  useEffect(() => {
    setSelected((cur) => {
      if (!cur.size) return cur;
      const shown = new Set(shownTickable.map((r) => r.id));
      const next = new Set([...cur].filter((id) => shown.has(id)));
      return next.size === cur.size ? cur : next;
    });
  }, [shownTickable]);
  const toggle = (id) => setSelected((cur) => { const n = new Set(cur); if (n.has(id)) n.delete(id); else n.add(id); return n; });
  const allTicked = shownTickable.length > 0 && shownTickable.every((r) => selected.has(r.id));
  const toggleAll = () => setSelected(allTicked ? new Set() : new Set(shownTickable.map((r) => r.id)));
  const picked = rows.filter((r) => selected.has(r.id));
  // A row opens the person's record page (Salesforce: list view → record), not a panel beside the list.
  const open = (cid) => nav(`/contacts/${cid}`);
  // Role filters with nobody in them are left out (Vendor contact / Referrer are rarely used); the one picked stays.
  const roleChips = ["", ...Object.keys(ROLE_LABELS)].filter((r) => !r || r === role || typeof counts?.all !== "number" || (counts[r] ?? 0) > 0);
  const detail = (r) => {
    if (r.customer && (role === "customer" || !role)) {
      return [r.customer.code, r.customer.stage || "Prospect", r.customer.division, r.customer.lifetime_value ? inr(r.customer.lifetime_value) : ""].filter(Boolean).join(" · ");
    }
    if (r.architect) {
      return [r.architect.type, r.architect.assigned_to && `handled by ${r.architect.assigned_to}`, r.architect.last_contact && `last in touch ${fmtDate(r.architect.last_contact)}`].filter(Boolean).join(" · ");
    }
    return "";
  };

  return (
    <>
      <Topbar title="Contacts" subtitle={`${rows.length} people`} onAdd={canCreate ? () => setAdding(true) : undefined} addLabel="New contact" />
      <SectionTabs group="contacts" />
      <div className="px-3 sm:px-6 pb-6 space-y-3">
        {user?.role === "admin" && (
          // One-off set-up (new people are linked by themselves), so folded away from the everyday list.
          <details className="text-sm" data-testid="contacts-setup-tools">
            <summary className="cursor-pointer text-xs text-[var(--ink-3)] select-none">Set-up and clean-up tools (administrator)</summary>
            <div className="space-y-2 mt-2">
              <CleanUpDuplicates onDone={load} />
              <LinkExisting onDone={load} />
              <OneIdPerPerson onDone={load} />
              <MoveRelatedPeople onDone={load} />
            </div>
          </details>
        )}
        <div className="flex flex-wrap items-center gap-2">
          <div className="relative flex-1 min-w-[200px]">
            <Search size={14} className="absolute left-2.5 top-1/2 -translate-y-1/2 text-[var(--ink-3)]" />
            <input className="input w-full pl-8" placeholder="Search name, company, email or phone" value={q}
                   onChange={(e) => setQ(e.target.value)} data-testid="contacts-search" />
          </div>
          <div className="flex flex-wrap gap-1" role="group" aria-label="Role">
            {roleChips.map((r) => (
              <button key={r || "all"} onClick={() => setRole(r)} data-testid={`contacts-role-${r || "all"}`}
                className={`text-xs px-2.5 py-1 rounded-full border ${role === r ? "bg-[var(--ink)] text-white border-[var(--ink)]" : "border-[var(--border)]"}`}>
                {r ? ROLE_LABELS[r] : "All"}{counts ? ` ${counts[r || "all"] ?? 0}` : ""}
              </button>
            ))}
          </div>
        </div>
        {canChange && picked.length > 0 && (
          <div className="px-3 py-2 rounded-lg border border-[var(--color-primary)] bg-[var(--color-primary-soft,#eef4ff)] flex flex-wrap items-center gap-2 text-sm"
               role="region" aria-label="Selected contacts" data-testid="contacts-bulk-bar">
            <b>{picked.length} selected</b>
            {!allTicked && <button type="button" className="text-[var(--color-primary)] underline" onClick={toggleAll}>Select all {shownTickable.length} customers</button>}
            <div className="flex-1" />
            <button type="button" className="lx-btn" onClick={() => setBulk(true)} data-testid="contacts-bulk-architect">Change to architect</button>
            <button type="button" className="text-xs text-[var(--ink-3)] underline" onClick={() => setSelected(new Set())} data-testid="contacts-bulk-clear">Clear</button>
          </div>
        )}
        <div className="card overflow-x-auto">
          <table className="w-full text-sm" data-testid="contacts-list">
            <thead>
              <tr className="text-left text-[11px] uppercase tracking-wide text-[var(--ink-3)] border-b border-[var(--border)]">
                {canChange && (
                  <th className="pl-3 pr-1 py-2 w-8" aria-label="Select">
                    <input type="checkbox" checked={allTicked} disabled={!shownTickable.length} onChange={toggleAll}
                           aria-label="Select all customers listed" title="Select all customers listed" data-testid="contacts-select-all" />
                  </th>
                )}
                <th className="px-3 py-2 font-semibold">Name</th>
                <th className="px-3 py-2 font-semibold hidden md:table-cell">Phone</th>
                <th className="px-3 py-2 font-semibold hidden lg:table-cell">Email</th>
                <th className="px-3 py-2 font-semibold hidden lg:table-cell">Company</th>
                <th className="px-3 py-2 font-semibold">Roles</th>
                <th className="px-3 py-2 font-semibold hidden xl:table-cell">Details</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-[var(--border)]">
              {!loading && rows.length === 0 && (
                <tr><td colSpan={canChange ? 7 : 6} className="p-6 text-sm text-[var(--ink-3)] text-center">
                  No contacts {q || role ? "match" : "yet"}. Customers and architects you add get a card here by themselves.
                </td></tr>
              )}
              {rows.map((r) => (
                <tr key={r.id} onClick={() => open(r.id)} data-testid="contact-row" className="cursor-pointer hover:bg-[var(--surface-hover)]">
                  {canChange && (
                    <td className="pl-3 pr-1 py-2.5 w-8" onClick={(e) => e.stopPropagation()}>
                      {tickable(r) && (
                        <input type="checkbox" checked={selected.has(r.id)} onChange={() => toggle(r.id)}
                               aria-label={`Select ${r.name}`} data-testid="contact-row-select" />
                      )}
                    </td>
                  )}
                  <td className="px-3 py-2.5 min-w-0">
                    <Link to={`/contacts/${r.id}`} onClick={(e) => e.stopPropagation()} className="font-medium text-[var(--color-primary)] hover:underline" data-testid="contact-row-open">{r.name}</Link>
                    {/* On a phone the hidden columns fold under the name. */}
                    <span className="block text-xs text-[var(--ink-3)] truncate md:hidden">{[displayPhone(r.phone, r.phone_country_code), r.company].filter(Boolean).join(" · ")}</span>
                    {detail(r) && <span className="block text-xs text-[var(--ink-2)] truncate xl:hidden" data-testid={r.customer && (role === "customer" || !role) ? "contact-row-customer" : "contact-row-architect"}>{detail(r)}</span>}
                  </td>
                  <td className="px-3 py-2.5 font-mono text-[var(--ink-2)] hidden md:table-cell whitespace-nowrap">{displayPhone(r.phone, r.phone_country_code)}</td>
                  <td className="px-3 py-2.5 text-[var(--ink-2)] hidden lg:table-cell">{r.email}</td>
                  <td className="px-3 py-2.5 text-[var(--ink-2)] hidden lg:table-cell">{r.company}</td>
                  <td className="px-3 py-2.5"><RoleChips roles={r.roles} /></td>
                  <td className="px-3 py-2.5 text-xs text-[var(--ink-2)] hidden xl:table-cell">{detail(r)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>
      {bulk && <BulkChangeToArchitectDialog kind="contact" people={picked.map((r) => ({ id: r.id, name: r.name }))}
                                            onClose={() => setBulk(false)}
                                            onDone={() => { setSelected(new Set()); load(); loadCounts(); }} />}
      {adding && <ContactForm initial={{}} onClose={() => setAdding(false)}
                              onSaved={(data) => { setAdding(false); loadCounts(); open(data.id); }} />}
    </>
  );
}
