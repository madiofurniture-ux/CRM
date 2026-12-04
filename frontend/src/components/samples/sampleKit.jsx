import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { toast } from "sonner";
import { SwatchBook, Undo2, Send, Plus } from "lucide-react";
import Dialog from "@/components/ui/Dialog";
import ReferencePicker from "@/components/ReferencePicker";
import DueDate from "@/components/DueDate";
import StageBadge from "@/components/StageBadge";
import { RelatedCard } from "@/components/record/RecordPage";
import { useAuth } from "@/context/AuthContext";
import api from "@/lib/api";
import { fmtDate, todayIST } from "@/lib/format";

/**
 * Sample Library pieces shared by the list, the sample's record page and the related lists on lead / customer /
 * architect / project pages (docs/PRODUCT_SETS_AND_SAMPLES.md "Samples"). One object, three record types: fabric
 * swatch, leather swatch, MAP finish sample; each type shows its own fields (TYPE_FIELDS = samples.TYPE_FIELDS).
 */
export const TYPES = { fabric: "Fabric swatch", leather: "Leather swatch", finish: "MAP finish sample", other: "Other sample" };
export const TYPE_FIELDS = {
  fabric: ["collection", "colour_name", "colour_code", "material", "grade", "rub_count", "size"],
  leather: ["collection", "colour_name", "colour_code", "finish", "material", "thickness", "size"],
  finish: ["finish", "colour_name", "colour_code", "size", "width_mm", "height_mm", "substrate", "approval"],
  other: ["collection", "colour_name", "colour_code", "finish", "material", "size"],
};
// Field labels by type (a leather's "finish" is aniline / nappa; a MAP sample's is the texture).
export const FIELD_LABEL = {
  collection: "Collection / range", colour_name: "Colour", colour_code: "Shade / colour code", material: "Composition",
  grade: "Price grade", rub_count: "Rub count (Martindale)", size: "Size", finish: "Finish", thickness: "Thickness",
  width_mm: "Width (mm)", height_mm: "Height (mm)", substrate: "Made on (substrate)", approval: "Customer approval",
};
const TYPE_LABEL = { leather: { finish: "Leather type / finish", material: "Hide" }, finish: { finish: "Finish / texture" } };
export const fieldLabel = (type, f) => TYPE_LABEL[type]?.[f] || FIELD_LABEL[f] || f;
export const errText = (e, fallback) => {
  const d = e?.response?.data?.detail;
  return typeof d === "string" ? d : d?.message || fallback;
};
const lbl = "text-[11px] font-semibold uppercase tracking-wider text-[var(--ink-3)] block mb-1";
const input = "w-full px-3 py-2 rounded-lg border border-[var(--border)] bg-white text-sm";

/** The colour chip: the sample's picture when it has one, else its colour, else the swatch-book icon. */
export function Swatch({ sample, size = 40 }) {
  const s = sample || {};
  const style = { width: size, height: size };
  if (s.thumb) return <img src={s.thumb} alt="" style={style} className="rounded-md object-cover border border-[var(--border)] shrink-0" />;
  if (s.colour_hex) return <span style={{ ...style, background: s.colour_hex }} className="rounded-md border border-[var(--border)] shrink-0 inline-block" aria-hidden />;
  return <span style={style} className="rounded-md bg-[var(--surface-2)] grid place-items-center shrink-0"><SwatchBook size={size / 2} className="text-[var(--ink-3)]" /></span>;
}

const EMPTY = { record_type: "fabric", name: "", code: "", division: "", collection: "", colour_name: "", colour_code: "",
  colour_hex: "", finish: "", material: "", size: "", grade: "", rub_count: "", thickness: "", width_mm: "", height_mm: "",
  substrate: "", approval: "", copies: 1, location: "", notes: "", status: "Available" };

