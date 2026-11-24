"""Data check (Admin → Data check, docs/DATA_CHECK.md): are the loaded leads and walk-ins tied to their customer and
architect records?

- Customer: every lead and walk-in with a phone should point at the customer card for that phone (`customer_id`).
  relations.backfill does the linking (and makes Prospect cards for leads and quotations whose phone has none).
- Architect: the enquiry book keeps "who referred them" as text ("Ar. Ramesh", "Kiran Designs"). When that names
  someone in Architects, the record should carry the link: leads `architect_id` (+ `architect_name`), walk-ins
  `reference_id`, projects `architect_id`. A link already made on a connected record comes first (the walk-in a
  lead came from, the lead a project came from); the reference text is read only when there is none.

Every suggestion says why. A reference that could be several architects is listed as ambiguous, for a person to
decide, and is never offered as a new Architects card.

`report` only reads. `fix` fills empty links (never overwrites one), and can add Architects cards for the "Ar. …"
references the person picked from the report. Every query is tenant-scoped."""
from __future__ import annotations

import difflib
import re
from typing import Callable, Optional

import contacts as contacts_mod
import relations as rel
import tenancy
import visitor_lead
from models import new_id, now_iso

SAMPLE = 50
# Words around a referrer's name that are not the name: titles, trades, honorifics.
_NOISE = re.compile(r"\b(ar|arch|architect|architects|archt|ar\.|mr|mrs|ms|dr|sir|madam|garu|ji|interiors?|"
                    r"designers?|design|studio|associates|consultants?|ref|reference|by|through|thru)\b\.?", re.I)
# References that are a channel, not a person.
NOT_A_PERSON = re.compile(r"^(walk\s*-?\s*in|walkin|self|direct|google|instagram|facebook|fb|insta|just\s*dial|"
                          r"justdial|website|web|online|board|hoarding|news\s*paper|existing|old customer|repeat|"
                          r"friend|family|customer|navaki.*|referral|na|n/a|nil|-+)$", re.I)
# "Ar. Ramesh", "Ar Ramesh", "Ar.Ramesh", "Ar-Ramesh", "Arch Ramesh", "Architect Ramesh" (but not "Arun", "Archana").
ARCH_PREFIX = re.compile(r"^\s*(?:ar|arch|architect)(?:\.\s*|\s+|-\s*)(?=[a-z])", re.I)
NORMAL_WALK_IN = "walk-in without a customer card (normal until they become a lead or buy)"
CHAINED_CUSTOMER = {"leads": "its walk-in has a customer card, not linked yet",
                    "visitors": "its lead has a customer card, not linked yet"}


def ref_key(text: str) -> str:
    """"Ar. Ramesh Kumar (RK Designs)" → "ramesh kumar rk": lower case, no titles or trades, letters only."""
    t = re.sub(r"[()\[\],/&+.\-]", " ", str(text or "").lower())
    t = _NOISE.sub(" ", t)
    return re.sub(r"\s+", " ", re.sub(r"[^a-z0-9 ]", " ", t)).strip()


def _brief(a: dict) -> dict:
    return {"id": a["id"], "name": a.get("name", ""), "firm": a.get("firm") or ""}


