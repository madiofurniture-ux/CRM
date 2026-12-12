import { useEffect, useState } from "react";
import { Printer, X } from "lucide-react";
import { CompanyLogo } from "@/components/BrandLogo";
import { usePrivacyMode } from "@/context/PrivacyModeContext";
import api, { formatApiError } from "@/lib/api";
import { fmtDate, todayIST } from "@/lib/format";
import { inrExact } from "@/components/finance/ReceivablesAgeing";
import { fyStart } from "@/components/finance/CustomerStatement";

const input = "px-2 py-1.5 rounded-lg border border-[var(--color-border)] bg-[var(--color-surface)] text-sm";
const SIDE = { owed: "owed to the vendor", advance: "paid in advance to the vendor", settled: "settled" };

/** One vendor's account for a period, as Tally prints a creditor's ledger (GET /finance/vendor-statement): opening
 *  balance, each billed purchase and each payment with a running balance, closing balance. Opens over the page and
 *  prints as a statement to agree balances with the vendor. */
export default function VendorStatement({ vendorId, onClose }) {
  const today = todayIST();
  const { isOtherHidden } = usePrivacyMode();
  const [start, setStart] = useState(fyStart(today));
  const [end, setEnd] = useState(today);
  const [data, setData] = useState(null);
  const [office, setOffice] = useState({});
  const [error, setError] = useState("");

  useEffect(() => {
    document.body.classList.add("printing");
    api.get("/settings/office").then((r) => setOffice(r.data || {})).catch(() => {});
    return () => document.body.classList.remove("printing");
  }, []);
  useEffect(() => {
    let current = true;
    setError("");
    setData(null);
    api.get(`/finance/vendor-statement?vendor_id=${encodeURIComponent(vendorId)}&start=${start}&end=${end}`
      + `&mask_other=${isOtherHidden}`, { skipCache: true })
      .then((r) => { if (current) setData(r.data); })
      .catch((e) => { if (current) setError(formatApiError(e.response?.data?.detail) || "Could not load the statement"); });
    return () => { current = false; };
  }, [vendorId, start, end, isOtherHidden]);

  const n = inrExact;
  const abs = (v) => String(v || "0").replace(/^-/, "");
  const v = data?.vendor || {};
  const th = "py-1.5 px-1 text-[10px] uppercase tracking-wider text-[var(--ink-3)] font-semibold";
  return (
    <div className="fixed inset-0 bg-white z-[60] overflow-auto print-view" data-testid="vendor-statement">
      <div className="no-print sticky top-0 bg-white border-b border-[var(--color-border)] px-4 py-2 flex flex-wrap items-end gap-3 z-10">
        <label className="text-sm">From
          <input type="date" className={`${input} block mt-1`} value={start} max={end}
                 onChange={(e) => setStart(e.target.value)} data-testid="vstatement-start" />
        </label>
        <label className="text-sm">To
          <input type="date" className={`${input} block mt-1`} value={end} min={start}
                 onChange={(e) => setEnd(e.target.value)} data-testid="vstatement-end" />
        </label>
        <div className="ml-auto flex gap-2">
          <button type="button" onClick={onClose} className="btn-ghost" data-testid="vstatement-close"><X size={14} /> Close</button>
          <button type="button" onClick={() => window.print()} className="btn-primary" disabled={!data}
                  data-testid="vstatement-print"><Printer size={14} /> Print / Save PDF</button>
        </div>
      </div>
      <div className="max-w-4xl mx-auto p-8 print:p-0" id="print-area">
        {error && <div role="alert" className="text-sm text-[var(--color-danger)] mb-4">{error}</div>}
        <div className="flex justify-between items-start mb-6">
          <div>
            <div className="mb-3"><CompanyLogo className="h-12" /></div>
            <div className="font-heading font-bold text-xl text-[var(--ink)]">{office.legal_name || office.name}</div>
            <div className="text-sm text-[var(--ink-2)]">{[office.address, office.pincode].filter(Boolean).join(" - ")}</div>
            {office.gstin && <div className="text-xs font-mono text-[var(--ink-3)] mt-1">GSTIN: {office.gstin}</div>}
          </div>
          <div className="text-right">
            <div className="text-[10px] uppercase tracking-widest text-[var(--ink-3)] font-semibold">Vendor statement</div>
            <div className="text-sm text-[var(--ink-2)] mt-1">{fmtDate(start)} to {fmtDate(end)}</div>
          </div>
        </div>
        {data && (
          <>
            <div className="mb-4 text-sm">
              <div className="text-[10px] uppercase tracking-widest text-[var(--ink-3)] font-semibold">Vendor</div>
              <div className="font-semibold" data-testid="vstatement-vendor">{v.name}{v.code && v.code !== v.name ? ` (${v.code})` : ""}</div>
              {v.gstin && <div className="text-xs font-mono text-[var(--ink-3)]">GSTIN: {v.gstin}</div>}
            </div>
            <table className="w-full text-xs border-t border-b border-[var(--border)]" data-testid="vstatement-table">
              <thead>
                <tr className="border-b border-[var(--border-light)]">
                  <th className={`${th} text-left`}>Date</th>
                  <th className={`${th} text-left`}>Particulars</th>
                  <th className={`${th} text-left`}>Ref</th>
                  <th className={`${th} text-right`}>Bill</th>
                  <th className={`${th} text-right`}>Paid</th>
                  <th className={`${th} text-right`}>Balance</th>
                </tr>
              </thead>
              <tbody>
                <tr className="border-b border-[var(--border-light)]">
                  <td className="py-1.5 px-1">{fmtDate(start)}</td>
                  <td className="py-1.5 px-1 font-medium" colSpan={4}>Opening balance</td>
                  <td className="py-1.5 px-1 text-right font-mono" data-testid="vstatement-opening">{n(data.opening)}</td>
                </tr>
                {data.lines.map((l, i) => (
                  <tr key={`${l.kind}-${l.ref_id}-${i}`} className="border-b border-[var(--border-light)]">
                    <td className="py-1.5 px-1 whitespace-nowrap">{fmtDate(l.date)}</td>
                    <td className="py-1.5 px-1">{l.detail}</td>
                    <td className="py-1.5 px-1 font-mono">{l.ref}</td>
                    <td className="py-1.5 px-1 text-right font-mono">{l.debit ? n(l.debit) : ""}</td>
                    <td className="py-1.5 px-1 text-right font-mono">{l.credit ? n(l.credit) : ""}</td>
                    <td className="py-1.5 px-1 text-right font-mono">{n(l.balance)}</td>
                  </tr>
                ))}
                {!data.lines.length && (
                  <tr><td colSpan={6} className="py-3 px-1 text-center text-[var(--ink-3)]">Nothing in this period.</td></tr>
                )}
              </tbody>
              <tfoot>
                <tr className="border-t border-[var(--border)] font-semibold">
                  <td className="py-1.5 px-1" colSpan={3}>Total for the period</td>
                  <td className="py-1.5 px-1 text-right font-mono">{n(data.debit)}</td>
                  <td className="py-1.5 px-1 text-right font-mono">{n(data.credit)}</td>
                  <td />
                </tr>
                <tr className="font-semibold">
                  <td className="py-1.5 px-1" colSpan={5}>Closing balance, {SIDE[data.closing_side]}</td>
                  <td className="py-1.5 px-1 text-right font-mono" data-testid="vstatement-closing">{n(abs(data.closing))}</td>
                </tr>
              </tfoot>
            </table>
            {data.hidden > 0 && (
              <div className="no-print text-xs text-[var(--ink-3)] mt-3" data-testid="vstatement-hidden">
                {data.hidden} purchase{data.hidden === 1 ? " is" : "s are"} left out of this view (privacy mode or the landing-price setting).
              </div>
            )}
            <div className="text-[10px] text-[var(--ink-3)] mt-6">
              Bill is what MADIO owes for goods received; paid is what has gone to the vendor. A payment before the goods
              are billed is an advance. This is a computer-generated statement.
            </div>
          </>
        )}
      </div>
    </div>
  );
}
