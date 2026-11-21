"""Configurable forms: which fields a form shows, in which order, and the rules the SERVER holds them to.

Pure functions (no database, no FastAPI); server.py's "Configurable forms" block does the I/O and permission checks.
See docs/CONFIGURABLE_FORMS.md.

Design rules
* A form configuration only ARRANGES and CONSTRAINS fields that already exist: the columns of the module's own create model
  (the single source of truth for a field's type and base validation) and the tenant's custom fields. It never adds a column,
  never changes a model, and never loosens a rule the model already has.
* Protected fields (identifiers, ownership, stage, approval, money, relations, server-maintained history) are not offered and are
  refused if a configuration names them. A configuration cannot override them.
* Hiding a field only stops it being SHOWN. Nothing is deleted, and an update that omits a field leaves it untouched.
* A published configuration adds restrictions on writes (required, conditional, read-only, role-limited, controlled values). A
  tenant that has published nothing is held to exactly what it was held to before: the built-in defaults arrange the screens only.
* Stage requirements are not duplicated here: Workflows (`required_fields` per stage) already enforces them server-side when the
  tenant switches enforcement on. The builder only shows them.
"""
from __future__ import annotations

import re
import typing
from typing import Any, Optional

import workflow_rules as wf

MAX_FIELDS, MAX_SECTIONS, MAX_OPTIONS = 60, 12, 50
LABEL_MAX, HELP_MAX, OPTION_MAX, DEFAULT_MAX, TEXT_MAX = 80, 200, 60, 500, 500
FIELD_TYPES = ("text", "textarea", "number", "date", "select", "boolean", "phone", "email")
OPS = ("eq", "ne", "in", "nonblank", "blank")
STATUSES = ("draft", "published", "superseded")

# Never configurable, for any module: bookkeeping, workflow, approvals, money, ownership, relations and server-owned history.
PROTECTED = set(wf._HIDDEN_FIELDS) | set(wf._UNSETTABLE_FIELDS) | {
    "customer_id", "project_id", "visitor_id", "architect_id", "architect_name", "reference_id", "reference_type", "team_id", "assigned_to_id", "attended_by",
    "log", "remarks_history", "shortlist", "custom_fields", "stage_history", "stage_entered_at", "created_by_id", "closed_at",
    "discount", "discount_pct", "tax_pct", "transport", "round_off", "priced_by_lines", "financial_summary", "sections",
    "code", "public_id", "customer_since", "first_sale_id", "lifetime_value", "balance", "lead_id", "lat", "lng",
    "layout_config", "template_id", "line_items", "valid_until", "approval_note", "next_follow_up",
}

# module -> what the engine needs to know. Adding a module means adding an entry AND wiring its normalize hook in server.py.
MODULES = {
    "lead": {"label": "Leads", "model": "LeadCreate", "permission": "leads", "entity": "lead", "division_field": "division",
             "name_field": "name"},
    # Projects are created from a customer and a quote, so Quick Add is not offered (quick_create False): the form governs
    # Detailed Edit and the rules below also bind creation through the existing New Project screen. `protected` adds to PROTECTED.
    "project": {"label": "Projects", "model": "ProjectCreate", "permission": "projects", "entity": "project", "division_field": "division",
                "name_field": "project_name", "quick_create": False,
                "protected": {"customer", "phone", "division", "value", "tax_total", "paid", "estimated_value", "budgeted_petty_cash",
                              "incentive_total", "next_payment_due", "completion_percentage", "current_milestone", "quote_ref",
                              "project_manager", "partner_code", "partner_name", "partner_role", "costing", "milestones",
                              "stakeholders", "sales_rep_id", "partner_id", "quote_id", "sale_id", "lead_id"}},
    "customer": {"label": "Customers", "model": "CustomerCreate", "permission": "customers", "entity": "customer",
                 "division_field": "division", "name_field": "name"},
}

TEXTAREA = {"address", "requirement", "remarks", "description", "notes", "note", "next_action", "location"}
PHONE = {"phone", "whatsapp", "alt_phone"}
EMAIL = {"email"}


def _model(module: str):
    import models as m
    return getattr(m, MODULES[module]["model"])


