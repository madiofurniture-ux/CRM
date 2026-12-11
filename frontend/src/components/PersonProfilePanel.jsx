import { useCallback, useEffect, useRef, useState } from "react";
import { Link } from "react-router-dom";
import { Cake, Heart, Star, Plus, Trash2, Camera, Link2, X } from "lucide-react";
import { toast } from "sonner";
import { peopleSearchUrl } from "@/lib/peopleSearch";
import api, { formatApiError } from "@/lib/api";
import { fmtDate, todayIST } from "@/lib/format";
import { daysUntil } from "@/lib/specialDates";
import { matchesSearch } from "@/lib/phone";

/** Shrink a picked image to at most `max` px on its longer side, as a JPEG data URL (kept well under 200 KB). */
export function shrinkImage(file, max = 320) {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onerror = () => reject(new Error("Couldn't read the image"));
    reader.onload = () => {
      const img = new Image();
      img.onerror = () => reject(new Error("That file isn't an image"));
      img.onload = () => {
        const scale = Math.min(1, max / Math.max(img.width, img.height));
        const canvas = document.createElement("canvas");
        canvas.width = Math.round(img.width * scale);
        canvas.height = Math.round(img.height * scale);
        canvas.getContext("2d").drawImage(img, 0, 0, canvas.width, canvas.height);
        resolve(canvas.toDataURL("image/jpeg", 0.85));
      };
      img.src = reader.result;
    };
    reader.readAsDataURL(file);
  });
}

const personLink = (p) => (p.kind === "customer" ? `/customers/${p.public_id || p.id}` : "/architects");
const box = "min-w-0 px-2.5 py-1.5 rounded-lg border border-[var(--border)] bg-white text-sm";
const field = `w-full ${box}`;

/**
 * Photo, birthday / anniversary / special dates and linked people (family, partner firms) of one customer or
 * architect (GET /people/{kind}/{id}/profile). `canEdit` follows the record's module edit right; the server
 * checks it again.
 */
