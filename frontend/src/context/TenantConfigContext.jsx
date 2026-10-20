import { createContext, useCallback, useContext, useEffect, useState } from "react";
import api from "@/lib/api";

const TenantConfigContext = createContext(null);

const FALLBACK_DIVISIONS = [
  { id: "furniture", name: "Madio Furniture", slug: "Furniture" },
  { id: "map", name: "MAP Premium Acrylic Paints", slug: "MAP" },
  { id: "dw", name: "Madio Doors & Windows", slug: "D&W" },
];

/** Tenant-configured division roster (name/slug/brand color/SKU prefix/stage
 * labels), fetched once from /settings/business-profile and shared app-wide
 * so a sister business entity's own divisions replace Madio's hardcoded
 * three. `reload` lets the Business Settings editor refresh the roster for
 * every other screen right after a save, instead of leaving them stale
 * until the next full page load. Lead sources are a Master Data picklist
 * (hooks/usePicklists), not part of this roster. */
export function TenantConfigProvider({ children }) {
  const [divisions, setDivisions] = useState(FALLBACK_DIVISIONS);
  const [industry, setIndustry] = useState("");
  // What this tenant calls "Division" in its own UI — renamed once in
  // Business Settings (division_label on the business profile), picked up
  // everywhere the word is shown. Defaults to "Division".
  const [divisionLabel, setDivisionLabel] = useState("Division");
  const [loading, setLoading] = useState(true);

  const reload = useCallback(async () => {
    // Nobody signed in (the login screen, a shared catalogue link): the
    // profile needs a login, so keep the fallback roster without asking.
    if (!localStorage.getItem("crm_token")) { setLoading(false); return null; }
    setLoading(true);
    try {
      const { data } = await api.get("/settings/business-profile", { skipCache: true });
      if (data?.divisions?.length) setDivisions(data.divisions);
      setIndustry(data?.industry || "");
      if (data?.division_label) setDivisionLabel(data.division_label);
      return data;
    } catch {
      return null; // keep the fallback roster
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => { reload(); }, [reload]);

  return (
    <TenantConfigContext.Provider value={{ divisions, industry, divisionLabel, loading, reload, setDivisions }}>
      {children}
    </TenantConfigContext.Provider>
  );
}

/** Division roster + custom stage labels + this tenant's own word for
 * "Division" (divisionLabel) for the signed-in tenant. */
export function useTenantConfig() {
  return useContext(TenantConfigContext) || {
    divisions: FALLBACK_DIVISIONS, industry: "", divisionLabel: "Division", loading: false,
    reload: async () => null, setDivisions: () => {},
  };
}
