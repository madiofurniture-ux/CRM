import { useEffect, useMemo, useState } from "react";
import usePersistedState from "@/hooks/usePersistedState";
import Topbar from "@/components/Topbar";
import SectionTabs from "@/components/SectionTabs";
import GstRateInput from "@/components/GstRateInput";
import StageBadge from "@/components/StageBadge";
import ColorKey from "@/components/ColorKey";
import api from "@/lib/api";
import useWorkflow from "@/hooks/useWorkflow";
import { inrFull, fmtDate, todayIST } from "@/lib/format";
import { toast } from "sonner";
import { Trash2, Edit2, X, Plus, Package, FileCheck, Layers, ChevronUp, ChevronDown, Lock, LayoutGrid, Footprints } from "lucide-react";
import { useTenantConfig } from "@/context/TenantConfigContext";
import WhatsAppButton from "@/components/WhatsAppButton";
import { useAuth } from "@/context/AuthContext";
import CurrencyInput from "@/components/CurrencyInput";
import EmptyState from "@/components/EmptyState";
import ErrorState from "@/components/ErrorState";
import { Skeleton } from "@/components/ui/skeleton";
import { Link, useSearchParams } from "react-router-dom";
import CustomerProjectPicker from "@/components/CustomerProjectPicker";
import NameOnlyCustomer from "@/components/NameOnlyCustomer";
import ReferencePicker from "@/components/ReferencePicker";
import SortTh from "@/components/SortTh";
import useTableSort from "@/hooks/useTableSort";
import ColumnFilters from "@/components/ColumnFilters";
import ProductPicker, { StockSplit, rateFromMrp } from "@/components/ProductPicker";
import PicklistSelect from "@/components/PicklistSelect";
import ListBulkBar from "@/components/ListBulkBar";
import { keepVisible } from "@/lib/bulk";
import useStockCheck, { isSpecDivision, overStockMessage, toOrderNames } from "@/lib/useStockCheck";
import ProductGallery from "@/components/ProductGallery";
import useColumnFilters from "@/hooks/useColumnFilters";
import { useWhyLost } from "@/components/LostReasonDialog";
import StaffPicker from "@/components/StaffPicker";
import TeamCredit from "@/components/TeamCredit";
import { matchesSearch } from "@/lib/phone";

// Fallback only: the live list is the tenant's quotation workflow (Admin → Workflows).
const DEFAULT_STAGES = ["New", "Qualified", "Quoted", "Negotiation", "Won", "Lost"];

// The list shows what the customer pays: the quotation's final amount with GST (`grand_total`). `value` is the figure
// before GST that P&L and reports use; it stands in only for a quotation with no total stored (an old imported one).
const quoteAmount = (r) => (Number(r?.grand_total) > 0 ? Number(r.grand_total) : Number(r?.value) || 0);
const COLUMNS = [
  { key: "quote_no", label: "Quote #", type: "text" },
  { key: "customer", label: "Customer", type: "text" },
  { key: "phone", label: "Phone", type: "text" },
  { key: "date", label: "Date", type: "date" },
  { key: "division", label: "Division", type: "select" },
  { key: "stage", label: "Stage", type: "select" },
  { key: "status", label: "Status", type: "select" },
  { key: "by_user", label: "Prepared by", type: "select" },
  { key: "reference", label: "Reference", type: "text" },
  { key: "value", label: "Value", type: "number", get: quoteAmount },
  { key: "linked", label: "Customer link", type: "select", get: (r) => (r.customer_id ? "Linked" : "Not linked"), options: ["Linked", "Not linked"] },
  { key: "on_project", label: "Project", type: "select", get: (r) => (r.project_id ? "On a project" : "No project"), options: ["On a project", "No project"] },
];

// The New Quotation form's lines as the stock check reads them (the form shows them only while it is open).
// Heading clicks: dates and amounts start newest / biggest first.
const QUOTE_SORT = { quote_no: { first: "desc" }, date: { first: "desc" }, value: { first: "desc", get: quoteAmount } };

const showFormLines = (form) => (form?.line_items || []).map((it) => ({ sku: it.sku || "", qty: it.qty, behavior: it.behavior || "" }));

