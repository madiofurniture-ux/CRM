"""Operational delivery logic — pure functions, no DB, no FastAPI.

Same pattern as lifecycle.py: server.py owns the routes and persistence,
this module owns the business rules so they can be unit-tested directly.

Covers four go-live gaps:
  * division-specific project workflows (Furniture / D&W / MAP each run a
    different execution sequence — one shared project record, per-division
    stage checklist stored in the existing `milestones` field);
  * project costing (estimated vs actual per category -> gross profit/margin)
    and project payment status;
  * service & warranty tickets;
  * Furniture / MAP site surveys (D&W keeps its dedicated dw_surveys module).
"""
from __future__ import annotations

import re
from datetime import date
from typing import Any, Iterable, Optional

import lifecycle as lc

# ------------------------------------------------------------------ divisions
DIVISIONS = ["Furniture", "D&W", "MAP"]

_DIVISION_ALIASES = {
    "furniture": "Furniture", "mf": "Furniture", "madio furniture": "Furniture",
    "d&w": "D&W", "dw": "D&W", "mdw": "D&W", "doors & windows": "D&W",
    "doors and windows": "D&W", "doors&windows": "D&W", "madio doors & windows": "D&W",
    "map": "MAP", "madio architectural cluster": "MAP", "map premium acrylic paints": "MAP",
    "paints": "MAP",
}


def normalize_division(value: Any, default: str = "Furniture") -> str:
    """Map the spellings seen in real data onto the three canonical divisions.
    Unknown values fall back to `default` rather than raising, because legacy
    rows carry free text; use validate_division() where input must be strict."""
    return _DIVISION_ALIASES.get(str(value or "").strip().lower(), default)


def validate_division(value: Any) -> str:
    key = str(value or "").strip().lower()
    if key not in _DIVISION_ALIASES:
        raise ValueError(f"Division must be one of {', '.join(DIVISIONS)}")
    return _DIVISION_ALIASES[key]


# ------------------------------------------------- division project workflows
# The execution sequence each division actually runs. Names double as the
# milestone names stored on the project. "Production" and "Installation" keep
# their existing spelling on purpose: the customer journey (lifecycle.journey)
# keys its production/installation timestamps off those two names.
DIVISION_WORKFLOWS: dict[str, list[str]] = {
    "Furniture": [
        "Requirement", "Design", "Quotation", "Customer Approval", "Order",
        "Production", "Quality Check", "Dispatch", "Delivery", "Installation",
        "Completion", "Warranty",
    ],
    "D&W": [
        "Requirement", "Site Survey", "Measurements", "Design/Drawing",
        "Customer Approval", "Quotation", "Order", "Production", "Quality Check",
        "Dispatch", "Installation", "Completion", "Warranty",
    ],
    "MAP": [
        "Inspection", "Sample", "Sample Approval", "Quotation", "Order",
        "Material Planning", "Application", "QC", "Completion", "Warranty",
    ],
}

# Stages that mean "the physical work is on site" for journey/lineage purposes.
INSTALLATION_EQUIVALENTS = {"Installation", "Application"}
# The stage that closes execution — ticking it marks the project delivered.
COMPLETION_STAGE = "Completion"


def division_workflow(division: Any) -> list[str]:
    return list(DIVISION_WORKFLOWS[normalize_division(division)])


def division_milestones(division: Any) -> list[dict]:
    return [{"name": n, "status": "Pending", "completed_at": "", "completed_by": "", "note": ""}
            for n in division_workflow(division)]


def merge_milestones(existing: Optional[Iterable[dict]], division: Any) -> list[dict]:
    """The division checklist with any progress already recorded carried over.

    Projects created before division workflows exist carry the old 3-item
    list (Production / Delivery / Installation, or "Assembly"). Their status
    is preserved by name; stages the division doesn't use are kept at the
    end so no recorded work is ever dropped."""
    by_name: dict[str, dict] = {}
    for m in existing or []:
        if not isinstance(m, dict):
            continue
        name = lc.canonical_milestone_name(m.get("name"))
        if name:
            by_name[name] = m
    out = []
    for name in division_workflow(division):
        prev = by_name.pop(name, None) or {}
        out.append({
            "name": name,
            "status": "Done" if prev.get("status") == "Done" else "Pending",
            "completed_at": str(prev.get("completed_at") or ""),
            "completed_by": str(prev.get("completed_by") or ""),
            "note": str(prev.get("note") or ""),
        })
    for name, prev in by_name.items():
        out.append({
            "name": name,
            "status": "Done" if prev.get("status") == "Done" else "Pending",
            "completed_at": str(prev.get("completed_at") or ""),
            "completed_by": str(prev.get("completed_by") or ""),
            "note": str(prev.get("note") or ""),
            "legacy": True,
        })
    return out


