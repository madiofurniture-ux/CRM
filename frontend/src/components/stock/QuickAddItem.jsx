import { useEffect, useMemo, useState } from "react";
import { Camera, Images, Minus, Plus, X, Package } from "lucide-react";
import { toast } from "sonner";
import api from "@/lib/api";
import { shrinkPhoto } from "@/lib/image";
import { suggestions } from "@/lib/stockLooks";
import CategoryPicker from "@/components/stock/CategoryPicker";
import { MAX_NEW_PICTURES, uploadExtraPictures } from "@/components/stock/NewItemPictures";

// Quick add (docs/STOCK_QUICK_ADD.md): a short form for adding a stock item standing in front of it with a phone.
// Photo first, then name, division, category, MRP, quantity and place; the code is given on save (docs/STOCK_SKU.md).
// Division, category and place are remembered on this phone for the next item. Landing cost is never asked here:
// only the people who may see it add it, on the full form.
const PREF_KEY = "madio.quickAdd";

export function readQuickAddPrefs() {
  try {
    const p = JSON.parse(window.localStorage.getItem(PREF_KEY) || "{}");
    return { division: p.division || "", category: p.category || "", location: p.location || "" };
  } catch { return { division: "", category: "", location: "" }; }
}
function saveQuickAddPrefs(p) {
  try { window.localStorage.setItem(PREF_KEY, JSON.stringify(p)); } catch { /* private mode: nothing kept */ }
}

// Same name in other words: case, spaces and punctuation don't matter ("3-Seater Sofa" = "3 seater sofa").
export const nameKey = (s) => String(s || "").toLowerCase().replace(/[^a-z0-9]+/g, "");

// Items already in stock under the same name, so the same piece isn't added twice (Salesforce duplicate rule,
// Dynamics duplicate detection). Only a hint: two items may share a name.
export function sameNamed(rows, name, limit = 3) {
  const k = nameKey(name);
  if (k.length < 3) return [];
  return (rows || []).filter((r) => !r.virtual && nameKey(r.name) === k).slice(0, limit);
}

const blank = (prefs) => ({ name: "", model_no: "", mrp: "", qty: 1, pictures: [], colour: "", ...prefs });

