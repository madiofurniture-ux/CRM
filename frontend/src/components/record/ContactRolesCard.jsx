import { useCallback, useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { Contact, X } from "lucide-react";
import { toast } from "sonner";
import { RelatedCard } from "@/components/record/RecordPage";
import api, { formatApiError } from "@/lib/api";
import { displayPhone } from "@/lib/phone";
import PhoneField from "@/components/PhoneField";

// Where a record type opens (docs/CONTACTS.md "Contacts on every record").
export const RECORD_HREF = {
  lead: (id) => `/leads/${id}`, quote: (id) => `/quotes/${id}`, project: (id) => `/projects/${id}`,
  sale: () => "/sales", visitor: () => "/visitors",
};
export const RECORD_LABEL = { lead: "Lead", quote: "Quotation", sale: "Sales order", project: "Project", visitor: "Walk-in" };
const KIND_NOTE = { architect: "Architect", account: "Related to the customer", record: "" };

/**
 * The Contacts related list on a walk-in, lead, quotation, order or project (Salesforce's Contact Roles):
 * GET /records/{entity}/{id}/contact-roles. Lists the record's own Contact (the customer's card), its architect, the
 * people added to this record with a role, and the people related to its customer; each opens their Contact page.
 * "Add" puts an existing contact (search) or a new person on this record with a role; × takes them off it again.
 */
export default function ContactRolesCard({ entity, id, testid = "contact-roles" }) {
  const [data, setData] = useState(null);
  const [adding, setAdding] = useState(false);

  const load = useCallback(() => {
    api.get(`/records/${entity}/${id}/contact-roles`, { skipCache: true })
      .then(({ data }) => setData(data)).catch(() => setData({ contacts: [], can_view: false }));
  }, [entity, id]);
  useEffect(() => { if (id) load(); }, [id, load]);

  if (!data || !data.can_view) return null;
  const rows = data.contacts || [];

  const remove = async (cid) => {
    try {
      const { data: out } = await api.delete(`/records/${entity}/${id}/contact-roles/${cid}`);
      setData(out); toast.success("Taken off this record");
    } catch (e) { toast.error(formatApiError(e?.response?.data?.detail) || "Couldn't remove it"); }
  };

  return (
    <RelatedCard title="Contacts" count={rows.length} icon={Contact} testid={testid}
      action={data.can_add ? <button type="button" className="lx-btn" onClick={() => setAdding((v) => !v)} data-testid={`${testid}-add`}>{adding ? "Close" : "Add"}</button> : null}>
      {adding && <AddContactRole entity={entity} id={id} testid={testid} onDone={(out) => { setData(out); setAdding(false); }} />}
      <div className="divide-y divide-[var(--color-border)]" data-testid={`${testid}-list`}>
        {rows.map((p) => (
          <div key={p.id} className="flex items-center justify-between gap-2 py-2 px-1">
            <Link to={`/contacts/${p.id}`} className="min-w-0 hover:underline" data-testid={`${testid}-row`}>
              <div className="text-sm font-medium text-[var(--color-primary)] truncate">{p.name || p.phone}</div>
              <div className="text-xs text-[var(--color-text-muted)] truncate">
                {[p.role, KIND_NOTE[p.kind] && KIND_NOTE[p.kind] !== p.role ? KIND_NOTE[p.kind] : "", displayPhone(p.phone, p.phone_country_code)].filter(Boolean).join(" · ")}
              </div>
            </Link>
            {p.removable && data.can_add && (
              <button type="button" className="p-1 text-[var(--color-text-muted)] hover:text-[var(--color-danger)]" title="Take off this record"
                      aria-label={`Take ${p.name} off this record`} onClick={() => remove(p.id)} data-testid={`${testid}-remove`}><X size={14} /></button>
            )}
          </div>
        ))}
        {!rows.length && <p className="text-sm text-[var(--color-text-muted)] py-3 text-center">No contacts on this {RECORD_LABEL[entity]?.toLowerCase() || "record"} yet.</p>}
      </div>
    </RelatedCard>
  );
}

/** Pick an existing contact (search by name / number) or type a new person, plus their role on this record. */
function AddContactRole({ entity, id, onDone, testid }) {
  const [q, setQ] = useState("");
  const [found, setFound] = useState([]);
  const [picked, setPicked] = useState(null);
  const [name, setName] = useState("");
  const [phone, setPhone] = useState("");
  const [code, setCode] = useState("+91");
  const [role, setRole] = useState("");
  const [saving, setSaving] = useState(false);

  useEffect(() => {
    const text = q.trim();
    if (text.length < 2 || picked) { setFound([]); return undefined; }
    const t = setTimeout(() => {
      api.get(`/contacts?q=${encodeURIComponent(text)}`, { skipCache: true })
        .then(({ data }) => setFound((data || []).slice(0, 8))).catch(() => setFound([]));
    }, 250);
    return () => clearTimeout(t);
  }, [q, picked]);

  const save = async (e) => {
    e.preventDefault();
    const body = picked ? { contact_id: picked.id, role } : { name: name || q, phone, phone_country_code: code, role };
    setSaving(true);
    try {
      const { data } = await api.post(`/records/${entity}/${id}/contact-roles`, body);
      toast.success("Contact added"); onDone(data);
    } catch (err) { toast.error(formatApiError(err?.response?.data?.detail) || "Couldn't add the contact"); }
    finally { setSaving(false); }
  };

  const input = "w-full px-2.5 py-1.5 rounded-md border border-[var(--color-border)] bg-[var(--color-surface)] text-sm";
  return (
    <form onSubmit={save} className="space-y-2 py-2 border-b border-[var(--color-border)] mb-1" data-testid={`${testid}-form`}>
      {picked ? (
        <div className="flex items-center justify-between text-sm rounded-md bg-[var(--color-surface-muted)] px-2 py-1.5">
          <span><b>{picked.name}</b>{picked.phone ? ` · ${displayPhone(picked.phone, picked.phone_country_code)}` : ""}</span>
          <button type="button" className="text-xs text-[var(--color-primary)]" onClick={() => setPicked(null)}>Change</button>
        </div>
      ) : (
        <>
          <input className={input} placeholder="Search contacts by name or number" value={q} onChange={(e) => setQ(e.target.value)}
                 aria-label="Search contacts" data-testid={`${testid}-search`} />
          {found.length > 0 && (
            <div className="rounded-md border border-[var(--color-border)] divide-y divide-[var(--color-border)]">
              {found.map((c) => (
                <button key={c.id} type="button" className="block w-full text-left px-2 py-1.5 text-sm hover:bg-[var(--color-surface-muted)]"
                        onClick={() => setPicked(c)} data-testid={`${testid}-option`}>
                  {c.name}<span className="text-xs text-[var(--color-text-muted)]">{c.phone ? ` · ${displayPhone(c.phone, c.phone_country_code)}` : ""}</span>
                </button>
              ))}
            </div>
          )}
          {q.trim().length >= 2 && !found.length && (
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-2">
              <input className={input} placeholder="New person's name" value={name || q} onChange={(e) => setName(e.target.value)} aria-label="Name" />
              <PhoneField value={phone} code={code} onChange={setPhone} onCodeChange={setCode} placeholder="Phone (optional)" ariaLabel="Phone"
                          testId={`${testid}-phone`} />
            </div>
          )}
        </>
      )}
      <input className={input} placeholder="Role here (e.g. Site engineer, Decision maker)" value={role} onChange={(e) => setRole(e.target.value)}
             aria-label="Role on this record" data-testid={`${testid}-role`} />
      <button type="submit" className="lx-btn lx-btn-brand" disabled={saving || (!picked && q.trim().length < 2)} data-testid={`${testid}-save`}>
        {saving ? "Adding…" : "Add to this record"}
      </button>
    </form>
  );
}
