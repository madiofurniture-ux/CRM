import { Navigate, useLocation } from "react-router-dom";
import { useAuth } from "@/context/AuthContext";
import { firstAccessiblePath } from "@/lib/nav";

// `landing` marks the routes a signed-in user is sent to by default ("/" and
// "/overview", both page="dashboard") — Dashboard isn't on every Role, so
// blocked there means "send them to the first page they can actually open",
// not "show No access" the moment they log in. Everywhere else, being
// blocked is the real answer and stays a "No access" screen.
export default function ProtectedRoute({ children, page, landing }) {
  const { user, loading, canAccess } = useAuth();
  const location = useLocation();
  if (loading) {
    return (
      <div className="flex items-center justify-center h-screen text-[var(--ink-2)] font-heading text-sm tracking-wide">
        Loading…
      </div>
    );
  }
  if (!user) return <Navigate to="/login" replace />;
  if (page && !canAccess(page)) {
    if (landing && !user.needs_role) {
      const fallback = firstAccessiblePath(canAccess, user.role === "admin");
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