def _kind(name: str, ftype: str) -> str:
    if ftype == "bool":
        return "boolean"
    if ftype == "number":
        return "number"
    if name in PHONE:
        return "phone"
    if name in EMAIL:
        return "email"
    if name == "date" or name.endswith("_date") or name.endswith("_on"):
        return "date"
    if name in TEXTAREA:
        return "textarea"
    return "text"


def _extra_protected(module: str) -> set:
    return MODULES[module].get("protected", set())


def catalog(module: str) -> list[dict]:
    """The built-in fields a form may use: columns of the create model, minus everything protected.
    [{key, label, type, required_by_model, default}]"""
    model = _model(module)
    out = []
    for f in wf.field_catalog(MODULES[module]["entity"]):
        if f["key"] in PROTECTED or f["key"] in _extra_protected(module):
            continue
        mf = model.model_fields.get(f["key"])
        default = None if mf is None or mf.is_required() else mf.default
        out.append({"key": f["key"], "label": f["label"], "type": _kind(f["key"], f["type"]),
                    "required_by_model": bool(mf and mf.is_required()), "default": default})
    return out


def model_required(module: str) -> set:
    return {c["key"] for c in catalog(module) if c["required_by_model"]}


def custom_id(key: str) -> str:
    return f"custom:{key}"


def is_custom(fid: str) -> bool:
    return str(fid).startswith("custom:")


# ── configuration validation ──────────────────────────────────────────────────────────────────────────

class FormConfigError(ValueError):
    pass


def _text(v, limit: int) -> str:
    return re.sub(r"[ \t]+", " ", str(v or "")).strip()[:limit]


def _cond(raw, label: str, known: set, self_id: str) -> Optional[dict]:
    if raw in (None, "", {}):
        return None
    if not isinstance(raw, dict):
        raise FormConfigError(f"{label}: a condition is {{field, op, value}}.")
    field, op = str(raw.get("field") or ""), str(raw.get("op") or "eq")
    if field not in known or field == self_id:
        raise FormConfigError(f"{label}: the condition must name another field on this form.")
    if op not in OPS:
        raise FormConfigError(f"{label}: condition must be one of {', '.join(OPS)}.")
    value = raw.get("value")
    if op == "in":
        vals = value if isinstance(value, list) else [value]
        value = [_text(x, OPTION_MAX) for x in vals if _text(x, OPTION_MAX)][:MAX_OPTIONS]
        if not value:
            raise FormConfigError(f"{label}: give at least one value for 'in'.")
    elif op in ("eq", "ne"):
        value = _text(value, OPTION_MAX) if not isinstance(value, bool) else value
    else:
        value = None
    return {"field": field, "op": op, "value": value}