class ArchitectIndex:
    """Finds the one architect a reference names: the same name or firm, or every word of the architect's name in
    the reference ("Ar Ramesh K (RK)" → Ramesh K). Ambiguous references match nobody."""

    def __init__(self, architects: list):
        self.by_id = {a["id"]: a for a in architects if a.get("id")}
        self.exact: dict = {}
        self.people = []
        for a in architects:
            for k, what in ((ref_key(a.get("name")), "the same name"), (ref_key(a.get("firm")), "the same firm")):
                if len(k) >= 3:
                    self.exact.setdefault(k, {}).setdefault(a["id"], (a, what))
            words = set(ref_key(a.get("name")).split())
            if words:
                self.people.append((words, a))

    def lookup(self, reference: str) -> dict:
        """{"match": the architect or None, "why": the rule that matched, "candidates": everyone it could be}.
        Several candidates means ambiguous: no match."""
        raw = str(reference or "").strip()
        k = ref_key(raw)
        none = {"match": None, "why": "", "candidates": []}
        if not k or NOT_A_PERSON.match(raw) or NOT_A_PERSON.match(k):
            return none
        hits = self.exact.get(k, {})
        if hits:
            if len(hits) == 1:
                a, what = next(iter(hits.values()))
                return {"match": a, "why": what, "candidates": [a]}
            return {**none, "candidates": [a for a, _ in hits.values()]}
        words = set(k.split())
        cands = {a["id"]: a for w, a in self.people
                 if w <= words and (len(w) >= 2 or len(next(iter(w))) >= 5)}
        why = "every word of the architect's name"
        if not cands and len(words) == 1 and len(k) >= 4:      # "Ar. Ramesh": the only Ramesh among them
            cands = {a["id"]: a for w, a in self.people if ref_key(a.get("name")).split()[:1] == [k]}
            why = "the only architect with this first name"
        if len(cands) == 1:
            a = next(iter(cands.values()))
            return {"match": a, "why": why, "candidates": [a]}
        if not cands:
            # A shortened name ("Ar Suresh K" for Suresh Kumar): the same first name, the other words starting an
            # architect's words. Never a match, but a person should choose before anyone adds a new card.
            ref = k.split()
            cands = {a["id"]: a for w, a in self.people
                     if (name := ref_key(a.get("name")).split()) and len(ref) > 1 and ref[0] == name[0]
                     and all(any(n.startswith(r) for n in name[1:]) for r in ref[1:])}
        return {**none, "candidates": list(cands.values())}

    def match(self, reference: str) -> Optional[dict]:
        return self.lookup(reference)["match"]

    def similar(self, reference: str, limit: int = 3) -> list:
        """Architects whose name is spelt nearly the same ("Gangadar" / "Gangadhar"): shown to a person, never
        linked or used to stop a new card."""
        k = ref_key(reference)
        if len(k) < 4:
            return []
        scored = []
        for _, a in self.people:
            name = ref_key(a.get("name"))
            first = name.split()[:1]
            score = max(difflib.SequenceMatcher(None, k, name).ratio(),
                        difflib.SequenceMatcher(None, k, first[0]).ratio() if first and " " not in k else 0)
            if score >= 0.8:
                scored.append((score, a))
        return [_brief(a) for _, a in sorted(scored, key=lambda x: -x[0])[:limit]]


def looks_like_architect(reference: str) -> bool:
    """A reference worth an Architects card when nobody matches: written as "Ar. …" / "Arch …"."""
    return bool(ARCH_PREFIX.match(str(reference or "")))


def new_architect_name(reference: str) -> str:
    """"Ar. Ramesh Kumar (Hyd)" → "Ramesh Kumar"."""
    t = re.sub(r"\(.*?\)", " ", str(reference or ""))
    t = ARCH_PREFIX.sub("", t, count=1)
    return re.sub(r"\s+", " ", t).strip(" .,-")[:80]


phone_numbers = rel.phone_numbers          # one reading of a phone field, shared with relations.backfill


async def _load(db, user: dict) -> dict:
    proj = {"_id": 0, "id": 1, "name": 1, "phone": 1, "customer_id": 1, "reference": 1, "date": 1, "source": 1,
            "architect_id": 1, "architect_name": 1, "reference_id": 1, "visitor_id": 1, "quote_id": 1,
            "sale_id": 1, "lead_id": 1, "customer": 1, "alt_phone": 1, "converted_lead_id": 1, "visit_kind": 1,
            "contact_id": 1, "division": 1, "divisions": 1, "phone_country_code": 1, "stage": 1}
    out = {}
    for coll in ("leads", "visitors", "projects", "quotes", "sales", "customers", "architects"):
        out[coll] = await db[coll].find(tenancy.scope({}, coll, user), proj | {"firm": 1}).to_list(100000)
    return out


