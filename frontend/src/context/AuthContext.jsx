import { createContext, useContext, useEffect, useRef, useState } from "react";
import api from "@/lib/api";
import { bootstrap, resetBootstrap } from "@/lib/bootstrap";
import { applyTenantTheme } from "@/lib/theme";
import { GATED_MODULES, effectiveGrant, specialAccess } from "@/lib/access";
import { HR_ROLE_BYPASS_MODULES, PAGE_MODULES, pageAccess, ridingHidden, screenOpen } from "@/lib/pageAccess";

const AuthContext = createContext(null);

// Who may open what lives in lib/pageAccess.js (one pure function, shared with the administrator's "Who can open
// this" list). PAGE_MODULES is re-exported here for the screens that imported it from this file.
export { PAGE_MODULES };

const SESSION_KEY = "crm_session";
const readSession = () => {
  try { return JSON.parse(localStorage.getItem(SESSION_KEY) || "null"); } catch { return null; }
};

export function AuthProvider({ children }) {
  const [user, setUser] = useState(null); // null = checking; false = anon; obj = user
  const [loading, setLoading] = useState(true);
  const [tenant, setTenant] = useState(null); // entity config: branding + enabled_modules
  const [roles, setRoles] = useState([]);
  const [rolesReady, setRolesReady] = useState(false);       // the Roles list has been read (canAccess depends on it)
  // The PIN or temporary password just typed, kept in memory only until the person has chosen their own password,
  // so the "Choose your password" screen does not ask for it a second time.
  const pendingSecret = useRef("");
  // This device's sign-in (shared computer? its idle limit), from the sign-in or /auth/me.
  const [session, setSession] = useState(readSession);
  const keepSession = (value) => {
    setSession(value || null);
    try { value ? localStorage.setItem(SESSION_KEY, JSON.stringify(value)) : localStorage.removeItem(SESSION_KEY); } catch { /* storage off */ }
  };

  const loadTenant = () => api.get("/tenants/me").then((r) => setTenant(r.data)).catch(() => setTenant(null));

  // Business Settings' brand colours drive the theme, not just the record.
  useEffect(() => { applyTenantTheme(tenant); }, [tenant]);
  const loadRoles = () => api.get("/roles").then((r) => setRoles(r.data)).catch(() => setRoles([]))
    .finally(() => setRolesReady(true));

  // Company and Roles from the combined answer; whichever it lacks is asked for on its own.
  const fillShell = (boot) => {
    if (boot?.tenant) setTenant(boot.tenant); else loadTenant();
    if (Array.isArray(boot?.roles)) { setRoles(boot.roles); setRolesReady(true); } else loadRoles();
  };

  useEffect(() => {
    const token = localStorage.getItem("crm_token");
    if (!token) {
      setUser(false);
      setLoading(false);
      return;
    }
    // One trip for profile + company + Roles (lib/bootstrap.js); the separate calls only when that isn't to be had.
    const fromMe = () => api
      .get("/auth/me")
      .then((r) => {
        setUser(r.data);
        if (r.data.session !== undefined) keepSession(r.data.session);
        if (!r.data.must_set_password) { loadTenant(); loadRoles(); }
      })
      .catch(() => setUser(false));
    bootstrap()
      .then((boot) => {
        if (!boot) return fromMe();
        setUser(boot.user);
        if (boot.user.session !== undefined) keepSession(boot.user.session);
        if (!boot.user.must_set_password) fillShell(boot);
        return null;
      })
      .finally(() => setLoading(false));
  }, []); // eslint-disable-line react-hooks/exhaustive-deps

  // A session from /auth/login, /auth/google or /auth/set-password. Until the person has chosen a password
  // (must_set_password) the server opens nothing else, so the company and Roles are loaded after that.
  const adopt = (data) => {
    localStorage.setItem("crm_token", data.token);
    localStorage.setItem("crm_user", JSON.stringify(data.user));
    if (data.session !== undefined) keepSession(data.session);
    resetBootstrap();                       // a new sign-in: nothing read for the last one is reused
    setUser(data.user);
    if (!data.user.must_set_password) bootstrap().then(fillShell);
    return data.user;
  };

  // `identifier` is the username or the email on the account.
  // `shared`: "This is a shared computer" — the server signs this device out after the company's idle limit.
  const login = async (identifier, password, shared = false) => {
    const { data } = await api.post("/auth/login", { username: identifier, password, shared_device: shared });
    pendingSecret.current = data.user.must_set_password ? password : "";
    return adopt(data);
  };

  const loginWithGoogle = async (credential, shared = false) => {
    const { data } = await api.post("/auth/google", { credential, shared_device: shared });
    pendingSecret.current = "";
    return adopt(data);
  };

  /** Choose a new password; `current` defaults to the PIN / temporary password typed at this sign-in. */
  const setPassword = async (newPassword, current) => {
    const { data } = await api.post("/auth/set-password", { current: current ?? pendingSecret.current, new_password: newPassword });
    pendingSecret.current = "";
    return adopt(data);
  };
  const hasPendingSecret = () => Boolean(pendingSecret.current);

  /** Signed-in devices: end every other session; this device gets a fresh token. */
  const signOutOtherDevices = async () => {
    const { data } = await api.post("/auth/sessions/sign-out-others");
    localStorage.setItem("crm_token", data.token);
    return data.ended;
  };

  // `reason` (e.g. idle sign-out) is shown once on the sign-in screen.
  const logout = (reason) => {
    pendingSecret.current = "";
    const token = localStorage.getItem("crm_token");
    if (token) {             // ends the session server-side too (the header is set here: the token is cleared below)
      api.post("/auth/logout", null, { headers: { Authorization: `Bearer ${token}` } }).catch(() => {});
    }
    if (typeof reason === "string" && reason) {
      try { sessionStorage.setItem("madio.signedOutReason", reason); } catch { /* storage off */ }
    }
    keepSession(null);
    resetBootstrap();
    localStorage.removeItem("crm_token");
    localStorage.removeItem("crm_user");
    setUser(false);
    setTenant(null);
    window.location.href = "/login";
  };

  // Special access (landing price, supplier names, project money, payroll, attendance): the server's own answer
  // (`special_access` on the signed-in user, from account type, Role and permission sets); lib/access.js otherwise.
  const special = specialAccess(user, roles);
  const hasSpecial = (key) => special.includes(key);

  /** True when the Role covers ALL records of one of `modules` (the server's company_wide reports). */
  const canCompanyWide = (modules) => {
    if (!user || user.needs_role) return false;
    if (user.role === "admin") return true;
    if (!user.role_id) return true;
    return [].concat(modules).some((m) => {
      const p = effectiveGrant(user, roles, m);
      return p.view && p.scope === "all";
    });
  };

  // A list of page ids means any of them (a page several roles share). lib/pageAccess.js
  const canAccess = (pageId) => pageAccess({ user, roles, tenant, special }, pageId);
  // A menu item (a NAV row): its page grant, and not hidden by the person's Role (screen ticks, lib/screens.js).
  const canOpen = (item) => screenOpen({ user, roles, tenant, special }, item);
  const screenHidden = (id) => ridingHidden({ user, roles, tenant, special }, id);

  // Per-action counterpart to canAccess (which only ever checks "view").
  // Mirrors permissions.py's LEGACY_IMPLICIT_ACTIONS server-side: an account
  // with role_id set and a gated module is checked against that specific
  // action's grant; a legacy account (no role_id) or an ungated module keeps
  // canAccess's all-or-nothing view grant for create/edit/delete, but never
  // for approve/export — those never existed in the old pages-only system.
  const canDo = (moduleId, action) => {
    if (action === "view") return canAccess(moduleId);
    if (!canAccess(moduleId)) return false;
    if (user.role === "admin") return true;
    if (user.role === "accountant" && HR_ROLE_BYPASS_MODULES.includes(moduleId)) return true;
    if (moduleId === "payroll" && hasSpecial("run_payroll")) return true;
    if (user.role_id && GATED_MODULES.includes(moduleId)) return effectiveGrant(user, roles, moduleId)[action];
    return action !== "approve" && action !== "export";
  };

  const canSeeCost = !!user && hasSpecial("view_cost");
  // Catalogue work (pictures, documents, product details): landing-price holders, or "Catalogue work" without prices.
  const canDoCatalogue = canSeeCost || (!!user && hasSpecial("manage_catalogue"));

  // The divisions this person's Role works in, or null for every division (also when the person works in every
  // division, `all_divisions`): the same rule as the server's
  // permissions.divisions_for (it limits visitors, leads, quotations and sales orders). The screens use it to
  // offer only those divisions; the server refuses the rest whatever a screen sends.
  const allowedDivisions = (() => {
    if (!user || user.role === "admin" || !user.role_id || user.all_divisions) return null;
    const own = (roles.find((r) => r.id === user.role_id)?.divisions || []).filter(Boolean);
    return own.length ? own : null;
  })();

  return (
    <AuthContext.Provider value={{ user, loading, tenant, roles, refreshTenant: loadTenant, refreshRoles: loadRoles, login, loginWithGoogle, setPassword, hasPendingSecret, signOutOtherDevices, session, logout, canAccess, canOpen, screenHidden, canDo,
      canCompanyWide, canSeeCost, canDoCatalogue, hasSpecial, rolesReady, allowedDivisions }}>
      {children}
    </AuthContext.Provider>
  );
}

export const useAuth = () => useContext(AuthContext);
