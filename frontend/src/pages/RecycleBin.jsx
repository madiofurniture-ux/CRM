import { useEffect, useMemo, useState } from "react";
import { Loader2, RefreshCw, RotateCcw, Trash2 } from "lucide-react";
import { toast } from "sonner";
import Topbar from "@/components/Topbar";
import api, { formatApiError } from "@/lib/api";
import { fmtDate } from "@/lib/format";
import { useAuth } from "@/context/AuthContext";

// What each kind of record is called on screen.
const KINDS = {
  visitors: "Walk-in", leads: "Lead", calls: "Call", architects: "Architect", customers: "Customer",
  quotes: "Quotation", sales: "Sales order", inventory: "Stock item", tasks: "Task", meets: "Meeting",
  invoices: "Invoice", payments: "Payment", vendors: "Vendor", floors: "Floor", purchase_orders: "Purchase order",
  manufacturer_orders: "Vendor order", vendor_rfqs: "Vendor quotation request", petty_cash: "Petty cash",
  cashbooks: "Wallet", sites: "Work location", commission_rules: "Commission rule", teams: "Team",
  credit_notes: "Credit note",
};
const kindOf = (c) => KINDS[c] || c;

/**
 * Admin → Recycle bin: everything deleted from a list screen, newest first, with "Put back".
 * Issued invoices, orders with money or paperwork, and quotations that became orders can't be deleted at all
 * (they are cancelled instead), so they never land here. docs/RECYCLE_BIN.md
 */
export default function RecycleBin() {
  const { user } = useAuth();
  const [rows, setRows] = useState(null);
  const [kind, setKind] = useState("");
  const [q, setQ] = useState("");
  const [busy, setBusy] = useState("");

  const load = () => api.get(`/recycle-bin${kind ? `?collection=${encodeURIComponent(kind)}` : ""}`, { skipCache: true })
    .then(({ data }) => setRows(data))
    .catch((e) => { setRows([]); toast.error(formatApiError(e.response?.data?.detail) || "Couldn't open the recycle bin"); });
  useEffect(() => { load(); }, [kind]); // eslint-disable-line react-hooks/exhaustive-deps

  const shown = useMemo(() => {
    const needle = q.trim().toLowerCase();
    return (rows || []).filter((r) => !needle || `${r.label} ${r.deleted_by} ${kindOf(r.collection)}`.toLowerCase().includes(needle));
  }, [rows, q]);

  const restore = async (r) => {
    setBusy(r.id);
    try {
      const { data } = await api.post(`/recycle-bin/${r.id}/restore`);
      toast.success(`${kindOf(r.collection)} put back`);
      (data.notes || []).forEach((n) => toast.message(n, { duration: 9000 }));
      setRows((all) => all.filter((x) => x.id !== r.id));
    } catch (e) {
      toast.error(formatApiError(e.response?.data?.detail) || "Couldn't put it back");
    } finally { setBusy(""); }
  };

  if (user && user.role !== "admin") {
    return (<><Topbar title="Recycle bin" /><div className="p-10 text-center text-[var(--ink-2)]">Only an administrator can open the recycle bin.</div></>);
  }
  const kinds = [...new Set((rows || []).map((r) => r.collection))];
  return (
    <>
      <Topbar title="Recycle bin" subtitle="Deleted records, kept so an administrator can put them back"
        actions={<button type="button" className="btn-ghost text-sm" onClick={load}><RefreshCw size={15} /> Refresh</button>} />
      <div className="p-4 md:p-6 space-y-4" data-testid="recycle-bin-page">
        <div className="flex flex-wrap gap-2">
          <input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Search name, number or who deleted it…"
            className="px-3 py-2 rounded-lg bg-[var(--surface)] border border-[var(--border)] text-sm outline-none focus:border-[var(--brand)] flex-1 min-w-[200px] max-w-md"
            data-testid="recycle-search" />
          <select value={kind} onChange={(e) => setKind(e.target.value)} aria-label="Kind of record"
            className="px-3 py-2 rounded-lg bg-[var(--surface)] border border-[var(--border)] text-sm">
            <option value="">Everything</option>
            {[...new Set([...kinds, ...(kind ? [kind] : [])])].map((c) => <option key={c} value={c}>{kindOf(c)}</option>)}
          </select>
        </div>
        {rows === null ? <div className="flex justify-center p-10"><Loader2 className="animate-spin" /></div> : (
          <div className="bg-[var(--surface)] border border-[var(--border)] rounded-2xl overflow-hidden">
            <div className="overflow-x-auto">
              <table className="w-full text-sm">
                <thead className="bg-[var(--surface-2)]">
                  <tr className="text-[11px] uppercase tracking-wider text-[var(--ink-3)]">
                    <th className="text-left font-semibold px-4 py-2.5">Record</th>
                    <th className="text-left font-semibold px-4 py-2.5">Kind</th>
                    <th className="text-left font-semibold px-4 py-2.5">Deleted</th>
                    <th className="text-left font-semibold px-4 py-2.5 hidden md:table-cell">By</th>
                    <th className="w-32"></th>
                  </tr>
                </thead>
                <tbody>
                  {shown.map((r) => (
                    <tr key={r.id} className="border-t border-[var(--border-light)]" data-testid={`recycle-${r.id}`}>
                      <td className="px-4 py-3 font-medium break-words">{r.label}</td>
                      <td className="px-4 py-3 text-[var(--ink-2)]">{kindOf(r.collection)}</td>
                      <td className="px-4 py-3 text-[var(--ink-2)] whitespace-nowrap">{fmtDate(r.deleted_at)}</td>
                      <td className="px-4 py-3 text-[var(--ink-2)] hidden md:table-cell">{r.deleted_by || "—"}</td>
                      <td className="px-2 py-3 text-right">
                        {r.restorable ? (
                          <button type="button" className="btn-ghost text-xs disabled:opacity-60" disabled={!!busy}
                            onClick={() => restore(r)} data-testid={`recycle-restore-${r.id}`}>
                            {busy === r.id ? <Loader2 size={13} className="animate-spin" /> : <RotateCcw size={13} />} Put back
                          </button>
                        ) : <span className="text-xs text-[var(--ink-3)]">Kept for the record</span>}
                      </td>
                    </tr>
                  ))}
                  {shown.length === 0 && (
                    <tr><td colSpan="5" className="text-center py-12 text-[var(--ink-3)]">
                      <Trash2 size={18} className="inline mr-1 -mt-0.5" /> Nothing deleted{q || kind ? " matches" : " yet"}.
                    </td></tr>
                  )}
                </tbody>
              </table>
            </div>
          </div>
        )}
      </div>
    </>
  );
}
