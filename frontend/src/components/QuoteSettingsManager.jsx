import { useEffect, useState } from "react";
import { toast } from "sonner";
import { ImagePlus, Plus, Trash2, X } from "lucide-react";
import api, { formatApiError } from "@/lib/api";
import { shrinkImage } from "@/lib/image";
import { useAuth } from "@/context/AuthContext";

/** Master Data → Quotations: the markup that turns a manufacturer's rate
 * into the customer rate and the one vendor catalogue prices are imported at
 * (only people who can see landing prices see them),
 * the quotation number prefix (each company its own, e.g. AF / LK),
 * the aluminium rate new Doors & Windows quotations print, and the D&W
 * typology library (name, pattern, diagram) every line picks from. */
export default function QuoteSettingsManager() {
  const { user } = useAuth();
  const isAdmin = user?.role === "admin";
  const [st, setSt] = useState(null);
  const [saving, setSaving] = useState("");
  useEffect(() => {
    api.get("/quote-settings", { skipCache: true }).then(({ data }) => setSt(data)).catch(() => setSt({ typologies: [] }));
  }, []);
  if (!st) return <div className="text-sm text-[var(--ink-3)]">Loading quotation settings…</div>;

  const save = async (part, label) => {
    setSaving(label);
    try {
      const { data } = await api.put("/quote-settings", part);
      setSt(data);
      toast.success(`${label} saved`);
    } catch (e) { toast.error(formatApiError(e.response?.data?.detail) || "Couldn't save"); }
    finally { setSaving(""); }
  };
  const field = "px-2.5 py-1.5 rounded-md border border-[var(--border)] text-sm bg-white";

  return (
    <section className="bg-[var(--surface)] border border-[var(--border)] rounded-xl p-4 space-y-5" data-testid="quote-settings">
      <div>
        <h3 className="font-heading font-semibold">Quotations</h3>
        <p className="text-xs text-[var(--ink-3)]">How quotations are priced and what Doors &amp; Windows lines pick from.{!isAdmin && " Only an admin can change these."}</p>
      </div>

      <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
        {st.markup && (
          <div className="space-y-2" data-testid="quote-settings-markup">
            <div className="text-sm font-medium">Markup on the manufacturer's rate</div>
            <p className="text-xs text-[var(--ink-3)]">Customer rate = MFG rate × markup, on lines that carry an MFG rate. 0 switches it off. Only people who can see landing prices see this.</p>
            <div className="flex flex-wrap gap-3">
              {Object.entries(st.markup).map(([div, v]) => (
                <label key={div} className="text-xs text-[var(--ink-3)]">
                  {div}
                  <input type="number" step="0.05" min="0" defaultValue={v} disabled={!isAdmin} id={`markup-${div}`}
                         className={`${field} w-20 block text-right`} data-testid={`quote-markup-${div}`} />
                </label>
              ))}
              {isAdmin && (
                <button type="button" className="btn-ghost self-end text-sm" disabled={saving === "Markup"}
                        onClick={() => save({ markup: Object.fromEntries(Object.keys(st.markup).map((d) => [d, document.getElementById(`markup-${d}`)?.value || 0])) }, "Markup")}>
                  Save markup
                </button>
              )}
            </div>
          </div>
        )}
        {st.catalogue_markup && (
          <div className="space-y-2" data-testid="quote-settings-catalogue-markup">
            <div className="text-sm font-medium">Markup on vendor catalogue prices</div>
            <p className="text-xs text-[var(--ink-3)]">Virtual Catalogue price = the vendor's (landing) price × markup, rounded up to ₹10, when a vendor's catalogue is imported; 0 uses the markup above. Only people who can see landing prices see this.</p>
            <div className="flex flex-wrap gap-3">
              {Object.entries(st.catalogue_markup).map(([div, v]) => (
                <label key={div} className="text-xs text-[var(--ink-3)]">
                  {div}
                  <input type="number" step="0.05" min="0" defaultValue={v} disabled={!isAdmin} id={`cat-markup-${div}`}
                         className={`${field} w-20 block text-right`} data-testid={`quote-catalogue-markup-${div}`} />
                </label>
              ))}
              {isAdmin && (
                <button type="button" className="btn-ghost self-end text-sm" disabled={saving === "Catalogue markup"}
                        onClick={() => save({ catalogue_markup: Object.fromEntries(Object.keys(st.catalogue_markup).map((d) => [d, document.getElementById(`cat-markup-${d}`)?.value || 0])) }, "Catalogue markup")}>
                  Save markup
                </button>
              )}
            </div>
          </div>
        )}
        <div className="space-y-2">
          <div className="text-sm font-medium">Aluminium 6063 rate (₹ per kg)</div>
          <p className="text-xs text-[var(--ink-3)]">New Doors &amp; Windows quotations start with it and print it in their terms; each quotation can change its own.</p>
          <div className="flex gap-2">
            <input defaultValue={st.aluminium_rate} disabled={!isAdmin} id="alu-rate" placeholder="e.g. 480"
                   className={`${field} w-28 text-right`} data-testid="quote-aluminium-rate" />
            {isAdmin && <button type="button" className="btn-ghost text-sm" disabled={saving === "Aluminium rate"}
                                onClick={() => save({ aluminium_rate: document.getElementById("alu-rate")?.value || "" }, "Aluminium rate")}>Save</button>}
          </div>
        </div>
        <div className="space-y-2">
          <div className="text-sm font-medium">Quotation number prefix</div>
          <p className="text-xs text-[var(--ink-3)]">New quotations are numbered {st.quote_no_prefix || "AF"}-YYMM-NNN when saved. Each prefix keeps its own running number; saved quotations keep theirs.</p>
          <div className="flex gap-2">
            <input defaultValue={st.quote_no_prefix} disabled={!isAdmin} id="quote-no-prefix" maxLength={6} placeholder="e.g. AF"
                   className={`${field} w-28 uppercase`} data-testid="quote-no-prefix" />
            {isAdmin && <button type="button" className="btn-ghost text-sm" disabled={saving === "Quotation number prefix"}
                                data-testid="quote-no-prefix-save"
                                onClick={() => save({ quote_no_prefix: document.getElementById("quote-no-prefix")?.value || "" }, "Quotation number prefix")}>Save</button>}
          </div>
        </div>
        <div className="space-y-2">
          <div className="text-sm font-medium">Line discount limit (%)</div>
          <p className="text-xs text-[var(--ink-3)]">A quotation line discounted by more than this off its unit price needs an admin&apos;s approval before the quotation can become an order.</p>
          <div className="flex gap-2">
            <input type="number" min="0" max="100" step="1" defaultValue={st.line_discount_limit} disabled={!isAdmin} id="line-disc-limit"
                   className={`${field} w-28 text-right`} data-testid="quote-line-discount-limit" />
            {isAdmin && <button type="button" className="btn-ghost text-sm" disabled={saving === "Line discount limit"}
                                data-testid="quote-line-discount-limit-save"
                                onClick={() => save({ line_discount_limit: document.getElementById("line-disc-limit")?.value || 0 }, "Line discount limit")}>Save</button>}
          </div>
        </div>
      </div>

      {isAdmin && st.seller && (
        <SellerDetails seller={st.seller} printed={st.seller_printed || {}} busy={saving === "Seller details"}
                       onSave={(seller) => save({ seller }, "Seller details")} />
      )}

      <TypologyLibrary rows={st.typologies || []} isAdmin={isAdmin} busy={saving === "Typology library"}
                       onSave={(typologies) => save({ typologies }, "Typology library")} />
    </section>
  );
}

