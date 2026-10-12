# Modern UI shell

Branch `codex/modernize-crm-ui`, based on `ca2103e` (`claude/architect-studio-2026-10`). **Frontend only.** `git diff ca2103e -- backend` is empty: no route,
permission, tenant, storage, pricing, approval or notification code changed, and nothing here runs a migration.

## What changed
* **Shell** (`components/modern/*`, `lib/navModel.js`): a top bar (sidebar toggle, brand, global search with Ctrl/⌘ K, reminders, account menu) over a
  collapsible, grouped left sidebar (Home, Sales, Catalogue, Customers, Delivery, Stock, Finance, Insights, People, Setup). Collapsed = icon rail with
  names kept as tooltips and accessible names; groups fold and the choice is remembered per browser (the group of the current page never folds); on
  a phone the sidebar is a drawer (focus moves in and stays in, Escape or the close button or a link closes it, focus returns to the menu button).
* **Which pages are listed** is the rule the other shells already used (`canAccess`, admin-only, landing-price-only, the reversible module flags). A
  page added to `lib/nav.js` appears automatically (a test asserts every nav item is in exactly one section). Hiding a link is not access control:
  every API route still checks on the server.
* **Tokens** (`index.css`, `[data-ui-shell="modern"]`): white and neutral surfaces, navy `#14213d` text/brand mark, indigo `#3347c4` primary. Contrast
  (against white / the page background): primary 7.4, muted text 7.5 / 7.0, success 5.4, warning 5.4, danger 6.6, primary on its soft tint 6.5. Legacy
  `--bg/--brand/--ink` tokens and a handful of fixed Tailwind blues are remapped under this shell so older pages follow the palette without edits.
  Plain tables get a header/hover default at zero specificity (a page's own classes still win). A single keyboard focus ring; reduced motion respected.
* **Page header** (`components/Topbar.jsx`, modern branch): breadcrumb, title, subtitle, the page's own actions, Privacy Mode and the Add button. The
  props are unchanged, so no page needed editing.
* **Shared components** (`components/ui/*`): `Button` / `IconButton` (loading disables and announces busy), `Alert`, `Breadcrumbs`, `SearchInput`,
  `Pagination`, `DataTable` (sortable headers with `aria-sort`, client or server paging, loading / error / empty states), `Dialog` (also as a drawer) and
  `useDialogFocus`. `PrimaryButton`, `SecondaryButton`, `StatusBadge`, `StageBadge`, `KpiCard`, `MetricCard`, `SectionCard`, `PageHeader`,
  `EmptyState`, `ErrorState` keep their props and now share the look.
* **Architect Studio:** the product drawer, manager and board picker use `Dialog` (labelled, Escape, focus trap; with two open, Escape closes the inner
  one), and the hero uses the brand tokens. No Studio logic changed.
* **Accessibility fixes on existing screens** found by the axe run: names on unlabelled filter and row `<select>`s (Leads, Customers, Quotes, Projects,
  Inventory, Tasks) and on the Tasks check and delete buttons. Attributes only; no behaviour.

## Rollback
`REACT_APP_UI_SHELL=lightning` (the previous default) or `=sidebar`, then rebuild. Both still build. Pages are identical under every shell.

## Frontend test discrepancy: cause and fix
`npm test` is `craco test` (Create React App). Without `CI=true` it starts **watch mode, which runs only tests related to files changed since the last
commit**. On a clean checkout where everything is committed it prints `No tests found related to files changed since last commit.` and exits, which is
the "no frontend tests" result. Reproduced here with a clean tree: `env -u CI craco test --watch` prints exactly that, while
`CI=true npx craco test --watchAll=false` discovers every suite. The tests were never missing, and the configuration was not touched.
The CI workflow only built the frontend and never ran its tests, so this could go unnoticed; it now runs `npm test -- --watchAll=false` before the build
(Jest exits non-zero if it finds no tests, so the step cannot pass by discovering nothing). Documented command: `cd frontend && CI=true npm test -- --watchAll=false`.

## Deployment audit for pushing this branch (evidence, 2026-10-12)
* Render production and staging services: `branch: main`, auto-deploy on commit. A push to this branch does not deploy either; their last deploys are still `8adf68d`.
* Netlify `madiocrm` (crm.madio.in): production context built from `main` (last deploy `8adf68d`); no Netlify deploy or status has appeared for any feature-branch push. Its branch-deploy setting could not be read.
* Cloudflare Pages project `crm`: every feature-branch push gets a **Branch Preview** (`<branch>.crm-9p8.pages.dev`), a non-production deployment. Its `/api/*` function (`frontend/functions/api/[[path]].js`) forwards to the **production** API (`madio-crm-api.onrender.com`), so a preview is a new front end for production data, not an isolated environment. Anyone who signs in on a preview acts on production. Which Cloudflare branch is production is not verifiable from here.
* Nothing in a branch push changes environment variables, runs a migration or touches data.

## Not changed and still open (owner actions)
Unchanged by this branch; see `docs/GOLIVE_SPRINT_STATUS.md` and the release review: `main` protection is not enforceable on the free plan (and Render / Netlify auto-deploy `main`),
the live Role migration report and the role-less account behaviour (F14) in `ca2103e`, production SharePoint readiness and the secret rotation, staging deployment and
isolation proof, a real restore drill, the public fork, and the Cloudflare production branch.
