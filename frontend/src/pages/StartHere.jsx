import { useState } from "react";
import { useNavigate } from "react-router-dom";
import {
  AlarmClock, BookOpen, CheckCircle2, ChevronDown, ChevronUp, Fingerprint, Footprints, LayoutDashboard, ListTodo,
  PhoneOutgoing, PlayCircle, Receipt, Search, Sparkles, UserPlus, FileText, IndianRupee,
} from "lucide-react";
import Topbar from "@/components/Topbar";
import { useAuth } from "@/context/AuthContext";
import { useGuide } from "@/components/guide/GuideProvider";
import { TASKS } from "@/lib/guides";

const ICONS = {
  walkin: UserPlus, lead: Sparkles, storewalk: Footprints, quote: FileText, followups: AlarmClock, call: PhoneOutgoing,
  checkin: Fingerprint, task: ListTodo, customer: Search, catalogue: BookOpen, payment: IndianRupee, "vendor-invoice": Receipt,
};

const HABITS = [
  "Type the phone number first: it finds a customer who is already in the CRM.",
  "Give every lead a follow-up date.",
  "Link the customer to every quotation.",
  "Check in when you arrive, check out when you leave.",
];

/**
 * Start here (docs/GUIDANCE.md): the jobs of a sales day as big cards, each with numbered steps and "Show me", which
 * opens the real screen and lights up each button in turn. Sales logins land here after signing in.
 */
export default function StartHere() {
  const { user, canAccess } = useAuth();
  const { state, update, markDone, startTour } = useGuide();
  const navigate = useNavigate();
  const [open, setOpen] = useState(null);
  const tasks = TASKS.filter((t) => canAccess(t.perm));
  const done = tasks.filter((t) => state.done.includes(t.id)).length;
  const first = (user?.name || "").split(/\s+/)[0];

  return (
    <>
      <Topbar title="Start here" subtitle={`${first ? `Hello ${first}. ` : ""}Tap what you want to do. Every screen also has a Help button.`}
        actions={canAccess("dashboard") && (
          <button type="button" className="btn-ghost text-sm" onClick={() => navigate("/", { state: { fromStart: true } })} data-testid="start-dashboard">
            <LayoutDashboard size={15} /> My dashboard
          </button>
        )} />
      <div className="p-4 sm:p-6 space-y-6 max-w-6xl" data-testid="start-here">
        <div className="flex flex-wrap items-center gap-x-6 gap-y-2 text-sm">
          <span className="font-semibold">{done} of {tasks.length} learnt</span>
          <div className="h-2 flex-1 min-w-[120px] max-w-xs rounded-full bg-gray-200 overflow-hidden">
            <div className="h-full bg-emerald-500 transition-all" style={{ width: `${tasks.length ? (100 * done) / tasks.length : 0}%` }} />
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

        <div className="grid sm:grid-cols-2 xl:grid-cols-3 gap-4">
          {tasks.map((t) => {
            const Icon = ICONS[t.id] || Sparkles;
            const isOpen = open === t.id;
            const learnt = state.done.includes(t.id);
            return (
              <article key={t.id} className={`rounded-2xl border bg-white p-4 flex flex-col ${learnt ? "border-emerald-300" : "border-[var(--color-border,#e5e7eb)]"}`}
                data-testid={`start-task-${t.id}`}>
                <div className="flex items-start gap-3">
                  <div className="w-12 h-12 rounded-xl bg-[var(--color-primary-soft,#eef2ff)] text-[var(--color-primary,#2563eb)] grid place-items-center shrink-0">
                    <Icon size={24} />
                  </div>
                  <div className="flex-1 min-w-0">
                    <h2 className="font-heading font-bold text-[17px] leading-tight flex items-center gap-2">
                      {t.title} {learnt && <CheckCircle2 size={17} className="text-emerald-600 shrink-0" aria-label="Learnt" />}
                    </h2>
                    <p className="text-sm text-gray-600 mt-0.5">{t.blurb}</p>
                  </div>
                </div>
                {isOpen && (
                  <ol className="mt-3 space-y-2 text-[15px]" data-testid={`start-steps-${t.id}`}>
                    {t.steps.map((s, i) => (
                      <li key={s} className="flex gap-2.5">
                        <span className="shrink-0 w-6 h-6 rounded-full bg-gray-100 font-bold text-xs grid place-items-center">{i + 1}</span>
                        <span>{s}</span>
                      </li>
                    ))}
                  </ol>
                )}
                <div className="flex flex-wrap gap-2 mt-4 pt-3 border-t mt-auto">
                  {t.tour && (
                    <button type="button" onClick={() => startTour(t.tour)} data-testid={`start-show-${t.id}`}
                      className="inline-flex items-center gap-1.5 px-3 py-2 rounded-lg bg-[var(--color-primary,#2563eb)] text-white text-sm font-semibold">
                      <PlayCircle size={16} /> Show me
                    </button>
                  )}
                  <button type="button" onClick={() => setOpen(isOpen ? null : t.id)} className="inline-flex items-center gap-1 px-3 py-2 rounded-lg border text-sm"
                    data-testid={`start-toggle-${t.id}`}>
                    {isOpen ? <ChevronUp size={15} /> : <ChevronDown size={15} />} Steps
                  </button>
                  <button type="button" onClick={() => { markDone(t.id); navigate(t.to); }} className="inline-flex items-center gap-1 px-3 py-2 rounded-lg border text-sm">
                    Open
                  </button>
                </div>
              </article>
            );
          })}
        </div>

        <section className="rounded-2xl border border-amber-200 bg-amber-50 p-4 max-w-3xl">
          <h2 className="font-heading font-bold mb-2">Four good habits</h2>
          <ol className="space-y-1.5 list-decimal ml-5 text-[15px]">{HABITS.map((h) => <li key={h}>{h}</li>)}</ol>
        </section>
      </div>
    </>
  );
}
