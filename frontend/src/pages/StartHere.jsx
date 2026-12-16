import { useState } from "react";
import { useNavigate } from "react-router-dom";
import {
  AlarmClock, BookOpen, CheckCircle2, ChevronDown, ChevronUp, Fingerprint, Footprints, LayoutDashboard, ListTodo,
  PhoneOutgoing, PlayCircle, Receipt, Search, Sparkles, UserPlus, FileText, IndianRupee, ShieldCheck, Users, BarChart3,
  Landmark, HandCoins, PackageCheck, ClipboardList, Truck, UserCog, Link2, Zap, Compass,
} from "lucide-react";
import Topbar from "@/components/Topbar";
import LogVisitorShortcut from "@/components/home/LogVisitorShortcut";
import { useAuth } from "@/context/AuthContext";
import { useGuide } from "@/components/guide/GuideProvider";
import { LAYOUT, PATHS, TASKS, guideRole, pathById, taskAvailable } from "@/lib/guides";

const ICONS = {
  walkin: UserPlus, lead: Sparkles, storewalk: Footprints, quote: FileText, followups: AlarmClock, call: PhoneOutgoing,
  checkin: Fingerprint, task: ListTodo, customer: Search, catalogue: BookOpen, payment: IndianRupee, "vendor-invoice": Receipt,
  approve: ShieldCheck, "send-approval": ShieldCheck, "team-day": Users, "sales-tracker": BarChart3, "accounts-desk": Landmark,
  "money-request": HandCoins, "goods-in": PackageCheck, "stock-count": ClipboardList, delivery: Truck, roles: UserCog,
  "staff-import": Users, "data-check": Link2, "approval-process": ShieldCheck, flow: Zap,
};
const PICK_KEY = "madio.guidePath";
const readPick = () => { try { return localStorage.getItem(PICK_KEY) || ""; } catch { return ""; } };
const writePick = (v) => { try { if (v) localStorage.setItem(PICK_KEY, v); else localStorage.removeItem(PICK_KEY); } catch { /* storage off */ } };

/**
 * Start here (docs/GUIDANCE.md): the jobs of a sales day as big cards, each with numbered steps and "Show me", which
 * opens the real screen and lights up each button in turn. Sales logins land here after signing in.
 */
function TaskCard({ t, learnt, isOpen, onToggle, onOpen, onShow }) {
  const Icon = ICONS[t.id] || Sparkles;
  return (
    <article className={`rounded-2xl border bg-white p-4 flex flex-col ${learnt ? "border-emerald-300" : "border-[var(--color-border,#e5e7eb)]"}`}
      data-testid={`start-task-${t.id}`}>
      <div className="flex items-start gap-3">
        <div className="w-12 h-12 rounded-xl bg-[var(--color-primary-soft,#eef2ff)] text-[var(--color-primary,#2563eb)] grid place-items-center shrink-0">
          <Icon size={24} />
        </div>
        <div className="flex-1 min-w-0">
          <h3 className="font-heading font-bold text-[17px] leading-tight flex items-center gap-2">
            {t.title} {learnt && <CheckCircle2 size={17} className="text-emerald-600 shrink-0" aria-label="Learnt" />}
          </h3>
          <p className="text-sm text-gray-600 mt-0.5">{t.blurb}</p>
        </div>
      </div>
      {isOpen && (
        <ol className="mt-3 space-y-2 text-[15px]" data-testid={`start-steps-${t.id}`}>
          {t.steps.map((st, i) => (
            <li key={st} className="flex gap-2.5">
              <span className="shrink-0 w-6 h-6 rounded-full bg-gray-100 font-bold text-xs grid place-items-center">{i + 1}</span>
              <span>{st}</span>
            </li>
          ))}
        </ol>
      )}
      <div className="flex flex-wrap gap-2 mt-4 pt-3 border-t mt-auto">
        {t.tour && (
          <button type="button" onClick={onShow} data-testid={`start-show-${t.id}`}
            className="inline-flex items-center gap-1.5 px-3 py-2 rounded-lg bg-[var(--color-primary,#2563eb)] text-white text-sm font-semibold">
            <PlayCircle size={16} /> Show me
          </button>
        )}
        <button type="button" onClick={onToggle} className="inline-flex items-center gap-1 px-3 py-2 rounded-lg border text-sm"
          data-testid={`start-toggle-${t.id}`}>
          {isOpen ? <ChevronUp size={15} /> : <ChevronDown size={15} />} Steps
        </button>
        <button type="button" onClick={onOpen} className="inline-flex items-center gap-1 px-3 py-2 rounded-lg border text-sm">
          Open
        </button>
      </div>
    </article>
  );
}

/**
 * Start here (docs/GUIDANCE.md): "your first week" for the kind of person you are, chosen from what you can open
 * (and changeable: a manager can read the sales path to coach), then every other job you can do. Each task has
 * numbered steps and "Show me", which opens the real screen and lights up each button in turn.
 */
