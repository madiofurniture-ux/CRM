import { useEffect, useState, useCallback, useRef } from "react";
import { DivisionLogo } from "@/components/BrandLogo";
import { Link, useParams, useNavigate } from "react-router-dom";
import Topbar from "@/components/Topbar";
import GstRateInput from "@/components/GstRateInput";
import StageBadge from "@/components/StageBadge";
import StageProgressBar from "@/components/StageProgressBar";
import ActivityTimeline from "@/components/ActivityTimeline";
import AttachmentPanel from "@/components/AttachmentPanel";
import ProductPicker, { StockSplit, rateFromMrp } from "@/components/ProductPicker";
import useStockCheck from "@/lib/useStockCheck";
import ProductGallery from "@/components/ProductGallery";
import PdfPreviewModal from "@/components/PdfPreviewModal";
import ApprovalBar from "@/components/ApprovalBar";
import VendorPricingBar from "@/components/quotes/VendorPricingBar";
import { inRange } from "@/components/quotes/VendorEstimateDialog";
import api, { formatApiError } from "@/lib/api";
import { inrFull, fmtDate } from "@/lib/format";
import { shrinkImage } from "@/lib/image";
import CurrencyInput from "@/components/CurrencyInput";
import usePicklists from "@/hooks/usePicklists";
import { useAuth } from "@/context/AuthContext";
import { canOpenOrder } from "@/lib/openOrder";
import StaffPicker from "@/components/StaffPicker";
import { toast } from "sonner";
import { ChevronLeft, ChevronDown, Plus, Trash2, ArrowRightCircle, GitBranch, FileDown, SlidersHorizontal, FolderPlus, ImagePlus, X, LayoutGrid, Paperclip, Eye, EyeOff, Package, PencilLine, Undo2 } from "lucide-react";
import { displayPhone } from "@/lib/phone";

// Landing prices and margins are shown only when the person asks (they can be on screen in front of a customer);
// remembered per browser. The server still sends them only to people allowed to see them.
const SHOW_COST_KEY = "quote.showCost";
function readShowCost() { try { return localStorage.getItem(SHOW_COST_KEY) === "1"; } catch { return false; } }

