import { useCallback, useEffect, useRef, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { toast } from "sonner";
import { Pencil, Send, Camera, Trash2, Users, History, CheckCircle2, XCircle } from "lucide-react";
import RecordPage, { RelatedCard, DetailSection } from "@/components/record/RecordPage";
import StageBadge from "@/components/StageBadge";
import DueDate from "@/components/DueDate";
import { TYPES, TYPE_FIELDS, fieldLabel, Swatch, SampleForm, LendDialog, ReturnButtons, errText } from "@/components/samples/sampleKit";
import { useAuth } from "@/context/AuthContext";
import api from "@/lib/api";
import { fmtDate, fmtDateTime } from "@/lib/format";

/**
 * A sample's record page (docs/PRODUCT_SETS_AND_SAMPLES.md "Samples"): highlights (type, copies free, status), a
 * Path for a MAP sample made for a customer (Pending → Approved / Rejected), Details by record type, Check-outs
 * (lend / take back) and History tabs; the side column lists who has it now. GET /samples/{id}/context.
 */
const LINK_OF = { customer: (id) => `/customers/${id}`, lead: (id) => `/leads/${id}`, architect: (id) => `/architects/${id}`,
  project: (id) => `/projects/${id}` };
const linkFor = (c) => {
  const id = c.customer_id && c.to_type === "customer" ? c.customer_id : c.lead_id || c.architect_id || c.project_id;
  return id && LINK_OF[c.to_type] ? LINK_OF[c.to_type](id) : null;
};

function Checkouts({ rows, onDone }) {
  if (!rows.length) return <div className="text-sm text-[var(--color-text-muted)]">Never lent yet.</div>;
  return (
    <div className="overflow-x-auto" data-testid="sample-checkouts">
      <table className="w-full text-sm">
        <thead>
          <tr className="text-[11px] uppercase tracking-wider text-[var(--color-text-muted)] text-left">
            <th className="py-2 pr-3 font-semibold">With</th><th className="py-2 pr-3 font-semibold text-right">Copies</th>
            <th className="py-2 pr-3 font-semibold">Out</th><th className="py-2 pr-3 font-semibold">Back by</th>
            <th className="py-2 pr-3 font-semibold">Status</th><th className="py-2" />
          </tr>
        </thead>
        <tbody>
          {rows.map((c) => {
            const to = linkFor(c);
            return (
              <tr key={c.id} className="border-t border-[var(--color-border,#e5e7eb)] align-top">
                <td className="py-2 pr-3">
                  {to ? <Link to={to} className="hover:underline">{c.to_name}</Link> : c.to_name || "—"}
                  <div className="text-xs text-[var(--color-text-muted)]">{[c.to_type, c.purpose].filter(Boolean).join(" · ")}</div>
                </td>
                <td className="py-2 pr-3 text-right font-mono">{c.qty}</td>
                <td className="py-2 pr-3 whitespace-nowrap">{fmtDate(c.out_date)}<div className="text-xs text-[var(--color-text-muted)]">{c.by_user}</div></td>
                <td className="py-2 pr-3 whitespace-nowrap">
                  {c.status === "Out" ? <DueDate date={c.due_date} /> : <>{fmtDate(c.returned_date)}<div className="text-xs text-[var(--color-text-muted)]">{c.returned_by}</div></>}
                </td>
                <td className="py-2 pr-3"><StageBadge stage={c.status === "Out" ? "Checked out" : c.status} /></td>
                <td className="py-2 text-right">{c.status === "Out" && <ReturnButtons checkout={c} onDone={onDone} />}</td>
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}

export default function SamplePage() {
  const { id } = useParams();
  const nav = useNavigate();
  const { canDo } = useAuth();
  const canEdit = canDo("inventory", "edit");
  const [ctx, setCtx] = useState(null);
  const [error, setError] = useState(null);
  const [editing, setEditing] = useState(false);
  const [lending, setLending] = useState(false);
  const fileRef = useRef(null);

  const load = useCallback(() => {
    setError(null);
    return api.get(`/samples/${id}/context`, { skipCache: true }).then(({ data }) => setCtx(data))
      .catch((e) => setError(e?.response?.status === 404 ? "This sample isn't there, or you can't open it." : errText(e, "Couldn't load this sample")));
  }, [id]);
  useEffect(() => { setCtx(null); load(); }, [load]);

  const s = ctx?.sample || {};
  const type = s.record_type || "other";
  const checkouts = ctx?.checkouts || [];
  const open = checkouts.filter((c) => c.status === "Out");

  const upload = async (e) => {
    const file = e.target.files?.[0];
    e.target.value = "";
    if (!file) return;
    const fd = new FormData();
    fd.append("file", file);
    try { await api.post(`/samples/${id}/picture`, fd); toast.success("Picture saved"); load(); }
    catch (err) { toast.error(errText(err, "Couldn't save the picture")); }
  };
  const approve = async (approval) => {
    try { await api.put(`/samples/${id}`, { approval, record_type: type }); toast.success(`Marked ${approval.toLowerCase()}`); load(); }
    catch (e) { toast.error(errText(e, "Couldn't save")); }
  };
  const remove = async () => {
    // eslint-disable-next-line no-alert
    if (!window.confirm(`Delete ${s.sample_no}? Its lending history goes too.`)) return;
    try { await api.delete(`/samples/${id}`); toast.success("Sample deleted"); nav("/samples"); }
    catch (e) { toast.error(errText(e, "Couldn't delete")); }
  };

  const actions = (
    <>
      {s.free > 0 && s.status === "Available" && (
        <button className="btn-primary text-sm" onClick={() => setLending(true)} data-testid="sample-lend"><Send size={14} /> Lend</button>
      )}
      {canEdit && <button className="btn-ghost text-sm" onClick={() => setEditing(true)} data-testid="sample-edit"><Pencil size={14} /> Edit</button>}
      {canEdit && <button className="btn-ghost text-sm" onClick={() => fileRef.current?.click()}><Camera size={14} /> Picture</button>}
      {canDo("inventory", "delete") && <button className="btn-ghost text-sm" onClick={remove}><Trash2 size={14} /> Delete</button>}
      <input ref={fileRef} type="file" accept="image/*" capture="environment" className="hidden" onChange={upload} />
    </>
  );

  const madeFor = s.lead_id ? `/leads/${s.lead_id}` : s.project_id ? `/projects/${s.project_id}` : s.customer_id ? `/customers/${s.customer_id}` : null;
  const value = (f) => {
    const v = s[f];
    if (f === "approval") return v ? <StageBadge stage={v} /> : "";
    if (f === "rub_count" && v) return `${Number(v).toLocaleString("en-IN")} rubs`;
    return v;
  };

  return (
    <>
      {editing && <SampleForm initial={s} onClose={() => setEditing(false)} onSaved={() => { setEditing(false); load(); }} />}
      {lending && <LendDialog sample={s} onClose={() => setLending(false)} onDone={() => { setLending(false); load(); }} />}
      <RecordPage
        objectId="samples" objectLabel={TYPES[type] || "Sample"} breadcrumb={{ label: "Sample Library", to: "/samples" }}
        title={s.name} subtitle={[s.sample_no, s.colour_code, s.size].filter(Boolean).join(" · ")}
        loading={!ctx && !error} error={error} onRetry={load} testid="sample-page" actions={actions}
        highlights={[
          { label: "Status", value: s.status_shown ? <StageBadge stage={open.some((c) => c.due_state === "overdue") ? "Overdue" : s.status_shown} /> : "" },
          { label: "Free", value: `${s.free ?? "—"} of ${s.copies ?? "—"}`, testid: "sample-free" },
          { label: "Lent out", value: s.out ?? 0 },
          { label: "Kept at", value: s.location || "—" },
          s.made_for_name ? { label: "Made for", value: madeFor ? <Link to={madeFor} className="hover:underline">{s.made_for_name}</Link> : s.made_for_name } : null,
        ].filter(Boolean)}
        path={type === "finish" && s.approval ? (
          <div className="rec-card px-3 py-2 text-sm flex flex-wrap items-center gap-2" data-testid="sample-approval">
            Customer approval: <StageBadge stage={s.approval} />
            {s.approval_by && <span className="text-[var(--color-text-muted)]">by {s.approval_by}, {fmtDate(s.approval_at)}</span>}
            {canEdit && s.approval !== "Approved" && <button className="btn-ghost text-xs" onClick={() => approve("Approved")}><CheckCircle2 size={12} /> Approved</button>}
            {canEdit && s.approval !== "Rejected" && <button className="btn-ghost text-xs" onClick={() => approve("Rejected")}><XCircle size={12} /> Rejected</button>}
          </div>
        ) : null}
        tabs={[
          { id: "details", label: "Details", content: (
            <>
              <div className="flex gap-4 items-start mb-4">
                {s.image_url ? <img src={s.image_url} alt={s.name} className="w-40 h-40 object-cover rounded-lg border" /> : <Swatch sample={s} size={96} />}
                <div className="text-sm text-[var(--color-text-muted)]">{s.notes}</div>
              </div>
              <DetailSection title={TYPES[type]} testid="sample-details" fields={[
                { label: "Sample no", value: s.sample_no }, { label: "Name", value: s.name },
                ...TYPE_FIELDS[type].map((f) => ({ label: fieldLabel(type, f), value: value(f) })),
                { label: "Colour", value: s.colour_hex ? <span className="inline-flex items-center gap-2"><Swatch sample={{ colour_hex: s.colour_hex }} size={16} />{s.colour_hex}</span> : "" },
                { label: "Supplier's code", value: s.code }, { label: "Division", value: s.division },
              ]} />
              <DetailSection title="Copies" fields={[
                { label: "Copies we have", value: s.copies }, { label: "Lent out now", value: s.out },
                { label: "Free", value: s.free }, { label: "Kept at", value: s.location },
              ]} />
              <DetailSection title="System" fields={[
                { label: "Added", value: `${fmtDate(s.created_at)}${s.by_user ? ` by ${s.by_user}` : ""}` },
                { label: "Last modified", value: fmtDate(s.updated_at) },
              ]} />
            </>
          ) },
          { id: "checkouts", label: "Lending", count: checkouts.length, content: <Checkouts rows={checkouts} onDone={load} /> },
          { id: "history", label: "History", count: ctx?.history?.length, content: (
            <ul className="divide-y text-sm" data-testid="sample-history">
              {(ctx?.history || []).map((h) => (
                <li key={h.id} className="py-2 flex justify-between gap-3">
                  <span>{h.note || h.action}</span>
                  <span className="text-xs text-[var(--color-text-muted)] whitespace-nowrap">{h.by_user} · {fmtDateTime(h.at)}</span>
                </li>
              ))}
            </ul>
          ) },
        ]}
        side={
          <>
            <RelatedCard title="With now" count={open.length} icon={Users} testid="sample-with">
              {open.length ? (
                <ul className="divide-y text-sm">
                  {open.map((c) => (
                    <li key={c.id} className="py-1.5">
                      <div className="flex justify-between gap-2"><span className="truncate">{c.to_name}</span><span className="font-mono">×{c.qty}</span></div>
                      <div className="text-xs"><DueDate date={c.due_date} /></div>
                    </li>
                  ))}
                </ul>
              ) : <div className="text-sm text-[var(--color-text-muted)]">Every copy is on the shelf.</div>}
            </RelatedCard>
            <RelatedCard title="Recent changes" count={ctx?.history?.length} icon={History}>
              <ul className="text-sm space-y-1">
                {(ctx?.history || []).slice(0, 4).map((h) => <li key={h.id} className="truncate">{h.note || h.action}</li>)}
              </ul>
            </RelatedCard>
          </>
        }
      />
    </>
  );
}
