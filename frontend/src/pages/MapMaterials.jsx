import { useCallback, useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { toast } from "sonner";
import { FileUp, PackageMinus, Undo2, FileText, AlertTriangle } from "lucide-react";
import Topbar from "@/components/Topbar";
import EmptyState from "@/components/EmptyState";
import { Skeleton } from "@/components/ui/skeleton";
import MaterialInvoiceDialog from "@/components/materials/MaterialInvoiceDialog";
import MaterialUseDialog from "@/components/materials/MaterialUseDialog";
import api, { formatApiError } from "@/lib/api";
import { fmtDate, inrFull } from "@/lib/format";
import { useAuth } from "@/context/AuthContext";

/**
 * Stock → MAP Materials (docs/MATERIAL_STOCK.md): the division's material stock (on hand, received, used on projects,
 * value), the vendor invoices the accounts team loaded (Heuristic Formulations for MAP), and what went to which
 * project. GET /material-stock, /material-receipts, /material-usage.
 */
const DIVISIONS = ["MAP", "Furniture", "D&W"];
const TABS = [["stock", "Stock"], ["invoices", "Invoices loaded"], ["usage", "Used on projects"]];

export default function MapMaterials() {
  const { canDo } = useAuth();
  const [division, setDivision] = useState("MAP");
  const [tab, setTab] = useState("stock");
  const [stock, setStock] = useState(null);
  const [receipts, setReceipts] = useState(null);
  const [usage, setUsage] = useState(null);
  const [loading, setLoading] = useState(false);
  const [dialog, setDialog] = useState("");
  const canLoad = canDo("inventory", "create");
  const canUse = canDo("inventory", "create") || canDo("projects", "edit");

  const load = useCallback(() => {
    const d = encodeURIComponent(division);
    setLoading(true);
    Promise.all([
      api.get(`/material-stock?division=${d}`, { skipCache: true }).then(({ data }) => setStock(data)),
      api.get(`/material-receipts?division=${d}`, { skipCache: true }).then(({ data }) => setReceipts(data || [])),
      api.get(`/material-usage?division=${d}`, { skipCache: true }).then(({ data }) => setUsage(data)),
    ]).catch(() => toast.error("Couldn't load material stock")).finally(() => setLoading(false));
  }, [division]);
  useEffect(() => { load(); }, [load]);

  const undo = async (r) => {
    // eslint-disable-next-line no-alert
    if (!window.confirm(`Take invoice ${r.invoice_no} (${r.receipt_no}) back off the shelf?`)) return;
    try {
      await api.post(`/material-receipts/${r.id}/undo`);
      toast.success(`${r.receipt_no} undone`);
      load();
    } catch (e) {
      toast.error(formatApiError(e.response?.data?.detail) || "Couldn't undo it");
    }
  };

  const openFile = async (docId) => {
    try {
      const { data } = await api.get(`/documents/${docId}/file`, { responseType: "blob", skipCache: true });
      window.open(URL.createObjectURL(data), "_blank", "noopener");
    } catch { toast.error("Couldn't open the file"); }
  };

  const showCost = stock?.value != null;
  const counts = { stock: stock?.count, invoices: (receipts || []).filter((r) => r.status !== "Undone").length, usage: usage?.rows?.length };

  return (
    <>
      <Topbar title={`${division} Materials`} subtitle="Material stock from vendor invoices, and what each project used" />
      <div className="p-4 md:p-6 space-y-4" data-testid="materials-page">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="inline-flex rounded-lg border border-[var(--border)] overflow-hidden" role="group" aria-label="Division">
            {DIVISIONS.map((d) => (
              <button key={d} onClick={() => setDivision(d)} aria-pressed={division === d} data-testid={`materials-div-${d}`}
                className={`px-3 py-2 text-sm ${division === d ? "bg-[var(--brand)] text-white" : "hover:bg-[var(--surface-hover)]"}`}>{d}</button>
            ))}
          </div>
          <div className="flex flex-wrap gap-2">
            {canUse && <button className="btn-ghost" onClick={() => setDialog("use")} data-testid="materials-use"><PackageMinus size={15} /> Record material used</button>}
            {canLoad && <button className="btn-primary" onClick={() => setDialog("invoice")} data-testid="materials-load"><FileUp size={15} /> Load vendor invoice</button>}
          </div>
        </div>

        <div className="grid grid-cols-2 md:grid-cols-4 gap-3">
          {[["Items", stock?.count ?? "…"], ["Running low", stock?.low ?? "…"],
            ...(showCost ? [["Stock value", inrFull(stock.value)], ["Used on projects", inrFull(usage?.total_cost || 0)]] : [])].map(([k, v]) => (
            <div key={k} className="rounded-xl border border-[var(--border)] bg-[var(--surface)] p-3">
              <div className="text-[11px] uppercase tracking-wide text-[var(--ink-3)]">{k}</div>
              <div className="text-base font-semibold font-mono">{v}</div>
            </div>
          ))}
        </div>

        <div className="rounded-xl border border-[var(--border)] bg-[var(--surface)]">
          <div className="flex gap-1 overflow-x-auto border-b border-[var(--border)] px-2" role="tablist">
            {TABS.map(([k, l]) => (
              <button key={k} role="tab" aria-selected={tab === k} onClick={() => setTab(k)} data-testid={`materials-tab-${k}`}
                className={`px-3 py-2.5 text-sm whitespace-nowrap border-b-2 -mb-px ${tab === k ? "border-[var(--brand)] text-[var(--brand)] font-medium" : "border-transparent text-[var(--ink-3)]"}`}>
                {l}{counts[k] != null && <span className="ml-1 text-xs opacity-70">{counts[k]}</span>}
              </button>
            ))}
          </div>
          <div className="p-3 sm:p-4 overflow-x-auto">
            {loading && !stock ? <Skeleton className="h-40 w-full" /> : tab === "stock" ? (
              !stock?.rows?.length ? (
                <EmptyState title={`No ${division} material in stock yet`}
                  tip="Load the partner's invoice with “Load vendor invoice”: each line becomes a stock item." />
              ) : (
                <table className="w-full text-sm min-w-[640px]" data-testid="materials-stock">
                  <thead className="text-[11px] uppercase tracking-wider text-[var(--ink-3)]">
                    <tr><th className="text-left py-1.5">Code</th><th className="text-left py-1.5">Material</th><th className="text-right py-1.5">On hand</th>
                      <th className="text-right py-1.5">Received</th><th className="text-right py-1.5">Used on projects</th>
                      {showCost && <><th className="text-right py-1.5">Cost / unit</th><th className="text-right py-1.5">Value</th></>}
                      <th className="text-left py-1.5 pl-3">Last in</th></tr>
                  </thead>
                  <tbody>
                    {stock.rows.map((r) => (
                      <tr key={r.id} className="border-t border-[var(--border-light)]">
                        <td className="py-1.5 font-mono text-xs"><Link to={`/inventory/${r.id}`} className="text-[var(--brand)]">{r.sku}</Link></td>
                        <td className="py-1.5">{r.name}{r.low && <span className="ml-2 text-[11px] text-[var(--danger)] inline-flex items-center gap-0.5"><AlertTriangle size={11} /> low</span>}</td>
                        <td className="py-1.5 text-right font-mono">{r.on_hand} {r.unit}</td>
                        <td className="py-1.5 text-right font-mono">{r.received}</td>
                        <td className="py-1.5 text-right font-mono">{r.used}</td>
                        {showCost && <><td className="py-1.5 text-right font-mono">{inrFull(r.unit_cost)}</td><td className="py-1.5 text-right font-mono">{inrFull(r.value)}</td></>}
                        <td className="py-1.5 pl-3">{r.last_received ? fmtDate(r.last_received) : "—"}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              )
            ) : tab === "invoices" ? (
              !receipts?.length ? (
                <EmptyState title="No invoices loaded yet" tip="“Load vendor invoice” reads the PDF; you check it before it goes into stock." />
              ) : (
                <table className="w-full text-sm min-w-[720px]" data-testid="materials-invoices">
                  <thead className="text-[11px] uppercase tracking-wider text-[var(--ink-3)]">
                    <tr><th className="text-left py-1.5">Receipt</th><th className="text-left py-1.5">Invoice</th><th className="text-left py-1.5">Date</th>
                      <th className="text-left py-1.5">Vendor</th><th className="text-left py-1.5">PO</th><th className="text-right py-1.5">Lines</th>
                      {showCost && <th className="text-right py-1.5">Value (before GST)</th>}<th className="text-left py-1.5 pl-3">By</th><th></th></tr>
                  </thead>
                  <tbody>
                    {receipts.map((r) => (
                      <tr key={r.id} className={`border-t border-[var(--border-light)] ${r.status === "Undone" ? "opacity-50 line-through" : ""}`}>
                        <td className="py-1.5 font-mono text-xs">{r.receipt_no}</td>
                        <td className="py-1.5">{r.invoice_no}</td>
                        <td className="py-1.5">{fmtDate(r.invoice_date)}</td>
                        <td className="py-1.5">{r.vendor_name || "—"}</td>
                        <td className="py-1.5">{r.po_no || "—"}</td>
                        <td className="py-1.5 text-right">{(r.lines || []).length}</td>
                        {showCost && <td className="py-1.5 text-right font-mono">{inrFull(r.subtotal)}</td>}
                        <td className="py-1.5 pl-3">{r.created_by}</td>
                        <td className="py-1.5 text-right whitespace-nowrap">
                          {r.document_id && (
                            <button className="btn-ghost text-xs" onClick={() => openFile(r.document_id)}><FileText size={13} /> PDF</button>
                          )}
                          {r.status !== "Undone" && canDo("inventory", "edit") && (
                            <button className="btn-ghost text-xs" onClick={() => undo(r)} data-testid={`materials-undo-${r.id}`}><Undo2 size={13} /> Undo</button>
                          )}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              )
            ) : (
              !usage?.rows?.length ? (
                <EmptyState title="Nothing used on projects yet" tip="“Record material used” takes it off the shelf and charges the project." />
              ) : (
                <div className="space-y-4">
                  {usage.by_project?.length > 0 && (
                    <div className="flex flex-wrap gap-2" data-testid="materials-by-project">
                      {usage.by_project.map((p) => (
                        <Link key={p.project_id} to={`/projects/${p.project_id}`} className="rounded-lg border border-[var(--border)] px-3 py-2 text-sm hover:bg-[var(--surface-hover)]">
                          <div className="font-medium">{p.project_no || "Project"}</div>
                          <div className="text-xs text-[var(--ink-3)]">{p.project_name} · <span className="font-mono">{inrFull(p.cost)}</span></div>
                        </Link>
                      ))}
                    </div>
                  )}
                  <table className="w-full text-sm min-w-[640px]" data-testid="materials-usage">
                    <thead className="text-[11px] uppercase tracking-wider text-[var(--ink-3)]">
                      <tr><th className="text-left py-1.5">Date</th><th className="text-left py-1.5">Project</th><th className="text-left py-1.5">Material</th>
                        <th className="text-right py-1.5">Qty</th>{showCost && <th className="text-right py-1.5">Cost</th>}<th className="text-left py-1.5 pl-3">By</th></tr>
                    </thead>
                    <tbody>
                      {usage.rows.map((r) => (
                        <tr key={r.id} className="border-t border-[var(--border-light)]">
                          <td className="py-1.5">{fmtDate(r.date)}</td>
                          <td className="py-1.5"><Link to={`/projects/${r.project_id}`} className="text-[var(--brand)]">{r.project_no || "Project"}</Link>
                            <span className="text-xs text-[var(--ink-3)] ml-1">{r.project_name}</span></td>
                          <td className="py-1.5">{r.type === "Return" ? "Brought back: " : ""}{r.name}</td>
                          <td className="py-1.5 text-right font-mono">{r.type === "Return" ? "−" : ""}{r.qty} {r.unit}</td>
                          {showCost && <td className="py-1.5 text-right font-mono">{inrFull(r.cost)}</td>}
                          <td className="py-1.5 pl-3">{r.by_user}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )
            )}
          </div>
        </div>
      </div>
      {dialog === "invoice" && <MaterialInvoiceDialog division={division} onClose={() => setDialog("")}
                                                      onDone={() => { setDialog(""); setTab("invoices"); load(); }} />}
      {dialog === "use" && <MaterialUseDialog division={division} onClose={() => setDialog("")}
                                              onDone={() => { setDialog(""); setTab("usage"); load(); }} />}
    </>
  );
}
