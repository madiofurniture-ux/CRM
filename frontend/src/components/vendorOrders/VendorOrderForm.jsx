import { useEffect, useMemo, useState } from "react";
import { X, ImagePlus, Trash2 } from "lucide-react";
import { toast } from "sonner";
import SearchSelect from "@/components/SearchSelect";
import CurrencyInput from "@/components/CurrencyInput";
import { useTenantConfig } from "@/context/TenantConfigContext";
import api, { formatApiError } from "@/lib/api";
import { shrinkImage, dataUrlKb } from "@/lib/image";
import { inrFull, todayIST } from "@/lib/format";
import { GST_SLABS } from "@/lib/constants";
import { STATUSES, BILLING_CHOICES, orderMath } from "@/lib/vendorOrders";

const isDW = (d) => /d\s*&\s*w|door/i.test(String(d || ""));

const blank = (division = "") => ({
  date: todayIST(), vendor_id: "", project_id: "", quote_id: "", po_id: "", division,
  site_location: "", client_name: "", description: "", quote_no: "", image_url: "", notes: "",
  actual_amount: "", tax_rate: "18", billing_pct: isDW(division) ? "50" : "100",
  bank_due: "", other_due: "", status: "Confirmed", promised_date: "", delivered_date: "",
});

const fromOrder = (o) => ({
  date: o.date || "", vendor_id: o.vendor_id || "", project_id: o.project_id || "", quote_id: o.quote_id || "",
  po_id: o.po_id || "", division: o.division || "", site_location: o.site_location || "",
  client_name: o.client_name || "", description: o.description || "", quote_no: o.quote_no || "",
  image_url: o.image_url || "", notes: o.notes || "", actual_amount: o.actual_amount ?? "",
  tax_rate: String(o.tax_rate ?? 18),
  // An older order has no billed share: its bank / cash split was typed by hand ("" keeps it that way).
  billing_pct: o.billing_pct == null ? "" : String(o.billing_pct),
  bank_due: o.bank_due ?? "", other_due: o.other_due ?? "", status: o.status || "Quoted",
  promised_date: o.promised_date || "", delivered_date: o.delivered_date || "",
});

/** New / edit vendor order, laid out like the tracking sheet's columns. The server assigns the order number, the
 * vendor's name and every total; this only shows the running figures. */
