import { useEffect, useState } from "react";
import { Loader2 } from "lucide-react";
import api from "@/lib/api";
import { fmtDate, fmtDateTime, inrFull } from "@/lib/format";

/** Finance → Tally: what Tally says, as the live connector last sent it. Customer balances (Sundry Debtors) for anyone
 * on this page; supplier balances (Sundry Creditors) and purchase bills only for admin and accounts. Read-only: the
 * CRM's own figures (P&L from purchase orders, receivables from CRM invoices) don't take these in. */
export default function TallyBalancesPanel({ canSeeSuppliers }) {
  const tabs = [["debtor", "Customer balances"], ...(canSeeSuppliers ? [["creditor", "Supplier balances"], ["purchases", "Purchase bills"]] : [])];
  const [tab, setTab] = useState("debtor");
  const [data, setData] = useState(null);

  useEffect(() => {
    setData(null);
    const url = tab === "purchases" ? "/finance/tally/purchases" : `/finance/tally/balances?side=${tab}`;
    api.get(url, { skipCache: true }).then(({ data }) => setData(data)).catch(() => setData({ rows: [], total: 0 }));
  }, [tab]);

  const rows = data?.rows || [];
  return (
    <section className="bg-[var(--surface)] border border-[var(--border)] rounded-2xl p-4" data-testid="tally-balances">
      <div className="flex flex-wrap items-center justify-between gap-2 mb-3">
        <div className="flex flex-wrap gap-2">
          {tabs.map(([id, label]) => (
            <button key={id} type="button" onClick={() => setTab(id)} data-testid={`tally-balances-${id}`}
              className={`px-3 py-1.5 rounded-xl text-xs font-semibold ${tab === id ? "bg-[var(--brand)] text-white" : "bg-[var(--surface-2)] text-[var(--ink-2)]"}`}>
              {label}
            </button>
          ))}
        </div>
        {data && (
          <div className="text-sm">
            {tab === "purchases"
              ? <>Before GST <b>{inrFull(data.before_gst)}</b> · with GST <b>{inrFull(data.total)}</b></>
              : <>{tab === "debtor" ? "Owed to us" : "We owe"} <b>{inrFull(data.total)}</b></>}
          </div>
        )}
      </div>
      <p className="text-xs text-[var(--ink-3)] mb-2">
        {tab === "purchases"
          ? "Purchase bills entered in Tally, for checking against purchase orders. They are not stock and not in the CRM's P&L, which takes purchases from purchase orders."
          : tab === "debtor"
            ? "As Tally has them. Negative = an advance from the customer."
            : "As Tally has them. Linked = matched to a vendor in the CRM (GSTIN, then name); others (rent, power…) are only listed. Negative = an advance paid."}
      </p>
      {!data ? <div className="flex justify-center p-6"><Loader2 className="animate-spin" /></div> : !rows.length ? (
        <div className="text-sm text-[var(--ink-3)] py-4">Nothing from Tally yet.</div>
      ) : (
        <div className="overflow-x-auto max-h-96 overflow-y-auto">
          <table className="w-full text-sm">
            {tab === "purchases" ? (
              <>
                <thead className="text-xs text-[var(--ink-3)] text-left"><tr>
                  <th className="py-1 pr-3">Date</th><th className="pr-3">Supplier</th><th className="pr-3">Their bill</th>
                  <th className="pr-3">Tally no.</th><th className="pr-3 text-right">Before GST</th><th className="pr-3 text-right">GST</th><th className="text-right">Total</th></tr></thead>
                <tbody>
                  {rows.map((r) => (
                    <tr key={r.guid} className={`border-t border-[var(--border-light)] ${r.cancelled ? "line-through text-[var(--ink-3)]" : ""}`}>
                      <td className="py-1 pr-3 whitespace-nowrap">{fmtDate(r.date)}</td>
                      <td className="pr-3">{r.party} {r.vendor_code && <span className="text-xs text-[var(--ink-3)]">{r.vendor_code}</span>}</td>
                      <td className="pr-3">{r.supplier_ref}</td>
                      <td className="pr-3">{r.voucher_no}</td>
                      <td className="pr-3 text-right">{inrFull(r.subtotal)}</td>
                      <td className="pr-3 text-right">{inrFull((r.cgst || 0) + (r.sgst || 0) + (r.igst || 0))}</td>
                      <td className="text-right font-medium">{inrFull(r.total)}</td>
                    </tr>
                  ))}
                </tbody>
              </>
            ) : (
              <>
                <thead className="text-xs text-[var(--ink-3)] text-left"><tr>
                  <th className="py-1 pr-3">Ledger</th><th className="pr-3">GSTIN</th><th className="pr-3">In the CRM</th>
                  <th className="pr-3 text-right">Balance</th><th>Updated</th></tr></thead>
                <tbody>
                  {rows.map((r) => (
                    <tr key={r.id || r.name} className="border-t border-[var(--border-light)]">
                      <td className="py-1 pr-3">{r.name}</td>
                      <td className="pr-3 font-mono text-xs">{r.gstin}</td>
                      <td className="pr-3 text-xs">{r.linked_id ? (r.linked_code || "Linked") : <span className="text-[var(--ink-3)]">not linked</span>}</td>
                      <td className={`pr-3 text-right font-medium ${r.balance < 0 ? "text-[var(--success,#15803d)]" : ""}`}>{inrFull(r.balance)}</td>
                      <td className="text-xs text-[var(--ink-3)] whitespace-nowrap">{fmtDateTime(r.synced_at)}</td>
                    </tr>
                  ))}
                </tbody>
              </>
            )}
          </table>
        </div>
      )}
    </section>
  );
}