def _customer_gap(coll: str, rec: dict, main: dict, alt: dict) -> dict:
    """Why a lead / walk-in has no customer card, and the cards it might belong to (for a person to check)."""
    kind, nums = phone_numbers(rec.get("phone"))
    sugg = []

    def suggest(p, src, why):
        for c in src.get(p, []):
            if c["id"] not in {s["id"] for s in sugg}:
                sugg.append({"id": c["id"], "name": c.get("name", ""), "phone": c.get("phone", ""), "why": why})

    if kind == "empty":
        why = "no phone number"
    elif kind == "short":
        why = f"phone has {len(nums[0])} digits, needs 10"
    elif kind == "several":
        for p in nums:
            suggest(p, main, f"has {p}")
            suggest(p, alt, f"has {p} as the other number")
        why = (f"several numbers in one field ({', '.join(nums)}): " +
               ("link by hand" if sugg else "no customer card has any of them") +
               ("; Link everything reads only the last one" if coll == "leads" else ""))
    else:
        p = nums[0]
        hits = main.get(p, [])
        if len(hits) > 1:
            suggest(p, main, "same phone")
            why = "phone shared by several customers"
        elif hits:
            why = "a customer card exists, not linked yet"
        elif alt.get(p):
            suggest(p, alt, "has it as the other number")
            why = ("another customer's other number: link by hand (Link everything would make a new card)"
                   if coll == "leads" else "another customer's other number: link by hand")
        else:
            why = "no customer card yet" if coll == "leads" else NORMAL_WALK_IN
    return {"id": rec["id"], "name": rec.get("name", ""), "phone": rec.get("phone", ""), "date": rec.get("date", ""),
            "why": why, "candidates": sugg}


def _plan(data: dict, lead_open: Optional[Callable] = None) -> dict:
    """What a fix would link, and what stays unresolved (pure: no database)."""
    idx = ArchitectIndex(data["architects"])
    main, alt = {}, {}
    for c in data["customers"]:
        for field, book in (("phone", main), ("alt_phone", alt)):
            kind, nums = phone_numbers(c.get(field))
            for p in nums if kind in ("one", "several") else []:
                book.setdefault(p, []).append(c)
    quotes = {q["id"]: q for q in data["quotes"]}
    sales = {s["id"]: s for s in data["sales"]}
    visitors = {v["id"]: v for v in data["visitors"]}
    leads = {l["id"]: l for l in data["leads"]}
    lead_arch_by_visitor: dict = {}
    for l in data["leads"]:
        if l.get("visitor_id") and l.get("architect_id") in idx.by_id:
            lead_arch_by_visitor.setdefault(l["visitor_id"], set()).add(l["architect_id"])
    links, unmatched, ambiguous = [], {}, {}
    cust_gaps = {"leads": [], "visitors": []}

    def add(coll, rec, field, a, reference, why):
        links.append({"collection": coll, "id": rec["id"], "field": field, "architect_id": a["id"],
                      "architect": a.get("name", ""), "name": rec.get("name") or rec.get("customer") or "",
                      "reference": reference, "why": why})

    def chained(coll, rec, field, architect_id, why) -> bool:
        a = idx.by_id.get(architect_id or "")
        if a:
            add(coll, rec, field, a, "", why)
        return bool(a)

    def want(coll, rec, field, reference):
        found = idx.lookup(reference)
        a = found["match"]
        if a:
            add(coll, rec, field, a, reference, found["why"])
        elif len(found["candidates"]) > 1:
            k = ref_key(reference)
            g = ambiguous.setdefault(k, {"reference": reference.strip(), "count": 0, "records": [],
                                         "candidates": [_brief(c) for c in found["candidates"]]})
            g["count"] += 1
            if len(g["records"]) < 5:
                g["records"].append({"collection": coll, "id": rec["id"],
                                     "name": rec.get("name") or rec.get("customer") or ""})
        elif looks_like_architect(reference) and not NOT_A_PERSON.match(ref_key(reference)):
            name = new_architect_name(reference)
            u = unmatched.setdefault(name.lower(), {"name": name, "references": set(), "count": 0,
                                                    "similar": idx.similar(name)})
            u["references"].add(reference.strip())
            u["count"] += 1

    for l in data["leads"]:
        if l.get("architect_id"):
            continue
        v = visitors.get(l.get("visitor_id") or "")
        if v and chained("leads", l, "architect_id", v.get("reference_id"), "the walk-in it came from is linked"):
            continue
        ref = l.get("architect_name") or l.get("reference") or (v or {}).get("reference") or ""
        if ref:
            want("leads", l, "architect_id", ref)
    for v in data["visitors"]:
        if v.get("reference_id"):
            continue
        ids = lead_arch_by_visitor.get(v["id"], set())
        if len(ids) == 1 and chained("visitors", v, "reference_id", next(iter(ids)), "its lead is linked"):
            continue
        if v.get("reference"):
            want("visitors", v, "reference_id", v["reference"])
    for p in data["projects"]:
        if p.get("architect_id"):
            continue
        up = quotes.get(p.get("quote_id") or "") or sales.get(p.get("sale_id") or "") or {}
        lead = leads.get(p.get("lead_id") or "") or leads.get(up.get("lead_id") or "") or {}
        if chained("projects", p, "architect_id", lead.get("architect_id"), "the lead it came from is linked"):
            continue
        ref = p.get("architect_name") or up.get("reference")
        if ref:
            want("projects", p, "architect_id", ref)

    def card_for(r: dict) -> str:
        """The customer card a record has, or will get by phone (exactly one card on its one number)."""
        hits = main.get(rel.single_phone(r.get("phone")), [])
        return r.get("customer_id") or (hits[0]["id"] if len(hits) == 1 else "")

    wl = walk_in_leads(data["leads"], data["visitors"], lead_open)
    lead_of = {**wl["pairs"], **dict(wl["by_phone"])}             # walk-in -> its lead, once Link everything runs
    walk_in_of = {lid: vid for vid, lid in lead_of.items()}
    for coll in ("leads", "visitors"):
        for r in data[coll]:
            if not r.get("customer_id"):
                gap = _customer_gap(coll, r, main, alt)
                other = (visitors.get(walk_in_of.get(r["id"], "")) if coll == "leads"
                         else leads.get(lead_of.get(r["id"], "")))
                if other and card_for(other):
                    gap["why"] = CHAINED_CUSTOMER[coll]
                    gap["candidates"] = []
                cust_gaps[coll].append(gap)
    dupes = {}
    for l in data["leads"]:
        p = rel.norm_phone(l.get("phone"))
        if p:
            dupes.setdefault(p, []).append(l)
    return {"links": links, "unmatched": unmatched, "ambiguous": ambiguous, "customer_gaps": cust_gaps,
            "walk_in_leads": wl,
            "contact_gaps": [{"id": v["id"], "name": v.get("name", ""), "phone": v.get("phone", ""),
                              "date": v.get("date", ""),
                              # A walk-in about to take its lead's customer takes that customer's card too.
                              "why": contact_gap({**v, "customer_id": v.get("customer_id") or card_for(
                                  leads.get(lead_of.get(v["id"], "")) or {})})}
                             for v in data["visitors"] if not v.get("contact_id")],
            "duplicate_leads": [{"phone": p, "leads": [{"id": x["id"], "name": x.get("name", ""),
                                                        "date": x.get("date", "")} for x in v]}
                                for p, v in dupes.items() if len(v) > 1]}


