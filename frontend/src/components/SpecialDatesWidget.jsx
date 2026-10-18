import { useEffect, useMemo, useState } from "react";
import { Link } from "react-router-dom";
import { Cake, Heart, Star, ChevronLeft, ChevronRight, MessageCircle } from "lucide-react";
import api from "@/lib/api";
import { todayIST, fmtDate } from "@/lib/format";
import { monthGrid, greetingLink } from "@/lib/specialDates";
import { useAuth } from "@/context/AuthContext";

const ICON = { birthday: Cake, anniversary: Heart, special: Star };
const DOT = { birthday: "bg-pink-500", anniversary: "bg-rose-600", special: "bg-amber-500" };
const MONTHS = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"];

const describe = (e) => (e.what === "birthday" ? (e.years ? `turns ${e.years}` : "birthday")
  : e.what === "anniversary" ? (e.years ? `${e.years} years` : "anniversary") : e.label);

/** A month calendar of customers' and architects' birthdays, anniversaries and special dates (GET /people/upcoming-dates). */
export default function SpecialDatesWidget() {
  const { tenant } = useAuth();
  const today = todayIST();
  const [ym, setYm] = useState(() => ({ y: +today.slice(0, 4), m: +today.slice(5, 7) }));
  const [events, setEvents] = useState(null);
  const [day, setDay] = useState("");
  const company = tenant?.display_name || tenant?.name || "";

  useEffect(() => {
    const start = `${ym.y}-${String(ym.m).padStart(2, "0")}-01`;
    const days = new Date(Date.UTC(ym.y, ym.m, 0)).getUTCDate() - 1;
    setEvents(null);
    setDay("");
    api.get(`/people/upcoming-dates?start=${start}&days=${days}`, { skipCache: true })
      .then(({ data }) => setEvents(data.events || [])).catch(() => setEvents([]));
  }, [ym]);

  const byDay = useMemo(() => {
    const out = {};
    (events || []).forEach((e) => { (out[e.date] = out[e.date] || []).push(e); });
    return out;
  }, [events]);
  const weeks = monthGrid(ym.y, ym.m);
  const shift = (n) => setYm(({ y, m }) => { const t = m + n; return { y: y + Math.floor((t - 1) / 12), m: ((t - 1 + 120) % 12) + 1 }; });
  const listed = (events || []).filter((e) => (day ? e.date === day : e.date >= today || ym.y * 12 + ym.m > +today.slice(0, 4) * 12 + +today.slice(5, 7)));

  return (
    <div data-testid="special-dates">
      <div className="flex items-center justify-between mb-2">
        <button type="button" onClick={() => shift(-1)} className="p-1 rounded hover:bg-[var(--color-surface-muted)]" aria-label="Previous month"><ChevronLeft size={14} /></button>
        <div className="text-sm font-semibold">{MONTHS[ym.m - 1]} {ym.y}</div>
        <button type="button" onClick={() => shift(1)} className="p-1 rounded hover:bg-[var(--color-surface-muted)]" aria-label="Next month"><ChevronRight size={14} /></button>
      </div>
      <div className="grid grid-cols-7 text-center text-[10px] text-[var(--color-text-muted)] mb-1">
        {["M", "T", "W", "T", "F", "S", "S"].map((d, i) => <div key={i}>{d}</div>)}
      </div>
      <div className="grid grid-cols-7 gap-0.5 text-center text-xs" role="grid" aria-label="Special dates this month">
        {weeks.flat().map((iso, i) => {
          const evs = byDay[iso] || [];
          return iso ? (
            <button key={iso} type="button" onClick={() => setDay(day === iso ? "" : iso)} aria-pressed={day === iso}
                    aria-label={`${fmtDate(iso)}${evs.length ? `, ${evs.length} date${evs.length > 1 ? "s" : ""}` : ""}`}
                    className={`relative h-8 rounded ${iso === today ? "font-bold text-[var(--color-primary)]" : ""} ${day === iso ? "bg-[var(--color-primary)] text-white" : evs.length ? "bg-pink-50 hover:bg-pink-100" : "hover:bg-[var(--color-surface-muted)]"}`}
                    data-testid={`special-dates-day-${iso}`}>
              {+iso.slice(8)}
              {evs.length > 0 && (
                <span className="absolute bottom-0.5 left-1/2 -translate-x-1/2 flex gap-0.5">
                  {evs.slice(0, 3).map((e, j) => <span key={j} className={`w-1 h-1 rounded-full ${DOT[e.what]}`} />)}
                </span>
              )}
            </button>
          ) : <div key={`x${i}`} />;
        })}
      </div>
      <ul className="mt-3 space-y-1.5 max-h-56 overflow-auto">
        {events === null && <li className="text-xs text-[var(--color-text-muted)]">Loading…</li>}
        {events && listed.length === 0 && <li className="text-xs text-[var(--color-text-muted)]">{day ? "Nothing on this day." : "No birthdays or anniversaries coming up this month."}</li>}
        {listed.map((e, i) => {
          const Icon = ICON[e.what] || Star;
          const wa = greetingLink(e, company);
          return (
            <li key={`${e.person.kind}-${e.person.id}-${e.what}-${i}`} className="flex items-center gap-2 text-sm">
              <Icon size={13} className="shrink-0 text-pink-600" />
              <span className="font-mono text-[11px] text-[var(--color-text-muted)] w-12 shrink-0">{fmtDate(e.date).split(" ").slice(0, 2).join(" ")}</span>
              <Link to={e.person.kind === "customer" ? `/customers/${e.person.public_id || e.person.id}` : "/architects"}
                    className="truncate hover:underline">{e.person.name}</Link>
              <span className="text-xs text-[var(--color-text-muted)] truncate">{describe(e)}</span>
              {wa && <a href={wa} target="_blank" rel="noopener noreferrer" className="ml-auto shrink-0 text-[var(--color-success)]" aria-label={`Send wishes to ${e.person.name} on WhatsApp`}><MessageCircle size={14} /></a>}
            </li>
          );
        })}
      </ul>
    </div>
  );
}