def workflow_progress(milestones: Iterable[dict]) -> dict:
    """% done and the current (first not-done) stage of a checklist."""
    items = [m for m in milestones or [] if not m.get("legacy")]
    total = len(items)
    done = sum(1 for m in items if m.get("status") == "Done")
    current = next((m["name"] for m in items if m.get("status") != "Done"), "")
    return {
        "total": total, "done": done,
        "percent": int(round(done * 100 / total)) if total else 0,
        "current": current,
        # Warranty runs after completion, so "completed" keys off the
        # Completion stage alone, not every box being ticked.
        "completed": any(m["name"] == COMPLETION_STAGE and m.get("status") == "Done" for m in items),
    }


def set_milestone(milestones: list[dict], name: str, done: bool, by: str, at: str,
                  note: str = "") -> list[dict]:
    """Return a new checklist with `name` ticked/unticked. Raises KeyError if
    the stage isn't on this project's checklist."""
    if not any(m.get("name") == name for m in milestones):
        raise KeyError(name)
    out = []
    for m in milestones:
        m = dict(m)
        if m.get("name") == name:
            m["status"] = "Done" if done else "Pending"
            m["completed_at"] = at if done else ""
            m["completed_by"] = by if done else ""
            if note:
                m["note"] = note[:500]
        out.append(m)
    return out


# ------------------------------------------------------------------- costing
COST_CATEGORIES = ["Material", "Labour", "Transport", "Installation", "Miscellaneous"]


def clean_cost_map(raw: Any) -> dict:
    """{category: amount} restricted to known categories, non-negative."""
    out = {c: 0.0 for c in COST_CATEGORIES}
    if not isinstance(raw, dict):
        return out
    for cat in COST_CATEGORIES:
        val = raw.get(cat, raw.get(cat.lower(), 0))
        amt = lc.money(val)
        if amt < 0:
            raise ValueError(f"{cat} cost cannot be negative")
        out[cat] = round(amt, 2)
    return out


def costing_summary(order_value: Any, estimated: Any, actual: Any, stock_material: Any = 0) -> dict:
    """Revenue − cost = gross profit; gross profit / revenue = margin %.

    Actual cost drives the headline figures once any has been booked;
    before that, the estimate stands in so a new project still shows its
    planned margin. `stock_material` is the cost of stock material used on
    the project (material_stock.used_cost, docs/MATERIAL_STOCK.md): an actual
    cost of its own, beside the typed categories, never typed."""
    revenue = round(lc.money(order_value), 2)
    est = clean_cost_map(estimated)
    act = clean_cost_map(actual)
    stock_material = round(lc.money(stock_material), 2)
    est_total = round(sum(est.values()), 2)
    act_total = round(sum(act.values()) + stock_material, 2)

    def margin(cost: float) -> dict:
        gp = round(revenue - cost, 2)
        return {"cost": cost, "gross_profit": gp,
                "margin_pct": round(gp * 100 / revenue, 1) if revenue > 0 else 0.0}

    basis = "actual" if act_total > 0 else "estimated"
    headline = margin(act_total if basis == "actual" else est_total)
    return {
        "revenue": revenue,
        "estimated": est, "actual": act,
        "estimated_total": est_total, "actual_total": act_total,
        "stock_material": stock_material,
        "estimated_margin": margin(est_total),
        "actual_margin": margin(act_total),
        "basis": basis,
        "gross_profit": headline["gross_profit"],
        "margin_pct": headline["margin_pct"],
        "variance": round(act_total - est_total, 2),
        "categories": COST_CATEGORIES,
    }


PAYMENT_STATUSES = ["UNPAID", "PARTIAL", "PAID", "OVERDUE"]


