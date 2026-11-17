import { useState } from "react";
import { Upload, Loader2, X, FileSpreadsheet, CheckCircle2, AlertTriangle } from "lucide-react";
import { toast } from "sonner";
import api, { formatApiError } from "@/lib/api";
import { fmtDate, inrFull } from "@/lib/format";

/**
 * Admin: add the purchase orders in MADIO's Purchase Order book to the company. Choose the workbook, check what it
 * would add (nothing is saved yet), then import. A PO number already in the CRM is left alone; vendors already in
 * Master Data are reused; stock and everything else in the workbook is ignored. See backend/po_import.py and
 * docs/PO_IMPORT.md.
 */
const STATE = { new: "Will be added", exists: "Already there", duplicate: "Repeated in the book" };

export default function PoImportDialog({ onClose, onDone }) {
  const [file, setFile] = useState(null);
  const [preview, setPreview] = useState(null);
  const [done, setDone] = useState(null);
  const [busy, setBusy] = useState(false);
  const [showAll, setShowAll] = useState(false);

  const send = async (path) => {
    const form = new FormData();
    form.append("file", file);
    const { data } = await api.post(path, form);
    return data;
  };
  const check = async () => {
    if (!file || busy) return;
    setBusy(true);
    setDone(null);
    try { setPreview(await send("/purchase-orders/import/preview")); setShowAll(false); }
    catch (e) { setPreview(null); toast.error(formatApiError(e.response?.data?.detail) || "Couldn't read that file"); }
    finally { setBusy(false); }
  };
  const doImport = async () => {
    const s = preview?.summary;
    if (!s?.new || busy) return;
    if (!window.confirm(`Add ${s.new} purchase order${s.new === 1 ? "" : "s"}${s.new_vendors.length ? ` and ${s.new_vendors.length} new vendor${s.new_vendors.length === 1 ? "" : "s"}` : ""}? Existing purchase orders are not changed.`)) return;
    setBusy(true);
    try {
      const data = await send("/purchase-orders/import/apply");
      setDone(data);
      setPreview(null);
      toast.success(`${data.added} purchase orders added`);
      onDone?.();
    } catch (e) { toast.error(formatApiError(e.response?.data?.detail) || "Couldn't import"); }
    finally { setBusy(false); }
  };

  const s = preview?.summary;
  const rows = preview?.rows || [];
  const shown = showAll ? rows : rows.slice(0, 25);
  return (
    <div className="fixed inset-0 bg-black/40 z-50 flex items-center justify-center p-4" onClick={onClose}>
      <div className="bg-white rounded-xl border w-full max-w-4xl max-h-[92vh] overflow-y-auto" onClick={(e) => e.stopPropagation()}
        role="dialog" aria-label="Import purchase orders" data-testid="po-import-dialog">
        <div className="flex items-center justify-between px-5 py-4 border-b sticky top-0 bg-white z-10">
          <h3 className="font-heading font-semibold text-lg">Import purchase orders from the book</h3>
          <button onClick={onClose} aria-label="Close" className="p-1.5 rounded-md hover:bg-[var(--surface-hover)]"><X size={16} /></button>
        </div>
        <div className="p-5 space-y-4">
          <p className="text-sm text-[var(--ink-2)]">
            Choose MADIO's Purchase Order workbook. You'll see what it would add first; nothing is saved until you press Import.
            A PO number that is already here is left as it is, vendors already in Master Data are reused, and stock is not touched.
          </p>
          <div className="flex flex-wrap items-center gap-2">
            <label className="btn-ghost text-sm cursor-pointer inline-flex items-center gap-1.5">
              <FileSpreadsheet size={15} /> {file ? file.name : "Choose the workbook (.xlsx)"}
              <input type="file" className="sr-only" data-testid="po-import-file"
                accept=".xlsx,application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
                onChange={(e) => { setFile(e.target.files?.[0] || null); setPreview(null); setDone(null); }} />
            </label>
            <button type="button" onClick={check} disabled={!file || busy} className="btn-primary text-sm disabled:opacity-60" data-testid="po-import-check">
              {busy && !s ? <Loader2 size={14} className="animate-spin" /> : <Upload size={14} />} Check the book
            </button>
          </div>

          {done && (
            <div className="rounded-lg border border-emerald-300 bg-emerald-50 px-4 py-3 text-sm space-y-1" data-testid="po-import-done">
              <div className="font-semibold flex items-center gap-1.5"><CheckCircle2 size={16} className="text-emerald-600" /> {done.added} purchase orders added ({inrFull(done.new_value)})</div>
              <div>{done.already_there} were already here and were left alone.</div>
              {done.vendors_added.length > 0 && <div>New vendors: {done.vendors_added.join(", ")}.</div>}
              <div>The next purchase order you make will be numbered <strong>{done.next_number}</strong>.</div>
            </div>
          )}

          {s && (
            <>
              <div className="grid sm:grid-cols-4 gap-3" data-testid="po-import-summary">
                {[["In the book", s.in_book], ["Will be added", s.new], ["Already here", s.already_there], ["Value to add", inrFull(s.new_value)]].map(([k, v]) => (
                  <div key={k} className="rounded-lg border p-3"><div className="text-xs text-[var(--ink-3)]">{k}</div><div className="text-lg font-semibold">{v}</div></div>
                ))}
              </div>
              <ul className="text-sm space-y-1 list-disc ml-5">
                {s.new > 0 && <li>Dated {fmtDate(s.first_date)} to {fmtDate(s.last_date)}: {Object.entries(s.new_status).map(([k, v]) => `${v} ${k.toLowerCase()}`).join(", ")}.</li>}
                {s.new_vendors.length > 0 && <li data-testid="po-import-new-vendors">{s.new_vendors.length} new vendor{s.new_vendors.length === 1 ? "" : "s"} will be made: {s.new_vendors.join(", ")}.</li>}
                {s.similar_vendors.length > 0 && <li>Matched to an existing vendor by similar name: {s.similar_vendors.map((m) => `${m.book} → ${m.crm}`).join("; ")}.</li>}
                {s.no_value > 0 && <li className="text-amber-800">{s.no_value} have no value in the book (kept with ₹0; fill them in later).</li>}
                {s.vendor_not_recorded > 0 && <li className="text-amber-800">{s.vendor_not_recorded} have no vendor in the book (filed under “Vendor not recorded”).</li>}
                <li>After this, the next purchase order you make is numbered <strong>{s.next_number}</strong>.</li>
              </ul>
              <div className="overflow-x-auto rounded-lg border">
                <table className="w-full text-sm" data-testid="po-import-rows">
                  <thead className="bg-[var(--surface-2,#f7f7f7)] text-xs text-[var(--ink-3)]">
                    <tr><th className="text-left px-3 py-2">PO</th><th className="text-left px-3 py-2">Date</th><th className="text-left px-3 py-2">Vendor</th>
                      <th className="text-left px-3 py-2">Status</th><th className="text-right px-3 py-2">Lines</th><th className="text-right px-3 py-2">Value</th><th className="text-left px-3 py-2">What happens</th></tr>
                  </thead>
                  <tbody>
                    {shown.map((r) => (
                      <tr key={r.po_no} className="border-t">
                        <td className="px-3 py-1.5 whitespace-nowrap">{r.po_no}</td><td className="px-3 py-1.5 whitespace-nowrap">{fmtDate(r.date)}</td>
                        <td className="px-3 py-1.5">{r.vendor}</td><td className="px-3 py-1.5">{r.status}</td>
                        <td className="px-3 py-1.5 text-right">{r.lines}</td><td className="px-3 py-1.5 text-right">{inrFull(r.total)}</td>
                        <td className="px-3 py-1.5">
                          <span className={r.state === "new" ? "text-emerald-700" : "text-[var(--ink-3)]"}>{STATE[r.state]}</span>
                          {r.flags.length > 0 && <span className="ml-1.5 text-amber-800 inline-flex items-center gap-0.5"><AlertTriangle size={11} /> {r.flags.join(", ")}</span>}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
              {rows.length > 25 && (
                <button type="button" className="text-sm text-[var(--brand)]" onClick={() => setShowAll((v) => !v)} data-testid="po-import-showall">
                  {showAll ? "Show fewer" : `Show all ${rows.length}`}
                </button>
              )}
              <div className="flex justify-end gap-2">
                <button type="button" className="btn-ghost" onClick={onClose}>Close</button>
                <button type="button" className="btn-primary disabled:opacity-60" disabled={!s.new || busy} onClick={doImport} data-testid="po-import-apply">
                  {busy ? <Loader2 size={14} className="animate-spin" /> : null} {s.new ? `Import ${s.new} purchase order${s.new === 1 ? "" : "s"}` : "Nothing new to import"}
                </button>
              </div>
            </>
          )}
        </div>
      </div>
    </div>
  );
}