def _summary(data: dict, plan: dict) -> dict:
    gaps = plan["customer_gaps"]
    count = lambda coll, test: sum(1 for g in gaps[coll] if test(g["why"]))
    unreadable = lambda w: w.startswith("phone has") or w.startswith("several numbers")
    links = plan["links"]
    wl = plan["walk_in_leads"]
    return {
        "leads": {"total": len(data["leads"]),
                  "with_customer": len(data["leads"]) - len(gaps["leads"]),
                  "linkable_now": count("leads", lambda w: w in ("a customer card exists, not linked yet",
                                                                 "no customer card yet", CHAINED_CUSTOMER["leads"])),
                  "no_phone": count("leads", lambda w: w == "no phone number"),
                  "unreadable_phone": count("leads", unreadable),
                  "other_number": count("leads", lambda w: w.startswith("another customer's other number")),
                  "shared_phone": count("leads", lambda w: w == "phone shared by several customers"),
                  "with_architect": sum(1 for l in data["leads"] if l.get("architect_id")),
                  "architect_linkable": sum(1 for x in links if x["collection"] == "leads")},
        "visitors": {"total": len(data["visitors"]),
                     "with_customer": len(data["visitors"]) - len(gaps["visitors"]),
                     "linkable_now": count("visitors", lambda w: w in ("a customer card exists, not linked yet",
                                                                       CHAINED_CUSTOMER["visitors"])),
                     "no_phone": count("visitors", lambda w: w == "no phone number"),
                     "unreadable_phone": count("visitors", unreadable),
                     "with_architect": sum(1 for v in data["visitors"] if v.get("reference_id")),
                     "architect_linkable": sum(1 for x in links if x["collection"] == "visitors"),
                     # The lead made from the walk-in (an architect's own visit never has one).
                     "with_lead": len(wl["pairs"]) - len(wl["back"]),
                     "lead_linkable": len(wl["back"]) + len(wl["by_phone"]),
                     "lead_by_hand": sum(len([w for w in u["walk_ins"] if w["id"] not in wl["pairs"]])
                                         for u in wl["unsure"]),
                     "with_contact": len(data["visitors"]) - len(plan["contact_gaps"]),
                     "contact_linkable": sum(1 for g in plan["contact_gaps"] if not g["why"]),
                     "contact_left": sum(1 for g in plan["contact_gaps"] if g["why"])},
        "projects": {"total": len(data["projects"]),
                     "with_architect": sum(1 for p in data["projects"] if p.get("architect_id")),
                     "architect_linkable": sum(1 for x in links if x["collection"] == "projects")},
        "architects": len(data["architects"]),
        "ambiguous_references": sum(g["count"] for g in plan["ambiguous"].values()),
        "duplicate_lead_phones": len(plan["duplicate_leads"]),
    }


