import { Fragment, useEffect, useMemo, useState } from "react";
import { Link } from "react-router-dom";
import { toast } from "sonner";
import { AlertTriangle, Download, FileUp, Loader2, Table2, X } from "lucide-react";
import Topbar from "@/components/Topbar";
import EmptyState from "@/components/EmptyState";
import { useAuth } from "@/context/AuthContext";
import api, { formatApiError } from "@/lib/api";
import { downloadFile } from "@/lib/pdf";
import { fmtDate, inrFull } from "@/lib/format";

export const UNIT_LABEL = { sft: "Per Sq.Ft", sqm: "Per Sq.M", piece: "Per Piece" };
const STATUS_TONE = { Current: "tone-won", Replaced: "tone-hold", Removed: "tone-lost" };
const spec = (r) => [r.category, r.typology, r.series, r.section, r.glass, r.color_type, r.color_name].filter(Boolean).join(" · ");

/** Doors & Windows manufacturer price lists (docs/DW_PRICE_LISTS.md): download the blank template for a
 *  manufacturer, load the filled sheet in one step (read → check → load), and see each vendor's current rates.
 *  Landing-price data: people who can see landing prices, with the Vendor Orders grant. */
export default function DwPriceLists() {
  const { canDo, canSeeCost } = useAuth();
  const canLoad = canSeeCost && canDo("vendor-orders", "create");
  const canRemove = canSeeCost && canDo("vendor-orders", "edit");     // the server's remove needs edit
  const [lists, setLists] = useState([]);
  const [loading, setLoading] = useState(true);
  const [showOld, setShowOld] = useState(false);
  const [open, setOpen] = useState(null);
  const [dialog, setDialog] = useState(false);

  const load = () => {
    setLoading(true);
    return api.get("/dw-price-lists", { skipCache: true }).then(({ data }) => setLists(Array.isArray(data) ? data : []))
      .catch(() => setLists([])).finally(() => setLoading(false));
  };
  useEffect(() => { load(); }, []);

  const shown = useMemo(() => lists.filter((l) => showOld || l.status === "Current"), [lists, showOld]);
  const template = async () => {
    try { await downloadFile("/dw-price-lists/template.xlsx", "Doors-Windows-Price-List-Template.xlsx"); }
    catch (e) { toast.error("Couldn't download the template"); }
  };
  const view = async (l) => {
    if (open?.id === l.id) { setOpen(null); return; }
    try { const { data } = await api.get(`/dw-price-lists/${l.id}`, { skipCache: true }); setOpen(data); }
    catch (e) { toast.error(formatApiError(e.response?.data?.detail) || "Couldn't open the price list"); }
  };
  const remove = async (l) => {
    if (!window.confirm(`Take ${l.vendor}'s price list of ${fmtDate(l.price_date)} out of use? Quotations already priced from it keep their rates.`)) return;
    try {
      const { data } = await api.post(`/dw-price-lists/${l.id}/remove`);
      toast.success(data.restored ? "Removed · the previous list is in use again" : "Removed");
      setOpen(null);
      load();
    } catch (e) { toast.error(formatApiError(e.response?.data?.detail) || "Couldn't remove it"); }
  };

  return (
    <>
      <Topbar title="Manufacturer price lists" subtitle="Doors & Windows · rates before GST" />
      <div className="p-3 sm:p-6 space-y-4" data-testid="dw-price-lists-page">
        <p className="text-sm text-[var(--ink-2)] max-w-3xl">
          Send each manufacturer the template. When they send it back filled, load it here: every row is checked first,
          and the rates become their current price list. In a{" "}
          <Link to="/quotes" className="text-[var(--color-primary)] hover:underline">D&amp;W quotation</Link>, the Vendor pricing bar then
          fills each opening's MFG rate from it. Only people who can see landing prices see this page.
        </p>
        <div className="flex flex-wrap items-center gap-2">
          <button type="button" className="btn-ghost text-sm" onClick={template} data-testid="dw-price-template">
            <Download size={14} /> Download blank template
          </button>
          {canLoad && (
            <button type="button" className="btn-primary text-sm" onClick={() => setDialog(true)} data-testid="dw-price-load">
              <FileUp size={14} /> Load a filled price list
            </button>
          )}
          <label className="ml-auto inline-flex items-center gap-2 text-sm text-[var(--ink-2)]">
            <input type="checkbox" checked={showOld} onChange={(e) => setShowOld(e.target.checked)} data-testid="dw-price-show-old" />
            Show replaced and removed lists
          </label>
        </div>

        {!loading && shown.length === 0 ? (
          <EmptyState icon={Table2} title={lists.length ? "No current price lists" : "No price lists yet"}
            hint="Download the blank template, send it to the manufacturer, and load the sheet they send back." />
        ) : (
          <div className="bg-[var(--surface)] border border-[var(--border)] rounded-2xl overflow-hidden">
            <div className="overflow-x-auto">
              <table className="w-full text-sm" data-testid="dw-price-table">
                <thead className="bg-[var(--surface-2)]">
                  <tr className="text-[11px] uppercase tracking-wider text-[var(--ink-3)]">
                    <th className="text-left font-semibold px-3 py-2.5">Manufacturer</th>
                    <th className="text-left font-semibold px-3 py-2.5">Price date</th>
                    <th className="text-left font-semibold px-3 py-2.5">Valid until</th>
                    <th className="text-right font-semibold px-3 py-2.5">Rates</th>
                    <th className="text-left font-semibold px-3 py-2.5">Status</th>
                    <th className="text-left font-semibold px-3 py-2.5">Loaded</th>
                    <th className="px-3 py-2.5" />
                  </tr>
                </thead>
                <tbody>
                  {shown.map((l) => (
                    <Fragment key={l.id}>
                      <tr className="border-t border-[var(--border-light)] hover:bg-[var(--surface-2)]/50 cursor-pointer" onClick={() => view(l)} data-testid={`dw-price-row-${l.id}`}>
                        <td className="px-3 py-2 font-medium">{l.vendor}<div className="text-[11px] text-[var(--ink-3)]">{l.file_name}</div></td>
                        <td className="px-3 py-2 whitespace-nowrap">{fmtDate(l.price_date)}</td>
                        <td className="px-3 py-2 whitespace-nowrap">{l.valid_until ? fmtDate(l.valid_until) : "Until replaced"}</td>
                        <td className="px-3 py-2 text-right font-mono">{l.row_count}</td>
                        <td className="px-3 py-2"><span className={`px-2 py-0.5 rounded-full text-xs ${STATUS_TONE[l.status] || ""}`}>{l.status}</span></td>
                        <td className="px-3 py-2 text-xs text-[var(--ink-3)] whitespace-nowrap">{fmtDate(l.created_at)} · {l.created_by}</td>
                        <td className="px-3 py-2 text-right">
                          {canRemove && l.status !== "Removed" && (
                            <button type="button" className="text-xs text-[var(--danger)] hover:underline" onClick={(e) => { e.stopPropagation(); remove(l); }}
                                    data-testid={`dw-price-remove-${l.id}`}>Remove</button>
                          )}
                        </td>
                      </tr>
                      {open?.id === l.id && (
                        <tr><td colSpan={7} className="bg-[var(--surface-2)]/40 px-3 py-3"><RatesTable rows={open.rows || []} /></td></tr>
                      )}
                    </Fragment>
                  ))}
                </tbody>
              </table>
            </div>
          </div>
        )}
      </div>
      {dialog && <LoadDialog onClose={() => setDialog(false)} onDone={() => { setDialog(false); load(); }} />}
    </>
  );
}

