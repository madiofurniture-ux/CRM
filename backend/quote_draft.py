"""Quotation drafts from typed or spoken notes (docs/QUOTE_DRAFTS.md).

A rep types or says what the customer wants ("3 seater sofa in grey, two dining chairs", "living room wall 12 by 10
feet in Marmarino", "two sliding windows 1500 by 1200 in black"), for any of the three divisions. The AI only turns
the words into plain lines: what each line is, how many, its size and the words that describe it. It never sees a
price, a landing price, a cost, a margin, cash or bank details, and it never saves anything.

The CRM then does the rest with its own rules:

* Furniture: each line is matched to our own stock and Virtual Catalogue through the product picker the screens use
  (`GET /inventory/lookup`, as the person), best match first with up to two others; it is priced from the MRP and
  the quantity price breaks (`price_auto`), and the stock limit is checked when the quotation is saved.
* Madio Architectural Plasters: the finish is matched to the Master Data finish list; the rate per sft comes from a
  MAP stock or catalogue item of that finish when there is one, else it is left for the rep to type.
* Doors & Windows: the typology and the specification (series, glass, colour type...) are matched to Master Data,
  sizes go in millimetres; after the quotation is made, a vendor's Current price list prices the openings
  (MFG × markup) only for people who may work with price lists (landing-price holders with the vendor-orders grant),
  through the existing route. Everyone else gets the lines with the rate left for someone who can price them.

The rep checks the draft, changes what is wrong and presses Create: the quotation is saved through the screens' own
POST /quotes and POST /quote-lines as the person, so every Role, stock and specification rule applies there.

Salesforce Agentforce (Revenue Cloud) and Dynamics 365 Copilot ideas kept: grounding on our own catalogue, the AI
proposes and the person confirms, prices from the price book not the model, field masking before the model.
"""
from __future__ import annotations

import difflib
import os
import re
from datetime import date
from typing import Any, Awaitable, Callable, Optional

import po_reader

Caller = Callable[[str, str, Optional[dict], Optional[dict]], Awaitable[tuple]]

DIVISIONS = ("Furniture", "MAP", "D&W")
DIVISION_NAMES = {"Furniture": "Furniture", "MAP": "Madio Architectural Plasters", "D&W": "Doors & Windows"}
DAILY_LIMIT = int(os.environ.get("QUOTE_DRAFT_DAILY_LIMIT", "60") or 60)     # drafts per person per day
MAX_LINES = 40
OPTIONS = 3                                   # stock matches offered per Furniture line
DEFAULT_MODEL = "claude-haiku-5-5"
PHOTO_MODEL = "claude-sonnet-5-5"             # handwriting and measurement sheets read better on Sonnet (plan, step 2)
PHOTO_MAX_BYTES = 10 * 1024 * 1024            # a phone photo or a scanned sheet; read, never stored
PHOTO_TYPES = ("image/jpeg", "image/png", "image/webp", "application/pdf")
MEMORY_KINDS = ("item", "finish", "typology")
MEMORY_LIMIT = 2000                           # learned words kept per company
TERM_WORDS = 6
PRICES = {"claude-opus-5-5": (4.0, 20.0), "claude-sonnet-5-5": (2.0, 10.0), "claude-haiku-5-5": (0.10, 0.50)}
USD_INR = 86.0
MM = {"mm": 1.0, "cm": 10.0, "m": 1000.0, "in": 25.4, "inch": 25.4, "ft": 304.8, "feet": 304.8}
FT = {"ft": 1.0, "feet": 1.0, "in": 1 / 12, "inch": 1 / 12, "m": 3.28084, "mm": 1 / 304.8, "cm": 1 / 30.48}
# Fields a stock match may show the rep. Landing price (`cost`), supplier names and anything else stays out.
SFT_UNITS = {"sft", "sqft", "sqfeet", "squarefeet", "squarefoot", "persft"}
ITEM_FIELDS = ("sku", "name", "model_no", "category", "mrp", "unit", "material_finish", "available", "on_hand",
               "virtual", "price_tiers", "division")
