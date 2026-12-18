import { useEffect, useState } from "react";
import api, { formatApiError } from "@/lib/api";
import { Switch } from "@/components/ui/switch";
import { toast } from "sonner";
import { Crown } from "lucide-react";

/** People & access → Users: the company's Promoter Role (backend /admin/access/promoter). One Role that opens every
 * module company-wide; landing prices and cash are two switches only an administrator flips, for everyone on it at
 * once (owner, Dec 18 2026). Salesforce: a permission set group the admin mutes; Dynamics 365: a field security profile
 * switched for a team. `onChange` reloads the people and Roles after a change. */
export default function PromoterAccess({ info, onChange }) {
  const [busy, setBusy] = useState(false);
  if (!info) return null;
  const role = info.role;

  const setup = async () => {
    setBusy(true);
    try {
      await api.post("/admin/access/promoter/setup");
      toast.success("Promoter role made. Use Make promoter on each partner's card.");
      onChange?.();
    } catch (e) {
      toast.error(formatApiError(e.response?.data?.detail) || "Couldn't make the Promoter role");
    } finally { setBusy(false); }
  };

  const flip = async (key, on) => {
    setBusy(true);
    try {
      await api.put("/admin/access/promoter/switches", { [key]: on });
      toast.success(`${key === "cash" ? "Cash amounts" : "Landing prices"} ${on ? "shown to" : "hidden from"} promoters`);
      onChange?.();
    } catch (e) {
      toast.error(formatApiError(e.response?.data?.detail) || "Couldn't change that switch");
    } finally { setBusy(false); }
  };

  return (
    <div className="mb-5 bg-[var(--surface)] border border-[var(--border)] rounded-2xl p-4" data-testid="promoter-access">
      <div className="flex flex-wrap items-start gap-3">
        <Crown size={18} className="text-[var(--brand)] mt-0.5" />
        <div className="min-w-0 flex-1">
          <div className="font-heading font-semibold text-sm">Promoter access</div>
          {role ? (
            <p className="text-xs text-[var(--ink-3)] mt-0.5" data-testid="promoter-people">
              The {role.name} role opens every module, company-wide.{" "}
              {info.people.length
                ? <>On it: {info.people.map((p) => p.name).join(", ")}.</>
                : <>Nobody is on it yet: use Make promoter on a person's card.</>}
            </p>
          ) : (
            <p className="text-xs text-[var(--ink-3)] mt-0.5">
              One role for the promoters that opens every module, company-wide, with landing prices and cash as switches
              you can turn on or off at any time. Nobody is put on it until you choose.
            </p>
          )}
        </div>
        {!role && (
          <button className="btn-primary text-xs" onClick={setup} disabled={busy} data-testid="promoter-setup">
            Make Promoter role
          </button>
        )}
      </div>
      {role && (
        <div className="mt-3 flex flex-wrap gap-5">
          <label className="flex items-center gap-2 text-xs text-[var(--ink-2)]">
            <Switch checked={role.landing_prices} disabled={busy} onCheckedChange={(v) => flip("landing_prices", v)}
                    data-testid="promoter-switch-landing" />
            Landing prices and margins
          </label>
          <label className="flex items-center gap-2 text-xs text-[var(--ink-2)]">
            <Switch checked={role.cash} disabled={busy} onCheckedChange={(v) => flip("cash", v)}
                    data-testid="promoter-switch-cash" />
            Cash amounts
          </label>
          {!role.active && <span className="text-xs text-[var(--danger)]">This role is switched off, so it opens nothing.</span>}
        </div>
      )}
    </div>
  );
}

export function usePromoterInfo() {
  const [info, setInfo] = useState(null);
  const reload = () => api.get("/admin/access/promoter", { skipCache: true })
    .then(({ data }) => setInfo(data)).catch(() => setInfo(null));
  useEffect(() => { reload(); }, []);
  return [info, reload];
}
