import { useEffect, useState, useMemo, useRef } from "react";
import { EmptyTip } from "@/components/guide/GuideProvider";
import usePersistedState from "@/hooks/usePersistedState";
import Topbar from "@/components/Topbar";
import SearchSelect from "@/components/SearchSelect";
import TeamCredit from "@/components/TeamCredit";
import RemarksEditor, { toRemarksArray } from "@/components/RemarksEditor";
import api, { formatApiError } from "@/lib/api";
import useWorkflow, { stageErrorMessage } from "@/hooks/useWorkflow";
import { fmtDate, inrFull, isoDateIST, todayIST } from "@/lib/format";
import { toneOf } from "@/lib/statusColors";
import { validatePhoneForCountry, displayPhone, phoneMatches, splitPhone } from "@/lib/phone";
import PhoneField from "@/components/PhoneField";
import { splitLegacyName } from "@/lib/personName";
import { toast } from "sonner";
import SortTh from "@/components/SortTh";
import useTableSort from "@/hooks/useTableSort";
import ColumnFilters from "@/components/ColumnFilters";
import DivisionPicker, { divisionsOf } from "@/components/DivisionPicker";
import useColumnFilters from "@/hooks/useColumnFilters";
import usePicklists from "@/hooks/usePicklists";
import { useAuth } from "@/context/AuthContext";
import { VISIT_TYPES, NEEDS_ARCHITECT, visitTypeOf, visitTypeInfo, visitTypeLabel } from "@/lib/visitTypes";

const COLUMNS = [
  { key: "date", label: "Date", type: "date" },
  { key: "name", label: "Name", type: "text" },
  { key: "phone", label: "Phone", type: "text" },
  { key: "requirement", label: "Requirement", type: "text" },
  { key: "visit_type", label: "Visitor type", type: "select", get: (r) => visitTypeLabel(r) },
  { key: "reference", label: "Reference", type: "select" },
  { key: "attend_person", label: "Attended by", type: "select" },
  { key: "division", label: "Division", type: "select", get: (r) => divisionsOf(r) },
  { key: "stage", label: "Stage", type: "select", get: (r) => r.stage || "New" },
  { key: "ticket_value", label: "Value", type: "number" },
];
import { Trash2, X, Phone, Pencil, Sparkles, CheckCircle2, Sofa, FileText, ChevronDown } from "lucide-react";
import { useNavigate } from "react-router-dom";
import CustomerResolver from "@/components/CustomerResolver";
import ProductModal from "@/components/products/ProductModal";
import ShortlistPanel from "@/components/products/ShortlistPanel";
import ListBulkBar from "@/components/ListBulkBar";
import { keepVisible } from "@/lib/bulk";

// Fallback only: the live list is the tenant's visitor workflow (Admin → Workflows).
const DEFAULT_STAGES = ["New", "Qualified", "Quoted", "Negotiation", "Won", "Lost", "Delivered"];
const CUSTOMER_TYPES = ["Male", "Female", "Company"];
const LBL = "text-[11px] font-semibold uppercase tracking-wider text-[var(--ink-3)] block mb-1";
const ARCHITECT_SOURCE = "Architect";
// The list's views. Keys stay as they were (saved filters and test ids); labels say what each one means.
const VIEWS = [
  { key: "All", label: "All" },
  { key: "Today", label: "Today" },
  { key: "Not converted", label: "No lead yet" },
  { key: "Converted", label: "Lead made" },
  { key: "Architects", label: "Architects" },
];

// A tap-to-call link: +<code><number>, whatever spacing it was typed with.
const telHref = (phone, code) => {
  const p = splitPhone(phone, code || "+91");
  return p ? `tel:${p[0]}${String(p[1]).replace(/\D/g, "")}` : `tel:${String(phone).replace(/[^\d+]/g, "")}`;
};

// Heading clicks (useTableSort): dates, numbers and amounts start newest / biggest first.
const VISITORS_SORT = { date: { first: "desc" }, ticket_value: { first: "desc" } };

