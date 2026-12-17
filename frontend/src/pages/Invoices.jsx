import { useEffect, useRef, useState, useMemo } from "react";
import { CompanyLogo } from "@/components/BrandLogo";
import { newRequestId } from "@/lib/requestId";
import Topbar from "@/components/Topbar";
import StageBadge from "@/components/StageBadge";
import api from "@/lib/api";
import { useAuth } from "@/context/AuthContext";
import { GST_DEFAULT, GST_SLABS } from "@/lib/constants";
import { inrFull, fmtDate, amountInWords, todayIST } from "@/lib/format";
import { toast } from "sonner";
import CustomerProjectPicker from "@/components/CustomerProjectPicker";
import ColumnFilters from "@/components/ColumnFilters";
import useColumnFilters from "@/hooks/useColumnFilters";
import CurrencyInput from "@/components/CurrencyInput";

const COLUMNS = [
  { key: "invoice_no", label: "Invoice no", type: "text" },
  { key: "customer", label: "Customer", type: "text" },
  { key: "date", label: "Date", type: "date" },
  { key: "due_date", label: "Due", type: "date" },
  { key: "status", label: "Status", type: "select" },
  { key: "division", label: "Division", type: "select" },
  { key: "source", label: "Source", type: "select" },
  { key: "total", label: "Total", type: "number" },
  { key: "balance", label: "Balance", type: "number" },
];
import { Trash2, Edit2, Printer, X, Plus, IndianRupee, Undo2, Truck } from "lucide-react";
import EWayBillDialog, { ewayRequirement, EwayChip } from "@/components/EWayBillDialog";
import { GST_STATES } from "@/lib/gstPlaces";
import ProductPicker, { StockBadge, rateFromMrp } from "@/components/ProductPicker";
import StaffPicker from "@/components/StaffPicker";
import { displayPhone, matchesSearch } from "@/lib/phone";

// Suggestions only: any 4 to 8 digit HSN (goods) or SAC (services, 99…) can be typed.
const HSN_OPTIONS = [["9403", "Furniture"], ["9401", "Seats, chairs"], ["4418", "Wooden doors, frames"],
  ["7610", "Aluminium doors, windows"], ["3208", "Paints, varnishes"], ["3209", "Water-based paints, plasters"],
  ["3214", "Putty, fillers"], ["6304", "Furnishings"], ["9405", "Lamps, lighting"],
  ["9965", "Freight / transport (service)"], ["9954", "Installation, works contract (service)"]];
const FREIGHT_LINE = { description: "Freight & loading", hsn: "9965", qty: 1, rate: 0, unit: "pcs", discount_pct: 0, tax_pct: 18 };
// Furniture/interiors line items are priced per piece, per square foot
// (laminate, glazing, false ceiling) or per running foot (beading,
// edge-banding, skirting) — qty*rate math doesn't care which, this is
// purely so the printed invoice line reads "20 sqft" instead of just "20".
const UNIT_OPTIONS = ["pcs", "sqft", "rft"];

const emptyItem = () => ({ sku: "", description: "", hsn: "9403", qty: 1, rate: 0, unit: "pcs", discount_pct: 0, tax_pct: GST_DEFAULT });