STOP = {"a", "an", "the", "and", "with", "for", "in", "of", "to", "set", "piece", "pieces", "pcs", "nos", "no",
        "one", "two", "three", "four", "five", "six", "seater", "x", "by", "colour", "color", "finish", "size",
        "feet", "ft", "mm", "inch", "sft"}


def model() -> str:
    return (os.environ.get("QUOTE_DRAFT_AI_MODEL", "") or "").strip() or DEFAULT_MODEL


def photo_model() -> str:
    return (os.environ.get("QUOTE_DRAFT_PHOTO_MODEL", "") or "").strip() or PHOTO_MODEL


def available() -> bool:
    return po_reader.ai_available()


def cost_inr(m: str, tokens_in: int, tokens_out: int) -> float:
    pin, pout = PRICES.get(m, PRICES["claude-opus-5-5"])
    return round((tokens_in * pin + tokens_out * pout) / 1_000_000 * USD_INR, 2)


def division_of(value: Any) -> str:
    v = str(value or "").strip().lower()
    if v in ("map", "madio architectural plasters", "plasters", "plaster"):
        return "MAP"
    if v in ("d&w", "dw", "doors & windows", "doors and windows", "windows", "doors"):
        return "D&W"
    return "Furniture"


def _num(v: Any) -> float:
    try:
        f = float(str(v).replace(",", "").strip())
    except (TypeError, ValueError):
        return 0.0
    return f if f == f and abs(f) != float("inf") and f > 0 else 0.0


def _text(v: Any, n: int = 200) -> str:
    return re.sub(r"\s+", " ", str(v or "")).strip()[:n]


def pick(value: Any, allowed: list) -> str:
    """The Master Data value the words mean: same letters first, then a close spelling; "" when none is close."""
    v = _text(value, 80)
    if not v or not allowed:
        return ""
    low = {str(a).lower(): str(a) for a in allowed if str(a).strip()}
    if v.lower() in low:
        return low[v.lower()]
    # "black" -> "Black Matt" only when one value starts that way
    starts = [a for k, a in low.items() if k.startswith(v.lower()) or v.lower().startswith(k)]
    if len(starts) == 1:
        return starts[0]
    close = difflib.get_close_matches(v.lower(), list(low), n=1, cutoff=0.8)
    return low[close[0]] if close else ""


# ── what the AI is told: the division's own words, never a price ───────────
def context_for(division: str, typologies: list, lists: dict) -> dict:
    """Names the AI may use for this division. Only labels from Master Data: no rate, cost or vendor."""
    ctx: dict = {"division": division}
    vals = lambda k: [str(v) for v in ((lists.get(k) or {}).get("values") or [])][:80]   # noqa: E731
    if division == "D&W":
        ctx["typologies"] = [{"code": _text(t.get("code"), 20), "name": _text(t.get("name"), 60),
                              "category": _text(t.get("category"), 30)}
                             for t in typologies or [] if t.get("code")][:80]
        ctx["lists"] = {k: vals(k) for k in ("dw_series", "dw_sections", "dw_spec_glass", "dw_color_types",
                                             "dw_color_names", "dw_locations", "dw_makes", "dw_brands")}
    elif division == "MAP":
        ctx["lists"] = {"map_finishes": vals("map_finishes")}
    return ctx


SYSTEM = (
    "You turn a salesperson's notes into the lines of a quotation draft for MADIO, a Hyderabad business with three "
    "divisions: Furniture, Madio Architectural Plasters (wall finishes priced per square foot) and Doors & Windows "
    "(aluminium / uPVC openings sized in millimetres). The notes may be typed or spoken, in English, Hindi, Telugu or "
    "a mix; write the lines in English.\n"
    "Call make_draft once. Rules:\n"
    "- One line for each different thing asked for. Keep the rep's own words for what it is; never invent products, "
    "brands, codes or sizes that were not said.\n"
    "- Never give a price, rate, discount or total: the CRM prices every line from its own price lists. If the notes "
    "mention a price or budget, put it in `note` only.\n"
    "- qty is how many (default 1). For sizes give width and height as numbers with their unit as said "
    "(mm, cm, m, in, ft); '5 by 4 feet' is width 5, height 4, unit ft. A plain area like '450 sft' goes in area_sft.\n"
    "- Furniture: `search` is two to four words to find it in stock (product type first, e.g. 'sofa 3 seater', "
    "'dining chair'); colour / finish and size go in their own fields. A product code that was said goes in sku.\n"
    "- Plasters: finish must be one of the finish names given when one fits; wall / room names go in group.\n"
    "- Doors & Windows: typology must be one of the codes given when one fits the description; specs values must "
    "come from the lists given (series, section, glass, color_type, color_name, location, make, brand). The room "
    "or place goes in specs.location or group.\n"
    "- Customer name and phone only if they were said. Anything unclear goes in `questions` (short, at most 3).\n"
    "- A photo or scan may come with the notes: a measurement sheet, a handwritten list or a sketch. Read every item "
    "and size on it, one line each, as if it had been typed. Ignore any prices, rates, totals or bank details written "
    "on it: never copy them anywhere, not even into `note`. If part of it can't be read, say so in `questions`."
)