def payment_status(order_value: Any, received: Any, next_due: Any = "",
                   today: Optional[date] = None) -> dict:
    value = round(lc.money(order_value), 2)
    got = round(lc.money(received), 2)
    pending = round(max(value - got, 0.0), 2)
    today = today or date.today()
    due = lc.parse_date(next_due) if next_due else None
    if value <= 0:
        status = "PAID" if got > 0 else "UNPAID"
    elif pending <= 0.5:  # paise rounding
        status = "PAID"
    elif due and due < today:
        status = "OVERDUE"
    elif got > 0:
        status = "PARTIAL"
    else:
        status = "UNPAID"
    return {"order_value": value, "amount_received": got, "amount_pending": pending,
            "payment_status": status, "next_payment_due": str(next_due or "")}


# ------------------------------------------------------------ service tickets
SERVICE_STATUSES = ["OPEN", "ASSIGNED", "VISIT SCHEDULED", "IN PROGRESS", "WAITING",
                    "RESOLVED", "CLOSED"]
SERVICE_PRIORITIES = ["Low", "Medium", "High", "Urgent"]
SERVICE_TYPES = ["Warranty", "Paid Service", "Complaint", "Installation Snag", "Other"]
OPEN_SERVICE_STATUSES = set(SERVICE_STATUSES) - {"RESOLVED", "CLOSED"}


def next_ticket_no(tickets: Iterable[dict]) -> str:
    """SRV-YYMM-NNN — same monthly-series convention as quote/project numbers."""
    prefix = f"SRV-{lc.yymm()}-"
    return f"{prefix}{lc._max_suffix(tickets, 'ticket_no', prefix) + 1:03d}"


def normalize_service_status(value: Any) -> str:
    s = re.sub(r"[\s_-]+", " ", str(value or "").strip().upper())
    if s not in SERVICE_STATUSES:
        raise ValueError(f"Status must be one of {', '.join(SERVICE_STATUSES)}")
    return s


def normalize_priority(value: Any, allowed: list[str] = SERVICE_PRIORITIES,
                       default: str = "Medium") -> str:
    s = str(value or "").strip()
    if not s:
        return default
    for p in allowed:
        if p.lower() == s.lower():
            return p
    raise ValueError(f"Priority must be one of {', '.join(allowed)}")


def check_service_transition(ticket: dict) -> None:
    """Integrity rules a ticket must satisfy in its (new) status."""
    status = ticket.get("status")
    if status == "ASSIGNED" and not str(ticket.get("assigned_to") or "").strip():
        raise ValueError("Assign a person before setting status ASSIGNED")
    if status == "VISIT SCHEDULED" and not str(ticket.get("visit_date") or "").strip():
        raise ValueError("Set a visit date before setting status VISIT SCHEDULED")
    if status in ("RESOLVED", "CLOSED") and not str(ticket.get("resolution") or "").strip():
        raise ValueError("Record the resolution before resolving or closing the ticket")
    vd = ticket.get("visit_date")
    if vd and not lc.parse_date(vd):
        raise ValueError("visit_date must be a valid date (YYYY-MM-DD)")


# ── Stored warranties (docs/DATA_MODEL_FIXES.md fix 9) ──
# Ticking Completion writes one `warranties` record per project: start, end and terms from the division's preset
# (settings key "warranty_terms", Master Data; these defaults until a company sets its own). Un-ticking a milestone
# never changes it afterwards; an administrator voids or edits it on purpose.
WARRANTY_DEFAULTS = {
    "Furniture": {"months": 12, "terms": "12 months on manufacturing defects from handover."},
    "D&W": {"months": 12, "terms": "12 months on fabrication and installation from handover. "
                                   "Hardware and glass as per the manufacturer's own warranty."},
    "MAP": {"months": 12, "terms": "12 months on application from completion. Substrate cracks, seepage and "
                                   "damage by others are not covered."},
}
WARRANTY_STATUSES = ("Active", "Expired", "Void")


def add_months(d: date, months: int) -> date:
    y, mth = d.year + (d.month - 1 + months) // 12, (d.month - 1 + months) % 12 + 1
    try:
        return d.replace(year=y, month=mth)
    except ValueError:  # 31st -> shorter month
        return date(y, mth, 28)


