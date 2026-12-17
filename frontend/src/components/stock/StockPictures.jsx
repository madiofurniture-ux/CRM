import { useCallback, useEffect, useState } from "react";
import { Camera, ChevronLeft, ChevronRight, ImagePlus, Loader2, Star, Trash2, X } from "lucide-react";
import { toast } from "sonner";
import api, { formatApiError } from "@/lib/api";
import { shrinkForUpload } from "@/lib/image";

/**
 * A stock item's pictures (up to 8; the first is the main one used on quotations, the picker and the price list).
 * New pictures are cleaned up on the server unless "Auto clean-up" is off: turned upright, white border trimmed,
 * brightness / contrast evened out, lightly sharpened, at most 1000 px. "Take photo" opens the phone's back camera;
 * every picture is made small on the phone first (shrinkForUpload) so it uploads fast on mobile data.
 * docs/STOCK_PICTURES.md
 */
export default function StockPictures({ itemId, canEdit, onChange }) {
  const [data, setData] = useState(null);
  const [busy, setBusy] = useState("");
  const [clean, setClean] = useState(true);
  const [zoom, setZoom] = useState(null);

  const load = useCallback(() => {
    api.get(`/inventory/${itemId}/pictures`, { skipCache: true }).then(({ data: d }) => setData(d)).catch(() => setData({ images: [], max: 8 }));
  }, [itemId]);
  useEffect(() => { load(); }, [load]);

  const done = (d, msg) => {
    setData((old) => ({ ...old, ...d }));
    onChange?.(d);
    if (msg) toast.success(msg);
  };

  const add = async (files) => {
    if (!files?.length) return;
    setBusy("add");
    try {
      const fd = new FormData();
      // A photo that can't be read here (an iPhone HEIC the browser can't open) is left out with its own message;
      // the rest still go.
      const small = await Promise.all(Array.from(files).map((f) => shrinkForUpload(f).catch((err) => {
        toast.error(err?.message || `Couldn't read ${f.name}`);
        return null;
      })));
      const ready = small.filter(Boolean);
      if (!ready.length) return;
      ready.forEach((f) => fd.append("files", f));
      fd.append("clean", clean ? "true" : "false");
      const { data: d } = await api.post(`/inventory/${itemId}/pictures`, fd, { timeout: 120000 });
      done(d, `${d.added} picture${d.added === 1 ? "" : "s"} added` + (d.skipped ? ` (${d.skipped} over the limit of 8)` : "")
        + (d.duplicates ? ` (${d.duplicates} already on this item)` : ""));
      if (d.small) toast.warning(`${d.small} picture${d.small === 1 ? " is" : "s are"} small (under 400 px) and may look soft on a print-out`);
    } catch (e) {
      toast.error(formatApiError(e.response?.data?.detail) || "Couldn't add the pictures");
    } finally { setBusy(""); }
  };

  const reorder = async (order, msg) => {
    setBusy("order");
    try { const { data: d } = await api.put(`/inventory/${itemId}/pictures`, { order }); done(d, msg); }
    catch (e) { toast.error(formatApiError(e.response?.data?.detail) || "Couldn't change the order"); load(); }
    finally { setBusy(""); }
  };
  const move = (i, to) => {
    const order = (data?.images || []).map((_, n) => n);
    [order[i], order[to]] = [order[to], order[i]];
    reorder(order);
  };
  const makeMain = (i) => {
    const order = (data?.images || []).map((_, n) => n).filter((n) => n !== i);
    reorder([i, ...order], "Main picture changed");
  };
  const remove = async (i) => {
    if (!window.confirm("Delete this picture?")) return;
    setBusy("delete");
    try { const { data: d } = await api.delete(`/inventory/${itemId}/pictures/${i}`); done(d, "Picture deleted"); }
    catch (e) { toast.error(formatApiError(e.response?.data?.detail) || "Couldn't delete the picture"); load(); }
    finally { setBusy(""); }
  };

  const images = data?.images || [];
  const full = images.length >= (data?.max || 8);
  return (
    <div data-testid="stock-pictures">
      <div className="flex items-center justify-between gap-2 mb-2">
        <label className="text-[11px] font-semibold uppercase tracking-wider text-[var(--ink-3)]">
          Pictures {data ? `(${images.length} of ${data.max || 8})` : ""}
        </label>
        {canEdit && (
          <label className="text-xs text-[var(--ink-2)] flex items-center gap-1.5" title="Turn upright, trim the white border, even out brightness, sharpen">
            <input type="checkbox" checked={clean} onChange={(e) => setClean(e.target.checked)} className="accent-[var(--brand)]" data-testid="pictures-clean" />
            Auto clean-up
          </label>
        )}
      </div>
      {data === null ? <div className="h-20 rounded-lg bg-[var(--surface-2)] animate-pulse" /> : (
        <div className="grid grid-cols-3 sm:grid-cols-4 gap-2">
          {images.map((src, i) => (
            <figure key={`${i}-${src.length}`} className={`relative rounded-lg border overflow-hidden bg-white ${i === 0 ? "border-[var(--brand)] ring-1 ring-[var(--brand)]" : "border-[var(--border)]"}`}
                    data-testid={`picture-${i}`}>
              <button type="button" onClick={() => setZoom(src)} className="block w-full aspect-[4/3]" aria-label={`Open picture ${i + 1}`}>
                <img src={src} alt="" className="w-full h-full object-contain" loading="lazy" />
              </button>
              {i === 0 && <span className="absolute top-1 left-1 text-[9px] font-bold uppercase tracking-wider bg-[var(--brand)] text-white px-1.5 py-0.5 rounded">Main</span>}
              {(data.sizes?.[i]?.[0] || 0) > 0 && Math.max(...data.sizes[i]) < 400 && (
                <span className="absolute top-1 right-1 text-[9px] font-bold uppercase bg-amber-100 text-amber-800 px-1 rounded" title="Under 400 px: may look soft when printed">Small</span>
              )}
              {canEdit && (
                <figcaption className="flex items-center justify-between bg-[var(--surface-2)] px-1">
                  <button type="button" disabled={!!busy || i === 0} onClick={() => move(i, i - 1)} aria-label="Move left" className="p-1 disabled:opacity-30"><ChevronLeft size={14} /></button>
                  {i !== 0 && <button type="button" disabled={!!busy} onClick={() => makeMain(i)} aria-label="Make main picture" title="Make main" className="p-1"><Star size={13} /></button>}
                  <button type="button" disabled={!!busy} onClick={() => remove(i)} aria-label="Delete picture" className="p-1 text-red-600"><Trash2 size={13} /></button>
                  <button type="button" disabled={!!busy || i === images.length - 1} onClick={() => move(i, i + 1)} aria-label="Move right" className="p-1 disabled:opacity-30"><ChevronRight size={14} /></button>
                </figcaption>
              )}
            </figure>
          ))}
          {canEdit && !full && (
            <label className={`aspect-[4/3] rounded-lg border-2 border-dashed border-[var(--brand)] flex flex-col items-center justify-center gap-1 text-xs text-[var(--brand)] font-medium cursor-pointer hover:bg-[var(--surface-2)] ${busy ? "opacity-60 pointer-events-none" : ""}`}>
              {busy === "add" ? <Loader2 size={18} className="animate-spin" /> : <Camera size={18} />}
              {busy === "add" ? "Uploading…" : "Take photo"}
              <input type="file" accept="image/*" capture="environment" className="hidden" data-testid="pictures-camera"
                     onChange={(e) => { add(e.target.files); e.target.value = ""; }} />
            </label>
          )}
          {canEdit && !full && (
            <label className={`aspect-[4/3] rounded-lg border-2 border-dashed border-[var(--border)] flex flex-col items-center justify-center gap-1 text-xs text-[var(--ink-3)] cursor-pointer hover:border-[var(--brand)] ${busy ? "opacity-60 pointer-events-none" : ""}`}>
              {busy === "add" ? <Loader2 size={18} className="animate-spin" /> : <ImagePlus size={18} />}
              {busy === "add" ? "Cleaning up…" : "Add pictures"}
              <input type="file" accept="image/jpeg,image/png,image/webp" multiple className="hidden" data-testid="pictures-add"
                     onChange={(e) => { add(e.target.files); e.target.value = ""; }} />
            </label>
          )}
        </div>
      )}
      {zoom && (
        <div className="fixed inset-0 z-[70] bg-black/80 flex items-center justify-center p-4" onClick={() => setZoom(null)}>
          <img src={zoom} alt="" className="max-w-full max-h-full object-contain bg-white" />
          <button type="button" className="absolute top-4 right-4 text-white" aria-label="Close"><X size={24} /></button>
        </div>
      )}
    </div>
  );
}
