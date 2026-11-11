"""Approval processes: tenant-built sign-off chains, in the spirit of Salesforce Approval Processes.

A process belongs to one entity (quotation, sales order, purchase order, ...) and has
  * entry conditions - the same field comparisons a flow uses; a record that doesn't meet them can't be submitted;
  * steps - up to MAX_STEPS in order, each naming who approves: a person, anyone holding a Role, the submitter's
    manager (the account's "reports to"), the record owner's manager, or any administrator;
  * actions - what runs when the last step approves, and when any step rejects (the flow steps: set a field, move the
    stage, update a related record, create a task, alert, assign, message the customer).

Everything here is pure (no db, no FastAPI): validation and the request's state machine. server.py owns people,
persistence, tasks and running the actions.

A request is `{status: pending|approved|rejected|recalled, step_index, steps (a copy taken at submit, so editing the
process never changes one in flight), eligible: [{id, name}] for the current step, history: [...]}`.
"""
from __future__ import annotations

from typing import Any, Optional

import flows as flowlib
import models as m
import tenancy
import workflow_rules as wf

MAX_PROCESSES = 30
MAX_STEPS = 5
MAX_ACTIONS = 8
APPROVER_TYPES = ("user", "role", "submitter_manager", "owner_manager", "admin")
APPROVER_LABELS = {
    "user": "A named person",
    "role": "Anyone with a Role",
    "submitter_manager": "The submitter's manager",
    "owner_manager": "The record owner's manager",
    "admin": "Any administrator",
}
# Steps a process may run when it finishes (flows.STEP_TYPES minus waits, decisions and a nested submit).
ACTION_TYPES = ("create_task", "alert_user", "set_field", "set_stage", "update_related", "assign_owner", "notify_customer")
STATUSES = ("pending", "approved", "rejected", "recalled")
FINAL = ("approved", "rejected", "recalled")

# Who may submit a record of each kind: the Role module that guards it.
ENTITY_MODULE = {
    "visitor": "visitors", "lead": "leads", "customer": "customers", "quote": "quotes", "sale": "sales",
    "project": "projects", "vendor_order": "inventory", "purchase_order": "inventory", "invoice": "invoice-gen",
    "product": "inventory", "task": "tasks",
}


def _s(value: Any, limit: int) -> str:
    return str(value if value is not None else "").strip()[:limit]


# ── the process definition ─────────────────────────────────────────────────
def builder_meta() -> dict:
    return {
        "approver_types": [{"key": k, "label": APPROVER_LABELS[k]} for k in APPROVER_TYPES],
        "action_types": [{"key": k, "label": flowlib.STEP_LABELS[k]} for k in ACTION_TYPES],
        "limits": {"processes": MAX_PROCESSES, "steps": MAX_STEPS, "actions": MAX_ACTIONS},
        "entities": [{"key": e, "label": tenancy.ENTITY_LABELS.get(e, e), "singular": flowlib.SINGULAR.get(e, e)}
                     for e in ENTITY_MODULE if e in tenancy.ENTITY_COLLECTION],
    }


def validate_process(raw: Any, stages: list, role_ids: set) -> dict:
    """Normalise a process from the builder. Raises ValueError with a message fit to show the person building it."""
    if not isinstance(raw, dict):
        raise ValueError("A process must be an object")
    entity = str(raw.get("entity") or "")
    if entity not in ENTITY_MODULE or entity not in tenancy.ENTITY_COLLECTION:
        raise ValueError("Pick what the process approves (quotation, sales order, purchase order, ...)")
    name = _s(raw.get("name"), 120)
    if not name:
        raise ValueError("Give the process a name")
    catalog = {f["key"]: f for f in wf.field_catalog(entity)}

    conditions = flowlib.validate_conditions(raw.get("conditions"), {**catalog, "stage": {}})

    steps_raw = raw.get("steps") or []
    if not isinstance(steps_raw, list) or not steps_raw:
        raise ValueError("Add at least one approval step")
    if len(steps_raw) > MAX_STEPS:
        raise ValueError(f"At most {MAX_STEPS} approval steps")
    steps = []
    for i, s in enumerate(steps_raw, 1):
        if not isinstance(s, dict):
            raise ValueError(f"Step {i} must be an object")
        a = s.get("approver") or {}
        kind = str(a.get("type") or "")
        if kind not in APPROVER_TYPES:
            raise ValueError(f"Step {i}: pick who approves")
        approver: dict = {"type": kind}
        if kind == "user":
            approver["user"] = _s(a.get("user"), 120)
            if not approver["user"]:
                raise ValueError(f"Step {i}: pick the person who approves")
        if kind == "role":
            approver["role_id"] = _s(a.get("role_id"), 64)
            if approver["role_id"] not in role_ids:
                raise ValueError(f"Step {i}: pick a Role that exists")
        if kind == "owner_manager" and not wf.OWNER_FIELD.get(entity):
            raise ValueError(f"Step {i}: this record type has no owner")
        steps.append({"name": _s(s.get("name"), 80) or f"Step {i}", "approver": approver})

    actions = {}
    for key, label in (("on_approve", "When approved"), ("on_reject", "When rejected")):
        raw_actions = raw.get(key) or []
        if not isinstance(raw_actions, list) or len(raw_actions) > MAX_ACTIONS:
            raise ValueError(f"{label}: at most {MAX_ACTIONS} actions")
        out = []
        for j, act in enumerate(raw_actions, 1):
            if not isinstance(act, dict) or act.get("type") not in ACTION_TYPES:
                raise ValueError(f"{label}, action {j}: pick an action")
            out.append(flowlib.validate_step(act, f"{label}, action {j}", entity, catalog, stages, allowed=ACTION_TYPES))
        actions[key] = out

    return {
        "id": _s(raw.get("id"), 64) or m.new_id(),
        "name": name, "description": _s(raw.get("description"), 500), "entity": entity,
        "active": raw.get("active", True) is not False,
        "conditions": conditions, "match": "any" if raw.get("match") == "any" else "all",
        "steps": steps, "allow_recall": raw.get("allow_recall", True) is not False,
        **actions,
    }