/** Add or edit a sample. `initial` is the sample when editing; `preset` fills a new one (e.g. a MAP sample for a lead). */
export function SampleForm({ initial, preset, onClose, onSaved }) {
  const [f, setF] = useState(() => {
    const base = { ...EMPTY, ...(preset || {}), ...(initial || {}) };
    return Object.fromEntries(Object.entries(base).map(([k, v]) => [k, v ?? ""]));
  });
  const [busy, setBusy] = useState(false);
  const set = (k) => (e) => setF((p) => ({ ...p, [k]: e?.target ? e.target.value : e }));
  const type = f.record_type || "fabric";
  const save = async () => {
    setBusy(true);
    const body = { ...f };
    ["rub_count", "width_mm", "height_mm"].forEach((k) => { body[k] = body[k] === "" ? null : Number(body[k]); });
    body.copies = Number(body.copies || 0);
    ["id", "sample_no", "copies_out", "out", "free", "status_shown", "with", "overdue", "next_due", "thumb", "has_picture",
      "image_url", "tenant_id", "created_at", "updated_at", "by_user", "approval_at", "approval_by"].forEach((k) => delete body[k]);
    try {
      const { data } = initial?.id ? await api.put(`/samples/${initial.id}`, body) : await api.post("/samples", body);
      toast.success(initial?.id ? "Sample saved" : `${data.sample_no} added`);
      onSaved(data);
    } catch (e) { toast.error(errText(e, "Couldn't save the sample")); } finally { setBusy(false); }
  };
  const field = (k) => {
    const common = { id: `smp-${k}`, value: f[k], onChange: set(k), className: input, "data-testid": `smp-f-${k}` };
    if (k === "approval") {
      return (
        <select {...common}>
          <option value="">Not for a customer</option>
          {["Pending", "Approved", "Rejected"].map((a) => <option key={a}>{a}</option>)}
        </select>
      );
    }
    const num = ["rub_count", "width_mm", "height_mm"].includes(k);
    return <input {...common} type={num ? "number" : "text"} min={num ? 0 : undefined}
      placeholder={{ size: type === "finish" ? "e.g. 300 × 300 mm" : "e.g. 10 × 10 cm", grade: "A / B / C", material: type === "fabric" ? "e.g. 100% polyester velvet" : "" }[k] || ""} />;
  };
  return (
    <Dialog title={initial?.id ? `Edit ${initial.sample_no || "sample"}` : "New sample"} onClose={onClose} size="lg"
      footer={<><button className="btn-ghost" onClick={onClose}>Cancel</button>
        <button className="btn-primary" onClick={save} disabled={busy} data-testid="smp-save">{busy ? "Saving…" : "Save"}</button></>}>
      <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
        <div className="sm:col-span-2">
          <span className={lbl}>Sample type</span>
          <div className="flex flex-wrap gap-1" role="radiogroup" aria-label="Sample type">
            {Object.entries(TYPES).map(([k, l]) => (
              <button key={k} type="button" role="radio" aria-checked={type === k} onClick={() => set("record_type")(k)}
                data-testid={`smp-type-${k}`}
                className={`px-3 py-1.5 rounded-full text-sm border ${type === k ? "bg-[var(--brand)] text-white border-[var(--brand)]" : "border-[var(--border)]"}`}>{l}</button>
            ))}
          </div>
        </div>
        {f.made_for_name && (
          <div className="sm:col-span-2 text-sm" data-testid="smp-made-for">Made for <b>{f.made_for_name}</b></div>
        )}
        <label className="sm:col-span-2"><span className={lbl}>Name</span>
          <input className={input} value={f.name} onChange={set("name")} data-testid="smp-f-name"
            placeholder="Leave blank to name it from its collection / finish and colour" /></label>
        {TYPE_FIELDS[type].map((k) => (
          <label key={k}><span className={lbl}>{fieldLabel(type, k)}</span>{field(k)}</label>
        ))}
        <label><span className={lbl}>Colour swatch</span>
          <div className="flex gap-2 items-center">
            <input type="color" value={f.colour_hex || "#cccccc"} onChange={set("colour_hex")} aria-label="Pick the colour"
              className="h-9 w-12 rounded border border-[var(--border)]" />
            <input className={input} value={f.colour_hex} onChange={set("colour_hex")} placeholder="#A0522D" data-testid="smp-f-colour_hex" />
          </div></label>
        <label><span className={lbl}>Supplier's code</span><input className={input} value={f.code} onChange={set("code")} /></label>
        <label><span className={lbl}>Division</span>
          <select className={input} value={f.division} onChange={set("division")} data-testid="smp-f-division">
            <option value="">Any</option><option value="furniture">Furniture</option><option value="map">MAP</option>
            <option value="dw">Doors &amp; Windows</option>
          </select></label>
        <label><span className={lbl}>Copies (pieces we have)</span>
          <input type="number" min={0} className={input} value={f.copies} onChange={set("copies")} data-testid="smp-f-copies" /></label>
        <label><span className={lbl}>Where it is kept</span>
          <input className={input} value={f.location} onChange={set("location")} placeholder="e.g. Swatch book 3, Ground floor rack" /></label>
        {initial?.id && (
          <label><span className={lbl}>Status</span>
            <select className={input} value={f.status} onChange={set("status")}>
              {["Available", "Discontinued", "Lost"].map((s) => <option key={s}>{s}</option>)}
            </select></label>
        )}
        <label className="sm:col-span-2"><span className={lbl}>Notes</span>
          <textarea rows={2} className={input} value={f.notes} onChange={set("notes")} /></label>
      </div>
    </Dialog>
  );
}

const REF_TO = { customer: "customer", architect: "architect", staff: "staff" };