export default function PersonProfilePanel({ kind, id, name = "", canEdit = false, testid = "person-profile" }) {
  const [prof, setProf] = useState(null);
  const [dates, setDates] = useState({ birth_date: "", anniversary: "", special_dates: [] });
  const [photo, setPhoto] = useState("");
  const [saving, setSaving] = useState(false);
  const [adding, setAdding] = useState(false);
  const fileRef = useRef(null);

  const load = useCallback(() => {
    api.get(`/people/${kind}/${id}/profile`, { skipCache: true }).then(({ data }) => {
      setProf(data);
      setDates({ birth_date: data.birth_date || "", anniversary: data.anniversary || "", special_dates: data.special_dates || [] });
      if (data.has_photo) {
        api.get(`/people/${kind}/${id}/photo`, { skipCache: true }).then((r) => setPhoto(r.data.data_url)).catch(() => setPhoto(""));
      } else setPhoto("");
    }).catch(() => setProf(false));
  }, [kind, id]);
  useEffect(() => { if (id) load(); }, [id, load]);

  if (prof === false) return null;               // no access, or the record is gone
  if (!prof) return <div className="text-xs text-[var(--ink-3)]" data-testid={testid}>Loading…</div>;

  const saveDates = async () => {
    setSaving(true);
    try { await api.put(`/people/${kind}/${id}/dates`, dates); toast.success("Dates saved"); load(); }
    catch (e) { toast.error(formatApiError(e?.response?.data?.detail) || "Couldn't save the dates"); }
    finally { setSaving(false); }
  };
  const pickPhoto = async (e) => {
    const file = e.target.files?.[0];
    e.target.value = "";
    if (!file) return;
    try {
      const data_url = await shrinkImage(file);
      await api.put(`/people/${kind}/${id}/photo`, { data_url });
      setPhoto(data_url);
      toast.success("Photo saved");
    } catch (err) { toast.error(formatApiError(err?.response?.data?.detail) || err.message || "Couldn't save the photo"); }
  };
  const removePhoto = async () => {
    if (!window.confirm("Remove the photo?")) return;
    await api.delete(`/people/${kind}/${id}/photo`).then(() => setPhoto("")).catch(() => toast.error("Couldn't remove the photo"));
  };
  const unlink = async (link) => {
    if (!window.confirm(`Unlink ${link.name}?`)) return;
    await api.delete(`/people/links/${link.id}`).then(load).catch(() => toast.error("Couldn't unlink"));
  };
  const setSpecial = (i, k, v) => setDates((d) => ({ ...d, special_dates: d.special_dates.map((s, j) => (j === i ? { ...s, [k]: v } : s)) }));
  const today = todayIST();
  const soon = (iso) => {
    const n = daysUntil(iso, today);
    return n == null ? "" : n === 0 ? "today" : n === 1 ? "tomorrow" : n <= 45 ? `in ${n} days` : "";
  };

  return (
    <div className="space-y-4" data-testid={testid}>
      <div className="flex items-center gap-3">
        <div className="w-16 h-16 rounded-full overflow-hidden bg-[var(--surface-2)] flex items-center justify-center text-lg font-semibold text-[var(--ink-3)] shrink-0">
          {photo ? <img src={photo} alt={name || "Photo"} className="w-full h-full object-cover" data-testid={`${testid}-photo`} />
            : (name || "?").slice(0, 2).toUpperCase()}
        </div>
        {canEdit && (
          <div className="flex flex-wrap gap-2">
            <input ref={fileRef} type="file" accept="image/*" capture="user" onChange={pickPhoto} className="hidden" data-testid={`${testid}-photo-input`} />
            <button type="button" className="btn-ghost text-xs" onClick={() => fileRef.current?.click()}><Camera size={13} />{photo ? "Change photo" : "Add photo"}</button>
            {photo && <button type="button" className="btn-ghost text-xs text-[var(--danger)]" onClick={removePhoto}>Remove</button>}
          </div>
        )}
      </div>

      <div>
        <h3 className="text-xs font-semibold uppercase tracking-wider text-[var(--ink-3)] mb-2">Special dates</h3>
        <div className="grid grid-cols-1 sm:grid-cols-2 gap-2">
          {[["birth_date", "Birthday", Cake], ["anniversary", "Anniversary", Heart]].map(([k, label, Icon]) => (
            <label key={k} className="block">
              <span className="flex items-center gap-1 text-[11px] text-[var(--ink-3)] mb-0.5">
                <Icon size={11} />{label}{dates[k] && soon(dates[k]) && <span className="ml-1 text-[var(--brand)] font-semibold">{soon(dates[k])}</span>}
              </span>
              {canEdit ? <input type="date" value={dates[k]} onChange={(e) => setDates({ ...dates, [k]: e.target.value })} className={field} data-testid={`${testid}-${k}`} />
                : <span className="text-sm">{dates[k] ? fmtDate(dates[k]) : "—"}</span>}
            </label>
          ))}
        </div>
        {dates.special_dates.map((s, i) => (
          <div key={i} className="flex items-center gap-2 mt-2" data-testid={`${testid}-special-${i}`}>
            <Star size={12} className="text-[var(--ink-3)] shrink-0" />
            {canEdit ? (
              <>
                <input value={s.label} onChange={(e) => setSpecial(i, "label", e.target.value)} placeholder="e.g. House warming" className={`${box} flex-1`} aria-label="Special date label" />
                <input type="date" value={s.date} onChange={(e) => setSpecial(i, "date", e.target.value)} className={`${box} w-36 sm:w-44 shrink-0`} aria-label="Special date" />
                <button type="button" onClick={() => setDates((d) => ({ ...d, special_dates: d.special_dates.filter((_, j) => j !== i) }))}
                        className="p-1.5 rounded-md text-[var(--danger)] hover:bg-[var(--danger-soft)]" aria-label="Remove special date"><Trash2 size={13} /></button>
              </>
            ) : <span className="text-sm">{s.label} · {fmtDate(s.date)}{soon(s.date) ? ` (${soon(s.date)})` : ""}</span>}
          </div>
        ))}
        {canEdit && (
          <div className="flex flex-wrap gap-2 mt-2">
            <button type="button" className="btn-ghost text-xs" onClick={() => setDates((d) => ({ ...d, special_dates: [...d.special_dates, { label: "", date: "" }] }))}
                    data-testid={`${testid}-add-special`}><Plus size={13} />Add a date</button>
            <button type="button" className="btn-primary text-xs disabled:opacity-60" onClick={saveDates} disabled={saving} data-testid={`${testid}-save-dates`}>
              {saving ? "Saving…" : "Save dates"}
            </button>
          </div>
        )}
      </div>

      <div>
        <div className="flex items-center justify-between mb-2">
          <h3 className="text-xs font-semibold uppercase tracking-wider text-[var(--ink-3)]">Linked people</h3>
          {canEdit && !adding && <button type="button" className="btn-ghost text-xs" onClick={() => setAdding(true)} data-testid={`${testid}-add-link`}><Link2 size={13} />Link someone</button>}
        </div>
        {prof.links.length === 0 && !adding && <div className="text-xs text-[var(--ink-3)]">No family members or partners linked yet.</div>}
        <ul className="space-y-1">
          {prof.links.map((l) => (
            <li key={l.id} className="flex items-center gap-2 text-sm" data-testid={`${testid}-link-${l.id}`}>
              <span className="text-[10px] px-1.5 py-0.5 rounded bg-[var(--surface-2)] text-[var(--ink-2)]">{l.relation}</span>
              <Link to={personLink(l)} className="text-[var(--brand)] hover:underline truncate">{l.name}</Link>
              <span className="text-xs text-[var(--ink-3)] truncate">{l.kind === "architect" ? (l.firm || "Architect") : l.phone}</span>
              {canEdit && <button type="button" onClick={() => unlink(l)} className="ml-auto p-1 rounded text-[var(--danger)] hover:bg-[var(--danger-soft)]" aria-label={`Unlink ${l.name}`}><X size={12} /></button>}
            </li>
          ))}
        </ul>
        {adding && <LinkForm kind={kind} id={id} relations={prof.relations} onDone={() => { setAdding(false); load(); }} testid={`${testid}-link-form`} />}
      </div>
    </div>
  );
}