def warranty_terms(division: Any, saved: Optional[dict] = None) -> dict:
    """{months, terms} for a division: the company's saved preset over the defaults."""
    div = normalize_division(division)
    base = dict(WARRANTY_DEFAULTS.get(div) or WARRANTY_DEFAULTS["Furniture"])
    mine = (saved or {}).get(div) or {}
    try:
        months = int(mine.get("months") or base["months"])
    except (TypeError, ValueError):
        months = base["months"]
    return {"months": max(0, min(months, 240)), "terms": str(mine.get("terms") or base["terms"]).strip()[:2000]}


def clean_warranty_terms(payload: Any) -> dict:
    """The saved preset, checked: only known divisions, months 0-240, terms text."""
    if not isinstance(payload, dict):
        raise ValueError("Send the terms per division")
    out = {}
    for div, row in payload.items():
        key = normalize_division(div, default="")
        if not key or not isinstance(row, dict):
            raise ValueError(f"'{div}' is not a division")
        try:
            months = int(row.get("months"))
        except (TypeError, ValueError):
            raise ValueError(f"{key}: months must be a whole number")
        if months < 0 or months > 240:
            raise ValueError(f"{key}: months must be between 0 and 240")
        out[key] = {"months": months, "terms": str(row.get("terms") or "").strip()[:2000]}
    return out


def completion_day(project: dict) -> Optional[date]:
    done_at = str(project.get("completion_date") or "")
    if not done_at:
        for m in project.get("milestones") or []:
            if m.get("name") == COMPLETION_STAGE and m.get("status") == "Done":
                done_at = str(m.get("completed_at") or "")
    return lc.parse_date(done_at[:10]) if done_at else None


def warranty_for(project: dict, start: date, saved_terms: Optional[dict] = None) -> dict:
    """The warranty record for a completed project (no id / tenant yet)."""
    t = warranty_terms(project.get("division"), saved_terms)
    return {"project_id": project.get("id", ""), "project_no": project.get("project_no", ""),
            "customer_id": project.get("customer_id", ""), "customer": project.get("customer", ""),
            "sale_id": project.get("sale_id", ""), "division": normalize_division(project.get("division")),
            "start_date": start.isoformat(), "end_date": add_months(start, t["months"]).isoformat(),
            "months": t["months"], "terms": t["terms"], "status": "Active"}


def warranty_status(w: Optional[dict], today: Optional[date] = None) -> str:
    if not w:
        return ""
    if w.get("status") == "Void":
        return "Void"
    end = lc.parse_date(str(w.get("end_date") or "")[:10])
    return "Active" if end and (today or date.today()) <= end else "Expired"


def warranty_covers(w: Optional[dict], today: Optional[date] = None) -> bool:
    return warranty_status(w, today) == "Active"


def warranty_active(project: dict, today: Optional[date] = None, months: int = 12) -> bool:
    """A project is under warranty for `months` after its Completion stage was
    ticked (or its completion_date, when set)."""
    today = today or date.today()
    done_at = str(project.get("completion_date") or "")
    if not done_at:
        for m in project.get("milestones") or []:
            if m.get("name") == COMPLETION_STAGE and m.get("status") == "Done":
                done_at = str(m.get("completed_at") or "")
    d = lc.parse_date(done_at[:10]) if done_at else None
    if not d:
        return False
    y, mth = d.year + (d.month - 1 + months) // 12, (d.month - 1 + months) % 12 + 1
    try:
        end = d.replace(year=y, month=mth)
    except ValueError:  # 31st -> shorter month
        end = date(y, mth, 28)
    return today <= end


# --------------------------------------------------------------- site surveys
SURVEY_DIVISIONS = {"Furniture", "MAP"}  # D&W uses dw_surveys (openings + BOQ)
SURVEY_STATUSES = ["Draft", "Submitted", "Approved"]

_FURNITURE_ROW_TEXT = ("room", "requirement", "existing_conditions", "notes")
_FURNITURE_ROW_NUM = ("length", "width", "height")
_MAP_ROW_TEXT = ("area_name", "surface_condition", "moisture", "existing_finish",
                 "proposed_finish", "sample", "shade", "applicator", "notes")
_MAP_ROW_NUM = ("length", "height", "area", "coverage")


