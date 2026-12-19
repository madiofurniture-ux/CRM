import { useEffect, useState, useMemo } from "react";
import { Link, useNavigate, useSearchParams } from "react-router-dom";
import usePersistedState from "@/hooks/usePersistedState";
import * as looks from "@/lib/stockLooks";
import Topbar from "@/components/Topbar";
import StageBadge from "@/components/StageBadge";
import SearchSelect from "@/components/SearchSelect";
import { downloadPdf, downloadFile } from "@/lib/pdf";
import api from "@/lib/api";
import { inrFull, fmtDate } from "@/lib/format";
import { Package, Grid3x3, List, X, Tag, History, Images, FileUp, AlertTriangle, PackageX, Clock, ExternalLink, ScanLine, Zap, Layers, FolderTree } from "lucide-react";
import { toast } from "sonner";
import { useAuth } from "@/context/AuthContext";
import { useTenantConfig } from "@/context/TenantConfigContext";
import TallyStockCompare from "@/components/TallyStockCompare";
import StockPictures from "@/components/stock/StockPictures";
import NewItemPictures, { uploadExtraPictures } from "@/components/stock/NewItemPictures";
import QuickPhoto from "@/components/stock/QuickPhoto";
import SetForm from "@/components/stock/SetForm";
import ManageCategoriesDialog from "@/components/stock/ManageCategoriesDialog";
import { reloadPicklists } from "@/hooks/usePicklists";
import { draftSet } from "@/lib/setDraft";
import BulkPicturesDialog from "@/components/stock/BulkPicturesDialog";
import StockDocumentDialog from "@/components/stock/StockDocumentDialog";
import StockCategoriesDialog from "@/components/stock/StockCategoriesDialog";
import StockStatusesDialog from "@/components/stock/StockStatusesDialog";
import PlacesEditor, { placesTotal, stockPlaces } from "@/components/stock/PlacesEditor";
import CurrencyInput from "@/components/CurrencyInput";
import SoldOutDialog from "@/components/stock/SoldOutDialog";
import CodeScanner, { canScanCodes } from "@/components/stock/CodeScanner";
import QuickAddItem from "@/components/stock/QuickAddItem";
import CategoryPicker from "@/components/stock/CategoryPicker";
import { codeFromScan } from "@/lib/scanTarget";
import { qtyAt, siteSplitLabel } from "@/lib/stockSites";

// Dimensions line for cards/list: always shown from the canonical mm values,
// in the unit the item was entered in.
const dimsLabel = (r) => {
  const d = [r.width_mm, r.height_mm, r.depth_mm];
  if (d.every((x) => x === null || x === undefined || x === "")) return "";
  const u = r.dimension_unit === "in" ? "in" : "mm";
  const f = (x) => (x === null || x === undefined || x === "" ? "–" : u === "in" ? +(x / 25.4).toFixed(1) : +x);
  return `${f(d[0])} × ${f(d[1])} × ${f(d[2])} ${u} (W×H×D)`;
};

const ACTION_LABEL = { create: "Created", update: "Edited", delete: "Deleted" };
const FIELD_LABEL = { qty: "Qty", cost: "Cost", mrp: "MRP", margin: "Margin", location: "Location", status: "Status",
  width_mm: "Width mm", height_mm: "Height mm", depth_mm: "Depth mm", name: "Name", sku: "SKU", vendor_code: "Vendor code" };

// Admin-only change history for one item (server: GET /activities is admin-only).
function ItemHistory({ itemId }) {
  const [rows, setRows] = useState(null);
  useEffect(() => {
    let live = true;
    api.get("/activities", { params: { entity: "inventory", entity_id: itemId }, skipCache: true })
      .then(({ data }) => { if (live) setRows(data); })
      .catch(() => { if (live) setRows([]); });
    return () => { live = false; };
  }, [itemId]);
  if (rows === null) return <div className="text-xs text-[var(--ink-3)]">Loading history…</div>;
  if (rows.length === 0) return <div className="text-xs text-[var(--ink-3)]">No recorded changes yet.</div>;
  return (
    <ul className="space-y-1.5 max-h-40 overflow-y-auto" data-testid="item-history">
      {rows.map((r) => {
        const keys = Object.keys(r.after || {}).filter((k) => FIELD_LABEL[k]);
        return (
          <li key={r.id} className="text-xs border-l-2 border-[var(--border)] pl-2">
            <b>{ACTION_LABEL[r.action] || r.action}</b> by {r.by_user || "—"} · {fmtDate(r.at)}
            {r.action === "update" && keys.map((k) => (
              <div key={k} className="text-[var(--ink-2)]">{FIELD_LABEL[k]}: {String(r.before?.[k] ?? "—")} → {String(r.after?.[k] ?? "—")}</div>
            ))}
          </li>
        );
      })}
    </ul>
  );
}

const STATUSES = ["In Stock", "Display", "Sold", "Missing", "Reserved"];   // = lifecycle.INVENTORY_STATUSES (the one list)

// Dimensions are always STORED in mm (the price-tag PDF and every report read
// *_mm directly). This toggle only changes the unit they are entered and shown
// in — see InventoryBase.dimension_unit server-side.
const MM_PER_INCH = 25.4;
const toDisplay = (mm, unit) =>
  mm === null || mm === undefined || mm === "" ? "" :
    unit === "in" ? +(mm / MM_PER_INCH).toFixed(2) : mm;
const toMm = (value, unit) => {
  if (value === "" || value === null || value === undefined) return null;
  const n = parseFloat(value);
  if (!Number.isFinite(n)) return null;
  return unit === "in" ? +(n * MM_PER_INCH).toFixed(1) : n;
};

// `cost` and `margin` are absent from the response entirely unless the viewer
// is admin/accountant (server.py redact_inventory) — so, exactly like
// vendorLabel above, display logic never needs its own role check. It shows
// what it was given. Note this must test for presence, not truthiness: a
// genuine cost of 0 is a real value, not a hidden one.
const canSeeCost = (rows) => rows.some((r) => "cost" in r);

// A row's `vendor` (name) key is only present at all when the API decided this
// viewer may see it (admin/accountant) — see server.py's redact_vendor_field.
// So display logic never needs its own role check; it just shows what's there.
const PAGE_SIZE = 120;                  // items drawn at a time; "Show more" adds the next page
const MAX_TAGS = 300;                    // price tags per print (the server's limit too)
const NO_CATEGORY = "__none__";          // the category filter's "No category" choice
const vendorLabel = (r) => [r.vendor_code, r.vendor].filter(Boolean).join(" · ");
// Sold out = nothing left to sell: no pieces on hand, or marked Sold (by hand, or every piece held by orders).
// The stock list leaves these out unless asked (docs/STOCK_SOLD_OUT.md "Hidden from the stock list").
// Vendor-catalogue items are never stock, so never sold out.
const isSoldOut = (r) => !r.virtual && (r.status === "Sold" || Number(r.qty) <= 0);
// Quick add (docs/INVENTORY_REVAMP_PLAN.md step 5): an item may be saved before its supplier is known; it is
// listed as "Vendor missing" until one is picked. A Receive goods item with no PO vendor carries "-".
const vendorMissing = (r) => !r.virtual && !(r.vendor_id || "").trim() && ["", "-"].includes((r.vendor_code || "").trim());


// The barcode price tag is a server-rendered PDF and the API is bearer-token
// authed, so it has to be fetched as a blob — a plain link or window.open
// would arrive unauthenticated. Same pattern as QuoteBuilder's quote PDF.
async function openPriceTag(item) {
  try {
    await downloadPdf(`/inventory/${item.id}/price-tag.pdf`, `Price tag ${item.sku || item.name || ""}`);
  } catch {
    toast.error("Could not generate the price tag");
  }
}

// On a phone, "Add Item" opens Quick add (docs/STOCK_QUICK_ADD.md); its "More fields" link opens the full form.
const onPhone = () => typeof window !== "undefined" && !!window.matchMedia?.("(max-width: 639px)")?.matches;

// Location color legend — color is always paired with the name/code, never
// the only identifier. Matches lc.normalize_location()'s canonical labels.
const LOCATION_COLORS = [
  { match: /ground floor/i, code: "GF", color: "#3B82F6" },
  { match: /1st floor/i, code: "F1", color: "#10B981" },
  { match: /2nd floor/i, code: "F2", color: "#EAB308" },
  { match: /warehouse/i, code: "WH", color: "#EF4444" },
  { match: /dispatch/i, code: "DSP", color: "#8B5CF6" },
];
function locationBadge(location) {
  const loc = String(location || "");
  const hit = LOCATION_COLORS.find((l) => l.match.test(loc));
  if (!hit) return loc || null;
  return <span className="inline-flex items-center gap-1"><span className="w-2 h-2 rounded-full shrink-0" style={{ background: hit.color }} />{loc} <span className="text-[10px] text-[var(--ink-3)]">({hit.code})</span></span>;
}

// One badge for an item in one place; for an item split across places, each with how many are there.
function placesBadges(item) {
  if (!(item.places || []).length) return locationBadge(item.location);
  return (
    <span className="inline-flex flex-col gap-0.5" data-testid="item-places">
      {stockPlaces(item).map((p) => (
        <span key={p.location} className="inline-flex items-center gap-1"><b className="font-mono">{p.qty}</b>× {locationBadge(p.location)}</span>
      ))}
    </span>
  );
}

