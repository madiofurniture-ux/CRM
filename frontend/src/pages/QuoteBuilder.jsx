import { Fragment, useEffect, useState } from "react";
import { useParams, useNavigate } from "react-router-dom";
import Topbar from "@/components/Topbar";
import SectionTabs from "@/components/SectionTabs";
import api, { formatApiError } from "@/lib/api";
import CustomerProjectPicker from "@/components/CustomerProjectPicker";
import NameOnlyCustomer from "@/components/NameOnlyCustomer";
import PdfPreviewModal from "@/components/PdfPreviewModal";
import CurrencyInput from "@/components/CurrencyInput";
import PicklistSelect from "@/components/PicklistSelect";
import { DivisionLogo } from "@/components/BrandLogo";
import QuoteDraftDialog from "@/components/QuoteDraftDialog";
import { useAuth } from "@/context/AuthContext";
import { useTenantConfig } from "@/context/TenantConfigContext";
import { shrinkImage } from "@/lib/image";
import { inrFull, todayIST } from "@/lib/format";
import { toast } from "sonner";
import {
  GripVertical, Plus, X, FileText, Table2, Wallet, ClipboardList, PenTool,
  Eye, Save, Camera, FilePlus, Sparkles,
} from "lucide-react";

// The starting points: one quotation per division, in that division's own format (the Quote Workspace, the same
// screen Leads, Store Walk and New Quotation open). The old industry templates (Interior & Modular Joinery, …) and
// "Blank Quote" are gone from here: jags (2026-12-15) wants only Furniture, MAP and Doors & Windows quotations.
const DIVISION_QUOTES = {
  Furniture: { title: "Furniture Quotation", about: "Madio Furniture · picture, model no., colour and price per item" },
  MAP: { title: "MAP Quotation", about: "Madio Architectural Plasters · finish, area (sft) and rate per sft" },
  "D&W": { title: "Doors & Windows Quotation", about: "Madio Doors & Windows · window type, width × height (mm), sft" },
};
// Another company's own divisions (e.g. Kitchens) still get a card, named after the division.
const divisionQuoteCard = (d) => DIVISION_QUOTES[d.slug]
  || { title: `${d.name || d.slug} Quotation`, about: "In this division's own quotation format" };

const BLOCK_TYPES = [
  { type: "ITEM_GRID", label: "Room Section / Item Table", icon: Table2 },
  { type: "PAYMENT_MILESTONES", label: "Payment Schedule", icon: Wallet },
  { type: "TERMS_CONDITIONS", label: "Terms & Scope", icon: ClipboardList },
  { type: "TEXT_BLOCK", label: "Text Block", icon: FileText },
  { type: "SIGNATURE_BLOCK", label: "Signature Box", icon: PenTool },
];

const emptyItem = { description: "", model_no: "", w: "", h: "", specs: {}, image_url: "", typology: "",
                    qty: 1, unit_rate: 0, discount_pct: 0, gst_rate: 18 };

function newSection(type) {
  const id = `sec-${Date.now()}-${Math.random().toString(36).slice(2, 6)}`;
  const base = { id, type };
  if (type === "ITEM_GRID") return { ...base, title: "New Item Table", items: [{ ...emptyItem }] };
  if (type === "PAYMENT_MILESTONES") return { ...base, title: "Payment Schedule", items: [], milestones: [{ label: "Advance", pct: 100 }] };
  if (type === "TERMS_CONDITIONS") return { ...base, title: "Terms & Scope", items: [], text: "" };
  if (type === "SIGNATURE_BLOCK") return { ...base, title: "Sign-off", items: [] };
  return { ...base, title: "Text Block", items: [], text: "" };
}

// Mirrors server._compute_quote_financials / _price_item — a live preview;
// the server always recomputes authoritatively on save, this is never trusted.
const round2 = (n) => Math.round(n * 100) / 100;
const MM_PER_SFT = 90000; // lifecycle.MM_PER_SFT — W×H in mm -> sq. ft, MADIO's own rounding of 92,903 mm²/sft.