def validate_config(module: str, raw: Any, custom_defs: list, role_ids: set) -> dict:
    """The cleaned {sections, fields} or FormConfigError. `custom_defs` = the tenant's active custom-field definitions for the entity;
    `role_ids` = the ids of the tenant's Roles (a rule naming a Role that does not exist is refused)."""
    if not isinstance(raw, dict):
        raise FormConfigError("Send the configuration as {sections, fields}.")
    cat = {c["key"]: c for c in catalog(module)}
    customs = {custom_id(d["key"]): d for d in custom_defs}
    protected_required = model_required(module)
    quick_create = MODULES[module].get("quick_create", True)

    sections_in = raw.get("sections") if isinstance(raw.get("sections"), list) else []
    if len(sections_in) > MAX_SECTIONS:
        raise FormConfigError(f"At most {MAX_SECTIONS} sections.")
    sections, seen = [], set()
    for n, s in enumerate(sections_in):
        sid = re.sub(r"[^a-z0-9_-]", "", _text((s or {}).get("id") or (s or {}).get("label"), 30).lower().replace(" ", "-"))
        label = _text((s or {}).get("label"), LABEL_MAX)
        if not sid or not label or sid in seen:
            raise FormConfigError("Every section needs a unique name.")
        seen.add(sid)
        sections.append({"id": sid, "label": label, "order": n})
    if not sections:
        sections = [{"id": "general", "label": "Details", "order": 0}]
    section_ids = {s["id"] for s in sections}

    fields_in = raw.get("fields")
    if not isinstance(fields_in, list) or not fields_in:
        raise FormConfigError("Add at least one field.")
    if len(fields_in) > MAX_FIELDS:
        raise FormConfigError(f"At most {MAX_FIELDS} fields on a form.")
    known = {str((f or {}).get("key") or "") for f in fields_in}
    out, keys = [], set()
    for n, f in enumerate(fields_in):
        f = f if isinstance(f, dict) else {}
        key = str(f.get("key") or "")
        if key in PROTECTED or key in _extra_protected(module) or key in ("custom_fields", "tenant_id", "id"):
            raise FormConfigError(f"“{key}” is a protected field and cannot be put on a form.")
        custom = is_custom(key)
        base = customs.get(key) if custom else cat.get(key)
        if base is None:
            raise FormConfigError(f"“{key}” isn't a field of this module" + (" (or the custom field is switched off)." if custom else "."))
        if key in keys:
            raise FormConfigError(f"“{key}” appears twice.")
        keys.add(key)
        label_default = base.get("label") or key
        ftype = base.get("type") if not custom else {"boolean": "boolean", "number": "number", "date": "date", "select": "select"}.get(base.get("type"), "text")
        label = _text(f.get("label"), LABEL_MAX) or label_default
        section = str(f.get("section") or sections[0]["id"])
        if section not in section_ids:
            raise FormConfigError(f"“{label}”: that section does not exist.")
        quick, detail = bool(f.get("quick")), bool(f.get("detail", True))
        required = bool(f.get("required"))
        enabled = bool(f.get("enabled", True))
        locked = key in protected_required
        if locked and not required:
            raise FormConfigError(f"“{label}” is required by the system and cannot be made optional.")
        if locked and not enabled:
            raise FormConfigError(f"“{label}” is required by the system and cannot be switched off.")
        default = f.get("default")
        default = _text(default, DEFAULT_MAX) if isinstance(default, str) else default
        if default is not None and not isinstance(default, (str, int, float, bool)):
            raise FormConfigError(f"“{label}”: the default must be plain text, a number or yes/no.")
        if (isinstance(default, str) and default.startswith("@") and default not in ("@today",)
                and not default.startswith("@field:") and not default.startswith("@compose:")):
            raise FormConfigError(f"“{label}”: unknown default “{default}”.")
        if quick_create and required and enabled and not quick and default in (None, ""):
            raise FormConfigError(f"“{label}” is required, so it must be on the Quick Add form or have a default; "
                                  "otherwise nobody could create a record. (Later-stage requirements belong in Workflows.)")
        opts = f.get("options")
        opts = [_text(o, OPTION_MAX) for o in (opts if isinstance(opts, list) else []) if _text(o, OPTION_MAX)][:MAX_OPTIONS]
        if (ftype == "select" or opts) and custom and base.get("options"):
            extra = [o for o in opts if o not in base["options"]]
            if extra:
                raise FormConfigError(f"“{label}”: choices must come from the custom field's own list.")
        if opts and ftype in ("number", "date", "boolean"):
            raise FormConfigError(f"“{label}”: a {ftype} field cannot have a list of choices.")
        rules = {}
        for k in ("max_length", "min", "max"):
            v = f.get(k)
            if v in (None, ""):
                continue
            try:
                v = float(v)
            except (TypeError, ValueError):
                raise FormConfigError(f"“{label}”: {k} must be a number.")
            if k == "max_length" and not 1 <= v <= TEXT_MAX:
                raise FormConfigError(f"“{label}”: max_length must be between 1 and {TEXT_MAX}.")
            if k in ("min", "max") and ftype != "number":
                raise FormConfigError(f"“{label}”: {k} applies to number fields only.")
            rules[k] = int(v) if k == "max_length" else v
        roles = {}
        for k in ("visible_roles", "edit_roles"):
            vals = f.get(k) if isinstance(f.get(k), list) else []
            vals = [str(v) for v in vals if str(v)]
            bad = [v for v in vals if v not in role_ids]
            if bad:
                raise FormConfigError(f"“{label}”: unknown Role in {k}.")
            roles[k] = sorted(set(vals))
        item = {"key": key, "source": "custom" if custom else "builtin", "label": label, "help": _text(f.get("help"), HELP_MAX),
                "type": ftype, "quick": quick and enabled, "detail": detail, "required": required, "section": section,
                "order": n, "default": default, "options": opts, "readonly": bool(f.get("readonly")) and not locked,
                "enabled": enabled, "auto": isinstance(default, str) and default.startswith("@"), **rules, **roles, "show_if": f.get("show_if"), "required_if": f.get("required_if")}
        out.append(item)
    for item in out:           # conditions refer to other fields, so they are checked once every key is known
        item["show_if"] = _cond(item["show_if"], f"“{item['label']}” show-if", known, item["key"])
        item["required_if"] = _cond(item["required_if"], f"“{item['label']}” required-if", known, item["key"])
        if item["show_if"] and item["key"] in protected_required:
            raise FormConfigError(f"“{item['label']}” is required by the system and cannot be hidden conditionally.")
    if quick_create and not any(f["quick"] for f in out):
        raise FormConfigError("Put at least one field on the Quick Add form.")
    for k in protected_required:
        f = next((x for x in out if x["key"] == k), None)
        if not f or not f["enabled"]:
            raise FormConfigError(f"“{cat[k]['label']}” is required by the system and must stay on the form.")
    return {"sections": sections, "fields": out}