// Full detail workspace for one quote: line-item builder, discount + approval, versions.
export default function QuoteWorkspace() {
  const { id } = useParams();
  const nav = useNavigate();
  const { user, canDo, hasSpecial } = useAuth();
  const [ws, setWs] = useState(null);
  // Preview first: the quotation is shown as it will print, then saved as a PDF or an Excel workbook.
  const [exporting, setExporting] = useState(false);
  const [exportV, setExportV] = useState(0);            // an earlier version to open (0 = current)
  const [attachRefresh, setAttachRefresh] = useState(0);
  const [loadError, setLoadError] = useState(false);
  const [pipeline, setPipeline] = useState(null);
  const [tab, setTab] = useState("lines");
  const [busy, setBusy] = useState(false);
  const [gallery, setGallery] = useState(false);
  // One line is open for editing at a time; the others show as compact rows (Salesforce's quote line editor).
  const [openLine, setOpenLine] = useState(null);
  const toggleLine = (lid) => setOpenLine((cur) => (cur === lid ? null : lid));
  const [showCost, setShowCostState] = useState(readShowCost);
  const setShowCost = (v) => { setShowCostState(v); try { localStorage.setItem(SHOW_COST_KEY, v ? "1" : "0"); } catch { /* private window */ } };
  const totalsRef = useRef(null);
  const lineTimers = useRef({});   // per-line debounce timers, kept across renders
  const phone = useIsPhone();
  const [stock, setStock] = useState({});   // sku -> live stock for inventory-linked lines
  // Group new lines are added under (a floor, a room, "Doors"); groups that
  // have no lines yet live only here until their first line is added.
  const [curGroup, setCurGroup] = useState("");
  const [newGroups, setNewGroups] = useState([]);
  // Quotation settings: the Doors & Windows typology library (and, for
  // people who can see landing prices, the markup).
  const [qs, setQs] = useState({ typologies: [] });
  useEffect(() => {
    api.get("/quote-settings").then(({ data }) => setQs(data || { typologies: [] })).catch(() => {});
  }, []);

  const load = useCallback(async () => {
    try {
      setLoadError(false);
      // Always fresh: line edits are written to /quote-lines, which doesn't
      // clear the cached /quotes/... workspace, so a cached read hid new lines.
      const { data } = await api.get(`/quotes/${id}/workspace`, { skipCache: true });
      setWs(data);
      if (data.quote?.phone) {
        try { const { data: j } = await api.get(`/journey/${data.quote.phone}`); setPipeline(j.pipeline || null); }
        catch { /* progress bar is a nice-to-have; the workspace still works without it */ }
      }
    }
    catch { toast.error("Quote not found"); setLoadError(true); }
  }, [id]);
  useEffect(() => { load(); }, [load]);
  const skuList = (ws?.lines || []).map((l) => l.sku).filter(Boolean).sort().join(",");
  // From stock / to order per line, the same item on several lines sharing its stock (lib/useStockCheck).
  const stockSplit = useStockCheck(ws?.lines || [], ws?.quote?.division || "");
  const splitById = Object.fromEntries((ws?.lines || []).map((l, i) => [l.id, stockSplit[i]]));
  useEffect(() => {
    if (!skuList) { setStock({}); return; }
    api.get(`/inventory/lookup?skus=${encodeURIComponent(skuList)}`, { skipCache: true })
      .then(({ data }) => setStock(Object.fromEntries((data || []).map((r) => [r.sku, r]))))
      .catch(() => setStock({}));
  }, [skuList]);

  // Without the error branch a failed fetch left `ws` null forever, so the
  // page sat on "Loading…" with no way back.
  if (loadError) return (
    <><Topbar title="Quote Workspace" />
      <div className="p-10 text-center space-y-3" data-testid="quote-workspace-error">
        <div className="text-sm text-[var(--ink-2)]">This quote could not be loaded.</div>
        <div className="text-xs text-[var(--ink-3)]">It may have been deleted, or the connection dropped.</div>
        <div className="flex items-center justify-center gap-2 pt-1">
          <button onClick={load} className="btn-primary px-4">Retry</button>
          <button onClick={() => nav("/quotes")} className="px-4 py-2 rounded-lg border border-[var(--border)] text-sm">Back to Quotes</button>
        </div>
      </div></>
  );

  if (!ws) return <><Topbar title="Quote Workspace" /><div className="p-10 text-center text-[var(--ink-3)]">Loading…</div></>;

  const q = ws.quote;
  // Division preset: Doors & Windows quotes take W/H in mm (sft = W×H/90,000)
  // and an opening specification per line; see quotation_templates.py.
  const preset = ws.preset || {};
  const mm = preset.dims === "mm";
  const specFields = preset.spec_fields || [];
  // The server sends cost figures only to people allowed to see landing prices.
  const canCost = !!ws.cost_summary;
  const markup = Number(preset.markup) || 0;
  // The markup a line's MFG rate is multiplied by: its own, else the quotation's (Vendor pricing bar), else the
  // division's (docs/DW_VENDOR_ESTIMATES.md). The server prices it the same way.
  const quoteMarkup = Number(ws.costing?.markup) || markup;
  // MFG column: whenever a markup applies or a line already carries an MFG rate (a company with no division default).
  const showMfg = canCost && (quoteMarkup > 0 || (ws.lines || []).some((l) => Number(l.cost_rate) > 0));
  const mk = (l) => Number(l.markup) || quoteMarkup;
  const markupRange = preset.markup_range || [];
  const setLineMarkup = (l, v) => {
    const own = v === "" ? null : Number(v);
    const factor = own || quoteMarkup;
    patchLine(l, { markup: own, rate_auto: true, ...(l.cost_rate > 0 ? { rate: Math.round(l.cost_rate * factor * 100) / 100 } : {}) });
  };
  const typologies = preset.typologies ? (qs.typologies || []) : [];
  const typologyOf = (code) => typologies.find((t) => t.code === code);
  // Each division's own line table: Furniture (catalogue) is unit price, discount and quantity with the model
  // number and colour beside the description; MAP (finish) is finish, colour code, rate and area; Doors & Windows
  // (openings) and anything else keep widths, heights and square feet.
  const catalogue = preset.layout === "catalogue";
  const finish = preset.layout === "finish";
  const inlineSpecs = catalogue ? specFields.filter((f) => f.column) : finish ? specFields : [];
  const detailSpecs = specFields.filter((f) => !inlineSpecs.includes(f));
  const cols = catalogue ? 7 + inlineSpecs.length : finish ? 5 + inlineSpecs.length : 8 + (mm ? 1 : 0) + (showMfg ? 1 : 0);
  const discounts = ws.discounts || { over: [], limit: 100, saved: 0, list_total: 0 };
  const overLimit = (l) => Number(l.discount_pct) > Number(discounts.limit);
  const isAdmin = user?.role === "admin";
  // Discount sign-off: an admin, or a Role / permission set ticking Quotations "approve" — never on a quotation the person
  // owns (the server refuses it too; docs/ROLE_ACCESS.md "Role ticks the server honours").
  const ownsQuote = !!user && (q.by_user_id === user.id || q.created_by_id === user.id || (!q.by_user_id && !!user.name && q.by_user === user.name));
  const canApproveDiscount = isAdmin || (canDo?.("quotes", "approve") && !ownsQuote);
  // Convert to Sale: an admin, or a Role / permission set with "Convert quotations to sales" (the Sales Manager).
  const canConvert = isAdmin || !!hasSpecial?.("convert_quotes");
  // Once the quotation is an order its lines and prices are locked (the server refuses the change), so the
  // screen shows them read-only and sends the change to the order's Amend order (docs/SALE_AMENDMENTS.md).
  const locked = !!ws.sale;
  const canAmend = locked && !!canDo?.("sales", "edit") && (isAdmin || !!hasSpecial?.("amend_sales") || !!hasSpecial?.("convert_quotes"));
  const amendTo = locked ? `/sales/${ws.sale.id}?amend=1` : "";
  const rejected = q.approval === "rejected";
  // Rejected must block conversion too — checking only "pending" meant a
  // refused discount unlocked the Convert button instead of holding it.
  const pending = q.approval === "pending" || rejected;

  const addLine = async () => {
    if (busy) return;
    setBusy(true);
    try {
      const { data } = await api.post("/quote-lines", {
        quote_id: id, version: q.version || 1, description: "", w: 0, h: 0, qty: 1, rate: 0, group: curGroup,
        ...(mm ? { dim_unit: "mm" } : {}),
        ...(specFields.length ? { specs: { ...(preset.spec_defaults || {}) } } : {}),
      });
      if (data?.id) setOpenLine(data.id);        // a blank line opens ready to type into
      await load();
    }
    finally { setBusy(false); }
  };
  // Debounced per-line save so rapid keystrokes collapse into one write.
  const patchLine = (line, changes) => {
    const merged = { ...line, ...changes };
    setWs((p) => ({ ...p, lines: p.lines.map((l) => l.id === line.id ? merged : l) }));
    clearTimeout(lineTimers.current[line.id]);
    lineTimers.current[line.id] = setTimeout(async () => {
      try { await api.put(`/quote-lines/${line.id}`, merged); }
      catch (e) { toast.error(formatApiError(e.response?.data?.detail) || "Couldn't save that line"); }
      load();
    }, 700);
  };
  const removeLine = async (lid) => {
    try { await api.delete(`/quote-lines/${lid}`); toast.success("Line removed"); }
    catch (e) { toast.error(formatApiError(e.response?.data?.detail) || "Couldn't remove that line"); }
    load();
  };
  // Groups in order of first appearance, as the quotation prints them.
  const lineGroups = [];
  for (const l of ws.lines) {
    const g = (l.group || "").trim();
    if (!lineGroups.includes(g)) lineGroups.push(g);
  }
  const groupNames = [...lineGroups.filter(Boolean), ...newGroups.filter((g) => !lineGroups.includes(g))];
  const grouped = lineGroups.some(Boolean);
  const groupSummary = Object.fromEntries((ws.summary?.groups || []).map((g) => [g.name, g]));
  const addGroup = () => {
    const name = (window.prompt("Group name — a floor, a room, or e.g. “Doors”") || "").trim();
    if (!name) return;
    if (!groupNames.includes(name)) setNewGroups((p) => [...p, name]);
    setCurGroup(name);
  };
  const pickPicture = async (line, file) => {
    try { patchLine(line, { image_url: await shrinkImage(file, 800) }); }
    catch (e) { toast.error(e.message || "Could not use that picture"); }
  };
  // A product from inventory becomes a priced line at its MRP: stock prices are
  // before GST, and the quote adds GST on its total.
  const postProduct = (item, qty = 1) => {
    return api.post("/quote-lines", {
        quote_id: id, version: q.version || 1, w: 0, h: 0, qty, group: curGroup, model_no: item.model_no || "",
        description: [item.name, item.model_no, item.material_finish].filter(Boolean).join(" · "),
        rate: rateFromMrp(item.mrp), sku: item.sku, unit: item.unit, hsn: item.hsn,
        price_auto: true,           // the server prices it from the item's quantity breaks
        // Same basis as the rate (before GST): the price-list quotation prints both.
        mrp: rateFromMrp(item.mrp),
      });
  };
  const addProduct = async (item) => {
    if (busy) return;
    setBusy(true);
    try {
      await postProduct(item, 1);
      if (!item.virtual && item.available <= 0) toast.warning(`${item.name}: none available in stock right now`);
      await load();
    } finally { setBusy(false); }
  };
  // Several products chosen by picture, each with its quantity, added in one go.
  const addFromGallery = async (chosen) => {
    setBusy(true);
    try {
      for (const { item, qty } of chosen) await postProduct(item, qty);       // one by one: lines keep the order chosen
      const short = chosen.filter(({ item, qty }) => !item.virtual && Number(item.available ?? 0) < qty);
      if (short.length) toast.warning(`Not enough in stock for: ${short.map(({ item }) => item.name).join(", ")}`);
      toast.success(`${chosen.length} product${chosen.length > 1 ? "s" : ""} added`);
      await load();
    } catch (e) { toast.error(formatApiError(e?.response?.data?.detail) || "Couldn't add the products"); }
    finally { setBusy(false); }
  };

  const setPrintLayout = async (value) => {
    try { await api.put(`/quotes/${id}`, { print_layout: value }); await load(); }
    catch { toast.error("Couldn't change the layout"); }
  };


  // discount: { discount } in rupees or { discount_pct } as % of the subtotal.
  const saveTotal = async (discount, transport, tax_pct) => {
    if (busy) return;
    setBusy(true);
    try {
      const { data } = await api.post(`/quotes/${id}/save-total`, { ...discount, transport, tax_pct });
      setWs((p) => ({ ...p, quote: data }));
      toast.success("Totals saved to quote");
      await load();
    } catch (e) { toast.error(formatApiError(e.response?.data?.detail) || "Couldn't save the totals"); }
    finally { setBusy(false); }
  };
  const setExtra = async (key, value) => {
    try { await api.put(`/quotes/${id}`, { extra: { ...(q.extra || {}), [key]: value } }); await load(); }
    catch (e) { toast.error(formatApiError(e.response?.data?.detail) || "Couldn't save that"); }
  };
  const approve = async (ok) => {
    if (busy) return;
    setBusy(true);
    try { await api.post(`/quotes/${id}/approve`, { approved: ok }); toast.success(ok ? "Discount approved. Convert to Sale when the customer confirms." : "Rejected"); await load(); }
    finally { setBusy(false); }
  };
  const keepFinal = async () => {
    setBusy(true);
    try { await api.post(`/quotes/${id}/final-pdf`); toast.success("Final PDF attached"); setAttachRefresh((n) => n + 1); }
    catch (e) { toast.error(e?.response?.data?.detail || "Couldn't attach the PDF"); }
    finally { setBusy(false); }
  };
  const revise = async () => {
    if (busy) return;
    if (!window.confirm("Start a new revision? Current lines are copied forward.")) return;
    setBusy(true);
    try { const { data } = await api.post(`/quotes/${id}/revise`); toast.success(`Now v${data.version}. v${data.version - 1}'s PDF is saved in Attachments.`); setAttachRefresh((n) => n + 1); await load(); }
    finally { setBusy(false); }
  };
  const convert = async () => {
    if (busy) return;
    if (!canConvert) { toast.error("Your access doesn't include converting a quote to a sale"); return; }
    if (pending) { toast.error("Approve the discount before converting"); return; }
    if (!window.confirm(`Convert ${q.quote_no} to a sale?`)) return;
    setBusy(true);
    try {
      const { data } = await api.post(`/convert/quote-to-sale/${id}`);
      toast.success(`Sale ${data.sale_no} created`);
      if (await canOpenOrder(api, canDo, data.id)) nav(`/sales/${data.id}`); else await load();
    } catch (e) { toast.error(formatApiError(e?.response?.data?.detail) || "Couldn't convert to a sale"); }
    finally { setBusy(false); }
  };

  // Reopen quotation (docs/LEAD_TO_CASH.md "Reopening a quotation"): undoes an order made by mistake while nothing
  // real hangs off it; the server refuses, and says why, once money, an invoice, a PO or a spend is recorded.
  const reopen = async () => {
    if (busy || !ws.sale) return;
    if (!window.confirm(`Reopen ${q.quote_no} as a quotation? Order ${ws.sale.sale_no} and the project made with it go to the recycle bin, and the quotation goes back to Negotiation.`)) return;
    setBusy(true);
    try {
      await api.post(`/quotes/${id}/reopen`);
      toast.success(`${q.quote_no} is back in Negotiation. Order ${ws.sale.sale_no} is in the recycle bin.`);
      await load();
    } catch (e) { toast.error(formatApiError(e?.response?.data?.detail) || "Couldn't reopen the quotation"); }
    finally { setBusy(false); }
  };

  // Prepared by (owner): printed on the PDF; the server checks it is an active team member.
  const setOwner = async (name) => {
    if (busy || !name || name === q.by_user) return;
    setBusy(true);
    try { await api.put(`/quotes/${id}`, { by_user: name }); toast.success(`Prepared by is now ${name}`); await load(); }
    catch (e) { toast.error(formatApiError(e?.response?.data?.detail) || "Couldn't change Prepared by"); }
    finally { setBusy(false); }
  };

  const setValidity = async (value) => {
    if (busy || !value) return;
    setBusy(true);
    try { await api.put(`/quotes/${id}`, { valid_until: value }); await load(); }
    catch { toast.error("Couldn't update the validity date"); }
    finally { setBusy(false); }
  };

  return (
    <>
      <Topbar title={`${q.display_no || q.quote_no}${q.version > 1 ? ` · v${q.version}` : ""}`} subtitle={q.customer}
        actions={
          <div className="flex items-center gap-1.5 sm:gap-2 shrink-0">
            <span className="hidden md:inline-flex mr-1"><DivisionLogo division={q.division} className="h-7" /></span>
            <span className="hidden sm:inline-flex"><StageBadge stage={q.derived_status} /></span>
            <button onClick={() => setExporting(true)} className="btn-ghost" data-testid="quote-pdf" aria-label="Preview and export"
                    title="Preview the quotation, then download it as PDF or Excel"><FileDown size={14} /><span className="hidden sm:inline"> Preview / Export</span></button>
            {!ws.sale && <button onClick={revise} disabled={busy} className="btn-ghost disabled:opacity-60" aria-label="Revise"><GitBranch size={14} /><span className="hidden sm:inline"> Revise</span></button>}
            {ws.sale ? (
              <>
                <button onClick={() => nav(ws.sale.id ? `/sales/${ws.sale.id}` : `/sales?q=${encodeURIComponent(ws.sale.sale_no || "")}`)} className={canAmend ? "btn-ghost" : "btn-primary"} data-testid="quote-open-sale"
                        aria-label={`Open sale ${ws.sale.sale_no}`}><ArrowRightCircle size={15} /><span className="hidden sm:inline"> Sale {ws.sale.sale_no}</span></button>
                {canAmend && (
                  <button onClick={() => nav(amendTo)} className="btn-primary" data-testid="quote-header-amend"
                          aria-label={`Amend order ${ws.sale.sale_no}`} title="Change the order's lines; each change is recorded on the order">
                    <PencilLine size={15} /><span className="hidden sm:inline"> Amend order</span></button>
                )}
                {canConvert && (
                  <button onClick={reopen} disabled={busy} className="btn-ghost disabled:opacity-60" data-testid="quote-reopen"
                          aria-label="Reopen quotation" title="Undo the order and put this quotation back to Negotiation (only while no money, invoice or PO is recorded)">
                    <Undo2 size={15} /><span className="hidden sm:inline"> Reopen quotation</span></button>
                )}
              </>
            ) : q.derived_status === "Lost" ? null : (
              <button onClick={convert} disabled={pending || busy || !canConvert} aria-label="Convert to Sale" data-testid="quote-convert"
                title={!canConvert ? "Ask an admin to convert this quotation to a sale" : undefined}
                className={`btn-primary ${pending || busy || !canConvert ? "opacity-50 cursor-not-allowed" : ""}`}><ArrowRightCircle size={15} /><span className="hidden sm:inline"> Convert to Sale</span></button>
            )}
          </div>
        } />
      {exporting && (
        <PdfPreviewModal path={`/quotes/${id}/pdf${exportV ? `?version=${exportV}` : ""}`}
                         excelPath={`/quotes/${id}/xlsx${exportV ? `?version=${exportV}` : ""}`}
                         filename={`Quotation ${q.display_no || q.quote_no || id}${exportV ? ` v${exportV}` : ""}`}
                         saveTo={{ entity_type: "quote", entity_id: q.id, category: "Quotation" }}
                         onSaved={() => setAttachRefresh((n) => n + 1)} onClose={() => { setExporting(false); setExportV(0); }} />
      )}
      <div className="p-3 sm:p-6 space-y-4" data-testid="quote-workspace">
        <div className="flex flex-wrap items-center gap-x-3 gap-y-1 text-sm">
          <button onClick={() => nav(`/quotes/${id}`)} className="text-[var(--ink-2)] inline-flex items-center gap-1" data-testid="quote-ws-back"><ChevronLeft size={14} /> Quotation page</button>
          <span className="text-[var(--ink-3)]" data-testid="quote-context">
            For{" "}
            {q.customer_id
              ? <Link to={`/customers/${q.customer_id}`} className="text-[var(--brand)] hover:underline" title="Open the customer">{q.customer || "customer"}</Link>
              : <span title="Not linked to a customer record">{q.customer || "—"} <span className="text-[var(--warn)]">(not linked)</span></span>}
            {q.project_id && <> · <Link to={`/projects/${q.project_id}`} className="text-[var(--brand)] hover:underline">Project</Link></>}
            {q.phone && <span> · {displayPhone(q.phone, q.phone_country_code)}</span>}
            <span className="ml-1 text-[11px]" title="Name and phone as issued on this quotation; the customer record holds the current details">(as issued)</span>
          </span>
        </div>
        {ws.sale && (
          <div className="rounded border border-[var(--border)] bg-[var(--surface-2,#f7f7f7)] px-3 py-2 text-sm text-[var(--ink-2)]" data-testid="quote-locked-note">
            This quotation became order {ws.sale.sale_no}, so its lines and prices are locked as offered and can't be
            edited here. {canAmend
              ? <>To change what the customer is buying, <Link to={amendTo} className="text-[var(--brand)] font-semibold hover:underline"
                                                              data-testid="quote-amend-order">amend the order</Link>; each change is recorded there.</>
              : <>To change what the customer is buying, ask an admin or a Sales Manager to amend order {ws.sale.sale_no}.</>}
          </div>
        )}
        {!ws.sale && !canConvert && !pending && (
          <div className="rounded border border-[var(--border)] bg-[var(--surface-2,#f7f7f7)] px-3 py-2 text-sm text-[var(--ink-2)]" data-testid="quote-convert-admin-note">
            Ask an admin to convert this quotation to a sale.
          </div>
        )}
        {pipeline && <StageProgressBar stages={pipeline} />}
        <ApprovalBar entity="quote" recordId={id} />
        {q.moodboard_id && (
          <div className="rounded border border-[var(--border)] bg-[var(--surface-2,#f7f7f7)] px-3 py-2 text-sm" data-testid="quote-from-moodboard">
            Drafted from Architect Studio moodboard{" "}
            <Link to={`/architect-studio/boards/${q.moodboard_id}`} className="text-[var(--brand)] hover:underline">{q.moodboard_name || "moodboard"}</Link>.
            {q.derived_status === "Draft" && (q.studio_review?.reasons || []).length > 0 && (
              <ul className="mt-1 list-disc pl-5 text-xs text-[var(--ink-3)]">
                {q.studio_review.reasons.map((x, i) => <li key={i}>{x}</li>)}
              </ul>
            )}
          </div>
        )}

        <div className="flex flex-wrap items-center gap-2 text-sm" data-testid="quote-validity">
          <span className="text-[var(--ink-2)]">Offer valid until</span>
          <input type="date" value={q.valid_until || ""} onChange={(e) => setValidity(e.target.value)} disabled={busy}
                 className="px-2 py-1 rounded border border-[var(--border)] bg-white text-sm" aria-label="Offer valid until" />
          {q.expired && (
            <span className="px-2 py-0.5 rounded text-xs font-semibold bg-[var(--danger-soft)] text-[var(--danger)]">
              Expired {fmtDate(q.valid_until)}. Extend the date or revise the quote before the customer accepts.
            </span>
          )}
          <span className="inline-flex items-center gap-1.5 text-[var(--ink-2)] ml-2" data-testid="quote-ws-owner">
            Prepared by
            <span className="w-48"><StaffPicker value={q.by_user || ""} onChange={setOwner} testId="quote-ws-owner-picker" /></span>
          </span>
          {/* Per-quotation facts the division prints as terms (D&W: aluminium rate). */}
          {(preset.quote_fields || []).map((f) => (
            <label key={f.key} className="inline-flex items-center gap-1.5 text-[var(--ink-2)] ml-2" title={f.term ? `Printed: ${f.term}` : undefined}>
              {f.label}
              <input type={f.type === "number" ? "number" : "text"} defaultValue={(q.extra || {})[f.key] || ""}
                     key={`${f.key}-${(q.extra || {})[f.key] || ""}`}
                     onBlur={(e) => e.target.value !== String((q.extra || {})[f.key] || "") && setExtra(f.key, e.target.value)}
                     className="w-24 px-2 py-1 rounded border border-[var(--border)] bg-white text-sm text-right" data-testid={`quote-extra-${f.key}`} />
            </label>
          ))}
        </div>

        {pending && (
          <div className="bg-[var(--warn-soft)] border border-[var(--warn)] rounded-lg px-4 py-3 flex items-center justify-between">
            <span className="text-sm text-[var(--ink)]">
              {approvalNote({ rejected, discounts, discount: q.discount })}
            </span>
            {canApproveDiscount
              ? <div className="flex gap-2"><button onClick={() => approve(true)} className="btn-primary">Approve</button><button onClick={() => approve(false)} className="btn-ghost text-[var(--danger)]">Reject</button></div>
              : <span className="text-xs text-[var(--ink-3)]">{ownsQuote && canDo?.("quotes", "approve") ? "Someone else approves your own quotation" : "Awaiting approval"}</span>}
          </div>
        )}
        {q.approval === "approved" && <div className="text-xs text-[var(--moss)]">✓ Discount approved</div>}

        <div className="flex gap-1 border-b border-[var(--border)] overflow-x-auto">
          {["lines", "versions", "followups", "attachments"].map((t) => (
            <button key={t} onClick={() => setTab(t)} className={`px-3 sm:px-4 py-2 text-sm font-medium border-b-2 -mb-px whitespace-nowrap ${tab === t ? "border-[var(--brand)] text-[var(--brand)]" : "border-transparent text-[var(--ink-3)]"}`}>
              {t === "lines" ? "Line Items" : t === "versions" ? "Versions" : t === "followups" ? "Activity" : "Attachments"}
            </button>
          ))}
        </div>

        {tab === "lines" && (
          <>
            {canCost && mm && ws.costing && !locked && (
              <VendorPricingBar quoteId={id} costing={ws.costing} preset={preset} onChanged={load} />
            )}
            <div className="bg-[var(--surface)] border border-blue-100/80 rounded-2xl overflow-hidden">
              <div className="p-3 border-b border-[var(--border-light)] space-y-2" data-testid="quote-lines-toolbar">
                <div className="flex items-center justify-between gap-2">
                  <div className="font-heading font-semibold text-sm">
                    Line items <span className="text-[var(--ink-3)] font-normal">({ws.lines.length})</span>
                  </div>
                  <div className="flex items-center gap-2">
                    {canCost && (
                      <button type="button" onClick={() => setShowCost(!showCost)} aria-pressed={showCost} data-testid="quote-show-cost"
                              title="Landing prices and margins; only you can see them"
                              className={`inline-flex items-center gap-1 px-2 py-1 rounded-lg border text-xs ${showCost ? "border-[var(--warn)] bg-[var(--warn-soft)] text-[var(--ink)]" : "border-[var(--border)] text-[var(--ink-3)]"}`}>
                        {showCost ? <EyeOff size={13} /> : <Eye size={13} />} {showCost ? "Hide cost" : "Cost & margin"}
                      </button>
                    )}
                    {(preset.print_layouts || []).length > 0 && (
                      <select value={q.print_layout || ""} onChange={(e) => setPrintLayout(e.target.value)} title="How the PDF is laid out"
                              className="px-2 py-1 rounded-lg border border-[var(--border)] bg-white text-xs max-w-[10rem]" data-testid="quote-print-layout">
                        {preset.print_layouts.map((o) => <option key={o.key} value={o.key}>PDF: {o.label}</option>)}
                      </select>
                    )}
                  </div>
                </div>
                {locked ? (
                  <div className="flex flex-wrap items-center justify-between gap-2 text-xs text-[var(--ink-3)]" data-testid="quote-lines-locked">
                    <span>Read-only: this quotation is order {ws.sale.sale_no}.</span>
                    {canAmend && (
                      <Link to={amendTo} className="btn-primary text-sm" data-testid="quote-lines-amend"><PencilLine size={14} /> Amend order</Link>
                    )}
                  </div>
                ) : (<>
                {/* Quick add: search a product (the main way in), add by picture, or a blank line typed by hand. */}
                <div className="flex items-center gap-2">
                  <ProductPicker onPick={addProduct} className="flex-1 min-w-0" testId="quote-product-picker" division={q.division} />
                  <button onClick={() => setGallery(true)} disabled={busy} className="btn-ghost shrink-0 disabled:opacity-60" data-testid="quote-open-gallery"
                          aria-label="Add products by picture" title="Add products by picture">
                    <LayoutGrid size={14} /><span className="hidden sm:inline"> Pictures</span>
                  </button>
                  <button onClick={addLine} disabled={busy} className="btn-ghost shrink-0 disabled:opacity-60" aria-label="Add line" title="Add a blank line"
                          data-testid="quote-add-line"><Plus size={14} /><span className="hidden sm:inline"> Add line</span></button>
                </div>
                <div className="flex items-center gap-2 text-xs text-[var(--ink-3)]">
                  <span>Add to</span>
                  <select value={curGroup} onChange={(e) => setCurGroup(e.target.value)} title="Group new lines are added under"
                          className="px-2 py-1 rounded-lg border border-[var(--border)] bg-white text-xs max-w-[10rem]" data-testid="quote-group-select">
                    <option value="">No group</option>
                    {groupNames.map((g) => <option key={g} value={g}>{g}</option>)}
                  </select>
                  <button onClick={addGroup} className="text-[var(--brand)] inline-flex items-center gap-1" data-testid="quote-add-group"><FolderPlus size={13} /> New group</button>
                </div>
                </>)}
              </div>
              {/* A locked quotation's lines stay visible but every field and button in them is disabled. */}
              <fieldset disabled={locked} className="min-w-0 border-0 p-0 m-0" data-testid="quote-lines-fieldset">
              {phone ? (
              <div data-testid="quote-line-cards">
                {lineGroups.map((g) => (
                  <div key={g || "_"}>
                    {grouped && <div className="px-3 py-1.5 text-xs font-semibold text-[var(--brand)] bg-[var(--brand-soft)]/60 border-t border-[var(--border)]">{g || "Other items"}</div>}
                    {ws.lines.filter((l) => (l.group || "").trim() === g).map((l) => (
                      <LineCard key={l.id} line={l} mm={mm} showMfg={showMfg} markup={mk(l)} range={markupRange} onMarkup={setLineMarkup} patchLine={patchLine} removeLine={removeLine}
                                catalogue={catalogue} finish={finish} over={overLimit(l)} open={openLine === l.id} onToggle={() => toggleLine(l.id)} showCost={showCost}
                                typology={l.typology ? typologyOf(l.typology) : null} stockItem={stock[l.sku]} split={splitById[l.id]} taxPct={q.tax_pct ?? 18}>
                        <LineDetails line={l} mm={mm} specFields={specFields} patchLine={patchLine} groups={groupNames} onPicture={pickPicture}
                                     showMrp={q.print_layout === "pricelist"} typologies={typologies} showModel={preset.layout === "catalogue"} wastage={!!preset.wastage} />
                      </LineCard>
                    ))}
                    {grouped && (
                      <div className="px-3 py-1.5 flex justify-between text-xs text-[var(--ink-3)] border-t border-[var(--border-light)]">
                        <span>Subtotal — {g || "Other items"}{mm && groupSummary[g]?.sft ? ` · ${groupSummary[g].sft} sft` : ""}</span>
                        <span className="font-mono font-semibold text-[var(--ink)]">{inrFull(groupSummary[g]?.subtotal || 0)}</span>
                      </div>
                    )}
                  </div>
                ))}
                {ws.lines.length === 0 && <div className="text-center py-8 text-sm text-[var(--ink-3)]">No line items — add the first.</div>}
              </div>
              ) : (
              <div className="overflow-x-auto">
                <table className="w-full text-sm">
                  <thead className="bg-[var(--surface-2)]">
                    <tr className="text-[11px] uppercase tracking-wider text-[var(--ink-3)]" data-testid={`quote-lines-head-${preset.layout || "area"}`}>
                      <th className="text-left font-semibold px-3 py-2">Description</th>
                      {catalogue && <th className="text-left font-semibold px-3 py-2">Model no.</th>}
                      {inlineSpecs.map((f) => <th key={f.key} className="text-left font-semibold px-3 py-2">{f.label}</th>)}
                      {catalogue ? (
                        <>
                          <th className="text-right font-semibold px-3 py-2" title="Before GST and before the line's discount">Unit price</th>
                          <th className="text-right font-semibold px-3 py-2" title={`Off the unit price. Above ${discounts.limit}% needs an admin's approval`}>Disc %</th>
                          <th className="text-right font-semibold px-3 py-2">Qty</th>
                        </>
                      ) : finish ? (
                        <>
                          <th className="text-right font-semibold px-3 py-2">Rate / Sft</th>
                          <th className="text-right font-semibold px-3 py-2" title="Typed, or measured W × H under the line">Area (Sft)</th>
                        </>
                      ) : (
                        <>
                          <th className="text-right font-semibold px-3 py-2">{mm ? "W (mm)" : "W"}</th>
                          <th className="text-right font-semibold px-3 py-2">{mm ? "H (mm)" : "H"}</th>
                          {mm && <th className="text-right font-semibold px-3 py-2">Sft</th>}
                          <th className="text-right font-semibold px-3 py-2">Qty</th>
                          <th className="text-right font-semibold px-3 py-2">{mm ? "Total Sft" : "Sqft"}</th>
                          {showMfg && <th className="text-right font-semibold px-3 py-2" title="Manufacturer's rate — a landing price, never printed">{mm ? "MFG / Sft" : "MFG rate"}</th>}
                          <th className="text-right font-semibold px-3 py-2">{mm ? "Rate / Sft" : "Rate"}</th>
                        </>
                      )}
                      <th className="text-right font-semibold px-3 py-2">{catalogue ? "After discount" : "Amount"}</th>
                      <th className="w-8"></th>
                    </tr>
                  </thead>
                  <tbody>
                    {lineGroups.map((g) => (
                      <GroupRows key={g || "_"} name={g} grouped={grouped} cols={cols} mm={mm} summary={groupSummary[g]}>
                    {ws.lines.filter((l) => (l.group || "").trim() === g).map((l) => (
                      <LineRows key={l.id} open={openLine === l.id} line={l} mm={mm} specFields={detailSpecs} patchLine={patchLine} cols={cols}
                                groups={groupNames} onPicture={pickPicture} showMrp={q.print_layout === "pricelist" && !(l.discount_pct > 0)}
                                typologies={typologies} showModel={false} wastage={!!preset.wastage} measure={finish}>
                      <tr className={`border-t border-[var(--border-light)] ${openLine === l.id ? "bg-[var(--brand-soft)]/30" : ""}`} data-testid={`quote-row-${l.id}`}>
                        <td className="px-3 py-2">
                          <div className="flex items-start gap-2">
                          <LineThumb line={l} typology={l.typology ? typologyOf(l.typology) : null} onClick={() => toggleLine(l.id)} size="h-9 w-9" />
                          <div className="flex-1 min-w-0">
                          {l.typology && typologyOf(l.typology) && (
                            <div className="flex items-center gap-1.5 mb-1 text-[11px] text-[var(--ink-2)]" data-testid={`quote-line-typology-${l.id}`}>
                              {typologyOf(l.typology).image && <img src={typologyOf(l.typology).image} alt="" className="h-7 w-10 object-contain bg-white rounded border border-[var(--border)]" />}
                              <span className="font-medium">{typologyOf(l.typology).name}</span>
                            </div>
                          )}
                          <I v={l.description} oc={(v) => patchLine(l, { description: v })} testId={`quote-line-desc-${l.id}`} />
                          {l.sku && (
                            <div className="mt-1 flex items-center gap-1.5 text-[10px] text-[var(--ink-3)]" data-testid={`quote-line-sku-${l.id}`}>
                              <span className="font-mono">{l.sku}</span>
                              <StockSplit option={finish} split={splitById[l.id]} testId={`quote-line-stock-${l.id}`} />
                              <PriceHints line={l} item={stock[l.sku]} showCost={showCost} />
                            </div>
                          )}
                          </div>
                          </div>
                        </td>
                        {catalogue && <td className="px-3 py-2 w-28"><I v={l.model_no || ""} oc={(v) => patchLine(l, { model_no: v })} testId={`quote-line-model-${l.id}`} /></td>}
                        {inlineSpecs.map((f) => (
                          <td key={f.key} className="px-3 py-2 w-36"><SpecInput field={f} line={l} patchLine={patchLine} compact /></td>
                        ))}
                        {catalogue ? (
                          <>
                            <td className="px-3 py-2 w-28"><I t="currency" v={listRate(l)} oc={(v) => patchLine(l, unitPriceChange(l, v))} right testId={`quote-line-rate-${l.id}`} />
                              {l.sku && !l.price_auto && !(l.discount_pct > 0) && stock[l.sku]?.price_tiers?.length > 0 && (
                                <button type="button" className="text-[10px] text-[var(--brand)]" onClick={() => patchLine(l, { price_auto: true })}
                                        title="Price this line from the item's quantity pricing again">use qty price</button>
                              )}
                            </td>
                            <td className="px-3 py-2 w-20">
                              <I t="number" v={l.discount_pct || ""} oc={(v) => patchLine(l, lineDiscountChange(l, v))} right testId={`quote-line-disc-${l.id}`} />
                              {overLimit(l) && <div className="text-[10px] text-[var(--danger)] text-right whitespace-nowrap" title={`Above ${discounts.limit}%: an admin approves it`} data-testid={`quote-line-over-${l.id}`}>over limit</div>}
                            </td>
                            <td className="px-3 py-2 w-16"><I t="number" v={l.qty} oc={(v) => patchLine(l, { qty: parseFloat(v) || 0 })} right testId={`quote-line-qty-${l.id}`} /></td>
                          </>
                        ) : finish ? (
                          <>
                            <td className="px-3 py-2 w-24"><I t="currency" v={l.rate} oc={(v) => patchLine(l, { rate: parseFloat(v) || 0, price_auto: false, rate_auto: false })} right testId={`quote-line-rate-${l.id}`} /></td>
                            <td className="px-3 py-2 w-24">
                              {l.w > 0 && l.h > 0
                                ? <div className="text-right font-mono text-[var(--ink-2)]" title="Measured W × H under the line" data-testid={`quote-line-area-${l.id}`}>{(l.sft || 0).toFixed(2)}</div>
                                : <I t="number" v={l.qty} oc={(v) => patchLine(l, { qty: parseFloat(v) || 0 })} right testId={`quote-line-qty-${l.id}`} />}
                            </td>
                          </>
                        ) : (
                          <>
                        <td className={`px-3 py-2 ${mm ? "w-24" : "w-16"}`}><I t="number" v={l.w} oc={(v) => patchLine(l, { w: parseFloat(v) || 0 })} right testId={`quote-line-w-${l.id}`} /></td>
                        <td className={`px-3 py-2 ${mm ? "w-24" : "w-16"}`}><I t="number" v={l.h} oc={(v) => patchLine(l, { h: parseFloat(v) || 0 })} right testId={`quote-line-h-${l.id}`} /></td>
                        {mm && <td className="px-3 py-2 text-right font-mono text-[var(--ink-3)]">{(l.sft_each || 0).toFixed(2)}</td>}
                        <td className="px-3 py-2 w-16"><I t="number" v={l.qty} oc={(v) => patchLine(l, { qty: parseFloat(v) || 0 })} right testId={`quote-line-qty-${l.id}`} /></td>
                        <td className="px-3 py-2 text-right font-mono text-[var(--ink-3)]">{(l.sft || 0).toFixed(2)}</td>
                        {showMfg && (
                          <td className="px-3 py-2 w-24 bg-[var(--warn-soft)]/30">
                            <I t="currency" v={l.cost_rate || ""} oc={(v) => {
                              const cost = parseFloat(v) || 0;
                              patchLine(l, { cost_rate: cost, rate_auto: cost > 0, ...(cost > 0 ? { rate: Math.round(cost * mk(l) * 100) / 100 } : {}) });
                            }} right testId={`quote-line-mfg-${l.id}`} />
                            <MarginHint line={l} markup={mk(l)} range={markupRange} onMarkup={(v) => setLineMarkup(l, v)}
                                        onAuto={() => patchLine(l, { rate_auto: true, rate: Math.round(l.cost_rate * mk(l) * 100) / 100 })} />
                          </td>
                        )}
                        <td className="px-3 py-2 w-24"><I t="currency" v={l.rate} oc={(v) => patchLine(l, { rate: parseFloat(v) || 0, price_auto: false, rate_auto: false })} right testId={`quote-line-rate-${l.id}`} />
                          {l.sku && !l.price_auto && stock[l.sku]?.price_tiers?.length > 0 && (
                            <button type="button" className="text-[10px] text-[var(--brand)]" onClick={() => patchLine(l, { price_auto: true })}
                                    title="Price this line from the item's quantity pricing again">use qty price</button>
                          )}
                        </td>
                          </>
                        )}
                        <td className="px-3 py-2 text-right font-mono font-semibold">
                          {l.discount_pct > 0 && l.list_amount > l.amount && <div className="text-[10px] font-normal line-through text-[var(--ink-3)]">{inrFull(l.list_amount)}</div>}
                          {inrFull(l.amount)}
                        </td>
                        <td className="px-2 py-2 whitespace-nowrap">
                          {/* Not a <button>: the lines fieldset disables every form control on a converted quotation,
                              and the details (picture, specs, model no.) should still open there, read-only. */}
                          <span role="button" tabIndex={0} onClick={() => toggleLine(l.id)} aria-expanded={openLine === l.id} data-testid={`quote-line-more-${l.id}`}
                                onKeyDown={(e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); toggleLine(l.id); } }}
                                title="Picture, specification, group and more" aria-label="Line details"
                                className={`inline-flex p-1 rounded cursor-pointer hover:bg-[var(--surface-2)] ${openLine === l.id ? "text-[var(--brand)]" : "text-[var(--ink-3)]"}`}>
                            <SlidersHorizontal size={13} /></span>
                          <button onClick={() => removeLine(l.id)} aria-label="Remove line" className="p-1 rounded hover:bg-[var(--danger-soft)] text-[var(--danger)]"><Trash2 size={13} /></button>
                        </td>
                      </tr>
                      </LineRows>
                    ))}
                      </GroupRows>
                    ))}
                    {ws.lines.length === 0 && <tr><td colSpan={cols} className="text-center py-8 text-[var(--ink-3)]">No line items — add the first.</td></tr>}
                  </tbody>
                </table>
              </div>
              )}
              </fieldset>
            </div>
            {ws.summary?.sft > 0 && (
              <div className="text-xs text-[var(--ink-2)] flex flex-wrap gap-4" data-testid="quote-summary">
                <span>{preset.line_label || "Openings"}: <b>{ws.summary.openings}</b></span>
                <span>Total area: <b>{ws.summary.sft} sft</b></span>
                <span title="Value after discount ÷ total area, as the quotation's project summary states it">Average rate: <b>{inrFull(ws.summary.avg_rate)} / sft</b></span>
              </div>
            )}
            <fieldset ref={totalsRef} disabled={locked} className="scroll-mt-4 min-w-0 border-0 p-0 m-0" data-testid="quote-totals-fieldset">
              <TotalsBar ws={ws} preset={preset} onSave={saveTotal} busy={busy} transportLabel={`${preset.transport_label || "Transport"} ₹`} />
            </fieldset>
            <StickyTotals ws={ws} preset={preset} target={totalsRef} />
            <div className="grid grid-cols-1 lg:grid-cols-2 gap-3">
              {(ws.payment_schedule || []).length > 0 && (
                <div className="bg-[var(--surface)] border border-blue-100/80 rounded-2xl p-4 text-sm" data-testid="quote-payment-schedule">
                  <div className="text-[10px] uppercase tracking-widest font-semibold text-[var(--ink-3)] mb-2">Payment schedule {preset.gst_extra ? "(incl. GST)" : ""}</div>
                  {ws.payment_schedule.map((s) => (
                    <div key={s.label} className="flex justify-between gap-3 py-0.5">
                      <span>{s.label} <span className="text-[var(--ink-3)]">· {s.pct}%</span></span>
                      <span className="font-mono">{inrFull(s.amount)}</span>
                    </div>
                  ))}
                </div>
              )}
              {ws.cost_summary && showCost && (
                <div className="bg-[var(--warn-soft)]/40 border border-[var(--warn)]/40 rounded-2xl p-4 text-sm" data-testid="quote-margin">
                  <div className="text-[10px] uppercase tracking-widest font-semibold text-[var(--ink-3)] mb-2">Margin — only you can see this</div>
                  {ws.cost_summary.lines_costed > 0 ? (
                    <>
                      <div className="flex justify-between"><span>Cost (MFG / landing)</span><span className="font-mono">{inrFull(ws.cost_summary.cost)}</span></div>
                      <div className="flex justify-between"><span>Value after discount</span><span className="font-mono">{inrFull(ws.totals.value)}</span></div>
                      <div className={`flex justify-between font-semibold ${ws.cost_summary.margin < 0 ? "text-[var(--danger)]" : "text-[var(--moss)]"}`}>
                        <span>Margin</span><span className="font-mono">{inrFull(ws.cost_summary.margin)} · {ws.cost_summary.margin_pct}%</span>
                      </div>
                      {ws.cost_summary.lines_costed < ws.cost_summary.lines && (
                        <div className="text-xs text-[var(--ink-3)] mt-1">Cost known for {ws.cost_summary.lines_costed} of {ws.cost_summary.lines} lines.</div>
                      )}
                    </>
                  ) : <div className="text-xs text-[var(--ink-3)]">Add the MFG rate on a line (or pick it from stock) to see the margin.</div>}
                </div>
              )}
            </div>
          </>
        )}

        {tab === "versions" && (
          <div className="bg-[var(--surface)] border border-blue-100/80 rounded-2xl p-5">
            <div className="text-sm text-[var(--ink-2)] mb-3">This quote has {ws.versions.length} version(s). Current: <span className="font-semibold">v{q.version}</span>.</div>
            <div className="flex flex-wrap gap-2">
              {ws.versions.map((v) => (
                <span key={v} className={`px-3 py-1.5 rounded-lg text-sm ${v === q.version ? "bg-[var(--brand-soft)] text-[var(--brand)] font-semibold" : "bg-[var(--surface-2)] text-[var(--ink-2)]"}`}>v{v}</span>
              ))}
            </div>
            <ul className="mt-3 divide-y border rounded-xl" data-testid="quote-versions">
              {[...ws.versions].reverse().map((v) => (
                <li key={v} className="flex items-center justify-between gap-2 px-3 py-2">
                  <span className="text-sm">Version {v}{v === q.version ? " (current)" : ""}</span>
                  <button type="button" className="btn-ghost text-xs" data-testid={`quote-version-open-${v}`}
                          onClick={() => { setExportV(v === q.version ? 0 : v); setExporting(true); }}><FileDown size={13} /> Open PDF / Excel</button>
                </li>
              ))}
            </ul>
            <div className="flex flex-wrap items-center gap-2 mt-3">
              <button type="button" onClick={keepFinal} disabled={busy} className="btn-primary text-sm disabled:opacity-60" data-testid="quote-final-pdf">
                <Paperclip size={14} /> Attach final PDF</button>
              <span className="text-xs text-[var(--ink-3)]">Saves this quotation's PDF in Attachments. Done on its own when it becomes a sale.</span>
            </div>
            <div className="text-xs text-[var(--ink-3)] mt-3">“Revise” saves the current version's PDF in Attachments, then copies its line items into a new version and reopens the quote as Sent. Earlier versions open above with their own lines.</div>
          </div>
        )}

        {tab === "followups" && (
          <ActivityTimeline
            entity="quote" record={q}
            onLogAppended={(log, record) => setWs((p) => ({ ...p, quote: { ...p.quote, ...record, log } }))}
          />
        )}

        {tab === "attachments" && <AttachmentPanel key={attachRefresh} entity="quote" itemId={q.id} />}
      </div>
    {gallery && <ProductGallery title="Add products by picture" onClose={() => setGallery(false)} onAdd={addFromGallery} testId="quote-gallery" division={q.division} />}
    </>
  );
}

