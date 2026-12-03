import { useCallback, useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { toast } from "sonner";
import { Plus, Search, Sofa } from "lucide-react";
import Topbar from "@/components/Topbar";
import EmptyState from "@/components/EmptyState";
import StageBadge from "@/components/StageBadge";
import SetForm from "@/components/stock/SetForm";
import { Skeleton } from "@/components/ui/skeleton";
import { useAuth } from "@/context/AuthContext";
import api from "@/lib/api";
import { inrFull } from "@/lib/format";

/**
 * Product Sets (docs/PRODUCT_SETS_AND_SAMPLES.md "Sets"): a sofa 3+1+1, a 3+2, a dining 1+6 sold as one line but
 * stocked as its pieces. Each row shows how many whole sets the free pieces make now; a set opens its record page.
 */
export default function ProductSets() {
  const { canDo } = useAuth();
  const [rows, setRows] = useState(null);
  const [q, setQ] = useState("");
  const [status, setStatus] = useState("Active");
  const [adding, setAdding] = useState(false);

  const load = useCallback(() => {
    const qs = new URLSearchParams({ status, ...(q.trim() ? { q: q.trim() } : {}) });
    api.get(`/product-sets?${qs}`, { skipCache: true }).then(({ data }) => setRows(data))
      .catch(() => { setRows([]); toast.error("Couldn't load the sets"); });
  }, [q, status]);
  useEffect(() => { const t = setTimeout(load, q ? 250 : 0); return () => clearTimeout(t); }, [load, q]);

  return (
    <>
      <Topbar title="Product Sets" subtitle="Sofa 3+1+1, 3+2 and other sets: sold as one line, stocked as their pieces" />
      <div className="p-4 md:p-6 space-y-4" data-testid="sets-page">
        <p className="text-sm text-[var(--ink-2)] max-w-3xl">
          Keep each piece (the 3-seater, the 2-seater, the 1-seater) as its own stock item, then make a set from them.
          A set is never counted twice: how many you can sell is worked out from the free pieces, an order holds the
          pieces, and the invoice takes them out of stock. A customer who wants only one piece buys that piece.
        </p>
        <div className="flex flex-wrap items-center gap-2 justify-between">
          <div className="inline-flex rounded-lg border border-[var(--border)] overflow-hidden" role="group" aria-label="Show">
            {[["Active", "Active"], ["Inactive", "Inactive"], ["", "All"]].map(([k, l]) => (
              <button key={l} onClick={() => setStatus(k)} aria-pressed={status === k}
                className={`px-3 py-2 text-sm ${status === k ? "bg-[var(--brand)] text-white" : "hover:bg-[var(--surface-hover)]"}`}>{l}</button>
            ))}
          </div>
          <div className="flex items-center gap-2 flex-1 sm:flex-none">
            <div className="relative flex-1 sm:w-64">
              <Search size={14} className="absolute left-2.5 top-1/2 -translate-y-1/2 text-[var(--ink-3)]" />
              <input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Search set or piece…"
                className="w-full pl-8 pr-3 py-2 rounded-lg border border-[var(--border)] bg-white text-sm" data-testid="sets-search" />
            </div>
            {canDo("inventory", "create") && (
              <button className="btn-primary whitespace-nowrap" onClick={() => setAdding(true)} data-testid="sets-new"><Plus size={15} /> New set</button>
            )}
          </div>
        </div>
        {rows === null ? (
          <div className="space-y-2">{[0, 1, 2].map((i) => <Skeleton key={i} className="h-16 w-full" />)}</div>
        ) : rows.length === 0 ? (
          <EmptyState icon={Sofa} title="No sets yet" hint="Make a set from pieces already in Stock, e.g. a 3-seater and two 1-seaters." />
        ) : (
          <div className="grid gap-2 sm:grid-cols-2 xl:grid-cols-3">
            {rows.map((s) => (
              <Link key={s.id} to={`/product-sets/${s.id}`} data-testid={`sets-row-${s.id}`}
                className="rec-card p-3 flex gap-3 hover:border-[var(--brand)]">
                {s.thumb ? <img src={s.thumb} alt="" className="w-16 h-16 rounded-md object-cover shrink-0" />
                  : <span className="w-16 h-16 rounded-md bg-[var(--surface-2)] grid place-items-center shrink-0"><Sofa size={22} className="text-[var(--ink-3)]" /></span>}
                <div className="min-w-0 flex-1">
                  <div className="flex items-start justify-between gap-2">
                    <div className="font-medium truncate">{s.name}</div>
                    {s.status !== "Active" && <StageBadge stage={s.status} />}
                  </div>
                  <div className="text-xs text-[var(--ink-3)] truncate">
                    <span className="font-mono">{s.sku}</span>{s.configuration ? ` · ${s.configuration}` : ""}
                    {" · "}{s.components.map((c) => `${c.qty}× ${c.label || c.name}`).join(" + ")}
                  </div>
                  <div className="flex items-center justify-between mt-1 text-sm">
                    <span className="font-mono font-semibold">{inrFull(s.mrp)}</span>
                    <span className={`text-xs font-semibold px-1.5 py-0.5 rounded ${s.available > 0 ? "bg-[var(--surface-2)] text-[var(--ink-2)]" : "bg-[var(--danger-soft,#fee2e2)] text-[var(--danger,#b91c1c)]"}`}
                      data-testid={`sets-avail-${s.id}`}>
                      {s.available} set{s.available === 1 ? "" : "s"} free
                    </span>
                  </div>
                </div>
              </Link>
            ))}
          </div>
        )}
      </div>
      {adding && <SetForm onClose={() => setAdding(false)} onSaved={() => { setAdding(false); load(); }} />}
    </>
  );
}
