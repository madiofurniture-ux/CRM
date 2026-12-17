import { useEffect, useMemo, useState } from "react";
import { Link, useNavigate, useSearchParams } from "react-router-dom";
import { Factory, List, LayoutGrid, Wallet, FileSpreadsheet, ShieldCheck } from "lucide-react";
import Topbar from "@/components/Topbar";
import EmptyState from "@/components/EmptyState";
import StageBadge from "@/components/StageBadge";
import SortTh from "@/components/SortTh";
import ColumnFilters from "@/components/ColumnFilters";
import ListViewPicker from "@/components/ListViewPicker";
import VendorOrderForm from "@/components/vendorOrders/VendorOrderForm";
import { PayVendorDialog } from "@/components/vendorOrders/PaymentDialogs";
import ImportSheetDialog from "@/components/vendorOrders/ImportSheetDialog";
import AccessDialog from "@/components/vendorOrders/AccessDialog";
import useColumnFilters from "@/hooks/useColumnFilters";
import useTableSort from "@/hooks/useTableSort";
import useListViews, { viewIsDirty, recentRows } from "@/hooks/useListViews";
import usePersistedState from "@/hooks/usePersistedState";
import useWorkflow, { stageErrorMessage } from "@/hooks/useWorkflow";
import { usePrivacyMode } from "@/context/PrivacyModeContext";
import { useTenantConfig } from "@/context/TenantConfigContext";
import { useAuth } from "@/context/AuthContext";
import api from "@/lib/api";
import { inrFull, fmtDate } from "@/lib/format";
import { toast } from "sonner";
import {
  STATUSES, CLOSED, NOT_OWED, SETTLEMENT, SETTLEMENT_TONE, MASK, money, pct, deliveryNote, isLate, summarize, vendorLabel,
} from "@/lib/vendorOrders";

const MO_COLUMNS = [
  { key: "order_code", label: "Order no", type: "text" },
  { key: "vendor_code", label: "Vendor", type: "select" },
  { key: "site_location", label: "Site", type: "text" },
  { key: "client_name", label: "Client", type: "text" },
  { key: "description", label: "Description", type: "text" },
  { key: "status", label: "Status", type: "select" },
  { key: "settlement_status", label: "Settlement", type: "select" },
  { key: "final_total", label: "Final total", type: "number" },
  { key: "date", label: "Date", type: "date" },
  { key: "promised_date", label: "Promised", type: "date" },
  { key: "quote_no", label: "Quote no", type: "text" },
  { key: "by_user", label: "Raised by", type: "select" },
];

// Lightning list views (docs/LIST_VIEWS.md): the last one is the first-visit default.
const VIEWS = [
  { id: "recent", scope: "recent", label: "Recently viewed" },
  { id: "open", scope: "open", label: "Open orders" },
  { id: "to_pay", scope: "to_pay", label: "Vendor dues" },
  { id: "late", scope: "late", label: "Late deliveries" },
  { id: "all", scope: "all", label: "All vendor orders" },
];
const VIEW_EMPTY = {
  recent: "Orders you open show up here, the latest first.",
  to_pay: "Nothing is owed to vendors on these orders.",
  late: "No order is past its promised delivery date.",
};
const MO_SORT = { order_code: { first: "desc" }, final_total: { first: "desc" }, total_balance_due: { first: "desc" }, date: { first: "desc" } };

