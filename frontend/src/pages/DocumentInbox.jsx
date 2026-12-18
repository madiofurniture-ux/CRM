import { useCallback, useEffect, useRef, useState } from "react";
import { AlertTriangle, FileText, Loader2, MessageCircle, Upload } from "lucide-react";
import { toast } from "sonner";
import Topbar from "@/components/Topbar";
import PoInvoiceDialog from "@/components/purchasing/PoInvoiceDialog";
import api, { formatApiError } from "@/lib/api";
import { fmtDate, inrFull } from "@/lib/format";

/** Document inbox (Money → Document Inbox, docs/DOCUMENT_INBOX.md): supplier bills, delivery challans and customer
 * payment proofs, uploaded here or sent to the business WhatsApp number, are read by AI into a review queue. A person
 * approves each one against its purchase order or sales order, or sets it aside. Approving changes no money, stock or
 * books: an approved supplier bill is attached on its PO (where its lines are compared), and payments and goods
 * received are still entered on their own screens. Documents about cash are shown only to the administrator and the
 * promoters; amounts on supplier documents only to people who may see cost prices. */

const TABS = [["to_review", "To review"], ["approved", "Approved"], ["rejected", "Set aside"]];
const err = (e, fallback) => formatApiError(e?.response?.data?.detail) || fallback;

function Suggestion({ s, onPick, busy }) {
  return (
    <div className="flex flex-wrap items-center justify-between gap-2 px-2.5 py-1.5 rounded-md bg-[var(--surface-2)] text-xs">
      <span className="min-w-0">
        <span className="font-medium text-[var(--ink)]">{s.ref}</span>
        {[s.party, s.date && fmtDate(s.date), s.status].filter(Boolean).map((t) => ` · ${t}`).join("")}
        {s.why && <span className="text-[var(--ink-3)]"> ({s.why})</span>}
      </span>
      {onPick && (
        <button type="button" disabled={busy} onClick={() => onPick(s)} data-testid={`di-approve-${s.id}`}
                className="px-2 py-0.5 rounded-md bg-emerald-50 text-emerald-700 font-medium">Approve for this</button>
      )}
    </div>
  );
}

