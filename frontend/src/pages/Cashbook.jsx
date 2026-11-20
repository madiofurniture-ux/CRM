import { useEffect, useMemo, useRef, useState } from "react";
import { useSearchParams } from "react-router-dom";
import QRCode from "qrcode";
import Topbar from "@/components/Topbar";
import KpiCard from "@/components/KpiCard";
import api, { formatApiError } from "@/lib/api";
import { shrinkImage } from "@/lib/image";
import { inrFull, fmtDate, todayIST } from "@/lib/format";
import { toast } from "sonner";
import { useAuth } from "@/context/AuthContext";
import { usePrivacyMode } from "@/context/PrivacyModeContext";
import CurrencyInput from "@/components/CurrencyInput";
import PettyCashStatement from "@/components/finance/PettyCashStatement";
import {
  Plus, ArrowDownCircle, ArrowUpCircle, Download, Trash2, X, Wallet,
  Check, Ban, Briefcase, Smartphone, FileText,
} from "lucide-react";

const CATEGORIES = ["Hardware", "Fuel", "Refreshments", "Transport", "Advances", "Other"];
const MODES = ["CASH", "UPI", "ONLINE"];
const IS_TOUCH_DEVICE = typeof window !== "undefined" && ("ontouchstart" in window || navigator.maxTouchPoints > 0);

// Standard UPI intent — pn is the tenant's own name per the literal spec, even
// though that puts the payer's name in the "paying to" slot most UPI apps
// show; tn omits the project segment when the wallet has none.
function buildUpiUri({ upiId, amount, tenantName, projectId, category }) {
  const tn = [projectId, category].filter(Boolean).join("-") || "Petty Cash";
  const params = new URLSearchParams({
    pa: upiId, pn: tenantName || "MADIO CRM", am: Number(amount || 0).toFixed(2), tn,
  });
  return `upi://pay?${params.toString()}`;
}

const emptyEntry = { amount: "", category: CATEGORIES[0], payment_mode: "CASH", remark: "", receipt_url: "", entry_person: "", custodian_upi_id: "", date: "", project_id: "" };
const emptyBook = { book_name: "", description: "", initial_balance: "", project_id: "", imprest_limit: "", strict_overdraft: false };

// Under privacy mode the server sends null for every ledger amount and wallet
// balance (see csv_engine.mask_cashbook*), so the figure is genuinely not in
// the browser — this is the redaction glyph, not the masking itself.
const HIDDEN = "••••••";
const money = (v) => (v == null ? HIDDEN : inrFull(v));

// Sum a masked-aware column: null once any input is masked, so a partial
// total can never be mistaken for a real one.
const sum = (rows, pick) => rows.reduce((a, r) => {
  const v = pick(r);
  return a == null || v == null ? null : a + v;
}, 0);