export default function Visitors() {
  const vw = useWorkflow("visitor", DEFAULT_STAGES);
  const STAGES = vw.labels;
  const isKnownStage = vw.isKnownStage;
  const [rows, setRows] = useState([]);
  const [architects, setArchitects] = useState([]);
  const [staff, setStaff] = useState([]);
  // Global search opens a walk-in as /visitors?q=<name>: the list starts filtered to them.
  const urlQ = () => new URLSearchParams(window.location.search).get("q") || "";
  const [search, setSearch] = useState(urlQ);
  // Picked again from the header search while already on this page: the address changes, the page stays mounted
  // (useNavigate re-renders it on every navigation), so follow a changed ?q= here.
  const lastUrlQ = useRef(urlQ());
  // eslint-disable-next-line react-hooks/exhaustive-deps -- every render on purpose; guarded by lastUrlQ
  useEffect(() => {
    const q = urlQ();
    if (q !== lastUrlQ.current) { lastUrlQ.current = q; setSearch(q); }
  });
  const [view, setView] = useState("All");       // All / Today / Not converted / Converted
  const [fStage, setFStage] = usePersistedState("visitors.stage", "All");
  const [show, setShow] = useState(false);
  const [editing, setEditing] = useState(null);
  const [saving, setSaving] = useState(false);
  const [leadByVisitor, setLeadByVisitor] = useState({});
  const [converting, setConverting] = useState(null);
  const [shortlistOf, setShortlistOf] = useState(null);       // a walk-in's shortlisted products
  const navigate = useNavigate();
  // Inline architect creation, same pattern the Lead modal uses: the sub-form
  // lives inside this modal so creating one never discards the half-filled
  // visitor form around it. null = not creating.
  const [archDraft, setArchDraft] = useState(null);
  const [savingArch, setSavingArch] = useState(false);
  const { values: pick } = usePicklists();
  const { user, canAccess, canDo } = useAuth();
  const canBulk = canDo("visitors", "edit");
  const [selected, setSelected] = useState(() => new Set());   // ticked walk-ins, for the bulk bar
  const empty = {
    date: todayIST(), name: "", first_name: "", surname: "", customer_type: "Male", location: "",
    source: "Walk-in", reference: "", reference_id: "", phone: "", phone_country_code: "+91", requirement: "",
    attend_person: "", attend_person_id: "", remarks: [], status: "New", stage: "New", ticket_value: 0,
    customer_id: "", divisions: [], visit_kind: "", architect_came: false,
    visit_type: "regular", referrer_customer_id: "",
  };
  const [form, setForm] = useState(empty);
  // true once "None of these — create new customer" is chosen; cleared again
  // if the user then picks an existing customer from the dropdown instead.
  const [createNewCustomer, setCreateNewCustomer] = useState(false);
  // "Find them by name": the name search opens only when the number isn't to hand (the number finds them otherwise).
  const [findByName, setFindByName] = useState(false);

  // The architect is picked once, as the Reference: Source follows it to "Architect" (from the default "Walk-in" or
  // blank only, never over a source someone chose), and back to "Walk-in" when the architect is taken off again.
  const hasArchitectSource = () => (pick("lead_sources", "") || []).includes(ARCHITECT_SOURCE);
  const withArchitect = (f, id, name) => {
    const next = { ...f, reference_id: id || "", reference: id ? name || "" : "", architect_came: id ? f.architect_came : false };
    if (f.visit_kind === "architect") return next;
    if (id && !NEEDS_ARCHITECT.has(f.visit_type)) next.visit_type = "architect_referral";
    if (id && (!f.source || f.source === "Walk-in") && hasArchitectSource()) next.source = ARCHITECT_SOURCE;
    if (!id && f.source === ARCHITECT_SOURCE) next.source = "Walk-in";
    return next;
  };
  // A returning customer: their location and the architect from their last lead or walk-in come along (only into
  // what's still empty), so neither is typed again.
  const fromCustomer = (f, c) => {
    const r = c.recent || {};
    let next = { ...f, ...splitLegacyName(c.name), name: c.name, phone: c.phone || f.phone, customer_id: c.id || "",
                 phone_country_code: c.phone_country_code || f.phone_country_code || "+91" };
    if (!String(next.location || "").trim() && r.location) next.location = r.location;
    if (!c.id && !(next.divisions || []).length && (c.divisions || []).length) next.divisions = c.divisions;
    if (!next.reference_id && r.architect_id && architects.some((a) => a.id === r.architect_id)) {
      next = withArchitect(next, r.architect_id, r.architect_name);
      next.reference_from_last = true;
    }
    return next;
  };

  const saveArchitect = async () => {
    const name = (archDraft?.name || "").trim();
    if (!name) { toast.error("Architect name is required"); return; }
    setSavingArch(true);
    try {
      const { data } = await api.post("/architects", {
        name, phone: archDraft.phone || "", firm: archDraft.firm || "", type: "Architect",
      });
      setArchitects((a) => [data, ...a]);
      setForm((f) => withArchitect(f, data.id, data.name));
      setArchDraft(null);
      toast.success("Architect created");
    } catch (e) {
      toast.error(e?.response?.data?.detail?.toString?.() || "Could not create architect");
    } finally { setSavingArch(false); }
  };

  const load = async () => {
    const { data } = await api.get("/visitors");
    setRows(data);
    // Each converted walk-in's lead and that lead's quotations (docs/VISITOR_TO_LEAD.md "The chain"). A login without
    // the Leads grant (Reception) gets the lead id only and sees "Lead" without a link.
    const links = await api.get("/visitor-links", { skipCache: true }).then((r) => r.data || {}).catch(() => ({}));
    setLeadByVisitor(links);
  };
  const loadRefs = async () => {
    // Each list on its own: a login without the Architects grant (Reception) was refused that list, and the
    // refusal used to take the staff list down with it, leaving "Attended by" empty.
    const [a, s] = await Promise.allSettled([api.get("/architects"), api.get("/staff")]);
    setArchitects(a.status === "fulfilled" ? a.value.data || [] : []);
    // People only: a shared role login or a deactivated account did not attend anyone.
    setStaff(s.status === "fulfilled" ? (s.value.data || []).filter((u) => u.active !== false && !u.shared_login) : []);
  };
  useEffect(() => { load(); loadRefs(); }, []);

  const architectOptions = useMemo(() => architects.map((a) => ({
    id: a.id,
    name: a.name,
    label: (a.type === "Architect" ? "Ar. " : "") + a.name,
    sub: [a.firm, a.type, a.location].filter(Boolean).join(" · "),
  })), [architects]);

  const staffOptions = useMemo(() => staff.map((s) => ({
    id: s.id,
    name: s.name || s.username,
    label: s.name || s.username,
    sub: s.username && s.username !== s.name ? `@${s.username}` : "",
  })), [staff]);

  const convertToLead = async (v, { open = false } = {}) => {
    if (converting) return;
    setConverting(v.id);
    try {
      // The server decides: an OPEN lead on this number is the same deal and the walk-in joins it (filling what it
      // misses, the architect included); otherwise a new lead is made (docs/MULTIPLE_LEADS.md). No question first.
      const { data: lead } = await api.post(`/convert/visitor-to-lead/${v.id}`);
      const joined = Boolean(lead.joined);
      // Straight on to the lead (its page has Create quotation), or stay on the walk-ins list.
      toast.success(joined ? `Added to ${lead.name}'s open lead` : `Lead created: ${lead.name}`,
                    lead.id ? { action: { label: "Open lead", onClick: () => navigate(`/leads/${lead.id}`) } } : undefined);
      if (open && lead.id) { navigate(`/leads/${lead.id}`); return true; }
      await load();
      return true;
    } catch (e) {
      // Say why (no permission, another division, an architect's own visit …) instead of a bare "couldn't".
      toast.error(formatApiError(e.response?.data?.detail) || "Couldn't make the lead");
      return false;
    }
    finally { setConverting(null); }
  };

  const cf = useColumnFilters("visitors", COLUMNS);
  const applyColumns = cf.apply;
  const isConverted = (r) => Boolean(leadByVisitor[r.id] || r.converted_lead_id);
  // An architect who came in on their own (docs/VISITOR_TO_LEAD.md "Architects at the store"): never a lead.
  const isArchVisit = (r) => r.visit_kind === "architect";
  const today = todayIST();
  const inView = (r, name) => name === "All" || (name === "Today" && r.date === today)
    || (name === "Converted" && isConverted(r)) || (name === "Not converted" && !isConverted(r) && !isArchVisit(r))
    || (name === "Architects" && (isArchVisit(r) || r.architect_came));
  const [fType, setFType] = usePersistedState("visitors.type", "All");
  const filtered = useMemo(() => {
    const q = search.toLowerCase();
    // A phone matches by its digits, however it was typed or stored ("+91 98851 62668" ↔ 9885162668).
    const byPhone = (r) => phoneMatches(r.phone, search);
    return applyColumns(rows.filter((r) => {
      const stage = String(r.stage || "New").trim().toLowerCase();
      return inView(r, view) && (fStage === "All" || stage === fStage.toLowerCase()) && (fType === "All" || visitTypeOf(r) === fType) &&
        (!q || byPhone(r) || [r.name, r.requirement, r.reference, r.phone].some((v) => String(v || "").toLowerCase().includes(q)));
    }));
  }, [rows, search, fStage, fType, applyColumns, view, leadByVisitor, today]); // eslint-disable-line react-hooks/exhaustive-deps
  const sorter = useTableSort("visitors", VISITORS_SORT);
  const sorted = useMemo(() => sorter.apply(filtered), [sorter, filtered]);
  // A tick on a row the filters now hide is dropped, so a bulk change only reaches rows on screen.
  useEffect(() => { setSelected((s) => keepVisible(s, sorted)); }, [sorted]);
  const allTicked = sorted.length > 0 && sorted.every((v) => selected.has(v.id));
  const tickAll = () => setSelected(allTicked ? new Set() : new Set(sorted.map((v) => v.id)));
  const tick = (id) => setSelected((s) => { const n = new Set(s); if (n.has(id)) n.delete(id); else n.add(id); return n; });

  const phoneCheck = useMemo(() => validatePhoneForCountry(form.phone, form.phone_country_code), [form.phone, form.phone_country_code]);

  // Salesforce-style duplicate check on the number itself: a phone typed straight into the form (without using
  // "Search Existing Customer") that already belongs to a customer — or to a lead / earlier walk-in / contact —
  // offers that person, so a returning customer is linked instead of being logged as someone new.
  const [phoneOwner, setPhoneOwner] = useState(null);
  const ownerTimer = useRef(null);
  useEffect(() => {
    setPhoneOwner(null);
    clearTimeout(ownerTimer.current);
    if (!show || form.customer_id || form.visit_kind === "architect") return;
    const digits = String(phoneCheck.normalized || "").replace(/\D/g, "");
    if (!phoneCheck.valid || digits.length < 10) return;
    let current = true;              // a reply for a number since changed (or a customer since picked) is dropped
    ownerTimer.current = setTimeout(async () => {
      try {
        const { data } = await api.get(`/customers/search?q=${encodeURIComponent(digits)}&include_walkins=true`, { skipCache: true });
        if (!current) return;
        const same = (data || []).filter((c) => phoneMatches(c.phone, digits) || phoneMatches(c.alt_phone, digits) || c.matched_by);
        setPhoneOwner(same.find((c) => c.id) || same[0] || null);
      } catch { if (current) setPhoneOwner(null); }
    }, 350);
    return () => { current = false; clearTimeout(ownerTimer.current); };
  }, [show, phoneCheck.normalized, phoneCheck.valid, form.customer_id, form.visit_kind]); // eslint-disable-line react-hooks/exhaustive-deps
  const usePhoneOwner = () => {
    if (!phoneOwner) return;
    setForm((f) => fromCustomer(f, phoneOwner));
    setCreateNewCustomer(!phoneOwner.id);
    setPhoneOwner(null);
  };

  // A new walk-in starts as attended by whoever is logging it, when that login is a person on the staff list
  // (a promoter or partner with their own login included); a shared role login leaves it for them to pick.
  // Log Visitor opened before the staff list arrived: fill the default in once it does (an empty pick only).
  useEffect(() => {
    if (!show || editing || !user) return;
    const me = staff.find((s) => s.id === user.id);
    if (me) setForm((f) => (f.attend_person_id || f.attend_person ? f : { ...f, attend_person_id: me.id, attend_person: me.name || me.username }));
  }, [staff]); // eslint-disable-line react-hooks/exhaustive-deps

  const openNew = () => {
    const me = user && staff.find((s) => s.id === user.id);
    setEditing(null);
    setForm(me ? { ...empty, attend_person_id: me.id, attend_person: me.name || me.username } : empty);
    setCreateNewCustomer(false);
    setFindByName(false);
    setShow(true);
  };
  const openEdit = (v) => {
    setEditing(v);
    const legacy = splitLegacyName(v.name);
    setForm({
      ...empty, ...v, customer_type: v.customer_type || "Male",
      first_name: v.first_name || legacy.first_name, surname: v.surname || legacy.surname,
      divisions: divisionsOf(v), visit_type: visitTypeOf(v), date: isoDay(v.date),
    });
    setCreateNewCustomer(false);
    setFindByName(false);
    setShow(true);
  };

  const isCompany = form.customer_type === "Company";
  const archVisit = form.visit_kind === "architect";
  // Visitor type (docs/FOOTFALL.md): picking one keeps the form's referral fields in step; the server does the same.
  const navakiSource = () => (pick("lead_sources", "") || []).find((x) => /navaki/i.test(x));
  const setType = (t) => {
    if (t === form.visit_type) return;
    const toArch = t === "architect";
    if (toArch !== archVisit) {
      setCreateNewCustomer(false);
      setForm((f) => (toArch
        ? { ...f, visit_type: t, visit_kind: "architect", architect_came: false, referrer_customer_id: "", customer_id: "", customer_type: "", first_name: "", surname: "", phone: "", location: "" }
        : { ...f, visit_type: t, visit_kind: "", customer_type: "Male", name: "", first_name: "", surname: "", phone: "", reference: "", reference_id: "",
            architect_came: t === "with_architect", source: f.source === ARCHITECT_SOURCE ? "Walk-in" : f.source }));
      return;
    }
    setForm((f) => {
      let next = { ...f, visit_type: t, architect_came: t === "with_architect" };
      if (!NEEDS_ARCHITECT.has(t) && f.reference_id) next = { ...withArchitect(next, "", ""), visit_type: t };
      if (t !== "customer_referral" && f.referrer_customer_id) next = { ...next, referrer_customer_id: "", reference: "" };
      if (t === "navaki" && navakiSource() && (!f.source || f.source === "Walk-in")) next.source = navakiSource();
      if (t !== "navaki" && f.source && f.source === navakiSource()) next.source = "Walk-in";
      return next;
    });
  };

  const save = async ({ makeLead = false } = {}) => {
    if (saving) return;
    const dateProblem = visitDateProblem(form.date);
    if (dateProblem) { toast.error(dateProblem); return; }
    if (archVisit) return saveArchitectVisit();
    if (!phoneCheck.valid) { toast.error(phoneCheck.message); return; }
    if (!form.first_name.trim()) { toast.error(isCompany ? "Company name is required" : "First name is required"); return; }
    if (!form.location.trim() && (!editing || String(editing.location || "").trim())) { toast.error("Location is required"); return; }
    // Source Architect needs the architect: else the lead made from this walk-in would say "Architect" with no one
    // linked, and the architect would have to be entered again on the lead.
    if (form.source === ARCHITECT_SOURCE && !form.reference_id) { toast.error("Pick the architect in Reference (Architect)"); return; }
    if (NEEDS_ARCHITECT.has(form.visit_type) && !form.reference_id) {
      toast.error(form.visit_type === "with_architect" ? "Pick the architect who came with them" : "Pick the architect who referred them"); return;
    }
    if (form.visit_type === "customer_referral" && !form.referrer_customer_id) { toast.error("Pick the customer who referred them"); return; }
    setSaving(true);
    let { customer_id } = form;
    const name = [form.first_name.trim(), isCompany ? "" : form.surname.trim()].filter(Boolean).join(" ");
    try {
      // "None of these — create new customer" was chosen and nothing was
      // picked from the dropdown afterwards: create the customer record
      // first so the visitor can link to a real customer_id.
      if (createNewCustomer && !customer_id) {
        const { data: customer } = await api.post("/customers", {
          name, phone: phoneCheck.normalized, phone_country_code: form.phone_country_code || "+91",
        });
        customer_id = customer.id;
      }
      const { reference_from_last, ...rest } = form;   // eslint-disable-line no-unused-vars
      const payload = { ...rest, name, customer_id, phone: phoneCheck.normalized, remarks: toRemarksArray(form.remarks),
                        divisions: form.divisions || [], division: (form.divisions || [])[0] || "" };
      let saved;
      if (editing) {
        saved = (await api.put(`/visitors/${editing.id}`, payload)).data;
        if (!makeLead) toast.success("Visitor updated");
      } else {
        saved = (await api.post("/visitors", payload)).data;
        if (!makeLead) toast.success("Visitor logged");
      }
      setShow(false); setEditing(null); setForm(empty); setCreateNewCustomer(false);
      // "Save & make lead": one step from the showroom floor to the lead page (where Create quotation is).
      if (makeLead && saved?.id) {
        setSaving(false);
        if (!(await convertToLead(saved, { open: true }))) load();   // the walk-in is saved either way
        return;
      }
      load();
    } catch (e) {
      toast.error(formatApiError(e.response?.data?.detail) || "Save failed");
    } finally {
      setSaving(false);
    }
  };
  // The server fills the architect's name and phone from their record and never links a customer.
  const saveArchitectVisit = async () => {
    if (!form.reference_id) { toast.error("Pick the architect who came in"); return; }
    setSaving(true);
    try {
      const { reference_from_last, ...rest } = form;   // eslint-disable-line no-unused-vars
      const payload = { ...rest, visit_type: "architect", visit_kind: "architect", name: form.reference || "Architect", customer_id: "",
                        architect_came: false, remarks: toRemarksArray(form.remarks),
                        divisions: form.divisions || [], division: (form.divisions || [])[0] || "" };
      if (editing) await api.put(`/visitors/${editing.id}`, payload);
      else await api.post("/visitors", payload);
      toast.success(editing ? "Visit updated" : "Architect visit logged");
      setShow(false); setEditing(null); setForm(empty); load();
    } catch (e) {
      toast.error(formatApiError(e.response?.data?.detail) || "Save failed");
    } finally {
      setSaving(false);
    }
  };
  const updateStage = async (v, stage) => {
    try {
      const { data } = await api.put(`/visitors/${v.id}`, { stage });
      setRows((p) => p.map((x) => x.id === v.id ? { ...x, stage: data.stage, stage_history: data.stage_history } : x));
    } catch (e) {
      toast.error(stageErrorMessage(e));
    }
  };
  const remove = async (id) => { if (!window.confirm("Delete this visit? It moves to the Recycle Bin.")) return; await api.delete(`/visitors/${id}`); load(); };

  return (
    <>
      <Topbar title="Visitors" subtitle={`${filtered.length} walk-ins · today's lobby`} onAdd={openNew} addLabel="Log Visitor" />
      <div className="p-6" data-testid="visitors-page">
        <div className="flex flex-wrap items-center justify-between gap-2 mb-3">
        {/* One row of views; on a phone it scrolls sideways instead of wrapping onto a second line. */}
        <div className="flex items-center gap-1 bg-[var(--surface-2)] rounded-lg p-0.5 max-w-full overflow-x-auto" role="group" aria-label="Show visitors">
          {VIEWS.map(({ key, label }) => (
            <button key={key} type="button" onClick={() => setView(key)} aria-pressed={view === key}
                    className={`px-3 py-1.5 text-sm rounded-md font-medium transition whitespace-nowrap shrink-0 ${view === key ? "bg-white shadow-sm text-[var(--ink)]" : "text-[var(--ink-2)]"}`}
                    data-testid={`visitor-view-${key.replace(" ", "-").toLowerCase()}`}>
              {label}
              <span className="ml-1.5 text-[10px] font-mono text-[var(--ink-3)]">{rows.filter((r) => inView(r, key)).length}</span>
            </button>
          ))}
        </div>
        {canAccess("analytics") && (
          <button type="button" onClick={() => navigate("/analytics?tab=walkins")} data-testid="visitors-footfall"
                  className="px-3 py-1.5 rounded-lg border border-[var(--border)] bg-white text-sm font-medium text-[var(--brand)] hover:bg-[var(--brand-soft)]">
            Footfall report
          </button>
        )}
        </div>
        <div className="flex flex-wrap gap-2 mb-4">
          <input type="search" placeholder="Search name, phone, requirement…" value={search} onChange={(e) => setSearch(e.target.value)} className="px-3 py-2 rounded-lg bg-[var(--surface)] border border-[var(--border)] text-sm outline-none focus:border-[var(--brand)] w-full sm:w-80" data-testid="visitors-search" />
          <select value={fStage} onChange={(e) => setFStage(e.target.value)} aria-label="Stage" data-testid="visitors-stage-filter"
                  className="px-3 py-2 rounded-lg bg-[var(--surface)] border border-[var(--border)] text-sm flex-1 sm:flex-none min-w-0">
            <option value="All">All stages</option>
            {STAGES.map((s) => <option key={s} value={s}>{s}</option>)}
          </select>
          <select value={fType} onChange={(e) => setFType(e.target.value)} aria-label="Visitor type" data-testid="visitors-type-filter"
                  className="px-3 py-2 rounded-lg bg-[var(--surface)] border border-[var(--border)] text-sm flex-1 sm:flex-none min-w-0">
            <option value="All">All visitor types</option>
            {VISIT_TYPES.map((t) => <option key={t.key} value={t.key}>{t.label}</option>)}
          </select>
          <ColumnFilters filters={cf} rows={rows} shown={filtered.length} testid="visitors-filters" />
        </div>

        {canBulk && (
          <ListBulkBar selected={selected} setSelected={setSelected} pageIds={sorted.map((v) => v.id)}
                       endpoint="/visitors/bulk" noun="walk-ins" one="walk-in" testId="visitor-bulk"
                       ownerLabel="Change who attends" staffOptions={staffOptions} stages={STAGES}
                       stageOf={vw.stageOf} asksWhyLost={false} onDone={load} />
        )}
        <div className="bg-[var(--surface)] border border-blue-100/80 rounded-2xl overflow-hidden">
          <div className="overflow-x-auto">
            <table className="w-full text-sm">
              <thead className="bg-[var(--surface-2)]">
                <tr className="text-[11px] uppercase tracking-wider text-[var(--ink-3)]">
                  {canBulk && (
                    <th className="w-8 pl-4 pr-1 py-2.5">
                      <input type="checkbox" checked={allTicked} onChange={tickAll} aria-label="Select all walk-ins shown"
                             data-testid="visitor-select-page" />
                    </th>
                  )}
                  <SortTh sorter={sorter} k="date" className="text-left font-semibold px-4 py-2.5">Date</SortTh>
                  <SortTh sorter={sorter} k="name" className="text-left font-semibold px-4 py-2.5">Name</SortTh>
                  <th className="text-left font-semibold px-4 py-2.5">Visitor type</th>
                  <th className="text-left font-semibold px-4 py-2.5">Requirement</th>
                  <th className="text-left font-semibold px-4 py-2.5">Attended by</th>
                  <SortTh sorter={sorter} k="stage" className="text-left font-semibold px-4 py-2.5">Stage</SortTh>
                  <SortTh sorter={sorter} k="ticket_value" right className="text-right font-semibold px-4 py-2.5">Value</SortTh>
                  <th className="text-left font-semibold px-4 py-2.5">Lead &amp; quotations</th>
                  <th className="w-28"></th>
                </tr>
              </thead>
              <tbody>
                {sorted.map((v) => (
                  <tr key={v.id} className={`border-t border-[var(--border-light)] ${isConverted(v)
                    ? "bg-emerald-50/70 hover:bg-emerald-50 shadow-[inset_3px_0_0_#059669]" : "hover:bg-[var(--surface-2)]/50"}`}
                      data-converted={isConverted(v) ? "yes" : "no"}>
                    {canBulk && (
                      <td className="pl-4 pr-1 py-3">
                        <input type="checkbox" checked={selected.has(v.id)} onChange={() => tick(v.id)}
                               aria-label={`Select ${v.name || "walk-in"}`} data-testid={`visitor-select-${v.id}`} />
                      </td>
                    )}
                    <td className="px-4 py-3 text-[var(--ink-2)] whitespace-nowrap">{fmtDate(v.date)}</td>
                    <td className="px-4 py-3 font-medium">
                      <button type="button" onClick={() => openEdit(v)} className="text-left hover:underline hover:text-[var(--brand)]"
                              title="Open to update this walk-in" data-testid={`visitor-name-${v.id}`}>{v.name}</button>
                      {v.phone && (
                        <div className="mt-0.5">
                          <a href={telHref(v.phone, v.phone_country_code)}
                             className="inline-flex items-center gap-1 font-mono text-xs font-normal text-[var(--ink-2)] hover:text-[var(--brand)]"
                             title="Call" data-testid={`visitor-phone-${v.id}`}>
                            <Phone size={11} className="text-[var(--ink-3)]" /> {displayPhone(v.phone, v.phone_country_code)}
                          </a>
                        </div>
                      )}
                      {isArchVisit(v) && <span className="sr-only" data-testid={`visitor-arch-visit-${v.id}`}>Architect visit</span>}
                      {v.contact_id && canAccess(["customers", "architects"]) && (
                        <button type="button" onClick={() => navigate(`/contacts/${v.contact_id}`)} title="Open this person's contact card"
                                className="ml-1.5 text-[10px] font-normal text-[var(--brand)] hover:underline"
                                data-testid={`visitor-contact-${v.id}`}>Contact →</button>
                      )}
                      {(v.shortlist || []).length > 0 && (
                        <button type="button" onClick={() => setShortlistOf(v)} title="Products shortlisted from the Virtual Catalogue"
                                className="ml-1.5 text-[10px] font-normal px-1.5 py-0.5 rounded bg-[var(--surface-2)] text-[var(--ink-2)]"
                                data-testid={`visitor-shortlist-${v.id}`}>{v.shortlist.length} shortlisted</button>
                      )}
                      {divisionsOf(v).length > 0 && (
                        <span className="flex flex-wrap gap-1 mt-0.5" data-testid={`visitor-divisions-${v.id}`}>
                          {divisionsOf(v).map((d, i) => (
                            <span key={d} className={`text-[10px] px-1.5 py-0.5 rounded font-semibold ${i === 0 ? "bg-[var(--brand-soft)] text-[var(--brand)]" : "bg-[var(--surface-2)] text-[var(--ink-2)]"}`}>{d}</span>
                          ))}
                        </span>
                      )}
                    </td>
                    <td className="px-4 py-3 text-[var(--ink-2)]">
                      <span className={`tone-pill tone-pill--${visitTypeInfo(visitTypeOf(v)).tone} !text-[10px] whitespace-nowrap`}
                            title={visitTypeLabel(v)} data-testid={`visitor-type-${v.id}`}>{visitTypeInfo(visitTypeOf(v)).short}</span>
                      {!isArchVisit(v) && v.reference && visitTypeOf(v) !== "navaki" && <span className="block text-xs mt-0.5">{v.reference}</span>}
                      {v.architect_came && !isArchVisit(v) && (
                        <span className="sr-only" data-testid={`visitor-arch-came-${v.id}`}>came with them</span>
                      )}
                    </td>
                    <td className="px-4 py-3 text-[var(--ink-2)] max-w-[200px] truncate">{v.requirement}</td>
                    <td className="px-4 py-3 text-[var(--ink-2)]">{v.attend_person}</td>
                    <td className="px-4 py-3">
                      <select value={v.stage || "New"} onChange={(e) => updateStage(v, e.target.value)} className={`tone-pill tone-pill--${toneOf(v.stage || "New", vw.stageOf(v.stage || "New"))} !rounded-md border border-transparent !py-1 cursor-pointer`} title={!isKnownStage(v.stage) ? "Legacy/imported value — pick a stage to normalize it" : undefined}>
                        {v.stage && !isKnownStage(v.stage) && <option value={v.stage}>{v.stage} (unrecognized)</option>}
                        {STAGES.map((s) => <option key={s}>{s}</option>)}
                      </select>
                    </td>
                    <td className="px-4 py-3 text-right font-mono">{inrFull(v.ticket_value)}</td>
                    <td className="px-4 py-3" data-testid={`visitor-lineage-${v.id}`}>
                      {isArchVisit(v) ? <span className="text-xs text-[var(--ink-3)]">Architect visit</span>
                        : isConverted(v) ? (() => {
                          const link = leadByVisitor[v.id] || {};
                          const lead = link.lead;
                          return (
                            <div className="flex flex-col items-start gap-1">
                              {lead ? (
                                <button type="button" onClick={() => navigate(`/leads/${lead.id}`)} title={`Open the lead (${lead.stage || "New"})`}
                                        className="inline-flex items-center gap-1 text-[11px] px-2 py-0.5 rounded-full bg-emerald-100 text-emerald-800 font-semibold hover:underline"
                                        data-testid={`visitor-lead-${v.id}`}>
                                  <CheckCircle2 size={11} /> Lead · {lead.stage || "New"}
                                </button>
                              ) : (
                                <span className="inline-flex items-center gap-1 text-[11px] px-2 py-0.5 rounded-full bg-emerald-100 text-emerald-800 font-semibold"
                                      data-testid={`visitor-lead-${v.id}`}><CheckCircle2 size={11} /> Lead</span>
                              )}
                              {(link.quotes || []).map((q) => (
                                <button key={q.id} type="button" onClick={() => navigate(`/quotes/${q.id}`)} title="Open the quotation"
                                        className="inline-flex items-center gap-1 text-[11px] px-2 py-0.5 rounded-full bg-[var(--brand-soft)] text-[var(--brand)] font-medium hover:underline"
                                        data-testid={`visitor-quote-${q.id}`}>
                                  <FileText size={11} /> {q.quote_no || "Quotation"}{q.stage ? ` · ${q.stage}` : ""}
                                </button>
                              ))}
                              {lead && (link.quotes || []).length === 0 && (
                                <button type="button" onClick={() => navigate(`/leads/${lead.id}`)} className="text-[11px] text-[var(--brand)] hover:underline"
                                        data-testid={`visitor-quote-new-${v.id}`}>No quotation yet → open lead</button>
                              )}
                            </div>
                          );
                        })() : (
                          <button type="button" onClick={() => convertToLead(v)} disabled={converting === v.id}
                                  className="inline-flex items-center gap-1 px-2.5 py-1 rounded-md border border-[var(--brand)] text-[var(--brand)] text-xs font-semibold hover:bg-[var(--brand-soft)] disabled:opacity-60 whitespace-nowrap"
                                  title="Make a lead from this walk-in (an open lead on the same number is joined instead)" data-testid={`visitor-convert-${v.id}`}>
                            <Sparkles size={12} /> {converting === v.id ? "Making…" : "Make lead"}
                          </button>
                        )}
                    </td>
                    <td className="px-2 py-3">
                      <div className="flex items-center justify-end gap-1">
                        <button onClick={() => navigate(`/virtual-catalogue?for=visitor:${v.id}`)} className="p-1.5 rounded-md hover:bg-[var(--surface-2)] text-[var(--ink-2)]"
                                title="Show products from the Virtual Catalogue (shortlist what they like)" data-testid={`visitor-catalogue-${v.id}`}><Sofa size={13} /></button>
                        <button onClick={() => openEdit(v)} className="p-1.5 rounded-md hover:bg-[var(--surface-2)] text-[var(--ink-2)]" title="Edit visitor" data-testid={`visitor-edit-${v.id}`}><Pencil size={13} /></button>
                        <button onClick={() => remove(v.id)} className="p-1.5 rounded-md hover:bg-[var(--danger-soft)] text-[var(--danger)]" title="Delete visitor"><Trash2 size={13} /></button>
                      </div>
                    </td>
                  </tr>
                ))}
                {filtered.length === 0 && (
                  <tr><td colSpan={canBulk ? 10 : 9} className="text-center py-10 text-[var(--ink-3)]">
                    No visitors
                    <EmptyTip tour="walkin">When a customer walks in, tap “Log Visitor” and type their phone number first.</EmptyTip>
                  </td></tr>
                )}
              </tbody>
            </table>
          </div>
        </div>
      </div>

      {shortlistOf && (
        <ProductModal title={`${shortlistOf.name} · shortlisted products`} onClose={() => setShortlistOf(null)} testid="visitor-shortlist">
          <div className="p-4">
            <ShortlistPanel kind="visitor" record={shortlistOf} onChange={(shortlist) => {
              setShortlistOf((p) => ({ ...p, shortlist }));
              setRows((p) => p.map((x) => (x.id === shortlistOf.id ? { ...x, shortlist } : x)));
            }} />
          </div>
        </ProductModal>
      )}

      {show && (
        <div className="fixed inset-0 bg-black/40 z-50 flex items-center justify-center p-4" onClick={() => setShow(false)}>
          <div className="bg-white rounded-xl border border-[var(--border)] w-full max-w-xl shadow-2xl max-h-[90vh] overflow-y-auto" onClick={(e) => e.stopPropagation()}
               role="dialog" aria-modal="true" aria-labelledby="vf-title" data-testid="visitor-form">
            <div className="flex items-center justify-between px-5 py-4 border-b sticky top-0 bg-white z-10">
              <h3 id="vf-title" className="font-heading font-semibold text-lg">{editing ? (archVisit ? "Edit Architect Visit" : "Edit Visitor") : "Log Visitor"}</h3>
              <button onClick={() => setShow(false)} aria-label="Close" className="p-1.5 rounded-md hover:bg-[var(--surface-hover)]"><X size={16} /></button>
            </div>

            {/* 1. Who came in: one tap. Compact chips so the form starts on the first screen of a phone. */}
            <div className="px-5 pt-4">
              <label className={LBL}>Who came in *</label>
              <div className="flex flex-wrap gap-1.5" role="radiogroup" aria-label="Visitor type" data-testid="vf-visit-type">
                {VISIT_TYPES.map((t) => {
                  const locked = Boolean(editing && (editing.converted_lead_id || leadByVisitor[editing.id]))
                    && ((t.key === "architect") !== archVisit);
                  const on = (form.visit_type || "regular") === t.key;
                  return (
                    <button key={t.key} type="button" role="radio" aria-checked={on} disabled={locked}
                            onClick={() => setType(t.key)}
                            title={locked ? "This walk-in is already a lead" : undefined}
                            className={`px-3 py-1.5 rounded-full border text-sm font-medium transition disabled:opacity-50 ${on ? "bg-[var(--brand)] text-white border-[var(--brand)]" : "border-[var(--border)] bg-white text-[var(--ink-2)] hover:bg-[var(--surface-2)]"}`}
                            data-testid={`vf-type-${t.key}`}>{t.label}</button>
                  );
                })}
              </div>
              {archVisit && (
                <div className="mt-2 text-xs text-[var(--ink-2)]">
                  Logged against the architect, not as a customer. Their visit shows on the Architect record. If they brought a customer,
                  log the customer instead as “Visitor with architect”.
                </div>
              )}
              {/* The day they came to the store: today unless the visit is being logged later. created_at keeps when it was entered. */}
              <div className="mt-3 flex flex-wrap items-end gap-3">
                <label className="block">
                  <span className={LBL}>Visit date *</span>
                  <input type="date" value={form.date || ""} max={todayIST()} aria-label="Visit date"
                         onChange={(e) => setForm({ ...form, date: e.target.value })}
                         className="px-3 py-2 rounded-lg border border-[var(--border)] bg-white text-sm outline-none focus:border-[var(--brand)]"
                         data-testid="vf-date" />
                </label>
                {editing?.created_at && enteredDay(editing.created_at) !== String(form.date || "") && (
                  <span className="text-xs text-[var(--ink-3)] pb-2" data-testid="vf-entered-on">Entered on {fmtDate(editing.created_at)}</span>
                )}
              </div>
            </div>

            <div className="p-5 grid grid-cols-1 sm:grid-cols-2 gap-4">
              {!archVisit && (<>
              {/* 2. The mobile number first (docs/UI_BASELINE.md, the Log Visitor guide): a returning customer is found from it. */}
              <div className="sm:col-span-2">
                <label className={LBL} htmlFor="vf-phone-input">Mobile number</label>
                <PhoneField id="vf-phone-input" value={form.phone} code={form.phone_country_code} invalid={!phoneCheck.valid} testId="vf-phone"
                            onChange={(phone) => setForm((f) => ({ ...f, phone }))}
                            onCodeChange={(c) => setForm((f) => ({ ...f, phone_country_code: c }))} />
                {!phoneCheck.valid && <div className="text-[11px] text-[var(--danger)] mt-1" data-testid="vf-phone-error">{phoneCheck.message}</div>}
                {phoneOwner && (
                  <div className="mt-1.5 text-xs bg-[var(--brand-soft)] border border-[var(--brand)]/20 rounded-lg px-2.5 py-1.5" data-testid="vf-phone-owner">
                    <span className="text-[var(--ink-2)]">
                      {phoneOwner.id
                        ? <>This number belongs to customer <b>{phoneOwner.name}</b>{phoneOwner.code ? ` (${phoneOwner.code})` : ""}.</>
                        : <>This number is on an earlier {phoneOwner.kind === "lead" ? "lead" : "walk-in"} for <b>{phoneOwner.name}</b>.</>}
                    </span>{" "}
                    <button type="button" className="font-semibold text-[var(--brand)] underline" onClick={usePhoneOwner} data-testid="vf-phone-owner-use">
                      Use {phoneOwner.id ? "this customer" : "their details"}
                    </button>
                  </div>
                )}
                {!form.customer_id && !createNewCustomer && !findByName && (
                  <button type="button" onClick={() => setFindByName(true)} data-testid="vf-find-by-name"
                          className="mt-1.5 text-xs font-medium text-[var(--brand)] hover:underline">
                    Returning customer without their number? Find them by name
                  </button>
                )}
                {findByName && !form.customer_id && (
                  <div className="mt-2">
                    <CustomerResolver
                      includeWalkIns
                      onSelect={(c) => {
                        setForm((f) => fromCustomer(f, c));
                        // Known only from an earlier walk-in / lead: their customer record is made (and the earlier
                        // walk-ins linked to it) when this visit is saved.
                        setCreateNewCustomer(!c.id);
                        setFindByName(false);
                      }}
                      onCreateNew={(query) => {
                        setForm((f) => ({ ...f, first_name: f.first_name.trim() ? f.first_name : query, customer_id: "" }));
                        setCreateNewCustomer(true);
                        setFindByName(false);
                      }}
                    />
                  </div>
                )}
                {form.customer_id && (
                  <div className="mt-1.5 text-xs text-[var(--ink-2)]" data-testid="vf-linked-customer">
                    Linked to customer <b>{form.name || form.first_name}</b>.{" "}
                    <button type="button" className="font-medium text-[var(--brand)] hover:underline" data-testid="vf-unlink-customer"
                            onClick={() => setForm((f) => ({ ...f, customer_id: "", name: "", first_name: "", surname: "" }))}>Not them</button>
                  </div>
                )}
                {createNewCustomer && !form.customer_id && (
                  <div className="mt-2 text-xs text-[var(--brand)] bg-[var(--brand-soft)] border border-[var(--brand)]/20 rounded-lg px-3 py-2" data-testid="vf-new-customer-banner">
                    A new customer record will be created and linked when you save.
                  </div>
                )}
              </div>

              {/* 3. Name and area. */}
              <div className="sm:col-span-2">
                <div className="flex gap-1.5" role="radiogroup" aria-label="Customer type">
                  {CUSTOMER_TYPES.map((t) => (
                    <button key={t} type="button" role="radio" aria-checked={form.customer_type === t}
                            onClick={() => setForm({ ...form, customer_type: t })}
                            className={`px-3 py-1 rounded-full border text-xs font-medium transition ${form.customer_type === t ? "bg-[var(--brand)] text-white border-[var(--brand)]" : "border-[var(--border)] bg-white text-[var(--ink-2)] hover:bg-[var(--surface-2)]"}`}
                            data-testid={`vf-ctype-${t.toLowerCase()}`}>{t}</button>
                  ))}
                </div>
              </div>
              {isCompany ? (
                <Fld l="Company name *" v={form.first_name} oc={(v) => setForm({ ...form, first_name: v })} t2="vf-name" cls="sm:col-span-2" />
              ) : (
                <>
                  <Fld l="First name *" v={form.first_name} oc={(v) => setForm({ ...form, first_name: v })} t2="vf-first-name" />
                  <Fld l="Surname" v={form.surname} oc={(v) => setForm({ ...form, surname: v })} t2="vf-surname" />
                </>
              )}
              <Fld l="Area / location *" v={form.location} oc={(v) => setForm({ ...form, location: v })} t2="vf-location" cls="sm:col-span-2" />
              </>)}

              {form.visit_type === "customer_referral" && (
                <div className="sm:col-span-2" data-testid="vf-referrer">
                  <label className={LBL}>Referred by (Customer) *</label>
                  {form.referrer_customer_id ? (
                    <div className="flex items-center justify-between gap-2 px-3 py-2 rounded-lg border border-[var(--border)] bg-[var(--surface-2)] text-sm">
                      <span className="font-medium">{form.reference || "Customer"}</span>
                      <button type="button" className="text-xs text-[var(--brand)]" data-testid="vf-referrer-clear"
                              onClick={() => setForm({ ...form, referrer_customer_id: "", reference: "" })}>Change</button>
                    </div>
                  ) : (
                    <CustomerResolver allowCreate={false} placeholder="Search the referring customer by phone or name…"
                                      onSelect={(c) => setForm((f) => ({ ...f, referrer_customer_id: c.id, reference: c.name }))} />
                  )}
                </div>
              )}

              {(archVisit || NEEDS_ARCHITECT.has(form.visit_type)) && (
              <div className="sm:col-span-2">
                <label className={LBL}>{archVisit ? "Architect *" : form.visit_type === "with_architect" ? "Architect who came with them *" : "Referred by (Architect) *"}</label>
                <SearchSelect
                  options={architectOptions}
                  value={form.reference_id}
                  onChange={(id, opt) => setForm((f) => ({ ...withArchitect(f, id, opt ? opt.name : ""), reference_from_last: false }))}
                  placeholder="Search architect by name, firm or phone…"
                  emptyLabel="No architects found"
                  testId="vf-ref"
                  createLabel="Architect"
                  onCreate={(term) => setArchDraft({ name: term, phone: "", firm: "" })}
                />
                {archDraft && (
                  <div className="mt-2 p-3 rounded-lg border border-[var(--brand)] bg-[var(--brand-soft)]/30 space-y-2">
                    <div className="grid grid-cols-1 sm:grid-cols-3 gap-2">
                      <VFld l="Name" v={archDraft.name} oc={(v) => setArchDraft({ ...archDraft, name: v })} testId="vf-arch-name" autoFocus />
                      <VFld l="Phone" v={archDraft.phone} oc={(v) => setArchDraft({ ...archDraft, phone: v })} testId="vf-arch-phone" />
                      <VFld l="Firm" v={archDraft.firm} oc={(v) => setArchDraft({ ...archDraft, firm: v })} testId="vf-arch-firm" />
                    </div>
                    <div className="flex justify-end gap-2">
                      <button type="button" className="btn-ghost text-xs" onClick={() => setArchDraft(null)}>Cancel</button>
                      <button type="button" className="btn-primary text-xs disabled:opacity-60"
                        onClick={saveArchitect} disabled={savingArch} data-testid="vf-arch-save">
                        {savingArch ? "Saving…" : "Create architect"}
                      </button>
                    </div>
                  </div>
                )}
                {!form.reference_id && form.reference && (
                  <div className="text-[11px] text-[var(--ink-3)] mt-1">Currently: {form.reference} (unlinked — pick from the list to link)</div>
                )}
                {!archVisit && form.reference_id && form.reference_from_last && (
                  <div className="text-[11px] text-[var(--ink-3)] mt-1" data-testid="vf-ref-from-last">Architect from this customer's last visit. Change it if someone else referred them.</div>
                )}
              </div>
              )}

              {/* 4. What they want. */}
              <div className="sm:col-span-2">
                <label className={LBL}>Interested in</label>
                <DivisionPicker value={form.divisions || []} onChange={(divisions) => setForm({ ...form, divisions })} testId="vf-divisions" />
              </div>
              <Fld l={archVisit ? "Purpose of visit" : "What they need"} v={form.requirement} oc={(v) => setForm({ ...form, requirement: v })} cls="sm:col-span-2" t2="vf-req"
                   ph={archVisit ? "e.g. collect samples for a villa" : "e.g. 3-seater sofa, master bedroom wardrobe"} />

              <div className="sm:col-span-2">
                <label className={LBL}>Attended by</label>
                <SearchSelect
                  options={staffOptions}
                  value={form.attend_person_id}
                  onChange={(id, opt) => setForm({ ...form, attend_person_id: id, attend_person: opt ? opt.name : "" })}
                  placeholder="Search staff by name…"
                  emptyLabel="Not on the list: give them their own login in Setup → Users"
                  testId="vf-by"
                />
                {!form.attend_person_id && form.attend_person && (
                  <div className="text-[11px] text-[var(--ink-3)] mt-1">Currently: {form.attend_person} (unlinked — pick from the list to link)</div>
                )}
                <TeamCredit ownerName={form.attend_person} value={form.team_credit}
                            onChange={(team_credit) => setForm((f) => ({ ...f, team_credit }))} testId="vf-team" />
              </div>

              {/* 5. Rarely changed on the shop floor: folded away, open when editing. Source follows the visitor type. */}
              <details className="sm:col-span-2 group rounded-lg border border-[var(--border)]" open={Boolean(editing) || undefined} data-testid="vf-more">
                <summary className="cursor-pointer select-none px-3 py-2.5 text-sm font-medium text-[var(--ink-2)] flex items-center justify-between">
                  <span>More details <span className="font-normal text-[var(--ink-3)]">· {[!archVisit && (form.source || "Walk-in"), form.stage || "New",
                    toRemarksArray(form.remarks).length ? `${toRemarksArray(form.remarks).length} remark${toRemarksArray(form.remarks).length > 1 ? "s" : ""}` : ""].filter(Boolean).join(" · ")}</span></span>
                  <ChevronDown size={14} className="transition group-open:rotate-180 text-[var(--ink-3)]" />
                </summary>
                <div className="px-3 pb-3 grid grid-cols-1 sm:grid-cols-2 gap-4">
                  {!archVisit && (
                  <div>
                    <label className={LBL}>Source</label>
                    {/* Master Data → Lists → Lead sources — same list the Lead form's Source uses. */}
                    <SearchSelect
                      ariaLabel="Source"
                      options={pick("lead_sources", form.source).map((s) => ({ id: s, label: s }))}
                      value={form.source}
                      onChange={(source) => setForm({ ...form, source: source || "" })}
                      placeholder="— Select —"
                      emptyLabel="Not on the list. Add it in Master Data → Lists"
                      testId="vf-source"
                    />
                  </div>
                  )}
                  <div>
                    <label className={LBL}>Stage</label>
                    <select value={form.stage} onChange={(e) => setForm({ ...form, stage: e.target.value, status: e.target.value })} className="w-full px-3 py-2 rounded-lg border border-[var(--border)] bg-white text-sm" data-testid="vf-stage">
                      {STAGES.map((s) => <option key={s}>{s}</option>)}
                    </select>
                  </div>
                  <div className="sm:col-span-2">
                    <label className={LBL}>Remarks</label>
                    <RemarksEditor remarks={form.remarks} onChange={(remarks) => setForm({ ...form, remarks })} testPrefix="vf-remark" />
                  </div>
                </div>
              </details>
            </div>
            <div className="px-5 py-3 border-t flex justify-end gap-2 sticky bottom-0 bg-white">
              <button className="btn-ghost max-sm:!hidden" onClick={() => setShow(false)}>Cancel</button>
              {!archVisit && canAccess("leads") && !(editing && isConverted(editing)) && (
                <button className="btn-ghost !border !border-[var(--brand)] !text-[var(--brand)] disabled:opacity-60 flex-1 sm:flex-none justify-center whitespace-nowrap" onClick={() => save({ makeLead: true })}
                        disabled={saving || !phoneCheck.valid} title="Save the walk-in and open its lead, ready for a quotation" data-testid="visitor-save-lead">
                  {saving ? "Saving…" : "Save & make lead"}
                </button>
              )}
              <button className="btn-primary disabled:opacity-60 flex-1 sm:flex-none justify-center whitespace-nowrap" onClick={() => save()} disabled={saving || (!archVisit && !phoneCheck.valid)} data-testid="visitor-save">
                {saving ? "Saving…" : editing ? "Save changes" : archVisit ? "Log architect visit" : "Save visit"}
              </button>
            </div>
          </div>
        </div>
      )}
    </>
  );
}

