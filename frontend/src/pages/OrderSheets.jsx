// MAP order sheets (docs/ORDER_SHEETS.md): the team's material order to a vendor, typed like their Excel sheet.
// /purchase-orders/sheets lists them; /purchase-orders/sheets/new and /purchase-orders/sheets/:id open the grid.
// Saving writes each row onto the purchase order named in its PO no cell (blank: one new Draft PO).
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import Topbar from "@/components/Topbar";
import StageBadge from "@/components/StageBadge";
import api, { formatApiError } from "@/lib/api";
import { useAuth } from "@/context/AuthContext";
import { fmtDate, todayIST } from "@/lib/format";
import { downloadFile } from "@/lib/pdf";
import {
  SHEET_COLUMNS, blankRow, isBlank, moveCell, parseClipboard, pasteInto, duplicateRow, insertRow, deleteRow, rowsForSave, printHtml,
} from "@/lib/orderSheetGrid";
import { ArrowLeft, Copy, FileSpreadsheet, Loader2, Plus, Printer, Save, Send, Trash2, ListPlus, Upload } from "lucide-react";
import { toast } from "sonner";

const ORANGE = "#F79646";
const field = "px-3 py-2 rounded-lg bg-[var(--surface)] border border-[var(--border)] text-sm outline-none focus:border-[var(--brand)]";
const DEFAULT_NOTE = "Please Send Stainer Seperately";

export default function OrderSheets() {
  const { id } = useParams();
  return id ? <SheetEditor sheetId={id} /> : <SheetList />;
}