/** True below Tailwind's md breakpoint: the line items are cards there (only one layout is ever in the page). */
function useIsPhone() {
  const query = "(max-width: 767px)";
  const [phone, setPhone] = useState(() => typeof window !== "undefined" && !!window.matchMedia && window.matchMedia(query).matches);
  useEffect(() => {
    if (!window.matchMedia) return undefined;
    const mq = window.matchMedia(query);
    const on = () => setPhone(mq.matches);
    on();
    mq.addEventListener?.("change", on);
    return () => mq.removeEventListener?.("change", on);
  }, []);
  return phone;
}

/** One line on a phone: a compact row (picture, name, qty × price, amount) that opens into the full editor.
 *  Only one line is open at a time, so a quotation of many items reads like a list, not a long form. */
function LineCard({ line: l, mm, showMfg, markup, range, onMarkup, patchLine, removeLine, typology, stockItem, split, taxPct, catalogue, finish, over,
                    open, onToggle, showCost, children }) {
  const num = (k, label, extra = {}) => (
    <label className="block text-[10px] uppercase tracking-wider text-[var(--ink-3)]">
      {label}
      <I t="number" v={l[k]} oc={(v) => patchLine(l, { [k]: parseFloat(v) || 0 })} right testId={`quote-line-${k}-${l.id}`} {...extra} />
    </label>
  );
  const qty = Number(l.qty) || 0;
  const fmtN = (n) => Number(n || 0).toLocaleString("en-IN", { maximumFractionDigits: 2 });
  // The collapsed row's one-line summary of how the amount is made.
  const how = catalogue
    ? `${fmtN(qty)} × ${inrFull(listRate(l))}${Number(l.discount_pct) > 0 ? ` · −${fmtN(l.discount_pct)}%` : ""}`
    : finish
      ? `${l.w > 0 && l.h > 0 ? `${fmtN(l.sft)} sft` : `${fmtN(qty)} sft`} × ${inrFull(l.rate)}`
      : `${l.w > 0 || l.h > 0 ? `${fmtN(l.w)} × ${fmtN(l.h)}${mm ? " mm" : ""} · ` : ""}${fmtN(qty)} no${l.sft ? ` · ${fmtN(l.sft)} sft` : ""} × ${inrFull(l.rate)}`;
  return (
    <div className={`border-t border-[var(--border-light)] ${open ? "bg-[var(--brand-soft)]/20" : ""}`} data-testid={`quote-card-${l.id}`}>
      <div role="button" tabIndex={0} aria-expanded={open} onClick={onToggle} data-testid={`quote-card-toggle-${l.id}`}
           onKeyDown={(e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); onToggle(); } }}
           className="flex items-start gap-3 px-3 py-2.5 cursor-pointer select-none">
        <LineThumb line={l} typology={typology} onClick={undefined} />
        <div className="flex-1 min-w-0">
          <div className={`text-sm leading-snug line-clamp-2 ${l.description ? "text-[var(--ink)]" : "text-[var(--ink-3)] italic"}`}>{l.description || "New line — tap to fill in"}</div>
          {(l.sku || typology) && (
            <div className="mt-0.5 flex flex-wrap items-center gap-x-1.5 gap-y-0.5 text-[10px] text-[var(--ink-3)]" data-testid={`quote-line-sku-${l.id}`}>
              {typology && <span className="font-medium text-[var(--ink-2)]">{typology.name}</span>}
              {l.sku && <span className="font-mono">{l.sku}</span>}
              {l.sku && <StockSplit option={finish} split={split} testId={`quote-line-stock-${l.id}`} />}
            </div>
          )}
          <div className="mt-0.5 text-[11px] font-mono text-[var(--ink-2)] truncate" data-testid={`quote-card-how-${l.id}`}>{how}</div>
          {over && <div className="text-[10px] text-[var(--danger)]">Discount over the limit: an admin approves it</div>}
        </div>
        <div className="text-right shrink-0">
          {l.discount_pct > 0 && l.list_amount > l.amount && <div className="text-[10px] line-through text-[var(--ink-3)] font-mono">{inrFull(l.list_amount)}</div>}
          <div className="font-mono font-semibold text-sm" data-testid={`quote-card-amount-${l.id}`}>{inrFull(l.amount)}</div>
          <ChevronDown size={16} className={`ml-auto mt-1 text-[var(--ink-3)] transition-transform ${open ? "rotate-180" : ""}`} />
        </div>
      </div>
      {open && (
        <div className="px-3 pb-3 space-y-2.5" data-testid={`quote-card-editor-${l.id}`}>
          <textarea value={l.description ?? ""} rows={2} onChange={(e) => patchLine(l, { description: e.target.value })} placeholder="Description"
                    data-testid={`quote-line-desc-${l.id}`} autoFocus={!l.description}
                    className="w-full px-2 py-1.5 rounded border border-[var(--border)] bg-white text-sm outline-none focus:border-[var(--brand)]" />
          {catalogue ? (
            <div className="grid grid-cols-3 gap-2">
              <label className="block text-[10px] uppercase tracking-wider text-[var(--ink-3)]">
                Unit price
                <I t="currency" v={listRate(l)} oc={(v) => patchLine(l, unitPriceChange(l, v))} right testId={`quote-line-rate-${l.id}`} />
              </label>
              <label className="block text-[10px] uppercase tracking-wider text-[var(--ink-3)]">
                Disc %
                <I t="number" v={l.discount_pct || ""} oc={(v) => patchLine(l, lineDiscountChange(l, v))} right testId={`quote-line-disc-${l.id}`} />
                {over && <span className="normal-case text-[var(--danger)]">over limit</span>}
              </label>
              {num("qty", "Qty")}
            </div>
          ) : (
          <>
          <div className="grid grid-cols-3 gap-2">
            {num("w", mm ? "W (mm)" : "W")}
            {num("h", mm ? "H (mm)" : "H")}
            {num("qty", finish && !(l.w > 0 && l.h > 0) ? "Area (sft)" : "Qty")}
          </div>
          <div className="grid grid-cols-3 gap-2 items-end">
            <div className="text-[10px] uppercase tracking-wider text-[var(--ink-3)]">
              {mm ? "Total sft" : "Sqft"}
              <div className="font-mono text-sm text-[var(--ink-2)] py-1">{(l.sft || 0).toFixed(2)}</div>
            </div>
            {showMfg && (
              <label className="block text-[10px] uppercase tracking-wider text-[var(--ink-3)]" title="Manufacturer's rate — a landing price, never printed">
                {mm ? "MFG / sft" : "MFG rate"}
                <I t="currency" v={l.cost_rate || ""} right testId={`quote-line-mfg-${l.id}`} oc={(v) => {
                  const cost = parseFloat(v) || 0;
                  patchLine(l, { cost_rate: cost, rate_auto: cost > 0, ...(cost > 0 ? { rate: Math.round(cost * markup * 100) / 100 } : {}) });
                }} />
                <MarginHint line={l} markup={markup} range={range} onMarkup={(v) => onMarkup(l, v)}
                            onAuto={() => patchLine(l, { rate_auto: true, rate: Math.round(l.cost_rate * markup * 100) / 100 })} />
              </label>
            )}
            <label className="block text-[10px] uppercase tracking-wider text-[var(--ink-3)]">
              {mm ? "Rate / sft" : "Rate"}
              <I t="currency" v={l.rate} oc={(v) => patchLine(l, { rate: parseFloat(v) || 0, price_auto: false, rate_auto: false })} right testId={`quote-line-rate-${l.id}`} />
            </label>
          </div>
          </>
          )}
          {l.sku && (
            <div className="flex flex-wrap items-center gap-x-2 text-[10px] text-[var(--ink-3)]">
              <PriceHints line={l} item={stockItem} showCost={showCost} />
              {!l.price_auto && !(catalogue && l.discount_pct > 0) && stockItem?.price_tiers?.length > 0 && (
                <button type="button" className="text-[var(--brand)]" onClick={() => patchLine(l, { price_auto: true })}>use qty price</button>
              )}
            </div>
          )}
          <div className="bg-[var(--surface-2)]/40 rounded-lg p-2">{children}</div>
          <div className="flex items-center justify-between">
            <button type="button" onClick={() => removeLine(l.id)} className="inline-flex items-center gap-1 text-xs text-[var(--danger)] px-2 py-1 rounded hover:bg-[var(--danger-soft)]"
                    data-testid={`quote-line-remove-${l.id}`}><Trash2 size={13} /> Remove</button>
            <button type="button" onClick={onToggle} className="btn-ghost text-xs" data-testid={`quote-card-done-${l.id}`}>Done</button>
          </div>
        </div>
      )}
    </div>
  );
}