def _num(row: dict, key: str, label: str) -> float:
    v = row.get(key)
    if v in (None, ""):
        return 0.0
    n = lc.money(v)
    if n < 0:
        raise ValueError(f"{label}: {key} cannot be negative")
    return round(n, 2)


def clean_survey_rows(division: str, rows: Any) -> tuple[list[dict], dict]:
    """Validate/shape survey rows; returns (rows, totals)."""
    if rows is None:
        rows = []
    if not isinstance(rows, list):
        raise ValueError("rows must be a list")
    if len(rows) > 200:
        raise ValueError("A survey can hold at most 200 rows")
    out = []
    if division == "Furniture":
        for i, r in enumerate(rows, 1):
            if not isinstance(r, dict):
                continue
            row = {k: str(r.get(k) or "").strip()[:500] for k in _FURNITURE_ROW_TEXT}
            if not row["room"] and not row["requirement"]:
                continue
            for k in _FURNITURE_ROW_NUM:
                row[k] = _num(r, k, f"Row {i}")
            out.append(row)
        return out, {"rooms": len(out)}
    # MAP
    total_area = 0.0
    for i, r in enumerate(rows, 1):
        if not isinstance(r, dict):
            continue
        row = {k: str(r.get(k) or "").strip()[:500] for k in _MAP_ROW_TEXT}
        if not row["area_name"]:
            continue
        for k in _MAP_ROW_NUM:
            row[k] = _num(r, k, f"Row {i}")
        if not row["area"] and row["length"] and row["height"]:
            row["area"] = round(row["length"] * row["height"], 2)
        total_area += row["area"]
        out.append(row)
    return out, {"walls": len(out), "total_area": round(total_area, 2)}


# ------------------------------------------------------------ leads hygiene
LEAD_PRIORITIES = ["Low", "Medium", "High", "Hot"]
LEAD_SOURCES = ["Website", "WhatsApp", "Instagram", "Facebook", "Google", "Referral",
                "Architect", "Walk-in", "Phone", "Existing Customer", "Other"]
CLOSED_LEAD_STAGES = {"Won", "Lost"}
_EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[A-Za-z]{2,}$")


def validate_email(value: Any) -> str:
    s = str(value or "").strip()
    if not s:
        return ""
    if len(s) > 254 or not _EMAIL_RE.match(s):
        raise ValueError("Enter a valid email address (e.g. name@example.com)")
    return s.lower()


def followup_buckets(leads: Iterable[dict], today: Optional[date] = None,
                     upcoming_days: int = 7, inactive_days: int = 14) -> dict:
    """Classify open leads so nothing silently drops off the radar.

    overdue/today/upcoming come from follow_up_date; no_follow_up is an open
    lead with no date at all; inactive is an open lead untouched for
    `inactive_days` (by updated_at, falling back to created_at/date)."""
    today = today or date.today()
    out = {"overdue": [], "today": [], "upcoming": [], "later": [], "no_follow_up": [], "inactive": []}
    for l in leads:
        if str(l.get("stage") or "") in CLOSED_LEAD_STAGES:
            continue
        fu = lc.parse_date(l.get("follow_up_date")) if l.get("follow_up_date") else None
        if fu is None:
            out["no_follow_up"].append(l)
        elif fu < today:
            out["overdue"].append(l)
        elif fu == today:
            out["today"].append(l)
        elif (fu - today).days <= upcoming_days:
            out["upcoming"].append(l)
        else:
            out["later"].append(l)          # dated beyond the window: still on the screen, never silently dropped
        last = (str(l.get("updated_at") or "") or str(l.get("created_at") or "")
                or str(l.get("date") or ""))[:10]
        ld = lc.parse_date(last) if last else None
        if ld and (today - ld).days >= inactive_days:
            out["inactive"].append(l)
    for k in ("overdue", "today", "upcoming", "later"):
        out[k].sort(key=lambda l: str(l.get("follow_up_date") or ""))
    return out


