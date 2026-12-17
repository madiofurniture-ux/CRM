"""Ready flow packs per division (docs/FLOWS.md "Division packs").

Each MADIO division sells differently: Furniture closes in the showroom and delivers from stock, Madio Architectural
Plasters needs a site visit, a sample panel and an applicator, Doors & Windows needs a site measurement before
anything is made. A pack is a handful of flows written for one division. An admin adds a pack from Admin -> Flows;
its flows are saved switched off, each limited to its division by a condition, so nothing runs until the admin reads
and turns on the ones they want. A flow that watches a stage the company has removed or renamed is left out and
named, never guessed.

Salesforce ships Flow templates and Dynamics ships ready business process flows per industry; both are installed,
then edited. We borrowed that, per division, and kept every pack flow off until someone turns it on.

No step mentions an amount: task titles carry numbers and names only (the landing-price and cash rule).
"""
from __future__ import annotations

from typing import Any

import tenancy

DIVISION_NAMES = {"Furniture": "Furniture", "MAP": "Madio Architectural Plasters", "D&W": "Doors & Windows"}


def _task(title: str, due: int = 1, priority: str = "High") -> dict:
    return {"type": "create_task", "title": title, "due_in_days": due, "priority": priority, "assign_to": "owner"}


def _in(division: str) -> list:
    return [{"field": "division", "op": "equals", "value": division}]


def _flow(key: str, name: str, entity: str, trigger: dict, steps: list, division: str, description: str = "") -> dict:
    return {"key": key, "name": name, "entity": entity, "trigger": trigger, "conditions": _in(division),
            "match": "all", "steps": steps, "description": description}


PACKS: dict[str, dict] = {
    "furniture": {
        "division": "Furniture",
        "summary": "Showroom follow-up, quotes that are about to lapse and delivery booked as soon as an order comes in.",
        "flows": [
            _flow("fur-lead-new", "Furniture: call a new lead the same day", "lead", {"type": "created"},
                  [_task("Call {name} today and invite them to the Kondapur showroom", 0)], "Furniture"),
            _flow("fur-quote-expiring", "Furniture: chase a quote 2 days before it lapses", "quote",
                  {"type": "date_relative", "field": "valid_until", "offset_days": -2},
                  [_task("{quote_no} for {customer} lapses in 2 days: call them", 0)], "Furniture"),
            _flow("fur-quoted-stale", "Furniture: quoted lead quiet for 5 days", "lead",
                  {"type": "stage_stale", "stage": "Quoted", "days": 5},
                  [_task("{name} has had a quote for 5 days with no move: call and offer a showroom visit", 0)],
                  "Furniture"),
            _flow("fur-order-delivery", "Furniture: book delivery for a new order", "sale", {"type": "created"},
                  [_task("Confirm delivery date and site readiness with {customer} for {sale_no}", 1)], "Furniture"),
        ],
    },
    "map": {
        "division": "MAP",
        "summary": "Site visit and sample panel for every new enquiry, then the applicator booked once an order comes in.",
        "flows": [
            _flow("map-lead-visit", "Plasters: book a site visit and sample", "lead", {"type": "created"},
                  [_task("Book a site visit and a sample panel for {name}", 1)], "MAP"),
            _flow("map-quote-expiring", "Plasters: chase a quote 2 days before it lapses", "quote",
                  {"type": "date_relative", "field": "valid_until", "offset_days": -2},
                  [_task("{quote_no} for {customer} lapses in 2 days: call them", 0)], "MAP"),
            _flow("map-negotiation-stale", "Plasters: negotiation quiet for 7 days", "lead",
                  {"type": "stage_stale", "stage": "Negotiation", "days": 7},
                  [_task("{name} has been in negotiation for a week: offer a finish demo at site", 0)], "MAP"),
            _flow("map-order-applicator", "Plasters: book the applicator for a new order", "sale",
                  {"type": "created"},
                  [_task("Book the applicator and check the wall is ready for {sale_no} ({customer})", 2),
                   {"type": "wait", "days": 3},
                   _task("Has the applicator started at {customer}'s site? Update {sale_no}", 0, "Medium")], "MAP"),
        ],
    },
    "dw": {
        "division": "D&W",
        "summary": "Site measurement before the quote, and final measurements checked before anything is made.",
        "flows": [
            _flow("dw-lead-measure", "Doors & Windows: book a site measurement", "lead", {"type": "created"},
                  [_task("Book a site measurement for {name}", 1)], "D&W"),
            _flow("dw-quote-expiring", "Doors & Windows: chase a quote 2 days before it lapses", "quote",
                  {"type": "date_relative", "field": "valid_until", "offset_days": -2},
                  [_task("{quote_no} for {customer} lapses in 2 days: call them", 0)], "D&W"),
            _flow("dw-order-final-measure", "Doors & Windows: final measurements before fabrication", "sale",
                  {"type": "created"},
                  [_task("Check final site measurements for {sale_no} ({customer}) before fabrication", 1),
                   {"type": "wait", "days": 7},
                   _task("Book installation with {customer} for {sale_no}", 0, "Medium")], "D&W"),
        ],
    },
}


def catalogue() -> list:
    """The packs as the Flows page lists them: what each one adds, before anything is saved."""
    return [{"id": pid, "division": p["division"], "division_name": DIVISION_NAMES[p["division"]],
             "summary": p["summary"],
             "flows": [{"key": f["key"], "name": f["name"], "entity": f["entity"]} for f in p["flows"]]}
            for pid, p in PACKS.items()]


def flows_for(pack_id: str, stages_by_entity: dict[str, list]) -> tuple[list, list]:
    """(flows ready for validate_flow, names left out). A stage trigger is matched to the company's own stage by
    key, so a renamed or removed stage leaves that one flow out instead of failing the pack. Every flow comes off."""
    pack = PACKS.get(pack_id)
    if not pack:
        raise KeyError(pack_id)
    out, skipped = [], []
    for f in pack["flows"]:
        trig: dict[str, Any] = dict(f["trigger"])
        if "stage" in trig:
            want = tenancy.stage_key(trig["stage"])
            keys = {s.get("key") for s in stages_by_entity.get(f["entity"]) or []}
            if want not in keys:
                skipped.append(f["name"])
                continue
            trig["stage"] = want
        out.append({**{k: v for k, v in f.items() if k != "key"}, "trigger": trig, "active": False,
                    "pack": pack_id, "pack_key": f["key"]})
    return out, skipped