function TypologyLibrary({ rows, isAdmin, busy, onSave }) {
  const [list, setList] = useState(rows);
  const [loadingDefaults, setLoadingDefaults] = useState(false);
  useEffect(() => { setList(rows); }, [rows]);
  const dirty = JSON.stringify(list) !== JSON.stringify(rows);
  const set = (i, patch) => setList((l) => l.map((t, j) => (j === i ? { ...t, ...patch } : t)));
  const pick = async (i, file) => {
    try { set(i, { image: await shrinkImage(file, 360, 0.85) }); }
    catch (e) { toast.error(e.message || "Couldn't use that picture"); }
  };
  // The library this company would start with today — separate from what's saved here, which never changes
  // under it on its own. Only loads it into the editor for review; "Save library" below still does the save.
  const loadDefaults = async () => {
    if (list.length && !window.confirm("Replace the typologies below with the latest library? Nothing is saved until you click “Save library”.")) return;
    setLoadingDefaults(true);
    try {
      const { data } = await api.get("/quote-settings/typology-library-defaults", { skipCache: true });
      setList(data.typologies || []);
      toast.success("Latest library loaded below — review, then Save library");
    } catch (e) { toast.error(formatApiError(e.response?.data?.detail) || "Couldn't load the library"); }
    finally { setLoadingDefaults(false); }
  };
  const field = "w-full px-2 py-1 rounded border border-[var(--border)] text-sm bg-white";
  return (
    <div className="space-y-2" data-testid="typology-library">
      <div className="flex items-center justify-between gap-2 flex-wrap">
        <div>
          <div className="text-sm font-medium">Doors &amp; Windows typologies</div>
          <p className="text-xs text-[var(--ink-3)]">A line's typology fills its pattern and prints its diagram on the quotation; category only narrows the picker.</p>
        </div>
        {isAdmin && (
          <div className="flex gap-2 flex-wrap">
            <button type="button" className="btn-ghost text-sm disabled:opacity-50" disabled={loadingDefaults}
                    onClick={loadDefaults} data-testid="typology-load-defaults">
              {loadingDefaults ? "Loading…" : "Load the latest library"}
            </button>
            <button type="button" className="btn-ghost text-sm" onClick={() => setList((l) => [...l, { code: `T-${String(l.length + 1).padStart(2, "0")}`, name: "", pattern: "", category: "", image: "" }])}>
              <Plus size={14} /> Add
            </button>
            <button type="button" className="btn-primary text-sm disabled:opacity-50" disabled={!dirty || busy}
                    onClick={() => onSave(list)} data-testid="typology-save">{busy ? "Saving…" : "Save library"}</button>
          </div>
        )}
      </div>
      <div className="overflow-x-auto">
        <table className="w-full text-sm">
          <thead className="text-[11px] uppercase tracking-wider text-[var(--ink-3)]">
            <tr><th className="text-left px-2 py-1 w-20">Code</th><th className="text-left px-2 py-1">Name</th>
              <th className="text-left px-2 py-1">Pattern</th><th className="text-left px-2 py-1">Category</th>
              <th className="text-left px-2 py-1 w-36">Diagram</th><th className="w-8" /></tr>
          </thead>
          <tbody>
            {list.map((t, i) => (
              <tr key={i} className="border-t border-[var(--border-light)]" data-testid={`typology-${t.code}`}>
                <td className="px-2 py-1.5"><input className={field} value={t.code} disabled={!isAdmin} onChange={(e) => set(i, { code: e.target.value })} /></td>
                <td className="px-2 py-1.5"><input className={field} value={t.name} disabled={!isAdmin} onChange={(e) => set(i, { name: e.target.value })} /></td>
                <td className="px-2 py-1.5"><input className={field} value={t.pattern} disabled={!isAdmin} onChange={(e) => set(i, { pattern: e.target.value })} /></td>
                <td className="px-2 py-1.5"><input className={field} value={t.category || ""} disabled={!isAdmin} placeholder="e.g. Sliding Window – 2 Panel" onChange={(e) => set(i, { category: e.target.value })} /></td>
                <td className="px-2 py-1.5">
                  <div className="flex items-center gap-1.5">
                    {t.image ? <img src={t.image} alt="" className="h-10 w-16 object-contain bg-white rounded border border-[var(--border)]" />
                      : <span className="text-xs text-[var(--ink-3)]">none</span>}
                    {isAdmin && (
                      <>
                        <label className="cursor-pointer text-[var(--brand)]" title="Upload a diagram"><ImagePlus size={14} />
                          <input type="file" accept="image/png,image/jpeg,image/webp" className="hidden"
                                 onChange={(e) => { const f = e.target.files?.[0]; e.target.value = ""; if (f) pick(i, f); }} />
                        </label>
                        {t.image && <button type="button" className="text-[var(--danger)]" onClick={() => set(i, { image: "" })} title="Remove diagram"><X size={13} /></button>}
                      </>
                    )}
                  </div>
                </td>
                <td className="px-1">{isAdmin && <button type="button" className="p-1 text-[var(--danger)]" onClick={() => setList((l) => l.filter((_, j) => j !== i))} aria-label={`Remove ${t.name || t.code}`}><Trash2 size={13} /></button>}</td>
              </tr>
            ))}
            {!list.length && <tr><td colSpan={6} className="px-2 py-3 text-xs text-[var(--ink-3)]">No typologies yet.</td></tr>}
          </tbody>
        </table>
      </div>
    </div>
  );
}

