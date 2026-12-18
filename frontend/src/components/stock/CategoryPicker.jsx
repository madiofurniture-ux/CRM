import { useEffect, useState } from "react";
import { toast } from "sonner";
import api from "@/lib/api";
import { reloadPicklists } from "@/hooks/usePicklists";

// Stock category on the item form and phone quick add (docs/STOCK_CATEGORIES.md "Adding a category"): the division's
// own list (GET /stock-categories), and, for anyone who may add or edit stock, "+ New category" to add one there and
// then, the way Dynamics 365 lets you create a category from the item's lookup. Kept per division on the server.
const NEW = "__new_category__";

export default function CategoryPicker({ division = "", value = "", onChange, className = "", testId = "category",
                                         ariaLabel = "Category" }) {
  const [values, setValues] = useState([]);
  const [canAdd, setCanAdd] = useState(false);
  const [adding, setAdding] = useState(false);
  const [name, setName] = useState("");
  const [saving, setSaving] = useState(false);

  useEffect(() => {
    let live = true;
    // The GET cache ignores params, so the division goes in the URL.
    api.get(`/stock-categories?division=${encodeURIComponent(division || "")}`, { skipCache: true })
      .then(({ data }) => { if (live) { setValues(data?.values || []); setCanAdd(!!data?.can_add); } })
      .catch(() => { if (live) { setValues([]); setCanAdd(false); } });
    return () => { live = false; };
  }, [division]);

  const opts = value && !values.some((v) => v.toLowerCase() === String(value).toLowerCase()) ? [...values, value] : values;

  const add = async () => {
    const typed = name.trim();
    if (!typed) return;
    setSaving(true);
    try {
      const { data } = await api.post("/stock-categories", { name: typed, division: division || "" });
      setValues(data?.values || [...values, data?.name || typed]);
      onChange?.(data?.name || typed);
      toast.success(data?.added === false ? `${data.name} is already on the list` : `Added ${data?.name || typed}`);
      setAdding(false);
      setName("");
      reloadPicklists();
    } catch (e) {
      toast.error(e?.response?.data?.detail || "Couldn't add the category");
    } finally {
      setSaving(false);
    }
  };

  if (adding) {
    return (
      <div className="flex items-stretch gap-1" data-testid={`${testId}-new`}>
        <input value={name} onChange={(e) => setName(e.target.value)} className={className} autoFocus maxLength={80}
               placeholder="New category, e.g. Recliners" aria-label="New category name" data-testid={`${testId}-new-name`}
               onKeyDown={(e) => { if (e.key === "Enter") { e.preventDefault(); add(); } if (e.key === "Escape") setAdding(false); }} />
        <button type="button" className="btn-primary px-3" onClick={add} disabled={saving || !name.trim()}
                data-testid={`${testId}-new-add`}>{saving ? "…" : "Add"}</button>
        <button type="button" className="btn-ghost px-2" onClick={() => { setAdding(false); setName(""); }}
                data-testid={`${testId}-new-cancel`}>Cancel</button>
      </div>
    );
  }

  return (
    <select value={value || ""} className={className} data-testid={testId} aria-label={ariaLabel}
            onChange={(e) => (e.target.value === NEW ? setAdding(true) : onChange?.(e.target.value))}>
      <option value="">—</option>
      {opts.map((v) => <option key={v} value={v}>{v}</option>)}
      {canAdd && <option value={NEW}>+ New category…</option>}
    </select>
  );
}