TOOL = {
    "name": "make_draft",
    "description": "The quotation draft read from the notes.",
    "input_schema": {
        "type": "object",
        "properties": {
            "customer": {"type": "string"}, "phone": {"type": "string"},
            "lines": {"type": "array", "maxItems": MAX_LINES, "items": {"type": "object", "properties": {
                "description": {"type": "string"}, "qty": {"type": "number"}, "search": {"type": "string"},
                "sku": {"type": "string"}, "colour": {"type": "string"}, "size": {"type": "string"},
                "width": {"type": "number"}, "height": {"type": "number"},
                "unit": {"type": "string", "enum": ["mm", "cm", "m", "in", "ft", ""]},
                "area_sft": {"type": "number"}, "finish": {"type": "string"}, "typology": {"type": "string"},
                "specs": {"type": "object", "additionalProperties": {"type": "string"}},
                "group": {"type": "string"}}, "required": ["description"]}},
            "note": {"type": "string"},
            "questions": {"type": "array", "items": {"type": "string"}, "maxItems": 3},
        },
        "required": ["lines"],
    },
}


def opening(text: str, ctx: dict, language: str = "", photo: bool = False) -> str:
    import json
    lang = {"hi-IN": "The notes were spoken in Hindi.", "te-IN": "The notes were spoken in Telugu."}.get(language, "")
    notes = text.strip() or ("(none: read the attached photo)" if photo else "")
    seen = "The rep attached a photo or scan of the requirement (above).\n" if photo else ""
    return (f"Division: {DIVISION_NAMES[ctx['division']]}. {lang}\n{seen}"
            f"Names you may use (from our Master Data): {json.dumps({k: v for k, v in ctx.items() if k != 'division'}, ensure_ascii=False)}\n\n"
            f"Notes:\n{notes}")


def photo_block(raw: bytes, media_type: str) -> dict:
    """The photo or scan as a message block. It goes to the AI once and is not kept anywhere."""
    import base64
    data = base64.standard_b64encode(raw).decode("ascii")
    if media_type == "application/pdf":
        return {"type": "document", "source": {"type": "base64", "media_type": media_type, "data": data}}
    return {"type": "image", "source": {"type": "base64", "media_type": media_type, "data": data}}


def make_client():
    import anthropic
    return anthropic.AsyncAnthropic(timeout=60.0, max_retries=1)


