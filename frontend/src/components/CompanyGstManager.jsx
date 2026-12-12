import { useEffect, useState } from "react";
import { toast } from "sonner";
import { Plus, Trash2 } from "lucide-react";
import api, { formatApiError } from "@/lib/api";
import { useAuth } from "@/context/AuthContext";
import { GST_STATES, gstinProblem, pinProblem } from "@/lib/gstPlaces";

/** Master Data → Company & GST: what tax invoices and e-way bills print as the seller (legal name, GSTIN, state,
 * address, PIN), the bank and UPI details on the invoice, who signs, and the places goods leave from (Main Store,
 * godowns), whose PIN codes fill Part A of the e-way bill. Saves through PUT /settings/office, which only changes the
 * fields sent, so the attendance geofence stays as it is. docs/EWAY_BILL.md */
const COMPANY = [
  ["legal_name", "Legal name (as on the GST certificate)"], ["name", "Trade name"], ["gstin", "Company GSTIN"],
  ["address", "Registered address"], ["pincode", "PIN code"], ["phone", "Phone"], ["email", "Email"],
];
const BANK = [
  ["bank_name", "Bank"], ["bank_account_name", "Account name"], ["bank_account_no", "Account number"],
  ["bank_ifsc", "IFSC"], ["bank_branch", "Branch"], ["upi_id", "UPI ID"], ["signatory", "Authorised signatory"],
];
const blankPlace = (name = "") => ({ id: "", name, address1: "", address2: "", place: "", pincode: "", state: "Telangana", gstin: "" });

