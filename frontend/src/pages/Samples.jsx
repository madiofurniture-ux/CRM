import { useCallback, useEffect, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { toast } from "sonner";
import { Plus, Search, SwatchBook, Send } from "lucide-react";
import Topbar from "@/components/Topbar";
import SectionTabs from "@/components/SectionTabs";
import EmptyState from "@/components/EmptyState";
import StageBadge from "@/components/StageBadge";
import DueDate from "@/components/DueDate";
import { Skeleton } from "@/components/ui/skeleton";
import { TYPES, Swatch, SampleForm, LendDialog } from "@/components/samples/sampleKit";
import { useAuth } from "@/context/AuthContext";
import api from "@/lib/api";

/**
 * Sample Library (docs/PRODUCT_SETS_AND_SAMPLES.md "Samples"): fabric and leather swatches and MAP finish samples,
 * as a Lightning list view: built-in views (All, Available, Lent out, Overdue), a type filter, search, and each row
 * opens the sample's record page (/samples/:id). Lend from the row; adding samples needs the Stock create grant.
 */
const VIEWS = [["all", "All samples"], ["available", "Available"], ["out", "Lent out"], ["overdue", "Overdue"]];

export default function Samples() {
  const { canDo } = useAuth();
  const [params, setParams] = useSearchParams();
  const view = params.get("view") || "all";
  const type = params.get("type") || "";
  const [q, setQ] = useState("");
  const [rows, setRows] = useState(null);
  const [summary, setSummary] = useState(null);
  const [adding, setAdding] = useState(false);
  const [lending, setLending] = useState(null);
  const canAdd = canDo("inventory", "create");

  const setParam = (k, v) => {
    const next = new URLSearchParams(params);
    if (v) next.set(k, v); else next.delete(k);
    setParams(next, { replace: true });
  };
  const load = useCallback(() => {
    const qs = new URLSearchParams({ view, ...(type ? { record_type: type } : {}), ...(q.trim() ? { q: q.trim() } : {}) });
    api.get(`/samples?${qs}`, { skipCache: true }).then(({ data }) => setRows(data))
      .catch(() => { setRows([]); toast.error("Couldn't load the samples"); });
    api.get("/samples/summary", { skipCache: true }).then(({ data }) => setSummary(data)).catch(() => {});
  }, [view, type, q]);
  useEffect(() => { const t = setTimeout(load, q ? 250 : 0); return () => clearTimeout(t); }, [load, q]);

  const tiles = summary ? [
    ["Samples", summary.samples], ["Copies lent out", summary.out], ["Due back today", summary.due_today],
    ["Overdue", summary.overdue],
  ] : [];

  return (
    <>
      <Topbar title="Sample Library" subtitle="Fabric and leather swatches, MAP finish samples: who has which, and when it comes back" />
      <SectionTabs group="catalogues" />
      <div className="p-4 md:p-6 space-y-4" data-testid="samples-page">
        {summary && (
          <div className="grid grid-cols-2 sm:grid-cols-4 gap-2" data-testid="samples-tiles">
            {tiles.map(([l, v]) => (
              <div key={l} className="rec-card px-3 py-2">
                <div className="text-[11px] uppercase tracking-wider text-[var(--ink-3)]">{l}</div>
                <div className={`text-xl font-semibold ${l === "Overdue" && v ? "text-[var(--danger,#c23934)]" : ""}`}>{v}</div>
              </div>
            ))}
          </div>
        )}
        <div className="flex flex-wrap items-center gap-2 justify-between">
          <div className="flex flex-wrap items-center gap-2">
            <select value={view} onChange={(e) => setParam("view", e.target.value === "all" ? "" : e.target.value)}
              className="px-3 py-2 rounded-lg border border-[var(--border)] bg-white text-sm font-semibold" aria-label="List view"
              data-testid="samples-view">
              {VIEWS.map(([k, l]) => <option key={k} value={k}>{l}</option>)}
            </select>
            <div className="inline-flex rounded-lg border border-[var(--border)] overflow-hidden max-w-full overflow-x-auto" role="group" aria-label="Type">
              {[["", "All types"], ...Object.entries(TYPES)].map(([k, l]) => (
                <button key={k || "all"} onClick={() => setParam("type", k)} aria-pressed={type === k} data-testid={`samples-type-${k || "all"}`}
                  className={`px-3 py-2 text-sm whitespace-nowrap ${type === k ? "bg-[var(--brand)] text-white" : "hover:bg-[var(--surface-hover)]"}`}>
                  {l.replace(" swatch", "").replace(" sample", "")}</button>
              ))}
            </div>
          </div>
          <div className="flex items-center gap-2 flex-1 sm:flex-none">
            <div className="relative flex-1 sm:w-64">
              <Search size={14} className="absolute left-2.5 top-1/2 -translate-y-1/2 text-[var(--ink-3)]" />
              <input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Search colour, code, finish…"
                className="w-full pl-8 pr-3 py-2 rounded-lg border border-[var(--border)] bg-white text-sm" data-testid="samples-search" />
            </div>
            {canAdd && <button className="btn-primary whitespace-nowrap" onClick={() => setAdding(true)} data-testid="samples-new"><Plus size={15} /> New</button>}
          </div>
        </div>

        {rows === null ? (
          <div className="space-y-2">{[0, 1, 2].map((i) => <Skeleton key={i} className="h-14 w-full" />)}</div>
        ) : rows.length === 0 ? (
          <EmptyState icon={SwatchBook} title={view === "all" && !q && !type ? "No samples yet" : "Nothing in this view"}
            hint={canAdd ? "Add your swatch books and MAP finish boards, one sample per colour, with how many copies you have." : ""} />
        ) : (
          <div className="rec-card overflow-x-auto">
            <table className="w-full text-sm" data-testid="samples-table">
              <thead>
                <tr className="text-[11px] uppercase tracking-wider text-[var(--ink-3)] text-left">
                  <th className="py-2 px-3 font-semibold">Sample</th>
                  <th className="py-2 px-3 font-semibold hidden md:table-cell">Type</th>
                  <th className="py-2 px-3 font-semibold hidden lg:table-cell">Finish / composition</th>
                  <th className="py-2 px-3 font-semibold hidden md:table-cell">Kept at</th>
                  <th className="py-2 px-3 font-semibold text-right">Free</th>
                  <th className="py-2 px-3 font-semibold hidden sm:table-cell">Status</th>
                  <th className="py-2 px-3 hidden sm:table-cell" />
                </tr>
              </thead>
              <tbody>
                {rows.map((s) => (
                  <tr key={s.id} className="border-t border-[var(--border)] align-middle" data-testid={`samples-row-${s.id}`}>
                    <td className="py-2 px-3">
                      <Link to={`/samples/${s.id}`} className="flex items-center gap-2 min-w-0 hover:underline">
                        <Swatch sample={s} size={34} />
                        <span className="min-w-0">
                          <span className="block font-medium truncate">{s.name}</span>
                          <span className="block text-xs text-[var(--ink-3)] truncate">
                            {[s.sample_no, s.colour_code, s.size].filter(Boolean).join(" · ")}
                          </span>
                          <span className="sm:hidden block mt-0.5"><StageBadge stage={s.overdue ? "Overdue" : s.status_shown} /></span>
                        </span>
                      </Link>
                    </td>
                    <td className="py-2 px-3 hidden md:table-cell">{TYPES[s.record_type] || s.record_type}</td>
                    <td className="py-2 px-3 hidden lg:table-cell text-[var(--ink-2)]">{[s.finish, s.material].filter(Boolean).join(" · ") || "—"}</td>
                    <td className="py-2 px-3 hidden md:table-cell text-[var(--ink-2)]">{s.location || "—"}</td>
                    <td className="py-2 px-3 text-right font-mono">{s.free}/{s.copies}</td>
                    <td className="py-2 px-3 hidden sm:table-cell">
                      <StageBadge stage={s.overdue ? "Overdue" : s.status_shown} />
                      {s.out > 0 && (
                        <div className="text-xs text-[var(--ink-3)] mt-0.5">
                          With {s.with.join(", ")}{s.next_due ? <> · <DueDate date={s.next_due} icon={false} chip={false} /></> : null}
                        </div>
                      )}
                    </td>
                    <td className="py-2 px-3 text-right hidden sm:table-cell">
                      {s.free > 0 && s.status === "Available" && (
                        <button className="btn-ghost text-xs" onClick={() => setLending(s)} data-testid={`samples-lend-${s.id}`}>
                          <Send size={12} /> Lend</button>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>
      {adding && <SampleForm preset={type ? { record_type: type, ...(type === "finish" ? { division: "map" } : {}) } : null}
        onClose={() => setAdding(false)} onSaved={() => { setAdding(false); load(); }} />}
      {lending && <LendDialog sample={lending} onClose={() => setLending(null)} onDone={() => { setLending(null); load(); }} />}
    </>
  );
}