function Row({ row, canEdit, onSaved, onAttach }) {
  const r = row.reading || {};
  const [note, setNote] = useState(row.note || "");
  const [ref, setRef] = useState("");
  const [busy, setBusy] = useState(false);
  const [open, setOpen] = useState(false);
  const forPo = r.kind === "vendor_invoice" || r.kind === "delivery_challan";
  const review = (action, extra = {}) => {
    setBusy(true);
    api.post(`/documents/inbox/${row.id}/review`, { action, note, ...extra })
      .then(({ data }) => {
        toast.success(action === "approve" ? `Approved for ${data.target?.ref || "it"}`
          : action === "reject" ? "Set aside" : "Back in the queue");
        onSaved();
      })
      .catch((e) => toast.error(err(e, "Could not save")))
      .finally(() => setBusy(false));
  };
  const viewFile = () => api.get(`/documents/inbox/${row.id}/file`, { responseType: "blob", skipCache: true })
    .then(({ data }) => window.open(URL.createObjectURL(data), "_blank", "noopener"))
    .catch((e) => toast.error(err(e, "Could not open the file")));
  const total = row.amounts_hidden ? "Amounts hidden" : r.grand_total ? inrFull(Number(r.grand_total)) : "";
  return (
    <li className="p-3 rounded-lg border border-[var(--border)] bg-white" data-testid={`di-row-${row.id}`}>
      <div className="flex flex-wrap items-start justify-between gap-2">
        <div className="min-w-0">
          <div className="flex flex-wrap items-center gap-2">
            <span className="text-[11px] px-2 py-0.5 rounded-full bg-[var(--surface-2)] text-[var(--ink-2)]">{row.kind_label}</span>
            {row.cash && <span className="text-[11px] px-2 py-0.5 rounded-full bg-amber-50 text-amber-800">Cash</span>}
            {row.source === "whatsapp" && <MessageCircle size={13} className="text-emerald-600" aria-label="From WhatsApp" />}
            <span className="text-sm font-medium text-[var(--ink)]">{r.party_name || "Unknown sender"}</span>
          </div>
          <div className="text-xs text-[var(--ink-2)] mt-1">
            {[r.document_no && `No. ${r.document_no}`, r.date && fmtDate(r.date),
              r.po_reference && `PO ${r.po_reference}`, r.order_reference && `Order ${r.order_reference}`,
              r.payment_mode && r.payment_mode.toUpperCase(), r.payment_reference && `Ref ${r.payment_reference}`]
              .filter(Boolean).join(" · ") || "No number or date found"}
          </div>
          <div className="text-[11px] text-[var(--ink-3)] mt-0.5">
            {[row.file_name, row.created_by && `added by ${row.created_by}`, row.created_at && fmtDate(row.created_at),
              row.reviewed_by && `${row.status === "approved" ? "approved" : "set aside"} by ${row.reviewed_by}`]
              .filter(Boolean).join(" · ")}
          </div>
        </div>
        <div className="flex items-center gap-3 shrink-0">
          <span className="text-sm font-mono">{total}</span>
          {row.has_file && !row.amounts_hidden && (
            <button type="button" onClick={viewFile} className="text-xs text-[var(--accent)] font-medium inline-flex items-center gap-1"
                    data-testid={`di-file-${row.id}`}><FileText size={13} /> File</button>
          )}
          {(r.lines || []).length > 0 && (
            <button type="button" onClick={() => setOpen(!open)} className="text-xs text-[var(--accent)] font-medium">
              {open ? "Hide lines" : `${r.lines.length} lines`}</button>
          )}
        </div>
      </div>

      {row.duplicate_of && (
        <div className="mt-2 text-xs px-2.5 py-1.5 rounded-md bg-red-50 text-red-700 inline-flex items-center gap-1.5">
          <AlertTriangle size={13} /> Looks like one already in the inbox{row.duplicate_of.document_no ? ` (No. ${row.duplicate_of.document_no})` : ""}.
        </div>
      )}
      {[...(row.warnings || []), ...(r.notes || [])].map((w) => (
        <div key={w} className="mt-1 text-[11px] text-amber-800">{w}</div>
      ))}
      {row.note && <div className="mt-1 text-[11px] text-[var(--ink-2)]">Note: {row.note}</div>}

      {open && (
        <table className="mt-2 w-full text-xs">
          <thead><tr className="text-left text-[var(--ink-3)]">
            <th className="font-normal py-1">Item</th><th className="font-normal">Qty</th>
            {!row.amounts_hidden && <><th className="font-normal">Rate</th><th className="font-normal">GST %</th><th className="font-normal text-right">Amount</th></>}
          </tr></thead>
          <tbody>{r.lines.map((ln, i) => (
            <tr key={i} className="border-t border-[var(--border)]">
              <td className="py-1 pr-2">{ln.description}</td><td>{ln.qty} {ln.unit}</td>
              {!row.amounts_hidden && <><td>{inrFull(Number(ln.rate))}</td><td>{ln.gst_pct}</td>
                <td className="text-right font-mono">{inrFull(Number(ln.amount))}</td></>}
            </tr>))}
          </tbody>
        </table>
      )}

      {row.status === "to_review" && (
        <div className="mt-2 space-y-1.5">
          {(row.suggestions || []).map((s) => (
            <Suggestion key={s.id} s={s} busy={busy}
                        onPick={canEdit && r.kind !== "other" ? (x) => review("approve", { target_id: x.id }) : null} />
          ))}
          {canEdit && (
            <div className="flex flex-wrap items-center gap-2">
              {r.kind !== "other" && (
                <>
                  <input value={ref} onChange={(e) => setRef(e.target.value)} maxLength={60}
                         placeholder={forPo ? "Or type the PO no." : "Or type the sales order / invoice no."}
                         className="w-48 px-2 py-1 text-sm rounded-md border border-[var(--border)]" data-testid={`di-ref-${row.id}`} />
                  <button type="button" disabled={busy || !ref.trim()} onClick={() => review("approve", { target_ref: ref.trim() })}
                          className="px-2.5 py-1 text-xs rounded-md bg-emerald-50 text-emerald-700 font-medium disabled:opacity-50"
                          data-testid={`di-approve-ref-${row.id}`}>Approve</button>
                </>
              )}
              <input value={note} onChange={(e) => setNote(e.target.value)} placeholder="Note (optional)" maxLength={500}
                     className="flex-1 min-w-[8rem] px-2 py-1 text-sm rounded-md border border-[var(--border)]" />
              <button type="button" disabled={busy} onClick={() => review("reject")} data-testid={`di-reject-${row.id}`}
                      className="px-2.5 py-1 text-xs rounded-md bg-[var(--surface-2)] text-[var(--ink-2)] font-medium">Set aside</button>
            </div>
          )}
        </div>
      )}

      {row.status !== "to_review" && (
        <div className="mt-2 flex flex-wrap items-center gap-2">
          {row.target && <span className="text-xs text-emerald-700">For {row.target.ref}</span>}
          {row.status === "approved" && r.kind === "vendor_invoice" && row.target?.type === "purchase_order" && (
            <button type="button" onClick={() => onAttach(row)} data-testid={`di-attach-${row.id}`}
                    className="px-2.5 py-1 text-xs rounded-md bg-[var(--accent)] text-white font-medium">Compare and attach on PO</button>
          )}
          {canEdit && (
            <button type="button" disabled={busy} onClick={() => review("reopen")} data-testid={`di-reopen-${row.id}`}
                    className="px-2.5 py-1 text-xs rounded-md bg-[var(--surface-2)] text-[var(--ink-2)] font-medium">Back to review</button>
          )}
        </div>
      )}
    </li>
  );
}