export default function ManufacturerOrders() {
  const nav = useNavigate();
  const { isOtherHidden, requestUnlock } = usePrivacyMode();
  const { divisions } = useTenantConfig();
  const { canDo, user } = useAuth();
  const isAdmin = user?.role === "admin";
  const canCreate = canDo("vendor-orders", "create");
  const canEdit = canDo("vendor-orders", "edit");
  const wf = useWorkflow("vendor_order", STATUSES);
  const lv = useListViews("manufacturer_orders", VIEWS);
  const scope = lv.current.scope || "all";
  const [params, setParams] = useSearchParams();

  const [rows, setRows] = useState([]);
  const [loading, setLoading] = useState(true);
  const [fDivision, setFDivision] = usePersistedState("vo.division", "All");
  const [search, setSearch] = useState("");
  const [board, setBoard] = usePersistedState("vo.board", false);
  const [showSummary, setShowSummary] = usePersistedState("vo.summary", true);
  const cf = useColumnFilters("manufacturer-orders", MO_COLUMNS);
  const [form, setForm] = useState(null);           // {} = new, an order = edit
  const [paying, setPaying] = useState(false);
  const [importing, setImporting] = useState(false);
  const [access, setAccess] = useState(false);
  const [dragId, setDragId] = useState(null);

  const load = () => {
    setLoading(true);
    const qs = new URLSearchParams({ mask_other: String(isOtherHidden) });
    if (fDivision !== "All") qs.set("division", fDivision);
    api.get(`/manufacturer-orders?${qs}`, { skipCache: true })
      .then(({ data }) => setRows(Array.isArray(data) ? data : []))
      .catch(() => setRows([]))
      .finally(() => setLoading(false));
  };
  useEffect(load, [isOtherHidden, fDivision]); // eslint-disable-line react-hooks/exhaustive-deps

  // /manufacturer-orders?new=1 and ?edit=<id> (from the record page) open the form.
  useEffect(() => {
    if (params.get("new")) { setForm({}); params.delete("new"); setParams(params, { replace: true }); }
    const id = params.get("edit");
    if (id && rows.length) {
      const o = rows.find((r) => r.id === id);
      if (o) setForm(o);
      params.delete("edit"); setParams(params, { replace: true });
    }
  }, [params, rows]); // eslint-disable-line react-hooks/exhaustive-deps

  const recentIds = lv.recentIds;
  const scoped = useMemo(() => {
    if (scope === "recent") return recentRows(rows, recentIds);
    if (scope === "open") return rows.filter((r) => !CLOSED.has(r.status) && r.status !== "Delivered");
    if (scope === "to_pay") return rows.filter((r) => !NOT_OWED.has(r.status) && (r.total_balance_due == null || r.total_balance_due > 0));
    if (scope === "late") return rows.filter(isLate);
    return rows;
  }, [rows, scope, recentIds]);
  const filtered = useMemo(() => {
    const q = search.trim().toLowerCase();
    return cf.apply(scoped.filter((r) => !q || [r.order_code, r.site_location, r.client_name, r.description, r.quote_no,
      r.vendor_name, r.vendor_code, r.import_ref].some((v) => String(v || "").toLowerCase().includes(q))));
  }, [scoped, search, cf]);
  const sorter = useTableSort("mo", MO_SORT);
  const sorted = useMemo(() => sorter.apply(filtered), [sorter, filtered]);
  const sum = useMemo(() => summarize(filtered), [filtered]);

  const viewFilters = { scope, division: fDivision, columns: cf.values };
  const layout = board ? "board" : "table";
  const dirty = viewIsDirty(lv.current, viewFilters, layout);
  const applyView = (v) => {
    const builtin = VIEWS.some((b) => b.id === v.id);
    const f = builtin ? {} : (v.filters || {});
    setFDivision(f.division || "All");
    cf.setValues(f.columns || {});
    if (!builtin) setBoard((v.layout || "table") === "board");
  };
  const { toApply, applied } = lv;
  useEffect(() => { if (toApply) { applyView(toApply); applied(); } }, [toApply]); // eslint-disable-line react-hooks/exhaustive-deps

  const vendorChoices = useMemo(() => {
    const m = new Map();
    rows.filter((r) => !NOT_OWED.has(r.status)).forEach((r) => {
      if (!m.has(r.vendor_id)) m.set(r.vendor_id, { id: r.vendor_id, label: vendorLabel(r), sub: r.vendor_code });
    });
    return [...m.values()];
  }, [rows]);

  const moveStage = async (o, status) => {
    if (!canEdit || o.status === status) return;
    try {
      await api.put(`/manufacturer-orders/${o.id}?mask_other=${isOtherHidden}`, { status });
      toast.success(`${o.order_code}: ${status}`);
      load();
    } catch (e) { toast.error(stageErrorMessage(e)); }
  };
  const boardStages = wf.labels.length ? wf.labels : STATUSES;

  return (
    <>
      <Topbar
        title="Vendor Orders"
        subtitle={`${filtered.length} of ${rows.length} orders`}
        onAdd={canCreate ? () => setForm({}) : undefined}
        addLabel="New Order"
        actions={
          <>
            {canEdit && <button type="button" className="lx-btn" onClick={() => setPaying(true)} data-testid="vo-pay-vendor"><Wallet size={14} /> Pay vendor</button>}
            {isAdmin && <button type="button" className="lx-btn" onClick={() => setImporting(true)} data-testid="vo-import"><FileSpreadsheet size={14} /> Load tracking sheet</button>}
            {isAdmin && <button type="button" className="lx-btn" onClick={() => setAccess(true)} title="Who sees Vendor Orders" data-testid="vo-access"><ShieldCheck size={14} /> Access</button>}
          </>
        }
      />

      <div className="p-3 sm:p-6 space-y-4" data-testid="manufacturer-orders-page">
        <div className="flex items-end justify-between gap-3">
          <ListViewPicker objectLabel="Vendor Orders" lv={lv} builtins={VIEWS} filters={viewFilters} layout={layout}
            dirty={dirty} onApply={applyView} canShare={isAdmin} testid="vo-list-view" />
          <div className="flex items-center gap-1 shrink-0 bg-[var(--color-surface-muted)] rounded-lg p-1">
            <button type="button" onClick={() => setBoard(false)} title="Table" aria-pressed={!board} data-testid="vo-view-table"
              className={`p-1.5 rounded-md ${!board ? "bg-[var(--color-surface)] shadow-sm" : "text-[var(--color-text-muted)]"}`}><List size={15} /></button>
            <button type="button" onClick={() => setBoard(true)} title="Board by status" aria-pressed={board} data-testid="vo-view-board"
              className={`p-1.5 rounded-md ${board ? "bg-[var(--color-surface)] shadow-sm" : "text-[var(--color-text-muted)]"}`}><LayoutGrid size={15} /></button>
          </div>
        </div>

        <Summary sum={sum} show={showSummary} onToggle={() => setShowSummary(!showSummary)} onUnlock={requestUnlock} />

        <div className="flex flex-wrap gap-2 items-center">
          <input placeholder="Search order, site, client, quote…" value={search} onChange={(e) => setSearch(e.target.value)}
            className="px-3 py-2 rounded-lg bg-[var(--surface)] border border-[var(--border)] text-sm w-full sm:w-72" data-testid="vo-search" />
          <select value={fDivision} onChange={(e) => setFDivision(e.target.value)} aria-label="Division" data-testid="mo-filter-division"
            className="px-3 py-2 rounded-lg bg-[var(--surface)] border border-[var(--border)] text-sm">
            <option value="All">All divisions</option>
            {divisions.map((d) => <option key={d.id} value={d.slug}>{d.name}</option>)}
          </select>
          <ColumnFilters filters={cf} rows={rows} shown={filtered.length} testid="mo-filters" />
        </div>

        {board ? (
          <div className="flex gap-3 overflow-x-auto pb-2" data-testid="vo-board">
            {boardStages.map((s) => {
              const col = sorted.filter((o) => o.status === s);
              return (
                <div key={s} className="w-64 shrink-0 rounded-xl bg-[var(--surface-2)] p-2"
                  onDragOver={(e) => canEdit && e.preventDefault()}
                  onDrop={() => { const o = rows.find((x) => x.id === dragId); setDragId(null); if (o) moveStage(o, s); }}
                  data-testid={`vo-board-${s}`}>
                  <div className="text-xs font-semibold px-1 pb-2 flex justify-between"><span>{s}</span><span className="text-[var(--ink-3)]">{col.length}</span></div>
                  <div className="space-y-2">
                    {col.map((o) => (
                      <div key={o.id} draggable={canEdit} onDragStart={() => setDragId(o.id)}
                        className="rounded-lg bg-white border p-2 text-sm cursor-pointer hover:border-[var(--brand)]"
                        onClick={() => nav(`/manufacturer-orders/${o.id}`)}>
                        <div className="flex justify-between gap-2"><span className="font-mono text-xs font-semibold">{o.order_code}</span><Settle o={o} /></div>
                        <div className="font-medium truncate">{o.site_location || o.description}</div>
                        <div className="text-xs text-[var(--ink-3)] truncate">{vendorLabel(o)}{o.client_name ? ` · ${o.client_name}` : ""}</div>
                        <div className="text-xs mt-1 flex justify-between"><span className="font-mono">{money(o.final_total)}</span>
                          {o.total_balance_due ? <span className="text-[var(--danger)]">due {money(o.total_balance_due)}</span> : null}</div>
                        {canEdit && (
                          // Touch screens can't drag a card between columns: a Move to list does the same (Salesforce mobile Kanban).
                          <select className="touch-only mt-2 w-full min-h-[36px] px-2 rounded-md border border-[var(--border)] bg-white text-xs"
                                  value={s} aria-label={`Move ${o.order_code} to`} data-testid={`vo-move-${o.id}`}
                                  onClick={(e) => e.stopPropagation()}
                                  onChange={(e) => { e.stopPropagation(); if (e.target.value !== s) moveStage(o, e.target.value); }}>
                            {boardStages.map((st) => <option key={st} value={st}>{st === s ? `In ${st}` : `Move to ${st}`}</option>)}
                          </select>
                        )}
                      </div>
                    ))}
                  </div>
                </div>
              );
            })}
          </div>
        ) : (
          <div className="bg-[var(--surface)] border border-[var(--border)] rounded-2xl overflow-hidden">
            <div className="overflow-x-auto">
              <table className="w-full text-sm" data-testid="vo-table">
                <thead className="bg-[var(--surface-2)]">
                  <tr className="text-[11px] uppercase tracking-wider text-[var(--ink-3)]">
                    <th className="px-3 py-2.5 w-12" aria-label="Picture" />
                    <SortTh sorter={sorter} k="order_code" className="text-left font-semibold px-3 py-2.5">Order</SortTh>
                    <SortTh sorter={sorter} k="vendor_code" className="text-left font-semibold px-3 py-2.5">Vendor</SortTh>
                    <SortTh sorter={sorter} k="site_location" className="text-left font-semibold px-3 py-2.5">Site / client</SortTh>
                    <th className="text-left font-semibold px-3 py-2.5">Project / description</th>
                    <SortTh sorter={sorter} k="actual_amount" right className="text-right font-semibold px-3 py-2.5">Actual</SortTh>
                    <SortTh sorter={sorter} k="final_total" right className="text-right font-semibold px-3 py-2.5">Final total</SortTh>
                    <th className="text-right font-semibold px-3 py-2.5">Cash due</th>
                    <th className="text-right font-semibold px-3 py-2.5">BT due</th>
                    <SortTh sorter={sorter} k="status" className="text-left font-semibold px-3 py-2.5">Status</SortTh>
                    <SortTh sorter={sorter} k="settlement_status" className="text-left font-semibold px-3 py-2.5">Settlement</SortTh>
                    <th className="text-left font-semibold px-3 py-2.5">Quote no</th>
                  </tr>
                </thead>
                <tbody>
                  {!loading && sorted.map((o) => {
                    const dn = deliveryNote(o);
                    return (
                      <tr key={o.id} className="border-t border-[var(--border-light)] hover:bg-[var(--surface-2)]/50" data-testid={`mo-${o.id}`}>
                        <td className="px-3 py-2">
                          {o.image_url
                            ? <img src={o.image_url} alt="" loading="lazy" className="w-9 h-9 rounded-lg object-cover border" />
                            : <div className="w-9 h-9 rounded-lg bg-[var(--surface-2)] flex items-center justify-center text-[var(--ink-3)]"><Factory size={14} /></div>}
                        </td>
                        <td className="px-3 py-2 whitespace-nowrap">
                          <Link to={`/manufacturer-orders/${o.id}`} className="font-mono text-xs font-semibold text-[var(--color-primary)] hover:underline" data-testid={`mo-open-${o.id}`}>{o.order_code}</Link>
                          <div className="text-[10px] text-[var(--ink-3)]">{fmtDate(o.date)}{o.import_ref ? ` · ${o.import_ref}` : ""}</div>
                        </td>
                        <td className="px-3 py-2">{vendorLabel(o)}<div className="text-[10px] text-[var(--ink-3)]">{o.division}</div></td>
                        <td className="px-3 py-2">{o.site_location || "—"}<div className="text-[11px] text-[var(--ink-3)]">{o.client_name}</div></td>
                        <td className="px-3 py-2 max-w-[14rem]"><div className="truncate">{o.description || "—"}</div>
                          {dn && <div className={`text-[10px] ${dn.late ? "text-[var(--danger)] font-semibold" : "text-[var(--ink-3)]"}`} data-testid={`mo-delivery-${o.id}`}>{dn.text}{dn.late ? " · late" : ""}</div>}</td>
                        <td className="px-3 py-2 text-right font-mono">{inrFull(o.actual_amount)}</td>
                        <td className="px-3 py-2 text-right font-mono font-semibold">{money(o.final_total)}</td>
                        <td className="px-3 py-2 text-right font-mono" data-testid={`mo-other-due-${o.id}`}>
                          {o.other_due == null ? <button onClick={requestUnlock} className="text-[var(--ink-3)]" title="Hidden by privacy mode">{MASK}</button> : inrFull(o.other_due)}
                        </td>
                        <td className="px-3 py-2 text-right font-mono">{money(o.bank_due)}</td>
                        <td className="px-3 py-2"><StageBadge stage={o.status} /></td>
                        <td className="px-3 py-2"><Settle o={o} /></td>
                        <td className="px-3 py-2 text-xs whitespace-nowrap">{o.quote_no || "—"}</td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
              {!loading && filtered.length === 0 && (
                <EmptyState icon={Factory} title={rows.length ? "No orders in this view" : "No vendor orders yet"}
                  hint={VIEW_EMPTY[scope] || (isAdmin ? "Add an order, or load your tracking sheet with Load tracking sheet." : "Add an order to track production and what is owed to the vendor.")} />
              )}
            </div>
          </div>
        )}
      </div>

      {form && <VendorOrderForm order={form.id ? form : null} onClose={() => setForm(null)}
        defaultDivision={fDivision !== "All" ? fDivision : ""}
        onSaved={(o) => { setForm(null); load(); if (!form.id && o?.id) nav(`/manufacturer-orders/${o.id}`); }} />}
      {paying && <PayVendorDialog vendors={vendorChoices} masked={isOtherHidden} onClose={() => setPaying(false)} onDone={() => { setPaying(false); load(); }} />}
      {importing && <ImportSheetDialog onClose={() => setImporting(false)} onDone={load} />}
      {access && <AccessDialog onClose={() => setAccess(false)} />}
    </>
  );
}

function Settle({ o }) {
  if (o.settlement_status == null) return <span className="text-[var(--ink-3)] text-xs">{MASK}</span>;
  if (!o.settlement_status) return null;
  return <span className={`text-[10px] font-semibold px-1.5 py-0.5 rounded whitespace-nowrap ${SETTLEMENT_TONE[o.settlement_status] || ""}`}>{o.settlement_status}</span>;
}

/** The tracking sheet's Dashboard over the orders in view: billed, paid, outstanding, % collected, by vendor, by status. */
function Summary({ sum, show, onToggle, onUnlock }) {
  const m = (v) => (sum.masked ? MASK : inrFull(v));
  return (
    <section className="rounded-2xl border border-[var(--border)] bg-[var(--surface)]" data-testid="vo-summary">
      <div className="grid grid-cols-2 sm:grid-cols-5 gap-px bg-[var(--border-light)] rounded-t-2xl overflow-hidden">
        {[["Billed (final)", m(sum.billed), "vo-sum-billed"], ["Paid to vendors", m(sum.paid), "vo-sum-paid"],
          ["Outstanding", m(sum.due), "vo-sum-due"], ["% settled", sum.masked ? MASK : pct(sum.collected), "vo-sum-pct"],
          ["Orders", sum.orders, "vo-sum-orders"]].map(([k, v, id]) => (
          <div key={k} className="bg-[var(--surface)] px-4 py-3" data-testid={id}>
            <div className="text-[11px] uppercase tracking-wider text-[var(--ink-3)]">{k}</div>
            <div className="text-lg font-semibold font-mono">{v}</div>
          </div>
        ))}
      </div>
      <div className="px-4 py-2 flex items-center gap-3 text-xs">
        <button type="button" onClick={onToggle} className="text-[var(--color-primary)] hover:underline" data-testid="vo-summary-toggle">{show ? "Hide breakdown" : "Show breakdown"}</button>
        {sum.masked && <button type="button" onClick={onUnlock} className="text-blue-600 underline">unlock amounts</button>}
        <span className="text-[var(--ink-3)]">Quoted and cancelled orders are left out of the money.</span>
      </div>
      {show && (
        <div className="grid lg:grid-cols-3 gap-4 px-4 pb-4 text-sm">
          <div className="lg:col-span-2 overflow-x-auto min-w-0">
            <h3 className="rec-section-title">By vendor</h3>
            <table className="w-full" data-testid="vo-by-vendor">
              <thead className="text-[11px] text-[var(--ink-3)]"><tr>{["Vendor", "Orders", "Billed", "Cash due", "BT due", "Paid", "Outstanding"].map((h, i) => <th key={h} className={`py-1 ${i ? "text-right" : "text-left"}`}>{h}</th>)}</tr></thead>
              <tbody>
                {sum.byVendor.map((v) => (
                  <tr key={v.vendor} className="border-t border-[var(--border-light)]">
                    <td className="py-1">{v.vendor}</td><td className="py-1 text-right">{v.orders}</td><td className="py-1 text-right font-mono">{m(v.billed)}</td>
                    <td className="py-1 text-right font-mono">{m(v.cash)}</td><td className="py-1 text-right font-mono">{m(v.bt)}</td>
                    <td className="py-1 text-right font-mono">{m(v.paid)}</td><td className="py-1 text-right font-mono font-semibold">{m(v.due)}</td>
                  </tr>
                ))}
                {!sum.byVendor.length && <tr><td colSpan={7} className="py-2 text-[var(--ink-3)]">No billed orders in view.</td></tr>}
              </tbody>
            </table>
          </div>
          <div className="space-y-3">
            <div>
              <h3 className="rec-section-title">By status</h3>
              <ul className="space-y-0.5" data-testid="vo-by-status">
                {sum.byStatus.filter((s) => s.orders).map((s) => (
                  <li key={s.status} className="flex justify-between"><span>{s.status}</span><span className="text-[var(--ink-3)]">{s.orders} · <span className="font-mono">{sum.masked ? MASK : inrFull(s.value)}</span></span></li>
                ))}
              </ul>
            </div>
            <div>
              <h3 className="rec-section-title">By settlement</h3>
              <ul className="flex flex-wrap gap-1.5" data-testid="vo-by-settlement">
                {SETTLEMENT.map((s) => {
                  const n = sum.bySettlement.find((x) => x.status === s)?.orders || 0;
                  return <li key={s} className={`text-[11px] px-2 py-0.5 rounded ${SETTLEMENT_TONE[s]}`}>{s} {sum.masked ? "" : n}</li>;
                })}
              </ul>
            </div>
          </div>
        </div>
      )}
    </section>
  );
}