/** A group's heading, its lines and — once a quote has groups — its subtotal. */
function GroupRows({ name, grouped, cols, mm, summary, children }) {
  if (!grouped) return children;
  return (
    <>
      <tr className="bg-[var(--brand-soft)]/60 border-t border-[var(--border)]">
        <td colSpan={cols} className="px-3 py-1.5 text-xs font-semibold text-[var(--brand)]" data-testid={`quote-group-${name || "other"}`}>{name || "Other items"}</td>
      </tr>
      {children}
      <tr className="border-t border-[var(--border-light)]">
        <td colSpan={cols - 2} className="px-3 py-1.5 text-right text-xs text-[var(--ink-3)]">
          Subtotal — {name || "Other items"}{mm && summary?.sft ? ` · ${summary.sft} sft` : ""}
        </td>
        <td className="px-3 py-1.5 text-right font-mono text-xs font-semibold">{inrFull(summary?.subtotal || 0)}</td>
        <td></td>
      </tr>
    </>
  );
}

/** A line row plus its details: group, picture (printed on the quotation),
 *  the typology (Doors & Windows), model number (Furniture), wastage (MAP)
 *  and the specification, whose fields come from Master Data lists. */
function LineRows({ cols, children, open, ...p }) {
  return (
    <>
      {children}
      {open && (
        <tr className="bg-[var(--brand-soft)]/30" data-testid={`quote-line-details-${p.line.id}`}>
          <td colSpan={cols} className="px-3 pb-2 pt-1"><LineDetails {...p} /></td>
        </tr>
      )}
    </>
  );
}