# ── built-in default arrangement (screens only: it adds no server rule) ─────────────────────────────

def default_config(module: str) -> dict:
    spec = DEFAULTS[module]
    sections = [{"id": s[0], "label": s[1], "order": i} for i, s in enumerate(spec["sections"])]
    cat = {c["key"]: c for c in catalog(module)}
    fields = []
    for n, row in enumerate(spec["fields"]):
        key, section, quick = row[0], row[1], row[2]
        extra = row[3] if len(row) > 3 else {}
        c = cat.get(key)
        if c is None:
            continue                       # a field this build's model does not have is skipped, never invented
        fields.append({"key": key, "source": "builtin", "label": extra.get("label") or c["label"], "help": extra.get("help", ""),
                       "type": c["type"], "quick": quick, "detail": True, "required": c["required_by_model"] or extra.get("required", False),
                       "section": section, "order": n, "default": extra.get("default", c["default"] if c["default"] not in (None,) else None),
                       "options": [], "readonly": False, "enabled": True, "visible_roles": [], "edit_roles": [],
                       "show_if": None, "required_if": None, "auto": bool(extra.get("auto"))})
    return {"sections": sections, "fields": fields}


DEFAULTS = {
    "lead": {
        "sections": [("contact", "Contact"), ("requirement", "Requirement"), ("followup", "Follow-up"), ("notes", "Notes")],
        "fields": [
            # first_name/location are mandatory on Quick Add too (surname is optional), matching the full New Lead form — see
            # models.LeadCreate for why they aren't hard-required at the model level (CSV import compatibility).
            # `name` stays on the config (the model still requires it, see model_required/"locked" in validate_config)
            # but hidden + auto-composed from first_name+surname, so the person never has to type it twice.
            ("name", "contact", False, {"auto": True, "default": "@compose:first_name+surname"}),
            ("first_name", "contact", True, {"required": True}), ("surname", "contact", True),
            ("phone", "contact", True), ("check_with_manager", "contact", False,
                                         {"label": "Check with manager (phone not available yet)"}),
            ("division", "requirement", True),
            ("source", "contact", True), ("requirement", "requirement", True, {"help": "A line or two on what they want."}),
            ("reference", "contact", False, {"auto": True, "default": "@field:source",
                                             "help": "Who referred them: pick a partner, architect, customer or staff member, or type a campaign. Filled from the source until you complete it."}),
            ("date", "contact", False, {"auto": True, "default": "@today", "label": "Enquiry date"}),
            ("email", "contact", False), ("whatsapp", "contact", False),
            ("location", "contact", True, {"required": True}),
            ("value", "requirement", False, {"label": "Budget"}), ("priority", "requirement", False),
            ("follow_up_date", "followup", False), ("next_action", "followup", False), ("confidence_level", "followup", False),
            ("remarks", "notes", False),
        ],
    },
    "project": {
        "sections": [("site", "Site"), ("schedule", "Schedule"), ("notes", "Notes")],
        "fields": [
            ("project_name", "site", False), ("project_type", "site", False), ("site_address", "site", False),
            ("start_date", "schedule", False), ("target_date", "schedule", False, {"label": "Expected completion"}),
            ("completion_date", "schedule", False), ("remarks", "notes", False),
        ],
    },
    "customer": {
        "sections": [("contact", "Contact"), ("address", "Address and site"), ("other", "Other")],
        "fields": [
            ("name", "contact", True), ("phone", "contact", True), ("division", "contact", True), ("email", "contact", True),
            ("company", "contact", False), ("alt_contact_name", "contact", False), ("alt_phone", "contact", False),
            ("address", "address", False), ("maps_url", "address", False, {"label": "Google Maps link"}), ("gstin", "address", False, {"label": "GSTIN"}),
            ("source", "other", False), ("gender", "other", False), ("confidence_level", "other", False), ("remarks", "other", False),
        ],
    },
}


