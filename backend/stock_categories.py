"""Stock categories (docs/STOCK_CATEGORIES.md): a standard set per division and a suggestion for an item from its name.

The go-live load took a furniture item's category from the sheet's "Model no" column, and only when that text had no
digit, so most items carried no category or a model name in its place; the Inventory filter then listed whatever was
typed. `suggest` reads the item's own name ("L SHAPE SOFA 3 STR", "DINING CHAIR CH763") and `needs_review` says which
items to look at. Pure: no db, no FastAPI. The first rule that matches wins, so the specific ones come first.
"""
from __future__ import annotations

import re
from typing import Iterable

MAP_CATEGORY = "MAP texture & paint"
DW_CATEGORY = "Doors & Windows"

# (category, pattern on the lower-cased name). Order matters: "dining chair" before "chair", "coffee table" before "table".
_RULES = [
    ("Lighting", r"\blamps?\b|\blights?\b|\blighting|\bchandelier|\bpendant|\bsconce"),
    ("Mattresses", r"\bmattress"),
    ("Recliners", r"\brecliner"),
    ("Sofas", r"\bconsole\b.*(?:cup\s*holder|charger)|\bsofa|\bcouch|\bsectional|\bsettee|\bloveseat|\bdivan|\bdiwan|\bdaybed"),
    ("Side Tables", r"\bbed\s*side|\bnight\s*stand"),
    ("Beds", r"\bbeds?\b|\bcot\b|\bbunk\b|\bheadboard"),
    ("Wardrobes", r"\bwardrobe|\balmirah|\bcloset"),
    ("Dining Chairs", r"\bdin+ing\s+chairs?\b"),
    ("Dining Tables", r"\bdin+ing\b"),
    ("Bar Units & Stools", r"\bbar\b|\bstool"),
    ("Office Furniture", r"\boffice\b|\bworkstation|\bexecutive\b|\bconference\b"),
    ("Study Tables & Desks", r"\bstudy\b|\bdesk\b|\bwriting table"),
    ("Coffee Tables", r"\bcoffee\b|\bcent(?:er|re)\s+table|\bcocktail table|\bnest(?:ing|ed)? tables?"),
    ("Side Tables", r"\bside\s+table|\bend\s+table|\bcorner\s+table|\bbed\s*side|\bnight\s*stand|\blamp table"),
    ("Console Tables", r"\bconsole"),
    ("TV Units", r"\btv\b|\bt\.v\b|\bmedia unit|\bentertainment unit"),
    ("Dressers & Mirrors", r"\bdress(?:er|ing)|\bmirror|\bvanity"),
    ("Cabinets & Storage", r"\bcabinet|\bsideboard|\bcrockery|\bchest\b|\bdrawer|\bshoe\s*rack|\bbook\s*(?:shelf|case)|"
                           r"\bshel(?:f|ves|ving)|\brack\b|\bstorage|\bcupboard|\bbuffet|\btrolley"),
    ("Benches & Ottomans", r"\bbench|\bottoman|\bpou(?:f|ffe)\b|\bfoot\s*(?:stool|rest)"),
    ("Outdoor", r"\boutdoor|\bgarden\b|\bpatio|\bswing\b|\bhammock|\bumbrella"),
    ("Chairs", r"\bchairs?\b|\barm\s*chair|\brocker\b|\brocking"),
    ("Tables", r"\btables?\b"),
    ("Rugs & Carpets", r"\brugs?\b|\bcarpet|\bdhurrie|\bdurrie"),
    ("Decor & Accessories", r"\bvase|\bplanter|\bplant\b|\bficus|\bpalm\b|\bbonsai|\bfountain|\bsculpture|\bstatue|\bfigurine|"
                            r"\bartwork|\bpainting|\bwall art|\bframe\b|\bclock|\bcushion|\bpillow|\bthrow\b|\bcandle|"
                            r"\bbowl\b|\btray\b|\bpot\b|\bflowers?\b|\bartificial|\bdecor|\baccessor|\bshowpiece|\burn\b"),
]
_COMPILED = [(c, re.compile(p)) for c, p in _RULES]
FURNITURE = list(dict.fromkeys(c for c, _ in _RULES))

