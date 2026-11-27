import { useCallback, useEffect, useState } from "react";
import { PackageMinus, Undo2 } from "lucide-react";
import { toast } from "sonner";
import api, { formatApiError } from "@/lib/api";
import { fmtDate, inrFull } from "@/lib/format";
import { useAuth } from "@/context/AuthContext";
import MaterialUseDialog from "@/components/materials/MaterialUseDialog";

/**
 * A project's "Material used" card (docs/MATERIAL_STOCK.md): what was taken from stock for this site, what came back,
 * and (for people who see project money) the cost charged to the project's P&L. GET /projects/{id}/material-usage.
 */
export default function ProjectMaterialsCard({ projectId, division }) {
  const { canDo } = useAuth();
  const [data, setData] = useState(null);
  const [adding, setAdding] = useState(false);
  const [returning, setReturning] = useState(null);
  const [qty, setQty] = useState("");
  const canRecord = canDo("inventory", "create") || canDo("projects", "edit");

  const load = useCallback(() => api.get(`/projects/${projectId}/material-usage`, { skipCache: true })
    .then(({ data }) => setData(data)).catch(() => setData({ rows: [] })), [projectId]);
  useEffect(() => { load(); }, [load]);

  const bringBack = async () => {
    try {
      await api.post(`/projects/${projectId}/material-usage/${returning.id}/return`, { qty: +qty });
      toast.success("Brought back to stock");
      setReturning(null);
      load();
    } catch (e) {
      toast.error(formatApiError(e.response?.data?.detail) || "Couldn't record that");
    }
  };

  const rows = data?.rows || [];
  const showCost = data?.total_cost != null;
  if (!data || (!rows.length && !canRecord)) return null;

  return (
    <div className="rounded-xl border border-[var(--color-border)] bg-[var(--color-surface)] p-4" data-testid="project-materials">
      <div className="flex flex-wrap items-center justify-between gap-2 mb-2">
        <div>
          <div className="font-semibold">Material used</div>
          <div className="text-xs text-[var(--color-text-muted)]">
            Taken from stock for this site{showCost ? ` · ${inrFull(data.total_cost)} charged to the project (before GST)` : ""}
          </div>
        </div>
        {canRecord && (
          <button className="btn-primary" onClick={() => setAdding(true)} data-testid="project-materials-add">
            <PackageMinus size={15} /> Record material used
          </button>
        )}
      </div>
      {rows.length === 0 ? (
        <p className="text-sm text-[var(--color-text-muted)]">Nothing taken from stock for this project yet.</p>
      ) : (
        <div className="overflow-x-auto">
          <table className="w-full text-sm min-w-[560px]">
            <thead className="text-[11px] uppercase tracking-wider text-[var(--ink-3)]">
              <tr><th className="text-left py-1">Date</th><th className="text-left py-1">Material</th><th className="text-right py-1">Qty</th>
                {showCost && <th className="text-right py-1">Cost</th>}<th className="text-left py-1 pl-3">Note</th><th></th></tr>
            </thead>
            <tbody>
              {rows.map((r) => (
                <tr key={r.id} className="border-t border-[var(--border-light)]">
                  <td className="py-1.5">{fmtDate(r.date)}</td>
                  <td className="py-1.5">{r.type === "Return" ? <span className="text-[var(--moss)]">Brought back: </span> : null}{r.name || r.sku}</td>
                  <td className="py-1.5 text-right font-mono">{r.type === "Return" ? "−" : ""}{r.qty} {r.unit}
                    {r.type === "Issue" && r.returned > 0 && <div className="text-[11px] text-[var(--ink-3)]">{r.returned} back</div>}</td>
                  {showCost && <td className="py-1.5 text-right font-mono">{inrFull(r.cost)}</td>}
                  <td className="py-1.5 pl-3 text-[var(--color-text-muted)]">{r.note}</td>
                  <td className="py-1.5 text-right">
                    {canRecord && r.type === "Issue" && r.still_out > 0 && (
                      <button className="btn-ghost text-xs" onClick={() => { setReturning(r); setQty(String(r.still_out)); }} data-testid={`material-return-${r.id}`}>
                        <Undo2 size={13} /> Bring back
                      </button>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {returning && (
        <div className="mt-3 rounded-lg bg-[var(--color-surface-muted)] p-3 flex flex-wrap items-end gap-2" data-testid="material-return-form">
          <label className="text-sm">
            <span className="block text-[11px] uppercase tracking-wider text-[var(--ink-3)] font-semibold mb-1">Unused {returning.name} brought back ({returning.unit})</span>
            <input type="number" min="0" max={returning.still_out} step="any" value={qty} onChange={(e) => setQty(e.target.value)}
                   className="w-28 px-2 py-1.5 border border-[var(--border)] rounded text-right" />
          </label>
          <button className="btn-ghost" onClick={() => setReturning(null)}>Cancel</button>
          <button className="btn-primary" onClick={bringBack} disabled={!(+qty > 0)}>Put back in stock</button>
        </div>
      )}
      {adding && <MaterialUseDialog projectId={projectId} division={division || "MAP"} onClose={() => setAdding(false)}
                                    onDone={() => { setAdding(false); load(); }} />}
    </div>
  );
}
