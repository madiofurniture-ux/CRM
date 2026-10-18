"""Per-tenant feature flags — pure functions, no DB, no FastAPI.

Flat module, same convention as permissions.py / lifecycle.py / csv_engine.py
(this codebase has no services/ package and this file does not introduce one).

Why this exists: MADIO and Lucent (two sister-concern tenants, same codebase,
separate databases) regularly want different things — one wants a change the
other doesn't, and the other may want it later once they see it. The rule is
in CLAUDE.md: "One codebase. Divisions and tenants are configuration, not
forks." A feature flag is the config; this module is the single place that
knows which flags exist and what a tenant gets when nothing has been set.

A flag here is a business switch the owner can usually toggle themselves
(Master Data → Feature Flags), not an engineering kill-switch for a half-built
feature — those stay as plain code review / staged rollout, not a FEATURE_FLAGS
entry, or this registry rots into a second settings system nobody trusts.

Adding a flag:
  1. Add one line to FEATURE_FLAGS below (key, label, default, one-line "what
     turns on").
  2. Gate the feature with `has_feature(flags, "key")` at the point of use —
     never `if tenant_id == "lucent"` anywhere in the codebase. That hardcodes
     the fork this module exists to avoid.
  3. Note it in docs/FEATURE_FLAGS.md so a year from now someone can tell which
     tenant asked for what, and why it's off for the other one.
"""
from __future__ import annotations

# key -> (label, default, description). Default is what a tenant gets before
# anyone has touched the toggle — keep new flags default False unless the
# feature is safe/expected everywhere from day one.
FEATURE_FLAGS: dict[str, tuple[str, bool, str]] = {
    # Example entry — replace/remove once a real flag lands.
    # "lucent_custom_quote_terms": (
    #     "Custom quote terms (Lucent)", False,
    #     "Lets Lucent set its own quote validity/payment-terms wording instead of MADIO's defaults.",
    # ),
}


def default_flags() -> dict[str, bool]:
    """Every registered flag at its default, before any tenant override."""
    return {key: default for key, (_, default, _) in FEATURE_FLAGS.items()}


def resolve_flags(saved: dict | None) -> dict[str, bool]:
    """Registry defaults overlaid with whatever this tenant has saved.
    Unknown keys in `saved` (a flag that was removed from the registry) are
    dropped rather than carried forward silently."""
    saved = saved if isinstance(saved, dict) else {}
    out = default_flags()
    for key, value in saved.items():
        if key in out:
            out[key] = bool(value)
    return out


def has_feature(flags: dict | None, key: str) -> bool:
    """True if `key` is on for a tenant's resolved flag dict. Unknown key ->
    False (fail closed, same instinct as tenancy.scope on a missing tenant)."""
    flags = flags if isinstance(flags, dict) else {}
    if key not in FEATURE_FLAGS:
        return False
    return bool(flags.get(key, FEATURE_FLAGS[key][1]))