# ── evaluation ────────────────────────────────────────────────────────────────────────────────────

def blank(v: Any) -> bool:
    return v is None or (isinstance(v, str) and not v.strip()) or (isinstance(v, (list, dict)) and not v)


def holds(cond: Optional[dict], values: dict) -> bool:
    """Does a {field, op, value} condition hold for these values? No condition always holds."""
    if not cond:
        return True
    cur = values.get(cond["field"])
    op = cond["op"]
    if op == "blank":
        return blank(cur)
    if op == "nonblank":
        return not blank(cur)
    if op == "eq":
        return str(cur if cur is not None else "").strip().lower() == str(cond.get("value") if cond.get("value") is not None else "").strip().lower()
    if op == "ne":
        return not holds({**cond, "op": "eq"}, values)
    if op == "in":
        return str(cur or "").strip().lower() in {str(x).strip().lower() for x in cond.get("value") or []}
    return True


def _norm(v: Any) -> str:
    return "" if v is None else ("true" if v is True else "false" if v is False else str(v).strip())


def role_allows(f: dict, key: str, role_id: str, admin: bool) -> bool:
    roles = f.get(key) or []
    return admin or not roles or role_id in roles


def view_for(cfg: dict, mode: str, role_id: str, admin: bool, custom_defs: list) -> list:
    """The fields one person sees on one form, in order. `editable` already accounts for read-only and Role limits.
    Quick shows the quick fields; Detailed shows every enabled field the person may see."""
    if mode not in ("quick", "detail"):
        raise FormConfigError("mode must be quick or detail.")
    sections = {s["id"]: s for s in cfg["sections"]}
    out = []
    for f in sorted(cfg["fields"], key=lambda x: x["order"]):
        if not f.get("enabled", True) or not role_allows(f, "visible_roles", role_id, admin):
            continue
        auto_hidden = mode == "quick" and not f["quick"] and f.get("auto")
        if mode == "quick" and not f["quick"] and not auto_hidden:
            continue            # (auto fields ride along unseen so the client can fill their defaults)
        if mode == "detail" and not f["detail"] and not f["quick"]:
            continue
        item = dict(f)
        item["hidden"] = bool(auto_hidden)
        item["editable"] = (not f.get("readonly")) and role_allows(f, "edit_roles", role_id, admin)
        item["section_label"] = sections.get(f["section"], {}).get("label", "")
        out.append(item)
    return out


