import { createContext, useCallback, useContext, useEffect, useRef, useState } from "react";
import api from "@/lib/api";
import { bootstrap } from "@/lib/bootstrap";

const TenantConfigContext = createContext(null);

const FALLBACK_DIVISIONS = [
  { id: "furniture", name: "Madio Furniture", slug: "Furniture" },
  { id: "map", name: "MAP Madio Architectural Plasters", slug: "MAP" },
  { id: "dw", name: "Madio Doors & Windows", slug: "D&W" },
];

/** Tenant-configured division roster (name/slug/brand color/SKU prefix/stage
 * labels), fetched once from /settings/business-profile and shared app-wide
 * so a sister business entity's own divisions replace Madio's hardcoded
 * three. `reload` lets the Business Settings editor refresh the roster for
 * every other screen right after a save, instead of leaving them stale
 * until the next full page load. */
export function TenantConfigProvider({ children }) {
  const [divisions, setDivisions] = useState(FALLBACK_DIVISIONS);
  // What this tenant calls "Division" in its own UI — renamed once in
  // Business Settings (division_label on the business profile), picked up
  // everywhere the word is shown. Defaults to "Division".
  const [divisionLabel, setDivisionLabel] = useState("Division");
  const [loading, setLoading] = useState(true);
  // The company's look (docs/THEMES.md), set by an admin; null until the profile has loaded.
  const [uiSkin, setUiSkin] = useState(null);

  const first = useRef(true);
  const reload = useCallback(async () => {
    // Nobody signed in (the login screen, a shared catalogue link): the
    // profile needs a login, so keep the fallback roster without asking.
    const firstRead = first.current;
    first.current = false;
    if (!localStorage.getItem("crm_token")) { setLoading(false); return null; }
    setLoading(true);
    try {
      // The first read rides the app's page-load call; a reload (after a save) always asks afresh.
      const boot = firstRead ? await bootstrap() : null;
      const data = boot?.business_profile || (await api.get("/settings/business-profile")).data;
      if (data?.divisions?.length) setDivisions(data.divisions);
      if (data?.division_label) setDivisionLabel(data.division_label);
      if (data?.ui_skin) setUiSkin(data.ui_skin);
      return data;
    } catch {
      return null; // keep the fallback roster
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => { reload(); }, [reload]);

  return (
    <TenantConfigContext.Provider value={{ divisions, divisionLabel, uiSkin, loading, reload, setDivisions }}>
      {children}
    </TenantConfigContext.Provider>
  );
}

/** Division roster + custom stage labels + this tenant's own word for
 * "Division" (divisionLabel) for the signed-in tenant. */
export function useTenantConfig() {
  return useContext(TenantConfigContext) || {
    divisions: FALLBACK_DIVISIONS, divisionLabel: "Division", uiSkin: null, loading: false,
    reload: async () => null, setDivisions: () => {},
  };
}