function SheetList() {
  const nav = useNavigate();
  const { canDo } = useAuth();
  const [rows, setRows] = useState(null);
  useEffect(() => {
    api.get("/order-sheets", { skipCache: true }).then(({ data }) => setRows(data))
      .catch((e) => { setRows([]); toast.error(formatApiError(e?.response?.data?.detail)); });
  }, []);
  return (
    <div>
      <Topbar title="Order sheets" subtitle="Material orders typed like the Excel sheet"
        onAdd={canDo("inventory", "create") ? () => nav("/purchase-orders/sheets/new") : undefined} addLabel="New order sheet" />
      <div className="p-6" data-testid="order-sheets-page">
        <Link to="/purchase-orders" className="inline-flex items-center gap-1 text-sm text-[var(--ink-3)] mb-3"><ArrowLeft size={14} />Purchase orders</Link>
        <div className="bg-[var(--surface)] border border-blue-100/80 rounded-2xl overflow-x-auto">
          <table className="w-full text-sm">
            <thead className="bg-[var(--surface-2)]">
              <tr className="text-[11px] uppercase tracking-wider text-[var(--ink-3)]">
                {["Sheet", "Date", "Vendor", "Rows", "Purchase orders", "Status"].map((h) => (
                  <th key={h} className="text-left font-semibold px-4 py-2.5">{h}</th>))}
              </tr>
            </thead>
            <tbody>
              {rows === null && <tr><td colSpan={6} className="px-4 py-6 text-center text-[var(--ink-3)]">Loading…</td></tr>}
              {rows?.length === 0 && <tr><td colSpan={6} className="px-4 py-6 text-center text-[var(--ink-3)]">No order sheets yet.</td></tr>}
              {rows?.map((s) => (
                <tr key={s.id} className="border-t border-[var(--border)] hover:bg-[var(--surface-2)] cursor-pointer"
                  onClick={() => nav(`/purchase-orders/sheets/${s.id}`)} data-testid={`order-sheet-row-${s.id}`}>
                  <td className="px-4 py-2.5 font-medium">{s.sheet_no}</td>
                  <td className="px-4 py-2.5">{fmtDate(s.date)}</td>
                  <td className="px-4 py-2.5">{s.vendor_name}</td>
                  <td className="px-4 py-2.5">{s.row_count}</td>
                  <td className="px-4 py-2.5 text-red-600 font-semibold">{(s.po_nos || []).join(", ")}</td>
                  <td className="px-4 py-2.5"><StageBadge stage={s.status} /></td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  );
}

function SheetEditor({ sheetId }) {
  const nav = useNavigate();
  const { canDo } = useAuth();
  const isNew = sheetId === "new";
  const [sheet, setSheet] = useState(isNew ? { date: todayIST(), division: "MAP", note: DEFAULT_NOTE, status: "Draft" } : null);
  const [rows, setRows] = useState(() => [blankRow(), blankRow(), blankRow()]);
  const [vendors, setVendors] = useState([]);
  const [pos, setPos] = useState([]);
  const [sel, setSel] = useState({ r: 0, c: 0 });
  const [editing, setEditing] = useState(null);         // { r, c, value }
  const [busy, setBusy] = useState("");
  const [dirty, setDirty] = useState(false);
  const gridRef = useRef(null);
  const fileRef = useRef(null);
  const canEdit = canDo("inventory", isNew ? "create" : "edit");

  const load = useCallback((data) => {
    setSheet(data);
    setRows([...(data.rows || []).map((r) => ({ ...r })), blankRow()]);
    setDirty(false);
  }, []);

  useEffect(() => {
    api.get("/vendors").then(({ data }) => setVendors(data || [])).catch(() => setVendors([]));
    api.get("/purchase-orders").then(({ data }) => setPos(data || [])).catch(() => setPos([]));
    if (!isNew) {
      api.get(`/order-sheets/${sheetId}`, { skipCache: true }).then(({ data }) => load(data))
        .catch((e) => { toast.error(formatApiError(e?.response?.data?.detail)); nav("/purchase-orders/sheets"); });
    }
  }, [isNew, sheetId, load, nav]);

  // PO numbers this vendor's rows can go on: its Draft and Issued orders.
  const poChoices = useMemo(() => pos.filter((p) => p.vendor_id === sheet?.vendor_id && ["Draft", "Issued"].includes(p.status))
    .map((p) => p.po_no).filter(Boolean), [pos, sheet?.vendor_id]);

  const setCell = (r, c, value) => {
    setRows((cur) => cur.map((row, i) => (i === r ? { ...row, [SHEET_COLUMNS[c].key]: value } : row)));
    setDirty(true);
  };
  const change = (next) => { setRows(next); setDirty(true); };
  const setHead = (patch) => { setSheet((s) => ({ ...s, ...patch })); setDirty(true); };

  const focusGrid = () => setTimeout(() => gridRef.current?.focus(), 0);
  const commitMove = (m) => (m === "ShiftTab" ? go("Tab", true) : go(m));
  const commit = (move) => {
    if (!editing) return;
    setCell(editing.r, editing.c, editing.value);
    setEditing(null);
    if (move) commitMove(move);
    focusGrid();
  };
  const go = (key, shift = false) => {
    const next = moveCell(sel, key, rows.length, SHEET_COLUMNS.length, shift);
    if (next.grow) setRows((cur) => [...cur, blankRow()]);
    setSel({ r: next.r, c: next.c });
  };
  const startEdit = (value) => {
    if (!canEdit) return;
    const key = SHEET_COLUMNS[sel.c].key;
    setEditing({ ...sel, value: value ?? String(rows[sel.r]?.[key] || "") });
  };

  const onGridKey = (e) => {
    if (editing) return;
    const k = e.key;
    if (["ArrowUp", "ArrowDown", "ArrowLeft", "ArrowRight", "Tab"].includes(k)) { e.preventDefault(); go(k, e.shiftKey); return; }
    if (k === "Enter" || k === "F2") { e.preventDefault(); startEdit(); return; }
    if ((k === "Delete" || k === "Backspace") && canEdit) { e.preventDefault(); setCell(sel.r, sel.c, ""); return; }
    if ((e.ctrlKey || e.metaKey) && k.toLowerCase() === "d" && canEdit) { e.preventDefault(); change(duplicateRow(rows, sel.r)); return; }
    if (k.length === 1 && !e.ctrlKey && !e.metaKey && !e.altKey) { e.preventDefault(); startEdit(k); }
  };
  const onEditKey = (e) => {
    if (e.key === "Escape") { e.preventDefault(); setEditing(null); focusGrid(); return; }
    if (e.key === "Enter" && e.altKey) {                       // Alt+Enter: a new line inside the cell, as in Excel
      e.preventDefault();
      const t = e.target;
      const v = `${t.value.slice(0, t.selectionStart)}\n${t.value.slice(t.selectionEnd)}`;
      const at = t.selectionStart + 1;
      setEditing((ed) => ({ ...ed, value: v }));
      setTimeout(() => { t.selectionStart = at; t.selectionEnd = at; }, 0);
      return;
    }
    if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); commit("Enter"); return; }
    if (e.key === "Tab") { e.preventDefault(); commit(e.shiftKey ? "ShiftTab" : "Tab"); }
  };

  const onPaste = (e) => {
    if (editing || !canEdit) return;
    const block = parseClipboard(e.clipboardData?.getData("text/plain"));
    if (!block.length) return;
    e.preventDefault();
    const next = pasteInto(rows, sel, block);
    change(isBlank(next[next.length - 1]) ? next : [...next, blankRow()]);
    toast.success(`Pasted ${block.length} row${block.length === 1 ? "" : "s"}`);
  };

  // An order typed in Excel: its rows go under the ones already on the sheet, to check and save.
  const readExcel = async (file) => {
    if (!file) return;
    setBusy("read");
    try {
      const form = new FormData();
      form.append("file", file);
      const { data } = await api.post("/order-sheets/read", form, { timeout: 120000 });
      const kept = rows.filter((r) => !isBlank(r));
      change([...kept, ...data.rows.map((r) => ({ ...blankRow(), finish: r.finish || "", colour: r.colour || "",
        materials_text: r.materials_text || "", po_no: r.po_no || "", remarks: r.remarks || "" })), blankRow()]);
      if (data.note && (!sheet.note || sheet.note === DEFAULT_NOTE)) setHead({ note: data.note });
      toast.success(`Read ${data.rows.length} row${data.rows.length === 1 ? "" : "s"} from ${file.name}. Check them and save.`);
    } catch (e) {
      toast.error(formatApiError(e?.response?.data?.detail) || "Couldn't read that file");
    } finally {
      setBusy("");
      if (fileRef.current) fileRef.current.value = "";
    }
  };

  const save = async (extra = {}) => {
    if (!sheet?.vendor_id) { toast.error("Pick the vendor this sheet goes to"); return null; }
    setBusy(extra.status === "Sent" ? "send" : "save");
    try {
      const body = { vendor_id: sheet.vendor_id, date: sheet.date, division: sheet.division, note: sheet.note,
        rows: rowsForSave(rows), ...extra };
      const { data } = isNew ? await api.post("/order-sheets", body)
        : await api.put(`/order-sheets/${sheetId}`, { ...body, updated_at: sheet.updated_at });
      load(data);
      const nos = [...new Set((data.rows || []).map((r) => r.po_no).filter(Boolean))];
      toast.success(nos.length ? `Saved. Rows are on ${nos.join(", ")}` : "Saved");
      api.get("/purchase-orders", { skipCache: true }).then(({ data: p }) => setPos(p || [])).catch(() => {});
      if (isNew) nav(`/purchase-orders/sheets/${data.id}`, { replace: true });
      return data;
    } catch (e) {
      toast.error(formatApiError(e?.response?.data?.detail));
      return null;
    } finally {
      setBusy("");
    }
  };

  const remove = async () => {
    if (!window.confirm("Delete this order sheet? Its rows come off their purchase orders, and a draft PO it raised is cancelled.")) return;
    setBusy("delete");
    try {
      await api.delete(`/order-sheets/${sheetId}`);
      toast.success("Order sheet deleted");
      nav("/purchase-orders/sheets");
    } catch (e) {
      toast.error(formatApiError(e?.response?.data?.detail));
    } finally {
      setBusy("");
    }
  };

  const print = () => {
    const w = window.open("", "_blank");
    if (!w) { toast.error("Allow pop-ups to print the sheet"); return; }
    w.document.write(printHtml({ ...sheet, vendor_name: vendors.find((v) => v.id === sheet?.vendor_id)?.name || sheet?.vendor_name }, rows));
    w.document.close();
    w.focus();
    setTimeout(() => w.print(), 300);
  };

  const excel = async () => {
    try {
      await downloadFile(`/order-sheets/${sheetId}/xlsx`, `Order sheet ${sheet?.sheet_no || ""}.xlsx`);
    } catch {
      toast.error("Could not make the Excel file");
    }
  };

  if (!sheet) return <div className="p-6 text-sm text-[var(--ink-3)]">Loading…</div>;
  const locked = !canEdit;

  return (
    <div>
      <Topbar title={isNew ? "New order sheet" : `Order sheet ${sheet.sheet_no || ""}`}
        subtitle={sheet.status === "Sent" ? `Sent${sheet.sent_by ? ` by ${sheet.sent_by}` : ""}` : "Draft"}
        actions={(
          <>
            {canEdit && (
              <>
                <input ref={fileRef} type="file" className="hidden" data-testid="sheet-upload-file"
                       accept=".xlsx,.xls,.csv,application/vnd.openxmlformats-officedocument.spreadsheetml.sheet,application/vnd.ms-excel,text/csv"
                       onChange={(e) => readExcel(e.target.files?.[0])} />
                <button type="button" className="btn-ghost text-sm" disabled={!!busy} onClick={() => fileRef.current?.click()}
                        title="Fill the sheet from an Excel file (Finish, Colour, Material Quantity, PO no; or Item, Qty, Unit)" data-testid="sheet-upload">
                  {busy === "read" ? <Loader2 size={15} className="animate-spin" /> : <Upload size={15} />}<span className="hidden sm:inline">Upload Excel</span>
                </button>
              </>
            )}
            {!isNew && <button type="button" className="btn-ghost text-sm" onClick={excel} data-testid="sheet-excel"><FileSpreadsheet size={15} /><span className="hidden sm:inline">Excel</span></button>}
            <button type="button" className="btn-ghost text-sm" onClick={print} data-testid="sheet-print"><Printer size={15} /><span className="hidden sm:inline">Print</span></button>
            {canEdit && !isNew && sheet.status !== "Sent" && (
              <button type="button" className="btn-ghost text-sm" disabled={!!busy} onClick={() => save({ status: "Sent" })} data-testid="sheet-send">
                {busy === "send" ? <Loader2 size={15} className="animate-spin" /> : <Send size={15} />}<span className="hidden sm:inline">Mark as sent</span>
              </button>)}
            {canEdit && (
              <button type="button" className="btn-primary text-sm" disabled={!!busy} onClick={() => save()} data-testid="sheet-save">
                {busy === "save" ? <Loader2 size={15} className="animate-spin" /> : <Save size={15} />}Save{dirty ? " *" : ""}
              </button>)}
          </>
        )} />

      <div className="p-4 sm:p-6 space-y-4" data-testid="order-sheet-editor">
        <Link to="/purchase-orders/sheets" className="inline-flex items-center gap-1 text-sm text-[var(--ink-3)]"><ArrowLeft size={14} />Order sheets</Link>

        <div className="flex flex-wrap gap-3 items-end">
          <label className="text-xs text-[var(--ink-3)] flex flex-col gap-1">Vendor
            <select className={`${field} w-64`} value={sheet.vendor_id || ""} disabled={locked}
              onChange={(e) => setHead({ vendor_id: e.target.value })} data-testid="sheet-vendor">
              <option value="">Pick a vendor…</option>
              {vendors.map((v) => <option key={v.id} value={v.id}>{v.name}{v.code ? ` (${v.code})` : ""}</option>)}
            </select>
          </label>
          <label className="text-xs text-[var(--ink-3)] flex flex-col gap-1">Date
            <input type="date" className={field} value={sheet.date || ""} disabled={locked} onChange={(e) => setHead({ date: e.target.value })} />
          </label>
          <label className="text-xs text-[var(--ink-3)] flex flex-col gap-1">Division
            <input className={`${field} w-28`} value={sheet.division || ""} disabled={locked} onChange={(e) => setHead({ division: e.target.value })} />
          </label>
          {canEdit && (
            <div className="flex gap-2 ml-auto">
              <button type="button" className="btn-ghost text-sm" onClick={() => change(insertRow(rows, sel.r))} title="Insert a row above the selected one"><ListPlus size={15} />Insert row</button>
              <button type="button" className="btn-ghost text-sm" onClick={() => change(duplicateRow(rows, sel.r))} title="Copy the selected row (Ctrl+D)"><Copy size={15} />Duplicate</button>
              <button type="button" className="btn-ghost text-sm" onClick={() => { change(deleteRow(rows, sel.r)); setSel({ r: Math.max(0, Math.min(sel.r, rows.length - 2)), c: sel.c }); }} title="Delete the selected row"><Trash2 size={15} />Delete row</button>
            </div>
          )}
        </div>

        <datalist id="sheet-po-nos">{poChoices.map((n) => <option key={n} value={n} />)}</datalist>

        <div ref={gridRef} tabIndex={0} onKeyDown={onGridKey} onPaste={onPaste} data-testid="sheet-grid"
          className="overflow-x-auto rounded-lg border border-[#333] outline-none focus:ring-2 focus:ring-[var(--brand)] bg-white text-black">
          <table className="w-full text-sm border-collapse" style={{ tableLayout: "fixed", minWidth: 720 }}>
            <colgroup><col style={{ width: "6%" }} />{SHEET_COLUMNS.map((c) => <col key={c.key} style={{ width: c.width }} />)}</colgroup>
            <thead>
              <tr style={{ background: ORANGE }}>
                <th className="border border-[#333] px-2 py-2 font-bold">S no</th>
                {SHEET_COLUMNS.map((c) => <th key={c.key} className="border border-[#333] px-2 py-2 font-bold">{c.label}</th>)}
              </tr>
            </thead>
            <tbody>
              {rows.map((row, r) => (
                <tr key={row.id}>
                  <td className="border border-[#333] text-center px-2 py-1.5 text-gray-600">{r + 1}</td>
                  {SHEET_COLUMNS.map((col, c) => {
                    const on = sel.r === r && sel.c === c;
                    const isEditing = editing && editing.r === r && editing.c === c;
                    return (
                      <td key={col.key} data-testid={`cell-${r}-${col.key}`}
                        className={`border border-[#333] px-2 py-1.5 text-center align-middle whitespace-pre-wrap break-words ${col.key === "po_no" ? "text-red-600 font-bold" : ""} ${on ? "outline outline-2 -outline-offset-2 outline-[var(--brand)] bg-blue-50" : ""}`}
                        onMouseDown={() => { if (!isEditing) setSel({ r, c }); }}
                        onDoubleClick={() => { setSel({ r, c }); if (canEdit) setEditing({ r, c, value: String(row[col.key] || "") }); }}>
                        {isEditing ? (
                          col.key === "po_no" ? (
                            <input autoFocus list="sheet-po-nos" className="w-full text-center bg-white outline-none text-red-600 font-bold"
                              value={editing.value} onChange={(e) => setEditing({ ...editing, value: e.target.value })}
                              onKeyDown={onEditKey} onBlur={() => commit()} placeholder="blank = new PO" />
                          ) : (
                            <textarea autoFocus rows={Math.max(1, String(editing.value).split("\n").length)}
                              className="w-full resize-none text-center bg-white outline-none"
                              value={editing.value} onChange={(e) => setEditing({ ...editing, value: e.target.value })}
                              onKeyDown={onEditKey} onBlur={() => commit()} />
                          )
                        ) : (row[col.key] || (col.key === "po_no" && !row.po_no && row.finish ? <span className="text-gray-400 font-normal">new PO</span> : ""))}
                      </td>
                    );
                  })}
                </tr>
              ))}
            </tbody>
            <tfoot>
              <tr style={{ background: ORANGE }}>
                <td colSpan={SHEET_COLUMNS.length + 1} className="border border-[#333] px-2 py-2 font-bold text-center">
                  Note:{" "}
                  <input className="bg-transparent outline-none font-bold w-3/4 text-center placeholder-black/50" value={sheet.note || ""} disabled={locked}
                    placeholder="anything the vendor should know" onChange={(e) => setHead({ note: e.target.value })} data-testid="sheet-note" />
                </td>
              </tr>
            </tfoot>
          </table>
        </div>

        <div className="flex flex-wrap items-center gap-3 text-xs text-[var(--ink-3)]">
          {canEdit && <button type="button" className="btn-ghost text-sm" onClick={() => change([...rows, blankRow()])}><Plus size={15} />Add row</button>}
          <span>Type to fill a cell · Enter or F2 to edit · Alt+Enter for a new line · Tab and arrows to move · paste straight from Excel · leave PO no blank for a new purchase order</span>
          {canDo("inventory", "delete") && !isNew && (
            <button type="button" className="btn-ghost text-sm text-red-600 ml-auto" disabled={!!busy} onClick={remove} data-testid="sheet-delete">
              <Trash2 size={15} />Delete sheet
            </button>)}
        </div>
      </div>
    </div>
  );
}