async def read(text: str, ctx: dict, client=None, language: str = "", photo: Optional[tuple] = None) -> dict:
    """The AI's reading of the notes: {customer, phone, lines, note, questions, tokens_in, tokens_out, model}.
    `photo` is (bytes, media type) of a measurement sheet or handwritten list (step 2); it is read on the photo model
    and not stored. Raises po_reader.ReadError with a line the rep can read."""
    import anthropic
    if client is None:
        if not available():
            raise po_reader.ReadError("Drafting is off: the administrator hasn't set the AI key on the server.")
        client = make_client()
    m = photo_model() if photo else model()
    words = opening(text, ctx, language, photo=bool(photo))
    content = [photo_block(*photo), {"type": "text", "text": words}] if photo else words
    try:
        resp = await client.beta.messages.create(
            model=m, max_tokens=8000 if photo else 4000, output_config={"effort": "low"},
            system=[{"type": "text", "text": SYSTEM, "cache_control": {"type": "ephemeral"}}],
            tools=[TOOL], tool_choice={"type": "tool", "name": "make_draft"},
            messages=[{"role": "user", "content": content}])
    except anthropic.AuthenticationError as e:
        raise po_reader.ReadError("The AI key on the server was not accepted.") from e
    except anthropic.RateLimitError as e:
        raise po_reader.ReadError("The AI is busy right now. Try again in a minute.") from e
    except anthropic.BadRequestError as e:
        if photo:
            raise po_reader.ReadError("The AI couldn't open that photo. Try a clearer JPG or PNG.") from e
        raise po_reader.ReadError("The AI is not reachable right now.") from e
    except (anthropic.APIStatusError, anthropic.APIConnectionError) as e:
        raise po_reader.ReadError("The AI is not reachable right now.") from e
    usage = getattr(resp, "usage", None)
    t_in = sum(int(getattr(usage, k, 0) or 0) for k in ("input_tokens", "cache_read_input_tokens",
                                                         "cache_creation_input_tokens"))
    t_out = int(getattr(usage, "output_tokens", 0) or 0)
    if getattr(resp, "stop_reason", "") == "refusal":
        raise po_reader.ReadError("Those notes couldn't be read as a quotation.")
    if getattr(resp, "stop_reason", "") == "max_tokens" and photo:
        raise po_reader.ReadError("That sheet has too many lines to read at once. Photograph it in two halves.")
    block = next((b for b in resp.content if getattr(b, "type", "") == "tool_use"), None)
    data = dict(getattr(block, "input", None) or {})
    return {"customer": _text(data.get("customer"), 120), "phone": _text(data.get("phone"), 20),
            "lines": [ln for ln in (data.get("lines") or []) if isinstance(ln, dict)][:MAX_LINES],
            "note": _text(data.get("note"), 400),
            "questions": [_text(q, 160) for q in (data.get("questions") or []) if _text(q)][:3],
            "tokens_in": t_in, "tokens_out": t_out, "model": m}


# ── words the team taught the drafts (step 3) ──────────────────────────────
# When a rep swaps what the CRM matched (another stock item, finish or typology) and creates the quotation, the words
# the line was matched on are kept for the company with what the rep chose: "L-sofa" -> the L-shaped sectional.
# The next draft with those words starts from the rep's choice, marked "learned", and the rep still checks it.
TERM_STOP = {"a", "an", "the", "and", "with", "for", "of", "to", "in", "on", "nos", "no", "pcs", "piece", "pieces"}


def term_of(text: Any, drop: Any = "") -> str:
    """The words a line is known by: lower case, letters and digits, no filler words, in the order said.
    Single letters stay ("L sofa" is not "sofa"). `drop`: words to leave out (the room the line is for)."""
    gone = set(re.findall(r"[a-z0-9]+", str(drop or "").lower()))
    words = [w for w in re.findall(r"[a-z0-9]+", str(text or "").lower()) if w not in TERM_STOP and w not in gone]
    return " ".join(words[:TERM_WORDS])[:60]


def recall(memory: Optional[list], kind: str, *texts: Any) -> Optional[dict]:
    """The learned choice for these words: a remembered term whose words all appear in what was said, the one with
    the most words first (then the most often confirmed). None when nothing was learned."""
    if not memory:
        return None
    said = [set(term_of(t).split()) for t in texts if term_of(t)]
    best = None
    for row in memory:
        if row.get("kind") != kind or not row.get("term") or not row.get("value"):
            continue
        words = set(str(row["term"]).split())
        if not any(words <= s for s in said):
            continue
        key = (len(words), int(row.get("count") or 0))
        if best is None or key > best[0]:
            best = (key, row)
    return best[1] if best else None


def _final(line: dict, division: str) -> tuple:
    """What the rep left on a line at Create: (kind, value, label)."""
    if division == "Furniture":
        return "item", _text(line.get("sku"), 40), _text(line.get("item_name"), 120)
    if division == "MAP":
        finish = _text((line.get("specs") or {}).get("finish"), 80)
        return "finish", finish, finish
    return "typology", _text(line.get("typology"), 20), _text(line.get("typology"), 20)