function RatesTable({ rows, check = false }) {
  return (
    <div className="overflow-auto max-h-[50vh] border border-[var(--border)] rounded-lg bg-white">
      <table className="w-full text-sm">
        <thead className="bg-[var(--surface-2)] text-[11px] uppercase tracking-wider text-[var(--ink-3)] sticky top-0">
          <tr>
            {check && <th className="px-2 py-2 text-left">Row</th>}
            <th className="px-2 py-2 text-left">Product</th>
            <th className="px-2 py-2 text-left">Specification</th>
            <th className="px-2 py-2 text-left">Unit</th>
            <th className="px-2 py-2 text-right">Rate (excl. GST)</th>
            <th className="px-2 py-2 text-right">Min. sft</th>
            {check && <th className="px-2 py-2 text-left">Check</th>}
          </tr>
        </thead>
        <tbody>
          {rows.map((r) => (
            <tr key={r.id} className={`border-t border-[var(--border-light)] ${r.errors?.length ? "bg-red-50" : ""}`}>
              {check && <td className="px-2 py-1.5 font-mono text-xs">{r.row}</td>}
              <td className="px-2 py-1.5">{r.description}{r.item_code ? <span className="text-[11px] text-[var(--ink-3)]"> · {r.item_code}</span> : null}</td>
              <td className="px-2 py-1.5 text-xs">{spec(r) || <span className="text-[var(--ink-3)]">Any</span>}</td>
              <td className="px-2 py-1.5 text-xs whitespace-nowrap">{UNIT_LABEL[r.unit] || "—"}</td>
              <td className="px-2 py-1.5 text-right font-mono">{r.rate != null ? inrFull(r.rate) : "—"}</td>
              <td className="px-2 py-1.5 text-right font-mono">{r.min_sft || ""}</td>
              {check && (
                <td className="px-2 py-1.5 text-xs">
                  {(r.errors || []).map((e) => <div key={e} className="text-[var(--danger)]">✕ {e}</div>)}
                  {(r.warnings || []).map((w) => <div key={w} className="text-[var(--ink-2)]">! {w}</div>)}
                  {!r.errors?.length && !r.warnings?.length && <span className="text-[var(--success,#2e7d32)]">✓</span>}
                </td>
              )}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

/** Read the filled sheet (nothing saved), show every row with what's wrong, pick the vendor, then load. */
function LoadDialog({ onClose, onDone }) {
  const [busy, setBusy] = useState(false);
  const [sheet, setSheet] = useState(null);
  const [vendors, setVendors] = useState([]);
  const [vendorId, setVendorId] = useState("");

  useEffect(() => {
    api.get("/vendors").then(({ data }) => setVendors((data || []).filter((v) => v.active !== false))).catch(() => setVendors([]));
  }, []);

  const read = async (file) => {
    if (!file) return;
    setBusy(true);
    try {
      const fd = new FormData();
      fd.append("file", file);
      const { data } = await api.post("/dw-price-lists/read", fd, { timeout: 120000 });
      setSheet(data);
      setVendorId(data.vendor_match?.id || "");
    } catch (e) {
      toast.error(formatApiError(e.response?.data?.detail) || "Couldn't read that file");
    } finally { setBusy(false); }
  };
  const save = async () => {
    if (!vendorId) { toast.error("Pick the vendor this price list is from"); return; }
    setBusy(true);
    try {
      const { data } = await api.post("/dw-price-lists", { vendor_id: vendorId, price_list: sheet });
      toast.success(`${data.row_count} rates loaded for ${data.vendor}`);
      onDone?.(data);
    } catch (e) {
      toast.error(formatApiError(e.response?.data?.detail) || "Couldn't load the price list");
    } finally { setBusy(false); }
  };

  const s = sheet?.summary;
  const v = sheet?.vendor || {};
  return (
    <div className="fixed inset-0 z-[60] bg-black/40 flex items-center justify-center p-4" onClick={busy ? undefined : onClose}>
      <div role="dialog" aria-modal="true" aria-labelledby="dw-price-load-title" onClick={(e) => e.stopPropagation()}
           className="w-full max-w-6xl max-h-[92vh] flex flex-col bg-[var(--surface)] rounded-xl border border-[var(--border)]" data-testid="dw-price-dialog">
        <div className="flex items-center justify-between px-5 pt-5">
          <h2 id="dw-price-load-title" className="font-heading text-lg font-semibold">Load a manufacturer's price list</h2>
          <button type="button" onClick={onClose} disabled={busy} aria-label="Close" className="p-1.5 rounded-md hover:bg-[var(--surface-hover)]"><X size={16} /></button>
        </div>
        {!sheet ? (
          <label className={`mx-5 my-5 h-40 rounded-xl border-2 border-dashed border-[var(--border)] flex flex-col items-center justify-center gap-2 text-sm text-[var(--ink-2)] cursor-pointer hover:border-[var(--brand)] ${busy ? "opacity-60" : ""}`}>
            {busy ? <Loader2 size={22} className="animate-spin" /> : <FileUp size={22} />}
            {busy ? "Checking the price list…" : "Choose the filled template (.xlsx)"}
            <input type="file" accept=".xlsx" className="hidden" disabled={busy} data-testid="dw-price-input"
                   onChange={(e) => { read(e.target.files?.[0]); e.target.value = ""; }} />
          </label>
        ) : (
          <>
            <div className="px-5 mt-2 grid sm:grid-cols-2 gap-x-6 gap-y-1 text-sm">
              <div><b>{v.vendor_name || "Manufacturer not named"}</b>{v.gstin ? ` · GSTIN ${v.gstin}` : ""}</div>
              <div className="text-[var(--ink-2)]">Price date {v.price_date ? fmtDate(v.price_date) : "not given (today)"}{v.valid_until ? ` · valid until ${fmtDate(v.valid_until)}` : ""}{v.gst_pct != null ? ` · GST ${v.gst_pct}% extra` : ""}</div>
              {(v.transport || v.payment_terms || v.installation) && (
                <div className="sm:col-span-2 text-xs text-[var(--ink-3)]">{[v.transport && `Transport: ${v.transport}`, v.installation && `Installation: ${v.installation}`, v.payment_terms && `Payment: ${v.payment_terms}`].filter(Boolean).join(" · ")}</div>
              )}
            </div>
            <div className="px-5 mt-3 flex flex-wrap items-center gap-3 text-sm">
              <label className="inline-flex items-center gap-2">Vendor
                <select value={vendorId} onChange={(e) => setVendorId(e.target.value)} className="px-2 py-1.5 rounded border border-[var(--border)] bg-white text-sm min-w-[14rem]" data-testid="dw-price-vendor">
                  <option value="">Pick the vendor…</option>
                  {vendors.map((x) => <option key={x.id} value={x.id}>{x.name || x.code}{x.division ? ` (${x.division})` : ""}</option>)}
                </select>
              </label>
              {sheet.vendor_match ? <span className="text-xs text-[var(--ink-3)]">Matched by {sheet.vendor_match.matched_by}</span>
                : <span className="text-xs text-[var(--ink-2)]">No vendor matched the sheet's name or GSTIN: pick one, or add the vendor first (Vendors).</span>}
              <span className="ml-auto text-xs" data-testid="dw-price-summary">
                {s.ok} of {s.rows} rows can be loaded{s.errors ? ` · ${s.errors} with errors (left out)` : ""}{s.warnings ? ` · ${s.warnings} with warnings` : ""}
              </span>
            </div>
            {!sheet.template && (
              <div className="mx-5 mt-2 rounded px-3 py-2 text-xs flex items-center gap-2 bg-[var(--warn-soft)]">
                <AlertTriangle size={14} className="shrink-0" /> This isn't the MADIO template. The columns were matched by their headings: check the rows below.
              </div>
            )}
            <div className="mx-5 mt-3 overflow-hidden flex-1 min-h-0"><RatesTable rows={sheet.rows} check /></div>
            <div className="flex items-center justify-end gap-2 px-5 py-4">
              <button type="button" className="btn-ghost text-sm" onClick={() => setSheet(null)} disabled={busy}>Choose another file</button>
              <button type="button" className="btn-primary text-sm disabled:opacity-60" onClick={save} disabled={busy || !s.ok || !vendorId} data-testid="dw-price-save">
                {busy ? <Loader2 size={14} className="animate-spin" /> : null} Load {s.ok} rate{s.ok === 1 ? "" : "s"}
              </button>
            </div>
          </>
        )}
      </div>
    </div>
  );
}