export default function Quotes() {
  const qwf = useWorkflow("quote", DEFAULT_STAGES);
  const STAGES = qwf.labels;
  const [rows, setRows] = useState([]);
  const [search, setSearch] = useState("");
  const [fDiv, setFDiv] = usePersistedState("quotes.division", "All");
  const [fStage, setFStage] = usePersistedState("quotes.stage", "All");
  const [showForm, setShowForm] = useState(false);
  const [editing, setEditing] = useState(null);
  const [saving, setSaving] = useState(false);
  const { divisions: allDivisions } = useTenantConfig();
  const { canDo, user, allowedDivisions } = useAuth();
  // A Role limited to some divisions quotes in those only.
  const divisions = allowedDivisions ? allDivisions.filter((d) => allowedDivisions.includes(d.slug)) : allDivisions;
  const isAdmin = user?.role === "admin";
  const canCreate = canDo("quotes", "create");
  const canEdit = canDo("quotes", "edit");
  const withWhyLost = useWhyLost();
  const canDelete = canDo("quotes", "delete");
  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState(null);
  const [searchParams, setSearchParams] = useSearchParams();
  const cf = useColumnFilters("quotes", COLUMNS);
  const applyColumns = cf.apply;

  // Form lines are saved as real quotation lines priced on the server (division GST, MRP / price breaks for stock
  // items); here the rate is before GST and `total_amount` is the line's amount before GST.
  const emptyItem = { sku: "", name: "", division: "Furniture", qty: 1, unit_price: 0, total_amount: 0, price_auto: false, specs: {}, group: "" };
  const [gallery, setGallery] = useState(false);
  // The division's own per-line fields (MAP's Finish/Colour, Furniture's Colour/Size, …) and whether its
  // quantity is an area in sft — same fields the Quote Workspace shows, fetched here since the quote doesn't
  // exist yet to ask GET /quotes/{id}/workspace for its preset.
  const [lineFields, setLineFields] = useState({ spec_fields: [], area_priced: false });
  const [wsLines, setWsLines] = useState([]);        // lines added in the Quote Workspace (shown, edited there)
  const [formLineIds, setFormLineIds] = useState([]); // ids of the form's own lines when editing
  // Discount lives on the quote as a whole, not per line (lines only ever carried one, now removed — same
  // overall-discount-only rule the Quote Workspace already follows: normalize_quote_template strips a typed
  // discount_pct from a plain save, POST /quotes/{id}/save-total is the only path that sets it, since that's
  // also where the admin-approval threshold is checked). Optional: left at 0, no save-total call is made.
  const [overallDiscountPct, setOverallDiscountPct] = useState(0);
  // A line's own discount (set in the Quote Workspace) is kept when the form saves it again.
  const lineAmount = (it) => (Number(it.unit_price) || 0) * (Number(it.qty) || 0) * (1 - (Number(it.discount_pct) || 0) / 100);

  const empty = {
    quote_no: "",
    date: todayIST(),
    customer: "",
    customer_id: "",
    project_id: "",
    reference: "",
    reference_type: "",
    reference_id: "",
    phone: "",
    division: allowedDivisions?.[0] || "Furniture",
    by_user: "",
    stage: "Quoted",
    value: 0,
    other: 0,
    bank: 0,
    mode: "Walk-in",
    remarks: "",
    terms: [],
    line_items: [],
  };

  const [form, setForm] = useState(empty);
  const stockSplit = useStockCheck(showFormLines(form), form.division);
  const specQuote = isSpecDivision(form.division);

  const loadData = async () => {
    setLoading(true);
    setLoadError(null);
    try {
      const { data } = await api.get("/quotes");
      setRows(data);
    } catch (e) {
      toast.error("Failed to load quotations");
      setLoadError(e?.response?.status === 401 || e?.response?.status === 403 ? "unauthorized" : "error");
    } finally {
      setLoading(false);
    }
    // Line-item products are searched on demand by ProductPicker (GET /inventory/lookup, open to Quotes
    // users), so the whole inventory is no longer loaded with the page.
  };

  useEffect(() => {
    loadData();
  }, []);

  useEffect(() => {
    if (!showForm) return;
    const onKeyDown = (e) => e.key === "Escape" && setShowForm(false);
    document.addEventListener("keydown", onKeyDown);
    return () => document.removeEventListener("keydown", onKeyDown);
  }, [showForm]);

  useEffect(() => {
    if (!showForm || !form.division) return;
    api.get(`/quote-settings/line-fields/${encodeURIComponent(form.division)}`)
      .then(({ data }) => setLineFields(data || { spec_fields: [], area_priced: false }))
      .catch(() => setLineFields({ spec_fields: [], area_priced: false }));
  }, [showForm, form.division]);

  const filtered = useMemo(() => {
    const q = search.toLowerCase();
    return applyColumns(rows.filter(
      (r) =>
        (fDiv === "All" || r.division === fDiv) &&
        (fStage === "All" || r.stage === fStage) &&
        matchesSearch(q, [r.customer, r.quote_no, r.reference, r.phone], [r.phone])
    ));
  }, [rows, search, fDiv, fStage, applyColumns]);

  const sorter = useTableSort("quotes", QUOTE_SORT);
  const sorted = useMemo(() => sorter.apply(filtered), [sorter, filtered]);
  // Bulk actions (docs/BULK_ACTIONS.md): a tick on a row the filters now hide is dropped.
  const [selected, setSelected] = useState(() => new Set());
  useEffect(() => { setSelected((s) => keepVisible(s, sorted)); }, [sorted]);
  const allTicked = sorted.length > 0 && sorted.every((r) => selected.has(r.id));
  const tickAll = () => setSelected(allTicked ? new Set() : new Set(sorted.map((r) => r.id)));
  const tick = (id) => setSelected((s) => { const n = new Set(s); if (n.has(id)) n.delete(id); else n.add(id); return n; });
  // Won is left out: a won quotation is made one at a time with Convert to Sale.
  const bulkStages = useMemo(() => STAGES.filter((s) => !qwf.stageOf(s)?.won), [STAGES, qwf]);

  const openNew = (prefill = {}) => {
    setEditing(null);
    setWsLines([]);
    setFormLineIds([]);
    setOverallDiscountPct(0);
    setForm({
      ...empty,
      quote_no: "",                 // the server gives the next number in the series
      line_items: [],
      ...prefill,
    });
    setShowForm(true);
  };

  // /quotes?new=1&customer_id=…&project_id=… (from a customer or project page)
  // opens a new quotation already for that customer / project.
  useEffect(() => {
    if (searchParams.get("new") !== "1" || loading) return;
    const prefill = { customer_id: searchParams.get("customer_id") || "", project_id: searchParams.get("project_id") || "" };
    ["new", "customer_id", "project_id"].forEach((k) => searchParams.delete(k));
    setSearchParams(searchParams, { replace: true });
    if (!canCreate) return;
    if (prefill.project_id && !prefill.customer_id) {
      api.get(`/projects/${prefill.project_id}/context`).then(({ data }) => {
        openNew({ ...prefill, customer_id: data.customer?.id || "", customer: data.customer?.name || data.project?.customer || "",
                  phone: data.customer?.phone || data.project?.phone || "", division: data.project?.division || "Furniture" });
      }).catch(() => openNew(prefill));
    } else {
      openNew(prefill);
    }
  }, [searchParams, loading]); // eslint-disable-line react-hooks/exhaustive-deps

  const onPick = ({ customer, project }) => setForm((f) => ({
    ...f,
    customer_id: customer?.id || "",
    customer: customer?.name || (customer === null ? "" : f.customer),
    phone: customer?.phone || (customer === null ? "" : f.phone),
    project_id: project?.id || "",
    division: project?.division || f.division,
  }));

  const openEdit = (r) => {
    setEditing(r);
    // Older quotes have one remarks block: show it as one point per line.
    const terms = r.terms?.length ? r.terms : String(r.remarks || "").split("\n").map((t) => t.trim()).filter(Boolean);
    setForm({ ...r, line_items: (r.line_items || []).filter((i) => "unit_price" in i || "name" in i), terms });
    setOverallDiscountPct(r.discount_pct || 0);
    setWsLines([]);
    setFormLineIds([]);
    setShowForm(true);
    if (r.sections?.length) return;
    // The quotation's priced lines: the form's own are editable here, the rest belong to the Quote Workspace.
    api.get(`/quotes/${r.id}/workspace`, { skipCache: true }).then(({ data }) => {
      const mine = (data.lines || []).filter((l) => l.from_form);
      setWsLines((data.lines || []).filter((l) => !l.from_form));
      setFormLineIds(mine.map((l) => l.id));
      if (mine.length) {
        setForm((f) => ({ ...f, line_items: mine.map((l) => {
          const off = Number(l.discount_pct) > 0 && Number(l.mrp) > 0 ? Number(l.discount_pct) : 0;
          const it = { sku: l.sku || "", name: l.description || "", qty: l.qty || 1, unit_price: (off ? l.mrp : l.rate) || 0,
                       discount_pct: off,
                       price_auto: Boolean(l.price_auto), specs: l.specs || {}, group: l.group || "" };
          return { ...it, total_amount: lineAmount(it) };
        }) }));
      }
    }).catch(() => {});
  };

  const addLineItem = () => {
    setForm((prev) => ({
      ...prev,
      line_items: [...prev.line_items, { ...emptyItem, division: prev.division }],
    }));
  };

  const updateLineItem = (index, field, val) => {
    setForm((prev) => {
      const updated = [...prev.line_items];
      const item = { ...updated[index], [field]: val };
      if (field === "unit_price") item.price_auto = false;          // a typed rate stays as typed
      if (field === "sku" && !val) item.price_auto = false;         // back to a custom item
      item.total_amount = lineAmount(item);

      updated[index] = item;

      const grandTotal = updated.reduce((a, b) => a + (b.total_amount || 0), 0);
      return { ...prev, line_items: updated, value: grandTotal };
    });
  };

  const updateLineSpec = (index, key, val) => {
    setForm((prev) => {
      const updated = [...prev.line_items];
      updated[index] = { ...updated[index], specs: { ...(updated[index].specs || {}), [key]: val } };
      return { ...prev, line_items: updated };
    });
  };

  // A product chosen in the picker: its SKU, name and MRP (and GST rate) fill the line.
  const pickProduct = (index, inv) => {
    setForm((prev) => {
      const updated = [...prev.line_items];
      // MRP includes GST: the line's rate is the MRP with GST taken out once; the server applies the
      // quantity price breaks and the division's GST on save.
      const item = { ...updated[index], sku: inv.sku, name: inv.name, price_auto: true, thumb: inv.thumb || "",
                     unit_price: rateFromMrp(inv.mrp || 0) };
      item.total_amount = lineAmount(item);
      updated[index] = item;
      return { ...prev, line_items: updated, value: updated.reduce((a, b) => a + (b.total_amount || 0), 0) };
    });
  };

  // Products chosen by picture: each becomes a line (rate from MRP before GST, priced again on save).
  const addFromGallery = (chosen) => setForm((prev) => {
    const added = chosen.map(({ item, qty }) => {
      const it = { ...emptyItem, division: prev.division, sku: item.sku, name: item.name, qty, price_auto: true,
                   thumb: item.thumb || "", unit_price: rateFromMrp(item.mrp || 0) };
      return { ...it, total_amount: lineAmount(it) };
    });
    const keep = prev.line_items.filter((it) => it.sku || it.name || Number(it.unit_price));   // drop blank rows
    return { ...prev, line_items: [...keep, ...added] };
  });

  const removeLineItem = (index) => {
    setForm((prev) => {
      const updated = prev.line_items.filter((_, i) => i !== index);
      const grandTotal = updated.reduce((a, b) => a + (b.total_amount || 0), 0);
      return { ...prev, line_items: updated, value: grandTotal };
    });
  };

  const save = async () => {
    if (saving) return;
    if (!form.customer && !form.customer_id) {
      toast.error("Pick the customer (or add a new one)");
      return;
    }
    // A new quotation can't ask for more pieces of a stock item than are free (the server checks this too, and on
    // an edit it decides alone: an older quotation already short of stock keeps saving while nothing goes up).
    const over = editing ? [] : toOrderNames(form.line_items, stockSplit, (it) => it.name || it.sku);
    if (over.length) { toast.error(overStockMessage(over), { duration: 8000 }); return; }
    setSaving(true);
    const terms = (form.terms || []).map((t) => t.trim()).filter(Boolean);
    const payload = { ...form, terms, remarks: terms.join("\n"),
                      line_items: form.line_items.map(({ thumb, ...it }) => it) };     // pictures stay on the stock item
    if (payload.tax_pct === "" || payload.tax_pct == null) delete payload.tax_pct;     // blank = the division's own rate
    try {
      if (editing && formLineIds.length && !form.line_items.length) {
        // Every form line was removed: take them off the quotation (the server rebuilds them only from a non-empty list).
        await Promise.all(formLineIds.map((lid) => api.delete(`/quote-lines/${lid}`)));
      }
      let quoteId = editing?.id;
      // Edit sends the discount % only when it was changed (to 0 too, to clear one), so re-saving the form keeps a
      // ₹ discount or a deal price set in the Quote Workspace; create only when one was actually typed.
      let sendDiscount = Boolean(editing) && Number(overallDiscountPct || 0) !== Number(editing?.discount_pct || 0);
      if (editing) {
        // Marked Lost: the server asks why, and the save goes again with the reason.
        if (!await withWhyLost((extra) => api.put(`/quotes/${editing.id}`, { ...payload, ...extra }))) return;
        toast.success("Quotation updated");
      } else {
        const { data } = await api.post("/quotes", payload);
        quoteId = data.id;
        sendDiscount = overallDiscountPct > 0;
        toast.success("Quotation created");
      }
      // Discount lives on the whole quote (see overallDiscountPct above) — the one path that sets it, same
      // as the Quote Workspace, so the admin-approval-above-threshold check runs exactly the same way.
      if (quoteId && sendDiscount) {
        await api.post(`/quotes/${quoteId}/save-total`, { discount_pct: overallDiscountPct });
      }
      setShowForm(false);
      loadData();
    } catch (e) {
      const detail = e?.response?.data?.detail;
      toast.error(typeof detail === "string" ? detail : "Save failed");
    } finally {
      setSaving(false);
    }
  };

  const remove = async (id) => {
    if (!window.confirm("Delete this quotation?")) return;
    try {
      await api.delete(`/quotes/${id}`);
      toast.success("Deleted");
      loadData();
    } catch (e) { toast.error(e?.response?.data?.detail || "Couldn't delete the quotation"); }
  };

  const total = filtered.reduce((a, b) => a + quoteAmount(b), 0);

  return (
    <>
      <Topbar title="Quotations Engine" subtitle={`${filtered.length} quotes · Total Value ${inrFull(total)}`} onAdd={canCreate ? () => openNew() : undefined} addLabel="New Quotation" actions={<ColorKey />} />
      <SectionTabs group="quotes" />

      <div className="p-6" data-testid="quotes-page">
        {canCreate && (
          <Link to="/quotes/walk" className="mb-4 flex items-center gap-3 p-3 rounded-2xl border border-[var(--color-border)] bg-[var(--color-surface)] hover:border-[var(--color-primary)]"
                data-testid="quotes-store-walk">
            <span className="w-10 h-10 rounded-xl bg-[var(--color-primary)] text-white grid place-items-center shrink-0"><Footprints size={18} /></span>
            <span className="min-w-0">
              <span className="block font-semibold text-sm">Store walk quotation</span>
              <span className="block text-xs text-[var(--color-text-muted)]">On your phone: pick products floor by floor with the customer and share the PDF there and then.</span>
            </span>
          </Link>
        )}
        {/* Filters */}
        <div className="flex flex-wrap gap-2 mb-4">
          <input
            placeholder="Search customer, quote no, reference…"
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            className="px-3.5 py-2 rounded-xl bg-[var(--color-surface)] border border-[var(--color-border)] text-sm outline-none focus:border-[var(--color-primary)] w-72"
            data-testid="quotes-search"
          />
          <select aria-label="Filter by division" value={fDiv} onChange={(e) => setFDiv(e.target.value)} className="px-3.5 py-2 rounded-xl bg-[var(--color-surface)] border border-[var(--color-border)] text-sm outline-none">
            <option value="All">All Divisions</option>
            {divisions.map((d) => (
              <option key={d.id} value={d.slug}>{d.slug}</option>
            ))}
          </select>
          <select aria-label="Filter by stage" value={fStage} onChange={(e) => setFStage(e.target.value)} className="px-3.5 py-2 rounded-xl bg-[var(--color-surface)] border border-[var(--color-border)] text-sm outline-none">
            <option value="All">All Stages</option>
            {STAGES.map((s) => (
              <option key={s}>{s}</option>
            ))}
          </select>
          <ColumnFilters filters={cf} rows={rows} shown={filtered.length} testid="quotes-filters" />
        </div>

        {loadError ? (
          <ErrorState
            title={loadError === "unauthorized" ? "You don't have access to Quotations" : "Couldn't load quotations"}
            hint={loadError === "unauthorized" ? undefined : "The quotation list didn't load — check your connection and try again."}
            onRetry={loadError === "unauthorized" ? undefined : loadData}
          />
        ) : (
        <>
        {canEdit && (
          <ListBulkBar selected={selected} setSelected={setSelected} pageIds={sorted.map((r) => r.id)}
                       endpoint="/quotes/bulk" noun="quotations" one="quotation" testId="quote-bulk"
                       stages={bulkStages} stageOf={qwf.stageOf} onDone={loadData} />
        )}
        <div className="bg-[var(--color-surface)] border border-[var(--color-border)] rounded-[var(--radius-lg)] overflow-hidden shadow-sm">
          <div className="overflow-x-auto">
            <table className="w-full text-sm">
              <thead className="bg-[var(--color-surface-muted)] text-[11px] uppercase tracking-wider text-[var(--color-text-muted)] border-b border-[var(--color-border)]">
                <tr>
                  {canEdit && (
                    <th className="w-8 pl-4 pr-1 py-3">
                      <input type="checkbox" checked={allTicked} onChange={tickAll} aria-label="Select all quotations shown"
                             data-testid="quote-select-page" />
                    </th>
                  )}
                  <SortTh sorter={sorter} k="quote_no" className="text-left font-semibold px-4 py-3">Quote #</SortTh>
                  <SortTh sorter={sorter} k="date" className="text-left font-semibold px-4 py-3">Date</SortTh>
                  <SortTh sorter={sorter} k="customer" className="text-left font-semibold px-4 py-3">Customer</SortTh>
                  <SortTh sorter={sorter} k="division" className="text-left font-semibold px-4 py-3">Division</SortTh>
                  <SortTh sorter={sorter} k="stage" className="text-left font-semibold px-4 py-3">Stage</SortTh>
                  <SortTh sorter={sorter} k="value" right className="text-right font-semibold px-4 py-3">Quote Value</SortTh>
                  <th className="text-right font-semibold px-4 py-3">Actions</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[var(--color-border)]">
                {loading && Array.from({ length: 5 }).map((_, i) => (
                  <tr key={i}>
                    <td className="px-4 py-3" colSpan={canEdit ? 8 : 7}><Skeleton className="h-5 w-full" /></td>
                  </tr>
                ))}
                {!loading && sorted.map((r) => (
                  <tr key={r.id} className="hover:bg-[var(--color-surface-muted)]/50 transition">
                    {canEdit && (
                      <td className="pl-4 pr-1 py-3">
                        <input type="checkbox" checked={selected.has(r.id)} onChange={() => tick(r.id)}
                               aria-label={`Select ${r.quote_no || "quotation"}`} data-testid={`quote-select-${r.id}`} />
                      </td>
                    )}
                    <td className="px-4 py-3 font-mono text-xs font-semibold"><Link to={`/quotes/${r.id}`} className="text-[var(--color-text)] hover:text-[var(--color-primary)] hover:underline" data-testid={`quote-open-${r.id}`}>{r.quote_no}</Link></td>
                    <td className="px-4 py-3 text-xs text-[var(--color-text-muted)] whitespace-nowrap">{fmtDate(r.date)}</td>
                    <td className="px-4 py-3">
                      {r.customer_id
                        ? <Link to={`/customers/${r.customer_id}`} className="font-semibold text-[var(--color-text)] hover:text-[var(--color-primary)] hover:underline">{r.customer}</Link>
                        : <div className="font-semibold text-[var(--color-text)]">{r.customer}</div>}
                      <div className="text-xs text-[var(--color-text-muted)]">
                        {r.phone || r.reference}
                        {r.project_id && <Link to={`/projects/${r.project_id}`} className="ml-2 text-[var(--color-primary)] hover:underline">Project</Link>}
                      </div>
                    </td>
                    <td className="px-4 py-3">
                      <span className="px-2 py-0.5 rounded text-[10px] font-bold uppercase tracking-wider bg-[var(--color-primary-soft)] text-[var(--color-primary)]">
                        {r.division}
                      </span>
                    </td>
                    <td className="px-4 py-3">
                      <StageBadge stage={r.stage} wf={qwf} />
                      {isExpired(r) && (
                        <span className="ml-1 due-chip due-chip--overdue"
                              title={`Offer valid until ${fmtDate(r.valid_until)}`} data-testid={`quote-expired-${r.id}`}>Expired</span>
                      )}
                    </td>
                    <td className="px-4 py-3 text-right font-mono font-bold text-[var(--color-text)]">{inrFull(quoteAmount(r))}</td>
                    <td className="px-4 py-3 text-right space-x-1">
                      <WhatsAppButton phone={r.phone} context="quote-shared" customerName={r.customer}
                                      ref={r.quote_no} refType="quote" refId={r.id}
                                      className="p-1.5 rounded-lg hover:bg-[var(--color-surface-muted)] text-[var(--color-text-muted)] inline-block" />
                      {canEdit && (
                        <button onClick={() => openEdit(r)} className="p-1.5 rounded-lg hover:bg-[var(--color-surface-muted)] text-[var(--color-text-muted)]" title="Edit">
                          <Edit2 size={15} />
                        </button>
                      )}
                      {canDelete && (
                        <button onClick={() => remove(r.id)} className="p-1.5 rounded-lg hover:bg-red-50 text-red-600" title="Delete">
                          <Trash2 size={15} />
                        </button>
                      )}
                    </td>
                  </tr>
                ))}
                {!loading && filtered.length === 0 && (
                  <tr>
                    <td colSpan={canEdit ? 8 : 7}>
                      <EmptyState
                        icon={FileCheck}
                        title="No quotations yet"
                        hint={rows.length === 0 ? "Quotations you create will show up here." : 'No quotations match your filters. Click "New Quotation" to build one.'}
                        tip={rows.length === 0 ? "Customer in the showroom? Use Store Walk Quote on your phone. At the desk, tap “New Quotation”." : ""}
                        tour="quote"
                      />
                    </td>
                  </tr>
                )}
              </tbody>
            </table>
          </div>
        </div>
        </>
        )}
      </div>

      {/* Interactive Quotation Builder Modal */}
      {showForm && (
        <div className="fixed inset-0 bg-black/40 backdrop-blur-sm z-50 flex items-center justify-center p-4">
          <div className="bg-[var(--color-surface)] rounded-2xl border border-[var(--color-border)] w-full max-w-3xl shadow-xl overflow-hidden animate-in fade-in zoom-in duration-150 max-h-[90vh] flex flex-col">
            <div className="px-6 py-4 border-b border-[var(--color-border)] flex items-center justify-between bg-[var(--color-surface-muted)] shrink-0">
              <div>
                <h3 className="font-heading font-bold text-base text-[var(--color-text)]">
                  {editing ? "Edit Quotation" : "Multi-Division Quotation Builder"}
                </h3>
                <p className="text-xs text-[var(--color-text-muted)]">Linked directly to live stock & pricing catalogue</p>
              </div>
              <button onClick={() => setShowForm(false)} className="p-1 rounded-lg text-[var(--color-text-muted)] hover:bg-[var(--color-surface)]">
                <X size={18} />
              </button>
            </div>

            <div className="p-6 overflow-y-auto space-y-4">
              {/* Who it's for: one customer (and project), not a typed name */}
              <div>
                <label className="block text-xs font-semibold text-[var(--color-text-muted)] mb-1">Customer &amp; project *</label>
                {!form.customer_id && form.customer && form.phone && (
                  <div className="text-xs text-[var(--color-warning)] mb-1.5" data-testid="quote-unlinked">
                    Typed as “{form.customer}”{form.phone ? ` · ${form.phone}` : ""} — not linked to a customer. Pick or add them below to link it.
                  </div>
                )}
                <CustomerProjectPicker includeWalkIns customerId={form.customer_id} projectId={form.project_id} division={form.division}
                                       onChange={onPick} testid="quote-cpp" />
                {!form.customer_id && (
                  <NameOnlyCustomer value={form.phone ? "" : form.customer} testid="quote-name-only"
                                    onSave={(n) => setForm((f) => ({ ...f, customer: n, customer_id: "", project_id: "", phone: "" }))} />
                )}
              </div>

              {/* Basic Quote Header Information */}
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
                <div>
                  <label className="block text-xs font-semibold text-[var(--color-text-muted)] mb-1">Quote #</label>
                  <div
                    className="w-full px-3 py-2 text-sm rounded-xl border border-[var(--color-border)] bg-[var(--color-surface)] font-mono flex items-center gap-2 text-[var(--color-text-muted)]"
                    title="Given by the system when the quotation is saved; it can't be typed or changed"
                    aria-readonly="true"
                    data-testid="quote-no-readonly"
                  >
                    <Lock size={12} aria-hidden="true" className="shrink-0" />
                    <span className={form.quote_no ? "text-[var(--color-text)]" : "italic font-sans"}>{form.quote_no || "Given on save"}</span>
                  </div>
                </div>
                <div>
                  <label className="block text-xs font-semibold text-[var(--color-text-muted)] mb-1">Division</label>
                  <select
                    aria-label="Division"
                    value={form.division}
                    onChange={(e) => setForm({ ...form, division: e.target.value })}
                    className="w-full px-3 py-2 text-sm rounded-xl border border-[var(--color-border)] outline-none focus:border-[var(--color-primary)] bg-[var(--color-surface)] font-semibold text-[var(--color-primary)]"
                  >
                    {form.division && !divisions.some((d) => d.slug === form.division) && <option value={form.division}>{form.division}</option>}
                    {divisions.map((d) => (
                      <option key={d.id} value={d.slug}>{d.name}</option>
                    ))}
                  </select>
                </div>
              </div>

              <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
                <div>
                  <label htmlFor="quote-form-reference" className="block text-xs font-semibold text-[var(--color-text-muted)] mb-1">Architect / Reference</label>
                  {/* Pick the architect or referral to link them (kept whoever the customer is, a name-only one too); or type. */}
                  <ReferencePicker id="quote-form-reference" testId="quote-form-reference"
                                   value={{ reference: form.reference || "", reference_type: form.reference_type || "", reference_id: form.reference_id || "" }}
                                   onChange={(r) => setForm((f) => ({ ...f, ...r }))} />
                </div>
                <div>
                  {/* Owner (Salesforce: a lookup to a User). Blank on a new quotation = the person saving it. */}
                  <label className="block text-xs font-semibold text-[var(--color-text-muted)] mb-1">Prepared by</label>
                  <StaffPicker value={form.by_user || ""} onChange={(name) => setForm((f) => ({ ...f, by_user: name }))}
                               placeholder={editing ? "Pick a team member…" : "You (pick to change)"} testId="quote-form-by-user" />
                  <TeamCredit ownerName={form.by_user} value={form.team_credit}
                              onChange={(team_credit) => setForm((f) => ({ ...f, team_credit }))} testId="quote-form-team" />
                </div>
                <div>
                  <label className="block text-xs font-semibold text-[var(--color-text-muted)] mb-1">GST %</label>
                  <GstRateInput value={form.tax_pct ?? ""} onChange={(v) => setForm({ ...form, tax_pct: v })}
                                defaultLabel={editing ? "" : "Division's rate"} testId="quote-form-gst" />
                </div>
                <div>
                  <label className="block text-xs font-semibold text-[var(--color-text-muted)] mb-1">Quote Stage</label>
                  <select
                    aria-label="Stage"
                    value={form.stage}
                    onChange={(e) => setForm({ ...form, stage: e.target.value })}
                    className="w-full px-3 py-2 text-sm rounded-xl border border-[var(--color-border)] outline-none focus:border-[var(--color-primary)] bg-[var(--color-surface)]"
                  >
                    {STAGES.map((s) => (
                      <option key={s}>{s}</option>
                    ))}
                  </select>
                </div>
              </div>

              {/* Line Items Section */}
              <div className="pt-2">
                <div className="flex items-center justify-between mb-2">
                  <div className="flex items-center gap-2">
                    <Package size={16} className="text-[var(--color-primary)]" />
                    <h4 className="font-bold text-sm text-[var(--color-text)]">Inventory Line Items</h4>
                  </div>
                  <div className="flex items-center">
                  <button
                    type="button"
                    onClick={addLineItem}
                    className="flex items-center gap-1 text-xs font-semibold text-[var(--color-primary)] bg-[var(--color-primary-soft)] px-3 py-1.5 rounded-lg hover:opacity-90 transition"
                  >
                    <Plus size={14} />
                    Add Product / Stock Item
                  </button>
                  <button
                    type="button"
                    onClick={() => setGallery(true)}
                    className="ml-2 flex items-center gap-1 text-xs font-semibold text-[var(--color-primary)] border border-[var(--color-primary)] px-3 py-1.5 rounded-lg hover:bg-[var(--color-primary-soft)] transition"
                    data-testid="quote-form-gallery"
                  >
                    <LayoutGrid size={14} />
                    Choose by picture
                  </button>
                  </div>
                </div>

                <div className="space-y-2 border border-[var(--color-border)] rounded-xl p-3 bg-[var(--color-surface-muted)]">
                  {form.line_items.map((item, idx) => (
                    <div key={idx} className="bg-[var(--color-surface)] p-3 rounded-lg border border-[var(--color-border)] grid grid-cols-12 gap-2 items-center text-xs"
                         data-testid={`quote-line-${idx}`}>
                      {/* SKU / Stock Picker — the full width on a phone, so the search and its list are usable there */}
                      <div className="col-span-12 sm:col-span-4">
                        <label className="text-[10px] text-[var(--color-text-muted)] font-mono uppercase mb-0.5 flex items-center gap-1.5">
                          {item.thumb && <img src={item.thumb} alt="" className="w-7 h-7 rounded object-cover border" />}
                          Stock Item / SKU
                        </label>
                        <ProductPicker
                          onPick={(inv) => pickProduct(idx, inv)}
                          autoFocus={idx === form.line_items.length - 1 && !item.sku && !item.name}
                          placeholder={item.sku ? `${item.sku} · search to change…` : "Search name, category, colour, vendor…"}
                          testId={`quote-line-${idx}-picker`}
                          division={form.division}
                        />
                        {item.sku && (
                          <div className="mt-1 flex items-center gap-1 text-[10px] font-mono text-[var(--color-text-muted)]">
                            <span className="truncate">{item.sku}</span>
                            <button type="button" onClick={() => updateLineItem(idx, "sku", "")} className="text-[var(--color-primary)] font-sans font-semibold">
                              Custom item
                            </button>
                          </div>
                        )}
                        {(stockSplit[idx] || (specQuote && item.sku && !item.behavior)) && <div className="mt-1"><StockSplit option={!stockSplit[idx]} split={stockSplit[idx]} testId={`quote-line-${idx}-stock`} /></div>}
                        <input
                          type="text"
                          placeholder="Item description"
                          value={item.name}
                          onChange={(e) => updateLineItem(idx, "name", e.target.value)}
                          className="w-full px-2 py-1 rounded border border-[var(--color-border)] mt-1 text-sm sm:text-[11px]"
                        />
                      </div>

                      {/* Unit Price */}
                      <div className="col-span-5 sm:col-span-2">
                        <label className="text-[10px] text-[var(--color-text-muted)] font-mono uppercase block mb-0.5" title="Before GST. A stock item's rate comes from its MRP; typing a rate keeps yours.">Rate (₹, pre-GST)</label>
                        <CurrencyInput
                          value={item.unit_price}
                          onChange={(n) => updateLineItem(idx, "unit_price", n)}
                          className="w-full px-2 py-1.5 rounded-md border border-[var(--color-border)] font-mono text-xs"
                        />
                      </div>

                      {/* Quantity (an area in sft for a division priced that way, e.g. MAP) */}
                      <div className="col-span-3 sm:col-span-2">
                        <label className="text-[10px] text-[var(--color-text-muted)] font-mono uppercase block mb-0.5">
                          {lineFields.area_priced ? "Area (sft)" : "Qty"}
                        </label>
                        <input
                          type="number"
                          value={item.qty}
                          onChange={(e) => updateLineItem(idx, "qty", +e.target.value)}
                          className="w-full px-2 py-1.5 rounded-md border border-[var(--color-border)] font-mono text-xs"
                        />
                      </div>

                      {/* Line Amount (its own row under the numbers on a phone) */}
                      <div className="col-span-12 sm:col-span-3 text-right order-last sm:order-none">
                        <label className="text-[10px] text-[var(--color-text-muted)] font-mono uppercase block mb-0.5">Amount (pre-GST)</label>
                        <div className="font-mono font-bold text-[var(--color-text)] py-1.5">{inrFull(item.total_amount || 0)}</div>
                      </div>

                      {/* Remove button */}
                      <div className="col-span-1 text-center">
                        <button type="button" onClick={() => removeLineItem(idx)} className="p-1 text-red-500 hover:bg-red-50 rounded">
                          <X size={15} />
                        </button>
                      </div>

                      {/* Location/Room (printed with subtotals, same as the Quote Workspace's "group") and
                          the division's own fields — MAP's Finish/Colour, Furniture's Colour/Size, … */}
                      <div className="col-span-12 grid grid-cols-2 sm:grid-cols-4 gap-2 pt-1 border-t border-dashed border-[var(--color-border)]">
                        <div>
                          <label className="text-[10px] text-[var(--color-text-muted)] font-mono uppercase block mb-0.5">Location / Room</label>
                          <input
                            type="text"
                            value={item.group || ""}
                            onChange={(e) => updateLineItem(idx, "group", e.target.value)}
                            placeholder="e.g. Living Room"
                            className="w-full px-2 py-1.5 rounded-md border border-[var(--color-border)] text-xs"
                            data-testid={`quote-line-${idx}-group`}
                          />
                        </div>
                        {lineFields.spec_fields.map((f) => (
                          <div key={f.key}>
                            <label className="text-[10px] text-[var(--color-text-muted)] font-mono uppercase block mb-0.5">{f.label}</label>
                            {f.list ? (
                              <PicklistSelect list={f.list} value={item.specs?.[f.key] || ""}
                                             onChange={(v) => updateLineSpec(idx, f.key, v)}
                                             className="w-full px-2 py-1.5 rounded-md border border-[var(--color-border)] text-xs"
                                             testId={`quote-line-${idx}-spec-${f.key}`} />
                            ) : (
                              <input
                                type="text"
                                value={item.specs?.[f.key] || ""}
                                onChange={(e) => updateLineSpec(idx, f.key, e.target.value)}
                                className="w-full px-2 py-1.5 rounded-md border border-[var(--color-border)] text-xs"
                                data-testid={`quote-line-${idx}-spec-${f.key}`}
                              />
                            )}
                          </div>
                        ))}
                      </div>
                    </div>
                  ))}

                  {wsLines.length > 0 && (
                    <div className="rounded-lg border border-dashed border-[var(--color-border)] p-3 text-xs" data-testid="quote-ws-lines">
                      <div className="flex items-center justify-between mb-1">
                        <span className="font-semibold">{wsLines.length} line{wsLines.length > 1 ? "s" : ""} added in the Quote Workspace</span>
                        {editing && <Link to={`/quotes/ws/${editing.id}`} className="text-[var(--color-primary)] font-semibold">Edit in workspace →</Link>}
                      </div>
                      {wsLines.slice(0, 6).map((l) => (
                        <div key={l.id} className="flex justify-between gap-2 text-[var(--color-text-muted)]">
                          <span className="truncate">{l.description || l.sku}</span>
                          <span className="font-mono shrink-0">{inrFull(l.amount || 0)}</span>
                        </div>
                      ))}
                    </div>
                  )}
                  {form.line_items.length === 0 && wsLines.length === 0 && (
                    <div className="text-center py-6 text-[var(--color-text-muted)] text-xs">No items added yet. Click "Add Product" to populate quotation line items.</div>
                  )}
                </div>
              </div>

              {/* Remarks & terms: one point per line, printed numbered on the quotation */}
              <TermsEditor terms={form.terms || []} onChange={(terms) => setForm((f) => ({ ...f, terms }))}
                           locked={isAdmin || !editing ? [] : (editing.terms?.length ? editing.terms
                             : String(editing.remarks || "").split("\n").map((t) => t.trim()).filter(Boolean))} />
            </div>

            {/* Modal Footer with Grand Total */}
            <div className="px-6 py-4 border-t border-[var(--color-border)] flex items-center justify-between bg-[var(--color-surface-muted)] shrink-0">
              <div>
                <span className="text-[10px] uppercase font-mono tracking-wider text-[var(--color-text-muted)] block">Items before GST</span>
                <span className="font-mono text-xl font-bold text-[var(--color-primary)]" data-testid="quote-form-subtotal">
                  {inrFull(form.line_items.reduce((a, it) => a + lineAmount(it), 0) + wsLines.reduce((a, l) => a + (Number(l.amount) || 0), 0))}
                </span>
                <span className="block text-[10px] text-[var(--color-text-muted)]">GST, discount approval and the grand total are worked out on save.</span>
              </div>

              <div className="flex items-center gap-3">
                <div>
                  <label className="text-[10px] text-[var(--color-text-muted)] font-mono uppercase block mb-0.5">Discount % (optional)</label>
                  <input
                    type="number"
                    min="0"
                    max="100"
                    value={overallDiscountPct || ""}
                    placeholder="0"
                    onChange={(e) => setOverallDiscountPct(Math.min(100, Math.max(0, +e.target.value || 0)))}
                    className="w-20 px-2 py-1.5 rounded-md border border-[var(--color-border)] font-mono text-xs"
                    data-testid="quote-form-discount-pct"
                  />
                </div>
                <button
                  type="button"
                  onClick={() => setShowForm(false)}
                  className="px-4 py-2 text-xs font-semibold rounded-xl border border-[var(--color-border)] bg-[var(--color-surface)] hover:bg-[var(--color-surface-muted)] transition"
                >
                  Cancel
                </button>
                <button
                  type="button"
                  onClick={save}
                  disabled={saving}
                  data-testid="quote-save"
                  className="px-5 py-2 text-xs font-semibold rounded-xl bg-[var(--color-primary)] text-white hover:opacity-90 transition shadow-sm disabled:opacity-60"
                >
                  {saving ? "Saving…" : "Save Quotation"}
                </button>
              </div>
            </div>
          </div>
        </div>
      )}
    {gallery && <ProductGallery title="Choose products by picture" onClose={() => setGallery(false)} onAdd={addFromGallery} testId="quote-form-gallery-dialog" division={form.division} />}
    </>
  );
}

