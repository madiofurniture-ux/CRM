import { useCallback, useEffect, useState } from "react";
import Topbar from "@/components/Topbar";
import api, { formatApiError } from "@/lib/api";
import { fmtDateTime } from "@/lib/format";
import { toast } from "sonner";
import { Upload, FileSpreadsheet, AlertTriangle, CheckCircle2, Undo2, Zap, Loader2, Image as ImageIcon, PackageCheck, Tag } from "lucide-react";

/**
 * Admin screen: Go-live data. Upload the working spreadsheets (enquiry book,
 * purchase-order book, MIS), preview what they turn into, then replace this
 * company's business data with them. Everything replaced is archived first
 * and any load can be undone. Users, roles, settings, workflows and flows
 * stay. See go_live_import.py.
 */
const LABELS = {
  visitors: "Visitors", leads: "Leads (Navaki referrals)", architects: "Architects & partners",
  quotes: "Quotations", sales: "Sales orders", customers: "Customers", vendors: "Vendors",
  purchase_orders: "Purchase orders", inventory: "Inventory items",
};

function FilePicker({ files, setFiles }) {
  return (
    <label className="flex flex-col items-center justify-center gap-2 p-6 border-2 border-dashed border-[var(--border)] rounded-xl cursor-pointer hover:border-[var(--brand)]"
           data-testid="golive-files">
      <Upload size={22} className="text-[var(--ink-3)]" />
      <span className="text-sm font-medium">Choose the .xlsx workbooks</span>
      <span className="text-xs text-[var(--ink-3)] text-center">
        Enquiry book (Visitors, MF Quotes, MF Sale, Arch, Navaki), Purchase Order book, MIS (Closing Stock)
      </span>
      <input type="file" multiple className="sr-only"
             accept=".xlsx,application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
             onChange={(e) => setFiles(Array.from(e.target.files || []))} data-testid="golive-file-input" />
      {files.length > 0 && (
        <ul className="mt-2 text-xs text-[var(--ink-2)]">
          {files.map((f) => <li key={f.name} className="flex items-center gap-1"><FileSpreadsheet size={12} /> {f.name}</li>)}
        </ul>
      )}
    </label>
  );
}