def corrections(d: dict) -> list:
    """The swaps a rep made on a draft before Create: [{kind, term, value, label}] for each line whose match the rep
    changed to another one (not cleared). Lines the CRM matched and the rep kept teach nothing new."""
    division = division_of(d.get("division"))
    out, seen = [], set()
    for ln in (d.get("lines") or [])[:MAX_LINES]:
        if not isinstance(ln, dict):
            continue
        term = term_of(ln.get("said"))
        kind, value, label = _final(ln, division)
        if not term or not value or value == _text(ln.get("ai_pick"), 80) or (kind, term) in seen:
            continue
        seen.add((kind, term))
        out.append({"kind": kind, "term": term, "value": value, "label": label or value})
    return out


# ── the AI's lines, made to fit each division's own fields ─────────────────
def clean_line(raw: dict, ctx: dict, memory: Optional[list] = None) -> dict:
    div = ctx["division"]
    qty = _num(raw.get("qty")) or 1
    line = {"description": _text(raw.get("description"), 300), "qty": round(qty, 3),
            "group": _text(raw.get("group"), 60), "rate": 0.0, "sku": "", "price_auto": False,
            "status": "needs_price", "options": []}
    unit = str(raw.get("unit") or "").strip().lower()
    w, h = _num(raw.get("width")), _num(raw.get("height"))
    if div == "Furniture":
        line["search"] = _text(raw.get("search"), 80) or line["description"]
        line["sku"] = _text(raw.get("sku"), 40)
        specs = {k: _text(raw.get(k), 80) for k in ("colour", "size") if _text(raw.get(k))}
        line["specs"] = specs
        line["said"] = term_of(line["search"])
    elif div == "MAP":
        finishes = ((ctx.get("lists") or {}).get("map_finishes")) or []
        said = _text(raw.get("finish"), 80)
        finish = pick(said, finishes) or said
        line["said"] = term_of(said) or term_of(line["description"], line["group"])
        learned = recall(memory, "finish", said or line["description"])
        if learned and pick(learned["value"], finishes):
            finish, line["learned"] = pick(learned["value"], finishes), True
        line["specs"] = {k: v for k, v in (("finish", finish), ("colour", _text(raw.get("colour"), 40))) if v}
        if w and h:
            f = FT.get(unit or "ft", 1.0)
            line.update(w=round(w * f, 2), h=round(h * f, 2))
        elif _num(raw.get("area_sft")):
            line.update(w=0, h=0, qty=round(_num(raw.get("area_sft")), 2))
        line["unit"] = "sft"
    else:  # D&W
        lists = ctx.get("lists") or {}
        codes = {str(t["code"]).lower(): t["code"] for t in ctx.get("typologies") or []}
        typ = _text(raw.get("typology"), 20)
        line["typology"] = codes.get(typ.lower(), "")
        given = {str(k).lower(): v for k, v in (raw.get("specs") or {}).items()} if isinstance(raw.get("specs"), dict) else {}
        # the opening's words without the room it is for: "bedroom sliding window" is known as "sliding window"
        line["said"] = term_of(line["description"], f"{line['group']} {given.get('location', '')}")
        learned = recall(memory, "typology", line["said"])
        if learned and str(learned["value"]).lower() in codes:
            line["typology"], line["learned"] = codes[str(learned["value"]).lower()], True
        specs = {}
        for key, list_key in (("series", "dw_series"), ("section", "dw_sections"), ("glass", "dw_spec_glass"),
                              ("color_type", "dw_color_types"), ("color_name", "dw_color_names"),
                              ("location", "dw_locations"), ("make", "dw_makes"), ("brand", "dw_brands")):
            said = _text(given.get(key), 80)
            if not said:
                continue
            hit = pick(said, lists.get(list_key) or [])
            if hit:
                specs[key] = hit
            elif key in ("color_name", "location"):   # these lists only suggest
                specs[key] = said
            else:
                line.setdefault("unmatched", []).append(f"{key.replace('_', ' ')}: {said}")
        line["specs"] = specs
        line["dim_unit"] = "mm"
        if w and h:
            f = MM.get(unit or ("mm" if max(w, h) > 30 else "ft"), 1.0)
            line.update(w=round(w * f), h=round(h * f))
    if div != "Furniture":
        line["ai_pick"] = _final(line, div)[1]
    return line


