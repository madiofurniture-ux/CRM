import { Navigate, useLocation } from "react-router-dom";
import { useAuth } from "@/context/AuthContext";
import { NAV, firstAccessiblePath, landingPagePath } from "@/lib/nav";
import { RIDING_SCREENS } from "@/lib/screens";
import ChoosePassword from "@/components/auth/ChoosePassword";

// `landing` marks the routes a signed-in user is sent to by default ("/" and
// "/overview", both page="dashboard"). Dashboard isn't on every Role, and an
// admin can also pick a specific launch page per person in Role Manager
// (users.landing_page) — so a landing route first honors that explicit
// choice if it's still open to them, then falls back to the first page in
// nav order they can open if Dashboard itself is blocked. Everywhere else,
// being blocked is the real answer and stays a "No access" screen.
// The menu screen a route belongs to, when it rides another module's row (Deals rides Quotations): its own page and
// the pages under it (/product-sets/:id). A Role can hide such a screen (lib/screens.js), so its route closes too.
const RIDING_ITEMS = NAV.filter((n) => RIDING_SCREENS.includes(n.id) && n.to && n.to !== "/")
  .sort((a, b) => b.to.length - a.to.length);
export const ridingItemFor = (path) => RIDING_ITEMS.find((n) => path === n.to || String(path || "").startsWith(`${n.to}/`)) || null;

export default function ProtectedRoute({ children, page, landing }) {
  const { user, loading, canAccess, canOpen, screenHidden } = useAuth();
  const location = useLocation();
  if (loading) {
    return (
      <div className="flex items-center justify-center h-screen text-[var(--ink-2)] font-heading text-sm tracking-wide">
        Loading…
      </div>
    );
  }
  if (!user) return <Navigate to="/login" replace />;
  // Signed in with an old PIN or a temporary password: nothing opens until they choose their own password.
  if (user.must_set_password) return <ChoosePassword />;
  // A launch page applies to arriving, not to a tab the person clicked to open this page (state.picked).
  if (landing && !user.needs_role && !location.state?.picked) {
    const chosen = landingPagePath(user.landing_page, canAccess, canOpen);
    if (chosen && chosen !== location.pathname) return <Navigate to={chosen} replace />;
  }
  const riding = screenHidden ? ridingItemFor(location.pathname) : null;
  if ((page && !canAccess(page)) || (riding && screenHidden(riding.id))) {
    if (landing && !user.needs_role) {
      const fallback = firstAccessiblePath(canAccess, user.role === "admin", canOpen);
      if (fallback && fallback !== location.pathname) return <Navigate to={fallback} replace />;
    }
    return (
      <div className="flex items-center justify-center h-full p-10 text-center">
        <div>
          <h2 className="font-heading text-2xl text-[var(--ink)] mb-2">{user.needs_role ? "No Role assigned" : "No access"}</h2>
          <p className="text-[var(--ink-2)] text-sm" data-testid="no-access-reason">
            {user.needs_role
              ? "Your account has no Role yet, so nothing is open to you. Ask an administrator to assign one in Role Manager."
              : "Your role doesn’t have permission for this page. Contact admin."}
          </p>
        </div>
      </div>
    );
  }
  return children;
}
