import { useEffect, useState } from "react";
import { Lock } from "lucide-react";
import api from "@/lib/api";

/**
 * Roles & Permissions → Landing prices and cash (docs/ROLE_ACCESS.md "Landing prices and cash"). Who sees landing
 * prices, cash amounts and the payment split today, and what still says so but no longer counts: a Role's tick, a
 * person's old "Can see landing price" tick, the Accountant account type. Writes nothing; give the "Landing prices and
 * cash" permission set to a promoter on Users & access.
 */
export default function GuardedAccess({ version = 0 }) {
  const [data, setData] = useState(null);
  useEffect(() => {
    api.get("/admin/access/guarded", { skipCache: true }).then((r) => setData(r.data)).catch(() => setData(null));
  }, [version]);
  if (!data) return null;
  const labels = data.keys || {};
  const short = { view_cost: "landing prices", view_cash: "cash", split_payments: "set the split" };
  const stale = data.stale || {};
  const staleLines = [
    stale.roles?.length ? `Roles that still tick one (no longer counts; untick it): ${stale.roles.join(", ")}` : "",
    stale.ticks?.length ? `People with the old "Can see landing price" tick (no longer counts): ${stale.ticks.join(", ")}` : "",
    stale.accountants?.length ? `Accountant accounts, which no longer carry them: ${stale.accountants.join(", ")}` : "",
  ].filter(Boolean);
  return (
    <section className="bg-[var(--surface)] border border-blue-100/80 rounded-2xl p-5" data-testid="guarded-access">
      <h3 className="font-heading font-semibold flex items-center gap-2"><Lock size={16} /> Landing prices and cash</h3>
      <p className="text-xs text-[var(--ink-3)] mt-0.5">
        Only administrators and people given a permission set that ticks {Object.values(labels).map((l) => `"${l}"`).join(", ")} see these.
        To add a promoter, give them the "Landing prices and cash" permission set on Users &amp; access.
      </p>
      <div className="mt-2 divide-y divide-[var(--border-light)] border border-[var(--border)] rounded-lg max-h-60 overflow-auto">
        {(data.holders || []).map((h) => (
          <div key={h.id || h.name} className="px-3 py-1.5 text-sm" data-testid={`guarded-${h.id}`}>
            <span className="font-medium">{h.name}</span>
            <span className="text-xs text-[var(--ink-3)]"> · {h.keys.map((k) => short[k] || k).join(", ")} · from {h.via.join(", ")}
              {Object.keys(h.until || {}).length > 0 && ` · until ${Object.values(h.until).join(", ")}`}</span>
          </div>
        ))}
      </div>
      {staleLines.length > 0 && (
        <ul className="mt-2 text-xs text-[var(--ink-3)] list-disc pl-4 space-y-0.5" data-testid="guarded-stale">
          {staleLines.map((l) => <li key={l}>{l}</li>)}
        </ul>
      )}
    </section>
  );
}
