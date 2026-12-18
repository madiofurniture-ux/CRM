import { NavLink } from "react-router-dom";

/**
 * Setup → Users & access: the screens that decide who can do what, one strip (docs/ROLE_ACCESS.md).
 * Users = each person's account type, Role and permission sets; Roles & permission sets = what each grants
 * (modules, record scope, special access) plus the per-person access check; Teams = who "their team's" covers;
 * Access history = who changed whose access, and when.
 */
const TABS = [
  { id: "users", to: "/admin/roles", label: "Users" },
  { id: "roles", to: "/admin/roles-permissions", label: "Roles & permission sets" },
  { id: "teams", to: "/admin/teams", label: "Teams" },
  { id: "history", to: "/admin/access-history", label: "Access history" },
];

export default function AccessTabs({ active }) {
  return (
    <div className="mb-4 max-w-full overflow-x-auto" data-testid="access-tabs">
      <div className="inline-flex items-center gap-1 bg-[var(--surface-2)] rounded-lg p-0.5">
        {TABS.map((t) => (
          <NavLink key={t.id} to={t.to} end data-testid={`access-tab-${t.id}`}
            className={() => `px-3 py-1.5 text-sm rounded-md font-medium whitespace-nowrap shrink-0 transition ${
              active === t.id ? "bg-white shadow-sm text-[var(--ink)]" : "text-[var(--ink-2)]"}`}>
            {t.label}
          </NavLink>
        ))}
      </div>
    </div>
  );
}