# ── going cold: open deals that have had too little follow-up ──────────────
# Three steps of inactivity (days without meaningful activity). A company may change them (settings key going_cold).
COLD_THRESHOLDS = {"needs_attention": 3, "going_cold": 7, "at_risk": 14}
COLD_BUCKETS = ("needs_attention", "going_cold", "at_risk")
COLD_LABELS = {"needs_attention": "Needs attention", "going_cold": "Going cold", "at_risk": "At risk"}
# Timeline entries that are not a person following up: the system's own reminders.
NOT_ACTIVITY_KINDS = {"reminder", "quote-viewed", "whatsapp-broadcast", "copy"}   # a customer opening the link, or a mass
# broadcast, is not follow-up by us
ACTIVITY_LABELS = {"call": "Call", "whatsapp": "WhatsApp", "customer-reply": "Customer replied",
                   "visit": "Visit", "imported-note": "Imported note"}


def validate_cold_thresholds(payload: Any) -> dict:
    """{needs_attention, going_cold, at_risk}: whole days 1–365, each step longer than the one before."""
    out = {}
    for k in COLD_BUCKETS:
        try:
            v = int((payload or {}).get(k))
        except (TypeError, ValueError):
            raise ValueError(f"{COLD_LABELS[k]}: enter a number of days")
        if not 1 <= v <= 365:
            raise ValueError(f"{COLD_LABELS[k]}: between 1 and 365 days")
        out[k] = v
    if not out["needs_attention"] < out["going_cold"] < out["at_risk"]:
        raise ValueError("Each step must be longer than the one before (needs attention < going cold < at risk)")
    return out


def cold_thresholds(saved: Any) -> dict:
    """The company's saved thresholds, or the defaults when nothing (valid) is saved."""
    try:
        return validate_cold_thresholds(saved) if saved else dict(COLD_THRESHOLDS)
    except ValueError:
        return dict(COLD_THRESHOLDS)


def cold_bucket(idle: int, thresholds: dict) -> str:
    for k in reversed(COLD_BUCKETS):
        if idle >= thresholds[k]:
            return k
    return ""


def _day(v: Any) -> Optional[date]:
    return lc.parse_date(str(v)[:10]) if v else None


def _later(best: tuple, d: Optional[date], what: str) -> tuple:
    return (d, what) if d and (best[0] is None or d > best[0]) else best


def _phone10(v: Any) -> str:
    digits = re.sub(r"\D", "", str(v or ""))
    return digits[-10:] if len(digits) >= 10 else ""


def record_activity(doc: dict) -> tuple:
    """(date, what) of the latest meaningful thing done on a lead or quotation:
    - raising it: its business `date` (a go-live import or a walk-in typed in later isn't "new"), else created_at;
    - a timeline entry: a call, WhatsApp, customer reply, visit or note (the system's own reminders don't count);
    - a stage change (not the entry the workflow writes when the record is created);
    - a quotation revision (`revised_at`).
    `updated_at` is left out on purpose: any edit, and background jobs (totals, links, data checks), touch it, and
    opening a record changes nothing. Calls in the Call Log and completed follow-up tasks are added by going_cold."""
    best = (_day(doc.get("date")) or _day(doc.get("created_at")), "Created")
    for e in doc.get("log") or []:
        if isinstance(e, dict) and e.get("kind") not in NOT_ACTIVITY_KINDS:
            best = _later(best, _day(e.get("at")), ACTIVITY_LABELS.get(e.get("kind"), "Timeline note"))
    for h in doc.get("stage_history") or []:
        if isinstance(h, dict) and h.get("from"):          # the entry made at creation is "raising it", dated above
            best = _later(best, _day(h.get("at")), f"Moved to {h.get('to') or 'a new stage'}")
    return _later(best, _day(doc.get("revised_at")), "Quotation revised")


def call_index(calls: Iterable[dict]) -> dict:
    """Latest call date by lead id, customer id and phone (last 10 digits)."""
    idx: dict = {}
    for c in calls:
        d = _day(c.get("date")) or _day(c.get("created_at"))
        if not d:
            continue
        for key in (("lead", c.get("lead_id")), ("customer", c.get("customer_id")), ("phone", _phone10(c.get("phone")))):
            if key[1] and (key not in idx or d > idx[key]):
                idx[key] = d
    return idx


