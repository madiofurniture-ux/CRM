"""Database-level shape rules ($jsonSchema validators, docs/DATA_MODEL_FIXES.md "Schema validators").

One rule list (RULES) gives three things that can't drift apart:
  * schema(coll)       -> the $jsonSchema the database enforces (validationLevel moderate, action error);
  * failing_filter(coll) -> a plain query that finds stored rows the schema would refuse (works on any MongoDB and in
                            the tests' mongomock), so a validator is never put on a collection whose rows would fail;
  * problems(coll, doc) -> the same check in Python, for the tests and for messages.

A field rule is one of:
  "id"       must be present and a non-blank string (tenant_id, a parent that is always set);
  "text"     must be present and a string, blank allowed (division: records with no division stay open to all);
  "id?"      when present, a string or null (a parent that may be missing on older or typed-in records);
  "text?"    when present, a string or null.
The older core collections take division as "text?": invoices have no division field yet and the Recycle Bin puts
older records back as they were. The collections added by the next phase always carry it, so it is required there.
"""
from __future__ import annotations

RULES: dict[str, dict[str, str]] = {
    "customers":           {"tenant_id": "id", "division": "text?", "lead_id": "id?"},
    "leads":               {"tenant_id": "id", "division": "text?", "customer_id": "id?", "project_id": "id?",
                            "visitor_id": "id?"},
    "quotes":              {"tenant_id": "id", "division": "text?", "lead_id": "id?", "customer_id": "id?",
                            "project_id": "id?", "opportunity_id": "id?"},
    "sales":               {"tenant_id": "id", "division": "text?", "quote_id": "id?", "lead_id": "id?",
                            "customer_id": "id?", "project_id": "id?"},
    "projects":            {"tenant_id": "id", "division": "text?", "customer_id": "id?", "sale_id": "id?",
                            "quote_id": "id?", "lead_id": "id?"},
    "payments":            {"tenant_id": "id", "division": "text?", "customer_id": "id?", "project_id": "id?",
                            "against_sale_id": "id?", "against_invoice_id": "id?"},
    "invoices":            {"tenant_id": "id", "division": "text?", "sale_id": "id?", "customer_id": "id?",
                            "project_id": "id?"},
    "warranties":          {"tenant_id": "id", "division": "text", "project_id": "id"},
    "opportunities":       {"tenant_id": "id", "division": "text", "lead_id": "id"},
    "payment_allocations": {"tenant_id": "id", "division": "text", "payment_id": "id"},
    "assets":              {"tenant_id": "id", "division": "text", "project_id": "id"},
    "site_visits":         {"tenant_id": "id", "division": "text", "project_id": "id?", "lead_id": "id?"},
}
KINDS = ("id", "text", "id?", "text?")
LEVEL = "moderate"          # rows already stored that don't pass are left alone until someone fixes them
ACTION = "error"


def collections() -> list[str]:
    return list(RULES)


def schema(coll: str) -> dict:
    """The $jsonSchema for one collection."""
    rules = RULES[coll]
    props, required = {}, []
    for field, kind in rules.items():
        if kind == "id":
            props[field] = {"bsonType": "string", "minLength": 1}
        elif kind == "text":
            props[field] = {"bsonType": "string"}
        else:                                          # optional: a string or null when present
            props[field] = {"bsonType": ["string", "null"]}
        if kind in ("id", "text"):
            required.append(field)
    out = {"bsonType": "object", "properties": props}
    if required:
        out["required"] = required
    return out


def command(coll: str) -> dict:
    """The collMod that puts the validator on an existing collection."""
    return {"collMod": coll, "validator": {"$jsonSchema": schema(coll)},
            "validationLevel": LEVEL, "validationAction": ACTION}


def failing_filter(coll: str) -> dict:
    """A query matching every stored row the schema would refuse."""
    ors = []
    for field, kind in RULES[coll].items():
        if kind in ("id", "text"):
            ors.append({field: {"$exists": False}})
            ors.append({field: {"$exists": True, "$not": {"$type": "string"}}})
            if kind == "id":
                ors.append({field: ""})
        else:
            # present, not text and not null ($ne None also leaves out absent fields)
            ors.append({"$and": [{field: {"$ne": None}}, {field: {"$not": {"$type": "string"}}}]})
    return {"$or": ors}


def problems(coll: str, doc: dict) -> list[str]:
    """Why `doc` would be refused (empty = fine). Same rules as schema()."""
    out = []
    for field, kind in RULES.get(coll, {}).items():
        present = field in doc
        value = doc.get(field)
        if kind in ("id", "text"):
            if not present:
                out.append(f"{field} missing")
            elif not isinstance(value, str):
                out.append(f"{field} is not text")
            elif kind == "id" and not value:
                out.append(f"{field} is blank")
        elif present and value is not None and not isinstance(value, str):
            out.append(f"{field} is not text")
    return out