def _divs(r: dict) -> set:
    return {str(d) for d in (r.get("divisions") or []) if d} | ({r["division"]} if r.get("division") else set())


def walk_in_leads(leads: list, visitors: list, lead_open: Optional[Callable] = None) -> dict:
    """Which walk-in each lead came from (pure). A link either way counts: the lead's `visitor_id`, or the walk-in's
    `converted_lead_id`. Returns:
    - `pairs`: {visitor_id: lead_id} already linked one way or both;
    - `back`: [(visitor_id, lead_id)] where the lead names the walk-in but the walk-in doesn't name the lead back;
    - `by_phone`: [(visitor_id, lead_id)] not linked at all, where the number (one readable number) is on exactly one
      walk-in (an architect's own visit doesn't count) and exactly one lead, that lead is still open
      (`lead_open(stage)`: a closed one is never reused, or Convert would bring back a won / lost lead for a new visit),
      and their divisions don't clash;
    - `unsure`: [{phone, walk_ins, leads}] unlinked walk-ins whose number is on a lead, but not one to one, for a
      person to link by hand (never guessed)."""
    lead_ids = {l["id"] for l in leads}
    vis = {v["id"]: v for v in visitors}
    pairs, back = {}, []
    for l in leads:
        vid = l.get("visitor_id") or ""
        if vid in vis and vid not in pairs:
            pairs[vid] = l["id"]
            if not vis[vid].get("converted_lead_id"):
                back.append((vid, l["id"]))
    for v in visitors:
        if v["id"] not in pairs and v.get("converted_lead_id") in lead_ids:
            pairs[v["id"]] = v["converted_lead_id"]
    linked_leads = set(pairs.values())
    v_by_phone, l_by_phone = {}, {}
    for v in visitors:
        p = rel.single_phone(v.get("phone"))
        if p and not visitor_lead.is_architect_visit(v):
            v_by_phone.setdefault(p, []).append(v)
    for l in leads:
        p = rel.single_phone(l.get("phone"))
        if p:
            l_by_phone.setdefault(p, []).append(l)
    by_phone, unsure = [], []
    for p, vs in v_by_phone.items():
        open_vs = [v for v in vs if v["id"] not in pairs]
        ls = l_by_phone.get(p, [])
        if not open_vs or not ls:
            continue
        if (len(vs) == 1 and len(ls) == 1 and ls[0]["id"] not in linked_leads and ls[0].get("visitor_id") in (None, "")
                and (lead_open is None or lead_open(ls[0].get("stage") or "New"))):
            a, b = _divs(open_vs[0]), _divs(ls[0])
            if not a or not b or a & b:
                by_phone.append((open_vs[0]["id"], ls[0]["id"]))
                continue
        unsure.append({"phone": p,
                       "walk_ins": [{"id": v["id"], "name": v.get("name", ""), "date": v.get("date", "")} for v in vs],
                       "leads": [{"id": l["id"], "name": l.get("name", ""), "date": l.get("date", ""),
                                  "stage": l.get("stage", "")} for l in ls]})
    return {"pairs": pairs, "back": back, "by_phone": by_phone, "unsure": unsure}


def contact_gap(v: dict) -> str:
    """Why an existing walk-in can't get a contact card by itself ("" = it can). Mirrors server._visitor_contact_now."""
    if visitor_lead.is_architect_visit(v):
        return "" if v.get("reference_id") else "an architect's visit with no architect picked"
    if v.get("customer_id"):
        return ""
    if not contacts_mod.norm_phone(v.get("phone")):
        kind, nums = phone_numbers(v.get("phone"))
        return {"empty": "no phone number", "several": "several numbers in one field: open it and keep one"}.get(
            kind, f"phone has {len(nums[0]) if nums else 0} digits, needs 10")
    if not str(v.get("name") or "").strip():
        return "no name"
    return ""