/** A line's picture (its own, else the typology's diagram), or an empty tile; tapping it opens the line. */
function LineThumb({ line, typology, onClick, size = "h-12 w-12" }) {
  const src = line.image_url || typology?.image;
  const cls = `${size} shrink-0 rounded border border-[var(--border)] bg-white overflow-hidden flex items-center justify-center`;
  const inner = src ? <img src={src} alt="" className="h-full w-full object-contain" /> : <Package size={16} className="text-[var(--ink-3)]" />;
  if (!onClick) return <span className={cls} aria-hidden="true">{inner}</span>;
  return <button type="button" onClick={onClick} tabIndex={-1} aria-hidden="true" className={cls}>{inner}</button>;
}

/** The details under a line (table row on a tablet or desktop, inside the card on a phone). */
function LineDetails({ line, mm, specFields, patchLine, groups, onPicture, showMrp, typologies, showModel, wastage, measure }) {
  const [open, setOpen] = useState(false);
  const [typologyCategory, setTypologyCategory] = useState("");
  const fileRef = useRef(null);
  const specs = line.specs || {};
  const filled = specFields.filter((f) => String(specs[f.key] || "").trim()).length;
  const small = "px-1.5 py-0.5 rounded border border-[var(--border)] bg-white text-xs text-[var(--ink)]";
  const measured = line.w > 0 && line.h > 0;
  // Optional, narrows a long typology list the way the source design library's "Category Filter" does — it
  // never restricts what can be picked, just what's offered first.
  const typologyCategories = [...new Set(typologies.map((t) => t.category).filter(Boolean))];
  const shownTypologies = typologyCategory ? typologies.filter((t) => t.category === typologyCategory) : typologies;
  return (
    <>
          <div className="flex flex-wrap items-center gap-3 text-xs">
            {typologies.length > 0 && (
              <>
                {typologyCategories.length > 1 && (
                  <label className="inline-flex items-center gap-1 text-[var(--ink-3)]">
                    Category
                    <select value={typologyCategory} onChange={(e) => setTypologyCategory(e.target.value)}
                            className={`${small} max-w-[11rem]`} data-testid={`quote-line-typology-category-${line.id}`}>
                      <option value="">All</option>
                      {typologyCategories.map((c) => <option key={c} value={c}>{c}</option>)}
                    </select>
                  </label>
                )}
                <label className="inline-flex items-center gap-1 text-[var(--ink-3)]">
                  Typology
                  <select value={line.typology || ""} onChange={(e) => patchLine(line, { typology: e.target.value,
                            ...(e.target.value ? { specs: { ...specs, pattern: typologies.find((t) => t.code === e.target.value)?.pattern || specs.pattern } } : {}) })}
                          className={`${small} max-w-[14rem]`} data-testid={`quote-line-typology-select-${line.id}`}>
                    <option value="">—</option>
                    {shownTypologies.map((t) => <option key={t.code} value={t.code}>{t.code} · {t.name}</option>)}
                  </select>
                </label>
              </>
            )}
            {specFields.length > 0 && (
              // Not a <button>, so it still opens on a converted quotation, whose lines fieldset is disabled.
              <span role="button" tabIndex={0} onClick={() => setOpen((v) => !v)} aria-expanded={open}
                    onKeyDown={(e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); setOpen((v) => !v); } }}
                    className="text-[var(--brand)] inline-flex items-center gap-1 cursor-pointer" data-testid={`quote-line-specs-${line.id}`}>
                <SlidersHorizontal size={12} /> Specification ({filled}/{specFields.length})
              </span>
            )}
            {line.image_url ? (
              <span className="inline-flex items-center gap-1">
                <img src={line.image_url} alt="" className="h-10 w-10 object-contain rounded border border-[var(--border)] bg-white cursor-pointer"
                     onClick={() => fileRef.current?.click()} data-testid={`quote-line-picture-${line.id}`} />
                <button type="button" onClick={() => patchLine(line, { image_url: "" })} title="Remove picture"
                        className="p-0.5 rounded hover:bg-[var(--danger-soft)] text-[var(--danger)]"><X size={12} /></button>
              </span>
            ) : (
              <button type="button" onClick={() => fileRef.current?.click()} className="text-[var(--brand)] inline-flex items-center gap-1"
                      data-testid={`quote-line-add-picture-${line.id}`}
                      title={mm ? "Prints instead of the typology's diagram" : undefined}>
                <ImagePlus size={12} /> {mm ? "Own picture" : "Picture"}
              </button>
            )}
            <input ref={fileRef} type="file" accept="image/*" className="hidden"
                   onChange={(e) => { const f = e.target.files?.[0]; e.target.value = ""; if (f) onPicture(line, f); }} />
            {showModel && (
              <label className="inline-flex items-center gap-1 text-[var(--ink-3)]">
                Model no.
                <input value={line.model_no || ""} onChange={(e) => patchLine(line, { model_no: e.target.value })}
                       className={`${small} w-24`} data-testid={`quote-line-model-${line.id}`} />
              </label>
            )}
            {measure && (
              <span className="inline-flex items-center gap-1 text-[var(--ink-3)]" title="Measure the wall here, or type the area in the table">
                Measured
                <input type="number" value={line.w || ""} placeholder="W ft" onChange={(e) => patchLine(line, measureChange(line, "w", e.target.value))}
                       className={`${small} w-16 text-right`} data-testid={`quote-line-w-${line.id}`} />
                ×
                <input type="number" value={line.h || ""} placeholder="H ft" onChange={(e) => patchLine(line, measureChange(line, "h", e.target.value))}
                       className={`${small} w-16 text-right`} data-testid={`quote-line-h-${line.id}`} />
                {measured && (
                  <>
                    × walls
                    <input type="number" value={line.qty || ""} onChange={(e) => patchLine(line, { qty: parseFloat(e.target.value) || 0 })}
                           className={`${small} w-14 text-right`} data-testid={`quote-line-count-${line.id}`} />
                  </>
                )}
              </span>
            )}
            {wastage && !mm && (
              <label className="inline-flex items-center gap-1 text-[var(--ink-3)]" title="Billed area = measured W × H plus this much">
                Wastage %
                <input type="number" value={line.wastage_pct || ""} onChange={(e) => patchLine(line, { wastage_pct: parseFloat(e.target.value) || 0 })}
                       className={`${small} w-14 text-right`} data-testid={`quote-line-wastage-${line.id}`} />
                {line.sft_measured > 0 && <span>{line.sft_measured} sft measured</span>}
              </label>
            )}
            {showMrp && (
              <label className="inline-flex items-center gap-1 text-[var(--ink-3)]" title="List price before GST, printed beside the offer price (the rate)">
                MRP ₹
                <CurrencyInput value={line.mrp || ""} onChange={(n) => patchLine(line, { mrp: n })}
                       className="w-24 px-1.5 py-0.5 rounded border border-[var(--border)] bg-white text-xs text-right text-[var(--ink)]"
                       testId={`quote-line-mrp-${line.id}`} />
                {line.mrp > line.rate && line.rate > 0 && <span className="text-[var(--moss)]">save {Math.round(100 * (line.mrp - line.rate) / line.mrp)}%</span>}
              </label>
            )}
            {groups.length > 0 && (
              <label className="inline-flex items-center gap-1 text-[var(--ink-3)]">
                Group
                <select value={(line.group || "").trim()} onChange={(e) => patchLine(line, { group: e.target.value })}
                        className={small} data-testid={`quote-line-group-${line.id}`}>
                  <option value="">No group</option>
                  {groups.map((g) => <option key={g} value={g}>{g}</option>)}
                </select>
              </label>
            )}
          </div>
          {open && (
            <div className="grid grid-cols-2 md:grid-cols-3 gap-2 mt-2" data-testid={`quote-line-spec-fields-${line.id}`}>
              {specFields.map((f) => (
                <label key={f.key} className="text-[11px] text-[var(--ink-3)]">
                  {f.label}
                  <SpecInput field={f} line={line} patchLine={patchLine} />
                </label>
              ))}
            </div>
          )}
    </>
  );
}