# A company's own names are kept. For each standard category: the names a company may already use for it, most
# specific first. An item filed under any of them is in the right place, and a suggestion uses the company's own name
# when it has one ("Sofa Sets" stays "Sofa Sets"; it is not renamed "Sofas").
_ALIASES = {
    "Sofas": ["sofas", "sofa", "sofa sets", "sofa set", "couches", "living"],
    "Recliners": ["recliners", "recliner", "sofa sets", "sofa set", "sofas"],
    "Beds": ["beds", "bed", "bedroom", "bed room"],
    "Mattresses": ["mattresses", "mattress", "beds", "bedroom"],
    "Wardrobes": ["wardrobes", "wardrobe", "bedroom", "storage", "cabinets & storage"],
    "Dining Tables": ["dining tables", "dining table", "dining", "dining sets", "tables"],
    "Dining Chairs": ["dining chairs", "dining chair", "dining", "dining sets", "chairs"],
    "Chairs": ["chairs", "chair", "accent chairs", "lounge chairs", "seating", "dining chairs", "dining", "office furniture"],
    "Bar Units & Stools": ["bar units & stools", "bar", "bar stools", "stools", "chairs"],
    "Office Furniture": ["office furniture", "office"],
    "Study Tables & Desks": ["study tables & desks", "study tables", "study", "desks", "tables", "office furniture", "office"],
    "Coffee Tables": ["coffee tables", "coffee table", "center tables", "centre tables", "tables"],
    "Side Tables": ["side tables", "side table", "end tables", "bedside tables", "tables"],
    "Console Tables": ["console tables", "consoles", "console", "tables"],
    "Tables": ["tables", "table", "side tables", "coffee tables", "center tables", "centre tables", "console tables",
               "dining tables", "dining", "study tables & desks", "office furniture"],
    "TV Units": ["tv units", "tv unit", "tv", "cabinets & storage", "cabinets", "storage"],
    "Dressers & Mirrors": ["dressers & mirrors", "dressers", "mirrors", "mirror", "bedroom", "decor"],
    "Cabinets & Storage": ["cabinets & storage", "cabinets", "cabinet", "storage", "sideboards"],
    "Benches & Ottomans": ["benches & ottomans", "benches", "ottomans", "poufs", "pouffes", "seating", "chairs"],
    "Outdoor": ["outdoor", "outdoor furniture", "garden"],
    "Lighting": ["lighting", "lights", "light", "lamps"],
    "Rugs & Carpets": ["rugs & carpets", "rugs", "carpets", "carpet"],
    "Decor & Accessories": ["decor & accessories", "decor", "accessories", "artifacts", "artefacts", "artificial plants",
                            "plants", "flowers", "pots", "planters", "vases", "photo frames", "frames", "wall art", "art",
                            "paintings", "clocks", "cushions", "home decor"],
}
STANDARD = [*sorted(FURNITURE), MAP_CATEGORY, DW_CATEGORY]

_MAP = re.compile(r"\bmarmarino|\bcimento|\boy?e?ster\b|\bstucco|\btexture|\bprimer|\bpaint|\bputty|\btint|\bst[ae]inn?er|"
                  r"\bpearl polo|\bdecor matt|\bmatt\s*dec+or|\bsilcol|\bmarbre|\bpatina|\bterra\b|\blime\s*(?:wash|base)|"
                  r"\btrowel|\bstencil")
_DW = re.compile(r"\bdoors?\b|\bwindows?\b|\bupvc|\baluminium|\bglazing|\bshutter|\bsliding\b.*\b(?:door|window)")


def suggest(name: str, division: str = "") -> str:
    """The standard category an item's name points to, or "" when nothing in the name says."""
    text = re.sub(r"[^a-z0-9. ]+", " ", str(name or "").lower())
    text = re.sub(r"\s+", " ", text).strip()
    if not text:
        return ""
    div = str(division or "").strip().lower()
    if div == "map":
        return MAP_CATEGORY
    if div in ("d&w", "doors & windows", "mdw"):
        return DW_CATEGORY
    for category, pattern in _COMPILED:
        if pattern.search(text):
            return category
    if _MAP.search(text):
        return MAP_CATEGORY
    if _DW.search(text):
        return DW_CATEGORY
    return ""


def _key(value) -> str:
    return re.sub(r"[^a-z0-9]", "", str(value or "").lower())


def acceptable(category: str, suggested: str) -> bool:
    """Is an item whose name suggests `suggested` rightly filed under `category`?"""
    if not suggested:
        return True
    names = {_key(suggested), *(_key(a) for a in _ALIASES.get(suggested, []))}
    return _key(category) in names


