"""Flows: tenant-built automations, in the spirit of Salesforce Flow.

A flow belongs to one entity (lead, quote, project, ...) and has
  * a trigger — record created / any save / stage entered / field changed,
    or a scheduled one: N days before/after a date field, or a record sitting
    in its stage for N days;
  * conditions — field comparisons, all or any must hold;
  * steps — run in order: create a task, alert a teammate, set a field,
    assign the owner, message the customer, or wait N days before the rest.

Everything here is pure (no db, no FastAPI): validation, condition checks,
trigger matching and schedule maths. server.py owns persistence and runs
the steps, reusing workflow_rules for tasks, placeholders and messages.
"""
from __future__ import annotations

from datetime import date, timedelta
from typing import Any, Iterable, Optional

import lifecycle as lc
import models as m
import notifications
import tenancy
import workflow_rules as wf

EVENT_TRIGGERS = ("created", "updated", "stage_enter", "field_changed")
SCHEDULED_TRIGGERS = ("date_relative", "stage_stale")
TRIGGERS = EVENT_TRIGGERS + SCHEDULED_TRIGGERS
STEP_TYPES = ("create_task", "alert_user", "set_field", "set_stage", "update_related", "assign_owner",
              "notify_customer", "whatsapp_template", "decision", "submit_for_approval", "wait")
OPERATORS = ("equals", "not_equals", "contains", "gt", "gte", "lt", "lte", "is_empty", "is_not_empty")
NO_VALUE_OPS = ("is_empty", "is_not_empty")
MAX_FLOWS = 50
MAX_CONDITIONS = 10
MAX_STEPS = 10
MAX_WAIT_DAYS = 90
# A Decision (if / else) holds up to this many branches, each with up to this many steps. A branch can't hold a wait
# or another Decision, so one run is always a short, flat list.
MAX_BRANCHES = 5
MAX_BRANCH_STEPS = 5
MAX_POOL = 20
# "Send a WhatsApp template": one value per {{n}} field of the template, each may hold {placeholders}.
MAX_WA_VALUES = 10
# One save can start flows that move a record's stage, which starts more flows. Stop the chain here.
MAX_CHAIN_DEPTH = 3
# A scheduled flow catches up on days the server was down, but not forever.
CATCH_UP_DAYS = 3

TRIGGER_LABELS = {
    "created": "A record is created",
    "updated": "A record is saved",
    "stage_enter": "A record enters a stage",
    "field_changed": "A field changes",
    "date_relative": "Days before/after a date",
    "stage_stale": "Stuck in a stage for N days",
}
STEP_LABELS = {
    "create_task": "Create a task",
    "alert_user": "Alert a teammate",
    "set_field": "Set a field",
    "set_stage": "Move to a stage",
    "update_related": "Update a related record",
    "assign_owner": "Assign the owner",
    "notify_customer": "Message the customer (WhatsApp)",
    "whatsapp_template": "Send a WhatsApp template",
    "decision": "Decision (if / else)",
    "submit_for_approval": "Submit for approval",
    "wait": "Wait N days",
}
# What a Decision branch (and an approval's finishing actions) may hold: everything except a wait or another Decision.
BRANCH_STEP_TYPES = tuple(k for k in STEP_TYPES if k not in ("wait", "decision"))
ASSIGN_MODES = ("user", "round_robin")
# "Update a related record": the record this one points at (its link field) and the kind of record it is.
RELATED_TARGETS = {
    "customer": ("customer", "customer_id"), "project": ("project", "project_id"), "lead": ("lead", "lead_id"),
    "quote": ("quote", "quote_id"), "sale": ("sale", "sale_id"),
}
RELATED_LABELS = {"customer": "Customer", "project": "Project", "lead": "Lead", "quote": "Quotation",
                  "sale": "Sales Order"}
OPERATOR_LABELS = {
    "equals": "is", "not_equals": "is not", "contains": "contains",
    "gt": ">", "gte": "≥", "lt": "<", "lte": "≤",
    "is_empty": "is empty", "is_not_empty": "is not empty",
}