/** One specification value of a line: a pick from its Master Data list when the list is strict, else free text
 *  that suggests the list's values. `compact` is the size used inside the line table. */
function SpecInput({ field: f, line, patchLine, compact }) {
  const { values } = usePicklists();
  const specs = line.specs || {};
  const opts = f.list ? values(f.list, specs[f.key]) : [];
  const set = (v) => patchLine(line, { specs: { ...specs, [f.key]: v } });
  const box = `w-full px-2 py-1 rounded border border-[var(--border)] bg-white text-[var(--ink)] outline-none focus:border-[var(--brand)] ${compact ? "text-xs" : "text-sm"}`;
  if (f.strict && opts.length > 0) {
    return (
      <select value={specs[f.key] || ""} onChange={(e) => set(e.target.value)} className={box} aria-label={f.label}
              data-testid={`quote-line-spec-${f.key}-${line.id}`}>
        <option value="">—</option>
        {opts.map((o) => <option key={o} value={o}>{o}</option>)}
      </select>
    );
  }
  return (
    <>
      <input value={specs[f.key] || ""} className={box} list={opts.length ? `dl-${f.list}-${line.id}` : undefined} aria-label={f.label}
             onChange={(e) => set(e.target.value)} data-testid={`quote-line-spec-${f.key}-${line.id}`} />
      {opts.length > 0 && <datalist id={`dl-${f.list}-${line.id}`}>{opts.map((o) => <option key={o} value={o} />)}</datalist>}
    </>
  );
}

