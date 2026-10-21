import { useState } from "react";
import { CheckCircle2, ImagePlus, Loader2, X, XCircle } from "lucide-react";
import { toast } from "sonner";
import api, { formatApiError } from "@/lib/api";

/**
 * Stock → Upload pictures: many photos at once, each matched to a stock item by its file name (the SKU, else the
 * model number; "SOFA-12.jpg", "SOFA-12_2.jpg", "SOFA-12 (3).jpg" all go to SOFA-12). Step 1 shows the matches,
 * step 2 uploads them one item at a time with their clean-up. docs/STOCK_PICTURES.md
 */
export default function BulkPicturesDialog({ onClose, onDone }) {
  const [rows, setRows] = useState(null);        // [{file: File, match: {...}|null, state, note}]
  const [clean, setClean] = useState(true);
  const [main, setMain] = useState(false);
  const [busy, setBusy] = useState(false);

  const pick = async (fileList) => {
    const files = Array.from(fileList || []).filter((f) => /^image\//.test(f.type)).slice(0, 500);
    if (!files.length) return;
    setBusy(true);
    try {
      const { data } = await api.post("/inventory-pictures/match", { names: files.map((f) => f.name) });
      setRows(files.map((f, i) => ({ file: f, match: data[i]?.item || null, by: data[i]?.by || "", state: "ready", note: "" })));
    } catch (e) {
      toast.error(formatApiError(e.response?.data?.detail) || "Couldn't match the files");
    } finally { setBusy(false); }
  };

  const upload = async () => {
    const groups = {};
    rows.forEach((r, i) => { if (r.match) (groups[r.match.id] ||= []).push(i); });
    setBusy(true);
    let ok = 0;
    let same = 0;
    for (const [itemId, idxs] of Object.entries(groups)) {
      setRows((rs) => rs.map((r, i) => (idxs.includes(i) ? { ...r, state: "uploading" } : r)));
      try {
        const fd = new FormData();
        idxs.forEach((i) => fd.append("files", rows[i].file));
        fd.append("clean", clean ? "true" : "false");
        fd.append("main", main ? "true" : "false");
        const { data } = await api.post(`/inventory/${itemId}/pictures`, fd, { timeout: 180000 });
        ok += data.added;
        same += data.duplicates || 0;
        const note = data.skipped ? `${data.skipped} over the limit of 8`
          : data.duplicates ? "already on this item" : data.small ? "small picture" : "";
        setRows((rs) => rs.map((r, i) => (idxs.includes(i) ? { ...r, state: "done", note } : r)));
      } catch (e) {
        const note = formatApiError(e.response?.data?.detail) || "failed";
        setRows((rs) => rs.map((r, i) => (idxs.includes(i) ? { ...r, state: "failed", note } : r)));
      }
    }
    setBusy(false);
    toast.success(`${ok} picture${ok === 1 ? "" : "s"} added` + (same ? ` (${same} already there)` : ""));
    onDone?.();
  };

  const matched = (rows || []).filter((r) => r.match).length;
  const finished = rows && rows.every((r) => !r.match || r.state === "done" || r.state === "failed");
  const started = rows && rows.some((r) => r.state !== "ready");
  return (
    <div className="fixed inset-0 z-[60] bg-black/40 flex items-center justify-center p-4" onClick={busy ? undefined : onClose}>
      <div role="dialog" aria-modal="true" aria-labelledby="bulk-pics-title" onClick={(e) => e.stopPropagation()}
           className="w-full max-w-2xl max-h-[88vh] flex flex-col bg-[var(--surface)] rounded-xl border border-[var(--border)]" data-testid="bulk-pictures">
        <div className="flex items-center justify-between px-5 pt-5">
          <h2 id="bulk-pics-title" className="font-heading text-lg font-semibold">Upload pictures</h2>
          <button type="button" onClick={onClose} disabled={busy} aria-label="Close" className="p-1.5 rounded-md hover:bg-[var(--surface-hover)]"><X size={16} /></button>
        </div>
        <p className="px-5 text-xs text-[var(--ink-3)] mt-1">
          Name each photo after the item's SKU (or model number): <b>SOFA-12.jpg</b>. More photos of the same item:
          <b> SOFA-12_2.jpg</b>, <b>SOFA-12 (3).jpg</b>. Each item keeps up to 8 pictures.
        </p>
        {!rows ? (
          <label className={`mx-5 my-5 h-40 rounded-xl border-2 border-dashed border-[var(--border)] flex flex-col items-center justify-center gap-2 text-sm text-[var(--ink-2)] cursor-pointer hover:border-[var(--brand)] ${busy ? "opacity-60" : ""}`}>
            {busy ? <Loader2 size={22} className="animate-spin" /> : <ImagePlus size={22} />}
            {busy ? "Matching…" : "Choose photos (JPG, PNG, WebP)"}
            <input type="file" multiple accept="image/jpeg,image/png,image/webp" className="hidden" data-testid="bulk-pictures-input"
                   onChange={(e) => { pick(e.target.files); e.target.value = ""; }} />
          </label>
        ) : (
          <>
            <div className="px-5 mt-3 text-sm">
              <b>{matched}</b> of {rows.length} photos match a stock item{matched < rows.length ? "; the rest are skipped" : ""}.
            </div>
            <ul className="mt-2 mx-5 overflow-y-auto border border-[var(--border)] rounded-lg divide-y divide-[var(--border)] text-sm" data-testid="bulk-pictures-rows">
              {rows.map((r, i) => (
                <li key={i} className="px-3 py-2 flex items-center gap-3">
                  <span className="w-5 shrink-0">
                    {r.state === "uploading" ? <Loader2 size={15} className="animate-spin" />
                      : r.state === "done" ? <CheckCircle2 size={15} className="text-[var(--moss)]" />
                        : r.state === "failed" || !r.match ? <XCircle size={15} className="text-[var(--ink-3)]" /> : null}
                  </span>
                  <span className="truncate flex-1 font-mono text-xs">{r.file.name}</span>
                  <span className={`truncate flex-1 text-xs ${r.match ? "text-[var(--ink)]" : "text-[var(--ink-3)]"}`}>
                    {r.match ? `${r.match.sku} · ${r.match.name}` : "No item with this SKU or model number"}
                    {r.note && <span className="block text-[var(--warn)]">{r.note}</span>}
                  </span>
                </li>
              ))}
            </ul>
            <div className="px-5 pt-3 flex flex-wrap gap-x-5 gap-y-2 text-sm">
              <label className="flex items-center gap-1.5"><input type="checkbox" checked={clean} disabled={started} onChange={(e) => setClean(e.target.checked)} className="accent-[var(--brand)]" /> Auto clean-up</label>
              <label className="flex items-center gap-1.5"><input type="checkbox" checked={main} disabled={started} onChange={(e) => setMain(e.target.checked)} className="accent-[var(--brand)]" /> Make the new photo the main picture</label>
            </div>
          </>
        )}
        <div className="px-5 py-4 mt-3 border-t border-[var(--border)] flex justify-end gap-2">
          {rows && !started && <button type="button" className="btn-ghost text-sm" onClick={() => setRows(null)}>Choose other photos</button>}
          {rows && !finished && (
            <button type="button" className="btn-primary text-sm disabled:opacity-50" disabled={busy || !matched} onClick={upload} data-testid="bulk-pictures-upload">
              {busy ? "Uploading…" : `Upload ${matched} photo${matched === 1 ? "" : "s"}`}
            </button>
          )}
          {finished && started && <button type="button" className="btn-primary text-sm" onClick={onClose}>Done</button>}
        </div>
      </div>
    </div>
  );
}