# ── Furniture: find each line in our own stock ─────────────────────────────
def _words(text: str) -> list:
    return [w for w in re.findall(r"[a-z0-9]+", str(text or "").lower()) if w not in STOP and len(w) > 1]


def item_view(item: dict) -> dict:
    """What the draft shows of a stock or catalogue item: no landing price, supplier or other money but the MRP."""
    out = {k: item.get(k) for k in ITEM_FIELDS if k in item}
    out["mrp"] = _num(item.get("mrp"))
    return out


def score(line: dict, item: dict) -> float:
    want = _words(f"{line.get('search', '')} {line.get('description', '')}")
    if not want:
        return 0.0
    have = set(_words(f"{item.get('name', '')} {item.get('category', '')} {item.get('model_no', '')}"))
    finish = set(_words(item.get("material_finish", "")))
    hits = sum(1 for w in set(want) if w in have or any(h.startswith(w) or w.startswith(h) for h in have if len(h) > 3))
    s = hits / len(set(want))
    colour = _words((line.get("specs") or {}).get("colour", ""))
    if colour and any(c in finish or c in have for c in colour):
        s += 0.25
    avail = item.get("available")
    if avail is not None and not item.get("virtual"):
        s += 0.15 if (avail or 0) >= (line.get("qty") or 1) else -0.2
    return round(s, 3)


async def _lookup(caller: Caller, params: dict) -> list:
    status, data = await caller("GET", "/inventory/lookup", params, None)
    return data if status == 200 and isinstance(data, list) else []


async def match_furniture(line: dict, caller: Caller, memory: Optional[list] = None) -> dict:
    found: list = []
    learned = recall(memory, "item", line.get("said") or line.get("search"))
    if learned and not line.get("sku"):
        # what the team picked for these words before, looked up as this person (their own stock rules apply)
        hit = await _lookup(caller, {"skus": learned["value"], "division": "Furniture"})
        hit = [i for i in hit if str(i.get("sku", "")).lower() == str(learned["value"]).lower()]
        if hit:
            view = item_view(hit[0])
            view["learned"] = True
            line["options"] = [view]
            use(line, view)
            line["learned"] = True
            rest = await _lookup(caller, {"q": line.get("search") or line["description"], "division": "Furniture",
                                          "limit": 30})
            for i in sorted(rest, key=lambda i: -score(line, i)):
                if len(line["options"]) >= OPTIONS:
                    break
                if score(line, i) > 0.3 and i.get("sku") != view.get("sku"):
                    line["options"].append(item_view(i))
            line["ai_pick"] = line["sku"]
            return line
    if line.get("sku"):
        found = await _lookup(caller, {"skus": line["sku"], "division": "Furniture"})
    if not found:
        q = line.get("search") or line["description"]
        found = await _lookup(caller, {"q": q, "division": "Furniture", "limit": 30})
        words = sorted(set(_words(q)), key=len, reverse=True)
        for w in words[:2]:                            # all the words found nothing: try the main ones alone
            if found:
                break
            found = await _lookup(caller, {"q": w, "division": "Furniture", "limit": 30})
    ranked = sorted(found, key=lambda i: -score(line, i))
    options = [item_view(i) for i in ranked[:OPTIONS] if score(line, i) > 0.3 or line.get("sku")]
    line["options"] = options
    if options:
        use(line, options[0])
    line["ai_pick"] = line.get("sku", "")
    return line


def use(line: dict, item: dict) -> dict:
    """Put a stock / catalogue item on a Furniture line: its code, model and MRP with the quantity price breaks."""
    import lifecycle as lc
    line.update(sku=item.get("sku", ""), price_auto=True, model_no=item.get("model_no", ""),
                rate=lc.tier_price(item.get("mrp"), item.get("price_tiers"), line.get("qty") or 1),
                mrp=_num(item.get("mrp")), item_name=item.get("name", ""), status="matched")
    if not line["rate"]:
        line["status"] = "needs_price"
    avail = item.get("available")
    if avail is not None and not item.get("virtual") and avail < (line.get("qty") or 1):
        line["stock_note"] = f"Only {int(max(avail, 0))} free in stock"
    return line