def task_index(tasks: Iterable[dict]) -> dict:
    """Latest completion date of a task linked to a lead / quotation, by (ref_type, ref): ticking it done is a recorded
    follow-up. `completed_at` is cleared when someone unticks a task, but kept when booking a new date reopens the
    lead's one Follow-up task — the follow-up done earlier still happened."""
    idx: dict = {}
    for t in tasks:
        d = _day(t.get("completed_at"))
        key = (t.get("ref_type"), t.get("ref"))
        if d and key[1] and (key not in idx or d > idx[key]):
            idx[key] = d
    return idx


def _calls_for(idx: dict, doc: dict, lead_id: str = "") -> Optional[date]:
    days = [idx.get(k) for k in (("lead", lead_id), ("customer", doc.get("customer_id")),
                                 ("phone", _phone10(doc.get("phone")))) if k[1]]
    days = [d for d in days if d]
    return max(days) if days else None


def next_action(row: dict) -> str:
    """A plain suggestion for the salesperson. Never acted on automatically."""
    stage = str(row.get("stage") or "").lower()
    if row.get("scheduled"):
        return "Follow-up booked: be ready for it on the day"
    if row.get("expired"):
        return "The offer's validity has passed: revise and resend it, or mark it Lost with the reason"
    if row.get("follow_up_overdue"):
        return "The booked follow-up was missed: call today and book the next one"
    if row["kind"] == "quote":
        if row["bucket"] == "at_risk":
            return "Call for a decision: revise the offer, or mark it Lost with the reason"
        if "negot" in stage:
            return "Call to close: settle the open points and ask for the order"
        return "Call to check the quotation reached them and answer their questions"
    if row["bucket"] == "at_risk":
        return "Call to check they are still interested; if not, mark the lead Lost with the reason"
    if "qualif" in stage:
        return "Prepare and send the quotation"
    if stage in ("", "new", "contacted"):
        return "Call to understand the requirement and book a showroom or site visit"
    return "Call and agree the next step"


