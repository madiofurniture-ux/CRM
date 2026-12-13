import { useEffect, useState, useMemo } from "react";
import usePersistedState from "@/hooks/usePersistedState";
import Topbar from "@/components/Topbar";
import SectionTabs from "@/components/SectionTabs";
import JourneyDrawer from "@/components/JourneyDrawer";
import CustomerOverviewDrawer from "@/components/CustomerOverviewDrawer";
import { Link, useSearchParams } from "react-router-dom";
import SortTh from "@/components/SortTh";
import useTableSort from "@/hooks/useTableSort";
import ColumnFilters from "@/components/ColumnFilters";
import useColumnFilters from "@/hooks/useColumnFilters";
import StarRating from "@/components/StarRating";
import CustomFieldInput from "@/components/CustomFieldInput";
import CsvImportModal from "@/components/CsvImportModal";
import EmptyState from "@/components/EmptyState";
import ErrorState from "@/components/ErrorState";
import { useAuth } from "@/context/AuthContext";
import { Skeleton } from "@/components/ui/skeleton";
import useCustomFields from "@/hooks/useCustomFields";
import api from "@/lib/api";
import { inrFull, fmtDate, todayIST } from "@/lib/format";
import { toast } from "sonner";
import { X, Pencil, Phone, MessageCircle, Contact, Download, Upload, List, LayoutGrid } from "lucide-react";
import ListViewPicker from "@/components/ListViewPicker";
import useListViews, { viewIsDirty, recentRows } from "@/hooks/useListViews";
import useWorkflow, { stageErrorMessage } from "@/hooks/useWorkflow";
import FormDialog from "@/components/forms/FormDialog";
import { waNumber } from "@/components/products/productText";
import { telHref, displayPhone, validatePhoneForCountry, phoneMatches } from "@/lib/phone";
import PhoneField from "@/components/PhoneField";
import BulkChangeToArchitectDialog from "@/components/BulkChangeToArchitectDialog";

const waLink = (phone, text = "", code = "+91") => {
  const ph = waNumber(phone, code);
  return ph ? `https://wa.me/${ph}?text=${encodeURIComponent(text)}` : null;
};

const emptyForm = {
  name: "", phone: "", phone_country_code: "+91", email: "", address: "", gstin: "", division: "Furniture",
  gender: "", confidence_level: "", maps_url: "", lat: "", lng: "",
  alt_contact_name: "", alt_phone: "", team_id: "", custom_fields: {},
};

const COLUMNS = [
  { key: "name", label: "Name", type: "text" },
  { key: "phone", label: "Phone", type: "text" },
  { key: "code", label: "Customer no.", type: "text" },
  { key: "company", label: "Company", type: "text" },
  { key: "email", label: "Email", type: "text" },
  { key: "stage", label: "Stage", type: "select" },
  { key: "division", label: "Division", type: "select" },
  { key: "source", label: "Source", type: "select" },
  { key: "customer_since", label: "Customer since", type: "date" },
  { key: "created_at", label: "Added", type: "date" },
  { key: "lifetime_value", label: "Lifetime value", type: "number" },
  { key: "balance", label: "Balance", type: "number" },
];

// Lightning's standard list views (docs/LIST_VIEWS.md). Customers have no owner, so there is no "My customers":
// "Open" leaves out the closed (terminal, not won) stages — Dormant by default. The last one is the fallback.
const CUSTOMER_VIEWS = [
  { id: "recent", scope: "recent", label: "Recently viewed" },
  { id: "open", scope: "open", label: "Open customers" },
  { id: "balance_due", scope: "balance_due", label: "Balance due" },
  { id: "all", scope: "all", label: "All customers" },
];
const VIEW_EMPTY_HINT = {
  recent: "Customers you open show up here, the latest first.",
  balance_due: "No customer owes a balance right now.",
};
const CUSTOMER_STAGES = ["Prospect", "Active", "Dormant"];
// Mass "Change to architect" (docs/CONTACTS.md "Customer → architect"): only customers not changed yet can be ticked.
const tickable = (c) => c.record_type !== "architect";

// Heading clicks (useTableSort): dates, numbers and amounts start newest / biggest first.
const CUSTOMERS_SORT = { code: { first: "desc" }, customer_since: { first: "desc" }, lifetime_value: { first: "desc" }, balance: { first: "desc" } };