export default function DocumentInbox() {
  const fileRef = useRef(null);
  const [status, setStatus] = useState("to_review");
  const [data, setData] = useState(null);
  const [files, setFiles] = useState([]);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState("");
  const [attach, setAttach] = useState(null);     // { po, invoice } for the PO's attach screen

  const load = useCallback(() => {
    api.get("/documents/inbox", { params: { status }, skipCache: true })
      .then(({ data: d }) => { setData(d); setError(""); })
      .catch((e) => setError(err(e, "Could not load the inbox")));
    api.get("/documents/inbox/whatsapp-files", { skipCache: true })
      .then(({ data: d }) => setFiles(d.files || [])).catch(() => setFiles([]));
  }, [status]);
  useEffect(() => { load(); }, [load]);

  const upload = async (list) => {
    for (const file of Array.from(list || [])) {
      setBusy(file.name);
      const form = new FormData();
      form.append("file", file);
      try {
        const { data: row } = await api.post("/documents/inbox/upload", form, { timeout: 180000 });
        toast.success(row.already_in_inbox ? `${file.name} is already in the inbox` : `${file.name} read`);
      } catch (e) {
        toast.error(`${file.name}: ${err(e, "could not be read")}`);
      }
    }
    setBusy("");
    if (fileRef.current) fileRef.current.value = "";
    load();
  };
  const readWhatsApp = (f) => {
    setBusy(f.id);
    api.post(`/documents/inbox/from-whatsapp/${f.id}`, {}, { timeout: 180000 })
      .then(() => { toast.success("Read into the inbox"); load(); })
      .catch((e) => toast.error(err(e, "Could not read it")))
      .finally(() => setBusy(""));
  };
  const setAuto = (on) => api.put("/documents/inbox/settings", { auto_read_whatsapp: on })
    .then(() => { toast.success(on ? "WhatsApp files will be read as they come in" : "Auto-read is off"); load(); })
    .catch((e) => toast.error(err(e, "Could not save")));
  const openAttach = (row) => api.get(`/documents/inbox/${row.id}/po-invoice`, { skipCache: true })
    .then(({ data: d }) => setAttach(d))
    .catch((e) => toast.error(err(e, "Could not open the PO")));

  const counts = data?.counts || {};
  return (
    <div>
      <Topbar title="Document inbox"
              subtitle={data ? `${counts.to_review || 0} to review · ${data.reads_today}/${data.daily_limit} read today` : "Loading…"} />
      <div className="p-3 sm:p-6 space-y-3" data-testid="document-inbox">
        {error && <div className="p-3 rounded-lg bg-red-50 text-red-700 text-sm">{error}</div>}
        {data && !data.reader_ready && (
          <div className="p-3 rounded-lg bg-amber-50 text-amber-800 text-sm">The AI reader is not set up on the server yet, so new documents can't be read.</div>
        )}
        {data?.storage_problem && (
          <div className="p-3 rounded-lg bg-amber-50 text-amber-800 text-sm">Files can't be kept on this server yet; each document's reading is kept, its file is not.</div>
        )}

        <div className="flex flex-wrap items-center gap-2">
          <div className="flex gap-1 bg-[var(--surface-2)] rounded-lg p-0.5">
            {TABS.map(([id, label]) => (
              <button key={id} type="button" onClick={() => setStatus(id)} data-testid={`di-tab-${id}`}
                      className={`px-3 py-1.5 text-sm rounded-md ${status === id ? "bg-white shadow-sm font-medium" : "text-[var(--ink-2)]"}`}>
                {label} <span className="font-mono text-xs">{counts[id] || 0}</span>
              </button>
            ))}
          </div>
          <input ref={fileRef} type="file" accept="application/pdf,image/jpeg,image/png,image/webp" multiple hidden
                 onChange={(e) => upload(e.target.files)} data-testid="di-file-input" />
          <button type="button" disabled={!!busy} onClick={() => fileRef.current?.click()} data-testid="di-upload"
                  className="ml-auto inline-flex items-center gap-1.5 px-3 py-2 text-sm rounded-lg bg-[var(--accent)] text-white font-medium disabled:opacity-60">
            {busy && !files.some((f) => f.id === busy) ? <Loader2 size={14} className="animate-spin" /> : <Upload size={14} />}
            {busy && !files.some((f) => f.id === busy) ? `Reading ${busy}…` : "Upload bill or payment proof"}
          </button>
        </div>

        {(files.length > 0 || data?.is_admin) && (
          <div className="p-3 rounded-lg border border-[var(--border)] bg-white space-y-2" data-testid="di-whatsapp">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="text-sm font-medium inline-flex items-center gap-1.5">
                <MessageCircle size={15} className="text-emerald-600" /> WhatsApp files not read yet
                <span className="font-mono text-xs">{files.length}</span>
              </div>
              {data?.is_admin && (
                <label className="flex items-center gap-1.5 text-xs text-[var(--ink-2)]">
                  <input type="checkbox" checked={!!data.settings?.auto_read_whatsapp}
                         onChange={(e) => setAuto(e.target.checked)} data-testid="di-auto" />
                  Read new WhatsApp photos and PDFs as they come in
                </label>
              )}
            </div>
            {data && !data.whatsapp_connected && (
              <div className="text-xs text-[var(--ink-3)]">The business WhatsApp number is not connected yet. Files sent to it will show here once it is.</div>
            )}
            {files.slice(0, 20).map((f) => (
              <div key={f.id} className="flex flex-wrap items-center justify-between gap-2 text-xs px-2.5 py-1.5 rounded-md bg-[var(--surface-2)]">
                <span className="min-w-0">{[f.from, f.file_name || f.kind, f.caption, f.at && fmtDate(f.at)].filter(Boolean).join(" · ")}</span>
                <button type="button" disabled={!!busy} onClick={() => readWhatsApp(f)} data-testid={`di-read-${f.id}`}
                        className="font-medium text-[var(--accent)]">{busy === f.id ? "Reading…" : "Read"}</button>
              </div>
            ))}
          </div>
        )}

        {data && data.rows.length === 0 && (
          <div className="p-6 text-center text-sm text-[var(--ink-3)]" data-testid="di-empty">
            {status === "to_review" ? "Nothing waiting. Upload a supplier bill, challan or payment screenshot to start." : "Nothing here."}
          </div>
        )}
        <ul className="space-y-2">
          {(data?.rows || []).map((row) => (
            <Row key={row.id} row={row} canEdit onSaved={load} onAttach={openAttach} />
          ))}
        </ul>
        <p className="text-[11px] text-[var(--ink-3)]">
          Approving links a document to its purchase order or sales order; it doesn't record a payment, receive stock or
          change the books. Payments and goods received are still entered on their own screens.
        </p>
      </div>
      {attach && (
        <PoInvoiceDialog po={attach.po} draft={attach.invoice}
                         onClose={() => { setAttach(null); load(); }} onDone={() => { setAttach(null); load(); }} />
      )}
    </div>
  );
}