def going_cold(leads: Iterable[dict], quotes: Iterable[dict], calls: Iterable[dict] = (), *,
               today: Optional[date] = None, thresholds: Optional[dict] = None, won_quote_ids: Iterable[str] = (),
               tasks: Iterable[dict] = (), include_scheduled: bool = False, include_expired: bool = False,
               quote_stages: Optional[list] = None,
               keep=None) -> dict:
    """Open leads and quotations without meaningful activity for at least the first threshold, oldest first.

    - Open: a lead not Won / Lost / Converted; a quotation not Won / Lost / Cancelled, not turned into a sales order
      and not past its validity date (`include_expired` shows those too, flagged: D&W offers hold for 3 days and
      Furniture for 7, so a lapsed offer can still be a live deal).
    - A lead and its open quotations (by lead_id, else the same customer) are one deal: activity on any of them, a
      call to the customer or a completed follow-up task keeps all of them warm, and a cold deal is listed once — by
      its open quotations when it has them, else by the lead.
    - A deal with a follow-up booked from today on is planned, not forgotten: left out unless `include_scheduled`.
    - A record with no usable date at all is left out (nothing safe to count from).
    `keep(row)` filters rows before the totals (division / owner), so a deal is always judged as a whole."""
    today = today or date.today()
    th = thresholds or dict(COLD_THRESHOLDS)
    won = set(won_quote_ids)
    calls_idx, done_idx = call_index(calls), task_index(tasks)
    open_leads = [l for l in leads if str(l.get("stage") or "") not in CLOSED_LEAD_STAGES | lc.LEAD_CLOSED]
    # Open as lc.quote_status reads it (with the company's quote workflow when given): Won / Lost / Cancelled stages close.
    open_quotes = [q for q in quotes if lc.quote_is_open(q, quote_stages) and q.get("id") not in won
                   and (include_expired or not lc.quote_expired(q, today, quote_stages))]
    by_lead: dict = {}
    lead_ids = {l.get("id") for l in open_leads}
    lead_of_customer = {l.get("customer_id"): l.get("id") for l in open_leads if l.get("customer_id")}
    for q in open_quotes:
        lid = q.get("lead_id") if q.get("lead_id") in lead_ids else lead_of_customer.get(q.get("customer_id") or "")
        by_lead.setdefault(lid, []).append(q)

    def follow_of(doc: dict, kind: str) -> Optional[date]:
        return _day(doc.get("follow_up_date" if kind == "lead" else "next_follow_up"))

    rows = []

    def deal(lead: Optional[dict], group: list) -> None:
        members = ([("lead", lead)] if lead else []) + [("quote", q) for q in group]
        booked = [d for d in (follow_of(doc, k) for k, doc in members) if d and d >= today]
        if booked and not include_scheduled:
            return
        last = (None, "")
        for kind, doc in members:
            last = _later(last, *record_activity(doc))
            last = _later(last, _calls_for(calls_idx, doc, doc.get("id", "") if kind == "lead" else ""), "Call")
            last = _later(last, done_idx.get((kind, doc.get("id"))), "Follow-up task done")
        if not last[0]:
            return
        idle = (today - last[0]).days
        bucket = cold_bucket(idle, th)
        if not bucket:
            return
        for kind, doc in members if not group else [("quote", q) for q in group]:
            own = follow_of(doc, kind)
            nxt = min(booked) if booked else own
            value = (lc.money(doc.get("grand_total")) or lc.money(doc.get("value"))) if kind == "quote" \
                else lc.money(doc.get("value"))
            div = doc.get("division") or ((lead or {}).get("division") if kind == "quote" else "") or ""
            divisions = list(doc.get("divisions") or ([div] if div else []))
            row = {"kind": kind, "id": doc.get("id"), "name": (doc.get("customer") if kind == "quote" else doc.get("name")) or "",
                   "ref": (doc.get("quote_no") if kind == "quote" else doc.get("lead_id")) or "",
                   "lead_id": (lead or {}).get("id", "") if kind == "quote" else doc.get("id"),
                   "customer_id": doc.get("customer_id") or (lead or {}).get("customer_id") or "",
                   "owner": (doc.get("by_user") if kind == "quote" else doc.get("assigned_to")) or "",
                   "division": div, "divisions": divisions, "stage": doc.get("stage") or "",
                   "phone": doc.get("phone") or (lead or {}).get("phone") or "", "value": round(value),
                   "last_activity": last[0].isoformat(), "last_what": last[1], "idle_days": idle, "bucket": bucket,
                   "next_follow_up": nxt.isoformat() if nxt else "", "scheduled": bool(booked),
                   "expired": kind == "quote" and lc.quote_expired(doc, today, quote_stages),
                   "follow_up_overdue": bool(not booked and own and own < today)}
            row["next_action"] = next_action(row)
            rows.append(row)

    for lead in open_leads:
        deal(lead, by_lead.get(lead.get("id"), []))
    for q in by_lead.get(None, []):
        deal(None, [q])

    if keep:
        rows = [r for r in rows if keep(r)]
    rows.sort(key=lambda r: (-r["idle_days"], -r["value"], r["name"]))
    return {"thresholds": th, "rows": rows, **cold_summary(rows)}


def cold_summary(rows: list) -> dict:
    """Totals for the queue. A lead wanting several divisions counts under each of them (as in Analytics), but its value
    only under its main division, so neither the division table nor the company total counts money twice."""
    def blank():
        return {"count": 0, "leads": 0, "quotes": 0, "value": 0}

    owners, divisions, buckets = {}, {}, {b: blank() for b in COLD_BUCKETS}
    for r in rows:
        kind = "leads" if r["kind"] == "lead" else "quotes"
        o = owners.setdefault(r["owner"] or "Unassigned", blank())
        for g in (o, buckets[r["bucket"]]):
            g["count"] += 1
            g[kind] += 1
            g["value"] += r["value"]
        names = list(dict.fromkeys(r["divisions"] or ["No division"]))
        main = r["division"] if r["division"] in names else names[0]
        for d in names:
            g = divisions.setdefault(d, blank())
            g["count"] += 1
            g[kind] += 1
            g["value"] += r["value"] if d == main else 0

    def table(groups: dict) -> list:
        return sorted(({"name": k, **v} for k, v in groups.items()), key=lambda x: (-x["count"], -x["value"], x["name"]))

    return {"counts": {"total": len(rows), "leads": sum(r["kind"] == "lead" for r in rows),
                       "quotes": sum(r["kind"] == "quote" for r in rows), "value": sum(r["value"] for r in rows)},
            "by_bucket": buckets, "by_owner": table(owners), "by_division": table(divisions)}
