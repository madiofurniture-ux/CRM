import { useEffect, useState } from "react";
import Alert from "@/components/ui/Alert";
import { usePrivacyMode } from "@/context/PrivacyModeContext";
import api, { formatApiError } from "@/lib/api";
import { todayIST } from "@/lib/format";
import { inrExact } from "@/components/finance/ReceivablesAgeing";
import VendorStatement from "@/components/finance/VendorStatement";

const input = "px-3 py-2 rounded-lg border border-[var(--color-border)] bg-[var(--color-surface)] text-sm";

/** Creditors: what MADIO owes each vendor, by age (GET /finance/payables), with each vendor's statement one click
 *  away. Hidden for people without Cashbook access to the whole company. Figures come in exact paise as text. */
export default function PayablesAgeing() {
  const { isOtherHidden } = usePrivacyMode();
  const [asOf, setAsOf] = useState(todayIST());
  const [data, setData] = useState(null);
  const [error, setError] = useState("");
  const [denied, setDenied] = useState(false);
  const [vendor, setVendor] = useState(null);
  useEffect(() => {
    let current = true;
    setError("");
    api.get(`/finance/payables?as_of=${asOf}&mask_other=${isOtherHidden}`, { skipCache: true })
      .then((r) => { if (current) setData(r.data); })
      .catch((e) => {
        if (!current) return;
        if (e.response?.status === 403) setDenied(true);
        else setError(formatApiError(e.response?.data?.detail) || "Could not load creditors");
      });
    return () => { current = false; };
  }, [asOf, isOtherHidden]);
  if (denied) return null;
  const n = inrExact;
  const cells = data ? [...data.buckets, { id: "on_order", label: "Ordered, not billed" }, { id: "advance", label: "Advances paid" }] : [];
  return (
    <section aria-labelledby="creditors" className="bg-[var(--color-surface)] border border-[var(--color-border)] rounded-2xl p-4 sm:p-5 space-y-4" data-testid="payables-ageing">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <h2 id="creditors" className="font-heading font-semibold text-[var(--color-navy)]">Creditors: what we owe vendors</h2>
          <p className="text-xs text-[var(--color-text-muted)]">{data?.definition}</p>
        </div>
        <label className="text-sm">As of<input type="date" className={`${input} block mt-1`} value={asOf} onChange={(e) => setAsOf(e.target.value || todayIST())} /></label>
      </div>
      {error && <Alert tone="danger">{error}</Alert>}
      {data && (
        <>
          <div className="grid grid-cols-2 sm:grid-cols-4 lg:grid-cols-7 gap-2">
            {cells.map((b) => (
              <div key={b.id} className="rounded-xl border border-[var(--color-border)] p-3" data-testid={`payables-${b.id}`}>
                <div className="text-[11px] uppercase tracking-wide text-[var(--color-text-muted)]">{b.label}</div>
                <div className="font-mono font-semibold">{n(data.totals[b.id])}</div>
              </div>
            ))}
            <div className="rounded-xl border border-[var(--color-border)] p-3 bg-[var(--color-surface-muted)]">
              <div className="text-[11px] uppercase tracking-wide text-[var(--color-text-muted)]">Owed on bills ({data.currency})</div>
              <div className="font-mono font-bold" data-testid="payables-owed">{n(data.totals.owed)}</div>
            </div>
          </div>
          {data.hidden > 0 && (
            <p className="text-xs text-[var(--color-text-muted)]" data-testid="payables-hidden">
              {data.hidden} purchase{data.hidden === 1 ? " is" : "s are"} left out{data.privacy ? " while privacy mode is on" : ""}.
            </p>
          )}
          {data.vendors.length > 0 ? (
            <div className="relative overflow-x-auto -mx-4 sm:mx-0">
              <table className="min-w-full text-sm">
                <caption className="sr-only">Creditors by vendor, as of {data.as_of}</caption>
                <thead><tr className="text-left text-xs uppercase tracking-wide text-[var(--color-text-muted)]">
                  <th className="px-4 py-2">Vendor</th>
                  {data.buckets.map((b) => <th key={b.id} className="px-4 py-2 text-right">{b.label}</th>)}
                  <th className="px-4 py-2 text-right">Owed</th>
                  <th className="px-4 py-2 text-right">Not billed</th>
                  <th className="px-4 py-2 text-right">Advances</th>
                  <th className="px-4 py-2" />
                </tr></thead>
                <tbody>
                  {data.vendors.slice(0, 200).map((v) => (
                    <tr key={v.vendor_id || v.vendor_name} className="border-t border-[var(--color-border)]">
                      <td className="px-4 py-2">{v.vendor_name}<span className="text-xs text-[var(--color-text-muted)]"> · {v.purchases} purchase{v.purchases === 1 ? "" : "s"}</span></td>
                      {data.buckets.map((b) => <td key={b.id} className="px-4 py-2 text-right font-mono">{Number(v[b.id]) ? n(v[b.id]) : "—"}</td>)}
                      <td className="px-4 py-2 text-right font-mono font-semibold">{n(v.owed)}</td>
                      <td className="px-4 py-2 text-right font-mono">{Number(v.on_order) ? n(v.on_order) : "—"}</td>
                      <td className="px-4 py-2 text-right font-mono">{Number(v.advance) ? n(v.advance) : "—"}</td>
                      <td className="px-4 py-2 text-right">
                        {v.vendor_id && <button type="button" className="text-xs text-[var(--color-primary)] hover:underline"
                                                onClick={() => setVendor(v.vendor_id)} data-testid={`vendor-statement-${v.vendor_id}`}>Statement</button>}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          ) : <p className="text-sm text-[var(--color-text-muted)]">Nothing owed to vendors.</p>}
        </>
      )}
      {vendor && <VendorStatement vendorId={vendor} onClose={() => setVendor(null)} />}
    </section>
  );
}
