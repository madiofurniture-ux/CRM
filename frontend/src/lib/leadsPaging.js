// Leads one page at a time (docs/LEADS_PAGING.md): the query string GET /leads?page=… reads, built from what the Leads
// page shows (list view, search box, chips, Filters panel, custom-field filters, sorted heading). The server applies
// the same rules the page used to apply to every lead in the browser (backend/lead_paging.py).

export const PAGE_SIZE = 50;
export const BOARD_SIZE = 20;

const filled = (v) => v !== "" && v != null;

/** The Filters panel's values without the empty ones (hooks/useColumnFilters.js keeps cleared ones as ""). */
export function cleanColumns(values) {
  const out = {};
  for (const [key, v] of Object.entries(values || {})) {
    if (v && typeof v === "object") {
      const kept = Object.fromEntries(Object.entries(v).filter(([, x]) => filled(x)));
      if (Object.keys(kept).length) out[key] = kept;
    } else if (filled(v)) out[key] = v;
  }
  return out;
}

const cleanCustom = (custom) => Object.fromEntries(Object.entries(custom || {}).filter(([, v]) => filled(v)));

/** "page=2&size=50&view=mine_open&q=…": everything left at its default is left out. */
export function leadsQuery({
  page = 1, size = PAGE_SIZE, view = "all", recentIds = [], search = "", stage = "All", division = "All",
  columns = {}, custom = {}, sort = null, facets = "",
} = {}) {
  const p = new URLSearchParams();
  p.set("page", String(page));
  p.set("size", String(size));
  if (view && view !== "all") p.set("view", view);
  if (view === "recent") p.set("ids", (recentIds || []).slice(0, 100).join(","));
  const q = String(search || "").trim();
  if (q) p.set("q", q);
  if (stage && stage !== "All") p.set("stage", stage);
  if (division && division !== "All") p.set("division", division);
  const cols = cleanColumns(columns);
  if (Object.keys(cols).length) p.set("columns", JSON.stringify(cols));
  const cust = cleanCustom(custom);
  if (Object.keys(cust).length) p.set("custom", JSON.stringify(cust));
  if (sort?.key) {
    p.set("sort", sort.key);
    p.set("dir", sort.dir === "desc" ? "desc" : "asc");
  }
  if (facets) p.set("facets", facets);
  return p.toString();
}

/** "51–100 of 4,000" under the table; "No leads" when nothing matches. */
export function pageLabel(page, size, total) {
  if (!total) return "No leads";
  const from = (page - 1) * size + 1;
  const to = Math.min(page * size, total);
  const n = (x) => x.toLocaleString("en-IN");
  return `${n(from)}–${n(to)} of ${n(total)}`;
}

export const lastPage = (size, total) => Math.max(1, Math.ceil((total || 0) / size));

/** A board column's count and value from the server (`facets=stage`), matched the way the server folds stages. */
export function stageFacet(stages, label) {
  const key = String(label || "").trim().toLowerCase();
  return (stages || []).find((s) => String(s.stage || "").trim().toLowerCase() === key) || { count: 0, value: 0 };
}