function priceItem(item) {
  // Per-line rounding must match server._price_item exactly (round each line
  // to paise, then sum — not sum-then-round), or the preview quotes a total
  // the saved record won't agree with. The `|| 1` qty fallback mirrors the
  // server's `lc.money(...) or 1`.
  const qty = Number(item.qty) || 1;
  const rate = Number(item.unit_rate) || 0;
  const w = Number(item.w) || 0, h = Number(item.h) || 0;
  // A row with Width/Height filled (Doors & Windows) bills by area, qty read as a count of openings —
  // same three-step rounding as server._price_item (sft_each, then sft, then amount), which this must
  // never drift from.
  let subtotal;
  if (w > 0 && h > 0) {
    const sftEach = round2(w * h / MM_PER_SFT);
    subtotal = round2(round2(sftEach * qty) * rate);
  } else {
    subtotal = round2(qty * rate);
  }
  const discount = round2(subtotal * (Number(item.discount_pct) || 0) / 100);
  const taxable = subtotal - discount;
  const tax = round2(taxable * (Number(item.gst_rate) || 0) / 100);
  return { subtotal, discount, tax, line_total: round2(taxable + tax) };
}
function computeFinancials(sections) {
  let subtotal = 0, total_discount = 0, total_tax = 0;
  for (const sec of sections) {
    if (sec.type !== "ITEM_GRID") continue;
    for (const item of sec.items) {
      const p = priceItem(item);
      subtotal += p.subtotal; total_discount += p.discount; total_tax += p.tax;
    }
  }
  return { subtotal, total_discount, total_tax, grand_total: subtotal - total_discount + total_tax };
}