async def link_walk_ins(db, user: dict, lead_open: Optional[Callable] = None) -> dict:
    """Tie walk-ins to the lead made from them (`walk_in_leads`: the missing half of a one-way link, or a one-to-one
    phone match), filling only empty fields. Counts."""
    leads = await db.leads.find(tenancy.scope({}, "leads", user), {"_id": 0, "id": 1, "visitor_id": 1, "phone": 1,
                                                                   "division": 1, "divisions": 1, "stage": 1}
                                ).to_list(100000)
    visitors = await db.visitors.find(tenancy.scope({}, "visitors", user), {
        "_id": 0, "id": 1, "converted_lead_id": 1, "phone": 1, "visit_kind": 1, "division": 1, "divisions": 1,
        "reference_id": 1}).to_list(100000)
    plan = walk_in_leads(leads, visitors, lead_open)
    done = {"walk-ins linked to their lead": 0, "walk-ins matched to a lead by phone": 0}
    for vid, lid in plan["back"] + plan["by_phone"]:
        r = await db.visitors.update_one(tenancy.scope({"id": vid, "converted_lead_id": {"$in": [None, ""]}},
                                                       "visitors", user), {"$set": {"converted_lead_id": lid}})
        if r.modified_count:
            done["walk-ins linked to their lead" if (vid, lid) in plan["back"]
                 else "walk-ins matched to a lead by phone"] += 1
        await db.leads.update_one(tenancy.scope({"id": lid, "visitor_id": {"$in": [None, ""]}}, "leads", user),
                                  {"$set": {"visitor_id": vid}})
    return {k: v for k, v in done.items() if v}


async def share_customers(db, user: dict) -> dict:
    """A walk-in and the lead made from it are the same person: whichever has the customer card gives it to the other
    (only an empty link is filled). Counts."""
    leads = await db.leads.find(tenancy.scope({}, "leads", user), {"_id": 0, "id": 1, "visitor_id": 1,
                                                                   "customer_id": 1}).to_list(100000)
    visitors = await db.visitors.find(tenancy.scope({}, "visitors", user), {
        "_id": 0, "id": 1, "converted_lead_id": 1, "customer_id": 1}).to_list(100000)
    lead_by_id, vis_by_id = {l["id"]: l for l in leads}, {v["id"]: v for v in visitors}
    done = {"walk-ins given their lead's customer": 0, "leads given their walk-in's customer": 0}
    for vid, lid in walk_in_leads(leads, visitors)["pairs"].items():
        v, l = vis_by_id[vid], lead_by_id[lid]
        if l.get("customer_id") and not v.get("customer_id"):
            r = await db.visitors.update_one(tenancy.scope({"id": vid, "customer_id": {"$in": [None, ""]}},
                                                           "visitors", user), {"$set": {"customer_id": l["customer_id"]}})
            done["walk-ins given their lead's customer"] += r.modified_count
        elif v.get("customer_id") and not l.get("customer_id"):
            r = await db.leads.update_one(tenancy.scope({"id": lid, "customer_id": {"$in": [None, ""]}},
                                                        "leads", user), {"$set": {"customer_id": v["customer_id"]}})
            done["leads given their walk-in's customer"] += r.modified_count
    return {k: v for k, v in done.items() if v}


async def visitor_fills(db, user: dict) -> list:
    """Leads made from a walk-in (the lead's `visitor_id`, or the walk-in's `converted_lead_id`) that are missing
    details the walk-in has: [{lead_id, name, visitor_id, fields: {field: value}}]. Only empty fields, never a changed
    value."""
    leads = await db.leads.find(tenancy.scope({}, "leads", user), {"_id": 0, "log": 0, "shortlist": 0}).to_list(100000)
    vids = [l["visitor_id"] for l in leads if l.get("visitor_id")]
    visitors = await db.visitors.find(tenancy.scope({"$or": [{"id": {"$in": vids}},
                                                            {"converted_lead_id": {"$nin": [None, ""]}}]},
                                                    "visitors", user), {"_id": 0, "shortlist": 0}).to_list(100000)
    by_id = {v["id"]: v for v in visitors if v.get("id")}
    by_lead = {v["converted_lead_id"]: v for v in visitors if v.get("converted_lead_id")}
    out = []
    for lead in leads:
        v = by_id.get(lead.get("visitor_id") or "") or by_lead.get(lead.get("id"))
        if not v:
            continue
        fields = visitor_lead.blank_fills(lead, v)
        if fields:
            out.append({"lead_id": lead["id"], "name": lead.get("name", ""), "visitor_id": v["id"], "fields": fields})
    return out