/** Lend copies of a sample. `to` presets who takes it ({to_type, to_id, to_name}, e.g. from a lead page). */
export function LendDialog({ sample, to, onClose, onDone }) {
  const [ref, setRef] = useState({ reference: to?.to_name || "", reference_type: "", reference_id: "" });
  const [f, setF] = useState({ qty: 1, due_date: "", purpose: "", phone: "" });
  const [busy, setBusy] = useState(false);
  const free = Number(sample?.free ?? 1);
  const lend = async () => {
    const target = to?.to_type ? to
      : { to_type: REF_TO[ref.reference_type] || "other", to_id: REF_TO[ref.reference_type] ? ref.reference_id : "", to_name: ref.reference };
    setBusy(true);
    try {
      await api.post(`/samples/${sample.id}/checkouts`, { ...target, ...f, qty: Number(f.qty || 1), out_date: todayIST() });
      toast.success(`Lent to ${target.to_name || "them"}`);
      onDone();
    } catch (e) { toast.error(errText(e, "Couldn't lend the sample")); } finally { setBusy(false); }
  };
  return (
    <Dialog title={`Lend ${sample?.sample_no || "sample"}`} onClose={onClose} size="sm"
      footer={<><button className="btn-ghost" onClick={onClose}>Cancel</button>
        <button className="btn-primary" onClick={lend} disabled={busy || (!to?.to_type && !ref.reference.trim())} data-testid="smp-lend-save">
          <Send size={14} /> {busy ? "Saving…" : "Lend"}</button></>}>
      <div className="space-y-3">
        <div className="text-sm">{sample?.name} <span className="text-[var(--ink-3)]">· {free} free</span></div>
        {to?.to_type ? (
          <div className="text-sm">To <b>{to.to_name}</b></div>
        ) : (
          <label className="block"><span className={lbl}>Who takes it</span>
            <ReferencePicker value={ref} onChange={setRef} testId="smp-lend-to" /></label>
        )}
        <div className="grid grid-cols-2 gap-3">
          <label><span className={lbl}>Copies</span>
            <input type="number" min={1} max={free || undefined} className={input} value={f.qty}
              onChange={(e) => setF((p) => ({ ...p, qty: e.target.value }))} data-testid="smp-lend-qty" /></label>
          <label><span className={lbl}>Back by</span>
            <input type="date" className={input} value={f.due_date} min={todayIST()}
              onChange={(e) => setF((p) => ({ ...p, due_date: e.target.value }))} data-testid="smp-lend-due" /></label>
        </div>
        <div className="text-xs text-[var(--ink-3)]">Left blank, it is due back in 7 days.</div>
        <label className="block"><span className={lbl}>For</span>
          <input className={input} value={f.purpose} placeholder="e.g. Sofa cover for the living room"
            onChange={(e) => setF((p) => ({ ...p, purpose: e.target.value }))} /></label>
      </div>
    </Dialog>
  );
}

/** Take a lent sample back: Returned, Kept by the customer, or Lost. */
export function ReturnButtons({ checkout, onDone, compact = false }) {
  const [busy, setBusy] = useState(false);
  const close = async (outcome) => {
    setBusy(true);
    try {
      await api.post(`/sample-checkouts/${checkout.id}/return`, { outcome });
      toast.success({ returned: "Back on the shelf", kept: "Marked kept by the customer", lost: "Marked lost" }[outcome]);
      onDone();
    } catch (e) { toast.error(errText(e, "Couldn't save")); } finally { setBusy(false); }
  };
  return (
    <span className="inline-flex gap-1 flex-wrap">
      <button className="btn-ghost text-xs" disabled={busy} onClick={() => close("returned")} data-testid={`smp-return-${checkout.id}`}>
        <Undo2 size={12} /> Returned</button>
      {!compact && <button className="btn-ghost text-xs" disabled={busy} onClick={() => close("kept")}>Kept</button>}
      {!compact && <button className="btn-ghost text-xs" disabled={busy} onClick={() => close("lost")}>Lost</button>}
    </span>
  );
}

/** Related list on a lead / customer / architect / project page: the samples they have now, and (customer, lead,
 * project) the MAP samples made for them with their approval. */
const MADE_FOR_FIELD = { lead: "lead_id", customer: "customer_id", project: "project_id" };

