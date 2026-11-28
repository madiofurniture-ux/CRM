import { useEffect, useMemo, useState } from "react";
import { Link, useNavigate, useSearchParams } from "react-router-dom";
import { ClipboardList } from "lucide-react";
import Topbar from "@/components/Topbar";
import EmptyState from "@/components/EmptyState";
import SortTh from "@/components/SortTh";
import RequestForm from "@/components/procurement/RequestForm";
import useTableSort from "@/hooks/useTableSort";
import usePersistedState from "@/hooks/usePersistedState";
import { useAuth } from "@/context/AuthContext";
import api from "@/lib/api";
import { fmtDate, inrFull, todayIST } from "@/lib/format";
import { REQUEST_TONE, OPEN_REQUEST, StatusPill } from "@/lib/procurement";

// Views, as Lightning list views: what's waiting first.
const VIEWS = [
  { id: "open", label: "Open requests", test: (r) => OPEN_REQUEST.has(r.status) },
  { id: "waiting", label: "Waiting on vendors", test: (r) => r.status === "Sent" },
  { id: "decide", label: "Ready to decide", test: (r) => r.status === "Quotes in" },
  { id: "overdue", label: "Past reply date", test: (r) => OPEN_REQUEST.has(r.status) && r.respond_by && r.respond_by < todayIST() },
  { id: "awarded", label: "Awarded", test: (r) => r.status === "Awarded" },
  { id: "closed", label: "Closed", test: (r) => r.status === "Closed" },
  { id: "all", label: "All requests", test: () => true },
];
const SORT = { rfq_no: { first: "desc" }, date: { first: "desc" }, respond_by: { first: "asc" }, lowest_total: { first: "asc" } };

/** Procurement (docs/VENDOR_RFQ.md): quotation requests to vendors. One request asks several vendors; their quotes
 * are compared on the request's page and only the chosen one becomes a vendor order. `?new=1&quote_id=…|lead_id=…`
 * opens a new request for that quotation or lead (the quotation and lead pages link here). */