def enforce(cfg: dict, *, doc: dict, existing: Optional[dict], model_defaults: dict, role_id: str, admin: bool,
            custom_defs: list) -> tuple[list, list]:
    """Check a write against a PUBLISHED configuration. Returns (forbidden, invalid): messages for a 403 and for a 422.
    `doc` is the payload (create: the model's full dump; update: only what the caller sent). A field counts as changed when its value
    differs from the stored one (create: from the model default), so a client that resends the whole record is not blamed for fields
    it did not touch. Fields hidden from a person are not required of them."""
    forbidden, invalid = [], []
    merged = {**(existing or {}), **doc}
    cf_doc = doc.get("custom_fields") if isinstance(doc.get("custom_fields"), dict) else {}
    cf_old = (existing or {}).get("custom_fields") or {}
    cf_merged = {**cf_old, **cf_doc}
    value_of = lambda k: (cf_merged.get(k[7:]) if is_custom(k) else merged.get(k))  # noqa: E731
    values = {f["key"]: value_of(f["key"]) for f in cfg["fields"]}

    def changed(k: str) -> bool:
        if is_custom(k):
            return k[7:] in cf_doc and _norm(cf_doc[k[7:]]) != _norm(cf_old.get(k[7:]))
        if k not in doc:
            return False
        before = existing.get(k) if existing is not None else model_defaults.get(k)
        return _norm(doc[k]) != _norm(before)

    cdefs = {custom_id(d["key"]): d for d in custom_defs}
    for f in cfg["fields"]:
        k, label = f["key"], f["label"]
        if not f.get("enabled", True):
            continue
        ch = changed(k)
        sees = role_allows(f, "visible_roles", role_id, admin)
        shown = holds(f.get("show_if"), values)
        cur = values[k]
        if ch:
            if f.get("readonly"):
                forbidden.append(f"“{label}” is read-only.")
                continue
            if not sees or not role_allows(f, "edit_roles", role_id, admin):
                forbidden.append(f"You may not change “{label}”.")
                continue
            if not shown and not blank(cur):
                invalid.append(f"“{label}” does not apply here.")
                continue
        need = f.get("required") or (f.get("required_if") and holds(f["required_if"], values))
        touched = existing is None or ch or (k in (cf_doc if is_custom(k) else doc))
        cond_touched = bool(f.get("required_if")) and (existing is None or changed(f["required_if"]["field"]))
        if need and shown and sees and blank(cur) and (touched or cond_touched):
            invalid.append(f"“{label}” is required.")
            continue
        if (not ch and existing is not None) or blank(cur):
            continue            # an edit is not blamed for old values it did not touch; a new record is checked whole
        # per-field value rules
        if f.get("options") and str(cur).strip().lower() not in {o.lower() for o in f["options"]}:
            invalid.append(f"“{label}” must be one of: {', '.join(f['options'])}.")
        if f.get("max_length") and len(str(cur)) > f["max_length"]:
            invalid.append(f"“{label}” is longer than {f['max_length']} characters.")
        if f["type"] == "number":
            try:
                n = float(cur)
                if f.get("min") is not None and n < f["min"]:
                    invalid.append(f"“{label}” must be at least {f['min']:g}.")
                if f.get("max") is not None and n > f["max"]:
                    invalid.append(f"“{label}” must be at most {f['max']:g}.")
            except (TypeError, ValueError):
                invalid.append(f"“{label}” must be a number.")
        d = cdefs.get(k)
        if d is not None:
            invalid.extend(_custom_value_errors(d, cur))
    return forbidden, invalid


def _custom_value_errors(d: dict, v: Any) -> list:
    t, label = d.get("type"), d.get("label", d.get("key"))
    if t == "number":
        try:
            float(v)
        except (TypeError, ValueError):
            return [f"“{label}” must be a number."]
    elif t == "boolean":
        if not isinstance(v, bool):
            return [f"“{label}” must be yes or no."]
    elif t == "date":
        if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", str(v)):
            return [f"“{label}” must be a date (YYYY-MM-DD)."]
    elif t == "select":
        if str(v) not in (d.get("options") or []):
            return [f"“{label}” must be one of: {', '.join(d.get('options') or [])}."]
    elif len(str(v)) > TEXT_MAX:
        return [f"“{label}” is longer than {TEXT_MAX} characters."]
    return []


def merge_custom_fields(existing: Optional[dict], incoming: Any, defs: list) -> tuple[dict, list]:
    """The custom_fields dict to store: stored values kept, incoming ones applied (None removes one). Unknown keys are refused unless
    the record already carries them. Returns (merged, problems)."""
    old = dict((existing or {}).get("custom_fields") or {})
    if not isinstance(incoming, dict):
        return old, ["custom_fields must be a set of name and value."] if incoming not in (None, {}) else []
    known = {d["key"] for d in defs}
    problems = []
    for k, v in incoming.items():
        if k not in known and k not in old:
            problems.append(f"“{k}” isn't a custom field.")
            continue
        if v is None:
            old.pop(k, None)
        else:
            old[k] = v
    return old, problems