def own_name(suggested: str, in_use: dict) -> str:
    """The company's own category for a standard one: its exact name if it has it, else the alias most of its stock
    is under (most specific first on a tie), else the standard name. `in_use` is {category: number of items}."""
    if not suggested:
        return ""
    by_key = {_key(c): c for c in in_use}
    if _key(suggested) in by_key:
        return by_key[_key(suggested)]
    best, best_n = "", 0
    for alias in _ALIASES.get(suggested, [])[:4]:          # only the close names: "tables" is no home for a new sofa
        c = by_key.get(_key(alias))
        if c and in_use.get(c, 0) > best_n:
            best, best_n = c, in_use[c]
    return best or suggested


def needs_review(item: dict, known: Iterable[str], suggested: str = "") -> str:
    """Why an item's category wants a look ("" when it is fine): it has none, it is the item's own model number
    (the go-live load's doing), its name says it belongs elsewhere (a bed filed under Sofa Sets), or it is not one
    of the company's categories."""
    category = str(item.get("category") or "").strip()
    if not category:
        return "no category"
    if _key(category) == _key(item.get("model_no")) and _key(category) not in {_key(c) for c in STANDARD}:
        return "model name used as the category"
    if suggested and not acceptable(category, suggested):
        return f"the name reads as {suggested}"
    if _key(category) not in {_key(c) for c in known}:
        return "not in the category list"
    return ""


NEIGHBOUR_MIN = 3          # a vendor's stock says something only once a few of its items are filed
NEIGHBOUR_SHARE = 0.6      # ... and most of them agree


def _neighbours(items: list) -> dict:
    """{vendor key: the category most of that vendor's filed stock is under}, where it is a clear majority.
    A category that is the item's own model number is nobody's home and is not counted."""
    tally: dict = {}
    for it in items:
        cat = str(it.get("category") or "").strip()
        vendor = str(it.get("vendor_id") or it.get("vendor_code") or "").strip()
        if not cat or not vendor or _key(cat) == _key(it.get("model_no")):
            continue
        tally.setdefault(vendor, {})
        tally[vendor][cat] = tally[vendor].get(cat, 0) + 1
    out = {}
    for vendor, cats in tally.items():
        total = sum(cats.values())
        cat, n = max(cats.items(), key=lambda kv: (kv[1], kv[0]))
        if total >= NEIGHBOUR_MIN and n / total >= NEIGHBOUR_SHARE:
            out[vendor] = cat
    return out


def review(items: list, known: Iterable[str]) -> list:
    """One row per item that wants a look, with a category to move it to, in the company's own words: the one its
    name reads as, else (for an item with none) the one most of the same vendor's stock is under (`basis`
    "name" / "vendor"). An item whose suggestion is the category it already has is not listed: there is nothing
    to change, and listing it again after every run made the fix look as if it had done nothing."""
    known = list(known)
    in_use: dict = {}
    for it in items:
        c = str(it.get("category") or "").strip()
        if c:
            in_use[c] = in_use.get(c, 0) + 1
    neighbours = _neighbours(items)
    rows = []
    for it in items:
        std = suggest(it.get("name", ""), it.get("division", ""))
        why = needs_review(it, known, std)
        if not why:
            continue
        category = str(it.get("category") or "").strip()
        suggested, basis = own_name(std, in_use), "name" if std else ""
        if not suggested and not category:
            suggested = neighbours.get(str(it.get("vendor_id") or it.get("vendor_code") or "").strip(), "")
            basis = "vendor" if suggested else ""
        if category and suggested and _key(suggested) == _key(category):
            if _key(category) in {_key(c) for c in known}:
                continue                         # already where its name says: nothing to change
            suggested, basis = "", ""
        rows.append({"id": it.get("id"), "sku": it.get("sku", ""), "name": it.get("name", ""),
                     "model_no": it.get("model_no", ""), "division": it.get("division", ""),
                     "category": category, "why": why, "suggested": suggested, "basis": basis})
    return rows


def clean_name(value) -> str:
    """A category as it is stored: single spaces, at most 80 characters."""
    return re.sub(r"\s+", " ", str(value or "")).strip()[:80]


# ---------- Categories per division, added where stock is added (docs/STOCK_CATEGORIES.md "Adding a category") ----------
# Settings key "stock_categories": {"by_division": {division key: [names]}}. A division with no saved list offers the
# categories its stock already uses plus the standard ones for it; the first category added there saves that list.
_DW_NAMES = {"d&w", "dw", "mdw", "doors & windows", "doors and windows", "doors&windows"}
_MAP_NAMES = {"map", "madio architectural plasters", "madio architectural cluster", "premium architectural plasters"}