function ReportTable({ report }) {
  return (
    <div className="overflow-x-auto">
      <table className="w-full text-sm">
        <thead>
          <tr className="text-left text-xs text-[var(--ink-3)]">
            <th className="py-1 pr-3">Sheet</th><th className="pr-3">Rows</th><th className="pr-3">Loaded</th>
            <th className="pr-3">Skipped</th><th>Cleaned up</th>
          </tr>
        </thead>
        <tbody>
          {report.map((r) => (
            <tr key={r.sheet} className="border-t border-[var(--border-light)] align-top">
              <td className="py-1.5 pr-3 font-medium">{r.sheet}</td>
              <td className="pr-3">{r.rows}</td>
              <td className="pr-3">{r.loaded}</td>
              <td className="pr-3 text-xs">
                {r.skipped_total === 0 ? "—" : Object.entries(r.skipped).map(([k, n]) => <div key={k}>{n} · {k}</div>)}
              </td>
              <td className="text-xs text-[var(--ink-3)]">
                {Object.entries(r.notes).map(([k, n]) => <div key={k}>{n} · {k}</div>)}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

export default function GoLiveData() {
  const [files, setFiles] = useState([]);
  const [includeHr, setIncludeHr] = useState(false);
  const [preview, setPreview] = useState(null);
  const [confirm, setConfirm] = useState("");
  const [replaceStock, setReplaceStock] = useState(false);
  const [busy, setBusy] = useState("");
  const [result, setResult] = useState(null);
  const [resets, setResets] = useState([]);
  const [source, setSource] = useState("upload");          // "upload" | "sharepoint"
  const [sp, setSp] = useState(null);                      // {folder, files, error}
  const [spSelected, setSpSelected] = useState(new Set()); // names of sp.files ticked to include

  const loadResets = useCallback(() => {
    api.get("/admin/go-live/resets", { skipCache: true }).then(({ data }) => setResets(data || [])).catch(() => setResets([]));
  }, []);
  useEffect(() => { loadResets(); }, [loadResets]);
  useEffect(() => { setPreview(null); setResult(null); setConfirm(""); }, [files, includeHr, source, spSelected]);
  const loadSp = useCallback(() => {
    api.get("/admin/go-live/sharepoint", { skipCache: true }).then(({ data }) => {
      setSp(data);
      setSpSelected(new Set((data.files || []).map((f) => f.name)));   // default: everything in the folder, as before
    }).catch((e) => setSp({ files: [], error: formatApiError(e.response?.data?.detail) || "Couldn't reach SharePoint" }));
  }, []);
  useEffect(() => { if (source === "sharepoint") loadSp(); }, [source, loadSp]);
  const toggleSp = (name) => setSpSelected((s) => {
    const next = new Set(s);
    next.has(name) ? next.delete(name) : next.add(name);
    return next;
  });
  const ready = source === "upload" ? files.length > 0 : spSelected.size > 0;

  const form = () => {
    const fd = new FormData();
    files.forEach((f) => fd.append("files", f));
    fd.append("include_hr", includeHr ? "true" : "false");
    return fd;
  };

  const doPreview = async () => {
    setBusy("preview");
    try {
      const { data } = source === "upload"
        ? await api.post("/admin/go-live/preview", form(), { timeout: 300000 })
        : await api.post("/admin/go-live/sharepoint/preview",
                        { include_hr: includeHr, files: [...spSelected] }, { timeout: 300000 });
      setPreview(data);
    } catch (e) { toast.error(formatApiError(e.response?.data?.detail) || "Couldn't read the workbooks"); }
    finally { setBusy(""); }
  };

  const doLoad = async () => {
    setBusy("load");
    try {
      let data;
      if (source === "upload") {
        const fd = form();
        fd.append("confirm", confirm);
        fd.append("apply_office", "true");
        fd.append("replace_stock", replaceStock ? "true" : "false");
        ({ data } = await api.post("/admin/go-live/load", fd, { timeout: 300000 }));
      } else {
        ({ data } = await api.post("/admin/go-live/sharepoint/load",
          { confirm, include_hr: includeHr, apply_office: true, replace_stock: replaceStock, files: [...spSelected] },
          { timeout: 300000 }));
      }
      setResult(data);
      setPreview(null);
      setConfirm("");
      setReplaceStock(false);
      toast.success("Data loaded");
      loadResets();
    } catch (e) { toast.error(formatApiError(e.response?.data?.detail) || "Load failed"); }
    finally { setBusy(""); }
  };

  const undo = async (r) => {
    const typed = window.prompt(`Undo the load of ${fmtDateTime(r.at)}? Everything loaded or added since is removed and the archived data comes back.\n\nType RESTORE to confirm.`);
    if (!typed) return;
    setBusy(`undo-${r.id}`);
    try {
      await api.post(`/admin/go-live/resets/${r.id}/restore`, { confirm: typed });
      toast.success("Previous data restored");
      loadResets();
    } catch (e) { toast.error(formatApiError(e.response?.data?.detail) || "Undo failed"); }
    finally { setBusy(""); }
  };

  // Stock only: puts back the stock items (with their pictures) and stock history a load archived, next to what
  // is there now. Shows what it will do first; nothing else changes.
  const restoreStock = async (r) => {
    setBusy(`stock-${r.id}`);
    try {
      const { data: plan } = await api.post(`/admin/go-live/resets/${r.id}/restore-stock`, { dry_run: true });
      if (!plan.to_add && !plan.pictures_back) {
        toast.success(`Nothing to restore: all ${plan.archived_items} stock items from that load are already here`);
        return;
      }
      const codes = plan.new_codes_count
        ? `\n${plan.new_codes_count} come back under a new code because theirs is now used by another product`
          + ` (e.g. ${plan.new_codes.slice(0, 3).map((c) => `${c.name}: ${c.from} → ${c.to}`).join("; ")}).` : "";
      const typed = window.prompt(
        `Restore the stock archived by the load of ${fmtDateTime(r.at)}?\n\n`
        + `${plan.to_add} stock items come back with their pictures and ${plan.movements} stock movements; `
        + `${plan.pictures_back} items in the CRM now get their picture back; ${plan.already_here} are already here.${codes}\n\n`
        + "Leads, quotations and everything else stay as they are.\n\nType RESTORE STOCK to confirm.");
      if (!typed) return;
      const { data } = await api.post(`/admin/go-live/resets/${r.id}/restore-stock`, { confirm: typed });
      toast.success(`${data.to_add} stock items and ${data.pictures_back} pictures restored`);
      loadResets();
    } catch (e) { toast.error(formatApiError(e.response?.data?.detail) || "Couldn't restore the stock"); }
    finally { setBusy(""); }
  };

  const starterFlows = async () => {
    setBusy("flows");
    try {
      const { data } = await api.post("/admin/go-live/starter-flows");
      toast.success(data.added.length ? `Added ${data.added.length} flows` : "Starter flows are already there");
      (data.skipped || []).filter((s) => s.reason !== "already there")
        .forEach((s) => toast.warning(`${s.name}: ${s.reason}`));
    } catch (e) { toast.error(formatApiError(e.response?.data?.detail) || "Couldn't add the flows"); }
    finally { setBusy(""); }
  };

  // Pictures only: fills in product pictures on the stock already loaded,
  // from the Stock list in the chosen workbooks. Nothing is archived or replaced.
  // `sharpen`: "Reload sharper" re-reads the sheet's pictures at full quality and replaces only the old
  // low-resolution copies (under 400 px); pictures added by hand are never touched.
  const addPictures = async (sharpen = false) => {
    setBusy(sharpen ? "sharpen" : "pictures");
    try {
      let data;
      if (source === "upload") {
        const fd = new FormData();
        files.forEach((f) => fd.append("files", f));
        if (sharpen) fd.append("sharpen", "true");
        ({ data } = await api.post("/admin/go-live/pictures", fd, { timeout: 300000 }));
      } else {
        ({ data } = await api.post("/admin/go-live/sharepoint/pictures", { sharpen }, { timeout: 300000 }));
      }
      if (!data.pictures) toast.warning("No product pictures found in the Stock list");
      else toast.success(`${data.added} pictures added` + (data.sharpened ? `, ${data.sharpened} made sharper` : "")
        + (data.kept ? `, ${data.kept} kept as they are` : "")
        + (data.unmatched ? `, ${data.unmatched} didn't match an item` : ""));
    } catch (e) { toast.error(formatApiError(e.response?.data?.detail) || "Couldn't add the pictures"); }
    finally { setBusy(""); }
  };

  // Walk-ins already in the CRM whose phone is on the Navaki sheet get "referred by Navaki" (Analytics → Walk-ins).
  const tagNavaki = async () => {
    setBusy("navaki");
    try {
      let data;
      if (source === "upload") {
        const fd = new FormData();
        files.forEach((f) => fd.append("files", f));
        ({ data } = await api.post("/admin/go-live/tag-navaki", fd, { timeout: 300000 }));
      } else {
        ({ data } = await api.post("/admin/go-live/sharepoint/tag-navaki", {}, { timeout: 300000 }));
      }
      toast.success(`${data.tagged} walk-in${data.tagged === 1 ? "" : "s"} tagged as referred by Navaki`
        + (data.already ? `, ${data.already} already tagged` : ""));
    } catch (e) { toast.error(formatApiError(e.response?.data?.detail) || "Couldn't tag the Navaki walk-ins"); }
    finally { setBusy(""); }
  };

  const willClear = preview ? Object.entries(preview.will_clear || {}) : [];
  const clearTotal = willClear.reduce((a, [, n]) => a + n, 0);

  return (
    <div className="flex flex-col min-h-full">
      <Topbar title="Go-live data" subtitle="Replace test data with the business's own records" />
      <div className="p-4 md:p-6 max-w-5xl w-full space-y-4">
        <section className="bg-[var(--surface)] border border-[var(--border-light)] rounded-2xl p-4 space-y-3">
          <h2 className="font-heading font-semibold">1. Choose the spreadsheets and preview</h2>
          <div className="flex gap-2 text-sm" role="tablist">
            {[["upload", "Upload from this device"], ["sharepoint", "From SharePoint folder"]].map(([k, label]) => (
              <button key={k} type="button" role="tab" aria-selected={source === k} onClick={() => setSource(k)}
                      data-testid={`golive-source-${k}`}
                      className={`px-3 py-1.5 rounded-lg border ${source === k ? "border-[var(--brand)] bg-[var(--brand-soft)] font-medium" : "border-[var(--border)]"}`}>
                {label}
              </button>
            ))}
          </div>
          {source === "upload" ? <FilePicker files={files} setFiles={setFiles} /> : (
            <div className="rounded-xl border border-[var(--border)] p-4 text-sm space-y-1" data-testid="golive-sharepoint">
              {!sp ? <span className="text-[var(--ink-3)]">Looking in SharePoint…</span> : sp.error ? (
                <span className="text-[var(--danger)]">{sp.error}</span>
              ) : (
                <>
                  <div>Folder: <b>{sp.folder}</b></div>
                  {sp.files.length === 0
                    ? <div className="text-[var(--ink-3)]">No .xlsx files there yet. Put the workbooks in that folder, then refresh.</div>
                    : sp.files.map((f) => (
                        <label key={f.name} className="flex items-center gap-1.5 cursor-pointer">
                          <input type="checkbox" checked={spSelected.has(f.name)} onChange={() => toggleSp(f.name)}
                                 data-testid={`golive-sp-file-${f.name}`} />
                          <FileSpreadsheet size={12} /> {f.name}
                        </label>
                      ))}
                  {sp.files.length > 0 && (
                    <div className="text-xs text-[var(--ink-3)]">
                      Only ticked files are read. Loading still replaces every kind of business record this screen
                      lists below — including kinds a ticked-off file would have covered — so untick a file only
                      when you mean for its data to be left out of the load, not just skipped for now.
                    </div>
                  )}
                </>
              )}
              <button type="button" className="btn-ghost text-xs mt-1" onClick={loadSp}>Refresh</button>
            </div>
          )}
          <label className="flex items-center gap-2 text-sm">
            <input type="checkbox" checked={includeHr} onChange={(e) => setIncludeHr(e.target.checked)} data-testid="golive-include-hr" />
            Also clear staff attendance, leave and payroll records
          </label>
          <button type="button" className="btn-primary text-sm disabled:opacity-60" disabled={!ready || !!busy}
                  onClick={doPreview} data-testid="golive-preview">
            {busy === "preview" ? <Loader2 size={14} className="animate-spin" /> : <FileSpreadsheet size={14} />} Preview
          </button>
        </section>

        {preview && (
          <section className="bg-[var(--surface)] border border-[var(--border-light)] rounded-2xl p-4 space-y-4" data-testid="golive-preview-result">
            <h2 className="font-heading font-semibold">2. Check what will load</h2>
            <div className="grid grid-cols-2 md:grid-cols-3 gap-2">
              {Object.entries(preview.counts).map(([k, n]) => (
                <div key={k} className="rounded-lg bg-[var(--surface-2)] p-2">
                  <div className="text-lg font-semibold">{n}</div>
                  <div className="text-xs text-[var(--ink-3)]">{LABELS[k] || k}</div>
                </div>
              ))}
            </div>
            {preview.office?.gstin && (
              <p className="text-sm">Company details for invoices: <b>{preview.office.name}</b>, {preview.office.address} · GSTIN {preview.office.gstin}</p>
            )}
            {(preview.warnings || []).map((w) => (
              <p key={w} className="text-sm text-[var(--danger)] flex items-center gap-1"><AlertTriangle size={14} /> {w}</p>
            ))}
            <ReportTable report={preview.report} />
            {preview.sheets_ignored?.length > 0 && (
              <p className="text-xs text-[var(--ink-3)]">Not used: {preview.sheets_ignored.join(", ")}</p>
            )}

            <div className="rounded-xl border border-[var(--danger)] p-3 space-y-2">
              <h3 className="font-semibold text-sm flex items-center gap-1 text-[var(--danger)]"><AlertTriangle size={14} /> 3. Replace the data</h3>
              <p className="text-sm">
                {clearTotal
                  ? `${clearTotal} existing records will be archived and removed: ${willClear.map(([k, n]) => `${n} ${k.replace(/_/g, " ")}`).join(", ")}.`
                  : "There is no existing business data to remove."}
                {" "}Users, roles, settings, workflows and flows stay. You can undo this below.
              </p>
              {preview.stock_check?.shrinks && (
                <div className="rounded-lg bg-[var(--danger-soft,#fef2f2)] p-2.5 text-sm space-y-1.5" data-testid="golive-stock-warning">
                  <p className="font-semibold flex items-center gap-1 text-[var(--danger)]"><AlertTriangle size={14} />
                    These workbooks have {preview.stock_check.incoming} stock items; the CRM has {preview.stock_check.current} now.</p>
                  <p>Loading replaces the whole stock list, pictures included, with what is in these files. To keep the stock,
                    add the Receipts &amp; Payments book (Stock list) or the MIS (Closing Stock).</p>
                  <label className="flex items-center gap-2"><input type="checkbox" checked={replaceStock}
                    onChange={(e) => setReplaceStock(e.target.checked)} data-testid="golive-replace-stock" /> Replace the stock too</label>
                </div>
              )}
              <div className="flex flex-wrap gap-2 items-center">
                <input value={confirm} onChange={(e) => setConfirm(e.target.value)} placeholder={`Type ${preview.confirm_phrase}`}
                       className="px-2.5 py-1.5 rounded-lg border border-[var(--border)] text-sm w-56" data-testid="golive-confirm" />
                <button type="button" className="btn-primary text-sm disabled:opacity-60" data-testid="golive-load"
                        disabled={confirm.trim().toUpperCase() !== preview.confirm_phrase || !!busy
                          || (preview.stock_check?.shrinks && !replaceStock)} onClick={doLoad}>
                  {busy === "load" ? <Loader2 size={14} className="animate-spin" /> : <Upload size={14} />} Delete and load
                </button>
              </div>
            </div>
          </section>
        )}

        {result && (
          <section className="bg-[var(--surface)] border border-[var(--border-light)] rounded-2xl p-4 space-y-2" data-testid="golive-done">
            <h2 className="font-heading font-semibold flex items-center gap-1 text-[var(--success,#15803d)]"><CheckCircle2 size={16} /> Loaded</h2>
            <p className="text-sm">
              {Object.entries(result.loaded).map(([k, n]) => `${n} ${LABELS[k] || k}`).join(" · ")}
            </p>
            <p className="text-xs text-[var(--ink-3)]">
              Archived {Object.values(result.archived).reduce((a, n) => a + n, 0)} old records.
              {result.office?.gstin ? ` Office details set to ${result.office.name}, GSTIN ${result.office.gstin}.` : ""}
            </p>
          </section>
        )}

        <section className="bg-[var(--surface)] border border-[var(--border-light)] rounded-2xl p-4 space-y-2">
          <h2 className="font-heading font-semibold">Product pictures</h2>
          <p className="text-sm text-[var(--ink-3)]">
            Copies the pictures from the Stock list (the PICTURE column of the Receipts &amp; Payments book) onto the stock already
            loaded, using the source chosen in step 1. Nothing else changes, and items that already have a picture keep it.
            <b> Reload sharper pictures</b> re-reads them at full quality (cleaned up, up to 1000 px) and replaces only the
            old blurry copies (under 400 px); pictures added on the Stock screen are kept.
          </p>
          <button type="button" className="btn-ghost text-sm disabled:opacity-60" onClick={() => addPictures(false)}
                  disabled={!ready || !!busy} data-testid="golive-pictures">
            {busy === "pictures" ? <Loader2 size={14} className="animate-spin" /> : <ImageIcon size={14} />} Add product pictures
          </button>
          <button type="button" className="btn-ghost text-sm disabled:opacity-60 ml-2" onClick={() => addPictures(true)}
                  disabled={!ready || !!busy} data-testid="golive-pictures-sharpen"
                  title="Re-read the Stock list's pictures at full quality and replace only the old blurry copies">
            {busy === "sharpen" ? <Loader2 size={14} className="animate-spin" /> : <ImageIcon size={14} />} Reload sharper pictures
          </button>
        </section>

        <section className="bg-[var(--surface)] border border-[var(--border-light)] rounded-2xl p-4 space-y-2">
          <h2 className="font-heading font-semibold">Navaki walk-ins</h2>
          <p className="text-sm text-[var(--ink-3)]">
            People on the Navaki referral sheet who were already in the visitor book are walk-ins, not new leads. This tags those
            walk-ins as referred by Navaki so Analytics → Walk-ins counts them. It reads the Enquiry book chosen above and changes
            nothing else.
          </p>
          <button type="button" className="btn-ghost text-sm disabled:opacity-60" onClick={tagNavaki}
                  disabled={!ready || !!busy} data-testid="golive-tag-navaki">
            {busy === "navaki" ? <Loader2 size={14} className="animate-spin" /> : <Tag size={14} />} Tag Navaki walk-ins
          </button>
        </section>

        <section className="bg-[var(--surface)] border border-[var(--border-light)] rounded-2xl p-4 space-y-2">
          <h2 className="font-heading font-semibold">Follow-up flows</h2>
          <p className="text-sm text-[var(--ink-3)]">
            Adds MADIO's follow-up automations: call back new visitors, first call to new leads, quotation follow-ups at 3 and 7 days,
            stalled negotiations, collecting balances after delivery, raising the vendor PO on a new order, long-running projects.
            They apply to records that change from now on, so loading old data doesn't create a flood of tasks. Edit them under Flows.
          </p>
          <button type="button" className="btn-ghost text-sm" onClick={starterFlows} disabled={!!busy} data-testid="golive-flows">
            <Zap size={14} /> Add starter flows
          </button>
        </section>

        {resets.length > 0 && (
          <section className="bg-[var(--surface)] border border-[var(--border-light)] rounded-2xl p-4">
            <h2 className="font-heading font-semibold mb-2">Previous loads</h2>
            <table className="w-full text-sm">
              <tbody>
                {resets.map((r) => (
                  <tr key={r.id} className="border-t border-[var(--border-light)]">
                    <td className="py-1.5 pr-3 whitespace-nowrap">{fmtDateTime(r.at)}</td>
                    <td className="pr-3">{r.by_user}</td>
                    <td className="pr-3 text-xs text-[var(--ink-3)]">
                      loaded {Object.values(r.loaded || {}).reduce((a, n) => a + n, 0)} · archived {Object.values(r.archived || {}).reduce((a, n) => a + n, 0)}
                    </td>
                    <td className="pr-3 text-xs">{r.status === "restored" ? `undone ${fmtDateTime(r.restored_at)}` : r.status}</td>
                    <td className="text-right whitespace-nowrap">
                      {r.status !== "restored" && (r.archived?.inventory || 0) > 0 && (
                        <button type="button" className="btn-ghost text-xs mr-1" onClick={() => restoreStock(r)} disabled={!!busy}
                                title="Put back only the stock items, their pictures and stock history this load archived"
                                data-testid={`golive-restore-stock-${r.id}`}>
                          {busy === `stock-${r.id}` ? <Loader2 size={12} className="animate-spin" /> : <PackageCheck size={12} />}
                          {r.stock_restored_at ? " Stock restored · check again" : ` Restore stock (${r.archived.inventory})`}
                        </button>
                      )}
                      {r.status !== "restored" && (
                        <button type="button" className="btn-ghost text-xs" onClick={() => undo(r)} disabled={!!busy}
                                title="Not a safe preview: removes everything loaded or added since this load, then brings the archived data back">
                          <Undo2 size={12} /> Undo
                        </button>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </section>
        )}
      </div>
    </div>
  );
}
