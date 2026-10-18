import { useCallback, useEffect, useState } from "react";
import { Building2, Link2, Unlink, Plus } from "lucide-react";
import { toast } from "sonner";
import api, { formatApiError } from "@/lib/api";

const field = "w-full px-3 py-2 rounded-lg border border-[var(--border)] bg-white text-sm outline-none focus:border-[var(--brand)]";
const LUCENTE = { name: "Lucente Kitchens", slug: "lucente", display_name: "Lucente Kitchens", admin_username: "lucente-admin",
                  primary_color: "#2B2B2B", secondary_color: "#C9A55C", divisions: "Kitchens: Lucente Kitchens\nWardrobes: Lucente Wardrobes" };

/**
 * Platform owner only (the server refuses everyone else, and this panel hides itself then): the companies on this
 * CRM, adding one (with its branding and divisions), and linking a person's accounts in two companies so the header
 * switcher can move between them.
 */
export default function PlatformCompanies() {
  const [companies, setCompanies] = useState(null);
  const [links, setLinks] = useState([]);
  const [adding, setAdding] = useState(false);
  const [form, setForm] = useState({ ...LUCENTE, admin_pin: "" });
  const [pair, setPair] = useState({ username_a: "", username_b: "" });
  const [created, setCreated] = useState(null);

  const load = useCallback(() => {
    api.get("/tenants", { skipCache: true }).then(({ data }) => setCompanies(data || [])).catch(() => setCompanies(false));
    api.get("/platform/account-links", { skipCache: true }).then(({ data }) => setLinks(data || [])).catch(() => setLinks([]));
  }, []);
  useEffect(load, [load]);
  if (!companies) return null;

  const create = async () => {
    const divisions = form.divisions.split("\n").map((l) => l.trim()).filter(Boolean)
      .map((l) => { const [slug, name] = l.split(":").map((x) => x.trim()); return { slug, name: name || slug }; });
    try {
      const { data } = await api.post("/tenants", { ...form, divisions });
      setCreated(data);
      setAdding(false);
      load();
    } catch (e) { toast.error(formatApiError(e?.response?.data?.detail) || "Couldn't add the company"); }
  };
  const link = async () => {
    try { await api.post("/platform/account-links", pair); toast.success("Accounts linked"); setPair({ username_a: "", username_b: "" }); load(); }
    catch (e) { toast.error(formatApiError(e?.response?.data?.detail) || "Couldn't link"); }
  };
  const unlink = async (l) => {
    if (!window.confirm(`Unlink ${l.a.username} and ${l.b.username}?`)) return;
    await api.delete(`/platform/account-links/${l.a.id}/${l.b.id}`).then(load).catch(() => toast.error("Couldn't unlink"));
  };

  return (
    <div className="bg-[var(--surface)] border border-blue-100/80 rounded-2xl p-5 space-y-5" data-testid="platform-companies">
      <div>
        <div className="flex items-center justify-between mb-2">
          <div className="font-heading font-semibold text-sm flex items-center gap-2"><Building2 size={15} /> Companies on this CRM</div>
          {!adding && <button type="button" className="btn-ghost text-xs" onClick={() => setAdding(true)} data-testid="company-add"><Plus size={13} /> Add company</button>}
        </div>
        <p className="text-xs text-[var(--ink-3)] mb-2">Each company has its own customers, quotations, stock, staff and settings. Nothing is shared between them.</p>
        <ul className="divide-y divide-[var(--border-light)] text-sm">
          {companies.map((t) => (
            <li key={t.id} className="py-2 flex items-center gap-2">
              <span className="w-3 h-3 rounded-full border" style={{ background: t.primary_color || "#0062D2" }} />
              <span className="font-medium">{t.display_name || t.name}</span>
              <span className="text-xs font-mono text-[var(--ink-3)]">{t.id}</span>
              <span className="ml-auto text-xs text-[var(--ink-3)]">{t.users} users · {t.records} records</span>
            </li>
          ))}
        </ul>
        {created && (
          <div className="mt-3 p-3 rounded-lg bg-emerald-50 border border-emerald-200 text-sm" role="status">
            Added <b>{created.tenant.name}</b>. First admin login: <span className="font-mono">{created.admin_username}</span>, PIN{" "}
            <span className="font-mono">{created.admin_pin}</span>. Hand it over privately and have them change it; it isn't shown again.
          </div>
        )}
        {adding && (
          <div className="mt-3 grid grid-cols-1 sm:grid-cols-2 gap-3 p-3 rounded-lg border border-[var(--border)]" data-testid="company-form">
            {[["name", "Company name"], ["slug", "Company id (short, lower case)"], ["display_name", "Name shown in the app"],
              ["admin_username", "First admin username"], ["admin_pin", "First admin PIN (blank = random)"]].map(([k, l]) => (
              <label key={k} className="block text-xs text-[var(--ink-3)]">{l}
                <input value={form[k]} onChange={(e) => setForm({ ...form, [k]: e.target.value })} className={`${field} mt-1`} />
              </label>
            ))}
            <div className="flex gap-3">
              {[["primary_color", "Accent"], ["secondary_color", "Second colour"]].map(([k, l]) => (
                <label key={k} className="block text-xs text-[var(--ink-3)]">{l}
                  <input type="color" value={form[k]} onChange={(e) => setForm({ ...form, [k]: e.target.value })} className="block mt-1 h-9 w-14 rounded border" />
                </label>
              ))}
            </div>
            <label className="block text-xs text-[var(--ink-3)] sm:col-span-2">Divisions, one per line as "Slug: Name"
              <textarea rows={3} value={form.divisions} onChange={(e) => setForm({ ...form, divisions: e.target.value })} className={`${field} mt-1 font-mono`} />
            </label>
            <div className="sm:col-span-2 flex justify-end gap-2">
              <button type="button" className="btn-ghost" onClick={() => setAdding(false)}>Cancel</button>
              <button type="button" className="btn-primary" onClick={create} disabled={!form.name.trim()} data-testid="company-create">Add company</button>
            </div>
          </div>
        )}
      </div>

      <div>
        <div className="font-heading font-semibold text-sm flex items-center gap-2 mb-1"><Link2 size={15} /> Linked accounts</div>
        <p className="text-xs text-[var(--ink-3)] mb-2">
          A person who works for two companies has an account in each. Link the two (usernames) and they get a company
          switcher in the header. Only people's own accounts can be linked, not shared role logins.
        </p>
        <ul className="text-sm space-y-1 mb-3">
          {links.length === 0 && <li className="text-xs text-[var(--ink-3)]">No linked accounts yet.</li>}
          {links.map((l) => (
            <li key={`${l.a.id}-${l.b.id}`} className="flex items-center gap-2">
              <span className="font-mono">{l.a.username}</span><span className="text-xs text-[var(--ink-3)]">({l.a.tenant_id})</span>
              <span>⇄</span>
              <span className="font-mono">{l.b.username}</span><span className="text-xs text-[var(--ink-3)]">({l.b.tenant_id})</span>
              <button type="button" onClick={() => unlink(l)} className="ml-auto p-1 rounded text-[var(--danger)] hover:bg-[var(--danger-soft)]" aria-label="Unlink"><Unlink size={13} /></button>
            </li>
          ))}
        </ul>
        <div className="flex flex-wrap gap-2">
          <input value={pair.username_a} onChange={(e) => setPair({ ...pair, username_a: e.target.value })} placeholder="Username in one company" className={`${field} flex-1 min-w-[10rem]`} aria-label="First username" />
          <input value={pair.username_b} onChange={(e) => setPair({ ...pair, username_b: e.target.value })} placeholder="Their username in the other" className={`${field} flex-1 min-w-[10rem]`} aria-label="Second username" />
          <button type="button" className="btn-primary" onClick={link} disabled={!pair.username_a.trim() || !pair.username_b.trim()} data-testid="link-accounts">Link</button>
        </div>
      </div>
    </div>
  );
}
