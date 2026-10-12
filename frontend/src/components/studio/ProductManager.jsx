import { useRef, useState } from "react";
import { toast } from "sonner";
import { ArrowDown, ArrowUp, FileUp, Star, Trash2, Upload, X } from "lucide-react";
import api from "@/lib/api";
import { downloadFile } from "@/lib/pdf";
import ProductImage from "./ProductImage";
import { checkDocFile, checkImageFile, errText, fileSize, isConflict, schemaKey } from "./studioUtils";

const input = "w-full min-h-[40px] px-2 rounded border border-[var(--color-border)] bg-[var(--color-surface)] text-sm text-[var(--color-text)]";
const btn = "min-h-[40px] px-3 rounded border border-[var(--color-border)] text-sm font-medium disabled:opacity-50 inline-flex items-center gap-1";
const primary = "min-h-[40px] px-4 rounded bg-[var(--color-primary)] text-white text-sm font-semibold disabled:opacity-50 inline-flex items-center gap-1";

/** Catalogue management for people who may edit the catalogue: structured details, pictures and datasheets.
 * Every change goes through the server (which checks the person again); the product detail it returns replaces the old one. */
export default function ProductManager({ product, config, onChange, onClose }) {
  const [tab, setTab] = useState("details");
  const tabs = [["details", "Details"], ["pictures", "Pictures"], ["documents", "Datasheets"]];
  return (
    <div className="fixed inset-0 z-[60] flex items-center justify-center p-0 sm:p-4" role="dialog" aria-modal="true" aria-label={`Manage ${product.name}`}>
      <button type="button" aria-label="Close" className="absolute inset-0 bg-black/50" onClick={onClose} />
      <div className="relative w-full sm:max-w-2xl h-full sm:h-auto sm:max-h-[90vh] overflow-y-auto bg-[var(--color-surface)] sm:rounded-lg shadow-2xl">
        <div className="sticky top-0 z-10 bg-[var(--color-surface)] border-b border-[var(--color-border)] px-4 pt-3">
          <div className="flex items-center justify-between">
            <div><div className="text-[11px] font-mono text-[var(--color-text-muted)]">{product.sku}</div><h2 className="font-semibold">{product.name}</h2></div>
            <button type="button" onClick={onClose} aria-label="Close" className="p-2 -mr-2"><X size={18} /></button>
          </div>
          <div role="tablist" className="flex gap-1 mt-2">
            {tabs.map(([id, label]) => (
              <button key={id} role="tab" aria-selected={tab === id} type="button" onClick={() => setTab(id)}
                      className={`px-3 min-h-[40px] text-sm border-b-2 ${tab === id ? "border-[var(--color-primary)] font-semibold" : "border-transparent text-[var(--color-text-muted)]"}`}>{label}</button>
            ))}
          </div>
        </div>
        <div className="p-4">
          {tab === "details" && <Details product={product} config={config} onChange={onChange} />}
          {tab === "pictures" && <Pictures product={product} config={config} onChange={onChange} />}
          {tab === "documents" && <Documents product={product} config={config} onChange={onChange} />}
        </div>
      </div>
    </div>
  );
}

