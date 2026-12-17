import { useEffect, useState, useMemo, useRef } from "react";
import ReferencePicker from "@/components/ReferencePicker";
import { Link, useNavigate, useSearchParams } from "react-router-dom";
import ColumnFilters from "@/components/ColumnFilters";
import useColumnFilters from "@/hooks/useColumnFilters";
import usePersistedState from "@/hooks/usePersistedState";
import Topbar from "@/components/Topbar";
import SectionTabs from "@/components/SectionTabs";
import StageBadge from "@/components/StageBadge";
import SearchSelect from "@/components/SearchSelect";
import TeamCredit from "@/components/TeamCredit";
import useWorkflow, { stageErrorMessage } from "@/hooks/useWorkflow";
import CustomerResolver from "@/components/CustomerResolver";
import CustomFieldInput from "@/components/CustomFieldInput";
import CsvImportModal from "@/components/CsvImportModal";
import RemarksTimeline from "@/components/RemarksTimeline";
import StarRating from "@/components/StarRating";
import EmptyState from "@/components/EmptyState";
import ErrorState from "@/components/ErrorState";
import { useAuth } from "@/context/AuthContext";
import { Skeleton } from "@/components/ui/skeleton";
import useCustomFields from "@/hooks/useCustomFields";
import api, { formatApiError } from "@/lib/api";
import { fmtDate, inr, inrFull, todayIST } from "@/lib/format";
import { validateIndianPhone, validatePhoneForCountry, telHref, displayPhone, phoneMatches } from "@/lib/phone";
import PhoneField from "@/components/PhoneField";
import { splitLegacyName } from "@/lib/personName";
import { toast } from "sonner";
import { Phone, X, Trash2, Pencil, MessageSquare, Sparkles, Download, Upload, ListChecks, LayoutGrid, List, GripVertical, Mic, FilePlus2, ChevronDown } from "lucide-react";
import SortTh from "@/components/SortTh";
import useTableSort from "@/hooks/useTableSort";
import WhatsAppButton from "@/components/WhatsAppButton";
import ListViewPicker from "@/components/ListViewPicker";
import useListViews, { viewIsDirty } from "@/hooks/useListViews";
import FormDialog from "@/components/forms/FormDialog";
import usePicklists from "@/hooks/usePicklists";
import { useTenantConfig } from "@/context/TenantConfigContext";
import DivisionPicker, { divisionsOf } from "@/components/DivisionPicker";
import CurrencyInput from "@/components/CurrencyInput";
import { useWhyLost } from "@/components/LostReasonDialog";
import { useOpenLeadCheck } from "@/components/OpenLeadDialog";
import ColorKey from "@/components/ColorKey";
import DueDate from "@/components/DueDate";
import ResponseChip from "@/components/ResponseChip";
import LeadBulkBar from "@/components/LeadBulkBar";
import { BOARD_SIZE, PAGE_SIZE, lastPage, leadsQuery, pageLabel, stageFacet } from "@/lib/leadsPaging";
import { toneOf, toneAccentClass, toneDotClass, dueState } from "@/lib/statusColors";
import { LeadScoreChip } from "@/components/LeadScore";

// Fallback only: the live stage list is the tenant's lead workflow
// (Admin → Workflows), loaded by useWorkflow below.
const DEFAULT_STAGES = ["New", "Contacted", "Qualified", "Quoted", "Negotiation", "Won", "Lost"];

// "Architect Ref"/"WhatsApp"/etc are pre-existing source values seeded/used
// before this became a dropdown — kept as real options rather than dropped,
// same "unrecognized" fallback pattern as STAGES above covers anything else.
const PRIORITIES = ["Low", "Medium", "High", "Hot"];
const PRIORITY_TONE = { Hot: "bg-red-50 text-red-700", High: "bg-amber-50 text-amber-700", Medium: "", Low: "" };

// "FirstName Surname - Location" display, per the Leads redesign — falls
// back to whatever `name` the record carries (legacy rows, CSV imports)
// when there's no location to append.
const leadDisplayName = (l) => {
  const name = String(l?.name || "").trim();
  const location = String(l?.location || "").trim();
  return location ? `${name} - ${location}` : name;
};

// Has the New Lead form actually been touched? Date/source/stage/priority/
// country-code all carry real defaults that aren't "the user typed
// something" — this only looks at fields nobody fills in by just opening
// the modal, so an accidental close of an untouched form never prompts.
const isLeadFormDirty = (f) => !!(
  f.first_name?.trim() || f.surname?.trim() || f.phone?.trim() || f.email?.trim()
  || f.whatsapp?.trim() || f.location?.trim() || f.address?.trim() || f.map_link?.trim()
  || f.requirement?.trim() || f.division || f.reference?.trim() || f.attended_by
  || f.architect_id || (f.value && Number(f.value) !== 0)
);

// division's label is tenant-configurable (Business Settings → Divisions);
// buildColumns() below fills it in at render time instead of hardcoding
// "Division" here.
const baseColumns = (divisionLabel) => [
  { key: "date", label: "Date", type: "date" },
  { key: "name", label: "Name", type: "text" },
  { key: "phone", label: "Phone", type: "text" },
  { key: "reference", label: "Reference", type: "select" },
  { key: "architect_name", label: "Architect", type: "select" },
  { key: "stage", label: "Stage", type: "select", get: (r) => r.stage || "New" },
  { key: "division", label: divisionLabel, type: "select" },
  { key: "priority", label: "Priority", type: "select" },
  { key: "follow_up_date", label: "Follow up", type: "date" },
  { key: "assigned_to", label: "Attended by", type: "select" },
  { key: "location", label: "Location", type: "text" },
  { key: "value", label: "Value", type: "number" },
];

// Heading clicks (useTableSort): dates, numbers and amounts start newest / biggest first.
// Lightning's standard list views (docs/LIST_VIEWS.md). The last one is the fallback.
const LEAD_VIEWS = [
  { id: "recent", scope: "recent", label: "Recently viewed" },
  { id: "mine_open", scope: "mine_open", label: "My open leads" },
  { id: "not_contacted", scope: "not_contacted", label: "New, not contacted" },
  { id: "all", scope: "all", label: "All leads" },
];

const VIEW_EMPTY_HINT = {
  recent: "Leads you open (timeline, edit) show up here, the latest first.",
  mine_open: "No open leads are assigned to you. Leads that are won or lost leave this view.",
  not_contacted: "Every new lead has been called, messaged or met. A lead leaves this view at its first contact.",
};

const LEADS_SORT = { date: { first: "desc" }, follow_up_date: { first: "desc" }, value: { first: "desc" } };

