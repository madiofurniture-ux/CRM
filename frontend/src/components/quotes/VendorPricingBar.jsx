import { useEffect, useState } from "react";
import api, { formatApiError } from "@/lib/api";
import { inrFull } from "@/lib/format";
import { toast } from "sonner";
import { FileSpreadsheet, Table2, Truck } from "lucide-react";
import VendorEstimateDialog, { inRange } from "@/components/quotes/VendorEstimateDialog";

/** Doors & Windows, for people who can see landing prices: the quotation's markup over the vendor's rates
 *  (1.1 – 2.0 at MADIO), a vendor estimate read into lines, and a vendor quote from Procurement used as the MFG
 *  rates (docs/DW_VENDOR_ESTIMATES.md). Never printed. */
export default function VendorPricingBar({ quoteId, costing, preset, onChanged }) {
  const range = preset.markup_range || [];
  const current = costing?.markup ?? "";
  const [value, setValue] = useState(current === "" || current == null ? "" : String(current));
  const [busy, setBusy] = useState(false);
  const [dialog, setDialog] = useState(false);
  const [vendorQuotes, setVendorQuotes] = useState([]);
  useEffect(() => { setValue(current === "" || current == null ? "" : String(current)); }, [current]);
  const [priceLists, setPriceLists] = useState([]);
  useEffect(() => {
    api.get(`/quotes/${quoteId}/price-lists`, { skipCache: true })
      .then(({ data }) => setPriceLists(Array.isArray(data) ? data : [])).catch(() => setPriceLists([]));
  }, [quoteId, costing]);
  useEffect(() => {
    api.get(`/quotes/${quoteId}/vendor-quotes`, { skipCache: true })
      .then(({ data }) => setVendorQuotes(Array.isArray(data) ? data : [])).catch(() => setVendorQuotes([]));
  }, [quoteId]);

  const rangeText = range.length === 2 ? `${range[0]} – ${range[1]}` : "";
  const bad = !inRange(value, range);
  const save = async (applyTo) => {
    if (bad) { toast.error(`The markup must be between ${rangeText || "0 and 20"}`); return; }
    setBusy(true);
    try {
      const { data } = await api.put(`/quotes/${quoteId}/markup`, { markup: value === "" ? null : Number(value), apply_to: applyTo });
      toast.success(`Markup saved · ${data.lines_repriced} line${data.lines_repriced === 1 ? "" : "s"} re-priced`);
      onChanged?.();
    } catch (e) { toast.error(formatApiError(e.response?.data?.detail) || "Couldn't save the markup"); }
    finally { setBusy(false); }
  };
  const applyVendorQuote = async (vq) => {
    if (!window.confirm(`Use ${vq.vendor}'s rates (${vq.rfq_no}) as the MFG rates? Lines it prices go back to MFG × markup.`)) return;
    setBusy(true);
    try {
      const { data } = await api.post(`/quotes/${quoteId}/vendor-costs/from-rfq`, { rfq_id: vq.rfq_id, response_id: vq.response_id });
      toast.success(`${data.lines_costed} of ${data.lines} lines now priced from ${vq.vendor}'s quote`);
      onChanged?.();
    } catch (e) { toast.error(formatApiError(e.response?.data?.detail) || "Couldn't use that quote"); }
    finally { setBusy(false); }
  };

  // A manufacturer's price list (docs/DW_PRICE_LISTS.md): each opening takes the MFG rate of the row that fits it.
  const applyPriceList = async (pl, replace = false) => {
    if (!replace && !window.confirm(`Price the openings from ${pl.vendor}'s price list of ${pl.price_date}? Lines that already have an MFG rate keep theirs.`)) return;
    setBusy(true);
    try {
      const { data } = await api.post(`/quotes/${quoteId}/vendor-costs/from-price-list`, { price_list_id: pl.id, replace });
      const kept = (data.missed || []).filter((m) => m.reason === "Already has an MFG rate");
      const notFit = (data.missed || []).filter((m) => m.reason !== "Already has an MFG rate");
      toast.success(`${data.lines_costed} of ${data.lines} lines priced from ${pl.vendor}'s price list`);
      if (notFit.length) toast.warning(`${notFit.length} line${notFit.length === 1 ? "" : "s"} not priced: ${notFit.slice(0, 3).map((m) => `${m.description} (${m.reason})`).join("; ")}`);
      onChanged?.();
      if (!replace && kept.length && window.confirm(`${kept.length} line${kept.length === 1 ? " has" : "s have"} an MFG rate already. Replace ${kept.length === 1 ? "it" : "them"} from this price list too?`)) {
        setBusy(false);
        await applyPriceList(pl, true);
      }
    } catch (e) { toast.error(formatApiError(e.response?.data?.detail) || "Couldn't use that price list"); }
    finally { setBusy(false); }
  };

  const estimates = costing?.estimates || [];
  return (
    <div className="bg-[var(--warn-soft)]/40 border border-[var(--warn)]/40 rounded-2xl p-3 text-sm flex flex-wrap items-center gap-x-4 gap-y-2" data-testid="vendor-pricing">
      <span className="text-[10px] uppercase tracking-widest font-semibold text-[var(--ink-3)]">Vendor pricing · only you see this</span>
      <label className="inline-flex items-center gap-1.5 text-[var(--ink-2)]">
        Markup over vendor rate ×
        <input type="number" step="0.05" min={range[0]} max={range[1]} value={value} placeholder={String(preset.markup || "")}
               onChange={(e) => setValue(e.target.value)} disabled={busy}
               className={`w-20 px-2 py-1 rounded border bg-white text-sm text-right font-mono ${bad ? "border-red-500" : "border-[var(--border)]"}`}
               data-testid="quote-markup" aria-label="Markup over the vendor's rate" />
        {rangeText && <span className="text-xs text-[var(--ink-3)]">({rangeText})</span>}
      </label>
      <button type="button" className="btn-ghost text-sm disabled:opacity-60" disabled={busy || bad} onClick={() => save("auto")}
              title="Lines priced from their MFG rate follow it; lines with their own markup or a typed rate keep theirs" data-testid="quote-markup-save">
        Save markup
      </button>
      <button type="button" className="btn-ghost text-sm disabled:opacity-60" disabled={busy || bad} onClick={() => save("all")}
              title="Every line with an MFG rate goes on this markup (their own markups and typed rates are replaced)" data-testid="quote-markup-all">
        Apply to every line
      </button>
      <span className="flex-1" />
      {vendorQuotes.map((vq) => (
        <button key={vq.response_id} type="button" className="btn-ghost text-sm disabled:opacity-60" disabled={busy} onClick={() => applyVendorQuote(vq)}
                title={`${vq.rfq_no} · ${inrFull(vq.amount)} before GST · prices ${vq.lines_priced} line(s)`} data-testid={`quote-use-vendor-quote-${vq.response_id}`}>
          <Truck size={14} /> Use {vq.vendor}'s quote{vq.chosen ? " (chosen)" : ""}
        </button>
      ))}
      {priceLists.map((pl) => (
        <button key={pl.id} type="button" className="btn-ghost text-sm disabled:opacity-60" disabled={busy} onClick={() => applyPriceList(pl)}
                title={`Price list of ${pl.price_date} · ${pl.row_count} rates · fits ${pl.lines_fit} line(s)`} data-testid={`quote-use-price-list-${pl.id}`}>
          <Table2 size={14} /> Price from {pl.vendor}'s price list
        </button>
      ))}
      <button type="button" className="btn-primary text-sm" onClick={() => setDialog(true)} disabled={busy} data-testid="quote-vendor-estimate">
        <FileSpreadsheet size={14} /> Add from vendor estimate
      </button>
      {estimates.length > 0 && (
        <div className="basis-full text-xs text-[var(--ink-3)]" data-testid="quote-vendor-estimates">
          From: {estimates.map((e) => `${e.vendor_name || "vendor"} estimate${e.file_name ? ` (${e.file_name})` : ""}`).join(" · ")}
        </div>
      )}
      {dialog && (
        <VendorEstimateDialog quoteId={quoteId} defaultMarkup={costing?.markup || preset.markup} range={range}
                              onClose={() => setDialog(false)} onDone={() => { setDialog(false); onChanged?.(); }} />
      )}
    </div>
  );
}
