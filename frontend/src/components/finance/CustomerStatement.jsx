import { useEffect, useState } from "react";
import { Printer, X } from "lucide-react";
import { CompanyLogo } from "@/components/BrandLogo";
import api, { formatApiError } from "@/lib/api";
import { fmtDate, todayIST } from "@/lib/format";
import { inrExact } from "@/components/finance/ReceivablesAgeing";

/** First day of the Indian financial year (1 April) that `day` (YYYY-MM-DD) falls in. */
export function fyStart(day) {
  const [y, m] = String(day).split("-").map(Number);
  return `${m >= 4 ? y : y - 1}-04-01`;
}

const input = "px-2 py-1.5 rounded-lg border border-[var(--color-border)] bg-[var(--color-surface)] text-sm";
const SIDE = { owed: "owed by the customer", advance: "paid in advance by the customer", settled: "settled" };

/** One customer's account for a period, as Tally prints a party ledger (GET /finance/customer-statement):
 *  opening balance, every order, invoice, credit note, receipt and refund with a running balance, closing balance.
 *  Opens over the page and prints as a statement to send the customer. */
export default function CustomerStatement({ customerId, onClose }) {
  const today = todayIST();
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
    // A new period clears the old figures (so they can't print under the new dates) and a late answer for an
    // earlier period is ignored.
    let current = true;
    setError("");
    setData(null);
    api.get(`/finance/customer-statement?customer_id=${encodeURIComponent(customerId)}&start=${start}&end=${end}`,
      { skipCache: true })
      .then((r) => { if (current) setData(r.data); })
      .catch((e) => { if (current) setError(formatApiError(e.response?.data?.detail) || "Could not load the statement"); });
    return () => { current = false; };
  }, [customerId, start, end]);

  const n = inrExact;
  const abs = (v) => String(v || "0").replace(/^-/, "");
  const c = data?.customer || {};
  const th = "py-1.5 px-1 text-[10px] uppercase tracking-wider text-[var(--ink-3)] font-semibold";
  return (
    <div className="fixed inset-0 bg-white z-[60] overflow-auto print-view" data-testid="customer-statement">
      <div className="no-print sticky top-0 bg-white border-b border-[var(--color-border)] px-4 py-2 flex flex-wrap items-end gap-3 z-10">
        <label className="text-sm">From
          <input type="date" className={`${input} block mt-1`} value={start} max={end}
                 onChange={(e) => setStart(e.target.value)} data-testid="statement-start" />
        </label>
        <label className="text-sm">To
          <input type="date" className={`${input} block mt-1`} value={end} min={start}
                 onChange={(e) => setEnd(e.target.value)} data-testid="statement-end" />
        </label>
        <div className="ml-auto flex gap-2">
          <button type="button" onClick={onClose} className="btn-ghost" data-testid="statement-close"><X size={14} /> Close</button>
          <button type="button" onClick={() => window.print()} className="btn-primary" disabled={!data}
                  data-testid="statement-print"><Printer size={14} /> Print / Save PDF</button>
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
            <div className="text-[10px] uppercase tracking-widest text-[var(--ink-3)] font-semibold">Statement of account</div>
            <div className="text-sm text-[var(--ink-2)] mt-1">{fmtDate(start)} to {fmtDate(end)}</div>
          </div>
        </div>
        {data && (
          <>
            <div className="mb-4 text-sm">
              <div className="text-[10px] uppercase tracking-widest text-[var(--ink-3)] font-semibold">Customer</div>
              <div className="font-semibold" data-testid="statement-customer">{c.name}{c.code ? ` (${c.code})` : ""}</div>
              {c.address && <div className="text-[var(--ink-2)]">{c.address}</div>}
              {c.gstin && <div className="text-xs font-mono text-[var(--ink-3)]">GSTIN: {c.gstin}</div>}
            </div>
            <table className="w-full text-xs border-t border-b border-[var(--border)]" data-testid="statement-table">
              <thead>
                <tr className="border-b border-[var(--border-light)]">
                  <th className={`${th} text-left`}>Date</th>
                  <th className={`${th} text-left`}>Particulars</th>
                  <th className={`${th} text-left`}>Ref</th>
                  <th className={`${th} text-right`}>Debit</th>
                  <th className={`${th} text-right`}>Credit</th>
                  <th className={`${th} text-right`}>Balance</th>
                </tr>
              </thead>
              <tbody>
                <tr className="border-b border-[var(--border-light)]">
                  <td className="py-1.5 px-1">{fmtDate(start)}</td>
                  <td className="py-1.5 px-1 font-medium" colSpan={4}>Opening balance</td>
                  <td className="py-1.5 px-1 text-right font-mono" data-testid="statement-opening">{n(data.opening)}</td>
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
                  <td className="py-1.5 px-1 text-right font-mono" data-testid="statement-closing">{n(abs(data.closing))}</td>
                </tr>
              </tfoot>
            </table>
            <div className="text-[10px] text-[var(--ink-3)] mt-6">
              Debit is what the customer owes; credit is what they have paid or been credited. This is a computer-generated statement.
            </div>
          </>
        )}
      </div>
    </div>
  );
}
