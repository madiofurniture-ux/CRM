import { useEffect, useState, useMemo, useRef } from "react";
import Topbar from "@/components/Topbar";
import StageBadge from "@/components/StageBadge";
import SearchSelect from "@/components/SearchSelect";
import { downloadFile, downloadPdf } from "@/lib/pdf";
import api, { formatApiError } from "@/lib/api";
import { useAuth } from "@/context/AuthContext";
import { inrFull, fmtDate, todayIST } from "@/lib/format";
import { X, Plus, Trash2, FileText, ScanText, Loader2, PackageCheck, Receipt, Upload, ShieldCheck, FileSpreadsheet, Wallet } from "lucide-react";
import { Link } from "react-router-dom";
import SortTh from "@/components/SortTh";
import useTableSort from "@/hooks/useTableSort";
import ReceiveGoodsDialog from "@/components/purchasing/ReceiveGoodsDialog";
import PoInvoiceDialog from "@/components/purchasing/PoInvoiceDialog";
import PoImportDialog from "@/components/purchasing/PoImportDialog";
import VendorPaymentsDialog from "@/components/purchasing/VendorPaymentsDialog";
import AllBuying from "@/components/purchasing/AllBuying";
import ApprovalBar from "@/components/ApprovalBar";
import { toast } from "sonner";
import ColumnFilters from "@/components/ColumnFilters";
import useColumnFilters from "@/hooks/useColumnFilters";

const PO_COLUMNS = [
  { key: "po_no", label: "PO no", type: "text" },
  { key: "vendor_name", label: "Vendor", type: "select" },
  { key: "date", label: "Date", type: "date" },
  { key: "expected_date", label: "Expected", type: "date" },
  { key: "status", label: "Status", type: "select" },
  { key: "division", label: "Division", type: "select" },
  { key: "by_user", label: "Raised by", type: "select" },
  { key: "grand_total", label: "Value", type: "number" },
];

const STATUSES = ["Draft", "Issued", "Received", "Cancelled"];
// Mirrors models.GST_SLABS — quick-select instead of typing a rate, with 0%
// as the default so a rate is never silently pre-applied.
const GST_SLABS = [0, 5, 12, 18, 28];

const emptyLine = () => ({ sku: "", description: "", hsn: "", qty: 1, rate: 0, discount_pct: 0, tax_pct: 0 });

const lineAmount = (l) =>
  +(((+l.qty || 0) * (+l.rate || 0)) * (1 - (+l.discount_pct || 0) / 100)).toFixed(2);
const lineTax = (l) => +((lineAmount(l) * (+l.tax_pct || 0)) / 100).toFixed(2);

// Mirrors lifecycle.po_totals — each line taxed at its own slab, because one
// PO legitimately mixes HSN codes. The server recomputes these on save; this
// is only so the form can show a running total.
const totalsOf = (lines) => {
  const subtotal = +lines.reduce((a, l) => a + lineAmount(l), 0).toFixed(2);
  const tax = +lines.reduce((a, l) => a + lineTax(l), 0).toFixed(2);
  return { subtotal, tax, grand: +(subtotal + tax).toFixed(2) };
};

async function downloadPoExcel(po) {
  try {
    await downloadFile(`/purchase-orders/${po.id}/xlsx`, `Purchase Order ${po.po_no || po.id}.xlsx`);
  } catch {
    toast.error("Could not make the Excel file");
  }
}

async function openPoPdf(po) {
  try {
    // Bearer-token authed, so it must be fetched as a blob — same pattern as
    // the inventory price tag and the quote PDF.
    await downloadPdf(`/purchase-orders/${po.id}/pdf`, `Purchase Order ${po.po_no || po.id}`);
  } catch {
    toast.error("Could not generate the purchase order PDF");
  }
}

// Heading clicks (useTableSort): dates, numbers and amounts start newest / biggest first.
const PO_SORT = { po_no: { first: "desc" }, date: { first: "desc" }, subtotal: { first: "desc" }, tax_total: { first: "desc" }, grand_total: { first: "desc" } };

