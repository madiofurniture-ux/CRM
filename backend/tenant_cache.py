"""A few seconds' memory for what nearly every request re-reads: a company's Roles and its hide rules.

Every list screen used to ask the database for the signed-in user, the company's hide rules, its Roles and then the
data itself, one after another. When the database is a network hop away each is a wait of its own; the Roles and the
hide rules change a few times a year. They are now remembered per company for `TENANT_CACHE_SECONDS` (default 10)
and dropped the moment this server changes them (`drop`), so an edit shows at once on the instance that made it and,
at worst, within the TTL on any other.

What is NOT cached: the user's own record (deactivating someone, a changed password or "sign out everywhere" must
end access at once) and anything business data. Set TENANT_CACHE_SECONDS=0 to switch it off. Docs: docs/PERFORMANCE.md.
"""
from __future__ import annotations

import copy
import os
import time
from typing import Any, Awaitable, Callable, Optional

_store: dict = {}


def ttl() -> float:
    try:
        return max(0.0, float(os.environ.get("TENANT_CACHE_SECONDS", "10")))
    except ValueError:
        return 10.0


async def get(db: Any, tenant: str, name: str, loader: Callable[[], Awaitable[Any]]) -> Any:
    """The remembered value for (company, name), else `await loader()` and remember it. Callers get their own copy.
    Keyed by the database object too, so two databases in one process (the test suite) never share an entry."""
    seconds = ttl()
    if seconds <= 0:
        return await loader()
    key = (id(db), tenant, name)
    now = time.monotonic()
    hit = _store.get(key)
    if hit and hit[0] > now:
        return copy.deepcopy(hit[1])
    value = await loader()
    _store[key] = (now + seconds, copy.deepcopy(value))
    if len(_store) > 2000:                     # many companies: forget the expired ones
        for k in [k for k, v in _store.items() if v[0] <= now]:
            _store.pop(k, None)
    return value


def drop(tenant: Optional[str] = None, name: Optional[str] = None) -> None:
    """Forget what is remembered for a company (and one name), or everything."""
    for k in [k for k in _store if (tenant is None or k[1] == tenant) and (name is None or k[2] == name)]:
        _store.pop(k, None)