SINGULAR = {
    "visitor": "Visitor", "lead": "Lead", "customer": "Customer", "quote": "Quotation",
    "sale": "Sales Order", "project": "Project", "vendor_order": "Vendor Order",
    "purchase_order": "Purchase Order", "invoice": "Invoice", "product": "Product", "task": "Task",
}


def _s(value: Any, limit: int) -> str:
    return str(value if value is not None else "").strip()[:limit]


def _int(value: Any, name: str, lo: int, hi: int) -> int:
    try:
        n = int(value if value not in (None, "") else 0)
    except (TypeError, ValueError):
        raise ValueError(f"{name} must be a whole number")
    if not lo <= n <= hi:
        raise ValueError(f"{name} must be between {lo} and {hi}")
    return n


def date_fields(entity: str) -> list[str]:
    """Text fields that hold a date and can anchor a scheduled flow."""
    return [f["key"] for f in wf.field_catalog(entity)
            if f["type"] == "text" and (f["key"].endswith("date") or f["key"].endswith("_until")
                                        or f["key"] in ("next_follow_up",))]


def related_options(entity: str) -> list[str]:
    """The kinds of record this entity points at (it carries the link field and isn't that kind itself)."""
    model = wf.ENTITY_MODELS.get(entity)
    if not model:
        return []
    return [k for k, (target, link) in RELATED_TARGETS.items()
            if target != entity and link in model.model_fields and target in tenancy.ENTITY_COLLECTION]


def entity_meta(entity: str, stages: list) -> dict:
    """Everything the builder needs to offer valid choices for one entity."""
    return {
        "entity": entity, "label": tenancy.ENTITY_LABELS.get(entity, entity),
        "singular": SINGULAR.get(entity, entity),
        "fields": wf.field_catalog(entity), "date_fields": date_fields(entity),
        "stages": [{"key": s["key"], "label": s["label"]} for s in stages],
        "owner_field": wf.OWNER_FIELD.get(entity, ""),
        "related": [{"key": k, "label": RELATED_LABELS[k],
                     "fields": [f for f in wf.field_catalog(RELATED_TARGETS[k][0]) if f["settable"]]}
                    for k in related_options(entity)],
    }


def builder_meta() -> dict:
    return {
        "triggers": [{"key": k, "label": TRIGGER_LABELS[k], "scheduled": k in SCHEDULED_TRIGGERS} for k in TRIGGERS],
        "steps": [{"key": k, "label": STEP_LABELS[k]} for k in STEP_TYPES],
        "operators": [{"key": k, "label": OPERATOR_LABELS[k], "needs_value": k not in NO_VALUE_OPS}
                      for k in OPERATORS],
        "message_templates": sorted(notifications.EVENTS),
        "priorities": list(wf.TASK_PRIORITIES),
        "limits": {"flows": MAX_FLOWS, "conditions": MAX_CONDITIONS, "steps": MAX_STEPS,
                   "wait_days": MAX_WAIT_DAYS, "branches": MAX_BRANCHES, "branch_steps": MAX_BRANCH_STEPS,
                   "pool": MAX_POOL},
        "branch_steps": list(BRANCH_STEP_TYPES),
        "assign_modes": [{"key": "user", "label": "One person"}, {"key": "round_robin", "label": "Take turns (round robin)"}],
    }