function LinkForm({ kind, id, relations, onDone, testid }) {
  const [otherKind, setOtherKind] = useState("customer");
  const [q, setQ] = useState("");
  const [rows, setRows] = useState([]);
  const [chosen, setChosen] = useState(null);
  const [relation, setRelation] = useState(relations[0] || "Family");

  useEffect(() => {
    const term = q.trim();
    if (term.length < 2 || chosen) { setRows([]); return undefined; }
    let live = true;                             // a newer search (or closing) drops this answer
    const t = setTimeout(() => {
      const req = otherKind === "customer"
        ? api.get(peopleSearchUrl(term), { background: true }).then((r) => r.data || [])
        : api.get("/architects", { background: true }).then((r) => (r.data || []).filter((a) => matchesSearch(term, [a.name, a.firm, a.phone], [a.phone])));
      req.then((list) => { if (live) setRows(list.filter((x) => !(otherKind === kind && x.id === id)).slice(0, 8)); })
        .catch(() => { if (live) setRows([]); });
    }, 250);
    return () => { live = false; clearTimeout(t); };
  }, [q, otherKind, chosen, kind, id]);

  const save = async () => {
    try {
      await api.post(`/people/${kind}/${id}/links`, { other_kind: otherKind, other_id: chosen.id, relation });
      toast.success("Linked");
      onDone();
    } catch (e) { toast.error(formatApiError(e?.response?.data?.detail) || "Couldn't link"); }
  };

  return (
    <div className="mt-2 p-3 rounded-lg border border-[var(--border)] bg-[var(--surface-2)] space-y-2" data-testid={testid}>
      <div className="grid grid-cols-2 gap-2">
        <select value={otherKind} onChange={(e) => { setOtherKind(e.target.value); setChosen(null); setQ(""); }} className={field} aria-label="Link to a">
          <option value="customer">Customer</option>
          <option value="architect">Architect / designer</option>
        </select>
        <select value={relation} onChange={(e) => setRelation(e.target.value)} className={field} aria-label="Relation">
          {relations.map((r) => <option key={r}>{r}</option>)}
        </select>
      </div>
      {chosen ? (
        <div className="flex items-center gap-2 text-sm">
          <span className="font-medium">{chosen.name}</span>
          <button type="button" className="text-xs text-[var(--brand)]" onClick={() => { setChosen(null); setQ(""); }}>change</button>
        </div>
      ) : (
        <div className="relative">
          <input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Search name or phone…" className={field} aria-label="Search person to link" data-testid={`${testid}-search`} />
          {rows.length > 0 && (
            <ul className="absolute z-20 mt-1 w-full max-h-48 overflow-auto rounded-lg border border-[var(--border)] bg-white shadow">
              {rows.map((x) => (
                <li key={x.id}>
                  <button type="button" onClick={() => setChosen(x)} className="w-full text-left px-3 py-1.5 text-sm hover:bg-[var(--surface-2)]">
                    {x.name} <span className="text-xs text-[var(--ink-3)]">{x.phone || x.firm || ""}</span>
                  </button>
                </li>
              ))}
            </ul>
          )}
        </div>
      )}
      <div className="flex justify-end gap-2">
        <button type="button" className="btn-ghost text-xs" onClick={onDone}>Cancel</button>
        <button type="button" className="btn-primary text-xs disabled:opacity-60" disabled={!chosen} onClick={save} data-testid={`${testid}-save`}>Link</button>
      </div>
    </div>
  );
}
