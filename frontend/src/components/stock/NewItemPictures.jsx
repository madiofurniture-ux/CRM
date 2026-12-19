import { useState } from "react";
import { Camera, Images, Loader2, Star, X } from "lucide-react";
import { toast } from "sonner";
import api from "@/lib/api";
import { dataUrlToFile, shrinkPhoto } from "@/lib/image";

export const MAX_NEW_PICTURES = 8;

/**
 * Pictures for a stock item that isn't saved yet (Stock form and phone quick add): take several photos in a row or
 * pick several from the gallery, before saving. Each is made small on the phone first (shrinkPhoto), so it reads on
 * low-memory phones and uploads fast. The first one is the main picture. docs/STOCK_PICTURES.md "Adding a new item".
 */
export default function NewItemPictures({ value = [], onChange, testId = "nip", compact = false }) {
  const [reading, setReading] = useState(0);
  const room = MAX_NEW_PICTURES - value.length;

  const add = async (fileList) => {
    const files = Array.from(fileList || []).slice(0, Math.max(room, 0));
    if (!files.length) {
      if (fileList?.length) toast.error(`An item holds ${MAX_NEW_PICTURES} pictures.`);
      return;
    }
    setReading(files.length);
    const got = [];
    for (const f of files) {
      try { got.push(await shrinkPhoto(f)); }
      catch {
        toast.error(`${f.name || "That photo"} can't be read here. Set the camera to "Most Compatible" (JPEG) or pick another photo.`);
      }
    }
    setReading(0);
    if (got.length) onChange([...value, ...got].slice(0, MAX_NEW_PICTURES));
  };

  const remove = (i) => onChange(value.filter((_, j) => j !== i));
  const makeMain = (i) => onChange([value[i], ...value.filter((_, j) => j !== i)]);
  const size = compact ? "w-20 h-20" : "w-16 h-14";

  return (
    <div data-testid={testId}>
      <div className="flex flex-wrap items-center gap-2">
        {value.map((src, i) => (
          <div key={i} className={`relative ${size} rounded-lg overflow-hidden border border-[var(--border)]`} data-testid={`${testId}-pic-${i}`}>
            <img src={src} alt="" className="w-full h-full object-cover" />
            {i === 0
              ? <span className="absolute bottom-0 inset-x-0 text-[9px] text-center bg-black/60 text-white">Main</span>
              : <button type="button" onClick={() => makeMain(i)} aria-label="Make main picture"
                        className="absolute bottom-0.5 left-0.5 bg-white/90 rounded p-0.5"><Star size={11} /></button>}
            <button type="button" onClick={() => remove(i)} aria-label="Remove picture" data-testid={`${testId}-remove-${i}`}
                    className="absolute top-0.5 right-0.5 bg-white/90 rounded p-0.5"><X size={11} /></button>
          </div>
        ))}
        {reading > 0 && (
          <div className={`${size} rounded-lg border border-dashed border-[var(--border)] flex items-center justify-center text-[var(--ink-3)]`}>
            <Loader2 size={16} className="animate-spin" />
          </div>
        )}
        {room > 0 && (
          <>
            <label className="btn-ghost cursor-pointer text-sm">
              <Camera size={15} /> {value.length ? "Another photo" : "Take photo"}
              <input type="file" accept="image/*" capture="environment" className="hidden" data-testid={`${testId}-camera`}
                     onChange={(e) => { add(e.target.files); e.target.value = ""; }} />
            </label>
            <label className="btn-ghost cursor-pointer text-sm">
              <Images size={15} /> Gallery
              <input type="file" accept="image/*" multiple className="hidden" data-testid={`${testId}-gallery`}
                     onChange={(e) => { add(e.target.files); e.target.value = ""; }} />
            </label>
          </>
        )}
      </div>
      {value.length > 0 && (
        <p className="text-[11px] text-[var(--ink-3)] mt-1">{value.length} of {MAX_NEW_PICTURES} · the first is the main picture</p>
      )}
    </div>
  );
}

/**
 * After a new item is saved with its main picture (image_url), add the others to its gallery. Returns how many could
 * not be added (the item is saved either way; they can be added again from the item).
 */
export async function uploadExtraPictures(itemId, urls) {
  const rest = (urls || []).slice(1);
  if (!itemId || !rest.length) return 0;
  const fd = new FormData();
  rest.forEach((u, i) => fd.append("files", dataUrlToFile(u, `photo-${i + 2}.jpg`)));
  fd.append("clean", "true");
  try {
    await api.post(`/inventory/${itemId}/pictures`, fd, { timeout: 120000 });
    return 0;
  } catch {
    return rest.length;
  }
}