// A line with its own discount keeps the unit (list) price in `mrp` and the discounted price in `rate`; the server
// works the rate out again on save (normalize_quote_line), these keep the screen in step while typing.
const round2 = (n) => Math.round(n * 100) / 100;
const listRate = (l) => (Number(l.discount_pct) > 0 && Number(l.mrp) > 0 ? Number(l.mrp) : Number(l.rate) || 0);
function unitPriceChange(l, v) {
  const unit = parseFloat(v) || 0;
  const off = Number(l.discount_pct) || 0;
  return off > 0 ? { mrp: unit, rate: round2(unit * (1 - off / 100)), price_auto: false, rate_auto: false }
                 : { rate: unit, price_auto: false, rate_auto: false };
}
function lineDiscountChange(l, v) {
  const off = Math.min(100, Math.max(0, parseFloat(v) || 0));
  const unit = listRate(l);
  return { discount_pct: off, rate: round2(unit * (1 - off / 100)), price_auto: false, rate_auto: false,
           ...(off > 0 ? { mrp: unit } : {}) };
}

// MAP: a line is either an area typed straight in (its quantity) or a wall measured W × H, where the quantity is
// the number of such walls. Starting to measure a line whose quantity was a typed area resets it to one wall.
function measureChange(l, key, v) {
  const n = parseFloat(v) || 0;
  const other = key === "w" ? l.h : l.w;
  const starts = n > 0 && other > 0 && !(l.w > 0 && l.h > 0);
  return { [key]: n, ...(starts ? { qty: 1 } : {}) };
}

/** Why the quotation is waiting for an admin: the discount on the whole quotation, lines discounted past the
 *  company's limit, or both. */
function approvalNote({ rejected, discounts, discount }) {
  const n = discounts.over?.length || 0;
  const lines = n ? `${n} line${n > 1 ? "s are" : " is"} discounted more than ${discounts.limit}%` : "";
  if (rejected) return `The discount was rejected — lower it or ask an admin again.${lines ? ` (${lines}.)` : ""}`;
  if (n && discounts.by_total) return `Discount ${inrFull(discount)} exceeds 10% of subtotal and ${lines} — needs approval.`;
  if (n) return `${lines.charAt(0).toUpperCase()}${lines.slice(1)} — needs approval.`;
  return `Discount ${inrFull(discount)} exceeds 10% of subtotal — needs approval.`;
}

/** Under the MFG rate: the margin at this line's rate, and a way back to
 *  MFG × markup once someone has typed a rate. */
function MarginHint({ line, markup, range, onAuto, onMarkup }) {
  const cost = Number(line.cost_rate) || 0;
  if (!cost) return null;
  const rate = Number(line.rate) || 0;
  const margin = rate > 0 ? Math.round(((rate - cost) / rate) * 100) : null;
  const commit = (raw) => {
    const v = String(raw).trim();
    if (v === String(line.markup ?? "")) return;
    if (v !== "" && !inRange(v, range)) { toast.error(`The markup must be between ${range?.length === 2 ? `${range[0]} and ${range[1]}` : "0 and 20"}`); return; }
    onMarkup?.(v);
  };
  return (
    <div className="text-[10px] text-right mt-0.5 space-x-1" data-testid={`quote-line-margin-${line.id}`}>
      {line.rate_auto ? (
        <span className="text-[var(--moss)] inline-flex items-center gap-0.5" title="This line's own markup; blank = the quotation's">
          ×
          {onMarkup ? (
            <input type="number" step="0.05" defaultValue={line.markup ?? ""} key={`${line.id}-${line.markup ?? ""}`} placeholder={String(markup)}
                   onBlur={(e) => commit(e.target.value)} onKeyDown={(e) => e.key === "Enter" && e.currentTarget.blur()}
                   className="w-12 px-1 py-0 rounded border border-[var(--border)] bg-white text-[10px] text-right font-mono"
                   data-testid={`quote-line-markup-${line.id}`} aria-label="This line's markup" />
          ) : markup}
        </span>
      ) : <button type="button" className="text-[var(--brand)]" onClick={onAuto} title={`Rate = MFG × ${markup}`}>use × {markup}</button>}
      {margin != null && <span className={margin < 0 ? "text-[var(--danger)]" : "text-[var(--ink-3)]"}>{margin}%</span>}
    </div>
  );
}

/** The quotation's money, pinned to the bottom of the screen while the lines are scrolled; it steps aside once the
 *  full totals panel (discount, transport, GST) is in view, and its button jumps there. */