export default function VendorOrderForm({ order, onClose, onSaved, defaultDivision = "" }) {
  const { divisions } = useTenantConfig();
  const editing = !!order?.id;
  const [form, setForm] = useState(() => (editing ? fromOrder(order) : blank(defaultDivision)));
  const [saving, setSaving] = useState(false);
  const [vendors, setVendors] = useState([]);
  const [projects, setProjects] = useState([]);
  const [quotes, setQuotes] = useState([]);
  const [pos, setPos] = useState([]);
  const [vendorDraft, setVendorDraft] = useState(null);
  const set = (patch) => setForm((f) => ({ ...f, ...patch }));

  useEffect(() => {
    api.get("/vendors").then(({ data }) => setVendors(data || [])).catch(() => setVendors([]));
    api.get("/projects").then(({ data }) => setProjects(data || [])).catch(() => setProjects([]));
    api.get("/quotes").then(({ data }) => setQuotes(data || [])).catch(() => setQuotes([]));
    api.get("/purchase-orders").then(({ data }) => setPos(data || [])).catch(() => setPos([]));
  }, []);

  const vendorOptions = useMemo(() => vendors.map((v) => ({ id: v.id, label: v.name ? `${v.name} (${v.code})` : v.code, sub: v.vendor_type || v.code })), [vendors]);
  const projectOptions = useMemo(() => projects.map((p) => ({ id: p.id, label: p.project_no, sub: p.customer })), [projects]);
  const quoteOptions = useMemo(() => quotes.map((q) => ({ id: q.id, label: q.display_no || q.quote_no, sub: [q.customer, q.division].filter(Boolean).join(" · ") })), [quotes]);
  const poOptions = useMemo(() => pos.map((p) => ({ id: p.id, label: p.po_no, sub: p.vendor_code })), [pos]);

  const typedSplit = form.billing_pct === "";
  const m = orderMath(form.actual_amount, form.tax_rate, typedSplit ? 100 : form.billing_pct);

  const saveVendor = async () => {
    const name = (vendorDraft?.name || "").trim();
    if (!name) { toast.error("Vendor name is required"); return; }
    try {
      const { data } = await api.post("/vendors", { name, vendor_type: "Manufacturer" });
      setVendors((v) => [data, ...v]);
      set({ vendor_id: data.id });
      setVendorDraft(null);
      toast.success(`Vendor ${data.code} created`);
    } catch (e) { toast.error(formatApiError(e.response?.data?.detail) || "Could not create the vendor"); }
  };

  const pickImage = async (file) => {
    if (!file) return;
    try { set({ image_url: await shrinkImage(file) }); } catch (e) { toast.error(e.message || "Could not read that picture"); }
  };

  const save = async () => {
    if (saving) return;
    if (!form.vendor_id) { toast.error("Pick the vendor"); return; }
    if (!form.site_location.trim() && !form.description.trim()) { toast.error("Enter the site or a description"); return; }
    setSaving(true);
    try {
      const payload = {
        ...form, actual_amount: m.actual, tax_rate: m.rate,
        billing_pct: typedSplit ? null : Number(form.billing_pct),
        bank_due: typedSplit ? parseFloat(form.bank_due) || 0 : undefined,
        other_due: typedSplit ? parseFloat(form.other_due) || 0 : undefined,
      };
      if (!typedSplit) { delete payload.bank_due; delete payload.other_due; }
      const { data } = editing
        ? await api.put(`/manufacturer-orders/${order.id}`, payload)
        : await api.post("/manufacturer-orders", payload);
      toast.success(editing ? "Order saved" : `Order ${data.order_code} created`);
      onSaved?.(data);
    } catch (e) {
      toast.error(formatApiError(e.response?.data?.detail) || "Save failed");
    } finally { setSaving(false); }
  };

  const L = ({ children, htmlFor }) => <label htmlFor={htmlFor} className="text-[11px] font-semibold uppercase tracking-wider text-[var(--ink-3)] block mb-1">{children}</label>;
  const input = "w-full px-3 py-2 rounded-lg border border-[var(--border)] bg-white text-sm outline-none focus:border-[var(--brand)]";

  return (
    <div className="fixed inset-0 bg-black/40 z-50 flex items-center justify-center p-2 sm:p-4" onClick={onClose}>
      <div role="dialog" aria-modal="true" aria-labelledby="vo-form-title" data-testid="vo-form"
        className="bg-white rounded-xl border w-full max-w-3xl max-h-[94vh] overflow-y-auto" onClick={(e) => e.stopPropagation()}>
        <div className="flex items-center justify-between px-5 py-4 border-b sticky top-0 bg-white z-10">
          <h3 id="vo-form-title" className="font-heading font-semibold text-lg">
            {editing ? `Edit ${order.order_code}` : "New vendor order"}
          </h3>
          <button onClick={onClose} aria-label="Close" className="p-1.5 rounded-md hover:bg-[var(--surface-hover)]"><X size={16} /></button>
        </div>

        <div className="p-5 space-y-5">
          <section className="grid grid-cols-1 sm:grid-cols-2 gap-4">
            <div>
              <L>Vendor (group) *</L>
              <SearchSelect options={vendorOptions} value={form.vendor_id} onChange={(id) => set({ vendor_id: id })}
                placeholder="Search vendor…" emptyLabel="No vendors found" testId="mo-vendor"
                createLabel="Vendor" onCreate={(term) => setVendorDraft({ name: term })} />
              {vendorDraft && (
                <div className="mt-2 p-3 rounded-lg border border-[var(--brand)] flex items-end gap-2">
                  <div className="flex-1">
                    <L htmlFor="vo-new-vendor">New vendor name</L>
                    <input id="vo-new-vendor" autoFocus value={vendorDraft.name} className={input} data-testid="mo-vendor-new-name"
                      onChange={(e) => setVendorDraft({ name: e.target.value })}
                      onKeyDown={(e) => { if (e.key === "Enter") { e.preventDefault(); saveVendor(); } }} />
                  </div>
                  <button type="button" className="btn-primary text-xs" onClick={saveVendor} data-testid="mo-vendor-new-save">Create</button>
                  <button type="button" className="btn-ghost text-xs" onClick={() => setVendorDraft(null)}>Cancel</button>
                </div>
              )}
            </div>
            <div>
              <L htmlFor="vo-division">Division</L>
              <select id="vo-division" value={form.division} className={input} data-testid="mo-division"
                onChange={(e) => set({ division: e.target.value, ...(editing ? {} : { billing_pct: isDW(e.target.value) ? "50" : form.billing_pct }) })}>
                <option value="">—</option>
                {divisions.map((d) => <option key={d.id} value={d.slug}>{d.name}</option>)}
              </select>
            </div>
            <div>
              <L htmlFor="vo-date">Order date</L>
              <input id="vo-date" type="date" value={form.date} onChange={(e) => set({ date: e.target.value })} className={input} />
            </div>
            <div>
              <L htmlFor="vo-status">Status</L>
              <select id="vo-status" value={form.status} onChange={(e) => set({ status: e.target.value })} className={input} data-testid="mo-status">
                {STATUSES.map((s) => <option key={s}>{s}</option>)}
              </select>
            </div>
            <div>
              <L htmlFor="vo-site">Site *</L>
              <input id="vo-site" value={form.site_location} onChange={(e) => set({ site_location: e.target.value })} className={input} data-testid="mo-site" placeholder="Villa 12, Kakinada" />
            </div>
            <div>
              <L htmlFor="vo-client">Client / party</L>
              <input id="vo-client" value={form.client_name} onChange={(e) => set({ client_name: e.target.value })} className={input} data-testid="mo-client" />
            </div>
            <div className="sm:col-span-2">
              <L htmlFor="vo-desc">Project / description</L>
              <input id="vo-desc" value={form.description} onChange={(e) => set({ description: e.target.value })} className={input} data-testid="mo-description" placeholder="Windows and sliding doors, Party Office" />
            </div>
          </section>

          <section className="grid grid-cols-1 sm:grid-cols-2 gap-4">
            <div>
              <L>Quotation</L>
              <SearchSelect options={quoteOptions} value={form.quote_id} onChange={(id) => set({ quote_id: id, quote_no: form.quote_no || (quotes.find((q) => q.id === id)?.display_no || quotes.find((q) => q.id === id)?.quote_no || "") })}
                placeholder="Not linked" emptyLabel="No quotations" testId="mo-quote" />
            </div>
            <div>
              <L htmlFor="vo-quote-no">Quote no (as written)</L>
              <input id="vo-quote-no" value={form.quote_no} onChange={(e) => set({ quote_no: e.target.value })} className={input} data-testid="mo-quote-no" placeholder="AF-2607-124" />
            </div>
            <div>
              <L>Project</L>
              <SearchSelect options={projectOptions} value={form.project_id} onChange={(id) => set({ project_id: id })} placeholder="Not linked" emptyLabel="No projects" testId="mo-project" />
              <div className="text-[11px] text-[var(--ink-3)] mt-1">The order's cost reaches the project's P&amp;L once it is confirmed.</div>
            </div>
            <div>
              <L>Purchase order</L>
              <SearchSelect options={poOptions} value={form.po_id} onChange={(id) => set({ po_id: id })} placeholder="Not linked" emptyLabel="No purchase orders" testId="mo-po" />
            </div>
          </section>

          <section className="space-y-3">
            <div className="grid grid-cols-1 sm:grid-cols-3 gap-4">
              <div>
                <L htmlFor="vo-actual">Actual (before GST)</L>
                <CurrencyInput id="vo-actual" value={form.actual_amount} onChange={(n) => set({ actual_amount: String(n) })} testId="mo-actual" className={input} />
                <div className="text-[11px] text-[var(--ink-3)] mt-1">Leave at 0 while the amount is pending (Unbilled).</div>
              </div>
              <div>
                <L htmlFor="vo-rate">GST rate</L>
                <select id="vo-rate" value={form.tax_rate} onChange={(e) => set({ tax_rate: e.target.value })} className={input} data-testid="mo-tax">
                  {GST_SLABS.map((g) => <option key={g} value={String(g)}>{g}%</option>)}
                </select>
              </div>
              <div>
                <L htmlFor="vo-billing">Billing</L>
                <select id="vo-billing" value={form.billing_pct} onChange={(e) => set({ billing_pct: e.target.value })} className={input} data-testid="mo-billing">
                  {BILLING_CHOICES.map((b) => <option key={b.value} value={b.value}>{b.label}</option>)}
                  {!BILLING_CHOICES.some((b) => b.value === form.billing_pct) && form.billing_pct !== "" && <option value={form.billing_pct}>{form.billing_pct}% billed</option>}
                  {editing && <option value="">Typed split (older order)</option>}
                </select>
              </div>
            </div>
            <div className="bg-[var(--surface-2)] rounded-xl p-3 text-sm grid grid-cols-2 sm:grid-cols-3 gap-x-6 gap-y-1" data-testid="mo-breakdown">
              <Row k="Actual" v={inrFull(m.actual)} />
              <Row k={`GST ${m.rate}% (reference)`} v={inrFull(m.fullTax)} muted />
              <Row k={typedSplit ? `GST ${m.rate}%` : `Add ${Math.round(m.rate * m.pct) / 100}% GST`} v={inrFull(m.tax)} />
              <Row k="Final total" v={<span data-testid="mo-final-total">{inrFull(m.final)}</span>} strong />
              {!typedSplit && <Row k="Cash due" v={inrFull(m.cashPart)} />}
              {!typedSplit && <Row k="BT due" v={inrFull(m.bankPart)} />}
            </div>
            {typedSplit && (
              <div className="grid grid-cols-2 gap-4">
                <div><L htmlFor="vo-bank">Bank transfer due</L>
                  <input id="vo-bank" type="number" value={form.bank_due} onChange={(e) => set({ bank_due: e.target.value })} className={input} data-testid="mo-bank-due" /></div>
                <div><L htmlFor="vo-other">Cash due</L>
                  <input id="vo-other" type="number" value={form.other_due} onChange={(e) => set({ other_due: e.target.value })} className={input} data-testid="mo-other-due" /></div>
              </div>
            )}
          </section>

          <section className="grid grid-cols-1 sm:grid-cols-2 gap-4">
            <div>
              <L htmlFor="vo-promised">Promised delivery</L>
              <input id="vo-promised" type="date" value={form.promised_date} onChange={(e) => set({ promised_date: e.target.value })} className={input} data-testid="mo-promised" />
            </div>
            <div>
              <L htmlFor="vo-delivered">Delivered on</L>
              <input id="vo-delivered" type="date" value={form.delivered_date} onChange={(e) => set({ delivered_date: e.target.value })} className={input} data-testid="mo-delivered" />
              <div className="text-[10px] text-[var(--ink-3)] mt-1">Filled in when the order is marked Delivered.</div>
            </div>
            <div>
              <L>Picture</L>
              <div className="flex items-center gap-3">
                {form.image_url ? (
                  <>
                    <img src={form.image_url} alt="Order" className="w-16 h-16 rounded-lg object-cover border" />
                    <span className="text-[11px] text-[var(--ink-3)]">{dataUrlKb(form.image_url)} KB</span>
                    <button type="button" onClick={() => set({ image_url: "" })} className="btn-ghost text-xs text-red-600"><Trash2 size={13} /> Remove</button>
                  </>
                ) : (
                  <label className="btn-ghost text-xs cursor-pointer">
                    <ImagePlus size={13} /> Add picture
                    <input type="file" accept="image/*" className="sr-only" data-testid="mo-image" onChange={(e) => pickImage(e.target.files?.[0])} />
                  </label>
                )}
              </div>
            </div>
            <div>
              <L htmlFor="vo-notes">Notes</L>
              <input id="vo-notes" value={form.notes} onChange={(e) => set({ notes: e.target.value })} className={input} data-testid="mo-notes" />
            </div>
          </section>
        </div>

        <div className="px-5 py-4 border-t flex items-center gap-2 sticky bottom-0 bg-white">
          <div className="flex-1" />
          <button className="btn-ghost" onClick={onClose}>Cancel</button>
          <button className="btn-primary disabled:opacity-60" onClick={save} disabled={saving} data-testid="mo-save">
            {saving ? "Saving…" : editing ? "Save" : "Create order"}
          </button>
        </div>
      </div>
    </div>
  );
}

function Row({ k, v, strong, muted }) {
  return (
    <div className={`flex justify-between gap-2 ${strong ? "font-semibold" : ""} ${muted ? "text-[var(--ink-3)]" : ""}`}>
      <span className="text-[var(--ink-3)]">{k}</span><span className="font-mono">{v}</span>
    </div>
  );
}
