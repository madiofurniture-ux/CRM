import { useEffect, useMemo, useState } from "react";
import StaffPicker, { loadStaff } from "@/components/StaffPicker";

const MAX_OTHERS = 2;   // three people at most, the person handling it included (docs/STAFF_NAMES.md)
const key = (s) => String(s || "").split(/\s+/).filter(Boolean).join(" ").toLowerCase();

/**
 * Shared credit on a walk-in, lead or quotation (Salesforce Opportunity Splits / Dynamics sales team): up to two more
 * team members beside the person handling it, each with a share; the person handling it keeps the rest. Emits
 * `team_credit` as the server keeps it: [{id, name, pct}] with the owner first, or [] for no sharing.
 */
export default function TeamCredit({ ownerName = "", value = [], onChange, testId = "team-credit" }) {
  const [staff, setStaff] = useState([]);
  useEffect(() => { let live = true; loadStaff().then((s) => live && setStaff(s)); return () => { live = false; }; }, []);

  const owner = useMemo(() => staff.find((u) => u.active !== false && !u.shared_login && key(u.name) === key(ownerName)) || null,
    [staff, ownerName]);
  const others = (Array.isArray(value) ? value : []).filter((t) => t && t.id && (!owner || t.id !== owner.id));
  const ownerPct = 100 - others.reduce((s, t) => s + (Number(t.pct) || 0), 0);

  const emit = (rows) => {
    const kept = rows.filter((t) => t.id);
    if (!owner || !kept.length) return onChange?.([]);
    const left = 100 - kept.reduce((s, t) => s + (Number(t.pct) || 0), 0);
    onChange?.([{ id: owner.id, name: owner.name, pct: left }, ...kept.map((t) => ({ id: t.id, name: t.name, pct: Number(t.pct) || 0 }))]);
  };
  const [draft, setDraft] = useState(false);    // a new row whose person isn't picked yet

  if (!ownerName) return null;
  if (!owner) {
    return others.length ? (
      <div className="text-[11px] text-[var(--ink-3)] mt-1" data-testid={`${testId}-unlinked`}>
        Shared with {others.map((t) => `${t.name} (${t.pct}%)`).join(", ")}. Pick the person handling it from the list to change this.
      </div>
    ) : null;
  }
  const evenShare = (n) => Math.floor(100 / (n + 1));
  const pick = (i, name, user) => {
    if (!user) return emit(others.filter((_, j) => j !== i));
    if (user.id === owner.id || others.some((t, j) => j !== i && t.id === user.id)) return;
    const rows = [...others];
    rows[i] = { id: user.id, name: user.name, pct: rows[i]?.pct || evenShare(rows.length) };
    if (i >= others.length) setDraft(false);
    emit(i >= others.length ? [...others, { id: user.id, name: user.name, pct: evenShare(others.length + 1) }] : rows);
  };
  const setPct = (i, pct) => emit(others.map((t, j) => (j === i ? { ...t, pct: Math.max(0, Math.min(99, Math.round(Number(pct) || 0))) } : t)));

  return (
    <div className="mt-2" data-testid={testId}>
      {others.length > 0 && (
        <div className="space-y-2">
          {others.map((t, i) => (
            <div key={t.id} className="flex items-center gap-2" data-testid={`${testId}-row`}>
              <div className="flex-1 min-w-0"><StaffPicker value={t.name} onChange={(n, u) => pick(i, n, u)} testId={`${testId}-person-${i}`} /></div>
              <input type="number" min="1" max="99" aria-label={`${t.name}'s share`} value={t.pct}
                     onChange={(e) => setPct(i, e.target.value)} data-testid={`${testId}-pct-${i}`}
                     className="w-16 px-2 py-1.5 text-sm border border-[var(--color-border)] rounded-md text-right" />
              <span className="text-xs text-[var(--ink-3)]">%</span>
              <button type="button" className="text-xs text-[var(--ink-3)] hover:text-[var(--color-danger)]"
                      onClick={() => emit(others.filter((_, j) => j !== i))} data-testid={`${testId}-remove-${i}`}>Remove</button>
            </div>
          ))}
          <div className={`text-[11px] ${ownerPct < 1 ? "text-[var(--color-danger)]" : "text-[var(--ink-3)]"}`} data-testid={`${testId}-owner-share`}>
            {ownerPct < 1 ? `The shares leave nothing for ${owner.name}. Lower them so they add up to 100%.` : `${owner.name} keeps ${ownerPct}%.`}
          </div>
        </div>
      )}
      {draft && (
        <div className="mt-2"><StaffPicker value="" onChange={(n, u) => pick(others.length, n, u)} placeholder="Shared with…" testId={`${testId}-person-new`} /></div>
      )}
      {!draft && others.length < MAX_OTHERS && (
        <button type="button" className="text-xs font-semibold text-[var(--color-primary)] mt-1" onClick={() => setDraft(true)}
                data-testid={`${testId}-add`}>+ Share credit with someone</button>
      )}
    </div>
  );
}