const CLOSED_QUOTE = ["won", "lost", "cancelled", "adv received"];

// Same rule as lifecycle.quote_expired: an open quote past its validity date.
function isExpired(q) {
  if (!q.valid_until) return false;
  const closed = CLOSED_QUOTE.includes(String(q.status || "").toLowerCase())
    || CLOSED_QUOTE.includes(String(q.stage || "").toLowerCase());
  return !closed && q.valid_until < todayIST();
}

// Common points to add with one click; each stays editable once added.
const COMMON_TERMS = [
  "50% advance with order, balance before delivery",
  "Prices are before GST; GST extra at the applicable rate",
  "Delivery within 30–45 days of advance and drawing approval",
  "Installation included",
  "Transport and unloading extra at actuals",
  "1 year warranty against manufacturing defects",
  "Quotation valid for 30 days",
];

// `locked`: points already saved on this quotation. Only an admin may
// remove or reword them (the server enforces the same rule); for everyone
// else they're read-only, though they can still be reordered.
function TermsEditor({ terms, onChange, locked = [] }) {
  const lockedFlags = (() => {
    const left = [...locked];
    return terms.map((t) => {
      const k = left.indexOf(t);
      if (k === -1) return false;
      left.splice(k, 1);
      return true;
    });
  })();
  const set = (i, v) => onChange(terms.map((t, j) => (j === i ? v : t)));
  const remove = (i) => onChange(terms.filter((_, j) => j !== i));
  const move = (i, by) => {
    const j = i + by;
    if (j < 0 || j >= terms.length) return;
    const next = [...terms];
    [next[i], next[j]] = [next[j], next[i]];
    onChange(next);
  };
  const add = (text = "") => onChange([...terms, text]);
  const unused = COMMON_TERMS.filter((c) => !terms.some((t) => t.trim().toLowerCase() === c.toLowerCase()));
  return (
    <div data-testid="quote-terms">
      <div className="flex items-center justify-between mb-1">
        <label className="block text-xs font-semibold text-[var(--color-text-muted)]">Remarks & Terms</label>
        <span className="text-[11px] text-[var(--color-text-muted)]">
          {terms.length ? `${terms.length} point${terms.length === 1 ? "" : "s"}` : "Printed as a numbered list"}
          {lockedFlags.some(Boolean) && " · saved remarks can only be changed by an admin"}
        </span>
      </div>
      <ol className="space-y-2">
        {terms.map((t, i) => (
          <li key={i} className="flex items-start gap-2" data-testid={`quote-term-${i}`}>
            <span className="mt-2 w-5 text-right text-xs font-mono text-[var(--color-text-muted)]">{i + 1}.</span>
            <textarea
              rows={1}
              value={t}
              readOnly={lockedFlags[i]}
              title={lockedFlags[i] ? "Saved remark: only an admin can change or remove it" : undefined}
              autoFocus={t === "" && i === terms.length - 1}
              onChange={(e) => set(i, e.target.value)}
              onKeyDown={(e) => { if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); add(); } }}
              placeholder="e.g. 1 year warranty against manufacturing defects"
              aria-label={`Remark ${i + 1}`}
              className={`flex-1 px-3 py-2 text-sm rounded-xl border border-[var(--color-border)] outline-none focus:border-[var(--color-primary)] resize-y min-h-[38px] ${lockedFlags[i] ? "bg-[var(--color-surface-muted)] text-[var(--color-text-muted)]" : ""}`}
            />
            <div className="flex flex-col">
              <button type="button" aria-label="Move up" onClick={() => move(i, -1)} disabled={i === 0} className="p-0.5 disabled:opacity-30"><ChevronUp size={14} /></button>
              <button type="button" aria-label="Move down" onClick={() => move(i, 1)} disabled={i === terms.length - 1} className="p-0.5 disabled:opacity-30"><ChevronDown size={14} /></button>
            </div>
            {lockedFlags[i] ? (
              <span className="mt-1.5 p-1 text-[var(--color-text-muted)]" title="Saved remark: only an admin can change or remove it" data-testid={`quote-term-locked-${i}`}><Lock size={14} /></span>
            ) : (
              <button type="button" aria-label={`Remove remark ${i + 1}`} onClick={() => remove(i)} className="mt-1.5 p-1 rounded text-[var(--color-danger)] hover:bg-[var(--color-danger)]/10"><Trash2 size={14} /></button>
            )}
          </li>
        ))}
      </ol>
      <div className="mt-2 flex flex-wrap items-center gap-2">
        <button type="button" onClick={() => add()} className="inline-flex items-center gap-1 px-3 py-1.5 text-xs font-semibold rounded-lg border border-[var(--color-border)] hover:bg-[var(--color-surface-muted)]" data-testid="quote-term-add">
          <Plus size={13} /> Add remark
        </button>
        {unused.map((c) => (
          <button key={c} type="button" onClick={() => add(c)} title="Add this point"
                  className="px-2.5 py-1 text-[11px] rounded-full bg-[var(--color-primary-soft)] text-[var(--color-primary)] hover:opacity-80">
            + {c}
          </button>
        ))}
      </div>
    </div>
  );
}