async def fill_from_visitors(db, user: dict) -> int:
    """Write `visitor_fills`: each lead gets only the fields it still has empty (checked again in the write, so a value
    typed meanwhile is never overwritten). A lead found through the walk-in's `converted_lead_id` also gets its
    `visitor_id` when it has none."""
    done = 0
    for x in await visitor_fills(db, user):
        fields = dict(x["fields"])
        q: dict = {"id": x["lead_id"]}
        for k in fields:
            if k == "remarks_history":
                q["remarks_history.0"] = {"$exists": False}
            else:
                q[k] = {"$in": [None, ""]}
        if "remarks_history" in fields:
            fields["remarks_history"] = [{"id": new_id(), **e} for e in fields["remarks_history"]]
        r = await db.leads.update_one(tenancy.scope(q, "leads", user), {"$set": {**fields, "updated_at": now_iso()}})
        done += r.modified_count
        await db.leads.update_one(tenancy.scope({"id": x["lead_id"], "visitor_id": {"$in": [None, ""]}}, "leads", user),
                                  {"$set": {"visitor_id": x["visitor_id"]}})
    return done


async def report(db, user: dict, lead_open: Optional[Callable] = None) -> dict:
    data = await _load(db, user)
    plan = _plan(data, lead_open)
    unmatched = sorted(({**u, "references": sorted(u["references"])[:5]} for u in plan["unmatched"].values()),
                       key=lambda u: -u["count"])
    return {"summary": _summary(data, plan),
            "architect_links": plan["links"][:SAMPLE],
            "ambiguous_architects": sorted(plan["ambiguous"].values(), key=lambda g: -g["count"])[:SAMPLE],
            "unmatched_architects": unmatched[:SAMPLE],
            "lead_gaps": [g for g in plan["customer_gaps"]["leads"]][:SAMPLE],
            # A walk-in with no phone (or none on file yet) can't be linked by phone: counted in the summary only.
            "visitor_gaps": [g for g in plan["customer_gaps"]["visitors"]
                             if g["why"] not in (NORMAL_WALK_IN, "no phone number")][:SAMPLE],
            "duplicate_leads": plan["duplicate_leads"][:SAMPLE],
            # Walk-ins on a lead's number that aren't one to one: link by hand from the walk-in (Convert joins the lead).
            "walk_in_lead_unsure": plan["walk_in_leads"]["unsure"][:SAMPLE],
            # Walk-ins that can't get a contact card by themselves, and why.
            "contact_gaps": [g for g in plan["contact_gaps"] if g["why"]][:SAMPLE],
            # Leads missing what their walk-in told us (location, requirement, reference …): "Link everything" fills them.
            "visitor_fills": (fills := await visitor_fills(db, user))[:SAMPLE],
            "visitor_fills_count": len(fills)}


async def link_architects(db, user: dict) -> dict:
    """Fill empty architect links where a linked record or a reference names exactly one architect. Returns
    counts."""
    data = await _load(db, user)
    done: dict = {}
    for x in _plan(data)["links"]:
        patch = {x["field"]: x["architect_id"]}
        if x["collection"] == "leads":
            patch["architect_name"] = x["architect"]
        q = {"id": x["id"], x["field"]: {"$in": [None, ""]}}
        r = await db[x["collection"]].update_one(tenancy.scope(q, x["collection"], user), {"$set": patch})
        if r.modified_count:
            done[x["collection"]] = done.get(x["collection"], 0) + 1
    return done