def entry_met(process: dict, record: dict, stage_field: str = "stage") -> bool:
    """Does this record meet the process's entry conditions?"""
    return flowlib.conditions_met(process, record, stage_field)


def process_summary(p: dict) -> str:
    steps = p.get("steps") or []
    who = " → ".join(APPROVER_LABELS.get(s["approver"]["type"], "?") if s["approver"]["type"] != "user"
                     else s["approver"].get("user", "?") for s in steps)
    return f"{flowlib.SINGULAR.get(p.get('entity'), p.get('entity'))}: {who or 'no steps'}"


# ── the request ────────────────────────────────────────────────────────────
def new_request(process: dict, *, record: dict, entity: str, submitter: dict, comment: str, now: str,
                eligible: list, notes: Optional[list] = None) -> dict:
    """A freshly submitted request, at its first step. `eligible` = [{id, name}] who may decide that step."""
    return {
        "id": m.new_id(), "process_id": process["id"], "process_name": process.get("name", ""), "entity": entity,
        "record_id": record["id"], "record_title": wf.record_title(record),
        "status": "pending", "step_index": 0, "steps": [dict(s) for s in process.get("steps") or []],
        "eligible": eligible, "on_approve": list(process.get("on_approve") or []),
        "on_reject": list(process.get("on_reject") or []), "allow_recall": process.get("allow_recall", True),
        "submitted_by": submitter.get("name", ""), "submitted_by_id": submitter.get("id", ""),
        "submitted_at": now, "comment": _s(comment, 1000), "finished_at": "",
        "history": [{"at": now, "by": submitter.get("name", ""), "by_id": submitter.get("id", ""),
                     "action": "submitted", "step": 0, "comment": _s(comment, 1000)}],
        "notes": list(notes or []),
    }


def may_decide(req: dict, user: dict) -> bool:
    """Only a pending request, and only someone eligible for its current step or an administrator."""
    if req.get("status") != "pending":
        return False
    if user.get("role") == "admin":
        return True
    return any(e.get("id") == user.get("id") for e in req.get("eligible") or [])


def may_recall(req: dict, user: dict) -> bool:
    if req.get("status") != "pending" or not req.get("allow_recall", True):
        return False
    return user.get("role") == "admin" or req.get("submitted_by_id") == user.get("id")


def decide(req: dict, user: dict, decision: str, comment: str, now: str, next_eligible: Optional[list]) -> dict:
    """Apply an approve / reject at the current step; returns the updated request (a new dict).

    approve: on to the next step (`next_eligible` = who may decide it) or, at the last step, approved.
    reject: rejected at once, a comment is required. Raises ValueError with a message fit to show."""
    if req.get("status") != "pending":
        raise ValueError("This request has already been decided.")
    if decision not in ("approve", "reject"):
        raise ValueError("Approve or reject")
    comment = _s(comment, 1000)
    if decision == "reject" and not comment:
        raise ValueError("Say why you are rejecting it.")
    out = {**req, "history": list(req.get("history") or []), "steps": list(req.get("steps") or [])}
    step = req["step_index"]
    entry = {"at": now, "by": user.get("name", ""), "by_id": user.get("id", ""), "step": step,
             "step_name": (req["steps"][step] if step < len(req["steps"]) else {}).get("name", ""),
             "action": "approved" if decision == "approve" else "rejected", "comment": comment}
    if user.get("role") == "admin" and not any(e.get("id") == user.get("id") for e in req.get("eligible") or []):
        entry["as_admin"] = True
    out["history"].append(entry)
    if decision == "reject":
        out.update(status="rejected", finished_at=now, eligible=[])
    elif step + 1 < len(req["steps"]):
        out.update(step_index=step + 1, eligible=list(next_eligible or []))
    else:
        out.update(status="approved", finished_at=now, eligible=[])
    return out


def recall(req: dict, user: dict, comment: str, now: str) -> dict:
    if not may_recall(req, user):
        raise ValueError("This request can't be recalled.")
    out = {**req, "history": list(req.get("history") or [])}
    out["history"].append({"at": now, "by": user.get("name", ""), "by_id": user.get("id", ""),
                           "step": req["step_index"], "action": "recalled", "comment": _s(comment, 1000)})
    out.update(status="recalled", finished_at=now, eligible=[])
    return out


def progress(req: dict) -> str:
    """'Step 2 of 3: Finance' for a pending request, else the outcome."""
    if req.get("status") != "pending":
        return {"approved": "Approved", "rejected": "Rejected", "recalled": "Recalled"}.get(req.get("status"), "")
    steps = req.get("steps") or []
    i = int(req.get("step_index") or 0)
    name = steps[i].get("name", "") if i < len(steps) else ""
    return f"Step {i + 1} of {len(steps)}" + (f": {name}" if name else "")