# ── validation ─────────────────────────────────────────────────────────────
def validate_flow(raw: Any, stages: list, approval_ids: Optional[set] = None) -> dict:
    """Normalise a flow definition from the builder. Raises ValueError with a
    message fit to show the person building it."""
    if not isinstance(raw, dict):
        raise ValueError("A flow must be an object")
    entity = str(raw.get("entity") or "")
    if entity not in tenancy.ENTITY_COLLECTION:
        raise ValueError("Pick what the flow runs on (lead, quotation, project, ...)")
    name = _s(raw.get("name"), 120)
    if not name:
        raise ValueError("Give the flow a name")
    catalog = {f["key"]: f for f in wf.field_catalog(entity)}
    stage_keys = {s["key"] for s in stages}

    t = raw.get("trigger") or {}
    if not isinstance(t, dict):
        raise ValueError("trigger must be an object")
    ttype = str(t.get("type") or "")
    if ttype not in TRIGGERS:
        raise ValueError(f"Pick a trigger: {', '.join(TRIGGER_LABELS[k] for k in TRIGGERS)}")
    trigger: dict = {"type": ttype}
    if ttype in ("stage_enter", "stage_stale"):
        stage = tenancy.stage_key(t.get("stage") or "")
        if stage not in stage_keys:
            raise ValueError("Pick the stage this flow watches")
        trigger["stage"] = stage
    if ttype == "stage_stale":
        trigger["days"] = _int(t.get("days"), "Days in stage", 1, 365)
    if ttype == "field_changed":
        field = str(t.get("field") or "")
        if field not in catalog:
            raise ValueError("Pick the field this flow watches")
        trigger["field"] = field
    if ttype == "date_relative":
        field = str(t.get("field") or "")
        if field not in date_fields(entity):
            raise ValueError("Pick the date field this flow counts from")
        trigger["field"] = field
        trigger["offset_days"] = _int(t.get("offset_days"), "Days before/after", -365, 365)

    conditions = validate_conditions(raw.get("conditions"), catalog)
    match = "any" if raw.get("match") == "any" else "all"

    steps_raw = raw.get("steps") or []
    if not isinstance(steps_raw, list) or not steps_raw:
        raise ValueError("Add at least one step")
    if len(steps_raw) > MAX_STEPS:
        raise ValueError(f"At most {MAX_STEPS} steps")
    steps = [_validate_step(s, i, entity, catalog, stages, approval_ids) for i, s in enumerate(steps_raw, 1)]
    if steps[-1]["type"] == "wait":
        raise ValueError("A flow can't end with a wait; add the step to run after it")

    return {
        "id": _s(raw.get("id"), 64) or m.new_id(),
        "name": name, "description": _s(raw.get("description"), 500),
        "entity": entity, "active": raw.get("active", True) is not False,
        "trigger": trigger, "conditions": conditions, "match": match, "steps": steps,
    }


def validate_conditions(raw: Any, catalog: dict) -> list:
    """Field comparisons, shared by flows, decision branches and approval entry conditions."""
    raw = raw or []
    if not isinstance(raw, list):
        raise ValueError("conditions must be a list")
    if len(raw) > MAX_CONDITIONS:
        raise ValueError(f"At most {MAX_CONDITIONS} conditions")
    out = []
    for c in raw:
        if not isinstance(c, dict):
            raise ValueError("Each condition must be an object")
        field = str(c.get("field") or "")
        if field not in catalog and field != "stage":
            raise ValueError(f"Unknown field '{field}' in a condition")
        op = str(c.get("op") or "equals")
        if op not in OPERATORS:
            raise ValueError(f"Unknown comparison '{op}'")
        out.append({"field": field, "op": op, "value": "" if op in NO_VALUE_OPS else _s(c.get("value"), 200)})
    return out