export default function StartHere() {
  const { user, canAccess, canDo } = useAuth();
  const { state, update, markDone, startTour } = useGuide();
  const navigate = useNavigate();
  const [open, setOpen] = useState(null);
  const [pick, setPick] = useState(readPick);
  const [around, setAround] = useState(null);       // null = open until they have learnt something
  const mine = guideRole(user, { access: canAccess, act: canDo });     // cheap: recomputed as Roles load
  const path = pathById(pick && PATHS.some((p) => p.id === pick) ? pick : mine);
  const choose = (id) => { const v = id === mine ? "" : id; setPick(v); writePick(v); setOpen(null); };

  const byId = Object.fromEntries(TASKS.map((t) => [t.id, t]));
  const stages = path.stages
    .map((st) => ({ ...st, items: st.tasks.map((id) => byId[id]).filter((t) => taskAvailable(t, user, canAccess, canDo)) }))
    .filter((st) => st.items.length);
  const pathIds = new Set(stages.flatMap((st) => st.items.map((t) => t.id)));
  const more = TASKS.filter((t) => !pathIds.has(t.id) && taskAvailable(t, user, canAccess, canDo));
  const pathTasks = stages.flatMap((st) => st.items);
  const done = pathTasks.filter((t) => state.done.includes(t.id)).length;
  const first = (user?.name || "").split(/\s+/)[0];
  const showAround = around === null ? done === 0 : around;

  const card = (t) => (
    <TaskCard key={t.id} t={t} learnt={state.done.includes(t.id)} isOpen={open === t.id}
      onToggle={() => setOpen(open === t.id ? null : t.id)}
      onOpen={() => { markDone(t.id); navigate(t.to); }} onShow={() => startTour(t.tour)} />
  );

  return (
    <>
      <Topbar title="Start here" subtitle={`${first ? `Hello ${first}. ` : ""}Tap what you want to do. Every screen also has a Help button.`}
        actions={(
          <div className="flex flex-wrap items-center gap-2">
            <LogVisitorShortcut />
            {canAccess("dashboard") && (
              <button type="button" className="btn-ghost text-sm" onClick={() => navigate("/", { state: { fromStart: true } })} data-testid="start-dashboard">
                <LayoutDashboard size={15} /> My dashboard
              </button>
            )}
          </div>
        )} />
      <div className="p-4 sm:p-6 space-y-6 max-w-6xl" data-testid="start-here">
        <section className="rounded-2xl border border-[var(--color-border,#e5e7eb)] bg-white p-4 space-y-3" data-testid="start-path">
          <div className="flex flex-wrap items-center gap-3">
            <div className="flex-1 min-w-[14rem]">
              <h2 className="font-heading font-bold text-lg leading-tight" data-testid="start-path-title">Your first week: {path.label}</h2>
              <p className="text-sm text-gray-600">{path.intro}</p>
            </div>
            <label className="text-xs text-gray-600 flex items-center gap-2">Guide for
              <select value={path.id} onChange={(e) => choose(e.target.value)} aria-label="Whose guide to show"
                className="px-2 py-1.5 text-sm border border-[var(--color-border,#e5e7eb)] rounded-lg bg-white" data-testid="start-path-select">
                {PATHS.map((p) => <option key={p.id} value={p.id}>{p.label}{p.id === mine ? " (you)" : ""}</option>)}
              </select>
            </label>
          </div>
          <div className="flex flex-wrap items-center gap-x-6 gap-y-2 text-sm">
            <span className="font-semibold" data-testid="start-progress">{done} of {pathTasks.length} learnt</span>
            <div className="h-2 flex-1 min-w-[120px] max-w-xs rounded-full bg-gray-200 overflow-hidden">
              <div className="h-full bg-emerald-500 transition-all" style={{ width: `${pathTasks.length ? (100 * done) / pathTasks.length : 0}%` }} />
            </div>
            <label className="inline-flex items-center gap-2 cursor-pointer">
              <input type="checkbox" checked={state.start_on_login} onChange={(e) => update({ start_on_login: e.target.checked })}
                data-testid="start-on-login" /> Open this page when I sign in
            </label>
            <label className="inline-flex items-center gap-2 cursor-pointer">
              <input type="checkbox" checked={state.tips} onChange={(e) => update({ tips: e.target.checked })} data-testid="start-tips" />
              Show tips on empty screens
            </label>
          </div>
        </section>

        <section className="rounded-2xl border border-sky-200 bg-sky-50 p-4" data-testid="start-around">
          <button type="button" onClick={() => setAround(!showAround)} aria-expanded={showAround}
            className="w-full flex items-center gap-2 text-left font-heading font-bold" data-testid="start-around-toggle">
            <Compass size={18} /> Find your way around
            {showAround ? <ChevronUp size={16} className="ml-auto" /> : <ChevronDown size={16} className="ml-auto" />}
          </button>
          {showAround && (
            <dl className="mt-3 grid sm:grid-cols-2 gap-x-6 gap-y-2 text-[15px]">
              {LAYOUT.map(([k, v]) => (
                <div key={k}><dt className="font-semibold">{k}</dt><dd className="text-gray-700">{v}</dd></div>
              ))}
            </dl>
          )}
        </section>

        {stages.length === 0 && (
          <p className="text-sm text-gray-600" data-testid="start-nothing">Nothing in this guide is open to your login. Pick another guide above, or ask your administrator.</p>
        )}
        {stages.map((st, i) => (
          <section key={st.title} className="space-y-3" data-testid={`start-stage-${i}`}>
            <h2 className="font-heading font-bold text-base text-gray-700">{st.title}</h2>
            <div className="grid sm:grid-cols-2 xl:grid-cols-3 gap-4">{st.items.map(card)}</div>
          </section>
        ))}

        {more.length > 0 && (
          <section className="space-y-3" data-testid="start-more">
            <h2 className="font-heading font-bold text-base text-gray-700">Other things you can do</h2>
            <div className="grid sm:grid-cols-2 xl:grid-cols-3 gap-4">{more.map(card)}</div>
          </section>
        )}

        <section className="rounded-2xl border border-amber-200 bg-amber-50 p-4 max-w-3xl">
          <h2 className="font-heading font-bold mb-2">Good habits</h2>
          <ol className="space-y-1.5 list-decimal ml-5 text-[15px]">{path.habits.map((h) => <li key={h}>{h}</li>)}</ol>
        </section>
      </div>
    </>
  );
}