export default function QuickAddItem({ divisions = [], divisionLabel = "Division", floors = [], rows = [],
                                       onClose, onSaved, onMoreFields }) {
  const [form, setForm] = useState(() => blank(readQuickAddPrefs()));
  const [nextSku, setNextSku] = useState("");
  const [saving, setSaving] = useState(false);
  const [reading, setReading] = useState(false);
  const [added, setAdded] = useState(0);
  const set = (patch) => setForm((f) => ({ ...f, ...patch }));

  useEffect(() => {
    let live = true;
    const q = form.division ? `?division=${encodeURIComponent(form.division)}` : "";
    api.get(`/inventory/next-sku${q}`, { skipCache: true })
      .then(({ data }) => { if (live) setNextSku(data?.sku || ""); })
      .catch(() => { if (live) setNextSku(""); });
    return () => { live = false; };
  }, [form.division, added]);

  const dupes = useMemo(() => sameNamed(rows, form.name), [rows, form.name]);
  const colourOptions = useMemo(() => suggestions(rows, "colour"), [rows]);

  // Several photos in a row (front, side, back, a close-up of the fabric), or several from the gallery. The first is
  // the main picture; the rest go to the item's gallery once it is saved.
  const pick = async (fileList) => {
    const files = Array.from(fileList || []).slice(0, Math.max(MAX_NEW_PICTURES - form.pictures.length, 0));
    if (!files.length) return;
    setReading(true);
    const got = [];
    for (const file of files) {
      try {
        // The same size the full form sends; the server cleans it up (upright, trimmed, ≤1000 px).
        got.push(await shrinkPhoto(file, 1800, 0.9));
      } catch {
        toast.error(`${file.name || "That photo"} can't be read here. Set the camera to "Most Compatible" (JPEG) or pick another photo.`);
      }
    }
    setReading(false);
    if (got.length) setForm((f) => ({ ...f, pictures: [...f.pictures, ...got].slice(0, MAX_NEW_PICTURES) }));
  };
  const removePicture = (i) => setForm((f) => ({ ...f, pictures: f.pictures.filter((_, j) => j !== i) }));

  const problem = () => {
    if (!form.name.trim()) return "Give the item a name";
    const mrp = form.mrp === "" ? 0 : Number(form.mrp);
    if (!(mrp >= 0)) return "MRP can't be negative";
    if (!(Number.isInteger(Number(form.qty)) && Number(form.qty) >= 0)) return "Quantity must be a whole number, 0 or more";
    return "";
  };

  const save = async (another) => {
    if (saving) return;
    const why = problem();
    if (why) { toast.error(why); return; }
    const payload = {
      name: form.name.trim(), model_no: form.model_no.trim(), division: form.division, category: form.category,
      location: form.location, mrp: form.mrp === "" ? 0 : Number(form.mrp), qty: Number(form.qty),
      image_url: form.pictures[0] || "", status: "In Stock",
      ...(form.colour.trim() ? { colour: form.colour.trim() } : {}),
    };
    setSaving(true);
    try {
      const { data } = await api.post("/inventory", payload);
      saveQuickAddPrefs({ division: form.division, category: form.category, location: form.location });
      toast.success(data?.sku ? `Added as ${data.sku}` : "Item added");
      const missed = await uploadExtraPictures(data?.id, form.pictures);
      if (missed) toast.error(`${missed} more picture${missed === 1 ? "" : "s"} didn't upload. Open the item to add ${missed === 1 ? "it" : "them"} again.`);
      onSaved?.(data);
      if (another) {
        setForm((f) => blank({ division: f.division, category: f.category, location: f.location }));
        setAdded((n) => n + 1);
      } else {
        onClose?.();
      }
    } catch (e) {
      toast.error(e?.response?.data?.detail?.toString?.() || "Save failed");
    } finally { setSaving(false); }
  };

  const label = "text-[11px] font-semibold uppercase tracking-wider text-[var(--ink-3)] block mb-1";
  const box = "w-full px-3 py-3 rounded-lg border border-[var(--border)] bg-white text-base outline-none focus:border-[var(--brand)]";

  return (
    <div className="fixed inset-0 bg-black/40 z-50 flex items-center justify-center p-4" onClick={onClose}>
      <div className="bg-white rounded-xl border w-full max-w-md max-h-[92vh] overflow-y-auto" onClick={(e) => e.stopPropagation()}
           role="dialog" aria-label="Quick add a stock item" data-testid="quick-add">
        <div className="flex items-center justify-between px-5 py-4 border-b">
          <div>
            <h3 className="font-heading font-semibold text-lg">Quick add</h3>
            <p className="text-xs text-[var(--ink-3)]" data-testid="qa-next-sku">
              {nextSku ? `Will be saved as ${nextSku}` : "The code is given on save"}
              {added > 0 ? ` · ${added} added` : ""}
            </p>
          </div>
          <button type="button" onClick={onClose} className="p-2 rounded-md hover:bg-[var(--surface-hover)]" aria-label="Close"><X size={18} /></button>
        </div>

        <div className="p-5 space-y-4">
          <div>
            <div className="flex items-center gap-3">
              {form.pictures[0]
                ? <img src={form.pictures[0]} alt="" className="w-24 h-24 object-cover rounded-lg border border-[var(--border)]" data-testid="qa-preview" />
                : <div className="w-24 h-24 rounded-lg border border-dashed border-[var(--border)] flex items-center justify-center text-[var(--ink-3)]"><Package size={22} /></div>}
              <div className="flex flex-col gap-2 flex-1">
                {form.pictures.length < MAX_NEW_PICTURES && (
                  <>
                    <label className="btn-primary cursor-pointer justify-center py-3">
                      <Camera size={16} /> {reading ? "Reading…" : form.pictures.length ? "Take another photo" : "Take photo"}
                      <input type="file" accept="image/*" capture="environment" className="hidden" data-testid="qa-camera"
                             onChange={(e) => { pick(e.target.files); e.target.value = ""; }} />
                    </label>
                    <label className="btn-ghost cursor-pointer justify-center py-2 text-sm">
                      <Images size={15} /> From gallery (several)
                      <input type="file" accept="image/*" multiple className="hidden" data-testid="qa-gallery"
                             onChange={(e) => { pick(e.target.files); e.target.value = ""; }} />
                    </label>
                  </>
                )}
              </div>
            </div>
            {form.pictures.length > 0 && (
              <div className="flex flex-wrap gap-2 mt-2" data-testid="qa-pictures">
                {form.pictures.map((src, i) => (
                  <div key={i} className="relative w-14 h-14 rounded-md overflow-hidden border border-[var(--border)]">
                    <img src={src} alt="" className="w-full h-full object-cover" />
                    <button type="button" onClick={() => removePicture(i)} aria-label={`Remove picture ${i + 1}`}
                            data-testid={`qa-remove-${i}`} className="absolute top-0 right-0 bg-white/90 rounded-bl p-0.5"><X size={12} /></button>
                  </div>
                ))}
                <span className="text-[11px] text-[var(--ink-3)] self-end">{form.pictures.length} of {MAX_NEW_PICTURES} · the first is the main one</span>
              </div>
            )}
          </div>

          <div>
            <label className={label} htmlFor="qa-name">Name</label>
            <input id="qa-name" value={form.name} onChange={(e) => set({ name: e.target.value })} className={box}
                   placeholder="e.g. 3-seater sofa, grey fabric" autoComplete="off" enterKeyHint="next" data-testid="qa-name" />
            {dupes.length > 0 && (
              <p className="text-xs text-amber-700 mt-1" data-testid="qa-dupes">
                Already in stock with this name: {dupes.map((d) => d.sku || d.name).join(", ")}. Check it isn't the same piece.
              </p>
            )}
          </div>

          <div className="grid grid-cols-2 gap-3">
            <div>
              <label className={label} htmlFor="qa-division">{divisionLabel || "Division"}</label>
              <select id="qa-division" value={form.division} onChange={(e) => set({ division: e.target.value })} className={box}
                      data-testid="qa-division">
                <option value="">Not set</option>
                {divisions.map((d) => <option key={d.id || d.slug} value={d.slug}>{d.name || d.slug}</option>)}
                {form.division && !divisions.some((d) => d.slug === form.division) && <option value={form.division}>{form.division}</option>}
              </select>
            </div>
            <div>
              <label className={label}>Category</label>
              <CategoryPicker division={form.division} value={form.category} onChange={(v) => set({ category: v })}
                              className={box} testId="qa-category" ariaLabel="Category" />
            </div>
          </div>

          <div className="grid grid-cols-2 gap-3">
            <div>
              <label className={label} htmlFor="qa-mrp">MRP before GST (₹)</label>
              <input id="qa-mrp" type="number" inputMode="decimal" min="0" value={form.mrp}
                     onChange={(e) => set({ mrp: e.target.value })} className={box} placeholder="0" data-testid="qa-mrp" />
            </div>
            <div>
              <span className={label}>Quantity</span>
              <div className="flex items-stretch gap-1">
                <button type="button" className="btn-ghost px-3" aria-label="One fewer" data-testid="qa-qty-down"
                        onClick={() => set({ qty: Math.max(0, (Number(form.qty) || 0) - 1) })}><Minus size={16} /></button>
                <input type="number" inputMode="numeric" min="0" step="1" value={form.qty} aria-label="Quantity"
                       onChange={(e) => set({ qty: e.target.value === "" ? "" : Number(e.target.value) })}
                       className={`${box} text-center px-1`} data-testid="qa-qty" />
                <button type="button" className="btn-ghost px-3" aria-label="One more" data-testid="qa-qty-up"
                        onClick={() => set({ qty: (Number(form.qty) || 0) + 1 })}><Plus size={16} /></button>
              </div>
            </div>
          </div>

          <div className="grid grid-cols-2 gap-3">
            <div>
              <label className={label} htmlFor="qa-location">Kept at</label>
              <select id="qa-location" value={form.location} onChange={(e) => set({ location: e.target.value })} className={box}
                      data-testid="qa-location">
                <option value="">Not set</option>
                {form.location && !floors.some((f) => f.name === form.location) && <option value={form.location}>{form.location}</option>}
                {floors.map((f) => <option key={f.id || f.name} value={f.name}>{f.name}</option>)}
              </select>
            </div>
            <div>
              <label className={label} htmlFor="qa-model">Model no (optional)</label>
              <input id="qa-model" value={form.model_no} onChange={(e) => set({ model_no: e.target.value })} className={box}
                     autoComplete="off" data-testid="qa-model" />
            </div>
          </div>

          <div>
            <label className={label} htmlFor="qa-colour">Colour (optional)</label>
            <input id="qa-colour" value={form.colour} onChange={(e) => set({ colour: e.target.value })} className={box}
                   list="qa-colour-list" maxLength={60} autoComplete="off" placeholder="e.g. Grey" data-testid="qa-colour" />
            <datalist id="qa-colour-list">{colourOptions.slice(0, 60).map((c) => <option key={c} value={c} />)}</datalist>
          </div>
        </div>

        <div className="px-5 pb-5 flex flex-wrap gap-2">
          <button type="button" className="btn-primary flex-1 justify-center py-3 disabled:opacity-60" disabled={saving || reading}
                  onClick={() => save(true)} data-testid="qa-save-another">
            {saving ? "Saving…" : "Save & add another"}
          </button>
          <button type="button" className="btn-ghost flex-1 justify-center py-3 disabled:opacity-60" disabled={saving || reading}
                  onClick={() => save(false)} data-testid="qa-save">Save</button>
          {onMoreFields && (
            <button type="button" className="w-full text-sm text-[var(--brand)] underline py-1" data-testid="qa-more"
                    onClick={() => onMoreFields(form)}>More fields (vendor, size, price breaks…)</button>
          )}
        </div>
      </div>
    </div>
  );
}