async def fix(db, user: dict, create_architects: Optional[list] = None,
              lead_open: Optional[Callable] = None) -> dict:
    """Link what can be linked: customers (relations.backfill, Prospect cards for leads), then architects. Names in
    `create_architects` (from the report's "not in Architects" list) get an Architects card first, so their
    references link too. A name that already matches an architect, or could be several of them, never gets a new
    card: it is returned in `architects_skipped` with the reason."""
    created, skipped = 0, []
    wanted = [str(n or "").strip()[:80] for n in (create_architects or []) if str(n or "").strip()]
    if wanted:
        idx = ArchitectIndex(await db.architects.find(
            tenancy.scope({}, "architects", user), {"_id": 0, "id": 1, "name": 1, "firm": 1}).to_list(100000))
        for n in wanted[:200]:
            if not ref_key(n):
                continue
            found = idx.lookup(n)
            if found["candidates"]:
                skipped.append({"name": n, "why": (f"already in Architects as {found['match'].get('name', '')}"
                                                   if found["match"] else "could be " + ", ".join(
                                                       c.get("name", "") for c in found["candidates"]))})
                continue
            doc = tenancy.stamp({"id": new_id(), "created_at": now_iso(), "name": n, "firm": "", "type": "Architect",
                                 "location": "", "phone": "", "email": "", "alternate_contacts": [], "visited": False,
                                 "remarks": "Added by Data check from walk-in / lead references",
                                 "division": "Furniture"}, "architects", user)
            await db.architects.insert_one(dict(doc))
            idx = ArchitectIndex(list(idx.by_id.values()) + [doc])
            created += 1
    walk_ins = await link_walk_ins(db, user, lead_open)
    # Link by phone first and share along walk-in ↔ lead before any Prospect card: a lead whose walk-in has a card
    # needs no new one.
    first = await rel.backfill(db, user, create_prospects=False)
    shared = await share_customers(db, user)
    prospects = await _make_prospects(db, user)
    # Prospect cards were made above, only where safe; backfill then links by phone and its chains, making none.
    customers = await rel.backfill(db, user, create_prospects=False)
    for k, v in first.items():
        customers[k] = customers.get(k, 0) + v
    for k, v in (await share_customers(db, user)).items():   # cards linked just now reach the other half too
        shared[k] = shared.get(k, 0) + v
    customers = {**({"prospect customers created": prospects} if prospects else {}), **customers, **shared}
    architects = await link_architects(db, user)
    filled = await fill_from_visitors(db, user)
    return {"architects_created": created, "architects_skipped": skipped, "customer_links": customers,
            "architect_links": architects, "leads_filled_from_walk_ins": filled, "walk_in_links": walk_ins}


async def _make_prospects(db, user: dict) -> int:
    """Prospect cards for leads and quotations whose phone has no customer, as relations.backfill makes them, but
    only when the phone is unambiguous: one number in the field, on no customer's phone or alt_phone. A field with
    several numbers or a customer's other number is left for a person (the report lists it with the candidates), so
    no second card is made for someone who already has one. relations.backfill itself is unchanged."""
    customers = await db.customers.find(tenancy.scope({}, "customers", user),
                                        {"_id": 0, "phone": 1, "alt_phone": 1}).to_list(100000)
    known: set = set()
    for c in customers:
        for field in ("phone", "alt_phone"):
            known.update(phone_numbers(c.get(field))[1])
    seen: dict = {}
    for coll, name_f in (("leads", "name"), ("quotes", "customer")):
        async for r in db[coll].find(tenancy.scope({"customer_id": {"$in": [None, ""]}}, coll, user),
                                     {"_id": 0, "phone": 1, name_f: 1, "email": 1, "division": 1, "location": 1,
                                      "date": 1}):
            kind, nums = phone_numbers(r.get("phone"))
            name = str(r.get(name_f) or "").strip()
            if kind != "one" or not name or nums[0] in known:
                continue
            prev = seen.get(nums[0])
            if prev is None or str(r.get("date") or "") > prev["_date"]:
                seen[nums[0]] = {"name": name, "email": r.get("email") or "", "address": r.get("location") or "",
                                 "division": r.get("division") or "Furniture", "_date": str(r.get("date") or "")}
    nxt = await rel._next_code(db, user)
    for p, v in sorted(seen.items(), key=lambda kv: kv[1]["_date"]):
        doc = {"id": new_id(), "created_at": now_iso(), "name": v["name"], "phone": p, "email": v["email"],
               "address": v["address"], "division": v["division"], "stage": "Prospect",
               "source": "linked from enquiries", "code": f"C-{nxt:04d}"}
        nxt += 1
        tenancy.stamp(doc, "customers", user)
        await db.customers.insert_one(dict(doc))
    return len(seen)