function EmptyNote({ total, filtersOn, onClear, hiddenSold = 0, onShowSold }) {
  if (!total) return "No inventory items";
  if (hiddenSold && !filtersOn) {
    return (
      <span>
        Everything here is sold out.{" "}
        <button type="button" onClick={onShowSold} className="text-[var(--brand)] underline" data-testid="inv-empty-show-sold">Show sold out items</button>
      </span>
    );
  }
  if (!filtersOn) return "No inventory items";
  return (
    <span>
      None of the {total} items match these filters.{" "}
      <button type="button" onClick={onClear} className="text-[var(--brand)] underline" data-testid="inv-empty-clear">Clear filters</button>
    </span>
  );
}

export default function Inventory() {
  const { user: authUser, canDo } = useAuth();
  const canEditStock = canDo("inventory", "edit");
  const [bulkPics, setBulkPics] = useState(false);
  const [stockDoc, setStockDoc] = useState(false);
  const isAdmin = authUser?.role === "admin";
  const [rows, setRows] = useState([]);
  const [vendors, setVendors] = useState([]);
  const [floors, setFloors] = useState([]);
  const [search, setSearch] = useState("");
  const [fStatus, setFStatus] = usePersistedState("inventory.status", "All");
  const [fCat, setFCat] = usePersistedState("inventory.category", "All");
  const [fLoc, setFLoc] = usePersistedState("inventory.location", "All");
  const [fDiv, setFDiv] = usePersistedState("inventory.division", "All");
  const [fColour, setFColour] = usePersistedState("inventory.colour", "All");
  const [fFinish, setFFinish] = usePersistedState("inventory.finish", "All");
  const [fixCats, setFixCats] = useState(false);
  const [fixStatuses, setFixStatuses] = useState(false);
  // Row selection for the bulk actions (Mark sold out, price tags), as in a Salesforce list view.
  const [selected, setSelected] = useState(() => new Set());
  const [soldOut, setSoldOut] = useState(null);            // ids being marked sold out
  const [makingSet, setMakingSet] = useState(null);        // a set drafted from the ticked pieces
  const [manageCats, setManageCats] = useState(false);      // Inventory → Categories
  // Which sets each piece belongs to ({sku: [set code]}), for the "In set" note on the cards.
  const [setsBySku, setSetsBySku] = useState({});
  const loadSets = () => api.get("/product-sets", { skipCache: true }).then(({ data }) => {
    const m = {};
    (Array.isArray(data) ? data : data?.rows || []).forEach((st) => (st.components || []).forEach((c) => {
      (m[c.sku] = m[c.sku] || []).push(st.sku);
    }));
    setSetsBySku(m);
  }).catch(() => setSetsBySku({}));
  // "Not updated in N days" (GET /inventory/not-updated): stock still showing that nobody has touched since.
  const [staleDays, setStaleDays] = usePersistedState("inventory.staleDays", 0);
  const [stale, setStale] = useState(null);
  const [params, setParams] = useSearchParams();
  const [view, setView] = usePersistedState("inventory.view", "grid");
  // Stock sites (Kondapur, Bollaram: docs/STOCK_SITES.md). With two or more, the list can show one site's stock.
  const [sites, setSites] = useState([]);
  const [fSite, setFSite] = useState("All");
  const multiSite = sites.length > 1;
  // Long lists draw a page at a time; phones fold the filters behind one button.
  const [limit, setLimit] = useState(PAGE_SIZE);
  const [filtersOpen, setFiltersOpen] = useState(false);
  const [show, setShow] = useState(false);
  const [editingId, setEditingId] = useState(null); // null = creating, else the item id being edited
  const [saving, setSaving] = useState(false);
  // null = not creating. Same inline-create pattern the Lead modal uses for
  // Architects: the sub-form lives inside the parent modal so creating a
  // vendor never discards the half-filled item form around it.
  const [vendorDraft, setVendorDraft] = useState(null);
  const [quickAdd, setQuickAdd] = useState(false);
  const [savingVendor, setSavingVendor] = useState(false);

  const saveVendor = async () => {
    const name = (vendorDraft?.name || "").trim();
    if (!name) { toast.error("Vendor name is required"); return; }
    setSavingVendor(true);
    try {
      const { data } = await api.post("/vendors", { name });
      setVendors((v) => [data, ...v]);
      // `code` is assigned server-side (lc.next_vendor_code), so it is read
      // back off the response rather than guessed here.
      setForm((f) => ({ ...f, vendor_id: data.id, vendor: data.name || "", vendor_code: data.code || "" }));
      setVendorDraft(null);
      toast.success(`Vendor ${data.code} created`);
    } catch (e) {
      toast.error(e?.response?.data?.detail?.toString?.() || "Could not create vendor");
    } finally { setSavingVendor(false); }
  };
  const empty = {
    sku: "", name: "", category: "", division: "", vendor_id: "", vendor: "", vendor_code: "", model_no: "",
    qty: 1, cost: 0, mrp: 0, margin: 0, status: "In Stock", location: "", image_url: "", pictures: [],
    width_mm: "", height_mm: "", depth_mm: "", dimension_unit: "mm", material_finish: "", dimensions: "",
    colour: "", finish: "", price_tiers: [], places: [], reorder_level: "", reorder_qty: "",
  };
  const [form, setForm] = useState(empty);
  const { divisions: divisionRoster, divisionLabel } = useTenantConfig();
  // A new item left without a code gets the next one in its division's series on save (docs/STOCK_SKU.md);
  // the form shows which code that would be. Nothing is handed out until the item is saved.
  const [nextSku, setNextSku] = useState("");
  useEffect(() => {
    if (!show || editingId) { setNextSku(""); return undefined; }
    let live = true;
    const q = form.division ? `?division=${encodeURIComponent(form.division)}` : "";
    api.get(`/inventory/next-sku${q}`, { skipCache: true })
      .then(({ data }) => { if (live) setNextSku(data?.sku || ""); })
      .catch(() => { if (live) setNextSku(""); });
    return () => { live = false; };
  }, [show, editingId, form.division]);

  const vendorOptions = useMemo(() => vendors.map((v) => ({
    id: v.id,
    name: v.name || v.code,
    label: v.name ? `${v.code} — ${v.name}` : v.code,
    code: v.code,
  })), [vendors]);

  const openEdit = (item) => {
    // copy only the editable fields so stray keys (id/created_at) never round-trip into the form
    setForm({
      sku: item.sku || "", name: item.name || "", category: item.category || "", division: item.division || "",
      vendor_id: item.vendor_id || "", vendor: item.vendor || "", vendor_code: item.vendor_code || "",
      model_no: item.model_no || "", qty: item.qty ?? 1,
      // Only carried into the form when the API actually sent them. A viewer
      // without cost access must not resubmit cost/margin as 0 on an
      // unrelated edit and silently wipe the real figures.
      ...("cost" in item ? { cost: item.cost ?? 0 } : {}),
      ...("margin" in item ? { margin: item.margin ?? 0 } : {}),
      mrp: item.mrp ?? 0,
      status: item.status || "In Stock", location: item.location || "", image_url: item.image_url || "",
      width_mm: item.width_mm ?? "", height_mm: item.height_mm ?? "", depth_mm: item.depth_mm ?? "",
      dimension_unit: item.dimension_unit || "mm", material_finish: item.material_finish || "", dimensions: item.dimensions || "",
      colour: item.colour || "", finish: item.finish || "",
      price_tiers: item.price_tiers || [], places: item.places || [],
      reorder_level: item.reorder_level ?? "", reorder_qty: item.reorder_qty ?? "",
    });
    setEditingId(item.id);
    setShow(true);
  };

  // Items at or below their reorder level (on hand − held by orders), from the server: GET /inventory/low-stock.
  const [low, setLow] = useState({ rows: [], count: 0, out: 0 });
  const [lowOnly, setLowOnly] = useState(() => params.get("low") === "1");
  const [noVendorOnly, setNoVendorOnly] = useState(false);
  // Sold-out items are left out of the list unless asked for; each visit opens with them hidden.
  const [showSold, setShowSold] = useState(false);
  const lowById = useMemo(() => Object.fromEntries(low.rows.map((r) => [r.id, r])), [low]);
  const loadLow = () => api.get("/inventory/low-stock", { skipCache: true })
    .then(({ data }) => setLow(Array.isArray(data?.rows) ? data : { rows: [], count: 0, out: 0 })).catch(() => {});
  const loadStale = (days) => (days ? api.get(`/inventory/not-updated?days=${days}`, { skipCache: true })
    .then(({ data }) => setStale(data)).catch(() => setStale(null)) : setStale(null));
  const load = async () => { const { data } = await api.get("/inventory"); setRows(data); loadLow(); loadStale(staleDays); };
  useEffect(() => { loadStale(staleDays); }, [staleDays]); // eslint-disable-line react-hooks/exhaustive-deps
  const staleById = useMemo(() => Object.fromEntries((stale?.rows || []).map((r) => [r.id, r])), [stale]);
  const hasTally = rows.some((i) => i.tally_qty !== null && i.tally_qty !== undefined);
  useEffect(() => {
    load();
    api.get("/vendors").then(({ data }) => setVendors(data));
    api.get("/floors").then(({ data }) => setFloors(data));
    api.get("/stock-sites").then(({ data }) => setSites(Array.isArray(data?.sites) ? data.sites : [])).catch(() => setSites([]));
    loadSets();
  }, []); // eslint-disable-line react-hooks/exhaustive-deps

  // The filters narrow each other: the category list (with how many items each holds) is that of the division
  // chosen, and "No category" is a choice of its own, so uncategorised stock can be found and fixed.
  const divisions = useMemo(() => Array.from(new Set(rows.map((r) => r.division).filter(Boolean))).sort(), [rows]);
  const inDivision = useMemo(() => (fDiv === "All" ? rows : rows.filter((r) => (r.division || "") === fDiv)), [rows, fDiv]);
  const categoryCounts = useMemo(() => {
    const m = {};
    inDivision.forEach((r) => { const c = (r.category || "").trim(); m[c] = (m[c] || 0) + 1; });
    return m;
  }, [inDivision]);
  const categories = useMemo(() => Object.keys(categoryCounts).filter(Boolean).sort((a, b) => a.localeCompare(b)), [categoryCounts]);
  const uncategorised = categoryCounts[""] || 0;
  // Colour and finish: the item's own, else read from its material / name (lib/stockLooks.js).
  const colourCounts = useMemo(() => looks.counts(inDivision, "colour"), [inDivision]);
  const finishCounts = useMemo(() => looks.counts(inDivision, "finish"), [inDivision]);
  const colours = useMemo(() => Object.keys(colourCounts).filter(Boolean).sort((a, b) => a.localeCompare(b)), [colourCounts]);
  const finishes = useMemo(() => Object.keys(finishCounts).filter(Boolean).sort((a, b) => a.localeCompare(b)), [finishCounts]);
  // Items carrying an older or blank status (not on the one list): an admin tidies them in Fix statuses.
  // The server counts them over every item (the list stops at its row cap), so an admin is asked whenever any are left.
  const [offListServer, setOffListServer] = useState(null);
  const offListRows = useMemo(() => rows.filter((r) => !r.virtual && !STATUSES.includes(r.status || "")).length, [rows]);
  useEffect(() => {
    if (authUser?.role !== "admin") return;
    api.get("/inventory/statuses/review", { skipCache: true })
      .then(({ data }) => setOffListServer(Number(data?.off_list) || 0))
      .catch(() => setOffListServer(null));
  }, [rows, authUser?.role]); // eslint-disable-line react-hooks/exhaustive-deps
  const offListStatus = offListServer ?? offListRows;

  // Locations come from the data plus the tenant's own Floor records — this
  // app has no fixed warehouse list, floors are configurable on Stock Ledger.
  const locations = useMemo(() => Array.from(new Set([
    ...rows.flatMap((r) => [r.location, ...(r.places || []).map((p) => p.location)]).filter(Boolean),
    ...floors.map((f) => f.name),
  ])).sort(), [rows, floors]);

  const colourOptions = useMemo(() => looks.suggestions(rows, "colour"), [rows]);
  const finishOptions = useMemo(() => looks.suggestions(rows, "finish"), [rows]);

  const filtered = useMemo(() => {
    const q = search.toLowerCase();
    // Asking for Sold, or for low stock (which counts items run out), brings sold-out items back into view.
    const keepSold = showSold || fStatus === "Sold" || lowOnly;
    return rows.filter((r) =>
      (keepSold || !isSoldOut(r)) &&
      (!lowOnly || lowById[r.id]) &&
      (!noVendorOnly || vendorMissing(r)) &&
      (!staleDays || !stale || staleById[r.id]) &&
      (fStatus === "All" || r.status === fStatus) &&
      (fDiv === "All" || (r.division || "") === fDiv) &&
      (fSite === "All" || qtyAt(r, sites, fSite) > 0) &&
      (fCat === "All" || (fCat === NO_CATEGORY ? !(r.category || "").trim() : (r.category || "").trim() === fCat)) &&
      (fColour === "All" || looks.colourOf(r) === (fColour === NO_CATEGORY ? "" : fColour)) &&
      (fFinish === "All" || looks.finishOf(r) === (fFinish === NO_CATEGORY ? "" : fFinish)) &&
      (fLoc === "All" || (r.location || "") === fLoc || (r.places || []).some((p) => p.location === fLoc)) &&
      (!q || (r.name || "").toLowerCase().includes(q) || (r.sku || "").toLowerCase().includes(q) ||
        (r.model_no || "").toLowerCase().includes(q) || vendorLabel(r).toLowerCase().includes(q) ||
        looks.colourOf(r).toLowerCase().includes(q) || looks.finishOf(r).toLowerCase().includes(q))
    );
  }, [rows, search, fStatus, fCat, fColour, fFinish, fLoc, fDiv, lowOnly, lowById, noVendorOnly, staleDays, stale, staleById, showSold, fSite, sites]);
  useEffect(() => { setLimit(PAGE_SIZE); }, [filtered]);
  const pageRows = filtered.slice(0, limit);
  const soldOutCount = useMemo(() => rows.filter(isSoldOut).length, [rows]);
  const noVendorCount = useMemo(() => rows.filter(vendorMissing).length, [rows]);

  // Selection follows the list: an item filtered out of view is no longer selected.
  useEffect(() => {
    setSelected((cur) => {
      if (!cur.size) return cur;
      const shown = new Set(filtered.map((r) => r.id));
      const next = new Set([...cur].filter((id) => shown.has(id)));
      return next.size === cur.size ? cur : next;
    });
  }, [filtered]);
  const toggle = (id) => setSelected((cur) => { const n = new Set(cur); if (n.has(id)) n.delete(id); else n.add(id); return n; });
  const allShown = filtered.length > 0 && filtered.every((r) => selected.has(r.id));
  const toggleAll = () => setSelected(allShown ? new Set() : new Set(filtered.map((r) => r.id)));
  const picked = filtered.filter((r) => selected.has(r.id));

  // Opened from an item's record page: /inventory?edit=<id> opens its edit form.
  useEffect(() => {
    const id = params.get("edit");
    if (!id || !rows.length) return;
    const it = rows.find((r) => r.id === id);
    if (it) openEdit(it);
    const next = new URLSearchParams(params); next.delete("edit"); setParams(next, { replace: true });
  }, [rows, params]); // eslint-disable-line react-hooks/exhaustive-deps

  // Filters are remembered between visits, so a stale pair (say In Stock +
  // a category whose items are all on Display) can hide every item. Say so.
  useEffect(() => {
    if (!rows.length) return;
    if (fDiv !== "All" && !divisions.includes(fDiv)) setFDiv("All");
    if (fCat === NO_CATEGORY ? !uncategorised : (fCat !== "All" && !categories.includes(fCat))) setFCat("All");
    if (fLoc !== "All" && !locations.includes(fLoc)) setFLoc("All");
    if (fColour === NO_CATEGORY ? !colourCounts[""] : (fColour !== "All" && !colours.includes(fColour))) setFColour("All");
    if (fFinish === NO_CATEGORY ? !finishCounts[""] : (fFinish !== "All" && !finishes.includes(fFinish))) setFFinish("All");
  }, [rows.length, categories, divisions, uncategorised, locations, fCat, fLoc, fDiv, setFCat, setFLoc, setFDiv,
      colours, finishes, colourCounts, finishCounts, fColour, fFinish, setFColour, setFFinish]);

  // Price tags for what is listed (use the filters or the search to choose): A4, six to a page, the showroom's layout.
  const [printing, setPrinting] = useState(false);
  const printTags = async (list = filtered) => {
    if (printing || !list.length) return;
    if (list.length > MAX_TAGS) toast.message(`Printing the first ${MAX_TAGS} of ${list.length}. Narrow the list with the filters to choose others.`);
    setPrinting(true);
    try {
      await downloadFile("/inventory/price-tags.pdf", "Price tags.pdf", { ids: list.slice(0, MAX_TAGS).map((r) => r.id), link_base: window.location.origin });
    } catch {
      toast.error("Couldn't make the price tags");
    } finally { setPrinting(false); }
  };

  const filtersOn = showSold || lowOnly || noVendorOnly || !!staleDays || !!search || fStatus !== "All" || fCat !== "All" || fColour !== "All" || fFinish !== "All" || fLoc !== "All" || fDiv !== "All" || fSite !== "All";
  const clearFilters = () => { setShowSold(false); setLowOnly(false); setNoVendorOnly(false); setStaleDays(0); setSearch(""); setFStatus("All"); setFCat("All"); setFColour("All"); setFFinish("All"); setFLoc("All"); setFDiv("All"); setFSite("All"); };

  // One signal for the whole page: whether the API is sending cost at all.
  // An empty inventory has nothing to reveal either way, so it falls through
  // as visible and the server still strips the field from every response.
  const seesCost = rows.length === 0 || canSeeCost(rows);
  const showCost = seesCost;
  const totalMrp = filtered.reduce((a, b) => a + (b.mrp || 0) * qtyAt(b, sites, fSite), 0);
  const totalCost = filtered.reduce((a, b) => a + (b.cost || 0) * qtyAt(b, sites, fSite), 0);

  const save = async () => {
    if (saving) return;
    if (!form.name.trim()) { toast.error("Name is required"); return; }
    if (editingId && !form.sku.trim()) { toast.error("SKU is required"); return; }
    if ((form.qty ?? 0) < 0 || (form.mrp ?? 0) < 0 || (showCost && (form.cost ?? 0) < 0)) { toast.error("Qty and prices cannot be negative"); return; }
    if ([form.reorder_level, form.reorder_qty].some((v) => v !== "" && v != null && !(Number(v) >= 0))) { toast.error("Reorder level and quantity can't be negative"); return; }
    if ((form.places || []).some((p) => !p.location || !(Number(p.qty) > 0))) { toast.error("Give every other place a name and a quantity, or remove it"); return; }
    if (placesTotal(form.places) > (Number(form.qty) || 0)) { toast.error(`The places add up to ${placesTotal(form.places)}, but only ${form.qty} are in stock`); return; }
    if (showCost && form.cost > 0 && form.mrp > 0 && form.mrp < form.cost &&
        !window.confirm("MRP is below the landing cost — this item would sell at a loss. Save anyway?")) return;
    const unit = form.dimension_unit || "mm";
    const { pictures = [], ...rest } = form;
    const payload = {
      ...rest,
      // A new item's main picture is the first one taken; a typed link only when no photo was taken.
      ...(!editingId && pictures.length ? { image_url: pictures[0] } : {}),
      // Converted back to the canonical millimetres regardless of the unit
      // the form happened to be showing.
      width_mm: toMm(form.width_mm, unit),
      height_mm: toMm(form.height_mm, unit),
      depth_mm: toMm(form.depth_mm, unit),
      reorder_level: form.reorder_level === "" || form.reorder_level == null ? null : Number(form.reorder_level),
      reorder_qty: form.reorder_qty === "" || form.reorder_qty == null ? null : Number(form.reorder_qty),
    };
    // Margin is only recomputed by someone who can actually see cost;
    // otherwise neither field is sent at all, leaving the stored values alone.
    if (showCost) {
      payload.margin = form.cost > 0 ? +(((form.mrp - form.cost) / form.cost) * 100).toFixed(2) : 0;
    } else {
      delete payload.cost;
      delete payload.margin;
    }
    setSaving(true);
    try {
      if (editingId) {
        await api.put(`/inventory/${editingId}`, payload);
        toast.success("Item updated");
      } else {
        const { data } = await api.post("/inventory", payload);
        toast.success(data?.sku && !form.sku.trim() ? `Item added as ${data.sku}` : "Item added");
        const missed = await uploadExtraPictures(data?.id, pictures);
        if (missed) toast.error(`${missed} more picture${missed === 1 ? "" : "s"} didn't upload. Open the item to add ${missed === 1 ? "it" : "them"} again.`);
      }
      setShow(false); setForm(empty); setEditingId(null); load();
    } catch (e) { toast.error(e?.response?.data?.detail?.toString?.() || "Save failed"); }
    finally { setSaving(false); }
  };

  const remove = async () => {
    if (!editingId) return;
    if (!window.confirm(`Delete ${form.sku} — ${form.name}? This cannot be undone.`)) return;
    try {
      await api.delete(`/inventory/${editingId}`);
      toast.success("Item deleted");
      setShow(false); setForm(empty); setEditingId(null); load();
    } catch { toast.error("Delete failed"); }
  };

  // Scan a price tag (Chrome on Android; an iPhone's own camera opens /scan/<code> instead): open that stock item.
  const navigate = useNavigate();
  const [scanning, setScanning] = useState(false);
  const openScanned = async (raw) => {
    setScanning(false);
    const code = codeFromScan(raw);
    if (!code) return;
    try {
      const { data } = await api.get(`/inventory/by-code?code=${encodeURIComponent(code)}`, { skipCache: true });
      navigate(`/inventory/${data.id}`);
    } catch {
      toast.error(`No stock item has the code ${code}`);
    }
  };

  return (
    <>
      {scanning && <CodeScanner onCode={openScanned} onClose={() => setScanning(false)} />}
      <Topbar
        title="Inventory"
        subtitle={`${filtered.length === rows.length ? rows.length : `${filtered.length} of ${rows.length}`} items · MRP ${inrFull(totalMrp)}${seesCost ? ` · Cost ${inrFull(totalCost)}` : ""}`}
        onAdd={() => { if (onPhone()) { setQuickAdd(true); return; } setForm(empty); setEditingId(null); setShow(true); }}
        addLabel="Add Item"
        actions={
          <div className="flex items-center gap-2">
          {canScanCodes() && (
            <button type="button" onClick={() => setScanning(true)} className="btn-ghost text-sm" data-testid="inv-scan">
              <ScanLine size={15} /> <span className="hidden sm:inline">Scan</span>
            </button>
          )}
          {canDo("inventory", "create") && (
            <button type="button" onClick={() => setQuickAdd(true)} className="btn-ghost text-sm" data-testid="inv-quick-add">
              <Zap size={15} /> <span className="hidden sm:inline">Quick add</span>
            </button>
          )}
          {canDo("inventory", "create") && (
            <button type="button" onClick={() => setStockDoc(true)} className="btn-ghost text-sm" data-testid="inv-stock-document">
              <FileUp size={15} /> <span className="hidden sm:inline">Add from vendor document</span>
            </button>
          )}
          {canEditStock && (
            <button type="button" onClick={() => setManageCats(true)} className="btn-ghost text-sm" data-testid="inv-manage-categories">
              <FolderTree size={15} /> <span className="hidden sm:inline">Categories</span>
            </button>
          )}
          {canEditStock && (
            <button type="button" onClick={() => setBulkPics(true)} className="btn-ghost text-sm" data-testid="inv-bulk-pictures">
              <Images size={15} /> <span className="hidden sm:inline">Upload pictures</span>
            </button>
          )}
          <div className="hidden md:flex items-center bg-[var(--surface-2)] border border-[var(--border)] rounded-lg p-0.5">
            <button onClick={() => setView("grid")} className={`p-1.5 rounded ${view === "grid" ? "bg-white shadow-sm" : ""}`} title="Grid"><Grid3x3 size={15} /></button>
            <button onClick={() => setView("list")} className={`p-1.5 rounded ${view === "list" ? "bg-white shadow-sm" : ""}`} title="List"><List size={15} /></button>
          </div>
          </div>
        }
      />
      {quickAdd && (
        <QuickAddItem divisions={divisionRoster || []} divisionLabel={divisionLabel} floors={floors} rows={rows}
          onClose={() => setQuickAdd(false)}
          onSaved={() => load()}
          onMoreFields={(d) => {
            setQuickAdd(false);
            setForm({ ...empty, name: d.name, model_no: d.model_no, division: d.division, category: d.category,
                      location: d.location, pictures: d.pictures || [], colour: d.colour || "", mrp: d.mrp === "" ? 0 : Number(d.mrp) || 0,
                      qty: Number(d.qty) || 0 });
            setEditingId(null); setShow(true);
          }} />
      )}
      {bulkPics && <BulkPicturesDialog onClose={() => setBulkPics(false)} onDone={load} />}
      {manageCats && <ManageCategoriesDialog divisions={divisionRoster || []} divisionLabel={divisionLabel}
                                             initialDivision={fDiv !== "All" ? fDiv : ""}
                                             onClose={() => setManageCats(false)} onDone={() => { load(); reloadPicklists().catch(() => {}); }} />}
      {makingSet && <SetForm initial={makingSet} onClose={() => setMakingSet(null)}
                             onSaved={(st) => { setMakingSet(null); setSelected(new Set()); loadSets();
                                                if (st?.id) navigate(`/product-sets/${st.id}`); }} />}
      {stockDoc && <StockDocumentDialog onClose={() => setStockDoc(false)} onDone={() => { load(); loadSets(); }} canMakeSet={canDo("inventory", "create")} />}
      {fixCats && <StockCategoriesDialog onClose={() => setFixCats(false)} onDone={load} />}
      {fixStatuses && <StockStatusesDialog onClose={() => setFixStatuses(false)} onDone={load} />}
      {soldOut && <SoldOutDialog ids={soldOut} onClose={() => setSoldOut(null)}
                                 onDone={() => { setSelected(new Set()); setShow(false); setEditingId(null); load(); }} />}
      <div className="p-3 sm:p-6" data-testid="inventory-page">
        <TallyStockCompare onChanged={load} />
        <div className="flex flex-wrap gap-2 mb-4">
          <input placeholder="Search SKU, name, model no, vendor, vendor code…" value={search} onChange={(e) => setSearch(e.target.value)} className="px-3 py-2 rounded-lg bg-[var(--surface)] border border-[var(--border)] text-sm outline-none focus:border-[var(--brand)] w-full sm:w-72" data-testid="inv-search" />
          <button type="button" onClick={() => setFiltersOpen((v) => !v)} aria-expanded={filtersOpen}
            className="sm:hidden btn-ghost text-sm" data-testid="inv-filters-toggle">
            {filtersOpen ? "Hide filters" : `Filters${filtersOn ? " (on)" : ""}`}
          </button>
          <div className={filtersOpen ? "contents" : "hidden sm:contents"} data-testid="inv-filters">
          {multiSite && (
            <select aria-label="Filter by site" value={fSite} onChange={(e) => setFSite(e.target.value)} className="px-3 py-2 rounded-lg bg-[var(--surface)] border border-[var(--border)] text-sm" data-testid="inv-site-filter">
              <option value="All">All sites</option>
              {sites.map((x) => <option key={x.id} value={x.id}>{x.name}</option>)}
            </select>
          )}
          {divisions.length > 1 && (
            <select aria-label="Filter by division" value={fDiv} onChange={(e) => setFDiv(e.target.value)} className="px-3 py-2 rounded-lg bg-[var(--surface)] border border-[var(--border)] text-sm" data-testid="inv-division-filter">
              <option value="All">All divisions</option>
              {divisions.map((d) => <option key={d} value={d}>{d}</option>)}
            </select>
          )}
          <select aria-label="Filter by status" value={fStatus} onChange={(e) => setFStatus(e.target.value)} className="px-3 py-2 rounded-lg bg-[var(--surface)] border border-[var(--border)] text-sm">
            <option value="All">All statuses</option>
            {STATUSES.map((s) => <option key={s}>{s}</option>)}
          </select>
          <select aria-label="Filter by category" value={fCat} onChange={(e) => setFCat(e.target.value)} className="px-3 py-2 rounded-lg bg-[var(--surface)] border border-[var(--border)] text-sm" data-testid="inv-category-filter">
            <option value="All">All categories</option>
            {categories.map((c) => <option key={c} value={c}>{c} ({categoryCounts[c]})</option>)}
            {uncategorised > 0 && <option value={NO_CATEGORY}>No category ({uncategorised})</option>}
          </select>
          <select aria-label="Filter by colour" value={fColour} onChange={(e) => setFColour(e.target.value)} className="px-3 py-2 rounded-lg bg-[var(--surface)] border border-[var(--border)] text-sm" data-testid="inv-colour-filter">
            <option value="All">All colours</option>
            {colours.map((c) => <option key={c} value={c}>{c} ({colourCounts[c]})</option>)}
            {colourCounts[""] > 0 && <option value={NO_CATEGORY}>No colour ({colourCounts[""]})</option>}
          </select>
          <select aria-label="Filter by finish" value={fFinish} onChange={(e) => setFFinish(e.target.value)} className="px-3 py-2 rounded-lg bg-[var(--surface)] border border-[var(--border)] text-sm" data-testid="inv-finish-filter">
            <option value="All">All finishes</option>
            {finishes.map((c) => <option key={c} value={c}>{c} ({finishCounts[c]})</option>)}
            {finishCounts[""] > 0 && <option value={NO_CATEGORY}>No finish ({finishCounts[""]})</option>}
          </select>
          <select value={fLoc} onChange={(e) => setFLoc(e.target.value)} aria-label="Filter by location"
            className="px-3 py-2 rounded-lg bg-[var(--surface)] border border-[var(--border)] text-sm" data-testid="inv-location-filter">
            <option value="All">All locations</option>
            {locations.map((l) => <option key={l} value={l}>{l}</option>)}
          </select>
          {low.count > 0 && (
            <button type="button" onClick={() => setLowOnly((v) => !v)} aria-pressed={lowOnly} data-testid="inv-low-stock"
              title="Items at or below their reorder level (on hand less what orders hold)"
              className={`px-3 py-2 rounded-lg border text-sm flex items-center gap-1.5 ${lowOnly
                ? "bg-[var(--danger)] text-white border-transparent" : "bg-[var(--surface)] border-[var(--danger)] text-[var(--danger)]"}`}>
              <AlertTriangle size={14} /> Low stock ({low.count}{low.out ? ` · ${low.out} out` : ""})
            </button>
          )}
          {soldOutCount > 0 && fStatus !== "Sold" && (
            <label className={`px-3 py-2 rounded-lg border text-sm flex items-center gap-1.5 cursor-pointer ${showSold
              ? "border-[var(--brand)] text-[var(--brand)]" : "bg-[var(--surface)] border-[var(--border)] text-[var(--ink-2)]"}`}
              title="Items with no stock left, or marked Sold. They are hidden from this list unless you ask for them.">
              <input type="checkbox" checked={showSold} onChange={(e) => setShowSold(e.target.checked)} data-testid="inv-show-sold" />
              Show sold out ({soldOutCount})
            </label>
          )}
          {(noVendorCount > 0 || noVendorOnly) && (
            <button type="button" onClick={() => setNoVendorOnly((v) => !v)} aria-pressed={noVendorOnly} data-testid="inv-no-vendor"
              title="Items saved before their supplier was known"
              className={`px-3 py-2 rounded-lg border text-sm ${noVendorOnly
                ? "bg-amber-600 text-white border-transparent" : "bg-[var(--surface)] border-amber-600 text-amber-700"}`}>
              Vendor missing ({noVendorCount})
            </button>
          )}
          <label className={`px-3 py-2 rounded-lg border text-sm flex items-center gap-1.5 ${staleDays
            ? "border-[var(--warn,#b45309)] text-[var(--warn,#b45309)] bg-amber-50" : "bg-[var(--surface)] border-[var(--border)]"}`}
            title="Items still showing stock that nobody has edited, counted, sold or received since">
            <Clock size={14} aria-hidden="true" />
            <select aria-label="Not updated for" value={staleDays} onChange={(e) => setStaleDays(Number(e.target.value) || 0)}
              className="bg-transparent outline-none" data-testid="inv-stale-filter">
              <option value={0}>Not updated: any time</option>
              {[30, 60, 90, 180, 365].map((d) => <option key={d} value={d}>Not updated in {d}+ days</option>)}
            </select>
            {staleDays > 0 && stale && <b data-testid="inv-stale-count">({stale.count})</b>}
          </label>
          </div>
          {filtersOn && (
            <button type="button" onClick={clearFilters} className="btn-ghost text-sm" data-testid="inv-clear-filters">
              Clear filters
            </button>
          )}
          <button type="button" onClick={() => printTags()} disabled={printing || !filtered.length} className="btn-ghost text-sm ml-auto disabled:opacity-50"
            title="A4 sheets, six tags to a page, for the items listed below" data-testid="inv-print-tags">
            <Tag size={15} /> {printing ? "Preparing…" : `Print price tags (${Math.min(filtered.length, MAX_TAGS)})`}
          </button>
          {authUser?.role === "admin" && (
            <button type="button" onClick={() => setFixCats(true)} className="btn-ghost text-sm" data-testid="inv-fix-categories">
              <Tag size={15} /> Fix categories{uncategorised > 0 ? ` (${uncategorised} with none)` : ""}
            </button>
          )}
          {authUser?.role === "admin" && offListStatus > 0 && (
            <button type="button" onClick={() => setFixStatuses(true)} className="btn-ghost text-sm" data-testid="inv-fix-statuses">
              <Tag size={15} /> Fix statuses ({offListStatus})
            </button>
          )}
        </div>

        {picked.length > 0 && (
          <div className="mb-3 px-3 py-2 rounded-lg border border-[var(--brand)] bg-[var(--brand-soft,#eef4ff)] flex flex-wrap items-center gap-2 text-sm"
               role="region" aria-label="Selected items" data-testid="inv-bulk-bar">
            <b>{picked.length} selected</b>
            {!allShown && <button type="button" className="text-[var(--brand)] underline" onClick={toggleAll}>Select all {filtered.length}</button>}
            <div className="flex-1" />
            {canEditStock && (
              <button type="button" className="btn-ghost text-sm text-[var(--danger)]" onClick={() => setSoldOut(picked.map((r) => r.id))}
                      data-testid="inv-bulk-sold-out">
                <PackageX size={15} /> Mark sold out
              </button>
            )}
            {canDo("inventory", "create") && picked.length >= 2 && picked.length <= 12 && (
              <button type="button" className="btn-ghost text-sm" data-testid="inv-bulk-make-set"
                      title="Sell these pieces together as one set (a 3+2 billed one piece per line, say)"
                      onClick={() => setMakingSet(draftSet(picked.map((r) => ({ sku: r.sku, name: r.name, qty: 1, mrp: r.mrp, category: r.category, division: r.division }))))}>
                <Layers size={15} /> Make a set
              </button>
            )}
            <button type="button" className="btn-ghost text-sm" disabled={printing} onClick={() => printTags(picked)} data-testid="inv-bulk-tags">
              <Tag size={15} /> Price tags
            </button>
            <button type="button" className="btn-ghost text-sm" onClick={() => setSelected(new Set())} data-testid="inv-bulk-clear">Clear</button>
          </div>
        )}
        {staleDays > 0 && stale && stale.count > 0 && !picked.length && canEditStock && (
          <div className="mb-3 px-3 py-2 rounded-lg border border-amber-300 bg-amber-50 text-sm flex flex-wrap items-center gap-2" data-testid="inv-stale-note">
            <Clock size={14} /> {stale.count} item{stale.count === 1 ? " still shows" : "s still show"} stock but nobody has touched {stale.count === 1 ? "it" : "them"} in {staleDays}+ days.
            Tick the ones that were sold and press <b>Mark sold out</b>.
          </div>
        )}
        {view === "grid" ? (
          <div className="grid grid-cols-2 lg:grid-cols-3 xl:grid-cols-4 gap-3 sm:gap-4" data-testid="inv-grid">
            {pageRows.map((i) => (
              <div key={i.id} onClick={() => openEdit(i)} role="button" tabIndex={0}
                onKeyDown={(e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); openEdit(i); } }}
                className="flex flex-col bg-[var(--surface)] border border-blue-100/80 rounded-2xl overflow-hidden hover:shadow-md hover:border-[var(--brand)] transition cursor-pointer" data-testid={`item-${i.id}`}>
                <div className="aspect-[4/3] bg-[var(--surface-2)] flex items-center justify-center relative shrink-0">
                  {(i.thumb || i.image_url) ? (
                    <img src={i.thumb || i.image_url} alt="" className="w-full h-full object-cover" loading="lazy" />
                  ) : (
                    <Package size={40} className="text-[var(--ink-3)]" strokeWidth={1.2} />
                  )}
                  {canEditStock && !(i.thumb || i.image_url || i.picture_count || i.has_picture) && (
                    <QuickPhoto itemId={i.id} className="absolute bottom-2 right-2"
                      onAdded={(d) => setRows((rs) => rs.map((r) => (r.id === i.id
                        ? { ...r, thumb: d.thumb, picture_count: d.picture_count, has_picture: d.picture_count > 0 } : r)))} />
                  )}
                  <span className="absolute top-2 right-2"><StageBadge stage={i.status} /></span>
                  <label className="absolute top-2 left-2 bg-white/90 rounded p-1 leading-none" onClick={(e) => e.stopPropagation()}>
                    <input type="checkbox" checked={selected.has(i.id)} onChange={() => toggle(i.id)}
                           aria-label={`Select ${i.name || i.sku}`} data-testid={`select-${i.id}`} />
                  </label>
                  {i.picture_count > 1 && (
                    <span className="absolute bottom-2 left-2 text-[10px] font-semibold bg-black/60 text-white px-1.5 py-0.5 rounded flex items-center gap-1">
                      <Images size={11} /> {i.picture_count}
                    </span>
                  )}
                </div>
                <div className="p-3 sm:p-4 flex flex-col flex-1">
                  <div className="font-mono text-[10px] text-[var(--ink-3)] mb-1">{i.sku}{i.model_no ? ` · ${i.model_no}` : ""}</div>
                  <Link to={`/inventory/${i.id}`} onClick={(e) => e.stopPropagation()} data-testid={`open-${i.id}`}
                        className="font-semibold text-[var(--ink)] hover:text-[var(--brand)] hover:underline text-sm leading-tight mb-2 line-clamp-2 min-h-[2.5rem]">{i.name}</Link>
                  <div className="flex items-center justify-between text-xs">
                    <div>
                      <div className="text-[10px] uppercase tracking-wider text-[var(--ink-3)]">MRP</div>
                      <div className="font-mono font-semibold">{inrFull(i.mrp)}</div>
                    </div>
                    <div className="text-right">
                      <div className="text-[10px] uppercase tracking-wider text-[var(--ink-3)]">Qty</div>
                      <div className="font-mono font-semibold">{fSite === "All" ? i.qty : <>{qtyAt(i, sites, fSite)}<span className="text-[10px] text-[var(--ink-3)] font-normal"> of {i.qty}</span></>}</div>
                      {multiSite && fSite === "All" && siteSplitLabel(i, sites) && <div className="text-[10px] text-[var(--ink-3)]" data-testid={`sites-${i.id}`}>{siteSplitLabel(i, sites)}</div>}
                      {lowById[i.id] && <div className="text-[10px] font-semibold text-[var(--danger)]" data-testid={`low-${i.id}`}>
                        Reorder {lowById[i.id].to_order}</div>}
                    </div>
                  </div>
                  {dimsLabel(i) && <div className="text-[11px] text-[var(--ink-3)] mt-2">{dimsLabel(i)}</div>}
                  {setsBySku[i.sku] && <div className="text-[11px] text-[var(--brand)] mt-1 flex items-center gap-1" data-testid={`in-set-${i.id}`}>
                    <Layers size={11} /> In set {setsBySku[i.sku].join(", ")}</div>}
                  {staleById[i.id] && <div className="text-[11px] text-amber-700 mt-1">Not touched {staleById[i.id].days == null ? "since it was loaded" : `for ${staleById[i.id].days} days`}</div>}
                  <div className="mt-auto pt-2 border-t border-[var(--border-light)] flex items-center justify-between gap-2 text-[11px] text-[var(--ink-3)]">
                    <span className="truncate">{vendorLabel(i)}</span>
                    <span className="shrink-0">{placesBadges(i)}</span>
                  </div>
                </div>
              </div>
            ))}
            {filtered.length === 0 && <div className="col-span-full text-center py-12 text-[var(--ink-3)]"><EmptyNote total={rows.length} filtersOn={filtersOn} onClear={clearFilters} hiddenSold={soldOutCount} onShowSold={() => setShowSold(true)} /></div>}
          </div>
        ) : (
          <div className="bg-[var(--surface)] border border-blue-100/80 rounded-2xl overflow-hidden">
            <div className="overflow-x-auto">
              <table className="w-full text-sm">
                <thead className="bg-[var(--surface-2)]">
                  <tr className="text-[11px] uppercase tracking-wider text-[var(--ink-3)]">
                    <th className="w-10 pl-4 py-2.5">
                      <input type="checkbox" checked={allShown} onChange={toggleAll} aria-label="Select all listed items" data-testid="select-all" />
                    </th>
                    <th className="text-left font-semibold px-4 py-2.5">SKU</th>
                    <th className="text-left font-semibold px-4 py-2.5">Name</th>
                    <th className="text-left font-semibold px-4 py-2.5">Model No</th>
                    <th className="text-left font-semibold px-4 py-2.5">Category</th>
                    <th className="text-left font-semibold px-4 py-2.5">Vendor</th>
                    <th className="text-left font-semibold px-4 py-2.5">Vendor Code</th>
                    <th className="text-right font-semibold px-4 py-2.5">Qty</th>
                    {multiSite && <th className="text-left font-semibold px-4 py-2.5">By site</th>}
                    {hasTally && <th className="text-right font-semibold px-4 py-2.5" title="Closing stock in Tally, for comparison">Tally</th>}
                    {seesCost && <th className="text-right font-semibold px-4 py-2.5">Cost</th>}
                    <th className="text-right font-semibold px-4 py-2.5">MRP</th>
                    {seesCost && <th className="text-right font-semibold px-4 py-2.5">Margin</th>}
                    <th className="text-left font-semibold px-4 py-2.5">Status</th>
                    <th className="text-left font-semibold px-4 py-2.5">Location</th>
                    <th className="text-left font-semibold px-4 py-2.5">Size (W×H×D)</th>
                    <th className="w-12"></th>
                  </tr>
                </thead>
                <tbody>
                  {pageRows.map((i) => (
                    <tr key={i.id} onClick={() => openEdit(i)} className="border-t border-[var(--border-light)] hover:bg-[var(--surface-2)]/50 cursor-pointer">
                      <td className="pl-4 py-3" onClick={(e) => e.stopPropagation()}>
                        <input type="checkbox" checked={selected.has(i.id)} onChange={() => toggle(i.id)}
                               aria-label={`Select ${i.name || i.sku}`} data-testid={`select-${i.id}`} />
                      </td>
                      <td className="px-4 py-3 font-mono text-xs">{i.sku}</td>
                      <td className="px-4 py-3 font-medium">
                        <Link to={`/inventory/${i.id}`} onClick={(e) => e.stopPropagation()} className="text-[var(--brand)] hover:underline"
                              data-testid={`open-${i.id}`}>{i.name}</Link>
                        {staleById[i.id] && <div className="text-[10px] text-amber-700 font-normal">Not touched {staleById[i.id].days == null ? "since loaded" : `${staleById[i.id].days} days`}</div>}
                      </td>
                      <td className="px-4 py-3 font-mono text-xs text-[var(--ink-2)]">{i.model_no || "—"}</td>
                      <td className="px-4 py-3 text-[var(--ink-2)]">{i.category}</td>
                      <td className="px-4 py-3 text-[var(--ink-2)]">{i.vendor}</td>
                      <td className="px-4 py-3 font-mono text-xs text-[var(--ink-2)]">{vendorMissing(i)
                        ? <span className="font-sans text-[11px] font-semibold text-amber-700" data-testid={`no-vendor-${i.id}`}>Vendor missing</span>
                        : (i.vendor_code || "—")}</td>
                      <td className="px-4 py-3 text-right font-mono">{fSite === "All" ? i.qty : <>{qtyAt(i, sites, fSite)}<span className="text-[10px] text-[var(--ink-3)] font-sans"> of {i.qty}</span></>}{lowById[i.id] && <div className="text-[10px] font-semibold text-[var(--danger)] font-sans" data-testid={`low-${i.id}`}>Reorder {lowById[i.id].to_order}</div>}</td>
                      {multiSite && <td className="px-4 py-3 text-xs text-[var(--ink-2)] whitespace-nowrap" data-testid={`sites-${i.id}`}>{siteSplitLabel(i, sites) || "—"}</td>}
                      {hasTally && <td className={`px-4 py-3 text-right font-mono ${i.tally_qty != null && i.tally_qty !== i.qty ? "text-[var(--danger)]" : "text-[var(--ink-3)]"}`}>{i.tally_qty ?? "—"}</td>}
                      {seesCost && <td className="px-4 py-3 text-right font-mono text-[var(--ink-2)]">{inrFull(i.cost)}</td>}
                      <td className="px-4 py-3 text-right font-mono font-semibold">{inrFull(i.mrp)}</td>
                      {seesCost && <td className="px-4 py-3 text-right font-mono text-[var(--moss)]">{i.margin?.toFixed(0)}%</td>}
                      <td className="px-4 py-3"><StageBadge stage={i.status} /></td>
                      <td className="px-4 py-3 text-[var(--ink-2)] text-xs">{placesBadges(i)}</td>
                      <td className="px-4 py-3 text-[var(--ink-3)] text-xs whitespace-nowrap">{dimsLabel(i).replace(" (W×H×D)", "") || "—"}</td>
                      <td className="px-2 py-3">
                        <button
                          onClick={(e) => { e.stopPropagation(); openPriceTag(i); }}
                          className="p-1.5 rounded-md hover:bg-[var(--surface-2)] text-[var(--ink-3)] hover:text-[var(--brand)]"
                          title="Print barcode price tag"
                          aria-label={`Print barcode price tag for ${i.name || i.sku}`}
                          data-testid={`price-tag-${i.id}`}
                        >
                          <Tag size={15} strokeWidth={1.8} />
                        </button>
                      </td>
                    </tr>
                  ))}
                  {filtered.length === 0 && (
                    <tr><td colSpan={(seesCost ? 15 : 13) + (hasTally ? 1 : 0) + (multiSite ? 1 : 0)} className="text-center py-12 text-[var(--ink-3)]"><EmptyNote total={rows.length} filtersOn={filtersOn} onClear={clearFilters} hiddenSold={soldOutCount} onShowSold={() => setShowSold(true)} /></td></tr>
                  )}
                </tbody>
              </table>
            </div>
          </div>
        )}
        {filtered.length > limit && (
          <div className="mt-4 flex items-center justify-center gap-3 text-sm text-[var(--ink-3)]" data-testid="inv-more">
            Showing {limit} of {filtered.length}
            <button type="button" className="btn-ghost text-sm" onClick={() => setLimit((n) => n + PAGE_SIZE)} data-testid="inv-show-more">Show {Math.min(PAGE_SIZE, filtered.length - limit)} more</button>
          </div>
        )}
      </div>

      {show && (
        <div className="fixed inset-0 bg-black/40 z-50 flex items-end sm:items-center justify-center p-0 sm:p-4" onClick={() => { setShow(false); setEditingId(null); }}>
          <div className="bg-white rounded-t-2xl sm:rounded-xl border w-full max-w-xl max-h-[96vh] sm:max-h-[92vh] overflow-y-auto" onClick={(e) => e.stopPropagation()} data-testid="item-form">
            <div className="flex items-center justify-between px-4 sm:px-5 py-3 sm:py-4 border-b sticky top-0 bg-white z-10">
              <h3 className="font-heading font-semibold text-lg">{editingId ? `Edit Item — ${form.sku}` : "Add Item"}</h3>
              <button onClick={() => { setShow(false); setEditingId(null); }} className="p-1.5 rounded-md hover:bg-[var(--surface-hover)]"><X size={16} /></button>
            </div>
            <div className="p-4 sm:p-5 grid grid-cols-1 sm:grid-cols-2 gap-4">
              <div>
                <F l="SKU" v={form.sku} oc={(v) => setForm({ ...form, sku: v })} t2="if-sku"
                   placeholder={editingId ? "" : (nextSku ? `Auto: ${nextSku}` : "Given on save")} />
                {!editingId && !form.sku.trim() && (
                  <p className="text-[11px] text-[var(--ink-3)] mt-1" data-testid="if-sku-auto">
                    Leave blank to number it automatically{nextSku ? ` (${nextSku})` : ""}.
                  </p>
                )}
              </div>
              <div>
                <label className="text-[11px] font-semibold uppercase tracking-wider text-[var(--ink-3)] block mb-1">{divisionLabel || "Division"}</label>
                <select value={form.division} onChange={(e) => setForm((f) => ({ ...f, division: e.target.value }))}
                  className="w-full px-3 py-2 rounded-lg border border-[var(--border)] bg-white text-sm" data-testid="if-division">
                  <option value="">Not set</option>
                  {(divisionRoster || []).map((d) => <option key={d.id || d.slug} value={d.slug}>{d.name || d.slug}</option>)}
                  {form.division && !(divisionRoster || []).some((d) => d.slug === form.division) &&
                    <option value={form.division}>{form.division}</option>}
                </select>
              </div>
              <F l="Name" v={form.name} oc={(v) => setForm({ ...form, name: v })} t2="if-name" />
              <div>
                <label className="text-[11px] font-semibold uppercase tracking-wider text-[var(--ink-3)] block mb-1">Category</label>
                <CategoryPicker division={form.division} value={form.category} onChange={(v) => setForm((f) => ({ ...f, category: v }))}
                  className="w-full px-3 py-2 rounded-lg border border-[var(--border)] bg-white text-sm" testId="if-category" />
              </div>
              <div className="sm:col-span-2">
                <label className="text-[11px] font-semibold uppercase tracking-wider text-[var(--ink-3)] block mb-1">Vendor <span className="normal-case font-normal tracking-normal">(leave blank if not known yet)</span></label>
                <SearchSelect
                  options={vendorOptions}
                  value={form.vendor_id}
                  onChange={(id, opt) => setForm({ ...form, vendor_id: id, vendor: opt ? opt.name : "", vendor_code: opt ? opt.code : "" })}
                  placeholder="Search vendor, name or code…"
                  emptyLabel="No vendors found"
                  testId="if-vendor"
                  createLabel="Vendor"
                  onCreate={(term) => setVendorDraft({ name: term })}
                />
                {vendorDraft && (
                  <div className="mt-2 p-3 rounded-lg border border-[var(--brand)] bg-[var(--brand-soft)]/30 flex items-end gap-2">
                    <div className="flex-1">
                      <label className="text-[11px] font-semibold uppercase tracking-wider text-[var(--ink-3)] block mb-1">New vendor name</label>
                      <input
                        autoFocus
                        value={vendorDraft.name}
                        onChange={(e) => setVendorDraft({ name: e.target.value })}
                        onKeyDown={(e) => { if (e.key === "Enter") { e.preventDefault(); saveVendor(); } }}
                        className="w-full px-3 py-2 rounded-lg border border-[var(--border)] bg-white text-sm outline-none focus:border-[var(--brand)]"
                        data-testid="if-vendor-new-name"
                      />
                    </div>
                    <button type="button" className="btn-primary text-xs shrink-0 disabled:opacity-60"
                      onClick={saveVendor} disabled={savingVendor} data-testid="if-vendor-new-save">
                      {savingVendor ? "Saving…" : "Create"}
                    </button>
                    <button type="button" className="btn-ghost text-xs shrink-0" onClick={() => setVendorDraft(null)}>Cancel</button>
                  </div>
                )}
              </div>
              <F l="Model No" v={form.model_no} oc={(v) => setForm({ ...form, model_no: v })} />
              <F l="Qty" t="number" v={form.qty} oc={(v) => setForm({ ...form, qty: parseInt(v) || 0 })} />
              <F l="Reorder level" t="number" v={form.reorder_level} oc={(v) => setForm({ ...form, reorder_level: v })} t2="if-reorder-level"
                 placeholder="Blank = not watched" />
              <F l="Reorder qty" t="number" v={form.reorder_qty} oc={(v) => setForm({ ...form, reorder_qty: v })} t2="if-reorder-qty"
                 placeholder="How many to buy" />
              {showCost && <F l="Cost" t="currency" v={form.cost} oc={(v) => setForm({ ...form, cost: parseFloat(v) || 0 })} t2="if-cost" />}
              <F l="MRP" t="currency" v={form.mrp} oc={(v) => setForm({ ...form, mrp: parseFloat(v) || 0 })} />
              <PriceBreaks tiers={form.price_tiers || []} mrp={form.mrp} cost={showCost ? form.cost : null}
                           onChange={(price_tiers) => setForm((f) => ({ ...f, price_tiers }))} />
              <div>
                <label className="text-[11px] font-semibold uppercase tracking-wider text-[var(--ink-3)] block mb-1">Status</label>
                <select aria-label="Status" value={form.status} onChange={(e) => setForm({ ...form, status: e.target.value })} className="w-full px-3 py-2 rounded-lg border border-[var(--border)] bg-white text-sm">{STATUSES.map((s) => <option key={s}>{s}</option>)}</select>
              </div>
              <div>
                <label className="text-[11px] font-semibold uppercase tracking-wider text-[var(--ink-3)] block mb-1">Location</label>
                <select aria-label="Location" value={form.location} onChange={(e) => setForm({ ...form, location: e.target.value })} className="w-full px-3 py-2 rounded-lg border border-[var(--border)] bg-white text-sm">
                  <option value="">Select a floor…</option>
                  {form.location && !floors.some((f) => f.name === form.location) && (
                    <option value={form.location}>{form.location} (unrecognized)</option>
                  )}
                  {floors.map((f) => <option key={f.id} value={f.name}>{f.name}</option>)}
                </select>
                {floors.length === 0 && (
                  <div className="text-[11px] text-[var(--ink-3)] mt-1">No floors yet — create one on the Master Data page.</div>
                )}
              </div>
              <PlacesEditor location={form.location} qty={form.qty} places={form.places} options={floors.map((f) => f.name)}
                            onChange={(places) => setForm((f) => ({ ...f, places }))} />
              <div className="sm:col-span-2 grid grid-cols-2 sm:grid-cols-4 gap-3 items-end">
                <F l={`Width (${form.dimension_unit})`} t="number" v={toDisplay(form.width_mm, form.dimension_unit)}
                   oc={(v) => setForm({ ...form, width_mm: v })} t2="if-width" />
                <F l={`Height (${form.dimension_unit})`} t="number" v={toDisplay(form.height_mm, form.dimension_unit)}
                   oc={(v) => setForm({ ...form, height_mm: v })} t2="if-height" />
                <F l={`Depth (${form.dimension_unit})`} t="number" v={toDisplay(form.depth_mm, form.dimension_unit)}
                   oc={(v) => setForm({ ...form, depth_mm: v })} t2="if-depth" />
                <div>
                  <label className="text-[11px] font-semibold uppercase tracking-wider text-[var(--ink-3)] block mb-1">Unit</label>
                  <select
                    value={form.dimension_unit}
                    // Only the displayed unit changes; the stored value stays
                    // in mm, so the numbers in the boxes re-render converted
                    // rather than being reinterpreted.
                    onChange={(e) => setForm({ ...form, dimension_unit: e.target.value })}
                    className="w-full px-3 py-2 rounded-lg border border-[var(--border)] bg-white text-sm"
                    data-testid="if-unit"
                  >
                    <option value="mm">mm</option>
                    <option value="in">inch</option>
                  </select>
                </div>
              </div>
              <F l="Material (price tag)" v={form.material_finish} oc={(v) => setForm({ ...form, material_finish: v })} cls="sm:col-span-2" placeholder="e.g. Walnut veneer, matte" />
              <LookField l="Colour" v={form.colour} oc={(v) => setForm({ ...form, colour: v })} t2="if-colour"
                         options={colourOptions} placeholder={looks.colourOf({ ...form, colour: "" }) || "e.g. Grey"} />
              <LookField l="Finish" v={form.finish} oc={(v) => setForm({ ...form, finish: v })} t2="if-finish"
                         options={finishOptions} placeholder={looks.finishOf({ ...form, finish: "" }) || "e.g. Matte"} />
              <F l="Dimensions on the price tag" v={form.dimensions} oc={(v) => setForm({ ...form, dimensions: v })} cls="sm:col-span-2" placeholder="e.g. L-8.9*W-3.2*H-1.7, or 141 x 52 x 77 cm" />

              {editingId ? (
                <div className="sm:col-span-2">
                  <StockPictures itemId={editingId} canEdit={canEditStock}
                    onChange={(d) => setRows((rs) => rs.map((r) => (r.id === editingId
                      ? { ...r, thumb: d.thumb, picture_count: d.picture_count, has_picture: d.picture_count > 0 } : r)))} />
                </div>
              ) : (
              <div className="sm:col-span-2">
                <label className="text-[11px] font-semibold uppercase tracking-wider text-[var(--ink-3)] block mb-1">Pictures</label>
                <NewItemPictures value={form.pictures || []} onChange={(pictures) => setForm((f) => ({ ...f, pictures }))} testId="if-pictures" />
                {!(form.pictures || []).length && (
                  <F l="" v={form.image_url?.startsWith("data:") ? "" : form.image_url}
                     oc={(v) => setForm({ ...form, image_url: v })} cls="mt-2"
                     placeholder="…or paste an image URL" />
                )}
              </div>
              )}
              {editingId && isAdmin && (
                <div className="sm:col-span-2 border-t pt-3">
                  <div className="text-[11px] font-semibold uppercase tracking-wider text-[var(--ink-3)] mb-2 flex items-center gap-1">
                    <History size={12} /> Change history (admin)
                  </div>
                  <ItemHistory itemId={editingId} />
                </div>
              )}
            </div>
            <div className="px-4 sm:px-5 py-3 sm:py-4 border-t flex flex-wrap items-center gap-2 sticky bottom-0 bg-white">
              {editingId && (
                <button className="btn-ghost text-red-600 hover:bg-red-50" onClick={remove} data-testid="item-delete">Delete</button>
              )}
              {editingId && canEditStock && !(form.status === "Sold" && !Number(form.qty)) && (
                <button type="button" className="btn-ghost" onClick={() => { const id = editingId; setShow(false); setEditingId(null); setSoldOut([id]); }} data-testid="item-sold-out">
                  <PackageX size={15} /> Mark sold out
                </button>
              )}
              {editingId && (
                <Link to={`/inventory/${editingId}`} className="btn-ghost" data-testid="item-open-record"><ExternalLink size={15} /> Open</Link>
              )}
              <div className="flex-1" />
              <button className="btn-ghost" onClick={() => { setShow(false); setEditingId(null); }}>Cancel</button>
              <button className="btn-primary disabled:opacity-60" onClick={save} disabled={saving} data-testid="item-save">{saving ? "Saving…" : editingId ? "Save Changes" : "Save"}</button>
            </div>
          </div>
        </div>
      )}
    </>
  );
}
// A short text box with the company's own colours / finishes offered as you type (a datalist, so anything new is fine).
function LookField({ l, v, oc, t2, options, placeholder }) {
  const listId = `${t2}-list`;
  return (
    <div>
      <label className="text-[11px] font-semibold uppercase tracking-wider text-[var(--ink-3)] block mb-1">{l}</label>
      <input value={v || ""} onChange={(e) => oc(e.target.value)} list={listId} placeholder={placeholder} maxLength={60}
             className="w-full px-3 py-2 rounded-lg border border-[var(--border)] bg-white text-base sm:text-sm outline-none focus:border-[var(--brand)]"
             data-testid={t2} autoComplete="off" />
      <datalist id={listId}>{(options || []).slice(0, 80).map((o) => <option key={o} value={o} />)}</datalist>
    </div>
  );
}