function Details({ product, config, onChange }) {
  const fields = (config.attribute_schema || {})[schemaKey(product.division)] || [];
  const start = () => Object.fromEntries(fields.map((f) => [f.key, f.kind === "many" ? (product.attributes?.[f.key] || []).join(", ")
    : f.kind === "bool" ? (product.attributes?.[f.key] === undefined ? "" : String(product.attributes[f.key])) : String(product.attributes?.[f.key] ?? "")]));
  const [vals, setVals] = useState(start);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  if (!fields.length) return <p className="text-sm text-[var(--color-text-muted)]">This product's division has no structured details yet.</p>;
  const save = async () => {
    setBusy(true); setErr("");
    const body = {};
    for (const f of fields) {
      const now = vals[f.key];
      if (now === start()[f.key]) continue;
      body[f.key] = f.kind === "many" ? now.split(",").map((x) => x.trim()).filter(Boolean)
        : f.kind === "bool" ? (now === "" ? "" : now === "true") : f.kind === "mm" ? (now === "" ? "" : Number(now)) : now.trim();
    }
    if (!Object.keys(body).length) { setBusy(false); return; }
    try {
      const { data } = await api.put(`/studio/products/${encodeURIComponent(product.sku)}/attributes`, { attributes: body });
      onChange(data); toast.success("Details saved");
    } catch (e) { setErr(errText(e)); } finally { setBusy(false); }
  };
  return (
    <form onSubmit={(e) => { e.preventDefault(); save(); }} className="space-y-3">
      <p className="text-xs text-[var(--color-text-muted)]">Only enter what is verified. Empty means unknown, and the product simply does not appear under that filter. Sizes are the product's own size in millimetres, not a project opening.</p>
      <div className="grid sm:grid-cols-2 gap-3">
        {fields.map((f) => (
          <label key={f.key} className="text-xs text-[var(--color-text-muted)]">
            {f.label}
            {f.kind === "bool" ? (
              <select className={input} value={vals[f.key]} onChange={(e) => setVals({ ...vals, [f.key]: e.target.value })}>
                <option value="">Unknown</option><option value="true">Yes</option><option value="false">No</option>
              </select>
            ) : f.kind === "one" && f.choices.length ? (
              <select className={input} value={vals[f.key]} onChange={(e) => setVals({ ...vals, [f.key]: e.target.value })}>
                <option value="">Not set</option>
                {[...new Set([vals[f.key], ...f.choices].filter(Boolean))].map((c) => <option key={c} value={c}>{c}</option>)}
              </select>
            ) : (
              <input className={input} value={vals[f.key]} inputMode={f.kind === "mm" ? "decimal" : undefined} maxLength={f.kind === "many" ? 200 : 60}
                     placeholder={f.kind === "many" ? (f.choices.length ? f.choices.slice(0, 3).join(", ") : "Separate values with commas") : ""}
                     onChange={(e) => setVals({ ...vals, [f.key]: e.target.value })} />
            )}
            {f.kind === "many" && f.choices.length > 0 && <span className="block mt-1">Allowed: {f.choices.join(", ")}</span>}
          </label>
        ))}
      </div>
      {err && <div role="alert" className="text-xs text-[var(--color-danger)]">{err}</div>}
      <button type="submit" disabled={busy} className={primary}>{busy ? "Saving…" : "Save details"}</button>
    </form>
  );
}

