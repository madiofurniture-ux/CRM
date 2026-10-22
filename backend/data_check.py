"""Data check (Admin → Data check, docs/DATA_CHECK.md): are the loaded leads and walk-ins tied to their customer and
architect records?

- Customer: every lead and walk-in with a phone should point at the customer card for that phone (`customer_id`).
  relations.backfill does the linking (and makes Prospect cards for leads and quotations whose phone has none).
- Architect: the enquiry book keeps "who referred them" as text ("Ar. Ramesh", "Kiran Designs"). When that names
  someone in Architects, the record should carry the link: leads `architect_id` (+ `architect_name`), walk-ins
  `reference_id`, projects `architect_id` (from their quotation's or order's reference).

`report` only reads. `fix` fills empty links (never overwrites one), and can add Architects cards for the "Ar. …"
references the person picked from the report. Every query is tenant-scoped."""
from __future__ import annotations

import re
from typing import Optional

import relations as rel
import tenancy
from models import new_id, now_iso

SAMPLE = 50
# Words around a referrer's name that are not the name: titles, trades, honorifics.
_NOISE = re.compile(r"\b(ar|arch|architect|architects|archt|ar\.|mr|mrs|ms|dr|sir|madam|garu|ji|interiors?|"
                    r"designers?|design|studio|associates|consultants?|ref|reference|by|through|thru)\b\.?", re.I)
# References that are a channel, not a person.
NOT_A_PERSON = re.compile(r"^(walk\s*-?\s*in|walkin|self|direct|google|instagram|facebook|fb|insta|just\s*dial|"
                          r"justdial|website|web|online|board|hoarding|news\s*paper|existing|old customer|repeat|"
                          r"friend|family|customer|navaki.*|referral|na|n/a|nil|-+)$", re.I)
ARCH_PREFIX = re.compile(r"^\s*(ar\.?|arch\.?|architect)\s+\S", re.I)


def ref_key(text: str) -> str:
    """"Ar. Ramesh Kumar (RK Designs)" → "ramesh kumar rk": lower case, no titles or trades, letters only."""
    t = re.sub(r"[()\[\],/&+.\-]", " ", str(text or "").lower())
    t = _NOISE.sub(" ", t)
    return re.sub(r"\s+", " ", re.sub(r"[^a-z0-9 ]", " ", t)).strip()


class ArchitectIndex:
    """Finds the one architect a reference names: the same name or firm, or every word of the architect's name in
    the reference ("Ar Ramesh K (RK)" → Ramesh K). Ambiguous references match nobody."""

    def __init__(self, architects: list):
        self.exact: dict = {}
        self.people = []
        for a in architects:
            for k in {ref_key(a.get("name")), ref_key(a.get("firm"))}:
                if len(k) >= 3:
                    self.exact.setdefault(k, []).append(a)
            words = set(ref_key(a.get("name")).split())
            if words:
                self.people.append((words, a))

    def match(self, reference: str) -> Optional[dict]:
        raw = str(reference or "").strip()
        k = ref_key(raw)
        if not k or NOT_A_PERSON.match(raw.strip()) or NOT_A_PERSON.match(k):
            return None
        hits = {a["id"]: a for a in self.exact.get(k, [])}
        if len(hits) == 1:
            return next(iter(hits.values()))
        if hits:
            return None
        words = set(k.split())
        cands = {a["id"]: a for w, a in self.people
                 if w <= words and (len(w) >= 2 or len(next(iter(w))) >= 5)}
        if not cands and len(words) == 1 and len(k) >= 4:      # "Ar. Ramesh": the only Ramesh among them
            cands = {a["id"]: a for w, a in self.people if ref_key(a.get("name")).split()[:1] == [k]}
        return next(iter(cands.values())) if len(cands) == 1 else None


def looks_like_architect(reference: str) -> bool:
    """A reference worth an Architects card when nobody matches: written as "Ar. …" / "Arch …"."""
    return bool(ARCH_PREFIX.match(str(reference or "")))