def _validate_step(raw: Any, i: int, entity: str, catalog: dict, stages: Optional[list] = None,
                   approval_ids: Optional[set] = None, label: str = "", allowed: Optional[tuple] = None) -> dict:
    """One step. `stages` lets Move-to-a-stage check its target; `approval_ids` (when given) lets
    Submit-for-approval check its process exists. `allowed` narrows the kinds (branches, approval actions)."""
    label = label or f"Step {i}"
    if not isinstance(raw, dict):
        raise ValueError(f"{label} must be an object")
    kind = raw.get("type")
    if allowed is not None and kind not in allowed:
        raise ValueError(f"{label}: this step can't be used here")
    if kind in ("create_task", "set_field", "notify_customer"):
        # Same shape and checks as a workflow automation action.
        return wf._validate_action(raw, label, catalog, entity)
    if kind == "alert_user":
        user = _s(raw.get("user"), 120)
        message = _s(raw.get("message"), 300)
        if not user:
            raise ValueError(f"{label}: pick who to alert")
        if not message:
            raise ValueError(f"{label}: write the alert")
        return {"type": kind, "user": user, "message": message}
    if kind == "assign_owner":
        if not wf.OWNER_FIELD.get(entity):
            raise ValueError(f"{label}: this record type has no owner field")
        mode = str(raw.get("mode") or "user")
        if mode not in ASSIGN_MODES:
            raise ValueError(f"{label}: pick one person or take turns")
        if mode == "round_robin":
            pool = []
            for u in raw.get("users") or []:
                u = _s(u, 120)
                if u and u not in pool:
                    pool.append(u)
            if len(pool) < 2:
                raise ValueError(f"{label}: pick at least two people to take turns")
            if len(pool) > MAX_POOL:
                raise ValueError(f"{label}: at most {MAX_POOL} people take turns")
            return {"type": kind, "mode": mode, "users": pool}
        user = _s(raw.get("user"), 120)
        if not user:
            raise ValueError(f"{label}: pick who becomes the owner")
        return {"type": kind, "mode": "user", "user": user}
    if kind == "set_stage":
        stage = tenancy.stage_key(raw.get("stage") or "")
        if stages is not None and stage not in {s["key"] for s in stages}:
            raise ValueError(f"{label}: pick the stage to move the record to")
        if not stage:
            raise ValueError(f"{label}: pick the stage to move the record to")
        return {"type": kind, "stage": stage}
    if kind == "update_related":
        rel = str(raw.get("related") or "")
        if rel not in related_options(entity):
            raise ValueError(f"{label}: pick which related record to change")
        target = RELATED_TARGETS[rel][0]
        field = str(raw.get("field") or "")
        info = {f["key"]: f for f in wf.field_catalog(target)}.get(field)
        if not info or not info["settable"]:
            raise ValueError(f"{label}: that field can't be set on a {RELATED_LABELS[rel]}")
        value = raw.get("value")
        if info["type"] == "bool":
            value = str(value).strip().lower() in ("true", "yes", "1") if not isinstance(value, bool) else value
        else:
            value = _s(value, 500)
        return {"type": kind, "related": rel, "field": field, "value": value}
    if kind == "submit_for_approval":
        pid = _s(raw.get("process_id"), 64)
        if not pid:
            raise ValueError(f"{label}: pick the approval process")
        if approval_ids is not None and pid not in approval_ids:
            raise ValueError(f"{label}: that approval process doesn't exist for this record type")
        return {"type": kind, "process_id": pid}
    if kind == "decision":
        branches_raw = raw.get("branches") or []
        if not isinstance(branches_raw, list) or not branches_raw:
            raise ValueError(f"{label}: add at least one branch")
        if len(branches_raw) > MAX_BRANCHES:
            raise ValueError(f"{label}: at most {MAX_BRANCHES} branches")
        branches = []
        for j, b in enumerate(branches_raw, 1):
            if not isinstance(b, dict):
                raise ValueError(f"{label}, branch {j} must be an object")
            conds = validate_conditions(b.get("conditions"), catalog)
            if not conds:
                raise ValueError(f"{label}, branch {j}: add a condition (the else path catches everything else)")
            branches.append({
                "name": _s(b.get("name"), 80) or f"Branch {j}", "conditions": conds,
                "match": "any" if b.get("match") == "any" else "all",
                "steps": _branch_steps(b.get("steps"), f"{label}, branch {j}", entity, catalog, stages, approval_ids),
            })
        return {"type": kind, "name": _s(raw.get("name"), 80), "branches": branches,
                "else_steps": _branch_steps(raw.get("else_steps"), f"{label}, otherwise", entity, catalog, stages,
                                            approval_ids)}
    if kind == "whatsapp_template":
        # A Meta-approved template, so it can go out days later, outside WhatsApp's 24 hours (a free-form message
        # can't). The CRM checks the template is still approved, and the customer's STOP, when the step runs.
        tid = _s(raw.get("template_id"), 64)
        if not tid:
            raise ValueError(f"{label}: pick the WhatsApp template")
        vals = raw.get("values") or []
        if not isinstance(vals, list) or len(vals) > MAX_WA_VALUES:
            raise ValueError(f"{label}: at most {MAX_WA_VALUES} template fields")
        return {"type": kind, "template_id": tid, "values": [_s(v, 300) for v in vals],
                "skip_if_chatting": raw.get("skip_if_chatting", True) is not False}
    if kind == "wait":
        return {"type": kind, "days": _int(raw.get("days"), f"{label}: wait days", 1, MAX_WAIT_DAYS)}
    raise ValueError(f"{label}: step type must be one of {', '.join(STEP_LABELS.values())}")


