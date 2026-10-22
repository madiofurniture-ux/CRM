import { useEffect, useRef, useState } from "react";
import { AlertTriangle, CheckCircle2, FileText, Loader2, Receipt, Trash2, Upload, X } from "lucide-react";
import { toast } from "sonner";
import api, { formatApiError } from "@/lib/api";
import { fmtDate, inrFull } from "@/lib/format";

const STATUS = {
  same: { label: "Matches", cls: "text-emerald-700 bg-emerald-50" },
  different: { label: "Different", cls: "text-amber-800 bg-amber-50" },
  po_only: { label: "Not on invoice", cls: "text-red-700 bg-red-50" },
  invoice_only: { label: "Not on PO", cls: "text-blue-700 bg-blue-50" },
};
const CHOICE = { different: "Use invoice figures", po_only: "Remove from PO", invoice_only: "Add to PO" };
const DIFF = { qty: "qty", rate: "rate", gst: "GST" };

/**
 * Purchase Orders → Attach invoice: read the vendor's invoice, see it beside the PO line by line, tick the
 * differences the PO should take, attach. The invoice and its file stay on the PO. docs/PO_INVOICES.md
 */
export default function PoInvoiceDialog({ po, onClose, onDone }) {
  const fileRef = useRef(null);
  const [inv, setInv] = useState(null);           // the reading, before it is attached
  const [use, setUse] = useState({});             // row index -> take the invoice's figures
  const [attached, setAttached] = useState([]);
  const [busy, setBusy] = useState(false);

  const loadAttached = () => api.get(`/purchase-orders/${po.id}/invoices`, { skipCache: true })
    .then(({ data }) => setAttached(data || [])).catch(() => setAttached([]));
  useEffect(() => { loadAttached(); }, [po.id]); // eslint-disable-line react-hooks/exhaustive-deps

  const read = async (file) => {
    if (!file) return;
    setBusy(true);
    setInv(null);
    setUse({});
    try {
      const fd = new FormData();
      fd.append("file", file);
      const { data } = await api.post(`/purchase-orders/${po.id}/invoice`, fd, { timeout: 180000 });
      setInv(data);
    } catch (e) {
      toast.error(formatApiError(e.response?.data?.detail) || "Couldn't read that invoice");
    } finally { setBusy(false); }
  };

  const attach = async () => {
    setBusy(true);
    try {
      const rows = Object.keys(use).filter((k) => use[k]).map(Number);
      const { data } = await api.post(`/purchase-orders/${po.id}/invoice/${inv.id}/attach`, { use_invoice: rows });
      const a = data.invoice.applied;
      toast.success(a.changed || a.added || a.removed
        ? `Invoice attached: ${a.changed} changed, ${a.added} added, ${a.removed} removed`
        : "Invoice attached; the PO is unchanged");
      onDone?.(data.po);
    } catch (e) {
      toast.error(formatApiError(e.response?.data?.detail) || "Couldn't attach the invoice");
    } finally { setBusy(false); }
  };

  const openFile = async (docId) => {
    try {
      const { data } = await api.get(`/documents/${docId}/file`, { responseType: "blob", skipCache: true });
      window.open(URL.createObjectURL(data), "_blank", "noopener");
    } catch { toast.error("Couldn't open the file"); }
  };

  const detach = async (x) => {
    if (!window.confirm(`Take invoice ${x.invoice_no || ""} off this PO? Changes it made to the PO's lines stay.`)) return;
    try {
      await api.delete(`/purchase-orders/${po.id}/invoices/${x.id}`);
      loadAttached();
    } catch (e) { toast.error(formatApiError(e.response?.data?.detail) || "Couldn't remove it"); }
  };

  const diffs = inv ? inv.rows.filter((r) => r.status !== "same").length : 0;
  const totalGap = inv ? Math.round((inv.grand_total - (inv.po_totals?.grand_total || 0)) * 100) / 100 : 0;
  return (
    <div className="fixed inset-0 bg-black/40 z-[60] flex items-center justify-center p-4" onClick={onClose}>
      <div className="bg-white rounded-2xl w-full max-w-4xl max-h-[92vh] overflow-y-auto shadow-xl" onClick={(e) => e.stopPropagation()}
        data-testid="po-invoice-dialog">
        <div className="px-5 py-4 border-b flex items-center justify-between sticky top-0 bg-white z-10">
          <div>
            <h3 className="font-heading font-semibold flex items-center gap-2"><Receipt size={17} /> Vendor invoice for {po.po_no}</h3>
            <p className="text-xs text-[var(--ink-3)]">{po.vendor_name} · PO total {inrFull(po.grand_total)}</p>
          </div>
          <button onClick={onClose} className="p-1.5 rounded-md hover:bg-[var(--surface-hover)]" aria-label="Close"><X size={16} /></button>
        </div>

        <div className="p-5 space-y-4">
          {attached.length > 0 && (
            <div className="rounded-lg border border-[var(--border)] divide-y" data-testid="po-invoices-attached">
              {attached.map((x) => (
                <div key={x.id} className="px-3 py-2 flex flex-wrap items-center gap-3 text-sm">
                  <CheckCircle2 size={15} className="text-emerald-600" />
                  <b>{x.invoice_no || "Invoice"}</b>
                  <span className="text-[var(--ink-3)]">{fmtDate(x.date)}</span>
                  <span className="font-mono">{inrFull(x.grand_total)}</span>
                  <span className="text-xs text-[var(--ink-3)]">attached by {x.attached_by} · {fmtDate(x.attached_at)}</span>
                  <div className="flex-1" />
                  {x.document_id && <button type="button" className="btn-ghost text-xs" onClick={() => openFile(x.document_id)}><FileText size={13} /> Open</button>}
                  <button type="button" className="btn-ghost text-xs text-red-600" onClick={() => detach(x)} aria-label="Remove invoice"><Trash2 size={13} /></button>
                </div>
              ))}
            </div>
          )}

          <div className="flex flex-wrap items-center gap-3">
            <button type="button" className="btn-primary text-sm disabled:opacity-60" disabled={busy} onClick={() => fileRef.current?.click()}
              data-testid="po-invoice-pick">
              {busy && !inv ? <Loader2 size={15} className="animate-spin" /> : <Upload size={15} />}
              {busy && !inv ? "Reading the invoice…" : inv ? "Read a different file" : "Choose the invoice (PDF, Excel or photo)"}
            </button>
            <input ref={fileRef} type="file" hidden accept=".pdf,.xlsx,.xls,.csv,image/*" data-testid="po-invoice-input"
              onChange={(e) => { read(e.target.files?.[0]); e.target.value = ""; }} />
            {!inv && <span className="text-xs text-[var(--ink-3)]">Nothing on the PO changes until you press Attach.</span>}
          </div>

          {inv && (
            <>
              <div className="grid grid-cols-2 md:grid-cols-4 gap-2 text-sm">
                <Box label="Invoice" value={inv.invoice_no || "no number"} sub={fmtDate(inv.date)} />
                <Box label="Invoice total" value={inrFull(inv.grand_total)} sub={`before GST ${inrFull(inv.subtotal)}`} />
                <Box label="PO total" value={inrFull(inv.po_totals?.grand_total)} sub={`before GST ${inrFull(inv.po_totals?.subtotal)}`} />
                <Box label="Difference" value={Math.abs(totalGap) < 1 ? "None" : inrFull(totalGap)}
                  tone={Math.abs(totalGap) < 1 ? "ok" : "warn"} sub={diffs ? `${diffs} line(s) differ` : "every line matches"} />
              </div>

              {inv.warnings?.length > 0 && (
                <div className="rounded-lg border border-amber-300 bg-amber-50 px-3 py-2 text-sm text-amber-900 space-y-1" data-testid="po-invoice-warnings">
                  {inv.warnings.map((w) => <div key={w} className="flex gap-2"><AlertTriangle size={14} className="mt-0.5 shrink-0" />{w}</div>)}
                </div>
              )}

              <div className="overflow-x-auto">
                <table className="w-full text-sm" data-testid="po-invoice-rows">
                  <thead className="text-[11px] uppercase text-[var(--ink-3)] text-left">
                    <tr><th className="py-1 pr-2">Item</th><th className="pr-2">On the PO</th><th className="pr-2">On the invoice</th><th className="pr-2">Check</th><th>Change the PO?</th></tr>
                  </thead>
                  <tbody>
                    {inv.rows.map((r, i) => (
                      <tr key={i} className="border-t border-[var(--border-light)] align-top">
                        <td className="py-2 pr-2 max-w-[220px]">{r.description}</td>
                        <td className="pr-2 font-mono text-xs whitespace-nowrap">{r.po ? <Fig line={r.po} diffs={r.differences} /> : "—"}</td>
                        <td className="pr-2 font-mono text-xs whitespace-nowrap">{r.invoice ? <Fig line={r.invoice} diffs={r.differences} /> : "—"}</td>
                        <td className="pr-2">
                          <span className={`text-xs px-2 py-0.5 rounded-full ${STATUS[r.status].cls}`}>{STATUS[r.status].label}</span>
                          {r.differences.length > 0 && <div className="text-[11px] text-[var(--ink-3)] mt-0.5">{r.differences.map((d) => DIFF[d]).join(", ")}</div>}
                        </td>
                        <td>
                          {CHOICE[r.status] ? (
                            <label className="inline-flex items-center gap-1.5 text-xs cursor-pointer">
                              <input type="checkbox" checked={!!use[i]} onChange={(e) => setUse({ ...use, [i]: e.target.checked })}
                                data-testid={`po-invoice-use-${i}`} /> {CHOICE[r.status]}
                            </label>
                          ) : <span className="text-xs text-[var(--ink-3)]">—</span>}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
              <p className="text-xs text-[var(--ink-3)]">
                Ticked rows change the PO (its totals and approval follow, as for any edit). Unticked rows leave the PO as ordered.
                HSN codes missing on the PO are filled from the invoice either way.
              </p>
            </>
          )}
        </div>

        <div className="px-5 py-4 border-t flex items-center gap-2 sticky bottom-0 bg-white">
          <div className="flex-1" />
          <button className="btn-ghost" onClick={onClose}>Close</button>
          {inv && (
            <button className="btn-primary disabled:opacity-60" onClick={attach} disabled={busy} data-testid="po-invoice-attach">
              {busy ? "Attaching…" : "Attach invoice to PO"}
            </button>
          )}
        </div>
      </div>
    </div>
  );
}

function Box({ label, value, sub, tone }) {
  const cls = tone === "warn" ? "border-amber-300 bg-amber-50" : tone === "ok" ? "border-emerald-300 bg-emerald-50" : "border-[var(--border)]";
  return (
    <div className={`rounded-lg border p-2 ${cls}`}>
      <div className="text-[11px] text-[var(--ink-3)]">{label}</div>
      <div className="font-semibold">{value}</div>
      {sub && <div className="text-[11px] text-[var(--ink-3)]">{sub}</div>}
    </div>
  );
}

function Fig({ line, diffs }) {
  const hi = (k) => (diffs.includes(k) ? "bg-amber-100 rounded px-0.5" : "");
  return (
    <span>
      <span className={hi("qty")}>{line.qty}</span> × <span className={hi("rate")}>{inrFull(line.rate)}</span>
      {line.discount_pct ? ` −${line.discount_pct}%` : ""} · <span className={hi("gst")}>{line.tax_pct}%</span>
    </span>
  );
}