function F({ l, v, oc, t = "text", cls = "", t2, placeholder = "" }) {
  // 16 px text on a phone: iPhones zoom the page into any smaller box when it is tapped.
  const cls2 = "w-full px-3 py-2 rounded-lg border border-[var(--border)] bg-white text-base sm:text-sm outline-none focus:border-[var(--brand)]";
  return (
    <div className={cls}>
      <label className="text-[11px] font-semibold uppercase tracking-wider text-[var(--ink-3)] block mb-1">{l}</label>
      {t === "currency"
        ? <CurrencyInput value={v} onChange={(n) => oc(String(n))} testId={t2} className={cls2} placeholder={placeholder} />
        : <input type={t} value={v} placeholder={placeholder} onChange={(e) => oc(e.target.value)} className={cls2} data-testid={t2}
                 inputMode={t === "number" ? "decimal" : undefined} />}
    </div>
  );
}



// Quantity price breaks: from `min_qty` units the price per unit is `price`
// (same basis as MRP, GST included). Quotation and invoice lines picked
// from stock follow them as the quantity changes.
function PriceBreaks({ tiers, mrp, cost, onChange }) {
  const set = (i, k, v) => onChange(tiers.map((t, j) => (j === i ? { ...t, [k]: v } : t)));
  const cls = "px-2 py-1.5 rounded-md border border-[var(--border)] bg-white text-sm";
  return (
    <div className="sm:col-span-2" data-testid="price-breaks">
      <label className="text-[11px] font-semibold uppercase tracking-wider text-[var(--ink-3)] block mb-1">Quantity pricing</label>
      <div className="text-xs text-[var(--ink-3)] mb-1.5">Lower price per unit from a quantity onwards (MRP basis). Below the first break the MRP{mrp ? ` (${inrFull(mrp)})` : ""} applies.</div>
      {tiers.map((t, i) => {
        const p = Number(t.price) || 0;
        return (
          <div key={i} className="flex flex-wrap items-center gap-2 mb-1.5">
            <span className="text-xs text-[var(--ink-3)]">From</span>
            <input type="number" min="2" className={`${cls} w-20`} value={t.min_qty ?? ""} aria-label="From quantity"
                   onChange={(e) => set(i, "min_qty", e.target.value === "" ? "" : Number(e.target.value))} data-testid={`price-break-qty-${i}`} />
            <span className="text-xs text-[var(--ink-3)]">units: ₹</span>
            <CurrencyInput className={`${cls} w-32`} value={t.price ?? ""} aria-label="Price per unit"
                   onChange={(n) => set(i, "price", n)} testId={`price-break-price-${i}`} />
            {mrp > 0 && p > 0 && <span className="text-xs text-[var(--ink-3)]">{Math.round((1 - p / mrp) * 100)}% off</span>}
            {cost != null && cost > 0 && p > 0 && p < cost && <span className="text-xs text-[var(--danger)]">below landing price</span>}
            <button type="button" className="text-xs text-[var(--danger)] ml-auto" onClick={() => onChange(tiers.filter((_, j) => j !== i))}>Remove</button>
          </div>
        );
      })}
      <button type="button" className="text-xs font-medium text-[var(--brand)]" data-testid="price-break-add"
              onClick={() => onChange([...tiers, { min_qty: tiers.length ? (Number(tiers[tiers.length - 1].min_qty) || 1) * 2 : 5, price: "" }])}>
        + Add a quantity price
      </button>
    </div>
  );
}
