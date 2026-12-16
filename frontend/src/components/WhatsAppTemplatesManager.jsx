import { useEffect, useState } from "react";
import { toast } from "sonner";
import { Plus, RotateCcw, Trash2 } from "lucide-react";
import api, { formatApiError } from "@/lib/api";

const KINDS = [["lead", "Leads"], ["quote", "Quotations"], ["customer", "Customers"], ["sale", "Sales orders"]];

/** Master Data → WhatsApp messages: the ready messages the WhatsApp composer offers on leads, quotations and
 * customers (docs/WHATSAPP.md "Composer and quotation links"). Admin only (the page is). */
export default function WhatsAppTemplatesManager() {
  const [st, setSt] = useState(null);
  const [rows, setRows] = useState([]);
  const [saving, setSaving] = useState(false);

  useEffect(() => {
    api.get("/whatsapp/templates", { skipCache: true })
      .then(({ data }) => { setSt(data); setRows(data.templates); })
      .catch(() => setSt({ templates: [], fields: {}, defaults: [] }));
  }, []);
  if (!st) return <div className="text-sm text-[var(--ink-3)]">Loading WhatsApp messages…</div>;

  const set = (i, patch) => setRows((r) => r.map((x, j) => (j === i ? { ...x, ...patch } : x)));
  const toggle = (i, kind) => {
    const f = rows[i].for || [];
    set(i, { for: f.includes(kind) ? f.filter((k) => k !== kind) : [...f, kind] });
  };
  const save = async (list) => {
    setSaving(true);
    try {
      const { data } = await api.put("/whatsapp/templates", { templates: list });
      setRows(data.templates);
      setSt((s) => ({ ...s, custom: data.custom }));
      toast.success("WhatsApp messages saved");
    } catch (e) { toast.error(formatApiError(e.response?.data?.detail) || "Couldn't save"); }
    finally { setSaving(false); }
  };
  const field = "px-2.5 py-1.5 rounded-md border border-[var(--border)] text-sm bg-white w-full";

  return (
    <section className="bg-[var(--surface)] border border-[var(--border)] rounded-xl p-4 space-y-4" data-testid="whatsapp-templates">
      <div>
        <h3 className="font-heading font-semibold">WhatsApp messages</h3>
        <p className="text-xs text-[var(--ink-3)]">
          Ready messages staff pick from when they press WhatsApp on a lead, quotation or customer. Fields in braces are
          filled in for each customer: {Object.keys(st.fields || {}).map((f) => `{${f}}`).join(" ")}.
          A sentence whose field is empty is left out.
        </p>
      </div>
      {rows.map((t, i) => (
        <div key={t.id || i} className="rounded-lg border border-[var(--border)] p-3 space-y-2" data-testid={`wa-template-${i}`}>
          <div className="flex gap-2 items-center">
            <input className={field} value={t.name} maxLength={60} aria-label="Message name" placeholder="Name"
                   onChange={(e) => set(i, { name: e.target.value })} />
            <button type="button" aria-label={`Remove ${t.name || "message"}`} className="p-2 rounded hover:bg-[var(--surface-hover)]"
                    onClick={() => setRows((r) => r.filter((_, j) => j !== i))}><Trash2 size={14} /></button>
          </div>
          <textarea className={field} rows={4} value={t.text} aria-label="Message text"
                    onChange={(e) => set(i, { text: e.target.value })} />
          <div className="flex flex-wrap gap-3 text-xs">
            <span className="text-[var(--ink-3)]">Offered on:</span>
            {KINDS.map(([k, label]) => (
              <label key={k} className="inline-flex items-center gap-1">
                <input type="checkbox" checked={(t.for || []).includes(k)} onChange={() => toggle(i, k)} /> {label}
              </label>
            ))}
            {!(t.for || []).length && <span className="text-[var(--ink-3)]">(none ticked = everywhere)</span>}
          </div>
        </div>
      ))}
      <div className="flex flex-wrap gap-2">
        <button type="button" className="lx-btn" onClick={() => setRows((r) => [...r, { name: "", text: "Hi {first_name}, ", for: [] }])}>
          <Plus size={14} /> Add message</button>
        {st.custom && <button type="button" className="lx-btn" disabled={saving} onClick={() => save([])}>
          <RotateCcw size={14} /> Back to the standard messages</button>}
        <button type="button" className="lx-btn lx-btn-brand" disabled={saving} onClick={() => save(rows)} data-testid="wa-templates-save">
          {saving ? "Saving…" : "Save messages"}</button>
      </div>
    </section>
  );
}