export function SamplesCard({ refType, refId, name = "", testid = "samples-card" }) {
  const { canDo } = useAuth();
  const [data, setData] = useState(null);
  const [making, setMaking] = useState(false);
  const [picking, setPicking] = useState(false);
  const [chosen, setChosen] = useState(null);
  const load = () => api.get(`/sample-checkouts?ref_type=${refType}&ref_id=${encodeURIComponent(refId)}`, { skipCache: true })
    .then(({ data: d }) => setData(d)).catch(() => setData({ checkouts: [], made_for: [], denied: true }));
  // eslint-disable-next-line react-hooks/exhaustive-deps
  useEffect(() => { if (refId) load(); }, [refType, refId]);
  if (!data || data.denied) return null;
  const rows = data.checkouts || [];
  const made = data.made_for || [];
  return (
    <RelatedCard title="Samples" count={rows.length + made.length} icon={SwatchBook} testid={testid}
      action={<span className="inline-flex gap-1">
        {MADE_FOR_FIELD[refType] && canDo("inventory", "create") && (
          <button type="button" className="btn-ghost text-xs" onClick={() => setMaking(true)} data-testid={`${testid}-new`}>
            <Plus size={12} /> MAP sample</button>
        )}
        <button type="button" className="btn-ghost text-xs" onClick={() => setPicking(true)} data-testid={`${testid}-lend`}>
          <Send size={12} /> Lend</button>
      </span>}
      viewAll={<Link to="/samples" className="text-xs hover:underline">Sample Library</Link>}>
      {making && <SampleForm onClose={() => setMaking(false)} onSaved={() => { setMaking(false); load(); }}
        preset={{ record_type: "finish", division: "map", approval: "Pending", [MADE_FOR_FIELD[refType]]: refId, made_for_name: name }} />}
      {picking && <PickSample onClose={() => setPicking(false)} onPick={(smp) => { setPicking(false); setChosen(smp); }} />}
      {chosen && <LendDialog sample={chosen} to={{ to_type: refType, to_id: refId, to_name: name }}
        onClose={() => setChosen(null)} onDone={() => { setChosen(null); load(); }} />}
      {!rows.length && !made.length && <div className="text-sm text-[var(--color-text-muted)]">No samples with them.</div>}
      {rows.length > 0 && (
        <ul className="divide-y text-sm">
          {rows.map((c) => (
            <li key={c.id} className="py-1.5">
              <div className="flex justify-between gap-2">
                <Link to={`/samples/${c.sample_id}`} className="truncate hover:underline">{c.sample_no} · {c.sample_name}</Link>
                <span className="font-mono shrink-0">×{c.qty}</span>
              </div>
              <div className="flex items-center justify-between gap-2 text-xs text-[var(--color-text-muted)]">
                <span>Out {fmtDate(c.out_date)} · back by <DueDate date={c.due_date} icon={false} /></span>
                <ReturnButtons checkout={c} onDone={load} compact />
              </div>
            </li>
          ))}
        </ul>
      )}
      {made.length > 0 && (
        <ul className="divide-y text-sm mt-1">
          {made.map((m) => (
            <li key={m.id} className="py-1.5 flex justify-between gap-2">
              <Link to={`/samples/${m.id}`} className="truncate hover:underline">Made for them: {m.name}</Link>
              {m.approval && <StageBadge stage={m.approval} />}
            </li>
          ))}
        </ul>
      )}
    </RelatedCard>
  );
}

/** Pick a sample with a copy free: search the library's Available view. */
export function PickSample({ onClose, onPick }) {
  const [q, setQ] = useState("");
  const [rows, setRows] = useState(null);
  useEffect(() => {
    const t = setTimeout(() => {
      api.get(`/samples?view=available${q.trim() ? `&q=${encodeURIComponent(q.trim())}` : ""}`, { skipCache: true })
        .then(({ data }) => setRows(data)).catch(() => setRows([]));
    }, q ? 250 : 0);
    return () => clearTimeout(t);
  }, [q]);
  return (
    <Dialog title="Which sample?" onClose={onClose} size="sm">
      <input autoFocus value={q} onChange={(e) => setQ(e.target.value)} placeholder="Search colour, code, finish…"
        className={input} data-testid="smp-pick-search" />
      <ul className="mt-2 divide-y max-h-80 overflow-y-auto">
        {rows === null && <li className="py-2 text-sm text-[var(--ink-3)]">Loading…</li>}
        {rows?.length === 0 && <li className="py-2 text-sm text-[var(--ink-3)]">No sample with a copy free matches.</li>}
        {(rows || []).map((r) => (
          <li key={r.id}>
            <button type="button" className="w-full py-2 flex items-center gap-2 text-left hover:bg-[var(--surface-hover)]"
              onClick={() => onPick(r)} data-testid={`smp-pick-${r.id}`}>
              <Swatch sample={r} size={28} />
              <span className="min-w-0 flex-1"><span className="block text-sm truncate">{r.name}</span>
                <span className="block text-xs text-[var(--ink-3)]">{TYPES[r.record_type]} · {r.free} free</span></span>
            </button>
          </li>
        ))}
      </ul>
    </Dialog>
  );
}