/** Each division's GSTIN and bank details printed on its quotations. Blank uses the company's own, from
 * Master Data → Company & GST (what its tax invoices print). */
function SellerDetails({ seller, printed, busy, onSave }) {
  const toForm = (src) => Object.fromEntries(Object.entries(src).map(([d, v]) => [d, {
    gstin: v.gstin || "", legal_name: v.legal_name || "", bank: (v.bank || []).join("\n") }]));
  const [form, setForm] = useState(() => toForm(seller));
  useEffect(() => { setForm(toForm(seller)); }, [seller]);
  const dirty = JSON.stringify(form) !== JSON.stringify(toForm(seller));
  const set = (d, patch) => setForm((f) => ({ ...f, [d]: { ...f[d], ...patch } }));
  const field = "w-full px-2 py-1 rounded border border-[var(--border)] text-sm bg-white";
  return (
    <div className="space-y-2" data-testid="quote-seller-details">
      <div className="flex items-center justify-between gap-2 flex-wrap">
        <div>
          <div className="text-sm font-medium">Our GSTIN and bank details on quotations</div>
          <p className="text-xs text-[var(--ink-3)]">Printed on every quotation of the division. Leave blank to use the company&apos;s, from Company &amp; GST.</p>
        </div>
        <button type="button" className="btn-primary text-sm disabled:opacity-50" disabled={!dirty || busy}
                onClick={() => onSave(Object.fromEntries(Object.entries(form).map(([d, v]) => [d, { ...v, bank: v.bank.split("\n") }])))}
                data-testid="quote-seller-save">{busy ? "Saving…" : "Save"}</button>
      </div>
      <div className="grid grid-cols-1 md:grid-cols-3 gap-3">
        {Object.entries(form).map(([d, v]) => (
          <div key={d} className="space-y-1.5 border border-[var(--border-light)] rounded-lg p-2.5" data-testid={`quote-seller-${d}`}>
            <div className="text-sm font-medium">{d}</div>
            <input className={`${field} uppercase`} value={v.gstin} placeholder={printed[d]?.gstin || "GSTIN"}
                   onChange={(e) => set(d, { gstin: e.target.value })} aria-label={`${d} GSTIN`} />
            <textarea className={field} rows={4} value={v.bank} placeholder={(printed[d]?.bank || []).join("\n") || "Name: …\nAc no: …\nBank: …\nIFSC: …"}
                      onChange={(e) => set(d, { bank: e.target.value })} aria-label={`${d} bank details`} />
            <p className="text-[11px] text-[var(--ink-3)]" data-testid={`quote-seller-printed-${d}`}>
              {printed[d]?.gstin || (printed[d]?.bank || []).length
                ? `Prints: ${[printed[d]?.gstin && `GSTIN ${printed[d].gstin}`, (printed[d]?.bank || []).join(", ")].filter(Boolean).join(" · ")}`
                : "Nothing saved yet, so nothing prints."}
            </p>
          </div>
        ))}
      </div>
    </div>
  );
}
