"""A quotation's versions side by side (docs/QUOTATIONS.md "Comparing versions").

Pure functions over `quote_lines` rows: no database, no tenant, no user. The route
(`GET /quotes/{id}/versions/compare` in server.py) fetches the lines through
`tenancy.scope` and passes them in.

A revision copies every line of the outgoing version forward (`POST /quotes/{id}/revise`). Since this module was
added, each copy carries `origin_line_id`: the id of the line it was first made as, so a line is followed through
every version even when its description, rate or quantity changes. Lines copied before that have no
`origin_line_id`; they are paired by product code (else description) and room, in order.

Only selling figures leave this module: never `cost_rate`, `mfg_rate` or any landing price.
"""
from __future__ import annotations

from typing import Iterable

import lifecycle as lc

# What a version's line shows on the compare screen, and which of those count as a change.
SHOWN = ("description", "sku", "group", "qty", "rate", "amount", "discount_pct", "w", "h", "sft")
COMPARED = ("description", "sku", "group", "qty", "rate", "discount_pct", "w", "h", "amount")
NUMERIC = {"qty", "rate", "amount", "discount_pct", "w", "h", "sft"}


def version_of(line: dict) -> int:
    try:
        return int(line.get("version") or 1)
    except (TypeError, ValueError):
        return 1


def origin(line: dict) -> str:
    """The id a line is followed by across versions: the line it was first made as."""
    return str(line.get("origin_line_id") or line.get("id") or "")


def lines_of(all_lines: Iterable[dict], version: int) -> list:
    """One version's lines, with sft and amount worked out the way the workspace does."""
    return [lc.calc_line(dict(l)) for l in all_lines if version_of(l) == version]


def _shown(line: dict) -> dict:
    out = {k: line.get(k) for k in SHOWN}
    for k in NUMERIC:
        out[k] = lc.money(out.get(k))
    out["description"] = str(out.get("description") or "").strip()
    out["sku"] = str(out.get("sku") or "").strip()
    out["group"] = str(out.get("group") or "").strip()
    return out


def summaries(all_lines: Iterable[dict], current: int) -> list:
    """Every version, newest first: number, line count, the lines' total and when it was started.

    An earlier version's header discount, transport and GST were overwritten by later saves, so only its lines'
    total is known; the current version's full total is on the quote itself."""
    rows = list(all_lines)
    versions = sorted({version_of(l) for l in rows} | {int(current or 1)}, reverse=True)
    out = []
    for v in versions:
        lines = lines_of(rows, v)
        started = min((str(l.get("created_at") or "") for l in lines if l.get("created_at")), default="")
        out.append({"version": v, "lines": len(lines), "lines_total": lc.lines_subtotal(lines),
                    "started_at": started, "current": v == int(current or 1)})
    return out


def _fallback_key(line: dict) -> tuple:
    name = str(line.get("sku") or "").strip().lower() or " ".join(str(line.get("description") or "").lower().split())
    return name, str(line.get("group") or "").strip().lower()


def _same(a, b, numeric: bool) -> bool:
    if numeric:
        return abs(lc.money(a) - lc.money(b)) < 0.005
    return str(a or "").strip() == str(b or "").strip()


def compare(all_lines: Iterable[dict], older: int, newer: int) -> dict:
    """What changed from version `older` to version `newer`: lines added, removed and changed (each change with
    its before and after), the lines kept as they were, and how the lines' total moved."""
    rows = list(all_lines)
    a, b = lines_of(rows, older), lines_of(rows, newer)
    pairs: list = []
    left_b = list(b)

    # 1. Followed by origin (lines copied by a revision since origin_line_id was added).
    by_origin: dict = {}
    for line in left_b:
        by_origin.setdefault(origin(line), []).append(line)
    left_a = []
    for line in a:
        hit = by_origin.get(origin(line)) or by_origin.get(str(line.get("id") or ""))
        if hit:
            match = hit.pop(0)
            left_b.remove(match)
            pairs.append((line, match))
        else:
            left_a.append(line)

    # 2. Older copies: the same product code (else description) in the same room, in order.
    by_key: dict = {}
    for line in left_b:
        by_key.setdefault(_fallback_key(line), []).append(line)
    removed = []
    for line in left_a:
        hit = by_key.get(_fallback_key(line))
        if hit:
            match = hit.pop(0)
            left_b.remove(match)
            pairs.append((line, match))
        else:
            removed.append(line)
    added = left_b

    changed, same = [], []
    for before, after in pairs:
        diffs = [{"field": k, "before": _shown(before)[k], "after": _shown(after)[k]}
                 for k in COMPARED if not _same(before.get(k), after.get(k), k in NUMERIC)]
        row = {"before": _shown(before), "after": _shown(after)}
        if diffs:
            changed.append({**row, "changes": diffs})
        else:
            same.append(row["after"])

    total_a, total_b = lc.lines_subtotal(a), lc.lines_subtotal(b)
    return {
        "older": older, "newer": newer,
        "added": [_shown(l) for l in added],
        "removed": [_shown(l) for l in removed],
        "changed": changed,
        "unchanged": same,
        "totals": {"older": total_a, "newer": total_b, "difference": round(total_b - total_a, 2),
                   "older_lines": len(a), "newer_lines": len(b)},
    }
