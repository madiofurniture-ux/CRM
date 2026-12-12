"""Finish selection for Madio Architectural Plasters (docs/DATA_MODEL_FIXES.md "Finish selections").

A `finish_selections` row is the shade / texture / sheen the customer chose for one area of a Madio Architectural
Plasters project, usually shown on a Sample Library board: Proposed → Approved (customer's name, when, a photo of the
signed board) or Rejected. Ticking the project's "Sample Approval" milestone needs at least one Approved selection; a
quotation line carries `finish_selection_id` (copied to the order line), and a quotation of this division can't become
an order while a line has no approved finish (company setting `finish_selection.required`, on by default). Nothing
here reads or writes the database.
"""
from __future__ import annotations

from typing import Iterable, Optional

import lifecycle as lc

PROPOSED, APPROVED, REJECTED = "Proposed", "Approved", "Rejected"
STATUSES = (PROPOSED, APPROVED, REJECTED)
FINISH_FIELDS = ("shade", "code", "texture", "sheen", "area_name", "area_sqft")
TEXT_FIELDS = {"shade": 80, "code": 40, "texture": 80, "sheen": 40, "area_name": 120, "notes": 1000}
SAMPLE_APPROVAL_STAGE = "Sample Approval"


def is_map(division) -> bool:
    return lc.deal_division({"division": division}) in {"map", "madio architectural plasters"}


def clean(body: dict, existing: Optional[dict] = None) -> dict:
    """The editable fields of a selection; a shade or texture is needed. Changing a finish field of an Approved (or
    Rejected) selection puts it back to Proposed: the customer approved something else."""
    out = {}
    for k, n in TEXT_FIELDS.items():
        if k in body:
            out[k] = str(body.get(k) or "").strip()[:n]
    if "area_sqft" in body:
        sq = lc.money(body.get("area_sqft"))
        if sq < 0:
            raise ValueError("Area can't be negative")
        out["area_sqft"] = round(sq, 2)
    merged = {**(existing or {}), **out}
    if not (merged.get("shade") or merged.get("code") or merged.get("texture")):
        raise ValueError("Give the shade, its code or the texture")
    if existing and existing.get("status") in (APPROVED, REJECTED) and any(
            k in out and out[k] != existing.get(k) for k in FINISH_FIELDS):
        out.update(status=PROPOSED, approved_by_customer="", approved_at="", approved_by_id="", approval_photo="",
                   rejected_reason="")
    return out


def line_problems(lines: Iterable[dict], selections: dict) -> list:
    """Why a Madio Architectural Plasters quotation can't become an order: each line naming no finish, a finish that
    isn't Approved, or one of another project. `selections` {id: selection} are the quotation's project's."""
    out = []
    for i, ln in enumerate(lines or (), 1):
        label = str(ln.get("description") or ln.get("sku") or f"Line {i}")[:60]
        fid = str(ln.get("finish_selection_id") or "")
        sel = selections.get(fid)
        if not fid:
            out.append(f"{label}: no finish chosen")
        elif not sel:
            out.append(f"{label}: its finish isn't on this project")
        elif sel.get("status") != APPROVED:
            out.append(f"{label}: finish {sel.get('shade') or sel.get('code') or ''} is {sel.get('status')}")
    return out


def from_sample(sample: dict) -> Optional[dict]:
    """The selection a Madio Architectural Plasters finish sample made for a project gives in the backfill."""
    if sample.get("record_type") != "finish" or not sample.get("project_id"):
        return None
    status = {"Approved": APPROVED, "Rejected": REJECTED}.get(sample.get("approval") or "", PROPOSED)
    return {"project_id": sample["project_id"], "sample_id": sample.get("id", ""),
            "shade": str(sample.get("colour_name") or sample.get("name") or "")[:80],
            "code": str(sample.get("colour_code") or "")[:40], "texture": str(sample.get("finish") or "")[:80],
            "sheen": "", "area_name": "", "area_sqft": 0.0, "status": status,
            "approved_by_customer": str(sample.get("made_for_name") or "") if status == APPROVED else "",
            "approved_at": str(sample.get("updated_at") or "") if status == APPROVED else "",
            "approval_photo": "", "notes": f"From sample {sample.get('sample_no') or ''}".strip()}