function VFld({ l, v, oc, testId, autoFocus = false }) {
  return (
    <div>
      <label className="text-[11px] font-semibold uppercase tracking-wider text-[var(--ink-3)] block mb-1">{l}</label>
      <input
        value={v} autoFocus={autoFocus} onChange={(e) => oc(e.target.value)} data-testid={testId}
        className="w-full px-3 py-2 rounded-lg border border-[var(--border)] bg-white text-sm outline-none focus:border-[var(--brand)]"
      />
    </div>
  );
}

// The visit date (docs/VISITOR_TO_LEAD.md "Visit date"): required, and not after today; the server checks the same.
const visitDateProblem = (day) => {
  if (!day) return "Pick the date of the visit";
  if (String(day) > todayIST()) return "The visit date can't be after today";
  return "";
};
// An older row's day-first date ("09-12-2026", "09/12/2026") read as YYYY-MM-DD for the date box.
const isoDay = (value) => {
  const v = String(value || "").trim();
  if (/^\d{4}-\d{2}-\d{2}$/.test(v.slice(0, 10))) return v.slice(0, 10);
  const m = v.match(/^(\d{1,2})[-/.](\d{1,2})[-/.](\d{4})$/);
  return m ? `${m[3]}-${m[2].padStart(2, "0")}-${m[1].padStart(2, "0")}` : v;
};
const enteredDay = (stamp) => {
  const d = new Date(stamp);
  return isNaN(d.getTime()) ? String(stamp || "").slice(0, 10) : isoDateIST(d);
};

function Fld({ l, v, oc, t = "text", cls = "", t2, ph }) {
  return (
    <div className={cls}>
      <label className={LBL}>{l}</label>
      <input type={t} value={v} placeholder={ph} aria-label={l.replace(/\s*\*$/, "")} onChange={(e) => oc(e.target.value)} className="w-full px-3 py-2 rounded-lg border border-[var(--border)] bg-white text-sm outline-none focus:border-[var(--brand)]" data-testid={t2} />
    </div>
  );
}