function Pictures({ product, config, onChange }) {
  const limits = config.limits || {};
  const info = product.image_info || [];
  const [busy, setBusy] = useState("");
  const [err, setErr] = useState("");
  const [file, setFile] = useState(null);
  const [preview, setPreview] = useState("");
  const [alt, setAlt] = useState("");
  const [caption, setCaption] = useState("");
  const [progress, setProgress] = useState(0);
  const [text, setText] = useState({});
  const fileRef = useRef(null);
  const sku = encodeURIComponent(product.sku);
  const put = async (body, msg) => {
    setBusy("put"); setErr("");
    try {
      const { data } = await api.put(`/studio/products/${sku}/images`, { ...body, expected_rev: product.image_rev });
      onChange(data); setText({}); if (msg) toast.success(msg);
    } catch (e) { setErr(errText(e)); if (isConflict(e)) toast.error("The pictures changed elsewhere. Reload this product."); } finally { setBusy(""); }
  };
  const pick = (f) => {
    setErr(""); if (preview) URL.revokeObjectURL(preview);
    const problem = f ? checkImageFile(f, limits) : "";
    if (problem) { setErr(problem); setFile(null); setPreview(""); if (fileRef.current) fileRef.current.value = ""; return; }
    setFile(f || null); setPreview(f ? URL.createObjectURL(f) : "");
  };
  const upload = async () => {
    if (!file || busy) return;
    setBusy("up"); setErr(""); setProgress(0);
    const fd = new FormData(); fd.append("file", file); fd.append("alt", alt); fd.append("caption", caption);
    try {
      const { data } = await api.post(`/studio/products/${sku}/images`, fd, { onUploadProgress: (e) => e.total && setProgress(Math.round((100 * e.loaded) / e.total)) });
      onChange(data); toast.success("Picture added");
      pick(null); setAlt(""); setCaption("");
    } catch (e) { setErr(errText(e, "The upload failed. Try again.")); } finally { setBusy(""); }
  };
  const remove = async (id) => {
    if (!window.confirm("Remove this picture from the product? Quotations already made keep the picture they were made with.")) return;
    setBusy(id);
    try { const { data } = await api.delete(`/studio/products/${sku}/images/${id}`); onChange(data); toast.success("Picture removed"); }
    catch (e) { setErr(errText(e)); } finally { setBusy(""); }
  };
  const move = (i, d) => { const ids = info.map((x) => x.id); const j = i + d; if (j < 0 || j >= ids.length) return; [ids[i], ids[j]] = [ids[j], ids[i]]; put({ order: ids }); };
  const edited = (x) => text[x.id] && (text[x.id].alt !== undefined || text[x.id].caption !== undefined);
  return (
    <div className="space-y-4">
      {info.length === 0 && <p className="text-sm text-[var(--color-text-muted)]">No pictures yet. Add one below.</p>}
      <ul className="space-y-3">
        {info.map((x, i) => (
          <li key={x.id} className="flex gap-3 border border-[var(--color-border)] rounded-lg p-2">
            <div className="w-24 shrink-0"><ProductImage src={product.images[i]} alt={x.alt} ratio="1 / 1" contain /></div>
            <div className="flex-1 min-w-0 space-y-1">
              <div className="flex flex-wrap items-center gap-1">
                {x.primary ? <span className="text-xs font-semibold inline-flex items-center gap-1"><Star size={12} /> Primary</span>
                  : <button type="button" className={btn} disabled={Boolean(busy)} onClick={() => put({ primary: x.id }, "Primary picture changed")}>Make primary</button>}
                <button type="button" aria-label="Move earlier" className={btn} disabled={Boolean(busy) || i === 0} onClick={() => move(i, -1)}><ArrowUp size={14} /></button>
                <button type="button" aria-label="Move later" className={btn} disabled={Boolean(busy) || i === info.length - 1} onClick={() => move(i, 1)}><ArrowDown size={14} /></button>
                <button type="button" aria-label="Remove picture" className={`${btn} text-[var(--color-danger)]`} disabled={Boolean(busy)} onClick={() => remove(x.id)}><Trash2 size={14} /></button>
              </div>
              <input aria-label="Alt text" className={input} maxLength={limits.alt || 160} placeholder="Alt text: what the picture shows"
                     value={text[x.id]?.alt ?? (x.has_alt ? x.alt : "")} onChange={(e) => setText({ ...text, [x.id]: { ...text[x.id], alt: e.target.value } })} />
              <input aria-label="Caption" className={input} maxLength={limits.caption || 200} placeholder="Caption (optional)"
                     value={text[x.id]?.caption ?? x.caption} onChange={(e) => setText({ ...text, [x.id]: { ...text[x.id], caption: e.target.value } })} />
              {edited(x) && <button type="button" className={primary} disabled={Boolean(busy)} onClick={() => put({ meta: { [x.id]: text[x.id] } }, "Saved")}>Save text</button>}
            </div>
          </li>
        ))}
      </ul>
      <fieldset className="border border-dashed border-[var(--color-border)] rounded-lg p-3 space-y-2" disabled={info.length >= (limits.images || 8)}>
        <legend className="text-xs font-semibold px-1">Add a picture ({info.length} of {limits.images || 8})</legend>
        <input ref={fileRef} type="file" accept=".jpg,.jpeg,.png,.webp,image/jpeg,image/png,image/webp" aria-label="Picture file" onChange={(e) => pick(e.target.files?.[0])} className="text-sm" />
        {preview && <div className="w-40"><ProductImage src={preview} alt="Preview of the picture to add" ratio="4 / 3" contain eager /></div>}
        <input aria-label="New picture alt text" className={input} maxLength={limits.alt || 160} placeholder="Alt text" value={alt} onChange={(e) => setAlt(e.target.value)} />
        <input aria-label="New picture caption" className={input} maxLength={limits.caption || 200} placeholder="Caption (optional)" value={caption} onChange={(e) => setCaption(e.target.value)} />
        <p className="text-xs text-[var(--color-text-muted)]">JPG, PNG or WEBP, up to {limits.image_mb || 8} MB. Stored as a JPEG of at most 1000 px; camera and author details are not kept.</p>
        <button type="button" className={primary} disabled={!file || Boolean(busy)} onClick={upload}><Upload size={14} /> {busy === "up" ? `Uploading ${progress}%` : "Add picture"}</button>
      </fieldset>
      {err && <div role="alert" className="text-xs text-[var(--color-danger)]">{err}</div>}
    </div>
  );
}