export default function CompanyGstManager() {
  const { user } = useAuth();
  const isAdmin = user?.role === "admin";
  const [st, setSt] = useState(null);
  const [saving, setSaving] = useState(false);
  useEffect(() => {
    api.get("/settings/office", { skipCache: true }).then(({ data }) => setSt(data)).catch(() => setSt({}));
  }, []);
  if (!st) return <div className="text-sm text-[var(--ink-3)]">Loading company details…</div>;

  const set = (k, v) => setSt((s) => ({ ...s, [k]: v }));
  const places = st.dispatch_places || [];
  const setPlace = (i, k, v) => set("dispatch_places", places.map((p, j) => (j === i ? { ...p, [k]: v } : p)));
  const problems = [
    gstinProblem(st.gstin) && `Company GSTIN: ${gstinProblem(st.gstin)}`,
    pinProblem(st.pincode) && `Company PIN code: ${pinProblem(st.pincode)}`,
    ...places.flatMap((p) => [
      !p.name && "Each dispatch place needs a name.",
      pinProblem(p.pincode) && `${p.name || "Dispatch place"} PIN code: ${pinProblem(p.pincode)}`,
      gstinProblem(p.gstin) && `${p.name || "Dispatch place"} GSTIN: ${gstinProblem(p.gstin)}`,
    ]),
  ].filter(Boolean);

  const save = async () => {
    if (problems.length) { toast.error(problems[0]); return; }
    setSaving(true);
    try {
      const keys = [...COMPANY, ...BANK].map(([k]) => k).concat(["home_state", "eway_threshold", "dispatch_places"]);
      const { data } = await api.put("/settings/office", Object.fromEntries(keys.map((k) => [k, st[k] ?? ""])));
      setSt(data);
      toast.success("Company & GST details saved");
    } catch (e) { toast.error(formatApiError(e.response?.data?.detail) || "Couldn't save"); }
    finally { setSaving(false); }
  };
  const field = "px-2.5 py-1.5 rounded-md border border-[var(--border)] text-sm bg-white w-full";
  const input = (k, label, extra = {}) => (
    <label key={k} className="text-xs text-[var(--ink-3)] block">
      {label}
      <input className={field} value={st[k] ?? ""} disabled={!isAdmin} onChange={(e) => set(k, e.target.value)}
             data-testid={`company-${k}`} {...extra} />
    </label>
  );

  return (
    <section className="bg-[var(--surface)] border border-[var(--border)] rounded-xl p-4 space-y-5" data-testid="company-gst">
      <div>
        <h3 className="font-heading font-semibold">Company &amp; GST</h3>
        <p className="text-xs text-[var(--ink-3)]">
          What tax invoices and e-way bills print for the seller. The GSTIN's first two digits must match the GST state.
          {!isAdmin && " Only an admin can change these."}
        </p>
      </div>

      <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
        {COMPANY.map(([k, label]) => input(k, label, k === "gstin" ? { maxLength: 15, placeholder: "36ABCDE1234F1Z5" } : {}))}
        <label className="text-xs text-[var(--ink-3)] block">
          GST state
          <select className={field} value={st.home_state || "Telangana"} disabled={!isAdmin}
                  onChange={(e) => set("home_state", e.target.value)} data-testid="company-home_state">
            {GST_STATES.map((s) => <option key={s}>{s}</option>)}
          </select>
        </label>
        <label className="text-xs text-[var(--ink-3)] block">
          E-way bill needed above (₹)
          <input type="number" min="0" className={field} value={st.eway_threshold ?? 50000} disabled={!isAdmin}
                 onChange={(e) => set("eway_threshold", Number(e.target.value) || 0)} data-testid="company-eway_threshold" />
        </label>
      </div>

      <div className="space-y-2">
        <div className="text-sm font-medium">Bank, UPI and signatory on the invoice</div>
        <div className="grid grid-cols-1 md:grid-cols-2 gap-3">{BANK.map(([k, label]) => input(k, label))}</div>
      </div>

      <div className="space-y-2" data-testid="company-dispatch-places">
        <div className="text-sm font-medium">Dispatch places</div>
        <p className="text-xs text-[var(--ink-3)]">Where goods leave from. The e-way bill's "dispatch from" address and PIN code come from here. Leave a place's GSTIN empty when it's under the company GSTIN.</p>
        {places.map((p, i) => (
          <div key={p.id || i} className="grid grid-cols-2 md:grid-cols-4 gap-2 items-end border-t border-[var(--border)] pt-2">
            {[["name", "Name"], ["address1", "Address line 1"], ["address2", "Address line 2"], ["place", "City"],
              ["pincode", "PIN code"]].map(([k, label]) => (
              <label key={k} className="text-xs text-[var(--ink-3)] block">
                {label}
                <input className={field} value={p[k] || ""} disabled={!isAdmin} onChange={(e) => setPlace(i, k, e.target.value)}
                       maxLength={k === "pincode" ? 6 : undefined} data-testid={`place-${i}-${k}`} />
              </label>
            ))}
            <label className="text-xs text-[var(--ink-3)] block">
              State
              <select className={field} value={p.state || "Telangana"} disabled={!isAdmin}
                      onChange={(e) => setPlace(i, "state", e.target.value)}>
                {GST_STATES.map((s) => <option key={s}>{s}</option>)}
              </select>
            </label>
            {isAdmin && (
              <button type="button" className="btn-ghost text-sm justify-self-start" aria-label={`Remove ${p.name || "place"}`}
                      onClick={() => set("dispatch_places", places.filter((_, j) => j !== i))}>
                <Trash2 size={14} />
              </button>
            )}
          </div>
        ))}
        {isAdmin && (
          <div className="flex flex-wrap gap-2">
            {["Main Store", "Bollaram Godown"].filter((n) => !places.some((p) => p.name === n)).map((n) => (
              <button key={n} type="button" className="btn-ghost text-sm" onClick={() => set("dispatch_places", [...places, blankPlace(n)])}>
                <Plus size={14} className="inline" /> {n}
              </button>
            ))}
            <button type="button" className="btn-ghost text-sm" onClick={() => set("dispatch_places", [...places, blankPlace()])}
                    data-testid="place-add">
              <Plus size={14} className="inline" /> Another place
            </button>
          </div>
        )}
      </div>

      {isAdmin && (
        <div className="flex items-center gap-3">
          <button type="button" className="btn-primary text-sm" disabled={saving} onClick={save} data-testid="company-save">
            {saving ? "Saving…" : "Save company details"}
          </button>
          {problems.length > 0 && <span className="text-xs text-[var(--danger,#b91c1c)]">{problems[0]}</span>}
        </div>
      )}
    </section>
  );
}
