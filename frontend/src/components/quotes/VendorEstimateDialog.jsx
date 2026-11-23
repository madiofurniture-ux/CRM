import { useState } from "react";
import api, { formatApiError } from "@/lib/api";
import { inrFull } from "@/lib/format";
import { toast } from "sonner";
import { FileUp, Loader2, X, AlertTriangle } from "lucide-react";

// MADIO quotes on W × H / 90,000 (lifecycle.MM_PER_SFT), whatever divisor the vendor bills on.
const MM_PER_SFT = 90000;
const round2 = (n) => Math.round(n * 100) / 100;

export const inRange = (v, range) => {
  if (v === "" || v == null) return true;
  const n = Number(v);
  if (!(n > 0)) return false;
  return range?.length === 2 ? n >= range[0] && n <= range[1] : n <= 20;
};

/** Doors & Windows: a vendor's estimate (AlDoor's .xlsx) into quotation lines (docs/DW_VENDOR_ESTIMATES.md).
 *  Read the file, tick the options to quote, check sizes and the vendor's rate, choose the markup (overall or per
 *  row), then add them as lines: MFG ₹/sft = the vendor's rate, customer rate = MFG × markup. Nothing is saved until
 *  "Add lines"; the vendor's name and rates never print. */
export default function VendorEstimateDialog({ quoteId, defaultMarkup, range, onClose, onDone }) {
  const [busy, setBusy] = useState(false);
  const [est, setEst] = useState(null);
  const [rows, setRows] = useState([]);
  const [markup, setMarkup] = useState(defaultMarkup ? String(defaultMarkup) : "");
  const [group, setGroup] = useState("");
  const rangeText = range?.length === 2 ? `${range[0]} – ${range[1]}` : "";

  const read = async (file) => {
    if (!file) return;
    setBusy(true);
    try {
      const fd = new FormData();
      fd.append("file", file);
      const { data } = await api.post(`/quotes/${quoteId}/vendor-estimate/read`, fd, { timeout: 120000 });
      setEst(data);
      // Alternatives (pick one): only the first is ticked to start with.
      setRows(data.rows.map((r, i) => ({ ...r, include: !data.alternatives || i === 0, markup: "" })));
    } catch (e) {
      toast.error(formatApiError(e.response?.data?.detail) || "Couldn't read that estimate");
    } finally { setBusy(false); }
  };

  const set = (i, patch) => setRows((p) => p.map((r, j) => (j === i ? { ...r, ...patch } : r)));
  const factorOf = (r) => Number(r.markup) || Number(markup) || 0;
  const figures = (r) => {
    const sft = (Number(r.w) * Number(r.h) / MM_PER_SFT) * (Number(r.qty) || 1);
    const rate = round2(Number(r.rate) * factorOf(r));
    return { sft, rate, amount: round2(sft * rate), cost: round2(sft * Number(r.rate)) };
  };
  const picked = rows.filter((r) => r.include);
  const totals = picked.reduce((t, r) => {
    const f = figures(r);
    return { amount: t.amount + f.amount, cost: t.cost + f.cost, vendor: t.vendor + (Number(r.basic) || 0) };
  }, { amount: 0, cost: 0, vendor: 0 });
  const badMarkup = !inRange(markup, range) || !Number(markup) || rows.some((r) => r.include && !inRange(r.markup, range));
  const alternativesTicked = est?.alternatives && picked.length > 1;

  const apply = async () => {
    if (!picked.length) { toast.error("Tick at least one option"); return; }
    if (badMarkup) { toast.error(`The markup must be between ${rangeText || "0 and 20"}`); return; }
    setBusy(true);
    try {
      const estimate = { ...est, rows: rows.map(({ include, ...r }) => ({ ...r, markup: r.markup === "" ? null : Number(r.markup) })) };
      const { data } = await api.post(`/quotes/${quoteId}/vendor-estimate/apply`, {
        estimate, row_ids: picked.map((r) => r.id), markup: Number(markup), group,
      });
      toast.success(`${data.lines.length} line${data.lines.length === 1 ? "" : "s"} added from the vendor estimate`);
      if (data.warning) toast.warning(data.warning);
      onDone?.(data);
    } catch (e) {
      toast.error(formatApiError(e.response?.data?.detail) || "Couldn't add the lines");
    } finally { setBusy(false); }
  };

  const cell = "px-2 py-1 rounded border border-[var(--border)] bg-white text-sm text-right font-mono";
  return (
    <div className="fixed inset-0 z-[60] bg-black/40 flex items-center justify-center p-4" onClick={busy ? undefined : onClose}>
      <div role="dialog" aria-modal="true" aria-labelledby="vendor-est-title" onClick={(e) => e.stopPropagation()}
           className="w-full max-w-6xl max-h-[92vh] flex flex-col bg-[var(--surface)] rounded-xl border border-[var(--border)]" data-testid="vendor-estimate">
        <div className="flex items-center justify-between px-5 pt-5">
          <h2 id="vendor-est-title" className="font-heading text-lg font-semibold">Quote from a vendor estimate</h2>
          <button type="button" onClick={onClose} disabled={busy} aria-label="Close" className="p-1.5 rounded-md hover:bg-[var(--surface-hover)]"><X size={16} /></button>
        </div>

        {!est ? (
          <>
            <p className="px-5 text-xs text-[var(--ink-3)] mt-1">
              Choose the vendor's estimate (Excel, as AlDoor sends it). Each option becomes a line: the vendor's rate is the
              MFG rate per sq. ft. and the customer rate is MFG × your markup. The vendor's name and rates are never printed.
            </p>
            <label className={`mx-5 my-5 h-40 rounded-xl border-2 border-dashed border-[var(--border)] flex flex-col items-center justify-center gap-2 text-sm text-[var(--ink-2)] cursor-pointer hover:border-[var(--brand)] ${busy ? "opacity-60" : ""}`}>
              {busy ? <Loader2 size={22} className="animate-spin" /> : <FileUp size={22} />}
              {busy ? "Reading the estimate…" : "Choose the estimate (.xlsx)"}
              <input type="file" accept=".xlsx" className="hidden" disabled={busy} data-testid="vendor-estimate-input"
                     onChange={(e) => { read(e.target.files?.[0]); e.target.value = ""; }} />
            </label>
          </>
        ) : (
          <>
            <div className="px-5 mt-2 flex flex-wrap items-end gap-x-6 gap-y-2 text-sm">
              <span><b>{est.vendor_name || "Vendor"}</b> estimate{est.file_name ? ` · ${est.file_name}` : ""}</span>
              <label className="text-xs text-[var(--ink-3)]">Markup ×
                <input type="number" step="0.05" min={range?.[0]} max={range?.[1]} value={markup} onChange={(e) => setMarkup(e.target.value)}
                       className={`ml-1 w-20 ${cell} ${!inRange(markup, range) || !Number(markup) ? "border-red-500" : ""}`} data-testid="vendor-estimate-markup" />
                {rangeText && <span className="ml-1">({rangeText})</span>}
              </label>
              <label className="text-xs text-[var(--ink-3)]">Group (optional)
                <input value={group} onChange={(e) => setGroup(e.target.value)} placeholder="e.g. 1st Floor"
                       className="ml-1 w-36 px-2 py-1 rounded border border-[var(--border)] bg-white text-sm" data-testid="vendor-estimate-group" />
              </label>
            </div>
            {est.alternatives && (
              <div className={`mx-5 mt-2 rounded px-3 py-2 text-xs flex items-center gap-2 ${alternativesTicked ? "bg-[var(--warn-soft)] text-[var(--ink)]" : "bg-[var(--surface-2)] text-[var(--ink-2)]"}`}
                   data-testid="vendor-estimate-alternatives">
                <AlertTriangle size={14} className="shrink-0" />
                The vendor's options are alternatives (pick one).{alternativesTicked ? " You ticked more than one: each goes in its own group and the total adds them all." : ""}
              </div>
            )}
            <div className="overflow-auto mx-5 mt-3 border border-[var(--border)] rounded-lg">
              <table className="w-full text-sm">
                <thead className="bg-[var(--surface-2)] text-[11px] uppercase tracking-wider text-[var(--ink-3)]">
                  <tr>
                    <th className="px-2 py-2"></th>
                    <th className="px-2 py-2 text-left">Option / description</th>
                    <th className="px-2 py-2 text-right">W (mm)</th>
                    <th className="px-2 py-2 text-right">H (mm)</th>
                    <th className="px-2 py-2 text-right">Qty</th>
                    <th className="px-2 py-2 text-right" title="The vendor's rate before GST: the line's MFG rate">Vendor ₹/sft</th>
                    <th className="px-2 py-2 text-right" title="Blank = the markup above">Markup</th>
                    <th className="px-2 py-2 text-right">Sft</th>
                    <th className="px-2 py-2 text-right">Rate ₹/sft</th>
                    <th className="px-2 py-2 text-right">Amount</th>
                  </tr>
                </thead>
                <tbody>
                  {rows.map((r, i) => {
                    const f = figures(r);
                    return (
                      <tr key={r.id} className={`border-t border-[var(--border-light)] ${r.include ? "" : "opacity-60"}`} data-testid={`vendor-estimate-row-${i}`}>
                        <td className="px-2 py-2 align-top"><input type="checkbox" checked={r.include} onChange={(e) => set(i, { include: e.target.checked })}
                                                                   aria-label={`Quote option ${r.option}`} data-testid={`vendor-estimate-pick-${i}`} /></td>
                        <td className="px-2 py-2 min-w-[16rem]">
                          <div className="text-[10px] text-[var(--ink-3)]">Option {r.option}{r.location ? ` · ${r.location}` : ""}</div>
                          <textarea rows={2} value={r.description} onChange={(e) => set(i, { description: e.target.value })}
                                    className="w-full px-2 py-1 rounded border border-[var(--border)] bg-white text-sm" />
                        </td>
                        <td className="px-2 py-2"><input type="number" value={r.w} onChange={(e) => set(i, { w: e.target.value })} className={`w-20 ${cell}`} /></td>
                        <td className="px-2 py-2"><input type="number" value={r.h} onChange={(e) => set(i, { h: e.target.value })} className={`w-20 ${cell}`} /></td>
                        <td className="px-2 py-2"><input type="number" value={r.qty} onChange={(e) => set(i, { qty: e.target.value })} className={`w-14 ${cell}`} /></td>
                        <td className="px-2 py-2 bg-[var(--warn-soft)]/30"><input type="number" value={r.rate} onChange={(e) => set(i, { rate: e.target.value })}
                                                                                 className={`w-24 ${cell}`} data-testid={`vendor-estimate-rate-${i}`} />
                          {r.piece_rate > 0 && (
                            <div className="text-[10px] text-[var(--ink-3)] text-right mt-0.5" title="The vendor prices this one per piece: its rate per sq. ft is that price over the opening's sft"
                                 data-testid={`vendor-estimate-piece-${i}`}>{inrFull(r.piece_rate)} per piece</div>
                          )}</td>
                        <td className="px-2 py-2"><input type="number" step="0.05" value={r.markup} placeholder={markup || ""} onChange={(e) => set(i, { markup: e.target.value })}
                                                         className={`w-16 ${cell} ${inRange(r.markup, range) ? "" : "border-red-500"}`} data-testid={`vendor-estimate-row-markup-${i}`} /></td>
                        <td className="px-2 py-2 text-right font-mono text-[var(--ink-3)]">{f.sft.toFixed(2)}</td>
                        <td className="px-2 py-2 text-right font-mono">{inrFull(f.rate)}</td>
                        <td className="px-2 py-2 text-right font-mono font-semibold" data-testid={`vendor-estimate-amount-${i}`}>{inrFull(f.amount)}</td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
            <div className="px-5 mt-3 text-xs text-[var(--ink-2)] flex flex-wrap gap-x-6 gap-y-1" data-testid="vendor-estimate-summary">
              <span>Customer (before discount, transport, GST): <b className="font-mono">{inrFull(round2(totals.amount))}</b></span>
              <span title="MFG rate × MADIO's sft (W × H / 90,000)">Cost at MFG: <b className="font-mono">{inrFull(round2(totals.cost))}</b></span>
              {totals.amount > 0 && <span>Margin: <b>{Math.round(((totals.amount - totals.cost) / totals.amount) * 100)}%</b></span>}
              {totals.vendor > 0 && <span className="text-[var(--ink-3)]" title="The vendor bills W × H / 92,903 sq. ft.">Vendor's own amount before GST: {inrFull(round2(totals.vendor))}</span>}
            </div>
            {(est.notes || []).length > 0 && (
              <details className="px-5 mt-2 text-xs text-[var(--ink-3)]">
                <summary className="cursor-pointer">Vendor's terms ({est.notes.length}) — for you, not printed</summary>
                <ul className="list-disc pl-5 mt-1 space-y-0.5">{est.notes.map((n, i) => <li key={i}>{n}</li>)}</ul>
              </details>
            )}
            <div className="flex justify-end gap-2 px-5 py-4 mt-auto">
              <button type="button" className="btn-ghost" onClick={() => { setEst(null); setRows([]); }} disabled={busy}>Choose another file</button>
              <button type="button" className="btn-primary disabled:opacity-60" onClick={apply} disabled={busy || !picked.length || badMarkup}
                      data-testid="vendor-estimate-apply">
                {busy ? <Loader2 size={14} className="animate-spin" /> : null} Add {picked.length} line{picked.length === 1 ? "" : "s"}
              </button>
            </div>
          </>
        )}
      </div>
    </div>
  );
}
