import { useEffect, useMemo, useState } from "react";
import { X, Plus, Trash2 } from "lucide-react";
import { toast } from "sonner";
import SearchSelect from "@/components/SearchSelect";
import { useTenantConfig } from "@/context/TenantConfigContext";
import api, { formatApiError } from "@/lib/api";
import { todayIST } from "@/lib/format";

const blankLine = () => ({ id: "", description: "", qty: 1, unit: "", w: "", h: "", dim_unit: "", specs: "" });

const fromRequest = (r) => ({
  title: r.title || "", division: r.division || "", quote_id: r.quote_id || "", lead_id: r.lead_id || "",
  project_id: r.project_id || "", respond_by: r.respond_by || "", required_by: r.required_by || "",
  site_location: r.site_location || "", client_name: r.client_name || "", description: r.description || "",
  notes: r.notes || "", lines: (r.lines || []).map((l) => ({ ...l, w: l.w || "", h: l.h || "" })),
});

/** New / edit quotation request. On a new one, pick the vendors to ask and (with a quotation) take its lines: the
 * server copies them without their prices. Vendors, quotes and the award are changed on the record page. */
export default function RequestForm({ request, preset = {}, onClose, onSaved }) {
  const { divisions } = useTenantConfig();
  const editing = !!request?.id;
  const [form, setForm] = useState(() => (editing ? fromRequest(request) : {
    ...fromRequest({}), respond_by: "", ...preset, lines: [],
  }));
  const [copyLines, setCopyLines] = useState(!editing && !!preset.quote_id);
  const [vendorIds, setVendorIds] = useState([]);
  const [vendorQ, setVendorQ] = useState("");
  const [vendors, setVendors] = useState([]);
  const [quotes, setQuotes] = useState([]);
  const [projects, setProjects] = useState([]);
  const [saving, setSaving] = useState(false);
  const set = (patch) => setForm((f) => ({ ...f, ...patch }));

  useEffect(() => {
    api.get("/vendors").then(({ data }) => setVendors((data || []).filter((v) => v.active !== false))).catch(() => setVendors([]));
    api.get("/quotes").then(({ data }) => setQuotes(data || [])).catch(() => setQuotes([]));
    api.get("/projects").then(({ data }) => setProjects(data || [])).catch(() => setProjects([]));
  }, []);

  const quoteOptions = useMemo(() => quotes.map((q) => ({ id: q.id, label: q.display_no || q.quote_no || q.id, sub: [q.customer, q.division].filter(Boolean).join(" · ") })), [quotes]);
  const projectOptions = useMemo(() => projects.map((p) => ({ id: p.id, label: p.project_no || p.id, sub: p.customer })), [projects]);
  const shownVendors = useMemo(() => {
    const s = vendorQ.trim().toLowerCase();
    const list = form.division ? vendors.filter((v) => !v.division || v.division === form.division || vendorIds.includes(v.id)) : vendors;
    return s ? list.filter((v) => `${v.name || ""} ${v.code || ""} ${v.vendor_type || ""}`.toLowerCase().includes(s)) : list;
  }, [vendors, vendorQ, form.division, vendorIds]);

  const setLine = (i, patch) => set({ lines: form.lines.map((l, j) => (j === i ? { ...l, ...patch } : l)) });

  const save = async () => {
    if (saving) return;
    if (!form.title.trim()) { toast.error("Give the request a title"); return; }
    if (!editing && !vendorIds.length) { toast.error("Pick at least one vendor to ask"); return; }
    const lines = form.lines.filter((l) => l.description.trim());
    if (!lines.length && !(copyLines && form.quote_id) && !form.description.trim()) {
      toast.error("Add what you need quoted: items, or a description"); return;
    }
    setSaving(true);
    try {
      const payload = { ...form, lines };
      if (!editing) {
        payload.vendor_ids = vendorIds;
        payload.copy_quote_lines = copyLines && !!form.quote_id && !lines.length;
        payload.date = todayIST();
      }
      const { data } = editing ? await api.put(`/vendor-rfqs/${request.id}`, payload) : await api.post("/vendor-rfqs", payload);
      toast.success(editing ? "Request saved" : `Request ${data.rfq_no} created`);
      onSaved?.(data);
    } catch (e) {
      toast.error(formatApiError(e.response?.data?.detail) || "Save failed");
    } finally { setSaving(false); }
  };

  const L = ({ children, htmlFor }) => <label htmlFor={htmlFor} className="text-[11px] font-semibold uppercase tracking-wider text-[var(--ink-3)] block mb-1">{children}</label>;
  const input = "w-full px-3 py-2 rounded-lg border border-[var(--border)] bg-white text-sm outline-none focus:border-[var(--brand)]";

  return (
    <div className="fixed inset-0 bg-black/40 z-50 flex items-center justify-center p-2 sm:p-4" onClick={onClose}>
      <div role="dialog" aria-modal="true" aria-labelledby="rfq-form-title" data-testid="rfq-form"
        className="bg-white rounded-xl border w-full max-w-3xl max-h-[94vh] overflow-y-auto" onClick={(e) => e.stopPropagation()}>
        <div className="flex items-center justify-between px-5 py-4 border-b sticky top-0 bg-white z-10">
          <h3 id="rfq-form-title" className="font-heading font-semibold text-lg">{editing ? `Edit ${request.rfq_no}` : "New quotation request"}</h3>
          <button onClick={onClose} aria-label="Close" className="p-1.5 rounded-md hover:bg-[var(--surface-hover)]"><X size={16} /></button>
        </div>
        <div className="p-5 space-y-5">
          <section className="grid grid-cols-1 sm:grid-cols-2 gap-4">
            <div className="sm:col-span-2">
              <L htmlFor="rfq-title">Title *</L>
              <input id="rfq-title" className={input} value={form.title} onChange={(e) => set({ title: e.target.value })}
                placeholder="e.g. Sliding windows for Kokapet villa" data-testid="rfq-title" />
            </div>
            <div>
              <L>Customer quotation</L>
              <SearchSelect options={quoteOptions} value={form.quote_id} onChange={(id) => { set({ quote_id: id }); if (!editing && id && !form.lines.length) setCopyLines(true); }}
                placeholder="Search quotation…" emptyLabel="No quotations" testId="rfq-quote" />
              {!editing && form.quote_id && (
                <label className="flex items-center gap-2 text-xs mt-1.5">
                  <input type="checkbox" checked={copyLines} onChange={(e) => setCopyLines(e.target.checked)} data-testid="rfq-copy-lines" />
                  Use the quotation's items (without our prices)
                </label>
              )}
            </div>
            <div>
              <L htmlFor="rfq-division">Division</L>
              <select id="rfq-division" className={input} value={form.division} onChange={(e) => set({ division: e.target.value })} data-testid="rfq-division">
                <option value="">Any</option>
                {divisions.map((d) => <option key={d.id} value={d.slug}>{d.name}</option>)}
              </select>
            </div>
            <div>
              <L>Project</L>
              <SearchSelect options={projectOptions} value={form.project_id} onChange={(id) => set({ project_id: id })} placeholder="Search project…" emptyLabel="No projects" testId="rfq-project" />
            </div>
            <div>
              <L htmlFor="rfq-site">Site</L>
              <input id="rfq-site" className={input} value={form.site_location} onChange={(e) => set({ site_location: e.target.value })} />
            </div>
            <div>
              <L htmlFor="rfq-respond">Quotes wanted by</L>
              <input id="rfq-respond" type="date" className={input} value={form.respond_by} onChange={(e) => set({ respond_by: e.target.value })} data-testid="rfq-respond-by" />
            </div>
            <div>
              <L htmlFor="rfq-required">Goods needed by</L>
              <input id="rfq-required" type="date" className={input} value={form.required_by} onChange={(e) => set({ required_by: e.target.value })} />
            </div>
            <div className="sm:col-span-2">
              <L htmlFor="rfq-desc">Scope (sent to the vendors)</L>
              <textarea id="rfq-desc" rows={2} className={input} value={form.description} onChange={(e) => set({ description: e.target.value })} />
            </div>
          </section>

          <section>
            <div className="flex items-center justify-between mb-2">
              <h4 className="text-sm font-semibold">Items to quote</h4>
              <button type="button" className="btn-ghost text-xs inline-flex items-center gap-1" onClick={() => set({ lines: [...form.lines, blankLine()] })} data-testid="rfq-add-line"><Plus size={13} /> Add item</button>
            </div>
            {form.lines.length === 0 && (
              <p className="text-xs text-[var(--ink-3)]">{copyLines && form.quote_id ? "The quotation's items will be added when you save." : "No items yet. Add them here, or describe the work above."}</p>
            )}
            <div className="space-y-2">
              {form.lines.map((l, i) => (
                <div key={i} className="grid grid-cols-12 gap-2 items-start border rounded-lg p-2" data-testid={`rfq-line-${i}`}>
                  <input aria-label="Item" className={`${input} col-span-12 sm:col-span-5`} placeholder="Item" value={l.description} onChange={(e) => setLine(i, { description: e.target.value })} />
                  <input aria-label="Qty" type="number" min="0" className={`${input} col-span-3 sm:col-span-1`} value={l.qty} onChange={(e) => setLine(i, { qty: e.target.value })} />
                  <input aria-label="Unit" className={`${input} col-span-3 sm:col-span-1`} placeholder="Unit" value={l.unit} onChange={(e) => setLine(i, { unit: e.target.value })} />
                  <input aria-label="Width" type="number" className={`${input} col-span-3 sm:col-span-1`} placeholder="W" value={l.w} onChange={(e) => setLine(i, { w: e.target.value })} />
                  <input aria-label="Height" type="number" className={`${input} col-span-3 sm:col-span-1`} placeholder="H" value={l.h} onChange={(e) => setLine(i, { h: e.target.value })} />
                  <input aria-label="Specification" className={`${input} col-span-10 sm:col-span-2`} placeholder="Spec" value={l.specs} onChange={(e) => setLine(i, { specs: e.target.value })} />
                  <button type="button" aria-label="Remove item" className="col-span-2 sm:col-span-1 p-2 rounded hover:bg-[var(--surface-hover)]" onClick={() => set({ lines: form.lines.filter((_, j) => j !== i) })}><Trash2 size={14} /></button>
                </div>
              ))}
            </div>
          </section>

          {!editing && (
            <section>
              <h4 className="text-sm font-semibold mb-2">Vendors to ask * <span className="font-normal text-[var(--ink-3)]">({vendorIds.length} picked)</span></h4>
              <input className={`${input} mb-2`} placeholder="Search vendors…" value={vendorQ} onChange={(e) => setVendorQ(e.target.value)} data-testid="rfq-vendor-search" />
              <div className="max-h-48 overflow-y-auto border rounded-lg divide-y" data-testid="rfq-vendors">
                {shownVendors.length === 0 && <p className="text-xs text-[var(--ink-3)] p-3">No vendors. Add them in Master Data → Vendors.</p>}
                {shownVendors.map((v) => (
                  <label key={v.id} className="flex items-center gap-2 px-3 py-2 text-sm cursor-pointer hover:bg-[var(--surface-hover)]">
                    <input type="checkbox" checked={vendorIds.includes(v.id)} data-testid={`rfq-vendor-${v.code}`}
                      onChange={(e) => setVendorIds((ids) => (e.target.checked ? [...ids, v.id] : ids.filter((x) => x !== v.id)))} />
                    <span className="font-medium">{v.name || v.code}</span>
                    <span className="text-xs text-[var(--ink-3)]">{[v.name ? v.code : "", v.vendor_type, v.division].filter(Boolean).join(" · ")}</span>
                  </label>
                ))}
              </div>
            </section>
          )}

          <div>
            <L htmlFor="rfq-notes">Internal notes (not sent)</L>
            <textarea id="rfq-notes" rows={2} className={input} value={form.notes} onChange={(e) => set({ notes: e.target.value })} />
          </div>
        </div>
        <div className="flex justify-end gap-2 px-5 py-4 border-t sticky bottom-0 bg-white">
          <button type="button" className="btn-ghost" onClick={onClose}>Cancel</button>
          <button type="button" className="btn-primary" onClick={save} disabled={saving} data-testid="rfq-save">{saving ? "Saving…" : editing ? "Save" : "Create request"}</button>
        </div>
      </div>
    </div>
  );
}