def new_architect_name(reference: str) -> str:
    """"Ar. Ramesh Kumar (Hyd)" → "Ramesh Kumar"."""
    t = re.sub(r"\(.*?\)", " ", str(reference or ""))
    t = re.sub(r"^\s*(ar\.?|arch\.?|architect)\s+", "", t, flags=re.I)
    return re.sub(r"\s+", " ", t).strip(" .,-")[:80]


async def _load(db, user: dict) -> dict:
    proj = {"_id": 0, "id": 1, "name": 1, "phone": 1, "customer_id": 1, "reference": 1, "date": 1, "source": 1,
            "architect_id": 1, "architect_name": 1, "reference_id": 1, "visitor_id": 1, "quote_id": 1,
            "sale_id": 1, "customer": 1}
    out = {}
    for coll in ("leads", "visitors", "projects", "quotes", "sales", "customers", "architects"):
        out[coll] = await db[coll].find(tenancy.scope({}, coll, user), proj | {"firm": 1}).to_list(100000)
    return out


def _plan(data: dict) -> dict:
    """What a fix would link, and what stays unresolved (pure: no database)."""
    idx = ArchitectIndex(data["architects"])
    by_phone: dict = {}
    for c in data["customers"]:
        p = rel.norm_phone(c.get("phone"))
        if p:
            by_phone.setdefault(p, []).append(c)
    quotes = {q["id"]: q for q in data["quotes"]}
    sales = {s["id"]: s for s in data["sales"]}
    visitors = {v["id"]: v for v in data["visitors"]}
    links, unmatched, cust_gaps = [], {}, {"leads": [], "visitors": []}

    def want(coll, rec, field, reference):
        a = idx.match(reference)
        if a:
            links.append({"collection": coll, "id": rec["id"], "field": field, "architect_id": a["id"],
                          "architect": a.get("name", ""), "name": rec.get("name") or rec.get("customer") or "",
                          "reference": reference})
        elif looks_like_architect(reference):
            u = unmatched.setdefault(new_architect_name(reference).lower(),
                                     {"name": new_architect_name(reference), "references": set(), "count": 0})
            u["references"].add(reference.strip())
            u["count"] += 1

    for l in data["leads"]:
        if not l.get("architect_id"):
            ref = l.get("architect_name") or l.get("reference") or ""
            v = visitors.get(l.get("visitor_id") or "")
            if not ref and v:
                ref = v.get("reference") or ""
            if ref:
                want("leads", l, "architect_id", ref)
    for v in data["visitors"]:
        if not v.get("reference_id") and v.get("reference"):
            want("visitors", v, "reference_id", v["reference"])
    for p in data["projects"]:
        if not p.get("architect_id"):
            ref = (quotes.get(p.get("quote_id") or "") or sales.get(p.get("sale_id") or "") or {}).get("reference")
            if ref:
                want("projects", p, "architect_id", ref)

    for coll in ("leads", "visitors"):
        for r in data[coll]:
            if r.get("customer_id"):
                continue
            p = rel.norm_phone(r.get("phone"))
            hits = by_phone.get(p, []) if p else []
            why = ("no phone number" if not p else "phone shared by several customers" if len(hits) > 1
                   else "a customer card exists, not linked yet" if hits
                   else "no customer card yet" if coll == "leads" else "walk-in without a customer card (normal until "
                                                                         "they become a lead or buy)")
            cust_gaps[coll].append({"id": r["id"], "name": r.get("name", ""), "phone": r.get("phone", ""),
                                    "date": r.get("date", ""), "why": why})
    dupes = {}
    for l in data["leads"]:
        p = rel.norm_phone(l.get("phone"))
        if p:
            dupes.setdefault(p, []).append(l)
    return {"links": links, "unmatched": unmatched, "customer_gaps": cust_gaps,
            "duplicate_leads": [{"phone": p, "leads": [{"id": x["id"], "name": x.get("name", ""),
                                                        "date": x.get("date", "")} for x in v]}
                                for p, v in dupes.items() if len(v) > 1]}


