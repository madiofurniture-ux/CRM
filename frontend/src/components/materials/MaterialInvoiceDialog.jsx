import { useEffect, useMemo, useState } from "react";
import { AlertTriangle, FileUp, Loader2, PackageCheck } from "lucide-react";
import { toast } from "sonner";
import Dialog from "@/components/ui/Dialog";
import SearchSelect from "@/components/SearchSelect";
import api, { formatApiError } from "@/lib/api";
import { inrFull } from "@/lib/format";

const lbl = "text-[11px] font-semibold uppercase tracking-wider text-[var(--ink-3)] block mb-1";
const input = "w-full px-2.5 py-1.5 rounded-lg border border-[var(--border)] bg-white text-sm";

/**
 * Load a vendor invoice into material stock (docs/MATERIAL_STOCK.md): the accounts team picks the partner's PDF
 * (Heuristic Formulations for MAP), checks what was read — invoice no and date, vendor, each line's item, batch,
 * quantity and unit — and saves it. Each line tops up a stock item it matches or makes a new one; the invoice PDF is
 * kept with the receipt. POST /material-receipts/read, POST /material-receipts.
 */
export default function MaterialInvoiceDialog({ division = "MAP", onClose, onDone }) {
  const [busy, setBusy] = useState(false);
  const [plan, setPlan] = useState(null);
  const [head, setHead] = useState({});
  const [rows, setRows] = useState([]);
  const [poComplete, setPoComplete] = useState(true);
  const [vendors, setVendors] = useState([]);
  const [stock, setStock] = useState([]);

  useEffect(() => {
    api.get("/vendors").then(({ data }) => setVendors(Array.isArray(data) ? data : [])).catch(() => setVendors([]));
    api.get(`/material-stock?division=${encodeURIComponent(division)}`, { skipCache: true })
      .then(({ data }) => setStock(data?.rows || [])).catch(() => setStock([]));
  }, [division]);
  const vendorOptions = useMemo(() => vendors.map((v) => ({ id: v.id, label: v.name, sub: v.code || "" })), [vendors]);
  const stockOptions = useMemo(() => stock.map((s) => ({ id: s.id, label: `${s.sku} — ${s.name}`, sub: `${s.on_hand} ${s.unit || ""} on hand` })), [stock]);

  const read = async (file) => {
    if (!file) return;
    setBusy(true);
    try {
      const fd = new FormData();
      fd.append("file", file);
      fd.append("division", division);
      const { data } = await api.post("/material-receipts/read", fd, { timeout: 180000 });
      setPlan(data);
      setHead({ invoice_no: data.invoice_no || "", invoice_date: data.invoice_date || "", vendor_id: data.vendor?.id || "",
                vendor_name: data.vendor_name || "", note: "" });
      setRows(data.lines.map((l) => ({
        line: l, include: !l.is_charge, qty: l.qty, unit: l.unit || "", batch: l.batch || "",
        item_id: l.match?.id || "", sku: l.new_item.sku || "", name: l.new_item.name || l.description,
      })));
    } catch (e) {
      toast.error(formatApiError(e.response?.data?.detail) || "Couldn't read that invoice");
    } finally {
      setBusy(false);
    }
  };

  const set = (i, patch) => setRows((rs) => rs.map((r, k) => (k === i ? { ...r, ...patch } : r)));
  const ticked = rows.filter((r) => r.include && !r.line.is_charge);

  const save = async () => {
    if (!head.invoice_no.trim()) { toast.error("Type the invoice number"); return; }
    if (!ticked.length) { toast.error("Tick at least one line"); return; }
    setBusy(true);
    try {
      const { data } = await api.post("/material-receipts", {
        draft_id: plan.draft_id, vendor_id: head.vendor_id, vendor_name: head.vendor_name, vendor_gstin: plan.vendor_gstin || "",
        division: plan.division || division, invoice_no: head.invoice_no, invoice_date: head.invoice_date,
        po_id: plan.po?.id || "", po_reference: plan.po_reference || "", markup: plan.markup || null, note: head.note,
        invoice_total: plan.grand_total ?? null, po_complete: plan.po?.status === "Issued" && poComplete,
        lines: rows.map((r) => ({
          description: r.line.description, qty: +r.qty || 0, rate: r.line.rate, unit: r.unit, hsn: r.line.hsn,
          tax_pct: r.line.tax_pct, discount_pct: r.line.discount_pct, is_charge: r.line.is_charge,
          picture_id: r.line.picture_id || "", include: r.include, batch: r.batch,
          item_id: r.item_id, sku: r.item_id ? "" : r.sku, name: r.item_id ? "" : r.name,
          category: r.line.new_item?.category || "", mrp: r.line.new_item?.mrp || 0, mrp_auto: !r.item_id,
        })),
      });
      toast.success(`${data.receipt_no}: invoice ${data.invoice_no} added to stock`);
      onDone?.(data);
    } catch (e) {
      toast.error(formatApiError(e.response?.data?.detail) || "Couldn't save the receipt");
    } finally {
      setBusy(false);
    }
  };

  const footer = plan ? (
    <>
      <button className="btn-ghost" onClick={onClose}>Cancel</button>
      <button className="btn-primary" onClick={save} disabled={busy || !!plan.duplicate} data-testid="mi-save">
        {busy ? <Loader2 size={15} className="animate-spin" /> : <PackageCheck size={15} />} Add {ticked.length} line(s) to stock
      </button>
    </>
  ) : null;

  return (
    <Dialog title="Load a vendor invoice" onClose={onClose} size="xl" footer={footer}>
      {!plan ? (
        <div className="space-y-3" data-testid="mi-choose">
          <p className="text-sm text-[var(--ink-2)]">
            Pick the partner's invoice (PDF, Excel or a photo). You'll see what was read before anything is added to stock.
            Prices are taken before GST: the GST on the invoice is claimed back.
          </p>
          <label className="flex flex-col items-center justify-center gap-2 border-2 border-dashed border-[var(--border)] rounded-xl p-8 cursor-pointer hover:bg-[var(--surface-hover)]">
            {busy ? <Loader2 className="animate-spin" /> : <FileUp />}
            <span className="text-sm font-medium">{busy ? "Reading the invoice…" : "Choose the invoice file"}</span>
            <input type="file" className="sr-only" accept=".pdf,.xlsx,.xls,.csv,image/*" disabled={busy}
                   onChange={(e) => read(e.target.files?.[0])} data-testid="mi-file" />
          </label>
        </div>
      ) : (
        <div className="space-y-4" data-testid="mi-preview">
          {plan.duplicate && (
            <div className="rounded-lg bg-[var(--danger-soft)] text-[var(--danger)] p-3 text-sm flex gap-2" data-testid="mi-duplicate">
              <AlertTriangle size={16} className="shrink-0 mt-0.5" />
              <span>This invoice was already loaded as {plan.duplicate.receipt_no}{plan.duplicate.created_by ? ` by ${plan.duplicate.created_by}` : ""}. It can't be added twice.</span>
            </div>
          )}
          {(plan.notes || []).length > 0 && (
            <ul className="rounded-lg bg-[var(--warn-soft)] text-[var(--warn)] p-3 text-sm list-disc pl-6 space-y-0.5" data-testid="mi-notes">
              {plan.notes.map((n) => <li key={n}>{n}</li>)}
            </ul>
          )}
          <div className="grid grid-cols-1 sm:grid-cols-4 gap-3">
            <label><span className={lbl}>Invoice no</span>
              <input className={input} value={head.invoice_no} onChange={(e) => setHead({ ...head, invoice_no: e.target.value })} data-testid="mi-invoice-no" /></label>
            <label><span className={lbl}>Invoice date</span>
              <input type="date" className={input} value={head.invoice_date} onChange={(e) => setHead({ ...head, invoice_date: e.target.value })} /></label>
            <div className="sm:col-span-2"><span className={lbl}>Vendor</span>
              <SearchSelect options={vendorOptions} value={head.vendor_id} onChange={(id) => setHead({ ...head, vendor_id: id || "" })}
                            placeholder={head.vendor_name ? `Not in Vendors: “${head.vendor_name}”` : "Pick the vendor"} testId="mi-vendor" />
            </div>
          </div>
          <div className="flex flex-wrap gap-x-5 gap-y-1 text-sm text-[var(--ink-2)]">
            {plan.po && <span>Against PO <span className="font-medium">{plan.po.po_no}</span></span>}
            {plan.po && plan.po.status === "Issued" && (
              <label className="flex items-center gap-1" data-testid="mi-po-complete-row">
                <input type="checkbox" checked={poComplete} onChange={(e) => setPoComplete(e.target.checked)} data-testid="mi-po-complete" />
                This invoice brings in the rest of {plan.po.po_no} (mark it received)
              </label>
            )}
            {plan.grand_total != null && <span>Invoice total {inrFull(plan.grand_total)} (before GST {inrFull(plan.subtotal)})</span>}
            <span>Division {plan.division}</span>
          </div>
          <div className="overflow-x-auto -mx-1">
            <table className="w-full text-sm min-w-[760px]">
              <thead className="text-[11px] uppercase tracking-wider text-[var(--ink-3)]">
                <tr>
                  <th className="p-1.5 w-8"></th><th className="text-left p-1.5">On the invoice</th><th className="text-left p-1.5">Batch</th>
                  <th className="text-right p-1.5 w-20">Qty</th><th className="text-left p-1.5 w-24">Unit</th>
                  {plan.lines.some((l) => l.landing_cost != null) && <th className="text-right p-1.5">Cost / unit</th>}
                  <th className="text-left p-1.5 w-72">Goes into</th>
                </tr>
              </thead>
              <tbody>
                {rows.map((r, i) => (
                  <tr key={i} className={`border-t border-[var(--border-light)] align-top ${r.include ? "" : "opacity-50"}`} data-testid={`mi-row-${i}`}>
                    <td className="p-1.5"><input type="checkbox" checked={r.include} disabled={r.line.is_charge}
                      onChange={(e) => set(i, { include: e.target.checked })} aria-label={`Load ${r.line.description}`} /></td>
                    <td className="p-1.5">
                      <div className="font-medium">{r.line.description}</div>
                      <div className="text-xs text-[var(--ink-3)]">{[r.line.hsn && `HSN ${r.line.hsn}`, r.line.tax_pct ? `GST ${r.line.tax_pct}%` : "", r.line.is_charge && "charge, spread over the items"].filter(Boolean).join(" · ")}</div>
                    </td>
                    <td className="p-1.5"><input className={input} value={r.batch} onChange={(e) => set(i, { batch: e.target.value })} aria-label="Batch" /></td>
                    <td className="p-1.5"><input type="number" min="0" step="any" className={`${input} text-right`} value={r.qty}
                      onChange={(e) => set(i, { qty: e.target.value })} aria-label="Quantity" /></td>
                    <td className="p-1.5">
                      {(plan.units || []).length ? (
                        <select className={`${input} ${r.line.unit_known === false ? "border-[var(--warn)]" : ""}`} value={r.unit} onChange={(e) => set(i, { unit: e.target.value })} aria-label="Unit">
                          {!plan.units.includes(r.unit) && <option value={r.unit}>{r.unit || "—"}</option>}
                          {plan.units.map((u) => <option key={u} value={u}>{u}</option>)}
                        </select>
                      ) : <input className={input} value={r.unit} onChange={(e) => set(i, { unit: e.target.value })} aria-label="Unit" />}
                    </td>
                    {r.line.landing_cost != null && <td className="p-1.5 text-right font-mono">{inrFull(r.line.landing_cost)}</td>}
                    <td className="p-1.5 space-y-1.5">
                      <SearchSelect options={stockOptions} value={r.item_id} onChange={(id) => set(i, { item_id: id || "" })}
                                    placeholder="A new stock item" testId={`mi-item-${i}`} />
                      {!r.item_id && (
                        <div className="grid grid-cols-[6rem_1fr] gap-1.5">
                          <input className={input} value={r.sku} onChange={(e) => set(i, { sku: e.target.value })} aria-label="New item code" />
                          <input className={input} value={r.name} onChange={(e) => set(i, { name: e.target.value })} aria-label="New item name" />
                        </div>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <label className="block"><span className={lbl}>Note (optional)</span>
            <input className={input} value={head.note} onChange={(e) => setHead({ ...head, note: e.target.value })} maxLength={300} /></label>
        </div>
      )}
    </Dialog>
  );
}