export default function Cashbook() {
  const { user, tenant } = useAuth();
  const { isOtherHidden, requestUnlock } = usePrivacyMode();
  const isAdmin = user?.role === "admin";
  const [searchParams] = useSearchParams();
  const [books, setBooks] = useState([]);
  const [projects, setProjects] = useState([]);
  // Preselect from ?book= (e.g. a "View Linked Wallet" deep-link from Project P&L).
  const [selectedId, setSelectedId] = useState(() => searchParams.get("book") || null);
  const [entries, setEntries] = useState([]);
  const [users, setUsers] = useState([]);
  const [showNewBook, setShowNewBook] = useState(false);
  const [bookForm, setBookForm] = useState(emptyBook);
  const [drawer, setDrawer] = useState(null); // "CASH_IN" | "CASH_OUT" | null
  const [entryForm, setEntryForm] = useState(emptyEntry);
  const [saving, setSaving] = useState(false);
  const [uploading, setUploading] = useState(false);
  const [categoryFilter, setCategoryFilter] = useState("All");
  const [projectFilter, setProjectFilter] = useState("All");
  const [pendingTotal, setPendingTotal] = useState(0);
  const [payReview, setPayReview] = useState(null); // pending entry under review, or null
  const [reviewUpiId, setReviewUpiId] = useState("");
  const [reviewUtr, setReviewUtr] = useState("");
  const [deciding, setDeciding] = useState(false);
  const [policy, setPolicy] = useState(null);       // money-request policy: categories + receipt limit
  const [showStatement, setShowStatement] = useState(false);
  const qrCanvasRef = useRef(null);

  const loadBooks = async () => {
    // skipCache: this refetches right after top-up/expense/approve/reject/
    // delete, whose POST/DELETE urls (/cashbook-entries/...) don't share a
    // cache-invalidation prefix with GET /cashbooks/... in lib/api.js's
    // resource-prefix cache — without this, the balance/status shown here
    // can lag up to CACHE_TTL_MS behind what the mutation actually did.
    const { data } = await api.get("/cashbooks", { skipCache: true, params: { mask_other: isOtherHidden } });
    setBooks(data);
    if (!selectedId && data.length) setSelectedId(data[0].id);
    // Pending-approval total across every wallet — small fan-out, fine at
    // this scale; add a dedicated aggregate endpoint if the list ever grows large.
    const perBook = await Promise.all(data.map((b) => api.get(`/cashbooks/${b.id}/entries`, { skipCache: true, params: { mask_other: isOtherHidden } }).then((r) => r.data).catch(() => [])));
    setPendingTotal(sum(perBook.flat().filter((e) => e.type === "CASH_OUT" && e.status === "Pending"), (e) => e.amount));
  };
  const loadEntries = (id) => { if (id) api.get(`/cashbooks/${id}/entries`, { skipCache: true, params: { mask_other: isOtherHidden } }).then((r) => setEntries(r.data)); };

  useEffect(() => {
    api.get("/users/directory").then(({ data }) => setUsers(data)).catch(() => setUsers([]));
    api.get("/projects").then(({ data }) => setProjects(data)).catch(() => setProjects([]));
    api.get("/finance/expense-policy").then(({ data }) => setPolicy(data)).catch(() => setPolicy(null));
  }, []); // eslint-disable-line
  // Amounts are masked server-side, so the payload itself changes with
  // privacy mode — refetch on unlock/relock rather than holding stale rows.
  useEffect(() => { loadBooks(); }, [isOtherHidden]); // eslint-disable-line
  useEffect(() => loadEntries(selectedId), [selectedId, isOtherHidden]); // eslint-disable-line

  // The company's own expense categories (Money Requests → Policy) when set, so wallet spends and the Tally ledger
  // mapping use the same list; the older fixed list otherwise.
  const categories = policy?.categories?.length ? policy.categories : CATEGORIES;
  const receiptLimit = Number(policy?.receipt_required_above ?? 500);
  const userName = (id) => users.find((u) => u.id === id)?.name || id;
  const projectLabel = (id) => projects.find((p) => p.id === id)?.project_no || projects.find((p) => p.id === id)?.customer || "";

  const book = books.find((b) => b.id === selectedId);
  const totals = useMemo(() => ({
    totalIn: sum(entries.filter((e) => e.type === "CASH_IN"), (e) => e.amount),
    totalOut: sum(entries.filter((e) => e.type === "CASH_OUT" && e.status !== "Rejected"), (e) => e.amount),
  }), [entries]);

  const visibleBooks = useMemo(() => (
    projectFilter === "All" ? books : books.filter((b) => (b.project_id || "") === projectFilter)
  ), [books, projectFilter]);

  const filteredEntries = useMemo(() => (
    categoryFilter === "All" ? entries : entries.filter((e) => (e.category || "") === categoryFilter)
  ), [entries, categoryFilter]);

  const headerStats = useMemo(() => ({
    totalFloat: sum(books, (b) => b.current_balance),
    activeProjectWallets: books.filter((b) => b.project_id && b.status === "ACTIVE").length,
  }), [books]);

  const createBook = async () => {
    if (!bookForm.book_name.trim() || saving) return;
    setSaving(true);
    try {
      const { data } = await api.post("/cashbooks", {
        book_name: bookForm.book_name, description: bookForm.description,
        initial_balance: parseFloat(bookForm.initial_balance) || 0, current_balance: 0,
        project_id: bookForm.project_id, imprest_limit: parseFloat(bookForm.imprest_limit) || 0,
        strict_overdraft: bookForm.strict_overdraft,
      });
      toast.success("Cashbook created");
      setShowNewBook(false); setBookForm(emptyBook);
      await loadBooks(); setSelectedId(data.id);
    } catch (e) { toast.error(formatApiError(e.response?.data?.detail)); }
    finally { setSaving(false); }
  };

  const openDrawer = (bookId, type, amount = "") => {
    setSelectedId(bookId);
    setEntryForm({ ...emptyEntry, category: categories[0], entry_person: user?.name || "", date: todayIST(), amount });
    setDrawer(type);
  };

  // Deep-links from Project P&L: ?book=<id>&openExpense=1 or &openTopUp=1.
  useEffect(() => {
    if (!selectedId) return;
    if (searchParams.get("openExpense") === "1") openDrawer(selectedId, "CASH_OUT");
    else if (searchParams.get("openTopUp") === "1") openDrawer(selectedId, "CASH_IN");
  }, []); // eslint-disable-line

  const uploadReceipt = async (file) => {
    if (!file) return;
    setUploading(true);
    try {
      const dataUrl = await shrinkImage(file);
      setEntryForm((f) => ({ ...f, receipt_url: dataUrl }));
    } catch { toast.error("Could not read that file — try a photo (JPG/PNG)"); }
    finally { setUploading(false); }
  };

  const saveEntry = async () => {
    const amount = parseFloat(entryForm.amount);
    if (!amount || amount <= 0) return toast.error("Enter an amount greater than zero");
    if (saving) return;
    setSaving(true);
    try {
      if (drawer === "CASH_IN") {
        await api.post(`/cashbooks/${selectedId}/top-up`, {
          amount, payment_mode: entryForm.payment_mode, remark: entryForm.remark, entry_person: entryForm.entry_person,
          date: entryForm.date,
        });
        toast.success("Top-up recorded");
      } else {
        await api.post(`/cashbooks/${selectedId}/expense`, {
          amount, category: entryForm.category, payment_mode: entryForm.payment_mode,
          remark: entryForm.remark, receipt_url: entryForm.receipt_url, entry_person: entryForm.entry_person,
          custodian_upi_id: entryForm.custodian_upi_id, date: entryForm.date, project_id: entryForm.project_id,
        });
        toast.success("Expense logged — awaiting approval");
      }
      setDrawer(null);
      await Promise.all([loadBooks(), loadEntries(selectedId)]);
    } catch (e) { toast.error(formatApiError(e.response?.data?.detail)); }
    finally { setSaving(false); }
  };

  const decideEntry = async (entry, approved, utrNumber = "") => {
    setDeciding(true);
    try {
      await api.post(`/cashbook-entries/${entry.id}/approve`, { approved, utr_number: utrNumber });
      toast.success(approved ? "Expense approved" : "Expense rejected");
      setPayReview(null);
      await Promise.all([loadBooks(), loadEntries(selectedId)]);
    } catch (e) { toast.error(formatApiError(e.response?.data?.detail)); }
    finally { setDeciding(false); }
  };

  const openPayReview = (entry) => {
    setReviewUpiId(entry.custodian_upi_id || "");
    setReviewUtr("");
    setPayReview(entry);
  };

  const upiUri = payReview ? buildUpiUri({
    upiId: reviewUpiId, amount: payReview.amount,
    tenantName: tenant?.display_name || tenant?.short_name,
    projectId: projectLabel(book?.project_id), category: payReview.category,
  }) : "";
  const upiIdValid = /^[\w.\-]+@[\w.\-]+$/.test(reviewUpiId.trim());
  // A masked amount is null, and buildUpiUri would quietly turn that into a
  // ₹0.00 payment request. No figure, no pay button — unlock first.
  const canPay = upiIdValid && payReview?.amount != null;

  useEffect(() => {
    if (!payReview || IS_TOUCH_DEVICE || !canPay || !qrCanvasRef.current) return;
    QRCode.toCanvas(qrCanvasRef.current, upiUri, { width: 180, margin: 1 }).catch(() => {});
  }, [payReview, upiUri, canPay]);

  const payViaUpi = () => {
    if (!canPay) return;
    if (IS_TOUCH_DEVICE) window.location.href = upiUri;
  };

  const removeEntry = async (entry) => {
    if (!window.confirm(`Delete this ${entry.type === "CASH_IN" ? "cash in" : "cash out"} entry of ${money(entry.amount)}? This reverses the book balance.`)) return;
    try {
      const { data } = await api.delete(`/cashbook-entries/${entry.id}`);
      if (data?.tally_warning) toast.warning(data.tally_warning, { duration: 10000 });
      else toast.success("Entry deleted, balance reversed");
      await Promise.all([loadBooks(), loadEntries(selectedId)]);
    } catch (e) { toast.error(formatApiError(e.response?.data?.detail)); }
  };

  const downloadReport = async () => {
    // Honours privacy mode: an export that ignored it would be a one-click
    // bypass of the on-screen mask (same reason as the P&L export).
    const { data } = await api.get("/cashbook-entries/export.csv", { skipCache: true, responseType: "blob", params: { mask_other: isOtherHidden } });
    const blob = new Blob([data], { type: "text/csv;charset=utf-8" });
    const a = document.createElement("a");
    a.href = URL.createObjectURL(blob);
    a.download = `cashbook_entries_${todayIST()}.csv`;
    a.click();
    URL.revokeObjectURL(a.href);
  };

  return (
    <>
      <Topbar title="Petty Cash & Cashbooks" subtitle={book ? book.book_name : "Select a wallet"}
        actions={(
          <span className="flex gap-2">
            <button onClick={() => setShowStatement((v) => !v)} className="btn-ghost" data-testid="toggle-statement" aria-pressed={showStatement}>
              <FileText size={14} /> Statement
            </button>
            <button onClick={downloadReport} className="btn-ghost"><Download size={14} /> Export CSV</button>
          </span>
        )} />
      <div className="p-6 space-y-6" data-testid="cashbook-page">
        <div className="grid grid-cols-1 sm:grid-cols-3 gap-4">
          <KpiCard label="Total Cash in Float" value={money(headerStats.totalFloat)} icon={Wallet}
            hint={isOtherHidden ? <button onClick={requestUnlock} className="text-blue-600 underline">Unlock amounts</button> : null} />
          <KpiCard label="Active Project Wallets" value={headerStats.activeProjectWallets} icon={Briefcase} accent="moss" />
          <KpiCard label="Pending Approval" value={money(pendingTotal)} accent="danger" icon={ArrowUpCircle} />
        </div>

        {showStatement && <PettyCashStatement maskOther={isOtherHidden} onTopUp={(id, amt) => openDrawer(id, "CASH_IN", amt)} />}

        <div className="flex flex-wrap items-center gap-2">
          <select value={projectFilter} onChange={(e) => setProjectFilter(e.target.value)}
            className="px-3 py-2 rounded-lg bg-[var(--surface)] border border-[var(--border)] text-sm">
            <option value="All">All projects</option>
            {projects.map((p) => <option key={p.id} value={p.id}>{p.project_no || p.customer}</option>)}
          </select>
          <button onClick={() => setShowNewBook(true)} className="btn-ghost" data-testid="new-cashbook"><Plus size={14} /> New Wallet</button>
        </div>

        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-4">
          {visibleBooks.map((b) => {
            const pct = b.imprest_limit > 0 && b.current_balance != null
              ? Math.min(100, Math.max(0, (b.current_balance / b.imprest_limit) * 100)) : null;
            return (
              <button key={b.id} onClick={() => setSelectedId(b.id)} data-testid={`cashbook-tab-${b.id}`}
                className={`text-left p-4 rounded-xl border transition-colors ${selectedId === b.id ? "border-[var(--brand)] bg-[var(--brand-soft)]" : "border-[var(--border)] bg-[var(--surface)]"}`}>
                <div className="flex items-center justify-between gap-2 mb-1">
                  <div className="font-heading font-semibold text-sm flex items-center gap-1.5"><Wallet size={14} />{b.book_name}</div>
                  {b.project_id && (
                    <span className="text-[10px] px-1.5 py-0.5 rounded bg-[var(--surface-2)] text-[var(--ink-2)] shrink-0">{projectLabel(b.project_id)}</span>
                  )}
                </div>
                <div className="font-mono text-lg font-semibold mb-1">{money(b.current_balance)}</div>
                {pct != null && (
                  <div className="h-1.5 rounded-full bg-[var(--surface-2)] overflow-hidden mb-1">
                    <div className={`h-full ${pct >= 90 ? "bg-[var(--danger)]" : "bg-[var(--brand)]"}`} style={{ width: `${pct}%` }} />
                  </div>
                )}
                <div className="text-xs text-[var(--ink-3)] mb-2">
                  {(b.assigned_users || []).map(userName).join(", ") || "No custodian"}
                </div>
                {b.imprest_limit > 0 && b.current_balance != null && b.current_balance < b.imprest_limit && !b.tally_ledger && (
                  <button type="button" onClick={(e) => { e.stopPropagation(); openDrawer(b.id, "CASH_IN", Math.round((b.imprest_limit - b.current_balance) * 100) / 100); }}
                    className="text-[11px] text-[var(--brand)] underline mb-1.5" data-testid={`top-up-to-limit-${b.id}`}>
                    Top up to limit (+{inrFull(b.imprest_limit - b.current_balance)})
                  </button>
                )}
                <div className="flex gap-1.5">
                  <button onClick={(e) => { e.stopPropagation(); openDrawer(b.id, "CASH_IN"); }}
                    className="flex-1 text-xs py-1.5 rounded-lg border border-[var(--border)] hover:bg-[var(--surface-hover)]">Top Up</button>
                  <button onClick={(e) => { e.stopPropagation(); openDrawer(b.id, "CASH_OUT"); }}
                    className="flex-1 text-xs py-1.5 rounded-lg border border-[var(--danger)] text-[var(--danger)] hover:bg-[var(--danger-soft)]">Log Expense</button>
                </div>
              </button>
            );
          })}
          {visibleBooks.length === 0 && (
            <div className="col-span-full text-sm text-[var(--ink-3)] py-8 text-center">No wallets yet — create one to start tracking petty cash.</div>
          )}
        </div>

        {book && (
          <>
            <div className="grid grid-cols-2 gap-4">
              <KpiCard label="Total In" value={money(totals.totalIn)} accent="moss" icon={ArrowDownCircle} />
              <KpiCard label="Total Out" value={money(totals.totalOut)} accent="danger" icon={ArrowUpCircle} />
            </div>

            <div className="flex flex-wrap gap-2">
              <select value={categoryFilter} onChange={(e) => setCategoryFilter(e.target.value)}
                className="px-3 py-2 rounded-lg bg-[var(--surface)] border border-[var(--border)] text-sm">
                <option value="All">All categories</option>
                {categories.map((c) => <option key={c}>{c}</option>)}
              </select>
            </div>

            <div className="bg-[var(--surface)] border border-blue-100/80 rounded-2xl overflow-hidden">
              <div className="overflow-x-auto">
                <table className="w-full text-sm">
                  <thead className="bg-[var(--surface-2)]">
                    <tr className="text-[11px] uppercase tracking-wider text-[var(--ink-3)]">
                      <th className="text-left font-semibold px-4 py-2.5">Date</th>
                      <th className="text-left font-semibold px-4 py-2.5">Category</th>
                      <th className="text-left font-semibold px-4 py-2.5">Mode</th>
                      <th className="text-left font-semibold px-4 py-2.5">Remark</th>
                      <th className="text-left font-semibold px-4 py-2.5">By</th>
                      <th className="text-left font-semibold px-4 py-2.5">Status</th>
                      <th className="text-right font-semibold px-4 py-2.5">Amount</th>
                      <th className="px-4 py-2.5" />
                    </tr>
                  </thead>
                  <tbody>
                    {filteredEntries.map((e) => (
                      <tr key={e.id} className="border-t border-[var(--border-light)]" data-testid={`entry-${e.id}`}>
                        <td className="px-4 py-3 text-[var(--ink-2)]">{fmtDate(e.date || e.created_at)}</td>
                        <td className="px-4 py-3">
                          {e.category || "—"}
                          {e.pnl_exclude && (
                            <span className="ml-1.5 text-[10px] px-1.5 py-0.5 rounded font-semibold uppercase bg-[var(--surface-2)] text-[var(--ink-3)]"
                                  title="A transfer between wallets, or a vendor payment already counted through its purchase order — not counted again in Profit & Loss">
                              Not in P&L
                            </span>
                          )}
                          {e.receipt_missing && (
                            <span className="ml-1.5 text-[10px] px-1.5 py-0.5 rounded font-semibold uppercase bg-amber-100 text-amber-800" title="No receipt photo for an amount at or above the receipt limit">
                              No receipt
                            </span>
                          )}
                          {e.tally_push?.status && (
                            <span className={`ml-1.5 text-[10px] px-1.5 py-0.5 rounded font-semibold uppercase ${e.tally_push.status === "sent" ? "bg-emerald-50 text-emerald-700" : e.tally_push.status === "failed" ? "bg-[var(--danger-soft)] text-[var(--danger)]" : "bg-blue-50 text-blue-700"}`}
                              title={e.tally_push.message || ""}>
                              {e.tally_push.status === "sent" ? "In Tally" : `Tally: ${e.tally_push.status}`}
                            </span>
                          )}
                        </td>
                        <td className="px-4 py-3 text-[var(--ink-2)]">{e.payment_mode}</td>
                        <td className="px-4 py-3 text-[var(--ink-2)] max-w-[220px] truncate">{e.remark || "—"}</td>
                        <td className="px-4 py-3 text-[var(--ink-2)]">{e.entry_person || "—"}</td>
                        <td className="px-4 py-3">
                          <span className={`text-[10px] px-1.5 py-0.5 rounded font-semibold uppercase ${
                            e.status === "Pending" ? "bg-amber-100 text-amber-700"
                              : e.status === "Rejected" ? "bg-[var(--danger-soft)] text-[var(--danger)]"
                              : "bg-emerald-100 text-emerald-700"}`}>{e.status || "Approved"}</span>
                        </td>
                        <td className={`px-4 py-3 text-right font-mono font-semibold ${e.type === "CASH_IN" ? "text-[var(--moss)]" : "text-[var(--danger)]"}`}>
                          {e.amount == null ? HIDDEN : `${e.type === "CASH_IN" ? "+" : "-"}${inrFull(e.amount)}`}
                        </td>
                        <td className="px-4 py-3 text-right whitespace-nowrap">
                          {isAdmin && e.status === "Pending" ? (
                            <span className="inline-flex gap-1">
                              <button onClick={() => openPayReview(e)} title="Review & Approve" className="p-1 rounded hover:bg-emerald-100 text-emerald-700"><Check size={13} /></button>
                              <button onClick={() => decideEntry(e, false)} title="Reject" className="p-1 rounded hover:bg-[var(--danger-soft)] text-[var(--danger)]"><Ban size={13} /></button>
                            </span>
                          ) : (
                            <button onClick={() => removeEntry(e)} className="p-1 rounded hover:bg-[var(--surface-hover)] text-[var(--ink-3)]"><Trash2 size={13} /></button>
                          )}
                        </td>
                      </tr>
                    ))}
                    {filteredEntries.length === 0 && (
                      <tr><td colSpan={8} className="py-8 text-center text-[var(--ink-3)]">No entries yet in this wallet.</td></tr>
                    )}
                  </tbody>
                </table>
              </div>
            </div>
          </>
        )}
      </div>

      {showNewBook && (
        <div className="fixed inset-0 bg-black/40 z-[70] flex items-end sm:items-center justify-center sm:p-4" onClick={() => setShowNewBook(false)}>
          <div className="bg-white rounded-t-2xl sm:rounded-xl w-full max-w-sm p-5 max-h-[92vh] overflow-y-auto" onClick={(e) => e.stopPropagation()}>
            <div className="flex items-center justify-between mb-4">
              <h3 className="font-heading font-semibold">New Wallet</h3>
              <button onClick={() => setShowNewBook(false)}><X size={16} /></button>
            </div>
            <div className="space-y-3">
              <Field label="Wallet Name *" value={bookForm.book_name} onChange={(v) => setBookForm({ ...bookForm, book_name: v })} />
              <Field label="Description" value={bookForm.description} onChange={(v) => setBookForm({ ...bookForm, description: v })} />
              <div>
                <label className="text-[11px] font-semibold uppercase tracking-wider text-[var(--ink-3)] block mb-1">Linked Project</label>
                <select value={bookForm.project_id} onChange={(e) => setBookForm({ ...bookForm, project_id: e.target.value })}
                  className="w-full px-3 py-2 rounded-lg border border-[var(--border)] bg-white text-sm">
                  <option value="">— None —</option>
                  {projects.map((p) => <option key={p.id} value={p.id}>{p.project_no || p.customer}</option>)}
                </select>
              </div>
              <Field label="Opening Balance" type="currency" value={bookForm.initial_balance} onChange={(v) => setBookForm({ ...bookForm, initial_balance: v })} />
              <Field label="Imprest Limit (0 = none)" type="currency" value={bookForm.imprest_limit} onChange={(v) => setBookForm({ ...bookForm, imprest_limit: v })} />
              <label className="flex items-center gap-2 text-sm">
                <input type="checkbox" checked={bookForm.strict_overdraft} onChange={(e) => setBookForm({ ...bookForm, strict_overdraft: e.target.checked })} />
                Block expenses that would overdraw this wallet
              </label>
            </div>
            <button onClick={createBook} disabled={saving} className="btn-primary w-full justify-center mt-4 disabled:opacity-60">
              {saving ? "Creating…" : "Create Wallet"}
            </button>
          </div>
        </div>
      )}

      {drawer && (
        <div className="fixed inset-0 z-[70] bg-black/40 flex items-end sm:items-stretch sm:justify-end" onClick={() => setDrawer(null)}>
          <div className="w-full sm:max-w-sm bg-white rounded-t-2xl sm:rounded-none h-auto sm:h-full max-h-[85vh] sm:max-h-none overflow-y-auto p-5" data-testid="entry-drawer" onClick={(e) => e.stopPropagation()}>
            <div className="flex items-center justify-between mb-4">
              <h3 className="font-heading font-semibold">{drawer === "CASH_IN" ? "Top Up" : "Log Expense"}</h3>
              <button onClick={() => setDrawer(null)}><X size={16} /></button>
            </div>
            <div className="space-y-3">
              <Field label="Amount *" type="currency" value={entryForm.amount} onChange={(v) => setEntryForm({ ...entryForm, amount: v })} />
              <div>
                <label htmlFor="entry-date" className="text-[11px] font-semibold uppercase tracking-wider text-[var(--ink-3)] block mb-1">{drawer === "CASH_IN" ? "Date" : "Spent on"}</label>
                <input id="entry-date" type="date" value={entryForm.date} max={todayIST()} onChange={(e) => setEntryForm({ ...entryForm, date: e.target.value })}
                  className="w-full px-3 py-2 rounded-lg border border-[var(--border)] bg-white text-sm" data-testid="entry-date" />
              </div>
              {drawer === "CASH_OUT" && (
                <div>
                  <label htmlFor="entry-project" className="text-[11px] font-semibold uppercase tracking-wider text-[var(--ink-3)] block mb-1">For project</label>
                  <select id="entry-project" value={entryForm.project_id} onChange={(e) => setEntryForm({ ...entryForm, project_id: e.target.value })}
                    className="w-full px-3 py-2 rounded-lg border border-[var(--border)] bg-white text-sm" data-testid="entry-project">
                    <option value="">{book?.project_id ? `This wallet's project (${projectLabel(book.project_id)})` : "— Overhead (no project) —"}</option>
                    {projects.map((p) => <option key={p.id} value={p.id}>{[p.project_no, p.customer].filter(Boolean).join(" · ")}</option>)}
                  </select>
                </div>
              )}
              {drawer === "CASH_OUT" && (
                <div>
                  <label className="text-[11px] font-semibold uppercase tracking-wider text-[var(--ink-3)] block mb-1">Category</label>
                  <div className="flex flex-wrap gap-1.5 mb-2">
                    {categories.map((c) => (
                      <button key={c} onClick={() => setEntryForm({ ...entryForm, category: c })}
                        className={`px-2.5 py-1 rounded-full text-xs border ${entryForm.category === c ? "bg-[var(--brand)] text-white border-[var(--brand)]" : "border-[var(--border)] text-[var(--ink-2)]"}`}>
                        {c}
                      </button>
                    ))}
                  </div>
                </div>
              )}
              <SelectField label="Payment Mode" value={entryForm.payment_mode} options={MODES}
                onChange={(v) => setEntryForm({ ...entryForm, payment_mode: v })} />
              <div>
                <label className="text-[11px] font-semibold uppercase tracking-wider text-[var(--ink-3)] block mb-1">Staff</label>
                <select value={entryForm.entry_person} onChange={(e) => setEntryForm({ ...entryForm, entry_person: e.target.value })}
                  className="w-full px-3 py-2 rounded-lg border border-[var(--border)] bg-white text-sm">
                  <option value={user?.name || ""}>{user?.name || "Me"}</option>
                  {users.filter((u) => u.name !== user?.name).map((u) => <option key={u.id} value={u.name}>{u.name}</option>)}
                </select>
              </div>
              <Field label="Note" value={entryForm.remark} onChange={(v) => setEntryForm({ ...entryForm, remark: v })} />
              {drawer === "CASH_OUT" && (
                <Field label="Payee UPI ID (optional)" value={entryForm.custodian_upi_id}
                  onChange={(v) => setEntryForm({ ...entryForm, custodian_upi_id: v })} />
              )}
              {drawer === "CASH_OUT" && (
                <div>
                  <label className="text-[11px] font-semibold uppercase tracking-wider text-[var(--ink-3)] block mb-1">
                    {Number(entryForm.amount || 0) >= receiptLimit ? `Receipt (expected from ${inrFull(receiptLimit)})` : "Receipt (optional)"}
                  </label>
                  <input type="file" accept="image/*" capture="environment" onChange={(e) => uploadReceipt(e.target.files?.[0])} className="text-xs" />
                  {uploading && <div className="text-xs text-[var(--ink-3)] mt-1">Processing…</div>}
                  {entryForm.receipt_url && <img src={entryForm.receipt_url} alt="Receipt" className="mt-2 h-20 rounded-lg border border-[var(--border)]" />}
                  {!entryForm.receipt_url && Number(entryForm.amount || 0) >= receiptLimit && (
                    <div className="text-xs text-amber-700 mt-1" role="note">No photo: the approver and the petty cash statement will see "No receipt".</div>
                  )}
                </div>
              )}
            </div>
            <button onClick={saveEntry} disabled={saving}
              className={`w-full justify-center mt-5 ${drawer === "CASH_IN" ? "btn-primary" : "btn-ghost !border-[var(--danger)] !text-[var(--danger)]"} disabled:opacity-60`}
              data-testid="save-entry">
              {saving ? "Saving…" : drawer === "CASH_IN" ? "Record Top Up" : "Log Expense (needs approval)"}
            </button>
          </div>
        </div>
      )}

      {payReview && (
        <div className="fixed inset-0 bg-black/40 z-[70] flex items-end sm:items-center justify-center sm:p-4" onClick={() => setPayReview(null)}>
          <div className="bg-white rounded-t-2xl sm:rounded-xl w-full max-w-sm p-5 max-h-[92vh] overflow-y-auto" data-testid="pay-review-modal" onClick={(e) => e.stopPropagation()}>
            <div className="flex items-center justify-between mb-4">
              <h3 className="font-heading font-semibold">Review & Pay</h3>
              <button onClick={() => setPayReview(null)}><X size={16} /></button>
            </div>
            <div className="space-y-3">
              <div className="flex items-center justify-between text-sm">
                <span className="text-[var(--ink-2)]">{payReview.category || "Expense"} · {payReview.entry_person || "—"}</span>
                <span className="font-mono font-semibold text-lg">{money(payReview.amount)}</span>
              </div>
              {payReview.remark && <div className="text-xs text-[var(--ink-3)]">{payReview.remark}</div>}
              <Field label="Payee UPI ID" value={reviewUpiId} onChange={setReviewUpiId} />

              {upiIdValid && payReview.amount == null && (
                <div className="text-[11px] text-[var(--ink-3)]" data-testid="upi-masked-notice">
                  Amount hidden in Privacy Mode.{" "}
                  <button onClick={requestUnlock} className="text-blue-600 underline">Unlock</button>{" "}
                  to pay via UPI.
                </div>
              )}
              {canPay && (
                IS_TOUCH_DEVICE ? (
                  <button onClick={payViaUpi} className="btn-primary w-full justify-center" data-testid="pay-via-upi">
                    <Smartphone size={15} /> Pay via UPI
                  </button>
                ) : (
                  <div className="flex flex-col items-center gap-2 py-2">
                    <canvas ref={qrCanvasRef} data-testid="upi-qr-canvas" />
                    <div className="text-[11px] text-[var(--ink-3)]">Scan with any UPI app to pay {inrFull(payReview.amount)}</div>
                  </div>
                )
              )}

              <Field label="UTR Reference (optional)" value={reviewUtr} onChange={setReviewUtr} />
            </div>
            <div className="flex gap-2 mt-5">
              <button onClick={() => decideEntry(payReview, false)} disabled={deciding}
                className="btn-ghost flex-1 justify-center !border-[var(--danger)] !text-[var(--danger)] disabled:opacity-60">
                Reject
              </button>
              <button onClick={() => decideEntry(payReview, true, reviewUtr)} disabled={deciding}
                className="btn-primary flex-1 justify-center disabled:opacity-60" data-testid="approve-mark-paid">
                {deciding ? "Saving…" : "Approve & Mark Paid"}
              </button>
            </div>
          </div>
        </div>
      )}
    </>
  );
}

function Field({ label, value, onChange, type = "text" }) {
  return (
    <div>
      <label className="text-[11px] font-semibold uppercase tracking-wider text-[var(--ink-3)] block mb-1">{label}</label>
      {type === "currency" ? (
        <CurrencyInput value={value} onChange={(n) => onChange(n)}
          className="w-full px-3 py-2 rounded-lg border border-[var(--border)] bg-white text-sm" />
      ) : (
        <input type={type} value={value} onChange={(e) => onChange(e.target.value)}
          className="w-full px-3 py-2 rounded-lg border border-[var(--border)] bg-white text-sm" />
      )}
    </div>
  );
}

function SelectField({ label, value, options, onChange }) {
  return (
    <div>
      <label className="text-[11px] font-semibold uppercase tracking-wider text-[var(--ink-3)] block mb-1">{label}</label>
      <select value={value} onChange={(e) => onChange(e.target.value)}
        className="w-full px-3 py-2 rounded-lg border border-[var(--border)] bg-white text-sm">
        {options.map((o) => <option key={o} value={o}>{o}</option>)}
      </select>
    </div>
  );
}