export default function Invoices() {
  // Buttons follow the person's Role (docs/ROLE_ACCESS.md); the server refuses the rest anyway.
  const { canDo } = useAuth();
  const canCreate = canDo("invoice-gen", "create");
  const canEdit = canDo("invoice-gen", "edit");
  const canDelete = canDo("invoice-gen", "delete");
  const canRecordReceipt = ["sales", "invoice-gen", "cashbook"].some((m) => canDo(m, "create"));
  const [rows, setRows] = useState([]);
  // ?q= pre-fills the search: "Create tax invoice" on a sales order lands here on the invoice it made.
  const [search, setSearch] = useState(() => new URLSearchParams(window.location.search).get("q") || "");
  const [fStatus, setFStatus] = useState("All");
  const [show, setShow] = useState(false);
  const [editing, setEditing] = useState(null);
  const [printRow, setPrintRow] = useState(null);
  const [saving, setSaving] = useState(false);
  const [office, setOffice] = useState({ name: "", address: "", gstin: "", invoice_prefix: "INV", home_state: "Telangana" });
  const [payFor, setPayFor] = useState(null);
  const [creditFor, setCreditFor] = useState(null);   // issued invoice getting a credit note
  const [ewayFor, setEwayFor] = useState(null);       // issued invoice whose e-way bill is open
  const [eways, setEways] = useState({});             // invoice id -> saved e-way bill (status, number)
  const [stock, setStock] = useState({});   // sku -> live stock for the lines in the open form

  const empty = {
    invoice_no: "", date: todayIST(), due_date: todayIST(),
    customer: "", billing_address: "", phone: "", gstin: "",
    place_of_supply: "Telangana", is_igst: false,
    line_items: [emptyItem()],
    subtotal: 0, discount_total: 0, cgst: 0, sgst: 0, igst: 0, total: 0,
    paid: 0, balance: 0, by_user: "", status: "Draft", notes: "Thank you for your business."
  };
  const [form, setForm] = useState(empty);

  const load = async () => {
    const [r, s] = await Promise.all([api.get("/invoices"), api.get("/settings/office")]);
    setRows(r.data);
    setOffice(s.data);
    api.get("/eway-bills", { skipCache: true })
      .then(({ data }) => setEways(Object.fromEntries((data || []).filter((e) => e.invoice_id).map((e) => [e.invoice_id, e])))).catch(() => {});
  };
  useEffect(() => { load(); }, []);

  // Interstate when the place of supply is outside the office's GST state;
  // the server makes the same call on save.
  const homeState = office.home_state || "Telangana";
  const isIgst = !!form.place_of_supply && form.place_of_supply.trim().toLowerCase() !== homeState.trim().toLowerCase();

  const computed = useMemo(() => {
    let subtotal = 0, tax = 0, cgst = 0, sgst = 0, igst = 0, disc = 0;
    for (const it of form.line_items || []) {
      const base = (it.qty || 0) * (it.rate || 0);
      const d = base * ((it.discount_pct || 0) / 100);
      const net = base - d;
      const t = net * ((it.tax_pct || 0) / 100);
      subtotal += net;
      disc += d;
      tax += t;
    }
    if (isIgst) igst = tax;
    else { cgst = tax / 2; sgst = tax / 2; }
    // Rounded to the rupee like the server's invoice_totals.
    const exact = Math.round((subtotal + tax) * 100) / 100;
    const total = Math.round(exact);
    const round_off = Math.round((total - exact) * 100) / 100;
    const balance = Math.max(0, total - (form.paid || 0));
    return { subtotal, discount_total: disc, cgst, sgst, igst, round_off, total, balance };
  }, [form.line_items, isIgst, form.paid]);

  const cf = useColumnFilters("invoices", COLUMNS);
  const applyColumns = cf.apply;
  const filtered = useMemo(() => {
    const q = search.toLowerCase();
    return applyColumns(rows.filter((r) =>
      (fStatus === "All" || r.status === fStatus) &&
      matchesSearch(q, [r.customer, r.invoice_no, r.phone, r.gstin], [r.phone])
    ));
  }, [rows, search, fStatus, applyColumns]);

  const totals = useMemo(() => ({
    total: filtered.reduce((a, b) => a + (b.total || 0), 0),
    balance: filtered.reduce((a, b) => a + (b.balance || 0), 0),
  }), [filtered]);

  const openNew = () => {
    setEditing(null);
    setForm({ ...empty, invoice_no: "" });  // numbered by the server on save
    setShow(true);
  };
  const openEdit = (r) => { setEditing(r); setForm({ ...r, line_items: r.line_items?.length ? r.line_items : [emptyItem()] }); setShow(true); };

  const lineSkus = show ? (form.line_items || []).map((it) => it.sku).filter(Boolean).sort().join(",") : "";
  useEffect(() => {
    if (!lineSkus) { setStock({}); return; }
    api.get(`/inventory/lookup?skus=${encodeURIComponent(lineSkus)}`, { skipCache: true })
      .then(({ data }) => setStock(Object.fromEntries((data || []).map((r) => [r.sku, r]))))
      .catch(() => setStock({}));
  }, [lineSkus]);

  // Stock prices are before GST; the invoice adds GST per line at the item's rate.
  const addProduct = (item) => setForm((f) => {
    const gst = item.gst_pct ?? GST_DEFAULT;
    const line = { ...emptyItem(), sku: item.sku, hsn: item.hsn || emptyItem().hsn, unit: item.unit || "pcs",
      description: [item.name, item.model_no].filter(Boolean).join(" · "), qty: 1,
      rate: rateFromMrp(item.mrp), tax_pct: gst,
      // Priced from the item's quantity breaks (the server re-checks on save).
      price_auto: true, _mrp: item.mrp, _tiers: item.price_tiers || [] };
    const blankOnly = f.line_items.length === 1 && !f.line_items[0].description && !f.line_items[0].rate;
    return { ...f, line_items: blankOnly ? [line] : [...f.line_items, line] };
  });

  const save = async () => {
    if (saving) return;
    setSaving(true);
    // Money received comes from payments, never from this form.
    const payload = { ...form, is_igst: isIgst };
    delete payload.paid;
    delete payload.balance;
    try {
      const { data } = editing ? await api.put(`/invoices/${editing.id}`, payload) : await api.post("/invoices", payload);
      toast.success(editing ? "Invoice updated" : "Invoice created");
      if (data?.stock_warnings?.length) toast.warning(`Stock: ${data.stock_warnings.join("; ")}`, { duration: 8000 });
      setShow(false); load();
    } catch (e) { toast.error(e?.response?.data?.detail || "Save failed"); }
    finally { setSaving(false); }
  };
  const remove = async (id) => {
    if (!window.confirm("Delete this draft invoice? An administrator can put it back from the Recycle bin.")) return;
    try { await api.delete(`/invoices/${id}`); toast.success("Deleted"); load(); }
    catch (e) { toast.error(e?.response?.data?.detail || "Couldn't delete the invoice"); }
  };
  const issued = (r) => r.status === "Sent" || r.status === "Paid";
  const setItem = (idx, k, v) => setForm((f) => ({ ...f, line_items: f.line_items.map((it, i) => {
    if (i !== idx) return it;
    const next = { ...it, [k]: v };
    if (k === "rate") next.price_auto = false;                       // typed by hand
    if (k === "qty" && it.price_auto && it._mrp != null) {
      const tier = [...(it._tiers || [])].reverse().find((t) => (Number(v) || 0) >= t.min_qty);
      next.rate = rateFromMrp(tier ? tier.price : it._mrp);
    }
    return next;
  }) }));
  const addItem = () => setForm((f) => ({ ...f, line_items: [...f.line_items, emptyItem()] }));
  const addFreight = () => setForm((f) => ({ ...f, line_items: [...f.line_items, { ...FREIGHT_LINE }] }));
  const delItem = (idx) => setForm((f) => ({ ...f, line_items: f.line_items.filter((_, i) => i !== idx) }));

  return (
    <>
      <Topbar
        title="Tax Invoices"
        subtitle={`${filtered.length} invoices · ${inrFull(totals.total)} total · ${inrFull(totals.balance)} due`}
        onAdd={canCreate ? openNew : undefined}
        addLabel="New Invoice"
      />
      <div className="p-4 md:p-6" data-testid="invoices-page">
        <div className="flex flex-wrap gap-2 mb-4">
          <input placeholder="Search customer or invoice no…" value={search} onChange={(e) => setSearch(e.target.value)} className="px-3 py-2 rounded-lg bg-[var(--surface)] border border-[var(--border)] text-sm outline-none focus:border-[var(--brand)] flex-1 min-w-[220px] max-w-md" data-testid="inv-search" />
          <select value={fStatus} onChange={(e) => setFStatus(e.target.value)} className="px-3 py-2 rounded-lg bg-[var(--surface)] border border-[var(--border)] text-sm">
            <option>All</option><option>Draft</option><option>Sent</option><option>Paid</option><option>Cancelled</option>
          </select>
          <ColumnFilters filters={cf} rows={rows} shown={filtered.length} testid="invoices-filters" />
        </div>

        <div className="bg-[var(--surface)] border border-blue-100/80 rounded-2xl overflow-hidden">
          <div className="overflow-x-auto">
            <table className="w-full text-sm">
              <thead className="bg-[var(--surface-2)]">
                <tr className="text-[11px] uppercase tracking-wider text-[var(--ink-3)]">
                  <th className="text-left font-semibold px-4 py-2.5">Invoice No</th>
                  <th className="text-left font-semibold px-4 py-2.5">Date</th>
                  <th className="text-left font-semibold px-4 py-2.5">Customer</th>
                  <th className="text-left font-semibold px-4 py-2.5 hidden md:table-cell">GSTIN</th>
                  <th className="text-right font-semibold px-4 py-2.5">Subtotal</th>
                  <th className="text-right font-semibold px-4 py-2.5 hidden lg:table-cell">Tax</th>
                  <th className="text-right font-semibold px-4 py-2.5">Total</th>
                  <th className="text-right font-semibold px-4 py-2.5">Balance</th>
                  <th className="text-left font-semibold px-4 py-2.5">Status</th>
                  <th className="w-24"></th>
                </tr>
              </thead>
              <tbody>
                {filtered.map((r) => (
                  <tr key={r.id} className="border-t border-[var(--border-light)] hover:bg-[var(--surface-2)]/50" data-testid={`inv-${r.id}`}>
                    <td className="px-4 py-3 font-mono text-xs">{r.invoice_no}</td>
                    <td className="px-4 py-3 text-[var(--ink-2)]">{fmtDate(r.date)}</td>
                    <td className="px-4 py-3 font-medium">{r.customer}</td>
                    <td className="px-4 py-3 font-mono text-xs text-[var(--ink-2)] hidden md:table-cell">{r.gstin || "—"}</td>
                    <td className="px-4 py-3 text-right font-mono">{inrFull(r.subtotal)}</td>
                    <td className="px-4 py-3 text-right font-mono text-[var(--ink-2)] hidden lg:table-cell">{inrFull((r.cgst || 0) + (r.sgst || 0) + (r.igst || 0))}</td>
                    <td className="px-4 py-3 text-right font-mono font-semibold">{inrFull(r.total)}</td>
                    <td className={`px-4 py-3 text-right font-mono ${r.balance > 0 ? "text-[var(--danger)] font-semibold" : "text-[var(--ink-3)]"}`}>{inrFull(r.balance)}
                      {r.credited > 0 && <div className="text-[10px] font-sans font-normal text-[var(--ink-3)]" data-testid={`inv-credited-${r.id}`}>{inrFull(r.credited)} credited</div>}</td>
                    <td className="px-4 py-3"><StageBadge stage={r.status || "Draft"} />
                      {r.balance > 0 && !["Paid", "Cancelled", "Draft"].includes(r.status) && r.due_date && r.due_date < todayIST() && (
                        <span className="ml-1 due-chip due-chip--overdue" title={`Payment was due ${fmtDate(r.due_date)}`} data-testid={`inv-overdue-${r.id}`}>Overdue</span>)}
                      {r.source !== "tally" && issued(r) && (eways[r.id]?.status || ewayRequirement(r, office.eway_threshold).required) && (
                        <div className={`text-[10px] mt-0.5 ${eways[r.id]?.status === "Generated" ? "text-[var(--ink-3)]" : "text-amber-700 font-semibold"}`} data-testid={`inv-eway-${r.id}`}>
                          {eways[r.id]?.status === "Generated" ? <EwayChip row={eways[r.id]} />
                            : eways[r.id]?.status === "Cancelled" ? "E-way bill cancelled"
                            : eways[r.id]?.status === "JSON Exported" ? "E-way bill: file downloaded" : "E-way bill needed"}
                        </div>)}
                      {r.source === "tally" ? <div className="text-[10px] text-[var(--ink-3)] mt-0.5" title="Raised in Tally; refreshed by the Tally connector">from Tally</div>
                        : r.sale_id && <div className="text-[10px] text-[var(--ink-3)] mt-0.5">from sale</div>}</td>
                    <td className="px-2 py-3">
                      <div className="flex items-center gap-1">
                        {canRecordReceipt && r.balance > 0 && r.status !== "Cancelled" && r.source !== "tally" && (
                          <button onClick={() => setPayFor(r)} className="p-1.5 rounded-md hover:bg-[var(--surface-hover)] text-[var(--ink-2)]" title="Record payment" data-testid={`inv-pay-${r.id}`}><IndianRupee size={13} /></button>
                        )}
                        {r.source !== "tally" && issued(r) && (
                          <button onClick={() => setEwayFor(r)} className="p-1.5 rounded-md hover:bg-[var(--surface-hover)] text-[var(--ink-2)]" title="E-way bill" data-testid={`inv-eway-btn-${r.id}`}><Truck size={13} /></button>
                        )}
                        <button onClick={() => setPrintRow(r)} className="p-1.5 rounded-md hover:bg-[var(--surface-hover)] text-[var(--ink-2)]" title="Print" data-testid={`inv-print-${r.id}`}><Printer size={13} /></button>
                        {r.source !== "tally" && (
                          <>
                            {canCreate && (issued(r) || r.credited > 0) && (
                              <button onClick={() => setCreditFor(r)} className="p-1.5 rounded-md hover:bg-[var(--surface-hover)] text-[var(--ink-2)]" title="Credit note / goods returned" data-testid={`inv-credit-${r.id}`}><Undo2 size={13} /></button>
                            )}
                            {canEdit && <button onClick={() => openEdit(r)} className="p-1.5 rounded-md hover:bg-[var(--surface-hover)] text-[var(--ink-2)]" title={issued(r) ? "Edit notes and due date" : "Edit"}><Edit2 size={13} /></button>}
                            {canDelete && r.status === "Draft" && (
                              <button onClick={() => remove(r.id)} className="p-1.5 rounded-md hover:bg-[var(--danger-soft)] text-[var(--danger)]" title="Delete draft" data-testid={`inv-delete-${r.id}`}><Trash2 size={13} /></button>
                            )}
                          </>
                        )}
                      </div>
                    </td>
                  </tr>
                ))}
                {filtered.length === 0 && <tr><td colSpan="10" className="text-center py-10 text-[var(--ink-3)]">No invoices</td></tr>}
              </tbody>
            </table>
          </div>
        </div>
      </div>

      {show && (
        <div className="fixed inset-0 bg-black/40 z-50 flex items-center justify-center p-2 md:p-4" onClick={() => setShow(false)}>
          <div className="bg-white rounded-xl border w-full max-w-4xl max-h-[95vh] flex flex-col" onClick={(e) => e.stopPropagation()}>
            <div className="flex items-center justify-between px-5 py-4 border-b">
              <h3 className="font-heading font-semibold text-lg">{editing ? "Edit Invoice" : "New Tax Invoice"}</h3>
              <button onClick={() => setShow(false)} className="p-1.5 rounded-md hover:bg-[var(--surface-hover)]"><X size={16} /></button>
            </div>
            <div className="p-5 overflow-y-auto">
              {editing && issued(editing) && (
                <div className="mb-4 rounded-lg border border-amber-300 bg-amber-50 px-4 py-3 text-sm text-amber-900" data-testid="inv-locked">
                  This invoice has been issued, so its lines, amounts and buyer details are locked. You can still change the notes,
                  due date, phone and address. For goods coming back or an amount taken off, use <b>Credit note</b>; to start again,
                  set it to Cancelled and raise a new invoice.
                </div>
              )}
              <div className="grid grid-cols-2 md:grid-cols-3 gap-3 mb-4">
                <Fld l="Invoice No" v={form.invoice_no} oc={(v) => setForm({ ...form, invoice_no: v })} t2="inv-no" ph="Assigned on save" />
                <Fld l="Date" t="date" v={form.date} oc={(v) => setForm({ ...form, date: v })} />
                <Fld l="Due date" t="date" v={form.due_date} oc={(v) => setForm({ ...form, due_date: v })} />
                <div>
                  <div className="text-[11px] font-semibold uppercase tracking-wider text-[var(--ink-3)] mb-1">By</div>
                  <StaffPicker value={form.by_user} onChange={(name) => setForm((f) => ({ ...f, by_user: name }))} />
                </div>
                <div className="col-span-2 md:col-span-3">
                  <div className="text-[11px] font-semibold uppercase tracking-wider text-[var(--ink-3)] mb-1">Customer &amp; project</div>
                  <CustomerProjectPicker customerId={form.customer_id || ""} projectId={form.project_id || ""} allowNewProject={false}
                    onChange={({ customer, project }) => setForm((f) => ({
                      ...f, customer_id: customer?.id || "", project_id: project?.id || "",
                      ...(customer ? { customer: customer.company || customer.name, phone: customer.phone || f.phone,
                                       billing_address: f.billing_address || customer.address || "", gstin: f.gstin || customer.gstin || "" } : {}),
                    }))}
                    testid="inv-cpp" />
                </div>
                <Fld l="Bill to (as printed)" v={form.customer} oc={(v) => setForm({ ...form, customer: v })} cls="col-span-2 md:col-span-3" t2="inv-cust" />
                <Fld l="Billing Address" v={form.billing_address} oc={(v) => setForm({ ...form, billing_address: v })} cls="col-span-2 md:col-span-3" />
                <Fld l="Phone" v={form.phone} oc={(v) => setForm({ ...form, phone: v })} />
                <Fld l="GSTIN" v={form.gstin} oc={(v) => setForm({ ...form, gstin: v })} />
                <div>
                  <label className="text-[11px] font-semibold uppercase tracking-wider text-[var(--ink-3)] block mb-1">Place of Supply</label>
                  <input list="gst-states" value={form.place_of_supply ?? ""} onChange={(e) => setForm({ ...form, place_of_supply: e.target.value })}
                    className="w-full px-3 py-2 rounded-lg border border-[var(--border)] bg-white text-sm outline-none focus:border-[var(--brand)]" data-testid="inv-pos" />
                  <datalist id="gst-states">{GST_STATES.map((st) => <option key={st} value={st} />)}</datalist>
                </div>
                <div className="col-span-2 md:col-span-3 text-sm text-[var(--ink-2)] mt-1" data-testid="inv-igst">
                  {isIgst ? `Interstate supply (outside ${homeState}): IGST applies.` : `Within ${homeState}: CGST + SGST apply.`}
                </div>
              </div>

              <div className="flex flex-wrap items-center justify-between gap-2 mb-2">
                <div className="text-[11px] font-semibold uppercase tracking-wider text-[var(--ink-3)]">Line items</div>
                <ProductPicker onPick={addProduct} className="w-64" testId="invoice-product-picker" />
              </div>
              <div className="overflow-x-auto">
                <table className="w-full text-sm" data-no-stack>
                  <thead className="bg-[var(--surface-2)]">
                    <tr className="text-[10px] uppercase tracking-wider text-[var(--ink-3)]">
                      <th className="text-left px-2 py-2">Description</th>
                      <th className="text-left px-2 py-2 w-20">HSN</th>
                      <th className="text-right px-2 py-2 w-16">Qty</th>
                      <th className="text-left px-2 py-2 w-16">Unit</th>
                      <th className="text-right px-2 py-2 w-24">Rate</th>
                      <th className="text-right px-2 py-2 w-16">Disc%</th>
                      <th className="text-right px-2 py-2 w-16">Tax%</th>
                      <th className="text-right px-2 py-2 w-24">Amount</th>
                      <th className="w-8"></th>
                    </tr>
                  </thead>
                  <tbody>
                    {form.line_items.map((it, i) => {
                      const amt = (it.qty || 0) * (it.rate || 0) * (1 - (it.discount_pct || 0) / 100);
                      return (
                        <tr key={it.id || `${it.description}-${i}`} className="border-t border-[var(--border-light)]">

                          <td className="p-1"><input value={it.description} onChange={(e) => setItem(i, "description", e.target.value)} placeholder="Item description" className="w-full px-2 py-1.5 rounded border border-[var(--border)] text-sm outline-none focus:border-[var(--brand)]" data-testid={`inv-item-desc-${i}`} />
                            {it.sku && (
                              <div className="mt-1 flex items-center gap-1.5 text-[10px] text-[var(--ink-3)]">
                                <span className="font-mono">{it.sku}</span><StockBadge item={stock[it.sku]} qty={it.qty} />
                              </div>
                            )}
                          </td>
                          <td className="p-1">
                            <input list="hsn-options" value={it.hsn || ""} inputMode="numeric" maxLength={8}
                              onChange={(e) => setItem(i, "hsn", e.target.value.replace(/[^0-9]/g, ""))}
                              aria-label={`HSN or SAC for line ${i + 1}`}
                              className="w-full px-1 py-1.5 rounded border border-[var(--border)] text-xs font-mono" data-testid={`inv-item-hsn-${i}`} />
                          </td>
                          <td className="p-1"><input type="number" value={it.qty} onChange={(e) => setItem(i, "qty", parseFloat(e.target.value) || 0)} className="w-full px-2 py-1.5 rounded border border-[var(--border)] text-sm text-right font-mono" data-testid={`inv-item-qty-${i}`} /></td>
                          <td className="p-1">
                            <select value={it.unit || "pcs"} onChange={(e) => setItem(i, "unit", e.target.value)}
                              aria-label={`Unit for line ${i + 1}`}
                              className="w-full px-1 py-1.5 rounded border border-[var(--border)] text-xs" data-testid={`inv-item-unit-${i}`}>
                              {UNIT_OPTIONS.map((u) => <option key={u} value={u}>{u}</option>)}
                            </select>
                          </td>
                          <td className="p-1"><CurrencyInput value={it.rate} onChange={(n) => setItem(i, "rate", n)} className="w-full px-2 py-1.5 rounded border border-[var(--border)] text-sm text-right font-mono" testId={`inv-item-rate-${i}`} /></td>
                          <td className="p-1"><input type="number" value={it.discount_pct} onChange={(e) => setItem(i, "discount_pct", parseFloat(e.target.value) || 0)} className="w-full px-2 py-1.5 rounded border border-[var(--border)] text-sm text-right font-mono" /></td>
                          <td className="p-1">
                            {/* Quick-select slabs rather than a free number box */}
                            <select value={it.tax_pct} onChange={(e) => setItem(i, "tax_pct", parseFloat(e.target.value))}
                              aria-label={`GST slab for line ${i + 1}`}
                              className="w-full px-2 py-1.5 rounded border border-[var(--border)] text-sm text-right font-mono">
                              {GST_SLABS.map((g) => <option key={g} value={g}>{g}%</option>)}
                              {!GST_SLABS.includes(it.tax_pct) && <option value={it.tax_pct}>{it.tax_pct}%</option>}
                            </select>
                          </td>
                          <td className="p-1 text-right font-mono text-sm font-semibold">{inrFull(amt)}</td>
                          <td className="p-1"><button onClick={() => delItem(i)} className="p-1 rounded hover:bg-[var(--danger-soft)] text-[var(--danger)]"><Trash2 size={12} /></button></td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </div>
              <datalist id="hsn-options">{HSN_OPTIONS.map(([h, label]) => <option key={h} value={h}>{label}</option>)}</datalist>
              <div className="mt-2 flex flex-wrap gap-2">
                <button onClick={addItem} className="btn-ghost text-xs" data-testid="inv-add-item"><Plus size={13} />Add line</button>
                <button onClick={addFreight} className="btn-ghost text-xs" title="Freight, loading or transport charges, taxed as a service (SAC 9965)" data-testid="inv-add-freight"><Truck size={13} />Add freight / loading</button>
              </div>

              <div className="mt-5 grid grid-cols-1 md:grid-cols-2 gap-4">
                <div>
                  <label className="text-[11px] font-semibold uppercase tracking-wider text-[var(--ink-3)] block mb-1">Notes</label>
                  <textarea value={form.notes} onChange={(e) => setForm({ ...form, notes: e.target.value })} rows="3" className="w-full px-3 py-2 rounded-lg border border-[var(--border)] text-sm resize-none focus:border-[var(--brand)] outline-none" />
                  <p className="text-xs text-[var(--ink-3)] mt-2">Payments are recorded with the ₹ button on the invoice list{form.sale_id ? " (they go against the sale this invoice was raised from)" : ""}.</p>
                </div>
                <div className="bg-[var(--surface-2)] rounded-lg p-4 text-sm space-y-1.5 font-mono">
                  <Row label="Subtotal" val={computed.subtotal} />
                  <Row label="Discount" val={-computed.discount_total} muted />
                  {isIgst ? (
                    <Row label="IGST" val={computed.igst} />
                  ) : (
                    <>
                      <Row label="CGST" val={computed.cgst} />
                      <Row label="SGST" val={computed.sgst} />
                    </>
                  )}
                  {computed.round_off ? <div className="flex justify-between text-[var(--ink-3)]"><span>Round off</span><span>{paise(computed.round_off)}</span></div> : null}
                  <div className="border-t border-[var(--border)] pt-2 mt-2">
                    <Row label="TOTAL" val={computed.total} bold />
                    <Row label="Paid" val={form.paid} muted />
                    <Row label="Balance" val={computed.balance} bold danger={computed.balance > 0} />
                  </div>
                </div>
              </div>
            </div>
            <div className="px-5 py-4 border-t flex justify-end gap-2">
              <button className="btn-ghost" onClick={() => setShow(false)}>Cancel</button>
              <button className="btn-primary disabled:opacity-60" onClick={save} disabled={saving} data-testid="inv-save">{saving ? "Saving…" : editing ? "Save" : "Create Invoice"}</button>
            </div>
          </div>
        </div>
      )}

      {printRow && <InvoicePrint invoice={printRow} office={office} eway={eways[printRow.id]} onClose={() => setPrintRow(null)} />}
      {payFor && <RecordPayment invoice={payFor} onClose={() => setPayFor(null)} onSaved={() => { setPayFor(null); load(); }} />}
      {ewayFor && <EWayBillDialog invoice={ewayFor} onClose={() => setEwayFor(null)} onChanged={load} />}
      {creditFor && <CreditNoteDialog invoice={creditFor} office={office} onClose={() => setCreditFor(null)} onChanged={load} />}
    </>
  );
}

const paise = (n) => `${n < 0 ? "−" : "+"}₹${Math.abs(Number(n) || 0).toFixed(2)}`;

function Row({ label, val, bold, muted, danger }) {
  return (
    <div className="flex justify-between">
      <span className={`${bold ? "font-bold text-[var(--ink)]" : "text-[var(--ink-2)]"} ${muted ? "text-[var(--ink-3)]" : ""}`}>{label}</span>
      <span className={`${bold ? "font-bold text-[var(--ink)]" : ""} ${danger ? "text-[var(--danger)]" : ""} ${muted ? "text-[var(--ink-3)]" : ""}`}>{inrFull(val)}</span>
    </div>
  );
}

function RecordPayment({ invoice, onClose, onSaved }) {
  const { hasSpecial } = useAuth();
  // Cash ("Other") receipts are the admin's and promoters' alone (owner, Dec 17 2026); the server refuses them otherwise.
  const payModes = hasSpecial?.("view_cash") ? ["Bank", "UPI", "Cheque", "Other"] : ["Bank", "UPI", "Cheque"];
  const [amount, setAmount] = useState(invoice.balance || 0);
  const [date, setDate] = useState(todayIST());
  const [mode, setMode] = useState("Bank");
  const [busy, setBusy] = useState(false);
  const requestId = useRef(newRequestId());     // same id if this save is retried, so the payment is recorded once
  const save = async () => {
    if (busy || !(amount > 0)) return;
    setBusy(true);
    try {
      await api.post("/payments", {
        date, amount, mode, direction: "In", kind: amount >= invoice.balance ? "Final" : "Part",
        phone: invoice.phone || "", remarks: `Invoice ${invoice.invoice_no}`, request_id: requestId.current,
        // A sale-linked invoice's money is tracked on the sale.
        ...(invoice.sale_id ? { against_sale_id: invoice.sale_id } : { against_invoice_id: invoice.id }),
      });
      toast.success("Payment recorded");
      onSaved();
    } catch (e) { toast.error(e?.response?.data?.detail || "Couldn't record the payment"); }
    finally { setBusy(false); }
  };
  return (
    <div className="fixed inset-0 bg-black/40 z-50 flex items-center justify-center p-4" onClick={onClose}>
      <div className="bg-white rounded-xl border w-full max-w-sm max-h-[92vh] overflow-y-auto" onClick={(e) => e.stopPropagation()} data-testid="inv-pay-modal">
        <div className="px-5 py-4 border-b font-heading font-semibold">Record payment · {invoice.invoice_no}</div>
        <div className="p-5 space-y-3">
          <div className="text-sm text-[var(--ink-2)]">Balance due {inrFull(invoice.balance)}</div>
          <Fld l="Amount" t="number" v={amount} oc={(v) => setAmount(parseFloat(v) || 0)} t2="inv-pay-amount" />
          <Fld l="Date" t="date" v={date} oc={setDate} />
          <div>
            <label className="text-[11px] font-semibold uppercase tracking-wider text-[var(--ink-3)] block mb-1">Mode</label>
            <select value={mode} onChange={(e) => setMode(e.target.value)} className="w-full px-3 py-2 rounded-lg border border-[var(--border)] bg-white text-sm">
              {payModes.map((m) => <option key={m}>{m}</option>)}
            </select>
          </div>
        </div>
        <div className="px-5 py-4 border-t flex justify-end gap-2">
          <button className="btn-ghost" onClick={onClose}>Cancel</button>
          <button className="btn-primary disabled:opacity-60" disabled={busy || !(amount > 0)} onClick={save} data-testid="inv-pay-save">{busy ? "Saving…" : "Record"}</button>
        </div>
      </div>
    </div>
  );
}

function Fld({ l, v, oc, t = "text", cls = "", t2, ph }) {
  return (
    <div className={cls}>
      <label className="text-[11px] font-semibold uppercase tracking-wider text-[var(--ink-3)] block mb-1">{l}</label>
      <input type={t} value={v ?? ""} placeholder={ph} onChange={(e) => oc(e.target.value)} className="w-full px-3 py-2 rounded-lg border border-[var(--border)] bg-white text-sm outline-none focus:border-[var(--brand)]" data-testid={t2} />
    </div>
  );
}

function InvoicePrint({ invoice, office, onClose, credit = false, eway = null }) {
  useEffect(() => {
    document.body.classList.add("printing");
    return () => document.body.classList.remove("printing");
  }, []);
  const tax = (invoice.cgst || 0) + (invoice.sgst || 0) + (invoice.igst || 0);
  return (
    <div className="fixed inset-0 bg-white z-[60] overflow-auto print-view">
      <div className="max-w-4xl mx-auto p-8 print:p-0 max-h-[92vh] overflow-y-auto" id="print-area">
        <div className="flex justify-between items-start mb-8 print:mb-6">
          <div>
            <div className="mb-3"><CompanyLogo className="h-12" /></div>
            <div className="font-heading font-bold text-2xl text-[var(--ink)]">{office.legal_name || office.name}</div>
            <div className="text-sm text-[var(--ink-2)]">{[office.address, office.pincode].filter(Boolean).join(" - ")}</div>
            {(office.phone || office.email) && <div className="text-xs text-[var(--ink-3)]">{[office.phone, office.email].filter(Boolean).join(" · ")}</div>}
            {office.gstin && <div className="text-xs font-mono text-[var(--ink-3)] mt-1">GSTIN: {office.gstin} · State: {office.home_state}</div>}
          </div>
          <div className="text-right">
            <div className="text-[10px] uppercase tracking-widest text-[var(--ink-3)] font-semibold">{credit ? "Credit Note" : "Tax Invoice"}</div>
            <div className="font-heading font-bold text-lg mt-1">{credit ? invoice.credit_note_no : invoice.invoice_no}</div>
            <div className="text-sm text-[var(--ink-2)] mt-1">{fmtDate(invoice.date)}</div>
            {credit ? (
              <div className="text-xs text-[var(--ink-3)] mt-0.5" data-testid="cn-against">Against invoice {invoice.invoice_no} of {fmtDate(invoice.invoice_date)}</div>
            ) : invoice.due_date && <div className="text-xs text-[var(--ink-3)] mt-0.5">Due {fmtDate(invoice.due_date)}</div>}
            {!credit && eway?.status === "Generated" && eway.ewb_no && (
              <div className="text-xs mt-0.5" data-testid="inv-print-ewb">
                E-Way Bill <b className="font-mono">{eway.ewb_no}</b>
                {eway.valid_until && <span className="text-[var(--ink-3)]"> · valid till {new Date(eway.valid_until).toLocaleString("en-IN", { timeZone: "Asia/Kolkata", dateStyle: "medium", timeStyle: "short" })}</span>}
              </div>
            )}
          </div>
        </div>

        <div className="grid grid-cols-2 gap-8 mb-8">
          <div>
            <div className="text-[10px] uppercase tracking-widest text-[var(--ink-3)] font-semibold mb-1">Bill to</div>
            <div className="font-semibold text-[var(--ink)]">{invoice.customer}</div>
            <div className="text-sm text-[var(--ink-2)]">{invoice.billing_address}</div>
            {invoice.phone && <div className="text-sm text-[var(--ink-2)] font-mono">📞 {displayPhone(invoice.phone, invoice.phone_country_code)}</div>}
            {invoice.gstin && <div className="text-xs font-mono text-[var(--ink-2)] mt-1">GSTIN: {invoice.gstin}</div>}
          </div>
          <div>
            <div className="text-[10px] uppercase tracking-widest text-[var(--ink-3)] font-semibold mb-1">Place of supply</div>
            <div className="font-medium">{invoice.place_of_supply}</div>
            <div className="text-xs text-[var(--ink-3)] mt-1">{invoice.is_igst ? "Interstate (IGST)" : "Intrastate (CGST + SGST)"}</div>
          </div>
        </div>

        <div className="overflow-x-auto">
          <table className="w-full text-sm mb-6 border-t border-b border-[var(--ink)]">
            <thead>
              <tr className="border-b border-[var(--border)]">
                <th className="text-left py-2 text-[10px] uppercase tracking-wider text-[var(--ink-3)] font-semibold">#</th>
                <th className="text-left py-2 text-[10px] uppercase tracking-wider text-[var(--ink-3)] font-semibold">Description</th>
                <th className="text-left py-2 text-[10px] uppercase tracking-wider text-[var(--ink-3)] font-semibold">HSN</th>
                <th className="text-right py-2 text-[10px] uppercase tracking-wider text-[var(--ink-3)] font-semibold">Qty</th>
                <th className="text-right py-2 text-[10px] uppercase tracking-wider text-[var(--ink-3)] font-semibold">Rate</th>
                <th className="text-right py-2 text-[10px] uppercase tracking-wider text-[var(--ink-3)] font-semibold">Tax%</th>
                <th className="text-right py-2 text-[10px] uppercase tracking-wider text-[var(--ink-3)] font-semibold">Amount</th>
              </tr>
            </thead>
            <tbody>
              {(invoice.line_items || []).map((it, i) => {
                const amt = (it.qty || 0) * (it.rate || 0) * (1 - (it.discount_pct || 0) / 100);
                return (
                  <tr key={it.id || `${it.description}-${i}`} className="border-b border-[var(--border-light)]">

                    <td className="py-3">{i + 1}</td>
                    <td className="py-3">{it.description}</td>
                    <td className="py-3 font-mono">{it.hsn}</td>
                    <td className="py-3 text-right font-mono">{it.qty}{it.unit && it.unit !== "pcs" ? ` ${it.unit}` : ""}</td>
                    <td className="py-3 text-right font-mono">{inrFull(it.rate)}</td>
                    <td className="py-3 text-right font-mono">{it.tax_pct}%</td>
                    <td className="py-3 text-right font-mono font-semibold">{inrFull(amt)}</td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>

        <div className="flex justify-end mb-8">
          <div className="w-72 space-y-1 text-sm font-mono">
            <div className="flex justify-between"><span className="text-[var(--ink-2)]">Subtotal</span><span>{inrFull(invoice.subtotal)}</span></div>
            {invoice.is_igst ? (
              <div className="flex justify-between"><span className="text-[var(--ink-2)]">IGST</span><span>{inrFull(invoice.igst)}</span></div>
            ) : (
              <>
                <div className="flex justify-between"><span className="text-[var(--ink-2)]">CGST</span><span>{inrFull(invoice.cgst)}</span></div>
                <div className="flex justify-between"><span className="text-[var(--ink-2)]">SGST</span><span>{inrFull(invoice.sgst)}</span></div>
              </>
            )}
            {invoice.round_off ? <div className="flex justify-between"><span className="text-[var(--ink-2)]">Round off</span><span>{paise(invoice.round_off)}</span></div> : null}
            <div className="flex justify-between border-t border-[var(--ink)] pt-2 mt-2 font-bold text-base"><span>{credit ? "CREDIT" : "TOTAL"}</span><span>{inrFull(invoice.total)}</span></div>
            {!credit && (
              <>
                {invoice.credited > 0 && <div className="flex justify-between text-[var(--ink-3)]"><span>Credit notes</span><span>−{inrFull(invoice.credited)}</span></div>}
                <div className="flex justify-between text-[var(--ink-3)]"><span>Paid</span><span>{inrFull(invoice.paid)}</span></div>
                <div className={`flex justify-between font-bold ${invoice.balance > 0 ? "text-[var(--danger)]" : ""}`}><span>Balance</span><span>{inrFull(invoice.balance)}</span></div>
              </>
            )}
          </div>
        </div>

        <HsnSummary invoice={invoice} />
        <div className="text-sm text-[var(--ink)] mb-4" data-testid="inv-words"><span className="text-[var(--ink-3)]">Amount in words: </span>{amountInWords(invoice.total)}</div>
        {credit && <div className="text-sm text-[var(--ink)] mb-2"><span className="text-[var(--ink-3)]">Reason: </span>{invoice.reason}</div>}
        <div className="text-xs text-[var(--ink-3)] italic border-t border-[var(--border)] pt-4">
          {invoice.notes}
        </div>
        <div className="grid grid-cols-2 gap-8 mt-6 text-xs" data-testid="inv-bank">
          <div className="flex gap-3">
            {!credit && office.upi_id && (
              <div className="w-20 h-20 border border-dashed border-[var(--border)] rounded flex items-center justify-center text-[9px] text-[var(--ink-3)] text-center shrink-0" title="Space for the UPI QR code">UPI QR</div>
            )}
            {!credit && (office.bank_account_no || office.upi_id) && (
              <div className="space-y-0.5 text-[var(--ink-2)]">
                <div className="text-[10px] uppercase tracking-widest text-[var(--ink-3)] font-semibold">Bank details</div>
                {office.bank_account_name && <div>{office.bank_account_name}</div>}
                {office.bank_name && <div>{office.bank_name}{office.bank_branch ? `, ${office.bank_branch}` : ""}</div>}
                {office.bank_account_no && <div className="font-mono">A/c {office.bank_account_no}</div>}
                {office.bank_ifsc && <div className="font-mono">IFSC {office.bank_ifsc}</div>}
                {office.upi_id && <div className="font-mono">UPI {office.upi_id}</div>}
              </div>
            )}
          </div>
          <div className="text-right">
            <div className="text-[var(--ink-2)]">For {office.legal_name || office.name}</div>
            <div className="h-12" />
            <div className="border-t border-[var(--border)] inline-block pt-1 min-w-[10rem]">{office.signatory || "Authorised signatory"}</div>
          </div>
        </div>
        <div className="text-[10px] text-[var(--ink-3)] mt-8">This is a computer-generated {credit ? "credit note" : "invoice"}.</div>
      </div>
      <div className="no-print fixed bottom-6 right-6 flex gap-2 z-10">
        <button onClick={onClose} className="btn-ghost">Close</button>
        <button onClick={() => window.print()} className="btn-primary" data-testid="print-btn"><Printer size={14} />Print / Save PDF</button>
      </div>
    </div>
  );
}

// HSN / SAC-wise tax summary, as GST invoices print it: taxable value and tax per HSN and rate.
function HsnSummary({ invoice }) {
  const groups = {};
  for (const it of invoice.line_items || []) {
    const taxable = (it.qty || 0) * (it.rate || 0) * (1 - (it.discount_pct || 0) / 100);
    const key = `${it.hsn || "—"}|${it.tax_pct || 0}`;
    const g = groups[key] || (groups[key] = { hsn: it.hsn || "—", rate: it.tax_pct || 0, taxable: 0 });
    g.taxable += taxable;
  }
  const rows = Object.values(groups);
  if (!rows.length) return null;
  const th = "py-1.5 text-[10px] uppercase tracking-wider text-[var(--ink-3)] font-semibold";
  return (
    <table className="w-full text-xs mb-6 border-t border-b border-[var(--border)]" data-testid="inv-hsn-summary">
      <thead>
        <tr className="border-b border-[var(--border-light)]">
          <th className={`${th} text-left`}>HSN / SAC</th>
          <th className={`${th} text-right`}>Taxable value</th>
          {invoice.is_igst ? <th className={`${th} text-right`}>IGST</th>
            : <><th className={`${th} text-right`}>CGST</th><th className={`${th} text-right`}>SGST</th></>}
          <th className={`${th} text-right`}>Total tax</th>
        </tr>
      </thead>
      <tbody>
        {rows.map((g) => {
          const tax = g.taxable * g.rate / 100;
          return (
            <tr key={`${g.hsn}-${g.rate}`} className="border-b border-[var(--border-light)] font-mono">
              <td className="py-1.5">{g.hsn}</td>
              <td className="py-1.5 text-right">{inrFull(g.taxable)}</td>
              {invoice.is_igst ? <td className="py-1.5 text-right">{g.rate}% · {inrFull(tax)}</td>
                : <><td className="py-1.5 text-right">{g.rate / 2}% · {inrFull(tax / 2)}</td><td className="py-1.5 text-right">{g.rate / 2}% · {inrFull(tax / 2)}</td></>}
              <td className="py-1.5 text-right">{inrFull(tax)}</td>
            </tr>
          );
        })}
      </tbody>
    </table>
  );
}

// Credit note / goods returned against an issued invoice (docs/CREDIT_NOTES.md). The server works out the GST exactly
// as the invoice did and puts "back in stock" pieces on the shelf; this screen previews the same sum.
function CreditNoteDialog({ invoice, office, onClose, onChanged }) {
  const [plan, setPlan] = useState(null);
  const [qty, setQty] = useState({});            // line index -> qty to credit
  const [restock, setRestock] = useState({});    // line index -> back in stock?
  const [reason, setReason] = useState("Goods returned");
  const [date, setDate] = useState(todayIST());
  const [notes, setNotes] = useState("");
  const [busy, setBusy] = useState(false);
  const [printNote, setPrintNote] = useState(null);
  const requestId = useRef(newRequestId());

  const load = () => api.get(`/invoices/${invoice.id}/credit-plan`, { skipCache: true })
    .then(({ data }) => setPlan(data))
    .catch((e) => { toast.error(e?.response?.data?.detail || "Couldn't open the invoice"); onClose(); });
  useEffect(() => { load(); }, [invoice.id]); // eslint-disable-line react-hooks/exhaustive-deps

  const preview = useMemo(() => {
    let taxable = 0, tax = 0;
    for (const l of plan?.lines || []) {
      const q = Math.min(Number(qty[l.line_index]) || 0, l.returnable);
      const amt = q * l.rate * (1 - (l.discount_pct || 0) / 100);
      taxable += amt; tax += Math.round(amt * (l.tax_pct || 0)) / 100;
    }
    return { taxable, tax, total: Math.round(taxable + tax) };
  }, [plan, qty]);

  const save = async () => {
    if (busy || !(preview.total > 0)) return;
    setBusy(true);
    try {
      const lines = (plan.lines || []).filter((l) => Number(qty[l.line_index]) > 0)
        .map((l) => ({ line_index: l.line_index, qty: Number(qty[l.line_index]), restock: restock[l.line_index] !== false }));
      const { data } = await api.post(`/invoices/${invoice.id}/credit-notes`, { date, reason, notes, lines, request_id: requestId.current });
      toast.success(`Credit note ${data.credit_note_no} raised for ${inrFull(data.total)}`);
      if (data.refund_due > 0) toast.message(`${inrFull(data.refund_due)} was received beyond what is now owed. Pay it back and record it as a Refund payment.`, { duration: 12000 });
      requestId.current = newRequestId();
      setQty({}); setNotes("");
      onChanged(); load();
    } catch (e) { toast.error(e?.response?.data?.detail || "Couldn't raise the credit note"); }
    finally { setBusy(false); }
  };

  const cancelNote = async (n) => {
    const why = window.prompt(`Cancel credit note ${n.credit_note_no}? Its pieces go out of stock again and the amount is owed again.\n\nWhy?`, "");
    if (why === null) return;
    try {
      await api.post(`/credit-notes/${n.id}/cancel`, { reason: why });
      toast.success(`${n.credit_note_no} cancelled`);
      onChanged(); load();
    } catch (e) { toast.error(e?.response?.data?.detail || "Couldn't cancel it"); }
  };

  const inputCls = "w-full px-2 py-1.5 rounded border border-[var(--border)] text-sm";
  return (
    <div className="fixed inset-0 bg-black/40 z-50 flex items-center justify-center p-2 md:p-4" onClick={onClose}>
      <div className="bg-white rounded-xl border w-full max-w-3xl max-h-[95vh] flex flex-col" onClick={(e) => e.stopPropagation()} data-testid="cn-dialog">
        <div className="flex items-center justify-between px-5 py-4 border-b">
          <h3 className="font-heading font-semibold text-lg">Credit note · {invoice.invoice_no}</h3>
          <button onClick={onClose} className="p-1.5 rounded-md hover:bg-[var(--surface-hover)]" aria-label="Close"><X size={16} /></button>
        </div>
        <div className="p-5 overflow-y-auto space-y-5">
          {!plan ? <div className="text-sm text-[var(--ink-3)]">Loading…</div> : (
            <>
              {plan.refund_due > 0 && (
                <div className="rounded-lg border border-amber-300 bg-amber-50 px-4 py-3 text-sm text-amber-900" data-testid="cn-refund-due">
                  <b>{inrFull(plan.refund_due)}</b> was received beyond what the customer now owes. Pay it back and record it as a
                  Refund payment against the {invoice.sale_id ? "order" : "invoice"}.
                </div>
              )}
              {plan.credit_notes?.length > 0 && (
                <div>
                  <div className="text-[11px] font-semibold uppercase tracking-wider text-[var(--ink-3)] mb-1">Credit notes on this invoice</div>
                  <div className="divide-y divide-[var(--border-light)] border border-[var(--border)] rounded-lg">
                    {plan.credit_notes.map((n) => (
                      <div key={n.id} className="flex flex-wrap items-center gap-x-3 gap-y-1 px-3 py-2 text-sm" data-testid={`cn-row-${n.id}`}>
                        <span className="font-mono text-xs">{n.credit_note_no}</span>
                        <span className="text-[var(--ink-2)]">{fmtDate(n.date)}</span>
                        <span className="text-[var(--ink-2)] flex-1 min-w-[120px]">{n.reason}</span>
                        <span className={`font-mono font-semibold ${n.status === "Cancelled" ? "line-through text-[var(--ink-3)]" : ""}`}>{inrFull(n.total)}</span>
                        {n.status === "Cancelled" ? <span className="text-xs text-[var(--ink-3)]">Cancelled</span> : (
                          <>
                            <button className="btn-ghost text-xs" onClick={() => setPrintNote(n)}><Printer size={12} />Print</button>
                            <button className="btn-ghost text-xs text-[var(--danger)]" onClick={() => cancelNote(n)} data-testid={`cn-cancel-${n.id}`}>Cancel</button>
                          </>
                        )}
                      </div>
                    ))}
                  </div>
                </div>
              )}
              {!plan.can_credit ? (
                <div className="text-sm text-[var(--ink-2)]">This invoice is {String(plan.status || "").toLowerCase()}, so no new credit note can be raised against it.</div>
              ) : (
                <>
                  <div>
                    <div className="text-[11px] font-semibold uppercase tracking-wider text-[var(--ink-3)] mb-1">What is coming back</div>
                    <div className="overflow-x-auto">
                      <table className="w-full text-sm" data-no-stack>
                        <thead className="bg-[var(--surface-2)]">
                          <tr className="text-[10px] uppercase tracking-wider text-[var(--ink-3)]">
                            <th className="text-left px-2 py-2">Item</th>
                            <th className="text-right px-2 py-2 w-20">Invoiced</th>
                            <th className="text-right px-2 py-2 w-20">Can credit</th>
                            <th className="text-right px-2 py-2 w-24">Credit qty</th>
                            <th className="text-center px-2 py-2 w-24">Back in stock</th>
                          </tr>
                        </thead>
                        <tbody>
                          {plan.lines.map((l) => (
                            <tr key={l.line_index} className="border-t border-[var(--border-light)]">
                              <td className="px-2 py-2">{l.description || l.sku}<div className="text-[10px] text-[var(--ink-3)] font-mono">{l.sku} · {inrFull(l.rate)}{l.discount_pct ? ` less ${l.discount_pct}%` : ""} + {l.tax_pct}% GST</div></td>
                              <td className="px-2 py-2 text-right font-mono">{l.invoiced}</td>
                              <td className="px-2 py-2 text-right font-mono">{l.returnable}</td>
                              <td className="px-2 py-2">
                                <input type="number" min="0" max={l.returnable} step="any" disabled={l.returnable <= 0}
                                  value={qty[l.line_index] ?? ""} onChange={(e) => setQty((q) => ({ ...q, [l.line_index]: e.target.value }))}
                                  aria-label={`Quantity to credit for ${l.description || l.sku}`}
                                  className={`${inputCls} text-right font-mono`} data-testid={`cn-qty-${l.line_index}`} />
                              </td>
                              <td className="px-2 py-2 text-center">
                                {l.sku && plan.stock_posted ? (
                                  <input type="checkbox" checked={restock[l.line_index] !== false}
                                    onChange={(e) => setRestock((r) => ({ ...r, [l.line_index]: e.target.checked }))}
                                    aria-label={`Put ${l.description || l.sku} back in stock`} data-testid={`cn-restock-${l.line_index}`} />
                                ) : <span className="text-xs text-[var(--ink-3)]">—</span>}
                              </td>
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    </div>
                    <p className="text-xs text-[var(--ink-3)] mt-1">Untick "Back in stock" for damaged pieces that won't be sold again.</p>
                  </div>
                  <div className="grid grid-cols-1 md:grid-cols-3 gap-3">
                    <div>
                      <label className="text-[11px] font-semibold uppercase tracking-wider text-[var(--ink-3)] block mb-1">Reason</label>
                      <select value={reason} onChange={(e) => setReason(e.target.value)} className={inputCls} data-testid="cn-reason">
                        {(plan.reasons || []).map((r) => <option key={r}>{r}</option>)}
                      </select>
                    </div>
                    <Fld l="Date" t="date" v={date} oc={setDate} />
                    <Fld l="Note (printed)" v={notes} oc={setNotes} />
                  </div>
                  <div className="bg-[var(--surface-2)] rounded-lg p-4 text-sm font-mono space-y-1">
                    <Row label="Taxable value" val={preview.taxable} />
                    <Row label="GST" val={preview.tax} />
                    <Row label="Credit (rounded)" val={preview.total} bold />
                  </div>
                </>
              )}
            </>
          )}
        </div>
        <div className="px-5 py-4 border-t flex justify-end gap-2">
          <button className="btn-ghost" onClick={onClose}>Close</button>
          {plan?.can_credit && (
            <button className="btn-primary disabled:opacity-60" disabled={busy || !(preview.total > 0)} onClick={save} data-testid="cn-save">
              {busy ? "Saving…" : "Raise credit note"}
            </button>
          )}
        </div>
      </div>
      {printNote && <div onClick={(e) => e.stopPropagation()}><InvoicePrint invoice={printNote} office={office} credit onClose={() => setPrintNote(null)} /></div>}
    </div>
  );
}