export default function QuoteBuilder() {
  const { id } = useParams();
  const navigate = useNavigate();
  const [quote, setQuote] = useState(null);
  const { user, allowedDivisions, canDo } = useAuth();
  const canDraft = typeof canDo === "function" ? canDo("quotes", "create") : true;
  const [drafting, setDrafting] = useState(false);
  const { divisions: allDivisions } = useTenantConfig();
  // A Role limited to some divisions quotes in those only (same rule as the Quotations page).
  const divisions = allowedDivisions ? allDivisions.filter((d) => allowedDivisions.includes(d.slug)) : allDivisions;
  const [starting, setStarting] = useState("");
  const [showTemplates, setShowTemplates] = useState(!id);
  const [selected, setSelected] = useState(null); // { sectionId } | { sectionId, itemIndex }
  const [saving, setSaving] = useState(false);
  const [loading, setLoading] = useState(!!id);
  const [dragSection, setDragSection] = useState(null);
  const [dragItem, setDragItem] = useState(null); // { sectionId, index }
  const [showPdfPreview, setShowPdfPreview] = useState(false);
  // The quote's own division layout — same fields the New Quotation form uses, so an item table here
  // collects what that division's real quotation PDF actually prints (Model Number for Furniture,
  // Finish for MAP, Width/Height for D&W), not a generic set of columns.
  const [lineFields, setLineFields] = useState({ spec_fields: [], area_priced: false, layout: "area" });
  // The D&W typology library (T-01…T-84, each with a name and diagram picture) — the same one the Quote
  // Workspace's own Typology dropdown reads from (GET /quote-settings), so a window picked here prints
  // with a real name and picture instead of whatever free text was typed.
  const [typologies, setTypologies] = useState([]);

  useEffect(() => {
    api.get("/quote-settings").then(({ data }) => setTypologies(data?.typologies || [])).catch(() => setTypologies([]));
    if (id) {
      setLoading(true);
      api.get(`/quotes/${id}`).then(({ data }) => setQuote(data)).finally(() => setLoading(false));
    }
  }, [id]);

  useEffect(() => {
    if (!quote?.division) return;
    api.get(`/quote-settings/line-fields/${encodeURIComponent(quote.division)}`)
      .then(({ data }) => setLineFields(data || { spec_fields: [], area_priced: false, layout: "area" }))
      .catch(() => setLineFields({ spec_fields: [], area_priced: false, layout: "area" }));
  }, [quote?.division]);

  const patchSections = (updater) => {
    setQuote((q) => {
      const sections = updater([...q.sections]);
      return { ...q, sections, financial_summary: computeFinancials(sections) };
    });
  };

  // Who the new quotation is for, asked BEFORE it is made. A quotation used to be created the moment a starting
  // point was clicked, named "New Customer"; leaving the screen then left that placeholder in the quotations list.
  const [forWhom, setForWhom] = useState({ customer: "", customer_id: "", project_id: "", phone: "" });
  const pickFor = ({ customer, project }) => setForWhom(customer
    ? { customer: customer.name || "", customer_id: customer.id, project_id: project?.id || "", phone: customer.phone || "" }
    : { customer: "", customer_id: "", project_id: "", phone: "" });
  const openTemplates = () => {
    // Loading a template from an open quotation starts a new one for the same customer.
    if (quote) setForWhom({ customer: quote.customer || "", customer_id: quote.customer_id || "",
                            project_id: quote.project_id || "", phone: quote.phone || "" });
    setShowTemplates(true);
  };
  const hasFor = Boolean(forWhom.customer_id || forWhom.customer.trim());

  // Makes the quotation in the chosen division (its own logo, layout, terms, GST and validity come from the
  // division's preset on the server) and opens it in the Quote Workspace.
  const startQuotation = async (division) => {
    if (!hasFor) { toast.error("Pick who the quotation is for first"); return; }
    if (starting) return;
    setStarting(division);
    try {
      const { data } = await api.post("/quotes", {
        quote_no: "", date: todayIST(), customer: forWhom.customer.trim(), customer_id: forWhom.customer_id,
        project_id: forWhom.project_id, phone: forWhom.phone, division, by_user: user?.name || "",
      });
      setShowTemplates(false);
      navigate(`/quotes/ws/${data.id}`, { replace: true });
    } catch (e) { toast.error(formatApiError(e.response?.data?.detail)); }
    finally { setStarting(""); }
  };

  const addSection = (type) => {
    if (!quote) return;
    patchSections((sections) => [...sections, newSection(type)]);
  };

  const reorderSections = (fromIdx, toIdx) => {
    patchSections((sections) => {
      const copy = [...sections];
      const [moved] = copy.splice(fromIdx, 1);
      copy.splice(toIdx, 0, moved);
      return copy;
    });
  };

  const reorderItems = (sectionId, fromIdx, toIdx) => {
    patchSections((sections) => sections.map((s) => {
      if (s.id !== sectionId) return s;
      const items = [...s.items];
      const [moved] = items.splice(fromIdx, 1);
      items.splice(toIdx, 0, moved);
      return { ...s, items };
    }));
  };

  const updateSection = (sectionId, patch) => {
    patchSections((sections) => sections.map((s) => s.id === sectionId ? { ...s, ...patch } : s));
  };

  const updateItem = (sectionId, index, patch) => {
    patchSections((sections) => sections.map((s) => {
      if (s.id !== sectionId) return s;
      const items = s.items.map((it, i) => i === index ? { ...it, ...patch } : it);
      return { ...s, items };
    }));
  };

  const updateItemSpec = (sectionId, index, key, value) => {
    patchSections((sections) => sections.map((s) => {
      if (s.id !== sectionId) return s;
      const items = s.items.map((it, i) => i === index ? { ...it, specs: { ...(it.specs || {}), [key]: value } } : it);
      return { ...s, items };
    }));
  };

  const pickItemPicture = async (sectionId, index, file) => {
    if (!file) return;
    try {
      const dataUrl = await shrinkImage(file);
      updateItem(sectionId, index, { image_url: dataUrl });
    } catch (e) { toast.error(e.message || "Could not read that photo"); }
  };

  const removeItem = (sectionId, index) => {
    patchSections((sections) => sections.map((s) => s.id === sectionId ? { ...s, items: s.items.filter((_, j) => j !== index) } : s));
  };

  const addItem = (sectionId) => {
    patchSections((sections) => sections.map((s) => s.id === sectionId ? { ...s, items: [...s.items, { ...emptyItem }] } : s));
  };

  const removeSection = (sectionId) => {
    patchSections((sections) => sections.filter((s) => s.id !== sectionId));
    setSelected(null);
  };

  const save = async () => {
    if (!quote || saving) return;
    setSaving(true);
    try {
      await api.put(`/quotes/${quote.id}`, {
        sections: quote.sections,
        layout_config: { section_order: quote.sections.map((s) => s.id), visible: quote.layout_config?.visible || {} },
      });
      toast.success("Quote saved");
    } catch (e) { toast.error(formatApiError(e.response?.data?.detail)); }
    finally { setSaving(false); }
  };

  // Who the quotation is for: linking fills its name / phone from the customer.
  const setFor = async ({ customer, project }) => {
    try {
      const { data } = await api.put(`/quotes/${quote.id}`, {
        customer_id: customer?.id || "", project_id: project?.id || "",
        ...(customer ? { customer: customer.name, phone: customer.phone || "" } : {}),
      });
      setQuote((q) => ({ ...q, customer_id: data.customer_id, project_id: data.project_id, customer: data.customer, phone: data.phone }));
    } catch (e) { toast.error(formatApiError(e.response?.data?.detail)); }
  };

  const previewPdf = async () => {
    if (!quote) return;
    await save();
    // The PDF reflects whatever was just saved, so save first, then open the
    // modal — it fetches and shows the PDF itself; a separate Download
    // button inside it saves the file without re-fetching.
    setShowPdfPreview(true);
  };

  const typologyOf = (code) => typologies.find((t) => t.code === code);
  const fs = quote ? computeFinancials(quote.sections || []) : null;
  const selectedSection = quote?.sections?.find((s) => s.id === selected?.sectionId);
  const selectedItem = selectedSection && selected?.itemIndex != null ? selectedSection.items[selected.itemIndex] : null;

  return (
    <>
      <Topbar title="Quote Builder" subtitle={quote ? `${quote.quote_no} — ${quote.customer}` : "Choose a starting point"}
        actions={<>
          {canDraft && <button onClick={() => setDrafting(true)} className="btn-ghost" data-testid="qb-draft-notes"><Sparkles size={14} /> Draft from notes</button>}
          <button onClick={openTemplates} className="btn-ghost" data-testid="qb-new-quotation"><FilePlus size={14} /> New Quotation</button>
        </>} />
      {drafting && <QuoteDraftDialog onClose={() => setDrafting(false)} />}
      <SectionTabs group="quotes" />

      {loading && <div className="p-6 text-sm text-[var(--ink-3)]">Loading…</div>}

      {!loading && quote && (
        <div className="flex" style={{ height: "calc(100vh - 65px)" }}>
          {/* Palette */}
          <div className="w-64 shrink-0 border-r border-[var(--border)] p-3 space-y-1.5 overflow-y-auto">
            <div className="text-[11px] uppercase tracking-wider text-[var(--ink-3)] font-semibold mb-1">For</div>
            <CustomerProjectPicker includeWalkIns customerId={quote.customer_id || ""} projectId={quote.project_id || ""} division={quote.division || "Furniture"}
                                   onChange={setFor} testid="qb-cpp" compact />
            <div className="text-[11px] uppercase tracking-wider text-[var(--ink-3)] font-semibold mb-1 pt-3">Blocks</div>
            {BLOCK_TYPES.map((b) => {
              const Icon = b.icon;
              return (
                <div key={b.type} draggable
                  onDragStart={(e) => e.dataTransfer.setData("blockType", b.type)}
                  onClick={() => addSection(b.type)}
                  className="flex items-center gap-2 px-2.5 py-2 rounded-lg border border-[var(--border)] bg-[var(--surface)] text-xs cursor-grab hover:bg-[var(--surface-hover)]"
                  data-testid={`qb-palette-${b.type}`}
                >
                  <Icon size={14} className="text-[var(--ink-3)]" /> {b.label}
                </div>
              );
            })}
          </div>

          {/* Canvas */}
          <div
            className="flex-1 overflow-y-auto p-6 space-y-3"
            onDragOver={(e) => e.preventDefault()}
            onDrop={(e) => {
              const type = e.dataTransfer.getData("blockType");
              if (type) addSection(type);
            }}
            data-testid="qb-canvas"
          >
            {(quote.sections || []).length === 0 && (
              <div className="text-sm text-[var(--ink-3)] border-2 border-dashed border-[var(--border)] rounded-xl p-10 text-center">
                Drag a block here, or click one in the palette.
              </div>
            )}
            {(quote.sections || []).map((sec, i) => (
              <div
                key={sec.id}
                onDragOver={(e) => e.preventDefault()}
                onDrop={() => { if (dragSection != null && dragSection !== i) reorderSections(dragSection, i); setDragSection(null); }}
                className={`bg-[var(--surface)] border rounded-xl p-4 ${selected?.sectionId === sec.id && !selected.itemIndex ? "border-[var(--brand)]" : "border-[var(--border)]"}`}
                data-testid={`qb-section-${sec.id}`}
              >
                <div className="flex items-center gap-2 mb-3">
                  <span draggable onDragStart={() => setDragSection(i)} className="cursor-grab text-[var(--ink-3)]" data-testid={`qb-section-grip-${sec.id}`}>
                    <GripVertical size={16} />
                  </span>
                  <input value={sec.title} onChange={(e) => updateSection(sec.id, { title: e.target.value })}
                    onClick={() => setSelected({ sectionId: sec.id })}
                    className="font-heading font-semibold text-sm flex-1 outline-none bg-transparent" />
                  <span className="text-[10px] uppercase tracking-wider text-[var(--ink-3)]">{sec.type.replace(/_/g, " ")}</span>
                  <button onClick={() => removeSection(sec.id)} className="p-1 rounded hover:bg-[var(--danger-soft)] text-[var(--danger)]"><X size={14} /></button>
                </div>

                {sec.type === "ITEM_GRID" && (
                  <div className="overflow-x-auto">
                    <table className="w-full text-xs">
                      <thead>
                        <tr className="text-[10px] uppercase tracking-wider text-[var(--ink-3)]">
                          <th className="w-6"></th>
                          <th className="text-left font-semibold py-1">Description</th>
                          <th className="text-right font-semibold py-1">
                            {lineFields.area_priced ? "Area (Sft)" : lineFields.layout === "openings" ? "Qty (Nos.)" : "Qty"}
                          </th>
                          <th className="text-right font-semibold py-1">
                            {lineFields.area_priced || lineFields.layout === "openings" ? "Rate (₹/Sft)" : "Rate"}
                          </th>
                          <th className="text-right font-semibold py-1">Disc %</th>
                          <th className="text-right font-semibold py-1">GST %</th>
                          <th className="text-right font-semibold py-1">Line Total</th>
                          <th className="w-6"></th>
                        </tr>
                      </thead>
                      <tbody>
                        {sec.items.map((item, idx) => (
                          <Fragment key={idx}>
                            <tr
                              onDragOver={(e) => e.preventDefault()}
                              onDrop={() => { if (dragItem?.sectionId === sec.id && dragItem.index !== idx) reorderItems(sec.id, dragItem.index, idx); setDragItem(null); }}
                              className={`border-t border-[var(--border-light)] ${selected?.sectionId === sec.id && selected.itemIndex === idx ? "bg-[var(--brand-soft)]" : ""}`}
                            >
                              <td><span draggable onDragStart={() => setDragItem({ sectionId: sec.id, index: idx })} className="cursor-grab text-[var(--ink-3)]"><GripVertical size={12} /></span></td>
                              <td className="py-1 pr-1">
                                <input value={item.description} onChange={(e) => updateItem(sec.id, idx, { description: e.target.value })}
                                  onFocus={() => setSelected({ sectionId: sec.id, itemIndex: idx })}
                                  className="w-full px-1.5 py-1 rounded border border-[var(--border)] bg-white" />
                              </td>
                              {["qty", "unit_rate", "discount_pct", "gst_rate"].map((f) => (
                                <td key={f} className="py-1 pr-1">
                                  {f === "unit_rate" ? (
                                    <CurrencyInput value={item[f]} onChange={(n) => updateItem(sec.id, idx, { [f]: n })}
                                      onFocus={() => setSelected({ sectionId: sec.id, itemIndex: idx })}
                                      className="w-16 px-1.5 py-1 rounded border border-[var(--border)] bg-white text-right" />
                                  ) : (
                                    <input type="number" value={item[f]} onChange={(e) => updateItem(sec.id, idx, { [f]: parseFloat(e.target.value) || 0 })}
                                      onFocus={() => setSelected({ sectionId: sec.id, itemIndex: idx })}
                                      className="w-16 px-1.5 py-1 rounded border border-[var(--border)] bg-white text-right" />
                                  )}
                                </td>
                              ))}
                              <td className="py-1 text-right font-mono font-semibold whitespace-nowrap">{inrFull(priceItem(item).line_total)}</td>
                              <td>
                                <button onClick={() => removeItem(sec.id, idx)} className="p-1 text-[var(--ink-3)] hover:text-[var(--danger)]"><X size={12} /></button>
                              </td>
                            </tr>
                            {/* The division's own fields — Model Number / Picture for a catalogue item
                                (Furniture), Finish + Picture for MAP, Width/Height for D&W — so this prints
                                in that division's real quotation format, not a generic one. */}
                            <tr className="border-b border-[var(--border-light)]">
                              <td></td>
                              <td colSpan={6} className="pb-2">
                                <div className="flex flex-wrap items-end gap-3">
                                  <div className="flex items-center gap-1.5">
                                    <label className="shrink-0 w-7 h-7 rounded border border-dashed border-[var(--border)] bg-white grid place-items-center cursor-pointer overflow-hidden"
                                      title={item.typology && !item.image_url ? "Prints the window type's own diagram" : undefined}>
                                      {item.image_url || typologyOf(item.typology)?.image
                                        ? <img src={item.image_url || typologyOf(item.typology)?.image} alt="" className="w-full h-full object-cover" />
                                        : <Camera size={12} className="text-[var(--ink-3)]" />}
                                      <input type="file" accept="image/*" className="hidden"
                                        onChange={(e) => pickItemPicture(sec.id, idx, e.target.files?.[0])} />
                                    </label>
                                    {item.image_url && (
                                      <button onClick={() => updateItem(sec.id, idx, { image_url: "" })}
                                        className="text-[10px] text-[var(--ink-3)] hover:text-[var(--danger)]">Remove</button>
                                    )}
                                  </div>
                                  {lineFields.layout === "catalogue" && (
                                    <div>
                                      <label className="text-[9px] uppercase tracking-wider text-[var(--ink-3)] block">Model No.</label>
                                      <input value={item.model_no || ""} onChange={(e) => updateItem(sec.id, idx, { model_no: e.target.value })}
                                        className="w-28 px-1.5 py-1 rounded border border-[var(--border)] bg-white" />
                                    </div>
                                  )}
                                  {lineFields.layout === "openings" && (
                                    <>
                                      {typologies.length > 0 && (
                                        <div>
                                          <label className="text-[9px] uppercase tracking-wider text-[var(--ink-3)] block">Window Type</label>
                                          <select value={item.typology || ""} onChange={(e) => updateItem(sec.id, idx, { typology: e.target.value })}
                                            className="w-40 px-1.5 py-1 rounded border border-[var(--border)] bg-white">
                                            <option value="">—</option>
                                            {typologies.map((t) => <option key={t.code} value={t.code}>{t.code} · {t.name}</option>)}
                                          </select>
                                        </div>
                                      )}
                                      <div>
                                        <label className="text-[9px] uppercase tracking-wider text-[var(--ink-3)] block">Width (mm)</label>
                                        <input type="number" value={item.w || ""} onChange={(e) => updateItem(sec.id, idx, { w: parseFloat(e.target.value) || "" })}
                                          className="w-20 px-1.5 py-1 rounded border border-[var(--border)] bg-white text-right" />
                                      </div>
                                      <div>
                                        <label className="text-[9px] uppercase tracking-wider text-[var(--ink-3)] block">Height (mm)</label>
                                        <input type="number" value={item.h || ""} onChange={(e) => updateItem(sec.id, idx, { h: parseFloat(e.target.value) || "" })}
                                          className="w-20 px-1.5 py-1 rounded border border-[var(--border)] bg-white text-right" />
                                      </div>
                                    </>
                                  )}
                                  {lineFields.spec_fields.map((f) => (
                                    <div key={f.key}>
                                      <label className="text-[9px] uppercase tracking-wider text-[var(--ink-3)] block">{f.label}</label>
                                      {f.list ? (
                                        <PicklistSelect list={f.list} value={item.specs?.[f.key] || ""}
                                          onChange={(v) => updateItemSpec(sec.id, idx, f.key, v)}
                                          className="w-28 px-1.5 py-1 rounded border border-[var(--border)] bg-white" />
                                      ) : (
                                        <input value={item.specs?.[f.key] || ""} onChange={(e) => updateItemSpec(sec.id, idx, f.key, e.target.value)}
                                          className="w-28 px-1.5 py-1 rounded border border-[var(--border)] bg-white" />
                                      )}
                                    </div>
                                  ))}
                                </div>
                              </td>
                            </tr>
                          </Fragment>
                        ))}
                      </tbody>
                    </table>
                    <button onClick={() => addItem(sec.id)} className="mt-2 text-xs flex items-center gap-1 text-[var(--brand)]"><Plus size={12} /> Add row</button>
                  </div>
                )}

                {(sec.type === "TERMS_CONDITIONS" || sec.type === "TEXT_BLOCK") && (
                  <textarea value={sec.text || ""} onChange={(e) => updateSection(sec.id, { text: e.target.value })}
                    onFocus={() => setSelected({ sectionId: sec.id })}
                    rows={3} className="w-full px-2 py-1.5 rounded-lg border border-[var(--border)] bg-white text-xs" />
                )}

                {sec.type === "PAYMENT_MILESTONES" && (
                  <div className="space-y-1.5">
                    {(sec.milestones || []).map((m, mi) => (
                      <div key={mi} className="flex gap-2">
                        <input value={m.label} onChange={(e) => {
                          const milestones = sec.milestones.map((x, j) => j === mi ? { ...x, label: e.target.value } : x);
                          updateSection(sec.id, { milestones });
                        }} className="flex-1 px-2 py-1 rounded border border-[var(--border)] bg-white text-xs" />
                        <input type="number" value={m.pct} onChange={(e) => {
                          const milestones = sec.milestones.map((x, j) => j === mi ? { ...x, pct: parseFloat(e.target.value) || 0 } : x);
                          updateSection(sec.id, { milestones });
                        }} className="w-16 px-2 py-1 rounded border border-[var(--border)] bg-white text-xs text-right" />
                        <span className="text-xs self-center text-[var(--ink-3)]">%</span>
                      </div>
                    ))}
                  </div>
                )}
              </div>
            ))}
          </div>

          {/* Inspector */}
          <div className="w-64 shrink-0 border-l border-[var(--border)] p-4 overflow-y-auto">
            <div className="text-[11px] uppercase tracking-wider text-[var(--ink-3)] font-semibold mb-3">Properties</div>
            {!selectedSection && <div className="text-xs text-[var(--ink-3)]">Select a section or line item.</div>}
            {selectedSection && !selectedItem && (
              <div className="space-y-2">
                <label className="text-[11px] text-[var(--ink-3)] block">Section Title</label>
                <input value={selectedSection.title} onChange={(e) => updateSection(selectedSection.id, { title: e.target.value })}
                  className="w-full px-2 py-1.5 rounded border border-[var(--border)] bg-white text-xs" />
              </div>
            )}
            {selectedItem && (
              <div className="space-y-2">
                <div className="text-xs font-medium">{selectedItem.description || "Line item"}</div>
                <label className="text-[11px] text-[var(--ink-3)] block">Discount %</label>
                <input type="number" value={selectedItem.discount_pct}
                  onChange={(e) => updateItem(selectedSection.id, selected.itemIndex, { discount_pct: parseFloat(e.target.value) || 0 })}
                  className="w-full px-2 py-1.5 rounded border border-[var(--border)] bg-white text-xs" />
                <label className="text-[11px] text-[var(--ink-3)] block">GST Rate %</label>
                <input type="number" value={selectedItem.gst_rate}
                  onChange={(e) => updateItem(selectedSection.id, selected.itemIndex, { gst_rate: parseFloat(e.target.value) || 0 })}
                  className="w-full px-2 py-1.5 rounded border border-[var(--border)] bg-white text-xs" />
              </div>
            )}
          </div>
        </div>
      )}

      {quote && fs && (
        <div className="fixed bottom-0 left-0 right-0 bg-white border-t border-[var(--border)] px-6 py-3 flex items-center gap-6 shadow-[0_-2px_8px_rgba(0,0,0,0.06)] z-40">
          <div>
            <div className="text-[10px] uppercase tracking-wider text-[var(--ink-3)]">Grand Total</div>
            <div className="font-heading font-bold text-lg">{inrFull(fs.grand_total)}</div>
          </div>
          <div title="No cost basis is tracked per line item in this builder, so this is the effective discount rate achieved, not a true profit margin.">
            <div className="text-[10px] uppercase tracking-wider text-[var(--ink-3)]">Effective Discount %</div>
            <div className="font-heading font-bold text-lg">{fs.subtotal ? ((fs.total_discount / fs.subtotal) * 100).toFixed(1) : "0.0"}%</div>
          </div>
          <div className="flex-1" />
          <button onClick={previewPdf} className="btn-ghost" data-testid="qb-preview-pdf"><Eye size={14} /> Preview PDF</button>
          <button onClick={save} disabled={saving} className="btn-primary disabled:opacity-60" data-testid="qb-save-quote">
            <Save size={14} /> {saving ? "Saving…" : "Save Quote"}
          </button>
        </div>
      )}

      {showTemplates && (
        <div className="fixed inset-0 bg-black/40 z-50 flex items-center justify-center p-4" onClick={() => quote && setShowTemplates(false)}>
          <div className="bg-white rounded-xl border border-[var(--border)] w-full max-w-2xl p-5 max-h-[92vh] overflow-y-auto" onClick={(e) => e.stopPropagation()}>
            <div className="flex items-center justify-between mb-4">
              <h3 className="font-heading font-semibold text-lg">Choose a Starting Point</h3>
              {quote && <button onClick={() => setShowTemplates(false)}><X size={16} /></button>}
            </div>
            <div className="mb-4" data-testid="qb-for">
              <div className="text-xs font-semibold text-[var(--ink-3)] mb-1">Who is it for? *</div>
              <CustomerProjectPicker includeWalkIns customerId={forWhom.customer_id} projectId={forWhom.project_id}
                                     onChange={pickFor} testid="qb-new-cpp" />
              {!forWhom.customer_id && (
                <NameOnlyCustomer value={forWhom.customer} testid="qb-name-only"
                                  onSave={(n) => setForWhom({ customer: n, customer_id: "", project_id: "", phone: "" })} />
              )}
              {!hasFor && <p className="mt-1 text-[11px] text-[var(--ink-3)]">Pick the customer, then a starting point.</p>}
            </div>
            <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
              {divisions.map((d) => {
                const card = divisionQuoteCard(d);
                return (
                  <button key={d.id || d.slug} onClick={() => startQuotation(d.slug)} disabled={!hasFor || !!starting}
                    className="text-left p-4 rounded-xl border border-[var(--border)] hover:border-[var(--brand)] hover:bg-[var(--brand-soft)] transition disabled:opacity-50 disabled:pointer-events-none"
                    data-testid={`qb-division-${d.slug}`}>
                    <div className="h-8 mb-2 flex items-center">
                      <DivisionLogo division={d.slug} className="h-7" fallback />
                    </div>
                    <div className="font-semibold text-sm mb-1">{card.title}</div>
                    <div className="text-xs text-[var(--ink-3)]">{card.about}</div>
                    <div className="mt-2 text-xs font-medium text-[var(--brand)]">
                      {starting === d.slug ? "Starting…" : "Start Quotation →"}
                    </div>
                  </button>
                );
              })}
            </div>
          </div>
        </div>
      )}
      {showPdfPreview && quote && (
        <PdfPreviewModal path={`/quotes/${quote.id}/pdf`} excelPath={`/quotes/${quote.id}/xlsx`} filename={`Quotation ${quote.quote_no || quote.id}`}
          saveTo={{ entity_type: "quote", entity_id: quote.id, category: "Quotation" }}
          onClose={() => setShowPdfPreview(false)} />
      )}
    </>
  );
}