def division_key(division) -> str:
    """One key per division however it is spelt on a record: "" (not set), "map", "d&w", else the name lower-cased."""
    d = re.sub(r"\s+", " ", str(division or "")).strip().lower()
    if not d:
        return ""
    if d in _DW_NAMES:
        return "d&w"
    if d in _MAP_NAMES:
        return "map"
    return d


def starter(division) -> list:
    """The standard categories a division starts with: MAP and D&W one each, every other division the furniture set."""
    key = division_key(division)
    if key == "map":
        return [MAP_CATEGORY]
    if key == "d&w":
        return [DW_CATEGORY]
    return sorted(FURNITURE)


def merged(*lists: Iterable) -> list:
    """The names of every list once (first spelling wins), sorted as a person reads them."""
    seen, out = set(), []
    for values in lists:
        for v in values or []:
            name = clean_name(v)
            if name and name.lower() not in seen:
                seen.add(name.lower())
                out.append(name)
    return sorted(out, key=str.lower)


def for_division(saved: dict, division, in_use: Iterable[str], company: Iterable[str] = ()) -> list:
    """The categories offered for a division's stock. `saved` is by_division, `in_use` the categories its items carry
    now (always offered, so editing an item never loses its category), `company` the Master Data list (offered when
    no division is chosen)."""
    key = division_key(division)
    if not key:
        return merged(company, in_use, *(saved or {}).values())
    own = (saved or {}).get(key)
    return merged(own if own is not None else starter(division), in_use)


def add(saved: dict, division, name: str, in_use: Iterable[str]) -> tuple:
    """(by_division after adding `name` to the division's list, the spelling kept). A name already on the list (any
    case) keeps that spelling; the list is started from what the division offers today, so nothing on it goes away."""
    name = clean_name(name)
    key = division_key(division) or "furniture"
    saved = {k: list(v) for k, v in (saved or {}).items()}
    current = saved.get(key)
    if current is None:
        current = merged(starter(division or "Furniture"), in_use)
    spelling = next((v for v in [*current, *STANDARD] if v.lower() == name.lower()), name)
    saved[key] = merged(current, [spelling])
    return saved, spelling


def all_names(saved: dict) -> list:
    """Every category on any division's list: each is a category the company chose, so a save may use it."""
    return merged(*(saved or {}).values())


def manage_rows(saved: dict, division, items: Iterable[dict]) -> dict:
    """What a division's category manager shows: every category on its list or carried by its stock, with how many of
    the division's items carry it (spellings that differ only in case count together, under the list's spelling), and
    how many of its items have none. `items` are the division's items ({category})."""
    key = division_key(division) or "furniture"
    own = (saved or {}).get(key)
    listed = list(own) if own is not None else starter(division or "Furniture")   # what the form offers today
    counts: dict = {}
    spell: dict = {}
    none = 0
    for it in items:
        c = clean_name(it.get("category"))
        if not c:
            none += 1
            continue
        k = c.lower()
        counts[k] = counts.get(k, 0) + 1
        spell.setdefault(k, c)
    for v in listed:
        spell[v.lower()] = v                       # the list's spelling wins
    rows = [{"name": spell[k], "items": counts.get(k, 0), "on_list": any(v.lower() == k for v in listed)}
            for k in spell]
    rows.sort(key=lambda r: r["name"].lower())
    return {"division": key, "rows": rows, "no_category": none}


def rename(saved: dict, division, old: str, new: str, in_use: Iterable[str]) -> tuple:
    """(by_division after `old` is renamed to `new` on the division's list, the spelling kept for `new`). Renaming onto
    a category that is already there merges the two. The list starts from what the division offers today."""
    key = division_key(division) or "furniture"
    saved = {k: list(v) for k, v in (saved or {}).items()}
    current = saved.get(key)
    if current is None:
        current = merged(starter(division or "Furniture"), in_use)
    new = clean_name(new)
    spelling = next((v for v in [*current, *STANDARD] if v.lower() == new.lower()), new)
    kept = [v for v in current if v.lower() != clean_name(old).lower()]
    saved[key] = merged(kept, [spelling])
    return saved, spelling


def remove(saved: dict, division, name: str, in_use: Iterable[str]) -> dict:
    """by_division without `name` on the division's list (the caller checks no item carries it)."""
    key = division_key(division) or "furniture"
    saved = {k: list(v) for k, v in (saved or {}).items()}
    current = saved.get(key)
    if current is None:
        current = merged(starter(division or "Furniture"), in_use)
    saved[key] = [v for v in current if v.lower() != clean_name(name).lower()]
    return saved