def _summary(data: dict, plan: dict) -> dict:
    gaps = plan["customer_gaps"]
    count = lambda coll, why: sum(1 for g in gaps[coll] if g["why"] == why)
    links = plan["links"]
    return {
        "leads": {"total": len(data["leads"]),
                  "with_customer": len(data["leads"]) - len(gaps["leads"]),
                  "linkable_now": count("leads", "a customer card exists, not linked yet") +
                                  count("leads", "no customer card yet"),
                  "no_phone": count("leads", "no phone number"),
                  "shared_phone": count("leads", "phone shared by several customers"),
                  "with_architect": sum(1 for l in data["leads"] if l.get("architect_id")),
                  "architect_linkable": sum(1 for x in links if x["collection"] == "leads")},
        "visitors": {"total": len(data["visitors"]),
                     "with_customer": len(data["visitors"]) - len(gaps["visitors"]),
                     "linkable_now": count("visitors", "a customer card exists, not linked yet"),
                     "with_architect": sum(1 for v in data["visitors"] if v.get("reference_id")),
                     "architect_linkable": sum(1 for x in links if x["collection"] == "visitors")},
        "projects": {"total": len(data["projects"]),
                     "with_architect": sum(1 for p in data["projects"] if p.get("architect_id")),
                     "architect_linkable": sum(1 for x in links if x["collection"] == "projects")},
        "architects": len(data["architects"]),
        "duplicate_lead_phones": len(plan["duplicate_leads"]),
    }


async def report(db, user: dict) -> dict:
    data = await _load(db, user)
    plan = _plan(data)
    unmatched = sorted(({**u, "references": sorted(u["references"])[:5]} for u in plan["unmatched"].values()),
                       key=lambda u: -u["count"])
    return {"summary": _summary(data, plan),
            "architect_links": plan["links"][:SAMPLE],
            "unmatched_architects": unmatched[:SAMPLE],
            "lead_gaps": [g for g in plan["customer_gaps"]["leads"]][:SAMPLE],
            "visitor_gaps": [g for g in plan["customer_gaps"]["visitors"]
                             if g["why"] != "walk-in without a customer card (normal until they become a lead or buy)"
                             ][:SAMPLE],
            "duplicate_leads": plan["duplicate_leads"][:SAMPLE]}


async def link_architects(db, user: dict) -> dict:
    """Fill empty architect links where a reference names exactly one architect. Returns counts."""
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


async def fix(db, user: dict, create_architects: Optional[list] = None) -> dict:
    """Link what can be linked: customers (relations.backfill, Prospect cards for leads), then architects. Names in
    `create_architects` (from the report's "not in Architects" list) get an Architects card first, so their
    references link too."""
    created = 0
    wanted = [str(n or "").strip()[:80] for n in (create_architects or []) if str(n or "").strip()]
    if wanted:
        have = {ref_key(a.get("name")) for a in await db.architects.find(
            tenancy.scope({}, "architects", user), {"_id": 0, "name": 1}).to_list(100000)}
        for n in wanted[:200]:
            if ref_key(n) in have or not ref_key(n):
                continue
            doc = tenancy.stamp({"id": new_id(), "created_at": now_iso(), "name": n, "firm": "", "type": "Architect",
                                 "location": "", "phone": "", "email": "", "alternate_contacts": [], "visited": False,
                                 "remarks": "Added by Data check from walk-in / lead references",
                                 "division": "Furniture"}, "architects", user)
            await db.architects.insert_one(dict(doc))
            have.add(ref_key(n))
            created += 1
    customers = await rel.backfill(db, user)
    architects = await link_architects(db, user)
    return {"architects_created": created, "customer_links": customers, "architect_links": architects}