export default function Customers() {
  const [rows, setRows] = useState([]);
  const [loading, setLoading] = useState(true);
  const [search, setSearch] = useState("");
  const [fStage, setFStage] = usePersistedState("customers.stage", "All");
  const [jny, setJny] = useState(null);
  const [searchParams, setSearchParams] = useSearchParams();
  const overviewId = searchParams.get("open");
  const closeOverview = () => { searchParams.delete("open"); setSearchParams(searchParams, { replace: true }); };
  const [editing, setEditing] = useState(null);   // existing customer being edited, or null
  const [show, setShow] = useState(false);
  const [quickAdd, setQuickAdd] = useState(false);       // configurable Quick Add (forms engine)
  const [detailCustomer, setDetailCustomer] = useState(null);   // configurable Detailed Edit
  const [form, setForm] = useState(emptyForm);
  const [saving, setSaving] = useState(false);
  const [teams, setTeams] = useState([]);
  const { defs: customFieldDefs } = useCustomFields("customer");
  const [customFilters, setCustomFilters] = useState({});
  const [showImport, setShowImport] = useState(false);
  const { canDo, user } = useAuth();
  const lv = useListViews("customers", CUSTOMER_VIEWS);
  const scope = lv.current.scope || "all";
  const cw = useWorkflow("customer", CUSTOMER_STAGES);
  const [boardView, setBoardView] = usePersistedState("customers.boardView", false);
  const [dragId, setDragId] = useState(null);
  const canCreate = canDo("customers", "create");
  const canEdit = canDo("customers", "edit");
  const [loadError, setLoadError] = useState(null);
  const cf = useColumnFilters("customers", COLUMNS);
  const applyColumns = cf.apply;

  const load = async () => {
    setLoading(true);
    setLoadError(null);
    try {
      const { data } = await api.get("/customers");
      setRows(data);
    } catch (e) {
      setLoadError(e?.response?.status === 401 || e?.response?.status === 403 ? "unauthorized" : "error");
    } finally { setLoading(false); }
  };
  const updateStage = async (c, stage) => {
    try {
      // Only the stage: the row on screen may be older than the record, and a full PUT would write its old fields back.
      await api.put(`/customers/${c.id}`, { stage });
      setRows((p) => p.map((x) => x.id === c.id ? { ...x, stage } : x));
    } catch (e) {
      toast.error(stageErrorMessage(e));
    }
  };

  const exportCsv = async () => {
    const { data } = await api.get("/customers/export.csv", { skipCache: true, responseType: "blob" });
    const blob = new Blob([data], { type: "text/csv;charset=utf-8" });
    const a = document.createElement("a");
    a.href = URL.createObjectURL(blob);
    a.download = `customers_${todayIST()}.csv`;
    a.click();
    URL.revokeObjectURL(a.href);
  };
  useEffect(() => {
    load();
    api.get("/teams").then(({ data }) => setTeams(data)).catch(() => setTeams([]));
  }, []);

  const openNew = () => { setEditing(null); setForm(emptyForm); setShow(true); };
  const openEdit = (c) => { setEditing(c); setForm({ ...emptyForm, ...c, phone_country_code: c.phone_country_code || "+91", custom_fields: c.custom_fields || {} }); setShow(true); };
  const phoneCheck = useMemo(() => validatePhoneForCountry(form.phone, form.phone_country_code), [form.phone, form.phone_country_code]);

  const save = async () => {
    if (saving) return;
    if (!form.name.trim()) return toast.error("Name is required");
    if (!form.phone.trim()) return toast.error("Phone number is required");
    // An old number left as it was is sent as stored (the server re-checks only a changed number or country code).
    const phoneSame = editing && form.phone === editing.phone && form.phone_country_code === (editing.phone_country_code || "+91");
    if (!phoneSame && !phoneCheck.valid) return toast.error(phoneCheck.message);
    setSaving(true);
    const payload = { ...form, phone: phoneSame ? form.phone : phoneCheck.normalized,
      // StarRating hands back a number or null (never ""), so this must not
      // parseFloat(null) into a NaN the JSON encoder can't represent.
      confidence_level: form.confidence_level === "" || form.confidence_level == null
        ? null : parseFloat(form.confidence_level),
      lat: form.lat === "" ? null : parseFloat(form.lat),
      lng: form.lng === "" ? null : parseFloat(form.lng),
    };
    try {
      if (editing) await api.put(`/customers/${editing.id}`, payload);
      else await api.post("/customers", payload);
      toast.success(editing ? "Customer updated" : "Customer created");
      setShow(false);
      load();
    } catch (e) {
      const detail = e?.response?.data?.detail;
      if (detail && typeof detail === "object" && detail.existing_id) {
        toast.error(detail.message, {
          action: { label: "Open existing", onClick: () => setJny({ phone: form.phone, name: detail.existing_name }) },
        });
      } else {
        toast.error(typeof detail === "string" ? detail : "Save failed — check the required fields");
      }
    } finally { setSaving(false); }
  };

  const stages = useMemo(() => ["All", ...new Set(rows.map((r) => r.stage).filter(Boolean))], [rows]);
  // The chosen list view's own rows, before the filters.
  const recentIds = lv.recentIds;
  const stageOf = cw.stageOf;
  const scoped = useMemo(() => {
    if (scope === "recent") return recentRows(rows, recentIds);
    if (scope === "balance_due") return rows.filter((r) => (Number(r.balance) || 0) > 0);
    if (scope === "open") return rows.filter((r) => { const st = stageOf(r.stage); return !(st?.terminal && !st?.won); });
    return rows;
  }, [rows, scope, recentIds, stageOf]);
  const filtered = useMemo(() => {
    const q = search.toLowerCase();
    return applyColumns(scoped.filter((r) => {
      if (!boardView && fStage !== "All" && r.stage !== fStage) return false;
      if (q && !phoneMatches(r.phone, q) && !phoneMatches(r.alt_phone, q)
          && ![r.name, r.phone, r.code, r.email, r.company].some((v) => String(v || "").toLowerCase().includes(q))) return false;
      for (const [key, val] of Object.entries(customFilters)) {
        if (!val) continue;
        if (String((r.custom_fields || {})[key] ?? "") !== String(val)) return false;
      }
      return true;
    }));
  }, [scoped, search, fStage, boardView, customFilters, applyColumns]);
  const sorter = useTableSort("customers", CUSTOMERS_SORT);
  const sorted = useMemo(() => sorter.apply(filtered), [sorter, filtered]);
  // Row selection for the list view's mass action, as in Salesforce (tick rows → Change to architect).
  const canChange = canEdit || canDo("architects", "edit");
  const [selected, setSelected] = useState(() => new Set());
  const [bulk, setBulk] = useState(false);
  const shownTickable = useMemo(() => filtered.filter(tickable), [filtered]);
  useEffect(() => {
    setSelected((cur) => {
      if (!cur.size) return cur;
      const shown = new Set(shownTickable.map((r) => r.id));
      const next = new Set([...cur].filter((id) => shown.has(id)));
      return next.size === cur.size ? cur : next;
    });
  }, [shownTickable]);
  const toggle = (id) => setSelected((cur) => { const n = new Set(cur); if (n.has(id)) n.delete(id); else n.add(id); return n; });
  const allTicked = shownTickable.length > 0 && shownTickable.every((r) => selected.has(r.id));
  const toggleAll = () => setSelected(allTicked ? new Set() : new Set(shownTickable.map((r) => r.id)));
  const picked = filtered.filter((r) => selected.has(r.id));

  // Board columns: the customer workflow's stages, plus any stage an older record still carries.
  const boardStages = useMemo(() => {
    const labels = cw.labels;
    const extra = [...new Set(rows.map((r) => r.stage).filter((x) => x && !cw.isKnownStage(x)))];
    return [...labels, ...extra];
  }, [cw, rows]);
  const boardStageOf = (c) => stageOf(c.stage)?.label || c.stage || boardStages[0];
  const onBoardDrop = async (stage) => {
    const c = rows.find((x) => x.id === dragId);
    setDragId(null);
    if (!c || !canEdit || boardStageOf(c) === stage) return;
    await updateStage(c, stage);
  };

  // What a saved view keeps: the filters and the layout (not the search box).
  const viewFilters = { scope, stage: fStage, custom: customFilters, columns: cf.values };
  const layout = boardView ? "board" : "table";
  const viewDirty = viewIsDirty(lv.current, viewFilters, layout);
  const applyView = (v) => {
    const builtin = CUSTOMER_VIEWS.some((b) => b.id === v.id);    // a built-in clears the filters, keeps the layout
    const f = builtin ? {} : (v.filters || {});
    setFStage(f.stage || "All");
    setCustomFilters(f.custom || {});
    cf.setValues(f.columns || {});
    if (!builtin) setBoardView((v.layout || "table") === "board");
  };
  // The remembered saved view once loaded, or "All …" after the chosen view was deleted.
  const { toApply, applied } = lv;
  useEffect(() => {
    if (!toApply) return;
    applyView(toApply);
    applied();
  }, [toApply]); // eslint-disable-line react-hooks/exhaustive-deps
  // Opening a customer (edit, detailed edit, projects drawer; the customer page does its own) puts it at the top of
  // "Recently viewed".
  const markViewed = lv.markViewed;
  useEffect(() => { if (editing?.id) markViewed(editing.id); }, [editing?.id, markViewed]);
  useEffect(() => { if (detailCustomer?.id) markViewed(detailCustomer.id); }, [detailCustomer?.id, markViewed]);
  useEffect(() => {
    const c = overviewId && rows.find((x) => x.id === overviewId || x.public_id === overviewId);
    if (c) markViewed(c.id);
  }, [overviewId, rows, markViewed]);

  // /customers?edit=<id> (from the customer page) opens the edit form.
  useEffect(() => {
    const id = searchParams.get("edit");
    if (!id || !rows.length) return;
    const c = rows.find((x) => x.id === id || x.public_id === id);
    if (c) openEdit(c);
    searchParams.delete("edit");
    setSearchParams(searchParams, { replace: true });
  }, [searchParams, rows]); // eslint-disable-line react-hooks/exhaustive-deps

  // /customers?details=<id> (the customer page's "Detailed edit") opens the configurable form.
  useEffect(() => {
    const id = searchParams.get("details");
    if (!id || !rows.length) return;
    const c = rows.find((x) => x.id === id || x.public_id === id);
    if (c) setDetailCustomer(c);
    searchParams.delete("details");
    setSearchParams(searchParams, { replace: true });
  }, [searchParams, rows]); // eslint-disable-line react-hooks/exhaustive-deps

  return (
    <>
      <Topbar
        title="Customers"
        subtitle={`${filtered.length} of ${rows.length}`}
        onAdd={canCreate ? openNew : undefined}
        addLabel="New Customer"
        actions={
          <>
            {canCreate && <button onClick={() => setQuickAdd(true)} className="px-3 py-1.5 rounded-lg border border-[var(--color-border)] text-sm font-semibold hover:bg-[var(--color-surface-muted)]" data-testid="customers-quick-add">Quick add</button>}
            {canDo("customers", "export") && <button onClick={exportCsv} title="Export CSV" className="p-2 rounded-lg hover:bg-[var(--color-surface-muted)] text-[var(--color-text-muted)]" data-testid="customers-export"><Download size={16} /></button>}
            <button onClick={() => setShowImport(true)} title="Import CSV" className="p-2 rounded-lg hover:bg-[var(--color-surface-muted)] text-[var(--color-text-muted)]" data-testid="customers-import-open"><Upload size={16} /></button>
          </>
        }
      />
      <SectionTabs group="contacts" />
      <div className="p-3 sm:p-6" data-testid="customers-page">
        <div className="flex items-end justify-between gap-3 mb-3">
          <ListViewPicker objectLabel="Customers" lv={lv} builtins={CUSTOMER_VIEWS} filters={viewFilters} layout={layout}
                          dirty={viewDirty} onApply={applyView} canShare={user?.role === "admin"} testid="customers-list-view" />
          <div className="flex items-center gap-1 shrink-0 bg-[var(--color-surface-muted)] rounded-lg p-1">
            <button type="button" onClick={() => setBoardView(false)} title="Table view" aria-pressed={!boardView}
                    className={`p-1.5 rounded-md ${!boardView ? "bg-[var(--color-surface)] shadow-sm text-[var(--color-text)]" : "text-[var(--color-text-muted)]"}`}
                    data-testid="customers-view-table"><List size={15} /></button>
            <button type="button" onClick={() => setBoardView(true)} title="Board view" aria-pressed={boardView}
                    className={`p-1.5 rounded-md ${boardView ? "bg-[var(--color-surface)] shadow-sm text-[var(--color-text)]" : "text-[var(--color-text-muted)]"}`}
                    data-testid="customers-view-board"><LayoutGrid size={15} /></button>
          </div>
        </div>
        <div className="flex flex-wrap gap-2 mb-4">
          <input
            placeholder="Search name, phone, code, email, company…"
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            className="px-3 py-2 rounded-lg bg-[var(--color-surface)] border border-[var(--color-border)] text-sm outline-none focus:border-[var(--color-primary)] w-full sm:w-72"
          />
          {!boardView && <select aria-label="Filter by stage" value={fStage} onChange={(e) => setFStage(e.target.value)} className="px-3 py-2 rounded-lg bg-[var(--color-surface)] border border-[var(--color-border)] text-sm">
            {stages.map((s) => <option key={s}>{s}</option>)}
          </select>}
          {customFieldDefs.filter((d) => d.show_filter).map((d) => (
            <select key={d.key} aria-label={d.label} value={customFilters[d.key] || ""} title={d.label}
                    onChange={(e) => setCustomFilters((p) => ({ ...p, [d.key]: e.target.value }))}
                    className="px-3 py-2 rounded-lg bg-[var(--color-surface)] border border-[var(--color-border)] text-sm">
              <option value="">{d.label}: All</option>
              {d.type === "select"
                ? (d.options || []).map((o) => <option key={o} value={o}>{o}</option>)
                : d.type === "boolean"
                  ? ["true", "false"].map((o) => <option key={o} value={o}>{o}</option>)
                  : null}
            </select>
          ))}
        </div>
        <div className="mb-4">
          <ColumnFilters filters={cf} rows={rows} shown={filtered.length} testid="customers-filters" />
        </div>

        {loadError ? (
          <ErrorState
            title={loadError === "unauthorized" ? "You don't have access to Customers" : "Couldn't load customers"}
            hint={loadError === "unauthorized" ? undefined : "The customer list didn't load — check your connection and try again."}
            onRetry={loadError === "unauthorized" ? undefined : load}
          />
        ) : boardView ? (
          <div className="flex gap-3 overflow-x-auto pb-4" data-testid="customers-board">
            {boardStages.map((st) => {
              const items = loading ? [] : filtered.filter((c) => boardStageOf(c) === st);
              return (
                <div key={st} onDragOver={(e) => e.preventDefault()} onDrop={() => onBoardDrop(st)}
                     className="w-[260px] shrink-0 bg-[var(--color-surface-muted)] rounded-[var(--radius-lg)] p-3 min-h-[300px]"
                     data-testid={`customer-board-col-${st}`}>
                  <div className="flex items-center justify-between mb-2">
                    <div className="text-xs font-semibold uppercase tracking-wider text-[var(--color-text-muted)]">{st}</div>
                    <div className="text-[11px] text-[var(--color-text-muted)]">{items.length}</div>
                  </div>
                  {loading && <><Skeleton className="h-16 w-full mb-2" /><Skeleton className="h-16 w-full" /></>}
                  <div className="space-y-2">
                    {items.map((c) => (
                      <div key={c.id} draggable={canEdit} onDragStart={() => setDragId(c.id)} onDragEnd={() => setDragId(null)}
                           className={`bg-[var(--color-surface)] border border-[var(--color-border)] rounded-[var(--radius-lg)] p-3 ${canEdit ? "cursor-grab active:cursor-grabbing" : ""} hover:shadow-md transition-shadow ${dragId === c.id ? "opacity-50" : ""}`}
                           data-testid={`customer-board-card-${c.id}`}>
                        <Link to={`/customers/${c.public_id || c.id}`} className="font-medium text-sm hover:text-[var(--color-primary)] hover:underline">{c.name}</Link>
                        {(c.code || c.company) && <div className="text-[11px] text-[var(--color-text-muted)]">{[c.code, c.company].filter(Boolean).join(" · ")}</div>}
                        <div className="text-xs font-mono text-[var(--color-text-muted)] mt-1">{displayPhone(c.phone, c.phone_country_code)}</div>
                        <div className="flex justify-between text-xs mt-2">
                          <span title="Lifetime value" className="font-mono">{inrFull(c.lifetime_value)}</span>
                          {(Number(c.balance) || 0) > 0 && <span title="Balance" className="font-mono text-amber-700">Due {inrFull(c.balance)}</span>}
                        </div>
                        {canEdit && (
                          <select aria-label={`Stage of ${c.name || "customer"}`} value={boardStageOf(c)} onChange={(e) => updateStage(c, e.target.value)}
                                  className="md:hidden mt-2 w-full px-2 py-1 rounded-md border border-[var(--color-border)] bg-[var(--color-surface)] text-xs">
                            {boardStages.map((x) => <option key={x}>{x}</option>)}
                          </select>
                        )}
                      </div>
                    ))}
                  </div>
                </div>
              );
            })}
            {!loading && filtered.length === 0 && rows.length > 0 && (
              <div className="self-center text-sm text-[var(--color-text-muted)] px-4">{VIEW_EMPTY_HINT[scope] || "No customers in this view."}</div>
            )}
          </div>
        ) : (
        <>
        {canChange && picked.length > 0 && (
          <div className="mb-3 px-3 py-2 rounded-lg border border-[var(--color-primary)] bg-[var(--color-primary-soft,#eef4ff)] flex flex-wrap items-center gap-2 text-sm"
               role="region" aria-label="Selected customers" data-testid="customers-bulk-bar">
            <b>{picked.length} selected</b>
            {!allTicked && <button type="button" className="text-[var(--color-primary)] underline" onClick={toggleAll}>Select all {shownTickable.length}</button>}
            <div className="flex-1" />
            <button type="button" onClick={() => setBulk(true)} data-testid="customers-bulk-architect"
                    className="px-3 py-1.5 rounded-lg border border-[var(--color-border)] bg-[var(--color-surface)] text-sm font-semibold hover:bg-[var(--color-surface-muted)]">Change to architect</button>
            <button type="button" className="text-xs text-[var(--color-text-muted)] underline" onClick={() => setSelected(new Set())} data-testid="customers-bulk-clear">Clear</button>
          </div>
        )}
        <div className="bg-[var(--color-surface)] border border-[var(--color-primary-soft)] rounded-[var(--radius-lg)] overflow-hidden">
          <div className="overflow-x-auto">
            <table className="w-full text-sm">
              <thead className="bg-[var(--color-surface-muted)]">
                <tr className="text-left text-[11px] uppercase tracking-wider text-[var(--color-text-muted)]">
                  {canChange && (
                    <th className="pl-4 pr-1 py-3 w-8" aria-label="Select">
                      <input type="checkbox" checked={allTicked} disabled={!shownTickable.length} onChange={toggleAll}
                             aria-label="Select all customers listed" data-testid="customers-select-all" />
                    </th>
                  )}
                  <SortTh sorter={sorter} k="name" className="px-4 py-3">Name</SortTh>
                  <SortTh sorter={sorter} k="phone" className="hidden md:table-cell px-4 py-3">Phone</SortTh>
                  <SortTh sorter={sorter} k="stage" className="px-4 py-3">Stage</SortTh>
                  <SortTh sorter={sorter} k="customer_since" className="hidden lg:table-cell px-4 py-3">Customer since</SortTh>
                  <SortTh sorter={sorter} k="lifetime_value" right className="hidden md:table-cell px-4 py-3 text-right">Lifetime value</SortTh>
                  <SortTh sorter={sorter} k="balance" right className="hidden lg:table-cell px-4 py-3 text-right">Balance</SortTh>
                  {customFieldDefs.filter((d) => d.show_table).map((d) => (
                    <th key={d.key} className="hidden lg:table-cell px-4 py-3 text-left">{d.label}</th>
                  ))}
                  <th className="px-4 py-3" />
                </tr>
              </thead>
              <tbody>
                {loading && Array.from({ length: 6 }).map((_, i) => (
                  <tr key={i} className="border-t border-[var(--color-border)]">
                    {canChange && <td className="pl-4 pr-1 py-3" />}
                    <td className="px-4 py-3"><Skeleton className="h-4 w-28" /></td>
                    <td className="hidden md:table-cell px-4 py-3"><Skeleton className="h-4 w-24" /></td>
                    <td className="px-4 py-3"><Skeleton className="h-6 w-20" /></td>
                    <td className="hidden lg:table-cell px-4 py-3"><Skeleton className="h-4 w-20" /></td>
                    <td className="hidden md:table-cell px-4 py-3"><Skeleton className="h-4 w-16 ml-auto" /></td>
                    <td className="hidden lg:table-cell px-4 py-3"><Skeleton className="h-4 w-16 ml-auto" /></td>
                    {customFieldDefs.filter((d) => d.show_table).map((d) => (
                      <td key={d.key} className="hidden lg:table-cell px-4 py-3"><Skeleton className="h-4 w-16" /></td>
                    ))}
                    <td className="px-4 py-3"><Skeleton className="h-6 w-20 ml-auto" /></td>
                  </tr>
                ))}
                {!loading && sorted.map((c) => (
                  <tr key={c.id} className="border-t border-[var(--color-border)] hover:bg-[var(--color-surface-muted)]" data-testid={`customer-${c.id}`}>
                    {canChange && (
                      <td className="pl-4 pr-1 py-3 w-8">
                        {tickable(c) && (
                          <input type="checkbox" checked={selected.has(c.id)} onChange={() => toggle(c.id)}
                                 aria-label={`Select ${c.name || "customer"}`} data-testid={`customer-select-${c.id}`} />
                        )}
                      </td>
                    )}
                    <td className="px-4 py-3">
                      <Link to={`/customers/${c.public_id || c.id}`} className="font-medium text-[var(--color-text)] hover:text-[var(--color-primary)] hover:underline" data-testid={`customer-open-${c.id}`}>{c.name}</Link>
                      {c.record_type === "architect" && <span className="ml-1.5 text-[10px] uppercase tracking-wide px-1.5 py-0.5 rounded bg-[var(--color-surface-muted)] text-[var(--color-text-muted)]" title="Changed to an architect; earlier deals stay on this customer" data-testid={`customer-architect-${c.id}`}>Architect</span>}
                      {(c.code || c.company) && <div className="text-[11px] text-[var(--color-text-muted)]">{[c.code, c.company].filter(Boolean).join(" · ")}</div>}
                    </td>
                    <td className="hidden md:table-cell px-4 py-3 font-mono text-[var(--color-text-muted)] whitespace-nowrap">{displayPhone(c.phone, c.phone_country_code)}</td>
                    <td className="px-4 py-3">
                      <select aria-label={`Stage of ${c.name || "customer"}`} value={c.stage || ""} onChange={(e) => updateStage(c, e.target.value)} disabled={!canEdit} className="px-2 py-1 rounded-md border border-[var(--color-border)] bg-[var(--color-surface)] text-xs disabled:opacity-60 disabled:cursor-not-allowed" data-testid={`customer-stage-${c.id}`}>
                        {c.stage && !stages.includes(c.stage) && <option value={c.stage}>{c.stage}</option>}
                        {stages.filter((s) => s !== "All").map((s) => <option key={s}>{s}</option>)}
                      </select>
                    </td>
                    <td className="hidden lg:table-cell px-4 py-3 text-[var(--color-text-muted)]">{fmtDate(c.customer_since)}</td>
                    <td className="hidden md:table-cell px-4 py-3 text-right font-mono">{inrFull(c.lifetime_value)}</td>
                    <td className="hidden lg:table-cell px-4 py-3 text-right font-mono">{inrFull(c.balance)}</td>
                    {customFieldDefs.filter((d) => d.show_table).map((d) => (
                      <td key={d.key} className="hidden lg:table-cell px-4 py-3 text-[var(--color-text-muted)]">{String((c.custom_fields || {})[d.key] ?? "")}</td>
                    ))}
                    {/* Plain table-cell (not flex) so it stretches to the row's real height the
                        same as every sibling cell; the icon row lives on an inner flex div
                        instead. See Leads.jsx's identical fix for why. */}
                    <td className="px-4 py-3 text-right">
                      <div className="flex items-center justify-end gap-1">
                      {c.phone && (
                        <a href={telHref(c.phone, c.phone_country_code)} title="Call" className="p-1.5 rounded-md hover:bg-[var(--color-surface-muted)] text-[var(--color-text-muted)]" data-testid={`customer-call-${c.id}`}><Phone size={14} /></a>
                      )}
                      {waLink(c.phone, "", c.phone_country_code) && (
                        <a href={waLink(c.phone, "", c.phone_country_code)} target="_blank" rel="noreferrer" title="WhatsApp" className="p-1.5 rounded-md hover:bg-[var(--color-surface-muted)] text-[var(--color-text-muted)]" data-testid={`customer-wa-${c.id}`}><MessageCircle size={14} /></a>
                      )}
                      {canEdit && (
                        <button
                          onClick={() => openEdit(c)}
                          title="Edit customer"
                          className="p-1.5 rounded-md hover:bg-[var(--color-surface-muted)] text-[var(--color-text-muted)]"
                          data-testid={`customer-edit-${c.id}`}
                        >
                          <Pencil size={14} />
                        </button>
                      )}
                      {/* Detailed edit, the projects / payments drawer and the Customer 360 drawer are on the customer
                          page (open the row), so the row keeps only call, WhatsApp and edit (docs/CONTACTS.md "Related contacts"). */}
                      </div>
                    </td>
                  </tr>
                ))}
                {!loading && filtered.length === 0 && (
                  <tr><td colSpan={(canChange ? 8 : 7) + customFieldDefs.filter((d) => d.show_table).length}>
                    {rows.length > 0 ? (
                      <EmptyState icon={Contact} title="No customers in this view" hint={VIEW_EMPTY_HINT[scope] || "Nothing matches these filters. Clear them, or pick another list view."} />
                    ) : (
                      <EmptyState icon={Contact} title="No customers yet" hint="Customers created from a won lead or added manually will show up here."
                        tip="A customer card is made when you log a walk-in. Type the phone number first, so nobody gets two cards." tour="walkin" />
                    )}
                  </td></tr>
                )}
              </tbody>
            </table>
          </div>
        </div>
        </>
        )}
      </div>
      {bulk && <BulkChangeToArchitectDialog kind="customer" people={picked.map((c) => ({ id: c.id, name: c.name }))}
                                            onClose={() => setBulk(false)}
                                            onDone={() => { setSelected(new Set()); load(); }} />}

      {show && (
        <div className="fixed inset-0 bg-black/40 z-50 flex items-end sm:items-center justify-center sm:p-4" onClick={() => setShow(false)}>
          <div className="bg-[var(--color-surface)] rounded-t-2xl sm:rounded-xl border border-[var(--color-border)] w-full max-w-2xl shadow-2xl max-h-[92vh] overflow-y-auto" onClick={(e) => e.stopPropagation()}>
            <div className="flex items-center justify-between px-5 py-4 border-b">
              <h3 className="font-heading font-semibold text-lg">{editing ? "Edit Customer" : "New Customer"}</h3>
              <button onClick={() => setShow(false)} className="p-1.5 rounded-md hover:bg-[var(--color-surface-muted)]"><X size={16} /></button>
            </div>
            <div className="p-5 grid grid-cols-2 gap-4">
              <CFld l="Customer Name *" v={form.name} oc={(v) => setForm({ ...form, name: v })} />
              <div>
                <label htmlFor="cf-phone" className="text-[11px] font-semibold uppercase tracking-wider text-[var(--color-text-muted)] block mb-1">Primary Phone *</label>
                <PhoneField id="cf-phone" value={form.phone} code={form.phone_country_code} testId="cf-phone"
                            invalid={!!form.phone.trim() && !phoneCheck.valid}
                            onChange={(phone) => setForm((f) => ({ ...f, phone }))}
                            onCodeChange={(c) => setForm((f) => ({ ...f, phone_country_code: c }))} />
                {!!form.phone.trim() && !phoneCheck.valid && <div className="text-[11px] text-[var(--color-danger,#dc2626)] mt-1" data-testid="cf-phone-error">{phoneCheck.message}</div>}
              </div>
              {/* Other people (wife, site engineer …) are their own contacts related to the customer: added on the
                  customer's Contact card. The old alternate contact fields are kept on the record, not shown. */}
              <p className="col-span-2 text-xs text-[var(--color-text-muted)] -mt-1" data-testid="customer-related-hint">
                Other people on this customer (family, site engineer …) are added as related contacts on their Contact card.
              </p>
              <div>
                <label className="text-[11px] font-semibold uppercase tracking-wider text-[var(--color-text-muted)] block mb-1">Gender</label>
                <select aria-label="Gender" value={form.gender} onChange={(e) => setForm({ ...form, gender: e.target.value })} className="w-full px-3 py-2 rounded-lg border border-[var(--color-border)] bg-[var(--color-surface)] text-sm">
                  <option value="">— Not specified —</option>
                  <option value="Male">Male</option>
                  <option value="Female">Female</option>
                  <option value="Other">Other</option>
                </select>
              </div>
              <StarRating label="Confidence" testId="customer-confidence" value={form.confidence_level}
                onChange={(pct) => setForm({ ...form, confidence_level: pct })} />
              <div>
                <label className="text-[11px] font-semibold uppercase tracking-wider text-[var(--color-text-muted)] block mb-1">Team</label>
                <select aria-label="Team" value={form.team_id} onChange={(e) => setForm({ ...form, team_id: e.target.value })} className="w-full px-3 py-2 rounded-lg border border-[var(--color-border)] bg-[var(--color-surface)] text-sm">
                  <option value="">— None —</option>
                  {teams.map((t) => <option key={t.id} value={t.id}>{t.name}</option>)}
                </select>
              </div>
              <CFld l="Address" v={form.address} oc={(v) => setForm({ ...form, address: v })} cls="col-span-2" />
              <CFld l="Google Maps Location URL" v={form.maps_url} oc={(v) => setForm({ ...form, maps_url: v })} cls="col-span-2" />
              {/* Latitude / longitude are no longer typed: the Google Maps link gives the place. Values already saved are kept
                  (they stay in the form and are sent back unchanged). */}
              {customFieldDefs.filter((d) => d.show_detail).map((d) => (
                <CustomFieldInput
                  key={d.key}
                  def={d}
                  value={form.custom_fields?.[d.key]}
                  onChange={(v) => setForm({ ...form, custom_fields: { ...form.custom_fields, [d.key]: v } })}
                />
              ))}
            </div>
            <div className="px-5 py-4 border-t flex justify-end gap-2">
              <button className="btn-ghost" onClick={() => setShow(false)}>Cancel</button>
              <button className="btn-primary disabled:opacity-60" onClick={save} disabled={saving} data-testid="customer-save">{saving ? "Saving…" : editing ? "Save Changes" : "Create Customer"}</button>
            </div>
          </div>
        </div>
      )}

      <JourneyDrawer phone={jny?.phone} name={jny?.name} onClose={() => setJny(null)} />
      <CustomerOverviewDrawer customerId={overviewId} onClose={closeOverview} />

      {showImport && (
        <CsvImportModal entity="customers" onClose={() => setShowImport(false)} onImported={load} />
      )}
      {quickAdd && (
        <FormDialog module="customer" endpoint="customers" title="Quick add customer" onClose={() => setQuickAdd(false)} onSaved={() => load()}
                    fullFormLabel="Open full form"
                    onOpenFullForm={(v) => { setQuickAdd(false); setEditing(null); setForm({ ...emptyForm, ...Object.fromEntries(Object.entries(v).filter(([k, x]) => !k.startsWith("custom:") && x !== "")) }); setShow(true); }} />
      )}
      {detailCustomer && (
        <FormDialog module="customer" endpoint="customers" record={detailCustomer} title={`Details — ${detailCustomer.name || "customer"}`} onClose={() => setDetailCustomer(null)} onSaved={() => load()} />
      )}
    </>
  );
}

function CFld({ l, v, oc, t = "text", cls = "" }) {
  return (
    <div className={cls}>
      <label className="text-[11px] font-semibold uppercase tracking-wider text-[var(--color-text-muted)] block mb-1">{l}</label>
      <input type={t} value={v ?? ""} onChange={(e) => oc(e.target.value)} className="w-full px-3 py-2 rounded-lg border border-[var(--color-border)] bg-[var(--color-surface)] text-sm outline-none focus:border-[var(--color-primary)]" />
    </div>
  );
}