function Documents({ product, config, onChange }) {
  const limits = config.limits || {};
  const docs = product.datasheets || [];
  const ready = config.storage?.datasheets_ready;
  const can = config.can_manage_documents;
  const [busy, setBusy] = useState("");
  const [err, setErr] = useState("");
  const [file, setFile] = useState(null);
  const [form, setForm] = useState({ title: "", doc_type: "Datasheet", revision: "", audience: "internal" });
  const [edit, setEdit] = useState(null);
  const fileRef = useRef(null);
  const sku = encodeURIComponent(product.sku);
  const send = async (method, url, body, msg) => {
    setBusy(url); setErr("");
    try { const { data } = await api.request({ method, url, data: body }); onChange(data); if (msg) toast.success(msg); return true; }
    catch (e) { setErr(errText(e, "That didn't work. Try again.")); return false; } finally { setBusy(""); }
  };
  const formData = (f, extra = {}) => { const fd = new FormData(); Object.entries({ ...f, ...extra }).forEach(([k, v]) => v !== undefined && v !== null && fd.append(k, v)); return fd; };
  const add = async () => {
    const problem = checkDocFile(file, limits); if (problem) { setErr(problem); return; }
    if (await send("post", `/studio/products/${sku}/datasheets`, formData(form, { file }), "Document added")) { setFile(null); if (fileRef.current) fileRef.current.value = ""; setForm({ ...form, title: "", revision: "" }); }
  };
  const saveEdit = async () => {
    const problem = edit.file ? checkDocFile(edit.file, limits) : ""; if (problem) { setErr(problem); return; }
    const { id, file: f, ...meta } = edit;
    if (await send("put", `/studio/products/${sku}/datasheets/${id}`, formData(meta, f ? { file: f } : {}), "Document saved")) setEdit(null);
  };
  const open = async (d) => { try { await downloadFile(d.url, d.file_name || d.title); } catch (e) { setErr(errText(e, "Couldn't open the document.")); } };
  return (
    <div className="space-y-4">
      {!can && <p className="text-sm text-[var(--color-text-muted)]" role="status">You can see the documents but need the Documents permission to add or change them.</p>}
      {can && !ready && <p className="text-sm text-[var(--color-danger)]" role="alert">Documents can't be saved yet: {config.storage?.problem || "file storage isn't set up"}</p>}
      {docs.length === 0 && <p className="text-sm text-[var(--color-text-muted)]">No documents are attached to this product.</p>}
      <ul className="space-y-2">
        {docs.map((d) => (
          <li key={d.id} className="border border-[var(--color-border)] rounded-lg p-3 text-sm">
            <div className="flex flex-wrap items-center gap-2">
              <div className="flex-1 min-w-[10rem]">
                <div className="font-medium">{d.title}</div>
                <div className="text-xs text-[var(--color-text-muted)]">{d.doc_type}{d.revision ? ` · rev ${d.revision}` : ""} · {fileSize(d.size_bytes)}
                  {d.audience && <> · <strong>{d.audience === "architect" ? "Shown to architects" : "Internal only"}</strong></>}{d.file_version > 1 ? ` · file v${d.file_version}` : ""}</div>
              </div>
              <button type="button" className={btn} onClick={() => open(d)}>Download</button>
              {can && <button type="button" className={btn} onClick={() => setEdit({ id: d.id, title: d.title, doc_type: d.doc_type, revision: d.revision, audience: d.audience || "internal" })}>Edit</button>}
              {can && <button type="button" className={`${btn} text-[var(--color-danger)]`} aria-label={`Delete ${d.title}`} disabled={Boolean(busy)}
                              onClick={() => window.confirm(`Delete “${d.title}”? The file is removed too.`) && send("delete", `/studio/products/${sku}/datasheets/${d.id}`, undefined, "Document deleted")}><Trash2 size={14} /></button>}
            </div>
            {edit?.id === d.id && (
              <div className="mt-3 grid sm:grid-cols-2 gap-2">
                <DocFields v={edit} set={(v) => setEdit({ ...edit, ...v })} config={config} />
                <label className="text-xs text-[var(--color-text-muted)] sm:col-span-2">Replace the file (optional)
                  <input type="file" accept=".pdf,.png,.jpg,.jpeg,.webp" className="block text-sm mt-1" onChange={(e) => setEdit({ ...edit, file: e.target.files?.[0] || null })} /></label>
                <div className="sm:col-span-2 flex gap-2"><button type="button" className={primary} disabled={Boolean(busy)} onClick={saveEdit}>Save</button><button type="button" className={btn} onClick={() => setEdit(null)}>Cancel</button></div>
              </div>
            )}
          </li>
        ))}
      </ul>
      {can && ready && (
        <fieldset className="border border-dashed border-[var(--color-border)] rounded-lg p-3 space-y-2">
          <legend className="text-xs font-semibold px-1">Attach a document</legend>
          <p className="text-xs text-[var(--color-text-muted)]">Attach only documents you hold. New documents are internal until you mark them for architects; check a supplier document for names and prices first.</p>
          <input ref={fileRef} type="file" accept=".pdf,.png,.jpg,.jpeg,.webp" aria-label="Document file" className="text-sm" onChange={(e) => setFile(e.target.files?.[0] || null)} />
          <div className="grid sm:grid-cols-2 gap-2"><DocFields v={form} set={(v) => setForm({ ...form, ...v })} config={config} /></div>
          <button type="button" className={primary} disabled={!file || Boolean(busy)} onClick={add}><FileUp size={14} /> {busy ? "Uploading…" : "Add document"}</button>
        </fieldset>
      )}
      {err && <div role="alert" className="text-xs text-[var(--color-danger)]">{err}</div>}
    </div>
  );
}

function DocFields({ v, set, config }) {
  return (
    <>
      <label className="text-xs text-[var(--color-text-muted)]">Title<input className={input} value={v.title} maxLength={120} onChange={(e) => set({ title: e.target.value })} /></label>
      <label className="text-xs text-[var(--color-text-muted)]">Type
        <select className={input} value={v.doc_type} onChange={(e) => set({ doc_type: e.target.value })}>{(config.datasheet_types || []).map((t) => <option key={t}>{t}</option>)}</select></label>
      <label className="text-xs text-[var(--color-text-muted)]">Revision<input className={input} value={v.revision} maxLength={30} onChange={(e) => set({ revision: e.target.value })} /></label>
      <label className="text-xs text-[var(--color-text-muted)]">Who sees it
        <select className={input} value={v.audience} onChange={(e) => set({ audience: e.target.value })}>
          <option value="internal">Internal only</option><option value="architect">Shown to architects</option></select></label>
    </>
  );
}
