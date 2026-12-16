import { Link } from "react-router-dom";
import { UserPlus } from "lucide-react";
import { useAuth } from "@/context/AuthContext";

/**
 * One tap from a launch page to a new walk-in (docs/TODAY_PANEL.md "Log Visitor shortcut"): opens Visitors with the
 * Log Visitor form already open (`/visitors?new=1`), as Salesforce's Home quick actions and Dynamics 365's "+" quick
 * create put the everyday "new record" one tap away. Shown only to logins that may create walk-ins, the same grant
 * the Visitors page checks.
 */
export const LOG_VISITOR_PATH = "/visitors?new=1";

export default function LogVisitorShortcut({ className = "" }) {
  const canDo = useAuth()?.canDo;
  if (!canDo?.("visitors", "create")) return null;
  return (
    <Link to={LOG_VISITOR_PATH} data-testid="home-log-visitor" aria-label="Log Visitor" title="Log a new walk-in"
          className={`inline-flex items-center justify-center gap-1.5 shrink-0 rounded-[var(--radius-md,0.5rem)] bg-[var(--color-primary)] text-white font-semibold text-sm min-h-[40px] px-3 hover:bg-[var(--color-primary-hover)] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[var(--color-primary)] ${className}`}>
      <UserPlus size={16} aria-hidden="true" />
      <span>Log Visitor</span>
    </Link>
  );
}