def _branch_steps(raw: Any, label: str, entity: str, catalog: dict, stages: Optional[list],
                  approval_ids: Optional[set]) -> list:
    raw = raw or []
    if not isinstance(raw, list) or len(raw) > MAX_BRANCH_STEPS:
        raise ValueError(f"{label}: at most {MAX_BRANCH_STEPS} steps")
    return [_validate_step(s, k, entity, catalog, stages, approval_ids, label=f"{label}, step {k}",
                           allowed=BRANCH_STEP_TYPES) for k, s in enumerate(raw, 1)]


def validate_step(raw: Any, label: str, entity: str, catalog: dict, stages: Optional[list],
                  allowed: Optional[tuple] = None, approval_ids: Optional[set] = None) -> dict:
    """A single step checked outside a flow (an approval process's finishing actions)."""
    return _validate_step(raw, 0, entity, catalog, stages, approval_ids, label=label, allowed=allowed)


def pick_branch(step: dict, record: dict, stage_field: str = "stage") -> Optional[dict]:
    """The first branch of a Decision whose conditions hold for this record, else None (-> the else path)."""
    for b in step.get("branches") or []:
        if conditions_met(b, record, stage_field):
            return b
    return None


def round_robin_pick(pool: list, counter: int) -> str:
    """`counter` is the 1-based count of assignments so far including this one."""
    return pool[(max(int(counter), 1) - 1) % len(pool)] if pool else ""


# ── conditions ─────────────────────────────────────────────────────────────
def _num(value: Any) -> Optional[float]:
    try:
        n = float(str(value).replace(",", "").strip())
    except (TypeError, ValueError):
        return None
    return None if n != n else n


def _compare(actual: Any, op: str, expected: str) -> bool:
    if op == "is_empty":
        return wf.is_blank(actual)
    if op == "is_not_empty":
        return not wf.is_blank(actual)
    if isinstance(actual, bool):
        want = str(expected).strip().lower() in ("true", "yes", "1")
        return (actual == want) if op == "equals" else (actual != want) if op == "not_equals" else False
    a_txt, e_txt = str(actual if actual is not None else "").strip().lower(), str(expected).strip().lower()
    if op == "contains":
        return e_txt in a_txt
    if op in ("equals", "not_equals"):
        a_n, e_n = _num(actual), _num(expected)
        same = (a_n == e_n) if a_n is not None and e_n is not None else a_txt == e_txt
        return same if op == "equals" else not same
    # Ordering: numbers first, then ISO dates, then plain text.
    a_n, e_n = _num(actual), _num(expected)
    if a_n is None or e_n is None:
        a_d, e_d = lc.parse_date(actual), lc.parse_date(expected)
        if a_d and e_d:
            a_n, e_n = a_d.toordinal(), e_d.toordinal()
        else:
            if not a_txt:
                return False
            a_n, e_n = a_txt, e_txt  # type: ignore[assignment]
    return {"gt": a_n > e_n, "gte": a_n >= e_n, "lt": a_n < e_n, "lte": a_n <= e_n}[op]


def conditions_met(flow: dict, record: dict, stage_field: str = "stage") -> bool:
    conds = flow.get("conditions") or []
    if not conds:
        return True
    results = []
    for c in conds:
        field = stage_field if c["field"] == "stage" else c["field"]
        results.append(_compare(record.get(field), c["op"], c.get("value", "")))
    return any(results) if flow.get("match") == "any" else all(results)