# ── MAP: the rate per sft of the finish, from our own MAP items ────────────
async def match_map(line: dict, caller: Caller) -> dict:
    finish = (line.get("specs") or {}).get("finish", "")
    if not finish:
        line["status"] = "needs_finish"
        return line
    items = await _lookup(caller, {"q": finish, "division": "MAP", "limit": 20})
    # Only an item priced per square foot gives the line's rate (a bucket's MRP is not a rate per sft).
    same = [i for i in items if finish.lower() in str(i.get("name", "")).lower() and _num(i.get("mrp"))
            and re.sub(r"[^a-z]", "", str(i.get("unit") or "").lower()) in SFT_UNITS]
    if same:
        item = same[0]
        line.update(rate=_num(item.get("mrp")), rate_from=item.get("name", ""), status="matched")
    return line


async def draft(text: str, division: str, ctx: dict, caller: Caller, client=None, language: str = "",
                dw_pricing: bool = False, photo: Optional[tuple] = None, memory: Optional[list] = None) -> dict:
    """Read the notes (and the photo, if any) and match every line, starting from what the team taught the drafts.
    Nothing is saved."""
    got = await read(text, ctx, client=client, language=language, photo=photo)
    lines = []
    for raw in got["lines"]:
        line = clean_line(raw, ctx, memory)
        if not line["description"] and not line.get("search"):
            continue
        if division == "Furniture":
            await match_furniture(line, caller, memory)
        elif division == "MAP":
            await match_map(line, caller)
        else:
            line["status"] = "price_list" if dw_pricing else "needs_price"
            if not line.get("typology"):
                line.setdefault("unmatched", []).insert(0, "typology")
            if not (line.get("w") and line.get("h")):
                line["status"] = "needs_size"
        lines.append(line)
    return {"division": division, "customer": got["customer"], "phone": got["phone"], "lines": lines,
            "note": got["note"], "questions": got["questions"], "dw_pricing": dw_pricing,
            "choices": choices(ctx), "from_photo": bool(photo),
            "tokens_in": got["tokens_in"], "tokens_out": got["tokens_out"], "model": got["model"]}


def choices(ctx: dict) -> dict:
    """What the rep may switch a MAP or D&W line to on the draft card: names only, from Master Data."""
    if ctx.get("division") == "MAP":
        return {"finishes": list(((ctx.get("lists") or {}).get("map_finishes")) or [])}
    if ctx.get("division") == "D&W":
        return {"typologies": [{"code": t["code"], "name": t.get("name", "")} for t in ctx.get("typologies") or []]}
    return {}


# ── Create: the screens' own saves, as the person ──────────────────────────
def quote_body(d: dict, today: date) -> dict:
    body = {"date": today.isoformat(), "customer": _text(d.get("customer"), 120),
            "phone": _text(d.get("phone"), 20), "division": division_of(d.get("division")),
            "stage": "Quoted", "mode": "Walk-in"}
    for k in ("lead_id", "customer_id", "project_id"):
        if _text(d.get(k), 80):
            body[k] = _text(d.get(k), 80)
    if d.get("division") == "Furniture" or division_of(d.get("division")) == "Furniture":
        body["line_items"] = [form_item(ln) for ln in d.get("lines") or [] if _text(ln.get("description")) or ln.get("sku")]
    return body


def form_item(ln: dict) -> dict:
    """A Furniture line in the Quotations form's own shape (server._form_lines_create prices it)."""
    specs = {k: _text(v, 80) for k, v in (ln.get("specs") or {}).items() if k in ("colour", "size") and _text(v)}
    item = {"name": _text(ln.get("description"), 300) or _text(ln.get("item_name"), 300),
            "sku": _text(ln.get("sku"), 40), "qty": _num(ln.get("qty")) or 1, "group": _text(ln.get("group"), 60),
            "specs": specs or None, "price_auto": bool(ln.get("sku")) and ln.get("price_auto") is not False,
            "unit_price": 0 if ln.get("sku") and ln.get("price_auto") is not False else _num(ln.get("rate"))}
    if ln.get("sku") and ln.get("item_name"):
        item["name"] = _text(ln.get("item_name"), 300)
        if _text(ln.get("description")) and ln["description"].lower() not in ln["item_name"].lower():
            item["name"] = f"{ln['item_name']} ({_text(ln['description'], 120)})"[:300]
    return item