export default function Leads() {
  const [rows, setRows] = useState([]);
  const [architects, setArchitects] = useState([]);
  const [staff, setStaff] = useState([]);
  const [loading, setLoading] = useState(true);
  const [search, setSearch] = useState("");
  const [fStage, setFStage] = usePersistedState("leads.stage", "All");
  const [boardView, setBoardView] = usePersistedState("leads.boardView", false);
  const [show, setShow] = useState(false);
  const [quickAdd, setQuickAdd] = useState(false);       // configurable Quick Add (forms engine)
  const [detailLead, setDetailLead] = useState(null);   // configurable Detailed Edit
  const [editing, setEditing] = useState(null);
  const [saving, setSaving] = useState(false);
  const [abandonPrompt, setAbandonPrompt] = useState(false);   // "Save as draft or discard?" on closing a half-filled New Lead
  const [draftSaving, setDraftSaving] = useState(false);
  const [users, setUsers] = useState([]);
  const { defs: customFieldDefs } = useCustomFields("lead");
  const [customFilters, setCustomFilters] = useState({});
  const { divisions, divisionLabel } = useTenantConfig();
  // The Filters panel's choices come from the server (GET /leads/filter-options): the page only holds one page of leads.
  const [filterOptions, setFilterOptions] = useState({});
  const COLUMNS = useMemo(() => baseColumns(divisionLabel).map((c) => (
    c.type === "select" && Array.isArray(filterOptions?.[c.key]) ? { ...c, options: filterOptions[c.key] } : c
  )), [divisionLabel, filterOptions]);
  const cf = useColumnFilters("leads", COLUMNS);
  const { values: pick } = usePicklists();
  const [fDivision, setFDivision] = usePersistedState("leads.division", "All");
  const [searchParams, setSearchParams] = useSearchParams();
  const navigate = useNavigate();
  const [showImport, setShowImport] = useState(false);
  const { user, canDo } = useAuth();
  const canCreate = canDo("leads", "create");
  const canEdit = canDo("leads", "edit");
  const withWhyLost = useWhyLost();
  // One customer, many leads: a number with an open lead in the same division asks "new enquiry?" first.
  const [withOpenLeadCheck, openLeadDialog] = useOpenLeadCheck(navigate);
  const lv = useListViews("leads", LEAD_VIEWS);
  const scope = lv.current.scope || "all";
  const lw = useWorkflow("lead", DEFAULT_STAGES);
  const STAGES = lw.labels;
  const isKnownStage = lw.isKnownStage;
  const canDelete = canDo("leads", "delete");
  // Making a quotation moves the lead to Quoted: the server asks for Leads edit and Quotations create.
  const canQuote = canEdit && canDo("quotes", "create");
  const [quoting, setQuoting] = useState("");
  const createQuote = async (l) => {
    if (quoting) return;
    setQuoting(l.id);
    try {
      const { data: q } = await api.post(`/convert/lead-to-quote/${l.id}`);
      toast.success(`Quotation ${q.quote_no || ""} created`);
      navigate(q.id ? `/quotes/ws/${q.id}` : "/quotes");
    } catch (e) {
      toast.error(formatApiError(e.response?.data?.detail) || "Couldn't create the quotation");
    } finally {
      setQuoting("");
    }
  };
  // Leads stages are tenant-configurable (Admin → Workflows), so unlike a
  // fixed enum there's no name to hardcode a color for — only terminal/won
  // (set by the workflow itself) says anything universal about a stage.
  // Colour by meaning (lib/statusColors.js): a closed stage is won green or
  // lost red, the rest by what its name says (Quoted amber, Negotiation purple…).
  const stageTone = (s) => toneOf(s, lw.stageOf(s));
  const isClosedStage = (s) => Boolean(lw.stageOf(s)?.terminal) || ["Won", "Lost"].includes(s);
  // null = the inline "new architect" sub-form is closed. It lives in its own
  // state so opening or cancelling it never touches `form` — the lead being
  // edited keeps every unsaved field the user has already typed.
  const [archDraft, setArchDraft] = useState(null);
  const [archSaving, setArchSaving] = useState(false);
  // `team_id` is intentionally absent: the Team row was removed from this
  // modal. It stays on the Lead record (CSV export still reads it) and rides
  // through untouched on edit via the `...l` spread in openEdit below.
  const empty = {
    date: todayIST(), name: "", first_name: "", surname: "", phone: "", phone_country_code: "+91",
    check_with_manager: false, source: "Walk-in",
    architect_id: "", architect_name: "",
    reference: "", reference_type: "", reference_id: "", attended_by: "", confidence_level: "",
    stage: "New", follow_up_date: todayIST(), remarks_history: [], assigned_to: "", assigned_to_id: "", value: 0,
    custom_fields: {},
    division: "", email: "", whatsapp: "", location: "", address: "", map_link: "", requirement: "", priority: "Medium", next_action: "",
  };
  const [form, setForm] = useState(empty);

  const [loadError, setLoadError] = useState(null);
  // Leads come one page at a time (docs/LEADS_PAGING.md); `load` reads the page (or the board) again after a change.
  const [reloadKey, setReloadKey] = useState(0);
  const load = () => setReloadKey((k) => k + 1);
  useEffect(() => {
    api.get("/leads/filter-options").then(({ data }) => setFilterOptions(data || {})).catch(() => setFilterOptions({}));
    api.get("/architects").then(({ data }) => setArchitects(data)).catch(() => setArchitects([]));
    api.get("/staff").then(({ data }) => setStaff(data)).catch(() => setStaff([]));
    api.get("/users/directory").then(({ data }) => setUsers(data)).catch(() => setUsers([]));
  }, []);
  const userName = (id) => users.find((u) => u.id === id)?.name || "";

  const architectOptions = useMemo(() => architects.map((a) => ({
    id: a.id,
    name: a.name,
    label: (a.type === "Architect" ? "Ar. " : "") + a.name,
    sub: [a.phone, a.firm].filter(Boolean).join(" · "),
    assignedTo: a.assigned_to,
  })), [architects]);

  const staffOptions = useMemo(() => staff.map((s) => ({
    id: s.id,
    name: s.name || s.username,
    label: s.name || s.username,
    sub: s.username && s.username !== s.name ? `@${s.username}` : "",
  })), [staff]);

  const phoneCheck = useMemo(() => validatePhoneForCountry(form.phone, form.phone_country_code), [form.phone, form.phone_country_code]);
  const waCheck = useMemo(() => validateIndianPhone(form.whatsapp), [form.whatsapp]);

  // Finding the customer (docs/UI_BASELINE.md, as on Log Visitor): the mobile number first. A number that already
  // belongs to a customer, an earlier lead or a walk-in offers that person ("Use this customer"); without the number to
  // hand, "Find them by name" opens the customer search. One way in, not three (the old top search box, the name-match
  // popup and the phone-lookup name prompt are gone).
  const [findByName, setFindByName] = useState(false);
  const [phoneOwner, setPhoneOwner] = useState(null);
  const ownerTimer = useRef(null);
  useEffect(() => {
    setPhoneOwner(null);
    clearTimeout(ownerTimer.current);
    if (!show || editing || form.customer_id) return;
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
  }, [show, editing, phoneCheck.normalized, phoneCheck.valid, form.customer_id]); // eslint-disable-line react-hooks/exhaustive-deps
  const usePhoneOwner = () => {
    if (!phoneOwner) return;
    setForm((f) => fromCustomer(f, phoneOwner));
    setPhoneOwner(null);
  };
  // 2. The architect once: with Source Architect, the architect picked is the Reference too, so the Reference box
  // folds to one line unless someone else referred them ("Someone else referred them").
  const [refOther, setRefOther] = useState(false);

  // Old links (/leads?open=<id>) open the lead's own page.
  useEffect(() => {
    const id = searchParams.get("open");
    if (id) navigate(`/leads/${id}`, { replace: true });
  }, [searchParams]);   // eslint-disable-line react-hooks/exhaustive-deps
  const openLead = (l) => navigate(`/leads/${l.id}`);
  // /leads?edit=<id>&back=1 (Edit on the lead's page) opens the edit form, and saving or closing it goes back there.
  const backTo = useRef("");
  useEffect(() => {
    const id = searchParams.get("edit");
    if (!id || loading) return;
    const back = searchParams.get("back") ? `/leads/${id}` : "";
    const edit = (l) => { backTo.current = back; openEdit(l); };
    const l = rows.find((r) => r.id === id);
    if (l) edit(l);
    else {
      // Not in the list's rows (an older lead past the list's limit): read that one lead and edit it.
      api.get(`/leads/${id}/context`, { skipCache: true })
        .then(({ data }) => edit(data.lead))
        .catch(() => { toast.error("Couldn't open this lead to edit"); if (back) navigate(back); });
    }
    searchParams.delete("edit"); searchParams.delete("back");
    setSearchParams(searchParams, { replace: true });
  }, [searchParams, loading]);   // eslint-disable-line react-hooks/exhaustive-deps
  const leaveEdit = () => {
    const to = backTo.current;
    backTo.current = "";
    if (to) navigate(to);
  };
  // /leads?new=1&customer_id=<id> ("New lead" on a customer's page): the full form, filled with that customer. Another
  // enquiry from the same customer is its own lead (docs/MULTIPLE_LEADS.md).
  useEffect(() => {
    if (searchParams.get("new") !== "1") return;
    const cid = searchParams.get("customer_id");
    searchParams.delete("new"); searchParams.delete("customer_id");
    setSearchParams(searchParams, { replace: true });
    if (!canCreate) return;
    if (!cid) { openNew(); return; }
    Promise.all([
      api.get(`/customers/${cid}/context`, { skipCache: true }),
      // Who referred them last time (`recent`): the customer search finds a customer by id too.
      api.get(`/customers/search?q=${encodeURIComponent(cid)}`, { skipCache: true }).catch(() => ({ data: [] })),
    ])
      .then(([{ data }, found]) => {
        const c = data?.customer || {};
        const recent = (found.data || []).find((x) => x.id === (c.id || cid))?.recent;
        setEditing(null); setArchDraft(null); setAbandonPrompt(false);
        setForm(fromCustomer({ ...empty, email: c.email || "", address: c.address || "" },
                             { ...c, id: c.id || cid, name: c.name || "", phone: c.phone || "", recent }));
        setShow(true);
      })
      .catch(() => { toast.error("Couldn't read that customer"); openNew(); });
  }, [searchParams]);   // eslint-disable-line react-hooks/exhaustive-deps
  // /leads?quick=1 (the sidebar's "Quick add lead") opens the Quick Add form once and tidies the address.
  useEffect(() => {
    if (searchParams.get("quick") !== "1") return;
    if (canCreate) setQuickAdd(true);
    searchParams.delete("quick");
    setSearchParams(searchParams, { replace: true });
  }, [searchParams]);   // eslint-disable-line react-hooks/exhaustive-deps
  // The chosen list view, the search box, the chips, the Filters panel and the sorted heading all go to the server,
  // which answers one page (lib/leadsPaging.js, backend/lead_paging.py): "Recently viewed" in the order opened,
  // "My open" = assigned to me and not won or lost, "New, not contacted" most urgent first.
  const recentIds = lv.recentIds;
  const [searchSent, setSearchSent] = useState("");
  useEffect(() => {
    const t = setTimeout(() => setSearchSent(search), 300);
    return () => clearTimeout(t);
  }, [search]);
  const sorter = useTableSort("leads", LEADS_SORT);
  const base = useMemo(() => ({
    view: scope, recentIds, search: searchSent, division: fDivision, columns: cf.values, custom: customFilters,
  }), [scope, recentIds, searchSent, fDivision, cf.values, customFilters]);
  const queryKey = JSON.stringify([base, boardView ? "" : fStage, boardView ? null : sorter.sort, boardView]);
  // A new search, filter or sort starts again at page 1.
  const [pageState, setPageState] = useState({ key: "", page: 1 });
  // Ticked rows for a bulk action (docs/BULK_ACTIONS.md); a new search, filter or sort starts with none ticked.
  const [selected, setSelected] = useState(() => new Set());
  useEffect(() => { setSelected(new Set()); }, [queryKey]);
  const page = pageState.key === queryKey ? pageState.page : 1;
  const setPage = (n) => setPageState({ key: queryKey, page: n });
  const [total, setTotal] = useState(0);
  const [valueTotal, setValueTotal] = useState(0);
  const [stageCounts, setStageCounts] = useState([]);
  const [board, setBoard] = useState({});            // stage -> { rows, page }: the cards each column has loaded
  const stagesKey = STAGES.join("|");
  const reqRef = useRef(0);
  useEffect(() => {
    const req = ++reqRef.current;
    const mine = () => req === reqRef.current;
    setLoading(true);
    setLoadError(null);
    const fail = (e) => {
      if (!mine()) return;
      setLoadError(e?.response?.status === 401 || e?.response?.status === 403 ? "unauthorized" : "error");
      setLoading(false);
    };
    const read = (params) => api.get(`/leads?${leadsQuery(params)}`, { skipCache: true }).then(({ data }) => data || {});
    if (!boardView) {
      read({ ...base, stage: fStage, sort: sorter.sort, page, size: PAGE_SIZE }).then((data) => {
        if (!mine()) return;
        setRows(data.rows || []);
        setTotal(data.total || 0);
        setValueTotal(data.value_total || 0);
        setLoading(false);
      }).catch(fail);
      return;
    }
    // The board: every column's count and value, then its first cards (the stage chip doesn't apply: the columns ARE
    // the stage split).
    Promise.all([read({ ...base, size: 1, facets: "stage" }), ...STAGES.map((s) => read({ ...base, stage: s, size: BOARD_SIZE }))])
      .then(([head, ...cols]) => {
        if (!mine()) return;
        setBoard(Object.fromEntries(STAGES.map((s, i) => [s, { rows: cols[i].rows || [], page: 1 }])));
        setStageCounts(head.stages || []);
        setTotal(head.total || 0);
        setValueTotal(head.value_total || 0);
        setLoading(false);
      }).catch(fail);
  }, [queryKey, page, reloadKey, stagesKey]); // eslint-disable-line react-hooks/exhaustive-deps
  const [moreLoading, setMoreLoading] = useState("");
  const loadMore = async (s) => {
    if (moreLoading) return;
    const next = (board[s]?.page || 1) + 1;
    const req = reqRef.current;                       // the board this page belongs to
    setMoreLoading(s);
    try {
      const { data } = await api.get(`/leads?${leadsQuery({ ...base, stage: s, size: BOARD_SIZE, page: next })}`, { skipCache: true });
      // The search or a filter changed (or the board reloaded) while this page was on its way: it belongs to the
      // old board, so it's dropped rather than mixed into the new one.
      if (req !== reqRef.current) return;
      setBoard((b) => {
        const have = b[s]?.rows || [];
        const ids = new Set(have.map((x) => x.id));
        return { ...b, [s]: { rows: [...have, ...((data?.rows) || []).filter((x) => !ids.has(x.id))], page: next } };
      });
    } catch {
      if (req === reqRef.current) toast.error("Couldn't load more leads");
    } finally { setMoreLoading(""); }
  };
  const boardCards = useMemo(() => Object.values(board).flatMap((c) => c.rows || []), [board]);
  // Is the list narrowed by anything? Then an empty answer means "nothing matches", not "no leads yet".
  const narrowed = scope !== "all" || !!String(searchSent).trim() || fDivision !== "All" || (!boardView && fStage !== "All")
    || (cf.active || []).length > 0 || Object.values(customFilters).some(Boolean);

  // What a saved view keeps: the filters and the layout (not the search box, which isn't kept between visits).
  const viewFilters = { scope, division: fDivision, stage: fStage, custom: customFilters, columns: cf.values };
  const layout = boardView ? "board" : "table";
  const viewDirty = viewIsDirty(lv.current, viewFilters, layout);
  const applyView = (v) => {
    const builtin = LEAD_VIEWS.some((b) => b.id === v.id);    // a built-in clears the filters, keeps the layout
    const f = builtin ? {} : (v.filters || {});
    setFDivision(f.division || "All");
    setFStage(f.stage || "All");
    setCustomFilters(f.custom || {});
    cf.setValues(f.columns || {});
    if (!builtin) setBoardView((v.layout || "table") === "board");
  };
  // The remembered saved view once loaded, or "All …" after the chosen view was deleted.
  const { toApply, applied } = lv;
  useEffect(() => {
    if (!toApply) return;
    applyView(toApply);
    applied();
  }, [toApply]); // eslint-disable-line react-hooks/exhaustive-deps
  // Opening a lead (its record page records that itself; here the edit and detailed forms) puts it at the top of
  // "Recently viewed".
  const markViewed = lv.markViewed;
  useEffect(() => { if (detailLead?.id) markViewed(detailLead.id); }, [detailLead?.id, markViewed]);
  useEffect(() => { if (editing?.id) markViewed(editing.id); }, [editing?.id, markViewed]);

  const [dragId, setDragId] = useState(null);
  const onBoardDrop = async (stage) => {
    if (!dragId || !canEdit) { setDragId(null); return; }
    const l = [...rows, ...boardCards].find((x) => x.id === dragId);
    setDragId(null);
    if (!l || l.stage === stage) return;
    await updateStage(l, stage).catch(() => {});
  };

  const today = todayIST();
  // The "Not contacted" chips move from waiting to due soon to overdue as the minutes pass.
  const [nowTick, setNowTick] = useState(() => new Date());
  useEffect(() => {
    const t = setInterval(() => setNowTick(new Date()), 60000);
    return () => clearInterval(t);
  }, []);

  const openNew = () => { setEditing(null); setForm(empty); setArchDraft(null); setAbandonPrompt(false); setFindByName(false); setRefOther(false); setShow(true); };
  const openEdit = (l) => {
    setEditing(l);
    const legacy = splitLegacyName(l.name);
    setForm({
      ...empty, follow_up_date: "", ...l,
      first_name: l.first_name || legacy.first_name,
      surname: l.surname || legacy.surname,
      phone_country_code: l.phone_country_code || "+91",
      custom_fields: l.custom_fields || {}, remarks_history: l.remarks_history || [],
    });
    setArchDraft(null);
    setFindByName(false);
    setRefOther(false);
    setShow(true);
  };

  // The architect is entered once (docs/VISITOR_TO_LEAD.md "Reference picker"): picking them under Source Architect
  // also makes them the Reference (when the Reference is still empty, the source repeated, or the architect picked
  // before), and picking an architect as the Reference fills the Architect box (Source moves from the default
  // "Walk-in" to Architect, never over a source someone chose).
  const staffFromArchitect = (f, archId) => {
    const opt = architectOptions.find((a) => a.id === archId);
    if (f.assigned_to_id || !opt?.assignedTo) return {};
    const match = staffOptions.find((s) => s.name.toLowerCase() === opt.assignedTo.toLowerCase());
    return match ? { assigned_to_id: match.id, assigned_to: match.name } : {};
  };
  const withArchitect = (f, id, name) => {
    const next = { ...f, architect_id: id || "", architect_name: id ? name || "" : "", ...(id ? staffFromArchitect(f, id) : {}) };
    const ref = String(f.reference || "").trim();
    const refIsArchitect = f.reference_type === "architect" && (!f.reference_id || f.reference_id === f.architect_id);
    const refIsDefault = !ref || (!f.reference_type && [String(f.source || "").trim(), "Walk-in", "Architect"].includes(ref));
    if (id && (refIsArchitect || refIsDefault)) Object.assign(next, { reference: name || "", reference_type: "architect", reference_id: id });
    if (!id && refIsArchitect) Object.assign(next, { reference: "", reference_type: "", reference_id: "" });
    return next;
  };
  const onReference = (v) => setForm((f) => {
    const next = { ...f, ...v, reference_from_last: false };
    if (v.reference_type === "architect" && v.reference_id) {
      if ((!f.source || f.source === "Walk-in") && (pick("lead_sources", "") || []).includes("Architect")) next.source = "Architect";
      if (next.source === "Architect") {
        Object.assign(next, { architect_id: v.reference_id, architect_name: v.reference, ...staffFromArchitect(f, v.reference_id) });
      }
    }
    return next;
  });
  // A returning customer picked on the form: where they're from and who referred them on their last lead or walk-in
  // (GET /customers/search `recent`) fill what's still empty, so the architect isn't typed again.
  const fromCustomer = (f, c) => {
    const r = c.recent || {};
    // A person known only from a walk-in has no customer yet (`id` ""): the lead's save makes it.
    let next = { ...f, ...splitLegacyName(c.name), name: c.name, phone: c.phone || f.phone, customer_id: c.id || "",
                 phone_country_code: c.phone_country_code || f.phone_country_code || "+91" };
    if (!String(next.location || "").trim() && r.location) next.location = r.location;
    const ref = String(next.reference || "").trim();
    if (!ref && r.architect_id && architects.some((a) => a.id === r.architect_id)) {
      if ((pick("lead_sources", "") || []).includes("Architect") && (!next.source || next.source === "Walk-in")) next.source = "Architect";
      next = next.source === "Architect" ? withArchitect(next, r.architect_id, r.architect_name)
        : { ...next, reference: r.architect_name, reference_type: "architect", reference_id: r.architect_id };
      next.reference_from_last = true;
    } else if (!ref && r.reference) {
      next = { ...next, reference: r.reference, reference_type: r.reference_type || "", reference_id: r.reference_id || "",
               reference_from_last: true };
    }
    return next;
  };

  // "+ Create …" in the architect picker. Posts to the same /architects
  // endpoint the Architects page uses, with type "Architect" — the field that
  // distinguishes an architect from a Builder/Designer/Vendor contact — then
  // selects the result. setForm is functional so nothing else the user has
  // typed into the lead form is lost.
  const saveArchitect = async () => {
    if (archSaving) return;
    const name = archDraft.name.trim();
    if (!name) return toast.error("Architect name is required");
    const phoneOk = validateIndianPhone(archDraft.phone);
    if (!phoneOk.valid) return toast.error(phoneOk.message);
    setArchSaving(true);
    try {
      const { data } = await api.post("/architects", {
        name, phone: phoneOk.normalized, firm: archDraft.firm.trim(),
        email: archDraft.email.trim(), type: "Architect",
      });
      setArchitects((p) => [data, ...p]);
      setForm((f) => withArchitect(f, data.id, data.name));
      setArchDraft(null);
      toast.success("Architect created");
    } catch (e) {
      toast.error(formatApiError(e.response?.data?.detail) || "Could not create architect");
    } finally {
      setArchSaving(false);
    }
  };

  const save = async () => {
    if (saving) return;
    if (!form.first_name.trim()) return toast.error("First name is required");
    // An older lead saved before Location was asked for can still be edited without one (as the server allows).
    if (!form.location.trim() && (!editing || String(editing.location || "").trim())) return toast.error("Location is required");
    if (!phoneCheck.valid) { toast.error(phoneCheck.message); return; }
    if (!form.check_with_manager && !form.phone.trim()) {
      return toast.error('Phone number is required (or tick "Check with manager")');
    }
    if (!form.source.trim()) return toast.error("Source is required");
    if (!editing && !form.reference.trim() && !(form.source === "Architect" && form.architect_id)) return toast.error("Reference is required");
    if (!waCheck.valid) { toast.error(`WhatsApp: ${waCheck.message}`); return; }
    if (form.email && !/^[^@\s]+@[^@\s]+\.[A-Za-z]{2,}$/.test(form.email.trim())) { toast.error("Enter a valid email address"); return; }
    const closed = ["won", "lost"].includes(String(form.stage || "").toLowerCase());
    if (!closed && !form.follow_up_date) toast.warning("No follow-up date — this lead will show under 'No follow-up date' until one is set.");
    // An existing lead's follow-up legitimately falls into the past once it's
    // overdue, and editing other fields on it must not be blocked by that — so
    // this only fires when the date is being newly set/changed to a past one,
    // not when it was already in the past before this edit started.
    if (form.follow_up_date && form.follow_up_date < todayIST()
        && form.follow_up_date !== (editing?.follow_up_date || "")) {
      return toast.error("Follow-up date can't be in the past");
    }
    setSaving(true);
    const { reference_from_last, ...rest } = form;   // eslint-disable-line no-unused-vars
    const payload = { ...rest, phone: phoneCheck.normalized, whatsapp: waCheck.normalized, email: (form.email || "").trim() };
    try {
      if (editing) {
        // Marked Lost here? The server asks why; the question pops up and the save goes again with the reason.
        if (!await withOpenLeadCheck((dup) => withWhyLost((extra) => api.put(`/leads/${editing.id}`, { ...payload, ...dup, ...extra })))) return;
        toast.success("Lead updated");
      } else {
        if (!await withOpenLeadCheck((dup) => api.post("/leads", { ...payload, ...dup }))) return;
        toast.success("Lead added");
      }
      setShow(false); setEditing(null); setForm(empty); load();
      if (editing) leaveEdit();
    } catch (e) {
      toast.error(formatApiError(e.response?.data?.detail) || "Save failed");
    } finally {
      setSaving(false);
    }
  };

  // Closing a half-filled New Lead (X, backdrop, Cancel) prompts instead of
  // silently losing what was typed. Editing an existing lead, or an untouched
  // blank form, closes immediately — nothing to lose either way.
  const attemptClose = () => {
    if (!editing && isLeadFormDirty(form)) { setAbandonPrompt(true); return; }
    setShow(false);
    if (editing) leaveEdit();
  };
  const discardDraft = () => {
    setAbandonPrompt(false); setShow(false); setEditing(null); setForm(empty); setArchDraft(null);
  };
  // Saves whatever was typed as a real (if sparsely filled) lead — filling
  // in placeholders only for what LeadCreate actually requires server-side
  // (name, source, reference, and phone unless check_with_manager) — so
  // nobody loses a half-finished lead just because they got interrupted.
  const saveDraft = async () => {
    if (draftSaving) return;
    setDraftSaving(true);
    const phone = phoneCheck.valid ? phoneCheck.normalized : "";
    try {
      const { reference_from_last, ...rest } = form;   // eslint-disable-line no-unused-vars
      const saved = await withOpenLeadCheck((dup) => api.post("/leads", {
        ...dup,
        ...rest,
        first_name: form.first_name.trim() || "Draft",
        surname: form.surname.trim() || "Lead",
        source: form.source?.trim() || "Walk-in",
        reference: form.reference.trim() || "Draft",
        phone,
        check_with_manager: form.check_with_manager || !phone,
        whatsapp: waCheck.valid ? waCheck.normalized : "",
        email: (form.email || "").trim(),
      }));
      if (!saved) return;
      toast.success("Saved as a draft — come back and finish it later");
      setAbandonPrompt(false); setShow(false); setEditing(null); setForm(empty); setArchDraft(null);
      load();
    } catch (e) {
      toast.error(formatApiError(e.response?.data?.detail) || "Could not save draft");
    } finally {
      setDraftSaving(false);
    }
  };

  // Sends ONLY the stage — never `{...l, stage}`. `l` is a read-shaped snapshot
  // from the last GET /leads, so resending it whole re-writes every other field
  // from that snapshot: any edit landed since (a rename from this modal, another
  // rep's edit, a value/assignment change) is silently reverted, and the
  // remarks_history that _lead_out synthesizes from a legacy `remarks` string
  // gets materialized with the acting user forged in as its author. PUT /leads
  // is a partial update ($set on exactly the keys sent — see
  // validate_partial_update, which only validates fields the caller changed),
  // so one key is the correct payload for a one-field edit.
  // The workflow's gates (required fields, allowed next stages) are enforced
  // server-side; a refusal comes back as a 400 whose message says what to fix.
  const updateStage = async (l, stage) => {
    let res;
    try {
      res = await withWhyLost((extra) => api.put(`/leads/${l.id}`, { stage, ...extra }));   // Lost asks why
    } catch (e) {
      toast.error(stageErrorMessage(e));
      throw e;
    }
    if (!res) throw new Error("cancelled");          // closed the question: the Path stays where it was
    const { data } = res;
    const patch = { stage: data.stage, stage_history: data.stage_history, stage_entered_at: data.stage_entered_at,
                    lost_reason: data.lost_reason, lost_note: data.lost_note };
    setRows((p) => p.map((x) => x.id === l.id ? { ...x, ...patch } : x));
    load();                                          // the page, the board's columns and their counts move with it
  };
  const remove = async (id) => { if (!window.confirm("Delete?")) return; await api.delete(`/leads/${id}`); load(); };

  const exportCsv = async () => {
    const { data } = await api.get("/leads/export.csv", { skipCache: true, responseType: "blob" });
    const blob = new Blob([data], { type: "text/csv;charset=utf-8" });
    const a = document.createElement("a");
    a.href = URL.createObjectURL(blob);
    a.download = `leads_${todayIST()}.csv`;
    a.click();
    URL.revokeObjectURL(a.href);
  };

  return (
    <>
      <Topbar
        title="Leads"
        subtitle={`${total.toLocaleString("en-IN")} leads · pipeline ${inrFull(valueTotal)}`}
        onAdd={canCreate ? openNew : undefined}
        addLabel="Add Lead"
        actions={
          <>
            {canCreate && <button onClick={() => navigate("/leads/assistant")} className="px-3 py-1.5 rounded-lg border border-[var(--color-border)] text-sm font-semibold hover:bg-[var(--color-surface-muted)] inline-flex items-center gap-1.5" data-testid="leads-assistant"><Mic size={14} /> Lead assistant</button>}
            {canCreate && <button onClick={() => setQuickAdd(true)} className="px-3 py-1.5 rounded-lg border border-[var(--color-border)] text-sm font-semibold hover:bg-[var(--color-surface-muted)]" data-testid="leads-quick-add">Quick add</button>}
            {canDo("leads", "export") && <button onClick={exportCsv} title="Export CSV" className="p-2 rounded-lg hover:bg-[var(--color-surface-muted)] text-[var(--color-text-muted)]" data-testid="leads-export"><Download size={16} /></button>}
            <button onClick={() => setShowImport(true)} title="Import CSV" className="p-2 rounded-lg hover:bg-[var(--color-surface-muted)] text-[var(--color-text-muted)]" data-testid="leads-import-open"><Upload size={16} /></button>
          </>
        }
      />
      <SectionTabs group="leads" />
      <div className="p-3 sm:p-6" data-testid="leads-page">
        <div className="flex items-end justify-between gap-3 mb-3">
          <ListViewPicker objectLabel="Leads" lv={lv} builtins={LEAD_VIEWS} filters={viewFilters} layout={layout}
                          dirty={viewDirty} onApply={applyView} canShare={user?.role === "admin"} testid="leads-list-view" />
          <div className="flex items-center gap-2 shrink-0">
          <ColorKey />
          <div className="flex items-center gap-1 shrink-0 bg-[var(--color-surface-muted)] rounded-lg p-1">
            <button type="button" onClick={() => setBoardView(false)} title="Table view"
                    className={`p-1.5 rounded-md ${!boardView ? "bg-[var(--color-surface)] shadow-sm text-[var(--color-text)]" : "text-[var(--color-text-muted)]"}`}
                    data-testid="leads-view-table"><List size={15} /></button>
            <button type="button" onClick={() => setBoardView(true)} title="Board view"
                    className={`p-1.5 rounded-md ${boardView ? "bg-[var(--color-surface)] shadow-sm text-[var(--color-text)]" : "text-[var(--color-text-muted)]"}`}
                    data-testid="leads-view-board"><LayoutGrid size={15} /></button>
          </div>
          </div>
        </div>
        <div className="flex flex-wrap gap-2 mb-3">
          <input placeholder="Search name, phone, email, remarks…" value={search} onChange={(e) => setSearch(e.target.value)} className="px-3 py-2 rounded-lg bg-[var(--color-surface)] border border-[var(--color-border)] text-sm outline-none focus:border-[var(--color-primary)] w-full sm:w-72" data-testid="leads-search" />
          <select aria-label={`Filter by ${divisionLabel.toLowerCase()}`} value={fDivision} onChange={(e) => setFDivision(e.target.value)} className="px-3 py-2 rounded-lg bg-[var(--color-surface)] border border-[var(--color-border)] text-sm" data-testid="leads-division-filter">
            <option value="All">All divisions</option>
            {divisions.map((d) => <option key={d.id} value={d.slug}>{d.slug}</option>)}
          </select>
          {!boardView && (
            <select aria-label="Filter by stage" value={fStage} onChange={(e) => setFStage(e.target.value)} className="px-3 py-2 rounded-lg bg-[var(--color-surface)] border border-[var(--color-border)] text-sm">
              <option value="All">All</option>
              {STAGES.map((s) => <option key={s} value={s}>{s}</option>)}
            </select>
          )}
          {customFieldDefs.filter((d) => d.show_filter).map((d) => (
            <select key={d.key} aria-label={d.label} value={customFilters[d.key] || ""} title={d.label}
                    onChange={(e) => setCustomFilters((p) => ({ ...p, [d.key]: e.target.value }))}
                    className="px-3 py-2 rounded-lg bg-[var(--color-surface)] border border-[var(--color-border)] text-sm">
              <option value="">{d.label}: All</option>
              {d.type === "select"
                ? (d.options || []).map((o) => <option key={o} value={o}>{o}</option>)
                : d.type === "boolean"
                  ? ["true", "false"].map((o) => <option key={o} value={o}>{o}</option>)
                  : null}
            </select>
          ))}
        </div>
        <div className="mb-4">
          <ColumnFilters filters={cf} rows={rows} shown={total} of={false} testid="leads-filters" />
        </div>

        {loadError ? (
          <ErrorState
            title={loadError === "unauthorized" ? "You don't have access to Leads" : "Couldn't load leads"}
            hint={loadError === "unauthorized" ? undefined : "The leads list didn't load — check your connection and try again."}
            onRetry={loadError === "unauthorized" ? undefined : load}
          />
        ) : boardView ? (
          loading ? (
            <div className="flex gap-4 overflow-x-auto pb-4">
              {STAGES.map((s) => (
                <div key={s} className="w-[280px] shrink-0 bg-[var(--color-surface-muted)] rounded-[var(--radius-lg)] p-3 min-h-[400px]">
                  <Skeleton className="h-4 w-20 mb-3" />
                  <Skeleton className="h-20 w-full mb-2" />
                  <Skeleton className="h-20 w-full" />
                </div>
              ))}
            </div>
          ) : total === 0 ? (
            narrowed ? (
              <EmptyState icon={Sparkles} title="No leads in this view" hint={VIEW_EMPTY_HINT[scope] || "Nothing matches these filters. Clear them, or pick another list view."} />
            ) : (
              <EmptyState icon={Sparkles} title="No leads yet" hint="New leads you add or capture will show up here."
                tip="Got a call, a message or a referral? Tap “Quick add” and type the name and phone number." tour="lead" />
            )
          ) : (
          <>
          {/* Kanban board — desktop/tablet. Below md, a stacked list (below)
              is the real fallback view, not just horizontal scroll. */}
          <div className="hidden md:flex gap-4 overflow-x-auto pb-4">
            {STAGES.map((s) => {
              const items = board[s]?.rows || [];
              const facet = stageFacet(stageCounts, s);
              return (
                <div
                  key={s}
                  onDragOver={(e) => e.preventDefault()}
                  onDrop={() => onBoardDrop(s)}
                  className={`w-[280px] shrink-0 bg-[var(--color-surface-muted)] rounded-2xl p-3 min-h-[400px] border-t border-transparent ${toneAccentClass(stageTone(s))}`}
                  data-testid={`lead-kanban-col-${s}`}
                >
                  <div className="flex items-center justify-between px-1 mb-3">
                    <div className="flex items-center gap-2">
                      <span className={toneDotClass(stageTone(s))} aria-hidden="true" />
                      <span className="font-heading font-semibold text-[var(--color-text)] text-sm">{s}</span>
                      <span className="text-xs text-[var(--color-text-muted)] font-mono" data-testid={`lead-kanban-count-${s}`}>{facet.count}</span>
                    </div>
                    <span className="text-[11px] font-mono font-semibold text-[var(--color-text-muted)]">{inr(facet.value)}</span>
                  </div>
                  <div className="space-y-2">
                    {items.map((l) => {
                      const prob = lw.probabilityOf(l.stage);
                      return (
                        <div
                          key={l.id}
                          draggable={canEdit}
                          onDragStart={() => canEdit && setDragId(l.id)}
                          onDragEnd={() => setDragId(null)}
                          className={`group relative bg-[var(--color-surface)] border border-[var(--color-border)] ${toneAccentClass(stageTone(s))} rounded-[var(--radius-lg)] p-3 ${canEdit ? "cursor-grab active:cursor-grabbing" : ""} hover:shadow-md transition-shadow ${dragId === l.id ? "kanban-card-dragging" : ""}`}
                          data-testid={`lead-kanban-card-${l.id}`}
                        >
                          <div className="absolute top-2 right-2 hidden group-hover:flex items-center gap-1 bg-[var(--color-surface)] rounded-md">
                            {canEdit && (
                              <button onClick={() => openEdit(l)} className="p-1 rounded hover:bg-[var(--color-surface-muted)] text-[var(--color-text-muted)]" title="Edit lead" data-testid={`lead-kanban-edit-${l.id}`}><Pencil size={13} /></button>
                            )}
                            {canDelete && (
                              <button onClick={() => remove(l.id)} className="p-1 rounded hover:bg-red-50 text-red-600" title="Delete lead" data-testid={`lead-kanban-delete-${l.id}`}><Trash2 size={13} /></button>
                            )}
                          </div>
                          <button type="button" onClick={() => openLead(l)} className="flex items-start justify-between gap-2 mb-1.5 pr-12 w-full text-left">
                            <div className="font-semibold text-sm text-[var(--color-text)] leading-tight">{leadDisplayName(l)}</div>
                            <GripVertical size={14} className="text-[var(--color-text-muted)] shrink-0 group-hover:opacity-0" />
                          </button>
                          <div className="flex flex-wrap items-center gap-1 mb-2">
                            {divisionsOf(l).map((d, i) => <span key={d} className={`text-[10px] px-1.5 py-0.5 rounded font-semibold ${i === 0 ? "bg-[var(--color-primary-soft)] text-[var(--color-primary)]" : "bg-[var(--color-surface-muted)] text-[var(--color-text-muted)]"}`}>{d}</span>)}
                            <LeadScoreChip score={l.smart_score} testid={`lead-kanban-score-${l.id}`} />
                            <ResponseChip lead={l} now={nowTick} closed={isClosedStage(l.stage)} />
                          </div>
                          <div className="flex items-center justify-between gap-2">
                            <DueDate date={l.follow_up_date} closed={isClosedStage(l.stage)} today={today} empty="no follow-up" icon={false} className="text-[11px] font-mono text-[var(--color-text-muted)]" testid={`lead-kanban-due-${l.id}`} />
                            <div className="flex items-center gap-1.5 shrink-0">
                              {prob != null && (
                                <span className="text-[10px] font-semibold px-1.5 py-0.5 rounded-full bg-blue-50 text-blue-700" title="Probability of closing at this stage">{prob}%</span>
                              )}
                              <span className="font-mono text-xs font-semibold text-[var(--color-text)]">{inr(l.value)}</span>
                            </div>
                          </div>
                          <div className="mt-2 pt-2 border-t border-[var(--color-border)] flex items-center justify-between text-[10px] text-[var(--color-text-muted)]">
                            <span className="font-mono">{displayPhone(l.phone, l.phone_country_code)}</span>
                            <span>{fmtDate(l.date)} · {userName(l.attended_by) || l.assigned_to}</span>
                          </div>
                        </div>
                      );
                    })}
                    {items.length === 0 && (
                      <div className="text-center text-[11px] text-[var(--color-text-muted)] py-6 border border-dashed border-[var(--color-border)] rounded-lg">
                        Drop leads here
                      </div>
                    )}
                    {items.length < facet.count && (
                      <button type="button" onClick={() => loadMore(s)} disabled={moreLoading === s}
                              className="w-full text-xs font-semibold py-2 rounded-lg border border-[var(--color-border)] bg-[var(--color-surface)] hover:bg-[var(--color-surface-muted)] disabled:opacity-60"
                              data-testid={`lead-kanban-more-${s}`}>
                        {moreLoading === s ? "Loading…" : `Load more (${facet.count - items.length} more)`}
                      </button>
                    )}
                  </div>
                </div>
              );
            })}
          </div>

          {/* Stacked list — narrow screens (real fallback, not a resized
              kanban): the same columns' cards, grouped by stage. */}
          <div className="md:hidden space-y-6">
            {STAGES.map((s) => {
              const items = board[s]?.rows || [];
              const facet = stageFacet(stageCounts, s);
              if (items.length === 0) return null;
              return (
                <div key={s}>
                  <div className="flex items-center gap-2 mb-2 px-1">
                    <StageBadge stage={s} wf={lw} />
                    <span className="text-xs text-[var(--color-text-muted)] font-mono">{facet.count} · {inr(facet.value)}</span>
                  </div>
                  <div className="space-y-2">
                    {items.map((l) => (
                      <button
                        key={l.id}
                        type="button"
                        onClick={() => openLead(l)}
                        className="w-full text-left bg-[var(--color-surface)] border border-[var(--color-border)] rounded-[var(--radius-lg)] p-3"
                        data-testid={`lead-board-list-${l.id}`}
                      >
                        <div className="flex items-center justify-between gap-2">
                          <div className="font-semibold text-sm text-[var(--color-text)]">{leadDisplayName(l)}</div>
                          <ResponseChip lead={l} now={nowTick} closed={isClosedStage(l.stage)} className="ml-auto" />
                          <span className="font-mono text-xs font-semibold text-[var(--color-text)]">{inr(l.value)}</span>
                        </div>
                        <div className="flex items-center justify-between gap-2 mt-1 text-[10px] text-[var(--color-text-muted)]">
                          <span className="font-mono">{displayPhone(l.phone, l.phone_country_code)}</span>
                          <span>{fmtDate(l.follow_up_date)}</span>
                        </div>
                      </button>
                    ))}
                    {items.length < facet.count && (
                      <button type="button" onClick={() => loadMore(s)} disabled={moreLoading === s}
                              className="w-full text-xs font-semibold py-2 rounded-lg border border-[var(--color-border)] bg-[var(--color-surface)] disabled:opacity-60"
                              data-testid={`lead-board-more-${s}`}>
                        {moreLoading === s ? "Loading…" : `Load more (${facet.count - items.length} more)`}
                      </button>
                    )}
                  </div>
                </div>
              );
            })}
          </div>
          </>
          )
        ) : (
        <>
        {canEdit && (
          <LeadBulkBar selected={selected} setSelected={setSelected} pageIds={rows.map((l) => l.id)} total={total}
                       query={{ ...base, stage: fStage, sort: sorter.sort }} staffOptions={staffOptions}
                       stages={STAGES} stageOf={lw.stageOf} onDone={load} />
        )}
        <div className="bg-[var(--color-surface)] border border-[var(--color-primary-soft)] rounded-[var(--radius-lg)] overflow-hidden">
          <div className="overflow-x-auto">
            <table className="w-full text-sm">
              <thead className="bg-[var(--color-surface-muted)]">
                <tr className="text-[11px] uppercase tracking-wider text-[var(--color-text-muted)]">
                  {canEdit && (
                    <th className="w-8 px-2 py-2.5">
                      <input type="checkbox" aria-label="Select every lead on this page" data-testid="lead-select-page"
                             checked={rows.length > 0 && rows.every((l) => selected.has(l.id))}
                             onChange={(e) => setSelected((cur) => {
                               const next = new Set(cur);
                               rows.forEach((l) => (e.target.checked ? next.add(l.id) : next.delete(l.id)));
                               return next;
                             })} />
                    </th>
                  )}
                  <SortTh sorter={sorter} k="date" className="hidden lg:table-cell text-center font-semibold px-4 py-2.5">Date</SortTh>
                  <SortTh sorter={sorter} k="name" className="text-center font-semibold px-4 py-2.5">Name</SortTh>
                  <th className="hidden md:table-cell text-center font-semibold px-4 py-2.5">Phone</th>
                  <th className="hidden lg:table-cell text-center font-semibold px-4 py-2.5">Reference</th>
                  <SortTh sorter={sorter} k="stage" className="text-center font-semibold px-4 py-2.5">Stage</SortTh>
                  <SortTh sorter={sorter} k="follow_up_date" className="hidden md:table-cell text-center font-semibold px-4 py-2.5">Follow up</SortTh>
                  <th className="hidden lg:table-cell text-center font-semibold px-4 py-2.5">Attended by</th>
                  <SortTh sorter={sorter} k="value" className="text-center font-semibold px-4 py-2.5">Value</SortTh>
                  {customFieldDefs.filter((d) => d.show_table).map((d) => (
                    <th key={d.key} className="hidden lg:table-cell text-center font-semibold px-4 py-2.5">{d.label}</th>
                  ))}
                  <th></th>
                </tr>
              </thead>
              <tbody>
                {loading && Array.from({ length: 6 }).map((_, i) => (
                  <tr key={i} className="border-t border-[var(--color-border)]">
                    {canEdit && <td className="px-2 py-3" />}
                    <td className="hidden lg:table-cell px-4 py-3"><Skeleton className="h-4 w-16" /></td>
                    <td className="px-4 py-3"><Skeleton className="h-4 w-28" /></td>
                    <td className="hidden md:table-cell px-4 py-3"><Skeleton className="h-4 w-24" /></td>
                    <td className="hidden lg:table-cell px-4 py-3"><Skeleton className="h-4 w-20" /></td>
                    <td className="hidden lg:table-cell px-4 py-3"><Skeleton className="h-4 w-20" /></td>
                    <td className="px-4 py-3"><Skeleton className="h-6 w-20" /></td>
                    <td className="hidden md:table-cell px-4 py-3"><Skeleton className="h-4 w-20" /></td>
                    <td className="hidden lg:table-cell px-4 py-3"><Skeleton className="h-4 w-20" /></td>
                    <td className="px-4 py-3"><Skeleton className="h-4 w-16 ml-auto" /></td>
                    {customFieldDefs.filter((d) => d.show_table).map((d) => (
                      <td key={d.key} className="hidden lg:table-cell px-4 py-3"><Skeleton className="h-4 w-16" /></td>
                    ))}
                    <td className="px-2 py-3"><Skeleton className="h-6 w-14" /></td>
                  </tr>
                ))}
                {!loading && rows.map((l) => {
                  const due = dueState(l.follow_up_date, today, { closed: isClosedStage(l.stage) });
                      const overdue = due === "overdue";
                  return (
                    <tr key={l.id} className={`border-t border-[var(--color-border)] hover:bg-[var(--color-surface-muted)]/50 ${due === "overdue" || due === "today" ? `row-flag--${due}` : ""}`} data-due={due}>
                      {canEdit && (
                        <td className="px-2 py-3">
                          <input type="checkbox" aria-label={`Select ${l.name || "lead"}`} data-testid={`lead-select-${l.id}`}
                                 checked={selected.has(l.id)}
                                 onChange={() => setSelected((cur) => {
                                   const next = new Set(cur);
                                   if (next.has(l.id)) next.delete(l.id); else next.add(l.id);
                                   return next;
                                 })} />
                        </td>
                      )}
                      <td className="hidden lg:table-cell px-4 py-3 text-[var(--color-text-muted)] whitespace-nowrap">{fmtDate(l.date)}</td>
                      <td className="px-4 py-3">
                        <Link to={`/leads/${l.id}`} className="font-medium text-left hover:underline" data-testid={`lead-open-${l.id}`}>{leadDisplayName(l)}</Link>
                        <div className="flex flex-wrap items-center gap-1 mt-0.5">
                          {divisionsOf(l).map((d, i) => <span key={d} className={`text-[10px] px-1.5 py-0.5 rounded font-semibold ${i === 0 ? "bg-[var(--color-primary-soft)] text-[var(--color-primary)]" : "bg-[var(--color-surface-muted)] text-[var(--color-text-muted)]"}`}>{d}</span>)}
                          {l.priority && PRIORITY_TONE[l.priority] && <span className={`text-[10px] px-1.5 py-0.5 rounded font-semibold ${PRIORITY_TONE[l.priority]}`}>{l.priority}</span>}
                          <LeadScoreChip score={l.smart_score} testid={`lead-score-${l.id}`} />
                          <ResponseChip lead={l} now={nowTick} closed={isClosedStage(l.stage)} />
                          {l.customer_id && <Link to={`/customers/${l.customer_id}`} className="text-[10px] text-[var(--color-primary)] hover:underline" title="Open the customer">Customer →</Link>}
                          {(l.shortlist || []).length > 0 && (
                            <button type="button" onClick={() => openLead(l)} className="text-[10px] px-1.5 py-0.5 rounded bg-[var(--color-surface-muted)] text-[var(--color-text-muted)]"
                                    title="Products shortlisted from the Virtual Catalogue" data-testid={`lead-shortlist-${l.id}`}>{l.shortlist.length} shortlisted</button>
                          )}
                          <span className={`md:hidden text-[10px] ${overdue ? "due--overdue" : due === "today" ? "due--today" : "text-[var(--color-text-muted)]"}`}>{l.follow_up_date ? `FU ${fmtDate(l.follow_up_date)}` : ""}</span>
                        </div>
                      </td>
                      <td className="hidden md:table-cell px-4 py-3 font-mono text-xs text-[var(--color-text-muted)]">
                        {l.phone && <span className="inline-flex items-center gap-1"><Phone size={11} className="text-[var(--color-text-muted)]" />{displayPhone(l.phone, l.phone_country_code)}</span>}
                      </td>
                      <td className="hidden lg:table-cell px-4 py-3 text-[var(--color-text-muted)]">{l.reference}</td>
                      <td className="px-4 py-3">
                        <select aria-label={`Stage of ${l.name || "lead"}`} value={l.stage || "New"} onChange={(e) => updateStage(l, e.target.value).catch(() => {})} disabled={!canEdit} className={`tone-pill tone-pill--${stageTone(l.stage || "New")} !rounded-md border border-transparent !py-1 cursor-pointer disabled:opacity-60 disabled:cursor-not-allowed`} data-tone={stageTone(l.stage || "New")} title={!canEdit ? "You don't have permission to change a lead's stage" : !isKnownStage(l.stage) ? "Legacy/imported value — pick a stage to normalize it" : undefined}>
                          {l.stage && !isKnownStage(l.stage) && <option value={l.stage}>{l.stage} (unrecognized)</option>}
                          {STAGES.map((s) => <option key={s}>{s}</option>)}
                        </select>
                      </td>
                      <td className="hidden md:table-cell px-4 py-3 whitespace-nowrap text-[var(--color-text-muted)]">
                        <DueDate date={l.follow_up_date} closed={isClosedStage(l.stage)} today={today} testid={`lead-due-${l.id}`} />
                        {l.next_action
                          ? <div className="text-[11px] text-[var(--color-text)] truncate max-w-[180px]" title={l.next_action}>{l.next_action}</div>
                          : !["Won", "Lost"].includes(l.stage) && <div className="text-[11px] text-[var(--color-danger)]">no next action</div>}
                      </td>
                      <td className="hidden lg:table-cell px-4 py-3 text-[var(--color-text-muted)]">{userName(l.attended_by) || l.assigned_to}</td>
                      <td className="px-4 py-3 text-right font-mono">{inrFull(l.value)}</td>
                      {customFieldDefs.filter((d) => d.show_table).map((d) => (
                        <td key={d.key} className="hidden lg:table-cell px-4 py-3 text-[var(--color-text-muted)]">{String((l.custom_fields || {})[d.key] ?? "")}</td>
                      ))}
                      {/* A flex `<td>` doesn't stretch to the row's full height the way a plain
                          table-cell does, so when a sibling cell wraps to two lines (follow-up
                          date + "no next action" below it), this one's icons floated near the
                          top with a gap under them. Keeping the td a plain cell (default
                          vertical-align: middle centers it against the real row height) and
                          moving the flex row onto an inner div fixes that. */}
                      <td className="px-2 py-3">
                        <div className="flex items-center gap-1">
                        {l.phone && (
                          <a href={telHref(l.phone, l.phone_country_code)} title="Call" className="p-1.5 rounded-md hover:bg-[var(--color-surface-muted)] text-[var(--color-text-muted)]" data-testid={`lead-call-${l.id}`}><Phone size={13} /></a>
                        )}
                        <WhatsAppButton phone={l.phone} context="follow-up" customerName={l.name}
                                        refType="lead" refId={l.id} testId={`lead-wa-${l.id}`} />
                        {canEdit && (
                          <button onClick={() => openEdit(l)} className="p-1.5 rounded-md hover:bg-[var(--color-surface-muted)] text-[var(--color-text-muted)]" title="Edit lead" data-testid={`lead-edit-${l.id}`}><Pencil size={13} /></button>
                        )}
                        {canEdit && (
                          <button onClick={() => setDetailLead(l)} className="p-1.5 rounded-md hover:bg-[var(--color-surface-muted)] text-[var(--color-text-muted)]" title="Detailed edit (configurable form)" aria-label={`Detailed edit for ${l.name || "lead"}`} data-testid={`lead-detail-${l.id}`}><ListChecks size={13} /></button>
                        )}
                        {canQuote && (
                          <button onClick={() => createQuote(l)} disabled={!!quoting} title={quoting === l.id ? "Creating…" : "Create quotation"} aria-label={`Create quotation for ${l.name || "lead"}`}
                                  className="p-1.5 rounded-md hover:bg-[var(--color-surface-muted)] text-[var(--color-primary)] disabled:opacity-60" data-testid={`lead-quote-${l.id}`}><FilePlus2 size={13} /></button>
                        )}
                        <button onClick={() => openLead(l)} title="Open the lead" className="p-1.5 rounded-md hover:bg-[var(--color-surface-muted)] text-[var(--color-text-muted)]" data-testid={`lead-log-${l.id}`}><MessageSquare size={13} /></button>
                        {canDelete && (
                          <button onClick={() => remove(l.id)} title="Delete" className="p-1.5 rounded-md hover:bg-[var(--danger-soft)] text-[var(--color-danger)]"><Trash2 size={13} /></button>
                        )}
                        </div>
                      </td>
                    </tr>
                  );
                })}
                {!loading && rows.length === 0 && (
                  <tr><td colSpan={(canEdit ? 10 : 9) + customFieldDefs.filter((d) => d.show_table).length}>
                    {narrowed ? (
                      <EmptyState icon={Sparkles} title="No leads in this view" hint={VIEW_EMPTY_HINT[scope] || "Nothing matches these filters. Clear them, or pick another list view."} />
                    ) : (
                    <EmptyState icon={Sparkles} title="No leads yet" hint="New leads you add or capture will show up here."
                      tip="Got a call, a message or a referral? Tap “Quick add” and type the name and phone number." tour="lead" />
                    )}
                  </td></tr>
                )}
              </tbody>
            </table>
          </div>
          {total > PAGE_SIZE && (
            <div className="flex items-center justify-between gap-2 px-4 py-2.5 border-t border-[var(--color-border)] text-xs text-[var(--color-text-muted)]" data-testid="leads-pager">
              <span data-testid="leads-pager-label">{pageLabel(page, PAGE_SIZE, total)}</span>
              <div className="flex items-center gap-1.5">
                <button type="button" onClick={() => setPage(page - 1)} disabled={loading || page <= 1}
                        className="px-3 py-1.5 rounded-md border border-[var(--color-border)] font-semibold disabled:opacity-50" data-testid="leads-page-prev">Previous</button>
                <button type="button" onClick={() => setPage(page + 1)} disabled={loading || page >= lastPage(PAGE_SIZE, total)}
                        className="px-3 py-1.5 rounded-md border border-[var(--color-border)] font-semibold disabled:opacity-50" data-testid="leads-page-next">Next</button>
              </div>
            </div>
          )}
        </div>
        </>
        )}
      </div>

      {show && (
        <div className="fixed inset-0 bg-black/40 z-50 flex items-end sm:items-center justify-center sm:p-4" onClick={attemptClose}>
          <div className="bg-[var(--color-surface)] rounded-t-2xl sm:rounded-xl border border-[var(--color-border)] w-full max-w-xl shadow-2xl max-h-[92vh] overflow-y-auto" onClick={(e) => e.stopPropagation()}>
            <div className="flex items-center justify-between px-5 py-4 border-b">
              <h3 className="font-heading font-semibold text-lg">{editing ? "Edit Lead" : "New Lead"}</h3>
              <button onClick={attemptClose} className="p-1.5 rounded-md hover:bg-[var(--color-surface-muted)]"><X size={16} /></button>
            </div>
            <div className="p-5 grid grid-cols-2 gap-4">
              {/* 1. The mobile number first: a returning customer is found from it. */}
              <div className="col-span-2">
                <label className="text-[11px] font-semibold uppercase tracking-wider text-[var(--color-text-muted)] block mb-1" htmlFor="lf-phone-input">Phone {!form.check_with_manager && "*"}</label>
                <PhoneField id="lf-phone-input" value={form.phone} code={form.phone_country_code || "+91"} invalid={!phoneCheck.valid} testId="lf-phone"
                            onChange={(phone) => setForm((f) => ({ ...f, phone }))}
                            onCodeChange={(c) => setForm((f) => ({ ...f, phone_country_code: c }))} />
                {!phoneCheck.valid && <div className="text-[11px] text-[var(--color-danger)] mt-1" data-testid="lf-phone-error">{phoneCheck.message}</div>}
                {phoneOwner && (
                  <div className="mt-1.5 text-xs bg-amber-50 border border-amber-200 rounded-lg px-2.5 py-1.5" data-testid="lf-phone-owner">
                    <span>
                      {phoneOwner.id
                        ? <>This number belongs to customer <b>{phoneOwner.name}</b>{phoneOwner.code ? ` (${phoneOwner.code})` : ""}.</>
                        : <>This number is on an earlier {phoneOwner.kind === "lead" ? "lead" : "walk-in"} for <b>{phoneOwner.name}</b>.</>}
                    </span>{" "}
                    <button type="button" className="font-semibold text-[var(--color-primary)] underline" onClick={usePhoneOwner} data-testid="lf-phone-owner-use">
                      Use {phoneOwner.id ? "this customer" : "their details"}
                    </button>
                  </div>
                )}
                {!form.customer_id && !findByName && (
                  <button type="button" onClick={() => setFindByName(true)} data-testid="lf-find-by-name"
                          className="mt-1.5 block text-xs font-medium text-[var(--color-primary)] hover:underline">
                    Returning customer without their number? Find them by name
                  </button>
                )}
                {findByName && !form.customer_id && (
                  <div className="mt-2">
                    <CustomerResolver includeWalkIns onSelect={(c) => { setForm((f) => fromCustomer(f, c)); setFindByName(false); }}
                      onCreateNew={(query) => { setForm((f) => ({ ...f, first_name: f.first_name.trim() ? f.first_name : query })); setFindByName(false); }} />
                  </div>
                )}
                {!editing && form.customer_id && (
                  <div className="mt-1.5 text-xs text-[var(--color-text-muted)]" data-testid="lf-linked-customer">
                    Linked to customer <b>{form.name || form.first_name}</b>.{" "}
                    <button type="button" className="font-medium text-[var(--color-primary)] hover:underline" data-testid="lf-unlink-customer"
                            onClick={() => setForm((f) => ({ ...f, customer_id: "", name: "", first_name: "", surname: "" }))}>Not them</button>
                  </div>
                )}
                <label className="flex items-center gap-2 mt-2 text-xs text-[var(--color-text-muted)]">
                  <input type="checkbox" checked={!!form.check_with_manager}
                    onChange={(e) => setForm({ ...form, check_with_manager: e.target.checked })}
                    data-testid="lf-check-with-manager" />
                  Check with manager (phone not available yet)
                </label>
              </div>
              <Fld l="First Name *" v={form.first_name} oc={(v) => setForm({ ...form, first_name: v })} t2="lf-first-name" />
              <Fld l="Surname" v={form.surname} oc={(v) => setForm({ ...form, surname: v })} t2="lf-surname" />
              <Fld l="Location *" v={form.location || ""} oc={(v) => setForm({ ...form, location: v })} t2="lf-location" cls="col-span-2" />
              <div>
                <label className="text-[11px] font-semibold uppercase tracking-wider text-[var(--color-text-muted)] block mb-1">Source *</label>
                {/* Master Data → Lists → Lead sources: type to filter, then pick. */}
                <SearchSelect
                  ariaLabel="Source"
                  options={pick("lead_sources", form.source).map((s) => ({ id: s, label: s }))}
                  value={form.source}
                  onChange={(source) => {
                    source = source || "";
                    setForm((f) => {
                      if (source !== "Architect") return { ...f, source, architect_id: "", architect_name: "" };
                      // An architect already picked as the Reference is the lead's architect too.
                      const linked = f.reference_type === "architect" && f.reference_id && !f.architect_id;
                      return linked ? { ...f, source, architect_id: f.reference_id, architect_name: f.reference } : { ...f, source };
                    });
                  }}
                  placeholder="— Select —"
                  emptyLabel="Not on the list. Add it in Master Data → Lists"
                  testId="lf-source"
                />
              </div>
              {form.source === "Architect" && (
                <div className="col-span-2">
                  <label className="text-[11px] font-semibold uppercase tracking-wider text-[var(--color-text-muted)] block mb-1">Architect</label>
                  <SearchSelect
                    options={architectOptions}
                    value={form.architect_id}
                    onChange={(id, opt) => setForm((f) => ({ ...withArchitect(f, opt ? id : "", opt ? opt.name : ""), reference_from_last: false }))}
                    placeholder="Search architect by name or phone…"
                    emptyLabel="No architects found"
                    testId="lf-architect"
                    createLabel="Architect"
                    onCreate={(term) => setArchDraft({ name: term, phone: "", firm: "", email: "" })}
                  />
                  {archDraft && (
                    <div className="mt-2 border border-[var(--color-primary)] rounded-lg p-3 bg-[var(--color-surface-muted)]" data-testid="lf-architect-new">
                      <div className="text-[11px] font-semibold uppercase tracking-wider text-[var(--color-text-muted)] mb-2">New Architect</div>
                      <div className="grid grid-cols-2 gap-3">
                        <Fld l="Name *" v={archDraft.name} oc={(v) => setArchDraft((d) => ({ ...d, name: v }))} t2="lf-arch-name" />
                        <Fld l="Phone *" v={archDraft.phone} oc={(v) => setArchDraft((d) => ({ ...d, phone: v }))} t2="lf-arch-phone" />
                        <Fld l="Firm Name" v={archDraft.firm} oc={(v) => setArchDraft((d) => ({ ...d, firm: v }))} t2="lf-arch-firm" />
                        <Fld l="Email" t="email" v={archDraft.email} oc={(v) => setArchDraft((d) => ({ ...d, email: v }))} t2="lf-arch-email" />
                      </div>
                      <div className="flex justify-end gap-2 mt-3">
                        <button type="button" className="btn-ghost" onClick={() => setArchDraft(null)}>Cancel</button>
                        <button type="button" className="btn-primary disabled:opacity-60" onClick={saveArchitect} disabled={archSaving} data-testid="lf-arch-save">
                          {archSaving ? "Saving…" : "Save & Select"}
                        </button>
                      </div>
                    </div>
                  )}
                </div>
              )}
              {(() => {
                const sameAsArchitect = form.source === "Architect" && form.architect_id && form.reference_type === "architect"
                  && form.reference_id === form.architect_id;
                if (sameAsArchitect && !refOther) {
                  return (
                    <div className="col-span-2 text-xs text-[var(--color-text-muted)]" data-testid="lf-reference-architect">
                      Reference: the architect above.{" "}
                      <button type="button" className="font-medium text-[var(--color-primary)] hover:underline" onClick={() => setRefOther(true)}
                              data-testid="lf-reference-other">Someone else referred them</button>
                    </div>
                  );
                }
                return (
                  <div>
                    <label htmlFor="lf-reference" className="text-[11px] font-semibold uppercase tracking-wider text-[var(--color-text-muted)] block mb-1">Reference *</label>
                    <ReferencePicker id="lf-reference" testId="lf-reference"
                      value={{ reference: form.reference, reference_type: form.reference_type, reference_id: form.reference_id }}
                      onChange={onReference} />
                    {form.reference_from_last && (
                      <div className="text-[11px] text-[var(--color-text-muted)] mt-1" data-testid="lf-reference-from-last">From this customer's last enquiry. Change it if someone else referred them.</div>
                    )}
                  </div>
                );
              })()}
              <div className="sm:col-span-2">
                <label className="text-[11px] font-semibold uppercase tracking-wider text-[var(--color-text-muted)] block mb-1">{divisionLabel}</label>
                <DivisionPicker value={divisionsOf(form)} testId="lf-division"
                  onChange={(list) => setForm({ ...form, divisions: list, division: list[0] || "" })} />
              </div>
              <Fld l="Requirement" v={form.requirement || ""} oc={(v) => setForm({ ...form, requirement: v })} cls="col-span-2" t2="lf-requirement" />
              <div className="col-span-2">
                <label className="text-[11px] font-semibold uppercase tracking-wider text-[var(--color-text-muted)] block mb-1">Owner</label>
                <SearchSelect
                  options={staffOptions}
                  value={form.assigned_to_id}
                  onChange={(id, opt) => setForm({ ...form, assigned_to_id: id, assigned_to: opt ? opt.name : "" })}
                  placeholder="Search staff by name…"
                  emptyLabel="No staff found"
                  testId="lf-assigned"
                />
                {!form.assigned_to_id && form.assigned_to && (
                  <div className="text-[11px] text-[var(--color-text-muted)] mt-1">Currently: {form.assigned_to} (unlinked — pick from the list to link)</div>
                )}
                <TeamCredit ownerName={form.assigned_to} value={form.team_credit}
                            onChange={(team_credit) => setForm((f) => ({ ...f, team_credit }))} testId="lf-team" />
              </div>
              {/* min nudges the picker away from past dates (a date input still displays an
                  already-overdue value fine even when it's before min — only picking a NEW
                  earlier one is discouraged); save() is what actually enforces this, and only
                  for a date being newly changed, so an existing overdue date stays editable. */}
              <Fld l="Follow up" t="date" v={form.follow_up_date} oc={(v) => setForm({ ...form, follow_up_date: v })} min={todayIST()} />
              <div>
                <label className="text-[11px] font-semibold uppercase tracking-wider text-[var(--color-text-muted)] block mb-1">Priority</label>
                <select aria-label="Priority" value={form.priority || "Medium"} onChange={(e) => setForm({ ...form, priority: e.target.value })} className="w-full px-3 py-2 rounded-lg border border-[var(--color-border)] bg-[var(--color-surface)] text-sm" data-testid="lf-priority">
                  {PRIORITIES.map((p) => <option key={p}>{p}</option>)}
                </select>
              </div>
              <div>
                <label className="text-[11px] font-semibold uppercase tracking-wider text-[var(--color-text-muted)] block mb-1">Estimated budget / value (₹)</label>
                <CurrencyInput value={form.value} onChange={(n) => setForm({ ...form, value: n })}
                  placeholder="e.g. 10.1L or 1.2Cr"
                  className="w-full px-3 py-2 rounded-lg border border-[var(--color-border)] bg-[var(--color-surface)] text-sm outline-none focus:border-[var(--color-primary)]"
                  testId="lf-value" />
              </div>
              <div className="col-span-2">
                <RemarksTimeline
                  entries={form.remarks_history}
                  authorName={user?.name || ""}
                  onAdd={(entry) => setForm((f) => ({ ...f, remarks_history: [...(f.remarks_history || []), entry] }))}
                />
              </div>
              {customFieldDefs.filter((d) => d.show_detail).map((d) => (
                <CustomFieldInput
                  key={d.key}
                  def={d}
                  value={form.custom_fields?.[d.key]}
                  onChange={(v) => setForm({ ...form, custom_fields: { ...form.custom_fields, [d.key]: v } })}
                />
              ))}
              {/* 4. Rarely filled when the lead comes in: folded away, open when editing. */}
              <details className="col-span-2 group rounded-lg border border-[var(--color-border)]" open={Boolean(editing) || undefined} data-testid="lf-more">
                <summary className="cursor-pointer select-none px-3 py-2.5 text-sm font-medium text-[var(--color-text-muted)] flex items-center justify-between">
                  <span>More details <span className="font-normal">· contact, address, stage, confidence</span></span>
                  <ChevronDown size={14} className="transition group-open:rotate-180" />
                </summary>
                <div className="px-3 pb-3 grid grid-cols-2 gap-4">
                  <Fld l="Date" t="date" v={form.date} oc={(v) => setForm({ ...form, date: v })} t2="lf-date" />
                  <div>
                    <label className="text-[11px] font-semibold uppercase tracking-wider text-[var(--color-text-muted)] block mb-1">Stage</label>
                    <select aria-label="Stage" value={form.stage} onChange={(e) => setForm({ ...form, stage: e.target.value })} className="w-full px-3 py-2 rounded-lg border border-[var(--color-border)] bg-[var(--color-surface)] text-sm">
                      {STAGES.map((s) => <option key={s}>{s}</option>)}
                    </select>
                  </div>
                  <div>
                    <label className="text-[11px] font-semibold uppercase tracking-wider text-[var(--color-text-muted)] block mb-1">WhatsApp (if different)</label>
                    <input value={form.whatsapp || ""} onChange={(e) => setForm({ ...form, whatsapp: e.target.value })} inputMode="tel"
                      className={`w-full px-3 py-2 rounded-lg border bg-[var(--color-surface)] text-sm outline-none ${waCheck.valid ? "border-[var(--color-border)]" : "border-[var(--color-danger)]"}`} data-testid="lf-whatsapp" />
                    {!waCheck.valid && <div className="text-[11px] text-[var(--color-danger)] mt-1">{waCheck.message}</div>}
                  </div>
                  <Fld l="Email" t="email" v={form.email || ""} oc={(v) => setForm({ ...form, email: v })} t2="lf-email" />
                  <Fld l="Address (full)" v={form.address || ""} oc={(v) => setForm({ ...form, address: v })} cls="col-span-2" t2="lf-address" />
                  <Fld l="Map Link / Pin" v={form.map_link || ""} oc={(v) => setForm({ ...form, map_link: v })} cls="col-span-2" placeholder="https://maps.app.goo.gl/… or a dropped-pin link" t2="lf-map-link" />
                  <div>
                    <label className="text-[11px] font-semibold uppercase tracking-wider text-[var(--color-text-muted)] block mb-1">Attended by</label>
                    {/* Same as the Owner unless someone else met them: left blank, the lists show the Owner. Saved as the
                        person's user id, as before; any saved value that isn't a current person stays listed. */}
                    <select aria-label="Attended by" value={form.attended_by || ""} onChange={(e) => setForm({ ...form, attended_by: e.target.value })}
                            className="w-full px-3 py-2 rounded-lg border border-[var(--color-border)] bg-[var(--color-surface)] text-sm" data-testid="lf-attended-by">
                      <option value="">{form.assigned_to ? `Same as owner (${form.assigned_to})` : "— Same as owner —"}</option>
                      {form.attended_by && !users.some((u) => u.id === form.attended_by) && (
                        <option value={form.attended_by}>{form.attended_by}</option>
                      )}
                      {users.filter((u) => u.id === form.attended_by || (u.name && !u.shared_login && u.active !== false))
                        .map((u) => <option key={u.id} value={u.id}>{u.name}</option>)}
                    </select>
                  </div>
                  <StarRating label="Confidence" testId="lead-confidence" value={form.confidence_level}
                    onChange={(pct) => setForm({ ...form, confidence_level: pct })} />
                  <Fld l="Next action" v={form.next_action || ""} oc={(v) => setForm({ ...form, next_action: v })} cls="col-span-2" t2="lf-next-action" />
                </div>
              </details>
            </div>
            <div className="px-5 py-4 border-t flex justify-end gap-2">
              <button className="btn-ghost" onClick={attemptClose}>Cancel</button>
              <button className="btn-primary disabled:opacity-60" onClick={save} disabled={saving || !phoneCheck.valid} data-testid="lead-save">
                {saving ? "Saving…" : editing ? "Save Changes" : "Add Lead"}
              </button>
            </div>
          </div>
        </div>
      )}

      {abandonPrompt && (
        <div className="fixed inset-0 bg-black/60 z-[60] flex items-center justify-center p-4" onClick={() => setAbandonPrompt(false)}>
          <div className="bg-[var(--color-surface)] rounded-xl border border-[var(--color-border)] w-full max-w-sm shadow-2xl p-5" onClick={(e) => e.stopPropagation()} data-testid="lead-abandon-prompt">
            <h4 className="font-heading font-semibold text-base mb-1">Save this lead?</h4>
            <p className="text-sm text-[var(--color-text-muted)] mb-4">You've started a new lead but haven't saved it. Save what you have as a draft, or discard it.</p>
            <div className="flex flex-col gap-2">
              <button className="btn-primary disabled:opacity-60" onClick={saveDraft} disabled={draftSaving} data-testid="lead-abandon-save-draft">
                {draftSaving ? "Saving…" : "Save as draft"}
              </button>
              <button className="btn-ghost text-[var(--color-danger)]" onClick={discardDraft} data-testid="lead-abandon-discard">Discard</button>
              <button className="btn-ghost" onClick={() => setAbandonPrompt(false)} data-testid="lead-abandon-keep-editing">Keep editing</button>
            </div>
          </div>
        </div>
      )}

      {showImport && (
        <CsvImportModal entity="leads" onClose={() => setShowImport(false)} onImported={load} />
      )}
      {quickAdd && (
        <FormDialog module="lead" endpoint="leads" title="Quick add lead" onClose={() => setQuickAdd(false)} onSaved={() => load()}
                    fullFormLabel="Open full form"
                    onOpenFullForm={(v) => {
                      setQuickAdd(false); setEditing(null); setArchDraft(null);
                      const clean = Object.fromEntries(Object.entries(v).filter(([k, x]) => !k.startsWith("custom:") && x !== ""));
                      // Quick Add is still a single Name field (forms-engine config) — split
                      // it so the full form's now-mandatory First Name/Surname aren't blank.
                      const legacy = splitLegacyName(clean.name);
                      setForm({ ...empty, ...clean, first_name: clean.first_name || legacy.first_name, surname: clean.surname || legacy.surname });
                      setShow(true);
                    }} />
      )}
      {openLeadDialog}
      {detailLead && (
        <FormDialog module="lead" endpoint="leads" record={detailLead} title={`Details — ${detailLead.name || "lead"}`} onClose={() => setDetailLead(null)} onSaved={() => load()} />
      )}
    </>
  );
}

function Fld({ l, v, oc, t = "text", cls = "", t2, min, placeholder }) {
  return (
    <div className={cls}>
      <label className="text-[11px] font-semibold uppercase tracking-wider text-[var(--color-text-muted)] block mb-1">{l}</label>
      <input type={t} value={v} min={min} placeholder={placeholder} onChange={(e) => oc(e.target.value)} className="w-full px-3 py-2 rounded-lg border border-[var(--color-border)] bg-[var(--color-surface)] text-sm outline-none focus:border-[var(--color-primary)]" data-testid={t2} />
    </div>
  );
}