export default function PurchaseOrders() {
  const { user, canAccess, canDo, canSeeCost } = useAuth();
  const [showImport, setShowImport] = useState(false);
  const [nextNo, setNextNo] = useState("");
  const [rows, setRows] = useState([]);
  const [vendors, setVendors] = useState([]);
  const [projects, setProjects] = useState([]);
  const [sales, setSales] = useState([]);
  const [payInfo, setPayInfo] = useState(null);
  const [payPo, setPayPo] = useState(null);    // Vendor payments dialog (docs/PAYABLES.md)
  const [fStatus, setFStatus] = useState("All");
  // Ctrl K opens a PO as /purchase-orders?q=PO-…, as Invoices does.
  const [search, setSearch] = useState(() => new URLSearchParams(window.location.search).get("q") || "");
  const [view, setView] = useState(() => (new URLSearchParams(window.location.search).get("view") === "all" ? "all" : "pos"));
  const [show, setShow] = useState(false);
  const [editingId, setEditingId] = useState(null);
  const [saving, setSaving] = useState(false);
  const [vendorDraft, setVendorDraft] = useState(null);
  const [savingVendor, setSavingVendor] = useState(false);
  const [reading, setReading] = useState(false);
  const [readNote, setReadNote] = useState(null);     // what "Read vendor document" found, shown above the form
  const fileRef = useRef(null);
  const [receiveId, setReceiveId] = useState(null);
  const [invoicePo, setInvoicePo] = useState(null);   // "Attach invoice" for this PO

  const empty = {
    date: todayIST(), vendor_id: "", project_id: "", sale_id: "",
    payment_terms: "", delivery_address: "", expected_date: todayIST(), status: "Draft",
    po_no: "",                // an administrator may type the number of an order raised outside the CRM
    remarks: "", line_items: [emptyLine()],
    billing_pct: 50,          // half billing is the usual case (docs/PURCHASE_RECEIPT.md); 100 = fully billed
    extra_costs: [], cost_split: "value",
  };
  const [form, setForm] = useState(empty);

  const load = () => api.get("/purchase-orders").then(({ data }) => setRows(data)).catch(() => setRows([]));
  useEffect(() => {
    load();
    api.get("/vendors").then(({ data }) => setVendors(data)).catch(() => setVendors([]));
    if (canAccess("projects")) api.get("/projects").then(({ data }) => setProjects(data)).catch(() => setProjects([]));
    if (canAccess("sales")) api.get("/sales").then(({ data }) => setSales(data)).catch(() => setSales([]));
  }, []); // eslint-disable-line react-hooks/exhaustive-deps -- once, on opening

  const vendorOptions = useMemo(() => vendors.map((v) => ({
    id: v.id, label: v.name ? `${v.code} — ${v.name}` : v.code, sub: v.code,
  })), [vendors]);

  const projectOptions = useMemo(() => projects.map((p) => ({
    id: p.id, label: p.project_no, sub: p.customer,
  })), [projects]);

  const cf = useColumnFilters("purchase-orders", PO_COLUMNS);
  const applyColumns = cf.apply;
  const filtered = useMemo(() => {
    const q = search.toLowerCase();
    return applyColumns(rows.filter((r) =>
      (fStatus === "All" || r.status === fStatus) &&
      (!q || (r.po_no || "").toLowerCase().includes(q) ||
        (r.vendor_name || "").toLowerCase().includes(q) ||
        (r.vendor_code || "").toLowerCase().includes(q))
    ));
  }, [rows, fStatus, search, applyColumns]);
  const sorter = useTableSort("po", PO_SORT);
  const sorted = useMemo(() => sorter.apply(filtered), [sorter, filtered]);

  const totals = totalsOf(form.line_items || []);
  // Half billing: the vendor bills `billing_pct` %, the rest is paid in cash (server-computed on save, lc.po_cash_part).
  const billing = +form.billing_pct || 100;
  const cashPart = canSeeCost && billing > 0 && billing < 100 ? +(totals.subtotal * (100 / billing - 1)).toFixed(2) : 0;
  const extraTotal = canSeeCost ? +(form.extra_costs || []).reduce((a, c) => a + Math.max(+c.amount || 0, 0), 0).toFixed(2) : 0;
  const editingPo = editingId ? rows.find((r) => r.id === editingId) : null;
  const [signing, setSigning] = useState(false);

  const loadNextNo = () => {
    if (user?.role === "admin") api.get("/purchase-orders/next-number", { skipCache: true }).then(({ data }) => setNextNo(data.next)).catch(() => setNextNo(""));
  };
  const openNew = () => { loadNextNo(); setForm(empty); setEditingId(null); setReadNote(null); setShow(true); };

  // A vendor's PO / proforma / invoice (PDF or photo) → a new PO form filled for review; saved only by "Create".
  // docs/PO_READER.md
  const readDocument = async (file) => {
    if (!file) return;
    setReading(true);
    try {
      const fd = new FormData();
      fd.append("file", file);
      const { data } = await api.post("/purchase-orders/read", fd, { timeout: 180000 });
      const lines = data.po.line_items || [];
      loadNextNo();
      setForm({ ...empty, ...data.po, expected_date: empty.expected_date, line_items: lines.length ? lines : [emptyLine()] });
      setEditingId(null);
      setReadNote({ file: data.file_name || file.name, source: data.source, vendor: data.vendor, ...data.draft });
      setShow(true);
      toast.success(`${lines.length} line${lines.length === 1 ? "" : "s"} read. Check them before saving.`);
    } catch (e) {
      toast.error(formatApiError(e.response?.data?.detail) || "Couldn't read that document");
    } finally { setReading(false); }
  };

  const openEdit = (po) => {
    setForm({
      date: po.date || "", vendor_id: po.vendor_id || "", project_id: po.project_id || "", sale_id: po.sale_id || "",
      payment_terms: po.payment_terms || "", delivery_address: po.delivery_address || "",
      expected_date: po.expected_date || "", status: po.status || "Draft",
      remarks: po.remarks || "",
      line_items: (po.line_items || []).length ? po.line_items : [emptyLine()],
      billing_pct: po.billing_pct ?? 100,
      extra_costs: po.extra_costs || [], cost_split: po.cost_split || "value",
    });
    setEditingId(po.id);
    setReadNote(null);
    setPayInfo(null);
    // Paid / balance from the wallet entries that name this PO (needs cashbook access).
    api.get(`/purchase-orders/${po.id}/payments`, { skipCache: true }).then(({ data }) => setPayInfo(data)).catch(() => setPayInfo(null));
    setShow(true);
  };

  const setExtra = (i, key, value) => setForm((f) => ({
    ...f, extra_costs: (f.extra_costs || []).map((c, idx) => (idx === i ? { ...c, [key]: value } : c)),
  }));
  const setLine = (i, key, value) => setForm((f) => ({
    ...f, line_items: f.line_items.map((l, idx) => (idx === i ? { ...l, [key]: value } : l)),
  }));
  const addLine = () => setForm((f) => ({ ...f, line_items: [...f.line_items, emptyLine()] }));
  const dropLine = (i) => setForm((f) => ({
    ...f, line_items: f.line_items.filter((_, idx) => idx !== i).length
      ? f.line_items.filter((_, idx) => idx !== i) : [emptyLine()],
  }));

  const saveVendor = async () => {
    const name = (vendorDraft?.name || "").trim();
    if (!name) { toast.error("Vendor name is required"); return; }
    setSavingVendor(true);
    try {
      const { data } = await api.post("/vendors", { name });
      setVendors((v) => [data, ...v]);
      setForm((f) => ({ ...f, vendor_id: data.id }));
      setVendorDraft(null);
      toast.success(`Vendor ${data.code} created`);
    } catch (e) {
      toast.error(e?.response?.data?.detail?.toString?.() || "Could not create vendor");
    } finally { setSavingVendor(false); }
  };

  const save = async () => {
    if (saving) return;
    if (!form.vendor_id) { toast.error("Select a vendor"); return; }
    if (!form.line_items.some((l) => (l.description || l.sku) && +l.qty > 0)) {
      toast.error("Add at least one line item"); return;
    }
    setSaving(true);
    try {
      // po_no, vendor_name/code and every total are assigned server-side —
      // deliberately not sent from here.
      if (editingId) await api.put(`/purchase-orders/${editingId}`, form);
      else await api.post("/purchase-orders", form);
      toast.success(editingId ? "Purchase order updated" : "Purchase order created");
      setShow(false); setEditingId(null); setForm(empty); setReadNote(null); load();
    } catch (e) {
      toast.error(e?.response?.data?.detail?.toString?.() || "Save failed");
    } finally { setSaving(false); }
  };

  // Sign-off on a PO above the approval limit (the server's fixed rule, not an approval process): until it is
  // approved the PO can be saved as Draft but not Issued.
  const signOff = async (approved) => {
    if (!editingId || signing) return;
    setSigning(true);
    try {
      await api.post(`/purchase-orders/${editingId}/approve`, { approved });
      toast.success(approved ? "Approved. Set the status to Issued and save." : "Rejected");
      await load();
    } catch (e) {
      toast.error(formatApiError(e.response?.data?.detail) || "Couldn't save the sign-off");
    } finally { setSigning(false); }
  };

  const remove = async () => {
    if (!editingId) return;
    if (!window.confirm("Delete this purchase order? This cannot be undone.")) return;
    try {
      await api.delete(`/purchase-orders/${editingId}`);
      toast.success("Purchase order deleted");
      setShow(false); setEditingId(null); load();
    } catch { toast.error("Delete failed"); }
  };

  const grandTotal = filtered.reduce((a, b) => a + (b.grand_total || 0), 0);

  return (
    <>
      <Topbar
        title="Purchase Orders"
        subtitle={`${filtered.length} orders · ${inrFull(grandTotal)}`}
        onAdd={openNew}
        addLabel="New PO"
        actions={(
          <>
            <Link to="/purchase-orders/sheets" className="btn-ghost text-sm" data-testid="po-order-sheets"
              title="Material orders typed like the Excel sheet: S no, Finish, Colour, Material Quantity, PO no">
              <FileSpreadsheet size={15} /><span className="hidden sm:inline">Order sheets</span>
            </Link>
            {canDo("inventory", "create") && (
          <>
            {user?.role === "admin" && (
              <button type="button" onClick={() => setShowImport(true)} className="btn-ghost text-sm" data-testid="po-import-open"
                title="Add the purchase orders in MADIO's Purchase Order book">
                <Upload size={15} /><span className="hidden sm:inline">Import from book</span>
              </button>
            )}
            <button type="button" onClick={() => fileRef.current?.click()} disabled={reading}
              className="btn-ghost text-sm disabled:opacity-60" data-testid="po-read-document"
              title="Upload the vendor's PO, proforma or invoice (PDF, Excel or photo) to fill a new PO">
              {reading ? <Loader2 size={15} className="animate-spin" /> : <ScanText size={15} />}
              <span className="hidden sm:inline">{reading ? "Reading…" : "Read vendor document"}</span>
            </button>
            <input ref={fileRef} type="file" accept="application/pdf,.xlsx,.xls,.csv,application/vnd.openxmlformats-officedocument.spreadsheetml.sheet,application/vnd.ms-excel,text/csv,image/jpeg,image/png,image/webp" className="hidden"
              data-testid="po-read-input" onChange={(e) => { readDocument(e.target.files?.[0]); e.target.value = ""; }} />
          </>
            )}
          </>
        )}
      />

      <div className="p-6" data-testid="purchase-orders-page">
        {/* All buying (owner's choice, Dec 17 2026): vendor orders and vendor quote requests listed with the POs. */}
        <div className="inline-flex items-center gap-1 bg-[var(--surface-2)] rounded-lg p-0.5 mb-4" role="tablist" data-testid="po-view">
          {[["pos", "Purchase orders"], ["all", "All buying"]].map(([id, label]) => (
            <button key={id} type="button" role="tab" aria-selected={view === id} onClick={() => setView(id)}
              data-testid={`po-view-${id}`}
              className={`px-3 py-1.5 text-sm rounded-md font-medium whitespace-nowrap ${view === id
                ? "bg-white shadow-sm text-[var(--ink)]" : "text-[var(--ink-2)]"}`}>
              {label}
            </button>
          ))}
        </div>
        {view === "all" ? <AllBuying pos={rows} /> : (<>
        <div className="flex flex-wrap gap-2 mb-4">
          <input
            placeholder="Search PO number or vendor…"
            value={search} onChange={(e) => setSearch(e.target.value)}
            className="px-3 py-2 rounded-lg bg-[var(--surface)] border border-[var(--border)] text-sm outline-none focus:border-[var(--brand)] w-72"
            data-testid="po-search"
          />
          <select value={fStatus} onChange={(e) => setFStatus(e.target.value)} aria-label="Filter by status"
            className="px-3 py-2 rounded-lg bg-[var(--surface)] border border-[var(--border)] text-sm">
            <option>All</option>
            {STATUSES.map((s) => <option key={s}>{s}</option>)}
          </select>
          <ColumnFilters filters={cf} rows={rows} shown={filtered.length} testid="po-filters" />
        </div>

        <div className="bg-[var(--surface)] border border-blue-100/80 rounded-2xl overflow-hidden">
          <div className="overflow-x-auto">
            <table className="w-full text-sm">
              <thead className="bg-[var(--surface-2)]">
                <tr className="text-[11px] uppercase tracking-wider text-[var(--ink-3)]">
                  <SortTh sorter={sorter} k="po_no" className="text-left font-semibold px-4 py-2.5">PO #</SortTh>
                  <SortTh sorter={sorter} k="date" className="text-left font-semibold px-4 py-2.5">Date</SortTh>
                  <SortTh sorter={sorter} k="vendor_name" className="text-left font-semibold px-4 py-2.5">Vendor</SortTh>
                  <th className="text-left font-semibold px-4 py-2.5">Project</th>
                  <SortTh sorter={sorter} k="subtotal" right className="text-right font-semibold px-4 py-2.5">Subtotal</SortTh>
                  <SortTh sorter={sorter} k="tax_total" right className="text-right font-semibold px-4 py-2.5">GST</SortTh>
                  <SortTh sorter={sorter} k="grand_total" right className="text-right font-semibold px-4 py-2.5">Total</SortTh>
                  <SortTh sorter={sorter} k="status" className="text-left font-semibold px-4 py-2.5">Status</SortTh>
                  <th className="w-12"></th>
                </tr>
              </thead>
              <tbody>
                {sorted.map((po) => (
                  <tr key={po.id} onClick={() => openEdit(po)}
                    className="border-t border-[var(--border-light)] hover:bg-[var(--surface-2)]/50 cursor-pointer"
                    data-testid={`po-${po.id}`}>
                    <td className="px-4 py-3 font-mono text-xs font-semibold">{po.po_no}</td>
                    <td className="px-4 py-3 text-[var(--ink-2)]">{fmtDate(po.date)}</td>
                    <td className="px-4 py-3">{po.vendor_name || po.vendor_code || "—"}</td>
                    <td className="px-4 py-3 text-[var(--ink-2)] text-xs">
                      {projects.find((p) => p.id === po.project_id)?.project_no || "—"}
                    </td>
                    <td className="px-4 py-3 text-right font-mono">{inrFull(po.subtotal)}</td>
                    <td className="px-4 py-3 text-right font-mono text-[var(--ink-2)]">{inrFull(po.tax_total)}</td>
                    <td className="px-4 py-3 text-right font-mono font-semibold">{inrFull(po.grand_total)}</td>
                    <td className="px-4 py-3">
                      <StageBadge stage={po.status} />
                      {po.approval === "pending" && (
                        <span className="ml-1 inline-flex items-center gap-0.5 text-[10px] text-amber-700" title="Above the sign-off limit: open it to approve" data-testid={`po-needs-signoff-${po.id}`}>
                          <ShieldCheck size={11} /> needs sign-off
                        </span>
                      )}
                      {po.vendor_invoices?.length > 0 && (
                        <span className="ml-1 inline-flex items-center gap-0.5 text-[10px] text-emerald-700" title="Vendor invoice attached">
                          <Receipt size={11} /> invoice
                        </span>
                      )}
                    </td>
                    <td className="px-2 py-3">
                      <button
                        onClick={(e) => { e.stopPropagation(); openPoPdf(po); }}
                        className="p-1.5 rounded-md hover:bg-[var(--surface-2)] text-[var(--ink-3)] hover:text-[var(--brand)]"
                        title="Open PDF" aria-label={`Open PDF for ${po.po_no}`}
                        data-testid={`po-pdf-${po.id}`}
                      >
                        <FileText size={15} strokeWidth={1.8} />
                      </button>
                      <button
                        onClick={(e) => { e.stopPropagation(); downloadPoExcel(po); }}
                        className="p-1.5 rounded-md hover:bg-[var(--surface-2)] text-[var(--ink-3)] hover:text-[var(--brand)]"
                        title="Download as Excel" aria-label={`Download ${po.po_no} as Excel`}
                        data-testid={`po-xlsx-${po.id}`}
                      >
                        <FileSpreadsheet size={15} strokeWidth={1.8} />
                      </button>
                    </td>
                  </tr>
                ))}
                {filtered.length === 0 && (
                  <tr><td colSpan={9} className="text-center py-12 text-[var(--ink-3)]">No purchase orders yet</td></tr>
                )}
              </tbody>
            </table>
          </div>
        </div>
        </>)}
      </div>

      {showImport && <PoImportDialog onClose={() => setShowImport(false)} onDone={load} />}
      {show && (
        <div className="fixed inset-0 bg-black/40 z-50 flex items-center justify-center p-4" onClick={() => setShow(false)}>
          <div className="bg-white rounded-xl border w-full max-w-4xl max-h-[92vh] overflow-y-auto" onClick={(e) => e.stopPropagation()}>
            <div className="flex items-center justify-between px-5 py-4 border-b sticky top-0 bg-white z-10">
              <h3 className="font-heading font-semibold text-lg">
                {editingId ? "Edit Purchase Order" : "New Purchase Order"}
              </h3>
              <button onClick={() => setShow(false)} className="p-1.5 rounded-md hover:bg-[var(--surface-hover)]"><X size={16} /></button>
            </div>

            <div className="p-5 space-y-4">
              {editingPo && ["pending", "rejected"].includes(editingPo.approval) && (
                <div className="rounded-lg border border-amber-300 bg-amber-50 px-4 py-3 text-sm text-amber-900 flex flex-wrap items-center gap-3" data-testid="po-signoff">
                  <ShieldCheck size={18} className="shrink-0" />
                  <div className="flex-1 min-w-[14rem]">
                    <div className="font-semibold">
                      {editingPo.approval === "rejected" ? "Sign-off was refused" : "Needs sign-off before it can be issued"}
                    </div>
                    <div className="text-xs">
                      This order is {inrFull(editingPo.payable_total ?? editingPo.grand_total)}, above the sign-off limit. It can stay
                      a Draft. Once it is approved, set the status to Issued and save.
                      {!canDo("inventory", "approve") && " Ask an administrator or the accountant to approve it."}
                    </div>
                  </div>
                  {canDo("inventory", "approve") && (
                    <>
                      <button type="button" className="btn-primary text-sm disabled:opacity-60" disabled={signing} onClick={() => signOff(true)} data-testid="po-approve">
                        {signing ? "Saving…" : "Approve"}
                      </button>
                      {editingPo.approval === "pending" && (
                        <button type="button" className="btn-ghost text-sm text-red-700" disabled={signing} onClick={() => signOff(false)} data-testid="po-reject">Reject</button>
                      )}
                    </>
                  )}
                </div>
              )}
              {editingPo?.approval === "approved" && (
                <div className="text-xs text-emerald-700 flex items-center gap-1.5" data-testid="po-signed-off">
                  <ShieldCheck size={14} /> Signed off{editingPo.approved_by ? ` by ${editingPo.approved_by}` : ""}
                </div>
              )}
              {editingId && <ApprovalBar entity="purchase_order" recordId={editingId} />}
              {readNote && !editingId && (
                <div className="rounded-lg border border-amber-300 bg-amber-50 px-4 py-3 text-sm text-amber-900" data-testid="po-read-note">
                  <div className="font-semibold">
                    Filled from {readNote.file}{readNote.source === "ai" ? " (read by Claude)" : ""}. Check every line before saving.
                  </div>
                  <div className="text-xs mt-1">
                    {[readNote.document_no && `Document ${readNote.document_no}`,
                      readNote.vendor_gstin && `GSTIN ${readNote.vendor_gstin}`,
                      readNote.vendor ? `Vendor: ${readNote.vendor.name}` : readNote.vendor_name && `Printed vendor: ${readNote.vendor_name}`,
                      readNote.grand_total > 0 && `Document total ${inrFull(readNote.grand_total)} · this form ${inrFull(totals.grand)}`]
                      .filter(Boolean).join(" · ")}
                  </div>
                  {readNote.grand_total > 0 && Math.abs(readNote.grand_total - totals.grand) > Math.max(2, readNote.grand_total * 0.01) && (
                    <div className="text-xs mt-1 font-semibold">The totals differ: check quantities, rates, discounts and GST %.</div>
                  )}
                  {(readNote.notes || []).length > 0 && (
                    <ul className="text-xs mt-1 list-disc pl-4">{readNote.notes.map((n, i) => <li key={i}>{n}</li>)}</ul>
                  )}
                </div>
              )}
              {user?.role === "admin" && !editingId && (
                <div data-testid="po-number-field">
                  <label className="text-[11px] font-semibold uppercase tracking-wider text-[var(--ink-3)] block mb-1" htmlFor="po-no-input">PO number</label>
                  <input id="po-no-input" value={form.po_no || ""} onChange={(e) => setForm({ ...form, po_no: e.target.value })}
                    placeholder={nextNo ? `Leave blank for ${nextNo}` : "Leave blank for the next number"}
                    className="w-full px-3 py-2 text-sm border border-[var(--border)] rounded-lg font-mono" data-testid="po-no-input" />
                  <p className="text-xs text-[var(--ink-3)] mt-1">Only for an order that already has its own number (for example AF/26-27/213). It must not exist yet.</p>
                </div>
              )}
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
                <div>
                  <label className="text-[11px] font-semibold uppercase tracking-wider text-[var(--ink-3)] block mb-1">Vendor *</label>
                  <SearchSelect
                    options={vendorOptions}
                    value={form.vendor_id}
                    onChange={(id) => setForm({ ...form, vendor_id: id })}
                    placeholder="Search vendor, name or code…"
                    emptyLabel="No vendors found"
                    testId="po-vendor"
                    createLabel="Vendor"
                    onCreate={(term) => setVendorDraft({ name: term })}
                  />
                  {vendorDraft && (
                    <div className="mt-2 p-3 rounded-lg border border-[var(--brand)] bg-[var(--brand-soft)]/30 flex items-end gap-2">
                      <div className="flex-1">
                        <label className="text-[11px] font-semibold uppercase tracking-wider text-[var(--ink-3)] block mb-1">New vendor name</label>
                        <input
                          autoFocus value={vendorDraft.name}
                          onChange={(e) => setVendorDraft({ name: e.target.value })}
                          onKeyDown={(e) => { if (e.key === "Enter") { e.preventDefault(); saveVendor(); } }}
                          className="w-full px-3 py-2 rounded-lg border border-[var(--border)] bg-white text-sm outline-none focus:border-[var(--brand)]"
                          data-testid="po-vendor-new-name"
                        />
                      </div>
                      <button type="button" className="btn-primary text-xs shrink-0 disabled:opacity-60"
                        onClick={saveVendor} disabled={savingVendor} data-testid="po-vendor-new-save">
                        {savingVendor ? "Saving…" : "Create"}
                      </button>
                      <button type="button" className="btn-ghost text-xs shrink-0" onClick={() => setVendorDraft(null)}>Cancel</button>
                    </div>
                  )}
                </div>
                <div>
                  <label className="text-[11px] font-semibold uppercase tracking-wider text-[var(--ink-3)] block mb-1">Against project</label>
                  <SearchSelect
                    options={projectOptions}
                    value={form.project_id}
                    onChange={(id) => setForm({ ...form, project_id: id })}
                    placeholder="Not project-linked"
                    emptyLabel="No projects found"
                    testId="po-project"
                  />
                  <div className="text-[11px] text-[var(--ink-3)] mt-1">
                    Linking feeds this order's cost into the project's P&amp;L once it leaves Draft.
                  </div>
                </div>
                {editingId && payInfo && (
                  <div className="sm:col-span-2 text-xs bg-[var(--surface-2)] rounded-lg px-3 py-2 flex flex-wrap gap-x-6 gap-y-1" data-testid="po-paid-summary">
                    <span>Value <b className="font-mono">{inrFull(payInfo.value)}</b></span>
                    <span>Paid <b className="font-mono">{inrFull(payInfo.paid)}</b></span>
                    {payInfo.pending > 0 && <span>Awaiting approval <b className="font-mono">{inrFull(payInfo.pending)}</b></span>}
                    <span>Balance <b className="font-mono text-[var(--danger)]">{inrFull(payInfo.balance)}</b></span>
                  </div>
                )}
                <div>
                  <label className="text-[11px] font-semibold uppercase tracking-wider text-[var(--ink-3)] block mb-1">Against sales order</label>
                  <SearchSelect
                    options={sales
                      .filter((s) => !form.project_id || s.project_id === form.project_id)
                      .map((s) => ({ id: s.id, label: s.sale_no || s.id, sub: s.customer }))}
                    value={form.sale_id}
                    onChange={(id) => setForm({ ...form, sale_id: id })}
                    placeholder="Chosen from the project when it has one order"
                    emptyLabel="No sales orders found"
                    testId="po-sale"
                  />
                  <div className="text-[11px] text-[var(--ink-3)] mt-1">
                    One order can have several POs; this decides which order's margin carries this cost.
                  </div>
                </div>
                <PF l="Date" t="date" v={form.date} oc={(v) => setForm({ ...form, date: v })} />
                <PF l="Expected delivery" t="date" v={form.expected_date} oc={(v) => setForm({ ...form, expected_date: v })} />
                <PF l="Payment terms" v={form.payment_terms} oc={(v) => setForm({ ...form, payment_terms: v })} placeholder="e.g. 50% advance, balance on delivery" />
                {canSeeCost && (
                  <div>
                    <label className="text-[11px] font-semibold uppercase tracking-wider text-[var(--ink-3)] block mb-1">Billed share</label>
                    <div className="flex items-center gap-2">
                      <input type="number" min="1" max="100" value={form.billing_pct}
                        onChange={(e) => setForm({ ...form, billing_pct: e.target.value })}
                        className="w-24 px-3 py-2 rounded-lg border border-[var(--border)] bg-white text-sm text-right font-mono" data-testid="po-billing-pct" />
                      <span className="text-sm">%</span>
                      {[50, 100].map((v) => (
                        <button key={v} type="button" onClick={() => setForm({ ...form, billing_pct: v })}
                          className={`px-2 py-1 rounded border text-xs ${+form.billing_pct === v ? "border-[var(--brand)] text-[var(--brand)]" : "border-[var(--border)]"}`}>
                          {v === 50 ? "Half billing" : "Full bill"}
                        </button>
                      ))}
                    </div>
                    <div className="text-[11px] text-[var(--ink-3)] mt-1">
                      The vendor's bill (with GST) covers this share of the real price; the rest is paid in cash.
                    </div>
                  </div>
                )}
                {canSeeCost && (
                  <div className="sm:col-span-2" data-testid="po-extra-costs">
                    <label className="text-[11px] font-semibold uppercase tracking-wider text-[var(--ink-3)] block mb-1">
                      Other costs of getting the goods here
                    </label>
                    <div className="space-y-1.5">
                      {(form.extra_costs || []).map((c, i) => (
                        <div key={i} className="flex items-center gap-2">
                          <input value={c.label} onChange={(e) => setExtra(i, "label", e.target.value)} placeholder="Transport, unloading, packing…"
                            aria-label={`Extra cost ${i + 1}`} className="flex-1 min-w-0 px-3 py-1.5 rounded-lg border border-[var(--border)] bg-white text-sm"
                            data-testid={`po-extra-label-${i}`} />
                          <input type="number" min="0" value={c.amount} onChange={(e) => setExtra(i, "amount", parseFloat(e.target.value) || 0)}
                            aria-label={`Extra cost ${i + 1} amount`} className="w-28 px-3 py-1.5 rounded-lg border border-[var(--border)] bg-white text-sm text-right font-mono"
                            data-testid={`po-extra-amount-${i}`} />
                          <button type="button" className="p-1 rounded hover:bg-red-50 text-red-600" aria-label={`Remove extra cost ${i + 1}`}
                            onClick={() => setForm((f) => ({ ...f, extra_costs: f.extra_costs.filter((_, j) => j !== i) }))}><Trash2 size={13} /></button>
                        </div>
                      ))}
                      <div className="flex flex-wrap items-center gap-3">
                        <button type="button" className="btn-ghost text-xs" data-testid="po-extra-add"
                          onClick={() => setForm((f) => ({ ...f, extra_costs: [...(f.extra_costs || []), { label: "", amount: 0 }] }))}>
                          + Add a cost
                        </button>
                        <label className="text-xs text-[var(--ink-3)] flex items-center gap-1.5">Spread over the products by
                          <select value={form.cost_split || "value"} onChange={(e) => setForm({ ...form, cost_split: e.target.value })}
                            className="px-2 py-1 rounded border border-[var(--border)] bg-white text-xs" data-testid="po-cost-split">
                            <option value="value">their value</option>
                            <option value="qty">quantity</option>
                            <option value="equal">equally per line</option>
                          </select>
                        </label>
                      </div>
                    </div>
                    <div className="text-[11px] text-[var(--ink-3)] mt-1">
                      Counted in each stock item's landing cost with any line marked as a charge. They don't change this PO's total or what is
                      owed to the vendor: pay and book them as usual (Money requests).
                    </div>
                  </div>
                )}
                <div>
                  <label className="text-[11px] font-semibold uppercase tracking-wider text-[var(--ink-3)] block mb-1">Status</label>
                  <select value={form.status} onChange={(e) => setForm({ ...form, status: e.target.value })}
                    className="w-full px-3 py-2 rounded-lg border border-[var(--border)] bg-white text-sm" data-testid="po-status">
                    {/* Received comes from Receive goods once everything has arrived, not from this list. */}
                    {STATUSES.filter((s) => s !== "Received" || form.status === "Received").map((s) => <option key={s}>{s}</option>)}
                  </select>
                </div>
                <PF l="Delivery address" v={form.delivery_address} oc={(v) => setForm({ ...form, delivery_address: v })} cls="sm:col-span-2" />
              </div>

              {/* Line items */}
              <div>
                <div className="flex items-center justify-between mb-2">
                  <label className="text-[11px] font-semibold uppercase tracking-wider text-[var(--ink-3)]">Line items</label>
                  <button type="button" onClick={addLine} className="btn-ghost text-xs" data-testid="po-add-line">
                    <Plus size={13} /> Add line
                  </button>
                </div>
                <div className="overflow-x-auto border border-[var(--border-light)] rounded-lg">
                  <table className="w-full text-sm" data-no-stack>
                    <thead className="bg-[var(--surface-2)]">
                      <tr className="text-[10px] uppercase tracking-wider text-[var(--ink-3)]">
                        <th className="text-left font-semibold px-2 py-2">Description</th>
                        <th className="text-left font-semibold px-2 py-2 w-24">HSN/SAC</th>
                        <th className="text-right font-semibold px-2 py-2 w-16">Qty</th>
                        <th className="text-right font-semibold px-2 py-2 w-24">Rate</th>
                        <th className="text-right font-semibold px-2 py-2 w-16">Disc%</th>
                        <th className="text-left font-semibold px-2 py-2 w-24">GST</th>
                        <th className="text-right font-semibold px-2 py-2 w-24">Amount</th>
                        <th className="w-8"></th>
                      </tr>
                    </thead>
                    <tbody>
                      {form.line_items.map((l, i) => (
                        <tr key={i} className="border-t border-[var(--border-light)]">
                          <td className="p-1">
                            <div className="flex items-center gap-2">
                              {l.thumb && <img src={l.thumb} alt="" className="w-9 h-9 rounded object-cover shrink-0" data-testid={`po-line-thumb-${i}`} />}
                              <LineInput v={l.description} oc={(v) => setLine(i, "description", v)} testId={`po-line-desc-${i}`} />
                            </div>
                            {canSeeCost && (
                              <label className="mt-0.5 ml-1 inline-flex items-center gap-1 text-[11px] text-[var(--ink-3)] cursor-pointer"
                                title="Transport, packing, loading… billed by the vendor: not stock; its cost is spread over the products">
                                <input type="checkbox" checked={!!l.is_charge} onChange={(e) => setLine(i, "is_charge", e.target.checked)}
                                  data-testid={`po-line-charge-${i}`} /> Charge, spread over the products
                              </label>
                            )}
                          </td>
                          <td className="p-1"><LineInput v={l.hsn} oc={(v) => setLine(i, "hsn", v)} testId={`po-line-hsn-${i}`} /></td>
                          <td className="p-1"><LineInput t="number" right v={l.qty} oc={(v) => setLine(i, "qty", parseFloat(v) || 0)} /></td>
                          <td className="p-1"><LineInput t="number" right v={l.rate} oc={(v) => setLine(i, "rate", parseFloat(v) || 0)} /></td>
                          <td className="p-1"><LineInput t="number" right v={l.discount_pct} oc={(v) => setLine(i, "discount_pct", parseFloat(v) || 0)} /></td>
                          <td className="p-1">
                            {/* Quick-select slabs, defaulting to 0% */}
                            <select value={l.tax_pct} onChange={(e) => setLine(i, "tax_pct", parseFloat(e.target.value))}
                              aria-label={`GST slab for line ${i + 1}`}
                              className="w-full px-2 py-1.5 rounded border border-[var(--border)] text-sm"
                              data-testid={`po-line-gst-${i}`}>
                              {GST_SLABS.map((g) => <option key={g} value={g}>{g}%</option>)}
                            </select>
                          </td>
                          <td className="p-1 text-right font-mono text-xs pr-2">{inrFull(lineAmount(l))}</td>
                          <td className="p-1">
                            <button type="button" onClick={() => dropLine(i)}
                              className="p-1 rounded hover:bg-red-50 text-red-600"
                              aria-label={`Remove line ${i + 1}`}>
                              <Trash2 size={13} />
                            </button>
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </div>

              <div className="flex justify-end">
                <div className="w-64 text-sm space-y-1">
                  <Row label="Subtotal" value={totals.subtotal} />
                  <Row label="GST" value={totals.tax} />
                  <div className="flex justify-between font-semibold border-t border-[var(--border)] pt-1">
                    <span>{cashPart ? "Vendor's bill" : "Grand total"}</span>
                    <span className="font-mono" data-testid="po-grand-total">{inrFull(totals.grand)}</span>
                  </div>
                  {cashPart > 0 && (
                    <>
                      <Row label={`Cash part (billed at ${billing}%)`} value={cashPart} />
                      <div className="flex justify-between font-semibold border-t border-[var(--border)] pt-1">
                        <span>Total to pay</span>
                        <span className="font-mono" data-testid="po-payable-total">{inrFull(totals.grand + cashPart)}</span>
                      </div>
                      <div className="flex justify-between text-[var(--ink-3)] text-xs">
                        <span>Real cost before GST</span><span className="font-mono" data-testid="po-landing-total">{inrFull(totals.subtotal + cashPart)}</span>
                      </div>
                    </>
                  )}
                  {canSeeCost && extraTotal > 0 && (
                    <div className="flex justify-between text-[var(--ink-3)] text-xs" data-testid="po-stock-cost">
                      <span>Stock cost, with {inrFull(extraTotal)} other costs</span>
                      <span className="font-mono">{inrFull(totals.subtotal + cashPart + extraTotal)}</span>
                    </div>
                  )}
                  <div className="text-[10px] text-[var(--ink-3)] pt-1">Recalculated server-side on save.</div>
                </div>
              </div>

              <PF l="Remarks" v={form.remarks} oc={(v) => setForm({ ...form, remarks: v })} cls="col-span-2" />
            </div>

            <div className="px-5 py-4 border-t flex items-center gap-2 sticky bottom-0 bg-white">
              {editingId && <button className="btn-ghost text-red-600 hover:bg-red-50" onClick={remove} data-testid="po-delete">Delete</button>}
              <div className="flex-1" />
              {editingPo && canDo("inventory", "edit") && (
                <button type="button" className="btn-ghost" onClick={() => setInvoicePo(editingPo)} data-testid="po-attach-invoice">
                  <Receipt size={15} /> {editingPo.vendor_invoices?.length ? "Invoices" : "Attach invoice"}
                </button>
              )}
              {editingPo && ["Issued", "Received"].includes(editingPo.status) && canDo("inventory", "edit") && (
                <button type="button" className="btn-ghost" onClick={() => setReceiveId(editingId)} data-testid="po-receive">
                  <PackageCheck size={15} /> Receive goods
                </button>
              )}
              {editingPo && canDo("cashbook", "view") && (
                <button type="button" className="btn-ghost" onClick={() => setPayPo(editingPo)} data-testid="po-vendor-payments">
                  <Wallet size={15} /> Payments
                </button>
              )}
              <button className="btn-ghost" onClick={() => setShow(false)}>Cancel</button>
              <button className="btn-primary disabled:opacity-60" onClick={save} disabled={saving} data-testid="po-save">
                {saving ? "Saving…" : editingId ? "Save Changes" : "Create PO"}
              </button>
            </div>
          </div>
        </div>
      )}
      {invoicePo && (
        <PoInvoiceDialog po={invoicePo} onClose={() => { setInvoicePo(null); load(); }}
          onDone={() => { setInvoicePo(null); setShow(false); setEditingId(null); load(); }} />
      )}
      {payPo && (
        <VendorPaymentsDialog po={payPo} onClose={() => setPayPo(null)}
          onDone={() => api.get(`/purchase-orders/${payPo.id}/payments`, { skipCache: true }).then(({ data }) => setPayInfo(data)).catch(() => {})} />
      )}
      {receiveId && (
        <ReceiveGoodsDialog poId={receiveId} onClose={() => setReceiveId(null)}
          onDone={() => { setReceiveId(null); setShow(false); setEditingId(null); load(); }} />
      )}
    </>
  );
}

function Row({ label, value }) {
  return (
    <div className="flex justify-between text-[var(--ink-2)]">
      <span>{label}</span><span className="font-mono">{inrFull(value)}</span>
    </div>
  );
}

function PF({ l, v, oc, t = "text", cls = "", placeholder = "" }) {
  return (
    <div className={cls}>
      <label className="text-[11px] font-semibold uppercase tracking-wider text-[var(--ink-3)] block mb-1">{l}</label>
      <input type={t} value={v} placeholder={placeholder} onChange={(e) => oc(e.target.value)}
        className="w-full px-3 py-2 rounded-lg border border-[var(--border)] bg-white text-sm outline-none focus:border-[var(--brand)]" />
    </div>
  );
}

function LineInput({ v, oc, t = "text", right = false, testId }) {
  return (
    <input type={t} value={v} onChange={(e) => oc(e.target.value)} data-testid={testId}
      className={`w-full px-2 py-1.5 rounded border border-[var(--border)] text-sm ${right ? "text-right font-mono" : ""}`} />
  );
}
