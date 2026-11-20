import { useState } from "react";
import { Upload, Loader2, X, FileSpreadsheet, CheckCircle2, AlertTriangle, Image as ImageIcon } from "lucide-react";
import { toast } from "sonner";
import api, { formatApiError } from "@/lib/api";
import { fmtDate, inrFull } from "@/lib/format";

/**
 * Admin: load the orders in a vendor-order tracking workbook (MADIO D&W's "MDW Tracking" sheet, its Orders tab).
 * Check first (nothing saved), then load. An order whose Order ID was loaded before is left alone; vendors are matched
 * by name or made; each order is saved through the normal create. Payments are not loaded: use Pay vendor.
 * backend/vendor_order_import.py, docs/VENDOR_ORDERS.md.
 */
export default function ImportSheetDialog({ onClose, onDone }) {
  const [file, setFile] = useState(null);
  const [preview, setPreview] = useState(null);
  const [done, setDone] = useState(null);
  const [busy, setBusy] = useState(false);

  const send = async (path) => {
    const form = new FormData();
    form.append("file", file);
    const { data } = await api.post(path, form);
    return data;
  };
  const check = async () => {
    if (!file || busy) return;
    setBusy(true); setDone(null);
    try { setPreview(await send("/manufacturer-orders/import/preview")); }
    catch (e) { setPreview(null); toast.error(formatApiError(e.response?.data?.detail) || "Couldn't read that file"); }
    finally { setBusy(false); }
  };
  const load = async () => {
    const s = preview?.summary;
    if (!s?.new || busy) return;
    if (!window.confirm(`Add ${s.new} vendor order${s.new === 1 ? "" : "s"}${s.new_vendors.length ? ` and ${s.new_vendors.length} new vendor${s.new_vendors.length === 1 ? "" : "s"}` : ""}? Orders already here are not changed.`)) return;
    setBusy(true);
    try {
      const data = await send("/manufacturer-orders/import/apply");
      setDone(data); setPreview(null);
      toast.success(`${data.added.length} vendor orders added`);
      onDone?.();
    } catch (e) { toast.error(formatApiError(e.response?.data?.detail) || "Couldn't load the sheet"); }
    finally { setBusy(false); }
  };

  const s = preview?.summary;
  return (
    <div className="fixed inset-0 bg-black/40 z-50 flex items-center justify-center p-4" onClick={onClose}>
      <div className="bg-white rounded-xl border w-full max-w-5xl max-h-[92vh] overflow-y-auto" onClick={(e) => e.stopPropagation()}
        role="dialog" aria-label="Load the tracking sheet" data-testid="vo-import-dialog">
        <div className="flex items-center justify-between px-5 py-4 border-b sticky top-0 bg-white z-10">
          <h3 className="font-heading font-semibold text-lg">Load the tracking sheet</h3>
          <button onClick={onClose} aria-label="Close" className="p-1.5 rounded-md hover:bg-[var(--surface-hover)]"><X size={16} /></button>
        </div>
        <div className="p-5 space-y-4">
          <p className="text-sm text-[var(--ink-2)]">
            Choose the tracking workbook. Its <strong>Orders</strong> tab is read and you see what would be added; nothing is saved
            until you press Load. Orders loaded before are skipped. Vendor payments aren't loaded: record them with <strong>Pay vendor</strong>,
            which spreads each payment over the oldest orders first, like the sheet.
          </p>
          <div className="flex flex-wrap items-center gap-2">
            <label className="btn-ghost text-sm cursor-pointer inline-flex items-center gap-1.5">
              <FileSpreadsheet size={15} /> {file ? file.name : "Choose the workbook (.xlsx)"}
              <input type="file" className="sr-only" data-testid="vo-import-file"
                accept=".xlsx,application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
                onChange={(e) => { setFile(e.target.files?.[0] || null); setPreview(null); setDone(null); }} />
            </label>
            <button type="button" onClick={check} disabled={!file || busy} className="btn-primary text-sm disabled:opacity-60" data-testid="vo-import-check">
              {busy && !s ? <Loader2 size={14} className="animate-spin" /> : <Upload size={14} />} Check the sheet
            </button>
          </div>

          {done && (
            <div className="rounded-lg border border-emerald-300 bg-emerald-50 px-4 py-3 text-sm space-y-1" data-testid="vo-import-done">
              <div className="font-semibold flex items-center gap-1.5"><CheckCircle2 size={16} className="text-emerald-600" /> {done.added.length} vendor orders added</div>
              {done.already_there > 0 && <div>{done.already_there} were already here and were left alone.</div>}
              {done.vendors_added.length > 0 && <div>New vendors: {done.vendors_added.join(", ")}.</div>}
              {done.pictures_skipped > 0 && <div>{done.pictures_skipped} picture(s) couldn't be read and were left out.</div>}
            </div>
          )}

          {s && (
            <>
              <div className="grid sm:grid-cols-4 gap-3" data-testid="vo-import-summary">
                {[["In the sheet", s.in_sheet], ["Will be added", s.new], ["Already here", s.already_there], ["Value to add (before GST)", inrFull(s.new_value)]].map(([k, v]) => (
                  <div key={k} className="rounded-lg border p-3"><div className="text-xs text-[var(--ink-3)]">{k}</div><div className="text-lg font-semibold">{v}</div></div>
                ))}
              </div>
              {s.new_vendors.length > 0 && <p className="text-sm" data-testid="vo-import-new-vendors">New vendors will be made: {s.new_vendors.join(", ")}.</p>}
              {(preview.notes || []).map((n) => <p key={n} className="text-sm text-amber-800">{n}</p>)}
              <div className="overflow-x-auto rounded-lg border">
                <table className="w-full text-sm" data-testid="vo-import-rows">
                  <thead className="bg-[var(--surface-2,#f7f7f7)] text-xs text-[var(--ink-3)]">
                    <tr>{["Order ID", "Date", "Group", "Site", "Client", "Description", "Actual", "Status", "Quote no", "What happens"].map((h) => (
                      <th key={h} className={`px-3 py-2 ${h === "Actual" ? "text-right" : "text-left"}`}>{h}</th>))}</tr>
                  </thead>
                  <tbody>
                    {preview.rows.map((r) => (
                      <tr key={r.ref} className="border-t align-top">
                        <td className="px-3 py-1.5 whitespace-nowrap font-mono text-xs">{r.ref} {r.has_picture && <ImageIcon size={11} className="inline text-[var(--ink-3)]" aria-label="has a picture" />}</td>
                        <td className="px-3 py-1.5 whitespace-nowrap">{r.date ? fmtDate(r.date) : "—"}</td>
                        <td className="px-3 py-1.5">{r.group}</td><td className="px-3 py-1.5">{r.site}</td><td className="px-3 py-1.5">{r.client || "—"}</td>
                        <td className="px-3 py-1.5">{r.description}</td>
                        <td className="px-3 py-1.5 text-right whitespace-nowrap">{r.actual == null ? "—" : inrFull(r.actual)}</td>
                        <td className="px-3 py-1.5">{r.status}</td><td className="px-3 py-1.5 whitespace-nowrap">{r.quote_no || "—"}{r.quote_linked && <span className="text-emerald-700"> · linked</span>}</td>
                        <td className="px-3 py-1.5">
                          <span className={r.action === "add" ? "text-emerald-700" : "text-[var(--ink-3)]"}>{r.action === "add" ? `Add (${r.billing_pct}% billed)` : "Skip"}</span>
                          {r.flags.length > 0 && <div className="text-amber-800 text-xs flex gap-1"><AlertTriangle size={11} className="shrink-0 mt-0.5" /> {r.flags.join("; ")}</div>}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
              <div className="flex justify-end gap-2">
                <button type="button" className="btn-ghost" onClick={onClose}>Close</button>
                <button type="button" className="btn-primary disabled:opacity-60" disabled={!s.new || busy} onClick={load} data-testid="vo-import-apply">
                  {busy ? <Loader2 size={14} className="animate-spin" /> : null} {s.new ? `Load ${s.new} order${s.new === 1 ? "" : "s"}` : "Nothing new to load"}
                </button>
              </div>
            </>
          )}
        </div>
      </div>
    </div>
  );
}
