# Feature Flags

MADIO and Lucent are two sister-concern tenants on one codebase, separate
databases. They regularly want different things, and a thing one wants now
is often something the other wants later once it exists. The rule in
`CLAUDE.md` is "one codebase, tenants are configuration, not forks" — this
is that rule applied to brand-specific asks instead of divisions.

## How it works

| | |
|---|---|
| **Registry** | `backend/feature_flags.py`, `FEATURE_FLAGS` dict: `key -> (label, default, description)`. This is the single place that lists every flag that exists. |
| **Storage** | `settings` collection, one document per tenant with `key: "feature_flags"`, `flags: {key: bool}` — same shape as `picklists`. Unset keys resolve to the registry default (`feature_flags.resolve_flags`). |
| **Reading in code** | `feature_flags.has_feature(flags_dict, "key")`. Fails closed: an unregistered key is always `False`. Never write `if tenant_id == "lucent"` — that's a fork wearing a disguise; gate behavior with a flag instead. |
| **API** | `GET /api/feature-flags` (any authenticated user — the frontend gates UI on it) and `PUT /api/feature-flags/{key}` (admin only, audited as `feature_flag_changed`). |
| **UI** | Master Data → Feature Flags (`FeatureFlagsManager.jsx`) — one checkbox per registered flag, toggled live, no deploy. |

## Adding a flag

1. One line in `FEATURE_FLAGS` — key, label, default (usually `False`),
   one-sentence description of what turns on.
2. Gate the feature at the point of use with `has_feature(...)`. Build the
   feature itself tenant-agnostic — the flag is the only thing that varies.
3. Add a row below so a year from now someone can tell which tenant asked
   for what, and why it's off for the other one.
4. If the feature needs more than a bool (a per-tenant value, not on/off),
   it's not a feature flag — it's a setting. Add it to the tenant's
   `settings` doc under its own key instead of forcing it through this
   registry.

## Current flags

| Key | Default | For | Notes |
|---|---|---|---|
| _(none yet — this table fills in as flags are added)_ | | | |