# ── event triggers ─────────────────────────────────────────────────────────
def event_matches(flow: dict, *, created: bool, before: dict, record: dict,
                  entered_key: Optional[str]) -> bool:
    """Does this save fire the flow? `entered_key` is the stage key the record
    just moved into (None when the stage didn't change)."""
    if not flow.get("active", True):
        return False
    t = flow.get("trigger") or {}
    kind = t.get("type")
    if kind == "created":
        return created
    if kind == "updated":
        return not created
    if kind == "stage_enter":
        return bool(entered_key) and entered_key == t.get("stage")
    if kind == "field_changed":
        if created:
            return False
        f = t.get("field")
        before = before or {}
        if before.get("__partial__") and f not in before:
            return False              # old value unknown (e.g. a Convert button): don't guess
        return f in record and _norm(record.get(f)) != _norm(before.get(f))
    return False


def _norm(value: Any) -> str:
    n = _num(value)
    return repr(n) if n is not None else str(value if value is not None else "").strip()


# ── scheduled triggers ─────────────────────────────────────────────────────
def scheduled_fire_key(flow: dict, record: dict, today: date, stage_field: str = "stage") -> Optional[str]:
    """When a scheduled flow is due for this record, a key naming that one
    occasion (so it fires once, however often the scheduler looks); else None."""
    if not flow.get("active", True):
        return None
    t = flow.get("trigger") or {}
    kind = t.get("type")
    if kind == "date_relative":
        anchor = lc.parse_date(record.get(t.get("field")))
        if not anchor:
            return None
        target = anchor + timedelta(days=int(t.get("offset_days") or 0))
        if target <= today <= target + timedelta(days=CATCH_UP_DAYS):
            return f"{t.get('field')}:{target.isoformat()}"
        return None
    if kind == "stage_stale":
        if tenancy.stage_key(record.get(stage_field) or "") != t.get("stage"):
            return None
        entered = lc.parse_date(record.get("stage_entered_at"))
        if not entered:
            return None
        if (today - entered).days >= int(t.get("days") or 0):
            return f"stale:{t.get('stage')}:{record.get('stage_entered_at')}"
        return None
    return None


def split_at_wait(steps: list, start: int = 0) -> tuple[list, Optional[int], int]:
    """Steps to run now from `start`, then (index after the wait, days) if a
    wait cuts the run short, else (None, 0)."""
    now = []
    for i in range(start, len(steps)):
        if steps[i]["type"] == "wait":
            return now, i + 1, int(steps[i].get("days") or 0)
        now.append(steps[i])
    return now, None, 0


def flow_summary(flow: dict) -> str:
    """One line for lists, e.g. 'When a Quotation enters won: 2 steps' or
    '2 days before a Quotation's valid until: 1 step'."""
    t = flow.get("trigger") or {}
    kind = t.get("type")
    noun = SINGULAR.get(flow.get("entity"), str(flow.get("entity") or "record"))
    article = "an" if noun[:1].lower() in "aeiou" else "a"
    field = str(t.get("field") or "").replace("_", " ")
    n = len(flow.get("steps") or [])
    steps = f"{n} step{'s' if n != 1 else ''}"
    if kind == "date_relative":
        off = int(t.get("offset_days") or 0)
        when = f"On {article} {noun}'s {field}" if not off else \
            f"{abs(off)} day{'s' if abs(off) != 1 else ''} {'before' if off < 0 else 'after'} {article} {noun}'s {field}"
        return f"{when}: {steps}"
    if kind == "stage_stale":
        return f"When {article} {noun} sits in {t.get('stage', '')} for {t.get('days', 0)} days: {steps}"
    what = {"created": "is created", "updated": "is saved", "stage_enter": f"enters {t.get('stage', '')}",
            "field_changed": f"changes {field}"}.get(kind, "")
    return f"When {article} {noun} {what}: {steps}"