function StickyTotals({ ws, preset, target }) {
  const [hidden, setHidden] = useState(false);
  useEffect(() => {
    const el = target.current;
    if (!el || typeof IntersectionObserver === "undefined") return undefined;
    const io = new IntersectionObserver(([e]) => setHidden(e.isIntersecting), { threshold: 0.15 });
    io.observe(el);
    return () => io.disconnect();
  }, [target]);
  const t = ws.totals || {};
  const n = (ws.lines || []).length;
  if (!n) return null;
  const totalLabel = preset.gst_extra ? "Total excl. GST" : (preset.total_label || "Net payable").replace(" (₹)", "");
  const total = preset.gst_extra ? t.before_tax : t.grand_total;
  return (
    <>
      <div className="h-16" aria-hidden="true" />
      {!hidden && <div className="fixed inset-x-0 bottom-0 z-30 border-t border-[var(--border)] bg-[var(--surface,#fff)] shadow-[0_-2px_10px_rgba(0,0,0,0.06)]
                      pb-[env(safe-area-inset-bottom,0px)]" data-testid="quote-sticky-totals">
        <div className="max-w-screen-2xl mx-auto px-3 sm:px-6 py-2 flex items-center gap-3">
          <div className="flex-1 min-w-0 flex items-baseline gap-x-4 gap-y-0 flex-wrap text-xs text-[var(--ink-3)]">
            <span>{n} item{n > 1 ? "s" : ""}</span>
            <span>Subtotal <b className="font-mono text-[var(--ink-2)]">{inrFull(ws.subtotal)}</b></span>
            {t.discount > 0 && <span className="hidden sm:inline">{t.deal_price > 0 ? "Deal discount" : "Discount"} <b className="font-mono text-[var(--ink-2)]">−{inrFull(t.discount)}</b></span>}
            <span>GST <b className="font-mono text-[var(--ink-2)]">{inrFull(t.tax_total)}</b></span>
          </div>
          <div className="text-right shrink-0">
            <div className="text-[10px] uppercase tracking-wider text-[var(--ink-3)]">{totalLabel}</div>
            <div className="font-mono font-bold text-base text-[var(--ink)]" data-testid="quote-sticky-total">{inrFull(total)}</div>
          </div>
          <button type="button" className="btn-primary shrink-0 text-xs" data-testid="quote-sticky-edit"
                  onClick={() => target.current?.scrollIntoView({ behavior: "smooth", block: "start" })}>Totals</button>
        </div>
      </div>}
    </>
  );
}

function TotalsBar({ ws, preset, onSave, busy, transportLabel }) {
  const modeOf = (qq) => (qq.deal_price > 0 ? "deal" : qq.discount_pct > 0 ? "pct" : "amt");
  const [mode, setMode] = useState(modeOf(ws.quote));
  // A deal closed at a round figure: the discount is worked back on the server (docs/QUOTATIONS.md "Deal price").
  const [deal, setDeal] = useState(ws.quote.deal_price || 0);
  const [basis, setBasis] = useState(ws.quote.deal_price_basis || (preset.gst_extra ? "excl" : "incl"));
  useEffect(() => { setDeal(ws.quote.deal_price || 0); setMode(modeOf(ws.quote)); }, [ws.quote.deal_price]);   // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => { if (ws.quote.deal_price_basis) setBasis(ws.quote.deal_price_basis); }, [ws.quote.deal_price_basis]);
  const [discount, setDiscount] = useState(ws.quote.discount || 0);
  const [pct, setPct] = useState(ws.quote.discount_pct || 0);
  const [transport, setTransport] = useState(ws.quote.transport || 0);
  const [taxPct, setTaxPct] = useState(ws.quote.tax_pct ?? 18);
  useEffect(() => { setTaxPct(ws.quote.tax_pct ?? 18); }, [ws.quote.tax_pct]);
  useEffect(() => { setDiscount(ws.quote.discount || 0); }, [ws.quote.discount]);
  useEffect(() => { setPct(ws.quote.discount_pct || 0); setMode(modeOf(ws.quote)); }, [ws.quote.discount_pct]);   // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => { setTransport(ws.quote.transport || 0); }, [ws.quote.transport]);
  const t = ws.totals;
  const box = "w-24 px-2 py-1.5 rounded border border-[var(--border)] bg-white text-sm text-right font-mono outline-none focus:border-[var(--brand)]";
  const save = () => onSave(
    mode === "deal" ? { deal_price: deal, deal_price_basis: basis, discount: 0, discount_pct: 0 }
      : mode === "pct" ? { discount_pct: pct, discount: 0, deal_price: 0 } : { discount, discount_pct: 0, deal_price: 0 },
    transport, Number(taxPct) || 0);
  return (
    <div className="bg-[var(--surface)] border border-blue-100/80 rounded-2xl p-5 flex flex-col md:flex-row md:items-end gap-4 justify-between" data-testid="quote-totals">
      <div className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-6 gap-4 text-sm">
        <div>
          <Cell label={ws.discounts?.saved > 0 ? "After line discounts" : "Subtotal"} value={inrFull(ws.subtotal)} />
          {ws.discounts?.saved > 0 && (
            <div className="text-[11px] text-[var(--ink-3)] mt-0.5" data-testid="quote-list-total">
              List {inrFull(ws.discounts.list_total)} · off {inrFull(ws.discounts.saved)}
            </div>
          )}
        </div>
        <div>
          <div className="flex items-center gap-1 mb-1">
            <label className="text-[10px] uppercase tracking-widest font-semibold text-[var(--ink-3)]">Discount</label>
            <div className="inline-flex rounded border border-[var(--border)] overflow-hidden text-[10px]" role="radiogroup" aria-label="Discount in rupees or percent">
              {[["amt", "₹", "Discount in rupees"], ["pct", "%", "Discount in percent"], ["deal", "Deal", "Close at a round figure: the discount is worked out"]].map(([k, l, tip]) => (
                <button key={k} type="button" role="radio" aria-checked={mode === k} onClick={() => setMode(k)} title={tip}
                        className={`px-1.5 ${mode === k ? "bg-[var(--brand)] text-white" : ""}`} data-testid={`quote-discount-mode-${k}`}>{l}</button>
              ))}
            </div>
          </div>
          {mode === "deal" ? (
            <>
              <CurrencyInput value={deal} onChange={(n) => setDeal(n)} className={box} testId="quote-deal-price" />
              <div className="inline-flex mt-1 rounded border border-[var(--border)] overflow-hidden text-[10px]" role="radiogroup" aria-label="Deal price includes GST or not">
                {[["incl", "incl. GST"], ["excl", "excl. GST"]].map(([k, l]) => (
                  <button key={k} type="button" role="radio" aria-checked={basis === k} onClick={() => setBasis(k)}
                          className={`px-1.5 ${basis === k ? "bg-[var(--brand)] text-white" : ""}`} data-testid={`quote-deal-basis-${k}`}>{l}</button>
                ))}
              </div>
              {t.deal_price > 0 && t.deal_met !== false && t.discount > 0 && (
                <div className="text-[11px] font-mono text-[var(--ink-2)] mt-0.5" data-testid="quote-deal-discount">
                  Discount {inrFull(t.discount)} ({t.deal_discount_pct}%)
                </div>
              )}
              {t.deal_price > 0 && t.deal_met === false && (
                <div className="text-[11px] text-amber-700 mt-0.5" data-testid="quote-deal-unmet">The lines now come to less than the deal price</div>
              )}
            </>
          ) : mode === "pct"
            ? <input type="number" value={pct} onChange={(e) => setPct(parseFloat(e.target.value) || 0)} className={box} data-testid="quote-discount-pct" />
            : <CurrencyInput value={discount} onChange={(n) => setDiscount(n)} className={box} testId="quote-discount" />}
          {mode === "pct" && t.discount > 0 && <div className="text-[11px] font-mono text-[var(--ink-2)] mt-0.5">= {inrFull(t.discount)}</div>}
        </div>
        <div>
          <label className="text-[10px] uppercase tracking-widest font-semibold text-[var(--ink-3)] block mb-1">{transportLabel}</label>
          <CurrencyInput value={transport} onChange={(n) => setTransport(n)} testId="quote-transport" className={box} />
          {preset.tax_transport && t.transport > 0 && <div className="text-[11px] text-[var(--ink-3)] mt-0.5">GST applies to it too</div>}
        </div>
        <div>
          <label className="text-[10px] uppercase tracking-widest font-semibold text-[var(--ink-3)] block mb-1">GST{preset.gst_extra ? " (extra)" : ""}</label>
          <GstRateInput value={taxPct} onChange={setTaxPct} />
          <div className="text-[11px] font-mono text-[var(--ink-2)] mt-0.5">{inrFull(t.tax_total)} at {ws.quote.tax_pct ?? 18}%</div>
        </div>
        {preset.gst_extra ? (
          <>
            <Cell label={`${preset.total_label || "Grand total"} (excl. GST)`} value={inrFull(t.before_tax)} strong />
            <Cell label="Order value incl. GST" value={inrFull(t.grand_total)} />
          </>
        ) : (
          <>
            {!!t.round_off && <Cell label="Round off" value={inrFull(t.round_off)} />}
            <Cell label={(preset.total_label || "Net payable").replace(" (₹)", "")} value={inrFull(t.grand_total)} strong />
          </>
        )}
      </div>
      <button onClick={save} disabled={busy} className="btn-primary disabled:opacity-60" data-testid="quote-save-totals">{busy ? "Saving…" : "Save totals to quote"}</button>
    </div>
  );
}
function Cell({ label, value, strong }) {
  return (
    <div>
      <div className="text-[10px] uppercase tracking-widest font-semibold text-[var(--ink-3)]">{label}</div>
      <div className={`font-mono ${strong ? "font-bold text-lg text-[var(--ink)]" : "text-[var(--ink-2)]"}`}>{value}</div>
    </div>
  );
}
function I({ v, oc, t = "text", right, testId }) {
  const cls = `w-full px-2 py-1 rounded border border-[var(--border)] bg-white text-xs outline-none focus:border-[var(--brand)] ${right ? "text-right font-mono" : ""}`;
  if (t === "currency") return <CurrencyInput value={v} onChange={(n) => oc(String(n))} testId={testId} className={cls} />;
  return <input type={t} value={v ?? ""} onChange={(e) => oc(e.target.value)} data-testid={testId} className={cls} />;
}


// Under a stock line: which quantity price applies (and the next break), and
// for people allowed to see it, the landing price and margin at this rate.
function PriceHints({ line, item, showCost = false }) {
  if (!item) return null;
  const tiers = item.price_tiers || [];
  const qty = Number(line.qty) || 0;
  const next = tiers.find((t) => qty < t.min_qty);
  const active = [...tiers].reverse().find((t) => qty >= t.min_qty);
  const landing = "cost" in item ? Number(item.cost) || 0 : null;      // landing price, before GST like the rate
  const margin = landing > 0 && line.rate > 0 ? Math.round(((line.rate - landing) / line.rate) * 100) : null;
  return (
    <>
      {line.price_auto && tiers.length > 0 && (
        <span className="text-[var(--moss)]" data-testid={`qty-price-${line.id}`}
              title={tiers.map((t) => `${t.min_qty}+ : ₹${t.price}`).join(" · ")}>
          {active ? `qty price ${active.min_qty}+` : "MRP"}{next ? ` · ${next.min_qty}+ ₹${Math.round(rateFromMrp(next.price))}` : ""}
        </span>
      )}
      {showCost && landing != null && (
        <span className={margin != null && margin < 0 ? "text-[var(--danger)]" : ""} data-testid={`landing-${line.id}`}>
          landing ₹{Math.round(landing).toLocaleString("en-IN")}{margin != null ? ` · margin ${margin}%` : ""}
        </span>
      )}
    </>
  );
}