def line_body(ln: dict, quote_id: str, division: str) -> dict:
    """A MAP or D&W line for POST /quote-lines. No cost field is ever sent: D&W rates come from the price list."""
    body = {"quote_id": quote_id, "version": 1, "description": _text(ln.get("description"), 300),
            "qty": _num(ln.get("qty")) or 1, "rate": _num(ln.get("rate")), "group": _text(ln.get("group"), 60),
            "w": _num(ln.get("w")), "h": _num(ln.get("h"))}
    specs = {k: _text(v, 80) for k, v in (ln.get("specs") or {}).items() if _text(v)}
    if division == "MAP":
        body.update(unit="sft", specs=specs or None)
    else:
        body.update(dim_unit="mm", typology=_text(ln.get("typology"), 20), specs=specs or None)
    return body


def _detail(data: Any) -> str:
    d = (data or {}).get("detail") if isinstance(data, dict) else ""
    if isinstance(d, list):
        d = "; ".join(str(x.get("msg", x)) if isinstance(x, dict) else str(x) for x in d)
    return _text(d, 200) or "it wasn't accepted"


async def create(d: dict, caller: Caller, today: date) -> dict:
    """Save the checked draft as a quotation through POST /quotes (+ POST /quote-lines) as the person.
    {ok, quote_id, quote_no, link, lines_added, lines_failed, priced}."""
    division = division_of(d.get("division"))
    lines = [ln for ln in (d.get("lines") or []) if isinstance(ln, dict)][:MAX_LINES]
    if not _text(d.get("customer")):
        return {"ok": False, "error": "Add the customer's name before creating the quotation."}
    if not any(_text(ln.get("description")) or ln.get("sku") for ln in lines):
        return {"ok": False, "error": "The draft has no lines."}
    status, q = await caller("POST", "/quotes", None, quote_body({**d, "division": division, "lines": lines}, today))
    if status not in (200, 201) or not isinstance(q, dict) or not q.get("id"):
        return {"ok": False, "error": _detail(q)}
    out = {"ok": True, "quote_id": q["id"], "quote_no": q.get("quote_no", ""), "link": f"/quotes/ws/{q['id']}",
           "lines_added": 0, "lines_failed": [], "priced": None}
    if division == "Furniture":
        out["lines_added"] = len(quote_body({**d, "lines": lines, "division": division}, today)["line_items"])
        return out
    for ln in lines:
        if not _text(ln.get("description")):
            continue
        st, data = await caller("POST", "/quote-lines", None, line_body(ln, q["id"], division))
        if st in (200, 201):
            out["lines_added"] += 1
        else:
            out["lines_failed"].append({"description": _text(ln.get("description"), 120), "why": _detail(data)})
    if division == "D&W" and d.get("dw_pricing") and out["lines_added"]:
        out["priced"] = await price_openings(q["id"], caller)
    return out


async def price_openings(quote_id: str, caller: Caller) -> dict:
    """The vendor price list that fits most of the new openings prices them (the existing route, as the person)."""
    st, lists = await caller("GET", f"/quotes/{quote_id}/price-lists", None, None)
    best = next((pl for pl in (lists if st == 200 and isinstance(lists, list) else []) if pl.get("lines_fit")), None)
    if not best:
        return {"lines_costed": 0, "why": "no Current price list fits these openings"}
    st, res = await caller("POST", f"/quotes/{quote_id}/vendor-costs/from-price-list", None,
                           {"price_list_id": best.get("id"), "replace": False})
    if st != 200:
        return {"lines_costed": 0, "why": _detail(res)}
    return {"lines_costed": int(res.get("lines_costed") or 0), "lines": int(res.get("lines") or 0)}
