import { Fragment, useCallback, useEffect, useState } from "react";
import { X, BookmarkPlus, FileText, Settings2 } from "lucide-react";
import api from "@/lib/api";
import ErrorState from "@/components/ErrorState";
import ProductImage from "./ProductImage";
import { downloadFile } from "@/lib/pdf";
import ProductManager from "./ProductManager";
import { attributeRows, errText, fileSize, money } from "./studioUtils";

const LABEL = { finish: "Finish", colour: "Colour", material: "Material", size: "Size" };

/** Product detail: gallery with thumbnails, description, specifications, and the
 * options to record when saving to a moodboard. Only data the catalogue holds is shown. */
export default function ProductDrawer({ sku, config, boardName, onClose, onSave, saving }) {
  const [p, setP] = useState(null);
  const [err, setErr] = useState("");
  const [idx, setIdx] = useState(0);
  const [variant, setVariant] = useState({});
  const [managing, setManaging] = useState(false);
  const [docErr, setDocErr] = useState("");

  const load = useCallback(() => {
    setP(null); setErr(""); setIdx(0); setVariant({});
    api.get(`/studio/products/${encodeURIComponent(sku)}`)
      .then(({ data }) => setP(data))
      .catch((e) => setErr(errText(e, "Couldn't load this product.")));
  }, [sku]);
  useEffect(load, [load]);

  useEffect(() => {
    const onKey = (e) => { if (e.key === "Escape") onClose(); };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onClose]);

  const images = p?.images || [];
  return (
    <div className="fixed inset-0 z-50 flex justify-end" role="dialog" aria-modal="true" aria-label="Product details">
      <button type="button" aria-label="Close details" className="absolute inset-0 bg-black/40" onClick={onClose} />
      <div className="relative w-full max-w-xl h-full overflow-y-auto bg-[var(--color-surface)] shadow-2xl">
        <div className="sticky top-0 z-10 flex items-center justify-between px-4 py-3 border-b border-[var(--color-border)] bg-[var(--color-surface)]">
          <div className="text-xs font-mono text-[var(--color-text-muted)]">{sku}</div>
          <button type="button" onClick={onClose} aria-label="Close" className="p-2 -mr-2 rounded hover:bg-black/5"><X size={18} /></button>
        </div>
        {err && <ErrorState title="Couldn't load this product" hint={err} onRetry={load} />}
        {!err && !p && (
          <div className="p-4 animate-pulse space-y-3" aria-busy="true">
            <div className="aspect-[4/3] bg-black/5 rounded" /><div className="h-5 w-2/3 bg-black/5 rounded" /><div className="h-4 w-1/2 bg-black/5 rounded" />
          </div>
        )}
        {p && (
          <div className="p-4 space-y-4">
            <ProductImage src={images[idx]} alt={p.image_info?.[idx]?.alt || p.name} ratio="4 / 3" contain className="rounded-md border border-[var(--color-border)]" />
            {p.image_info?.[idx]?.caption && <p className="text-xs text-[var(--color-text-muted)] -mt-2">{p.image_info[idx].caption}</p>}
            {images.length > 1 && (
              <div className="flex gap-2 overflow-x-auto pb-1" role="tablist" aria-label="Pictures">
                {images.map((src, i) => (
                  <button key={i} type="button" role="tab" aria-selected={i === idx} aria-label={p.image_info?.[i]?.has_alt ? p.image_info[i].alt : `Picture ${i + 1} of ${images.length}`}
                          onClick={() => setIdx(i)}
                          className={`shrink-0 w-16 rounded border-2 ${i === idx ? "border-[var(--color-primary)]" : "border-transparent"}`}>
                    <ProductImage src={src} alt="" ratio="1 / 1" />
                  </button>
                ))}
              </div>
            )}
            <div>
              <h2 className="text-lg font-bold text-[var(--color-text)]">{p.name}</h2>
              {p.subtitle && <div className="text-sm text-[var(--color-text-muted)]">{p.subtitle}</div>}
              <div className="text-xs text-[var(--color-text-muted)] mt-1">{[p.division, p.category].filter(Boolean).join(" · ")}</div>
              {p.price != null && (
                <div className="text-base font-semibold mt-2">{money(p.price)}{p.unit ? ` / ${p.unit}` : ""}
                  <span className="text-xs font-normal text-[var(--color-text-muted)]"> indicative</span></div>
              )}
              {p.needs_estimate && <div className="text-xs mt-1 text-[var(--color-text-muted)]">{config?.estimate_note || "Indicative; confirmed by the estimator."}</div>}
            </div>
            {p.description && <p className="text-sm text-[var(--color-text)] whitespace-pre-line">{p.description}</p>}
            {(p.dimensions || p.lead_time || p.moq || (p.features || []).length > 0) && (
              <dl className="text-sm grid grid-cols-[auto,1fr] gap-x-4 gap-y-1">
                {p.dimensions && (<><dt className="text-[var(--color-text-muted)]">Size</dt><dd>{p.dimensions}</dd></>)}
                {p.lead_time && (<><dt className="text-[var(--color-text-muted)]">Lead time</dt><dd>{p.lead_time}</dd></>)}
                {p.moq && (<><dt className="text-[var(--color-text-muted)]">Minimum order</dt><dd>{p.moq}</dd></>)}
                {(p.features || []).map((f, i) => (<div key={i} className="col-span-2 text-[var(--color-text)]">• {f}</div>))}
              </dl>
            )}
            {(() => {
              const rows = attributeRows(config?.attribute_schema, p.division, p.attributes);
              return rows.length > 0 && (
                <div>
                  <h3 className="text-xs font-semibold uppercase tracking-wide text-[var(--color-text-muted)] mb-1">Details</h3>
                  <dl className="text-sm grid grid-cols-[auto,1fr] gap-x-4 gap-y-1" data-testid="product-attributes">
                    {rows.map((r) => (<Fragment key={r.key}><dt className="text-[var(--color-text-muted)]">{r.label}</dt><dd>{r.text}</dd></Fragment>))}
                  </dl>
                  <p className="text-[11px] text-[var(--color-text-muted)] mt-1">For choosing a product. Sizes, series and finishes are confirmed before any quotation.</p>
                </div>
              );
            })()}
            {(p.datasheets || []).length > 0 && (
              <div data-testid="product-datasheets">
                <h3 className="text-xs font-semibold uppercase tracking-wide text-[var(--color-text-muted)] mb-1">Documents</h3>
                <ul className="space-y-1">
                  {p.datasheets.map((d) => (
                    <li key={d.id}>
                      <button type="button" className="inline-flex items-center gap-2 text-sm text-left underline min-h-[40px]"
                              onClick={() => downloadFile(d.url, d.file_name || d.title).catch((e) => setDocErr(errText(e, "Couldn't open the document.")))}>
                        <FileText size={14} /> {d.title} <span className="no-underline text-xs text-[var(--color-text-muted)]">{d.doc_type}{d.revision ? ` · rev ${d.revision}` : ""} · {fileSize(d.size_bytes)}</span>
                      </button>
                    </li>
                  ))}
                </ul>
                {docErr && <div role="alert" className="text-xs text-[var(--color-danger)]">{docErr}</div>}
              </div>
            )}
            {config?.can_manage && (
              <button type="button" onClick={() => setManaging(true)} className="inline-flex items-center gap-2 min-h-[40px] px-3 rounded border border-[var(--color-border)] text-sm">
                <Settings2 size={14} /> Manage details, pictures and documents
              </button>
            )}
            {config?.can_edit && (
              <fieldset className="border-t border-[var(--color-border)] pt-3">
                <legend className="text-xs font-semibold uppercase tracking-wide text-[var(--color-text-muted)] px-0">Options to record</legend>
                <div className="grid grid-cols-2 gap-2 mt-2">
                  {(config.variant_fields || Object.keys(LABEL)).map((k) => (
                    <label key={k} className="text-xs text-[var(--color-text-muted)]">
                      {LABEL[k] || k}
                      <input value={variant[k] || ""} maxLength={60} onChange={(e) => setVariant({ ...variant, [k]: e.target.value })}
                             className="mt-1 w-full min-h-[40px] px-2 rounded border border-[var(--color-border)] bg-[var(--color-surface)] text-sm text-[var(--color-text)]" />
                    </label>
                  ))}
                </div>
                <button type="button" disabled={saving} onClick={() => onSave(p, variant)}
                        className="mt-3 w-full inline-flex items-center justify-center gap-2 min-h-[44px] rounded-[var(--radius-sm)] bg-[var(--color-primary)] text-white font-semibold hover:bg-[var(--color-primary-hover)] disabled:opacity-50">
                  <BookmarkPlus size={16} /> {saving ? "Saving…" : boardName ? `Add to “${boardName}”` : "Save to a moodboard"}
                </button>
              </fieldset>
            )}
          </div>
        )}
      </div>
      {managing && p && <ProductManager product={p} config={config} onChange={setP} onClose={() => setManaging(false)} />}
    </div>
  );
}
