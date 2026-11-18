import { useCallback, useEffect, useState } from "react";
import { Landmark, Link2, Unlink } from "lucide-react";
import { toast } from "sonner";
import api from "@/lib/api";
import { inrFull, fmtRelativeDateTime } from "@/lib/format";

/**
 * Finance → Tally → Bank & cash ledgers (docs/TALLY_CONNECTOR.md "Wallets"). Each Tally Cash-in-Hand / Bank ledger the
 * connector sends, with its balance; an administrator links it to a Cashbook wallet (or makes one), after which the
 * wallet's balance and its entries come from Tally (Payment / Receipt / Contra vouchers) and can't be typed in the CRM.
 */
export default function TallyWalletsPanel({ isAdmin }) {
  const [d, setD] = useState(null);
  const [busy, setBusy] = useState("");
  const load = useCallback(() => api.get("/finance/tally/cash-ledgers", { skipCache: true })
    .then(({ data }) => setD(data)).catch(() => setD(null)), []);
  useEffect(() => { load(); }, [load]);
  if (!d) return null;

  const link = async (ledger, choice) => {
    setBusy(ledger);
    try {
      const body = choice === "__new" ? { ledger, create: true } : { ledger, cashbook_id: choice || "" };
      await api.post("/finance/tally/cash-ledgers/link", body);
      toast.success(choice ? `${ledger} now follows Tally` : `${ledger} unlinked`);
      load();
    } catch (e) { toast.error(e?.response?.data?.detail || "Couldn't link it"); }
    finally { setBusy(""); }
  };
  const free = d.wallets.filter((w) => !w.tally_ledger && w.status !== "ARCHIVED");
  return (
    <div className="bg-white border border-[var(--border)] rounded-2xl p-4 shadow-sm space-y-3" data-testid="tally-wallets">
      <div className="flex items-start gap-2">
        <Landmark size={18} className="mt-0.5 text-[var(--brand)]" />
        <div>
          <h3 className="font-semibold">Bank &amp; cash ledgers → wallets</h3>
          <p className="text-xs text-[var(--ink-3)]">A wallet linked to a Tally ledger takes its balance and its entries from Tally (payments, receipts,
            transfers). Supplier payments whose bill matches a purchase order are recorded against it. Record that wallet's money in Tally only.</p>
        </div>
      </div>
      {!d.ledgers.length ? (
        <p className="text-sm text-[var(--ink-3)]">No bank or cash ledgers from Tally yet. They arrive on the connector's next refresh
          (update the connector on the Tally PC if it's older than this screen).</p>
      ) : (
        <ul className="divide-y" data-testid="tally-wallet-rows">
          {d.ledgers.map((l) => (
            <li key={l.name} className="py-2.5 flex flex-wrap items-center gap-3">
              <div className="min-w-0 flex-1">
                <div className="text-sm font-medium">{l.name}</div>
                <div className="text-xs text-[var(--ink-3)]">{l.group}{l.synced_at ? ` · from Tally ${fmtRelativeDateTime(l.synced_at)}` : ""}</div>
              </div>
              <span className="font-mono text-sm tabular-nums">{inrFull(l.balance)}</span>
              {l.wallet ? (
                <span className="flex items-center gap-2 text-sm">
                  <span className="px-2 py-1 rounded bg-emerald-50 text-emerald-700 flex items-center gap-1"><Link2 size={13} /> {l.wallet.book_name}</span>
                  {isAdmin && <button type="button" onClick={() => link(l.name, "")} disabled={busy === l.name}
                                      className="btn-ghost text-xs" title="Hand the wallet back to the CRM"><Unlink size={13} /> Unlink</button>}
                </span>
              ) : isAdmin ? (
                <select defaultValue="" disabled={busy === l.name} onChange={(e) => e.target.value && link(l.name, e.target.value)}
                        aria-label={`Wallet for ${l.name}`} className="text-sm px-2 py-1.5 rounded-lg border" data-testid={`tally-link-${l.name}`}>
                  <option value="">Link to a wallet…</option>
                  <option value="__new">New wallet “{l.name}”</option>
                  {free.map((w) => <option key={w.id} value={w.id}>{w.book_name}</option>)}
                </select>
              ) : <span className="text-xs text-[var(--ink-3)]">Not linked</span>}
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