export default function Procurement() {
  const nav = useNavigate();
  const { canDo, canSeeCost } = useAuth();
  const canCreate = canDo("vendor-orders", "create");
  const [params, setParams] = useSearchParams();
  const [rows, setRows] = useState([]);
  const [loading, setLoading] = useState(true);
  const [view, setView] = usePersistedState("rfq.view", "open");
  const [search, setSearch] = useState("");
  const [form, setForm] = useState(null);

  const load = () => {
    setLoading(true);
    return api.get("/vendor-rfqs", { skipCache: true }).then(({ data }) => setRows(Array.isArray(data) ? data : []))
      .catch(() => setRows([])).finally(() => setLoading(false));
  };
  useEffect(() => { load(); }, []);
  useEffect(() => {
    if (params.get("new") && canCreate) {
      setForm({ quote_id: params.get("quote_id") || "", lead_id: params.get("lead_id") || "", project_id: params.get("project_id") || "" });
      const next = new URLSearchParams(params);
      ["new", "quote_id", "lead_id", "project_id"].forEach((k) => next.delete(k));
      setParams(next, { replace: true });
    }
  }, [params, canCreate, setParams]);

  const current = VIEWS.find((v) => v.id === view) || VIEWS[0];
  const counts = useMemo(() => Object.fromEntries(VIEWS.map((v) => [v.id, rows.filter(v.test).length])), [rows]);
  const filtered = useMemo(() => {
    const s = search.trim().toLowerCase();
    return rows.filter(current.test).filter((r) => !s || [r.rfq_no, r.title, r.client_name, r.site_location, r.division,
      ...(r.responses || []).flatMap((x) => [x.vendor_code, x.vendor_name])].join(" ").toLowerCase().includes(s));
  }, [rows, current, search]);
  const sorter = useTableSort("rfq", SORT);
  const sorted = useMemo(() => sorter.apply(filtered), [sorter, filtered]);

  return (
    <>
      <Topbar title="Procurement" subtitle={`${filtered.length} of ${rows.length} quotation requests`}
        onAdd={canCreate ? () => setForm({}) : undefined} addLabel="New Request" />
      <div className="p-3 sm:p-6 space-y-4" data-testid="procurement-page">
        <p className="text-sm text-[var(--ink-2)] max-w-3xl">
          Ask vendors to quote, compare what comes back, and choose one. Only the chosen quote becomes a{" "}
          <Link to="/manufacturer-orders" className="text-[var(--color-primary)] hover:underline">vendor order</Link>; the others stay on the request as Lost, Expired or Declined.
        {canSeeCost && (
            <> Doors &amp; Windows rate cards from manufacturers are under{" "}
              <Link to="/procurement/price-lists" className="text-[var(--color-primary)] hover:underline" data-testid="procurement-price-lists">Manufacturer price lists</Link>.</>
          )}
        </p>
        <div className="flex flex-wrap items-center gap-2">
          <div className="flex gap-1 overflow-x-auto max-w-full bg-[var(--surface-2)] rounded-lg p-0.5" role="tablist" aria-label="List views">
            {VIEWS.map((v) => (
              <button key={v.id} type="button" role="tab" aria-selected={v.id === current.id} onClick={() => setView(v.id)} data-testid={`rfq-view-${v.id}`}
                className={`px-3 py-1.5 text-sm rounded-md whitespace-nowrap ${v.id === current.id ? "bg-white shadow-sm font-medium" : "text-[var(--ink-2)]"}`}>
                {v.label} <span className="text-[11px] text-[var(--ink-3)]">{counts[v.id]}</span>
              </button>
            ))}
          </div>
          <input value={search} onChange={(e) => setSearch(e.target.value)} placeholder="Search request, client, vendor…" aria-label="Search requests"
            className="ml-auto w-full sm:w-64 px-3 py-2 rounded-lg border border-[var(--border)] bg-white text-sm" data-testid="rfq-search" />
        </div>

        {!loading && sorted.length === 0 ? (
          <EmptyState icon={ClipboardList} title={rows.length ? "No requests in this view" : "No quotation requests yet"}
            hint={rows.length ? "Try another view." : "Start one from a customer quotation (Request vendor quotes), or press New Request."} />
        ) : (
          <div className="bg-[var(--surface)] border border-[var(--border)] rounded-2xl overflow-hidden">
            <div className="overflow-x-auto">
              <table className="w-full text-sm" data-testid="rfq-table">
                <thead className="bg-[var(--surface-2)]">
                  <tr className="text-[11px] uppercase tracking-wider text-[var(--ink-3)]">
                    <SortTh sorter={sorter} k="rfq_no" className="text-left font-semibold px-3 py-2.5">Request</SortTh>
                    <SortTh sorter={sorter} k="title" className="text-left font-semibold px-3 py-2.5">Title / client</SortTh>
                    <SortTh sorter={sorter} k="status" className="text-left font-semibold px-3 py-2.5">Status</SortTh>
                    <th className="text-left font-semibold px-3 py-2.5">Vendors</th>
                    <SortTh sorter={sorter} k="lowest_total" right className="text-right font-semibold px-3 py-2.5">Lowest / chosen</SortTh>
                    <SortTh sorter={sorter} k="respond_by" className="text-left font-semibold px-3 py-2.5">Quotes by</SortTh>
                  </tr>
                </thead>
                <tbody>
                  {sorted.map((r) => {
                    const late = OPEN_REQUEST.has(r.status) && r.respond_by && r.respond_by < todayIST();
                    const best = r.status === "Awarded" ? r.awarded_total : r.lowest_total;
                    return (
                      <tr key={r.id} className="border-t border-[var(--border-light)] hover:bg-[var(--surface-2)]/50 cursor-pointer" onClick={() => nav(`/procurement/${r.id}`)} data-testid={`rfq-row-${r.rfq_no}`}>
                        <td className="px-3 py-2 whitespace-nowrap">
                          <Link to={`/procurement/${r.id}`} onClick={(e) => e.stopPropagation()} className="font-mono text-xs font-semibold text-[var(--color-primary)] hover:underline">{r.rfq_no}</Link>
                          <div className="text-[10px] text-[var(--ink-3)]">{fmtDate(r.date)}{r.division ? ` · ${r.division}` : ""}</div>
                        </td>
                        <td className="px-3 py-2 max-w-[18rem]"><div className="truncate font-medium">{r.title}</div><div className="text-[11px] text-[var(--ink-3)] truncate">{[r.client_name, r.site_location].filter(Boolean).join(" · ")}</div></td>
                        <td className="px-3 py-2"><StatusPill status={r.status} tone={REQUEST_TONE} /></td>
                        <td className="px-3 py-2 text-xs">{r.quotes_in} of {r.vendors_asked} quoted{r.awarded_vendor_code ? <div className="text-[var(--ink-3)]">Chosen: {r.awarded_vendor_code}</div> : null}</td>
                        <td className="px-3 py-2 text-right font-mono">{best != null ? inrFull(best) : "—"}</td>
                        <td className={`px-3 py-2 whitespace-nowrap ${late ? "text-[var(--danger)] font-semibold" : ""}`}>{fmtDate(r.respond_by) || "—"}</td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          </div>
        )}
      </div>
      {form && <RequestForm preset={form} onClose={() => setForm(null)} onSaved={(d) => { setForm(null); nav(`/procurement/${d.id}`); }} />}
    </>
  );
}
