"""WhatsApp Business tools on Meta's Cloud API (docs/WHATSAPP.md "Templates, broadcasts and auto-replies").

Pure: no DB, no FastAPI, no network. server.py's "WhatsApp campaigns" block reads and writes the records; this module
holds the rules:

- Meta-approved template messages: reading Meta's template list, checking a new one before it is submitted, counting
  its {{1}} {{2}} … fields, and building the Cloud API "template" message and the text the CRM keeps of it.
- Broadcasts: who a broadcast goes to (numbers checked, repeats and opted-out people dropped), what each field of the
  template is filled with per person, and the delivery / read / reply figures.
- Opt-out: STOP / START words.
- Auto-replies: welcome, keyword and away messages, business hours, and how often one may fire per conversation.
- Click-to-WhatsApp ads: the ad a conversation came from (Meta's `referral` on the first message).
"""
from __future__ import annotations

import re
from datetime import datetime, timedelta, timezone
from typing import Any, Iterable

import wa_compose as wac
import wa_menu

IST = timezone(timedelta(hours=5, minutes=30))
WINDOW_HOURS = 24                 # WhatsApp's customer-service window: free-form messages only inside it

CATEGORIES = ("MARKETING", "UTILITY")
LANGUAGES = {"en": "English", "en_US": "English (US)", "en_GB": "English (UK)", "hi": "Hindi", "te": "Telugu",
             "ta": "Tamil", "kn": "Kannada", "mr": "Marathi"}
MAX_BODY = 1024
MAX_FOOTER = 60
MAX_HEADER = 60
MAX_QUICK_REPLIES = 3
MAX_RECIPIENTS = 5000             # one broadcast; larger lists are split by the person sending them

# What a template field can be filled with for each person in a broadcast (else: the fixed text typed for it).
PARAM_SOURCES = {
    "first_name": "Customer's first name",
    "name": "Customer's full name",
    "company": "Division / company name",
    "division": "Division",
    "staff": "Person handling them",
    "text": "Fixed text (typed below)",
}

STOP_WORDS = {"stop", "stop all", "unsubscribe", "opt out", "optout", "opt-out", "cancel", "remove me", "stop messages"}
START_WORDS = {"start", "subscribe", "unstop", "opt in", "optin", "opt-in", "resume"}

RECIPIENT_STATES = ("queued", "sent", "delivered", "read", "replied", "failed", "skipped")
_LADDER = {"queued": 0, "sent": 1, "delivered": 2, "read": 3, "replied": 4}

RULE_KINDS = ("welcome", "keyword", "away")
MATCH_KINDS = ("contains", "exact", "starts")
MAX_RULES = 30
DEFAULT_COOLDOWN_HOURS = 12
DEFAULT_HOURS = {"days": [0, 1, 2, 3, 4, 5, 6], "start": "10:00", "end": "20:00"}   # Monday = 0, IST


class WaError(ValueError):
    """Input that can't be accepted; the text is shown to the person."""


def _s(v: Any) -> str:
    return str(v if v is not None else "").strip()


def now_utc() -> datetime:
    return datetime.now(timezone.utc)


def _when(v: Any) -> datetime | None:
    try:
        d = datetime.fromisoformat(_s(v).replace("Z", "+00:00"))
    except ValueError:
        return None
    return d if d.tzinfo else d.replace(tzinfo=timezone.utc)


# ---------- the 24-hour window ----------

def window_open(last_inbound_at: Any, now: datetime | None = None) -> bool:
    """True while a free-form message may still be sent: the customer wrote within the last 24 hours."""
    last = _when(last_inbound_at)
    return bool(last) and (now or now_utc()) - last < timedelta(hours=WINDOW_HOURS)


def window_closes_at(last_inbound_at: Any) -> str:
    last = _when(last_inbound_at)
    return (last + timedelta(hours=WINDOW_HOURS)).isoformat() if last else ""


# ---------- opt-out ----------

def opt_keyword(text: Any) -> str:
    """"out" for STOP and its kin, "in" for START, "" for anything else. Only a message that is the word itself
    counts ("stop the delivery till Monday" is a customer talking, not an opt-out)."""
    t = re.sub(r"[^a-z\- ]", "", _s(text).lower()).strip()
    t = re.sub(r"\s+", " ", t)
    if t in STOP_WORDS:
        return "out"
    if t in START_WORDS:
        return "in"
    return ""


def phone_key(phone: Any, code: Any = "+91") -> str:
    """The number as WhatsApp addresses it (country code + digits), "" when it isn't a usable number. A number
    that already carries its country code (WhatsApp's own `from`, 12 digits starting 91) stays as it is."""
    digits = re.sub(r"\D", "", _s(phone))
    if len(digits) == 12 and digits.startswith("91"):
        return wac.wa_number(digits[2:], "+91")
    if len(digits) > 10 and not _s(code).strip("+").strip():
        return digits if 8 <= len(digits) <= 15 else ""
    return wac.wa_number(digits, code or "+91")


# ---------- Meta template messages ----------

def body_params(text: Any) -> int:
    """How many {{n}} fields a template's text uses (the highest n)."""
    nums = [int(n) for n in re.findall(r"\{\{\s*(\d+)\s*\}\}", _s(text))]
    return max(nums) if nums else 0


def _component(tpl: dict, kind: str) -> dict:
    for c in tpl.get("components") or []:
        if _s(c.get("type")).upper() == kind:
            return c
    return {}


def from_meta(row: dict) -> dict:
    """One template as Meta lists it (GET /{waba}/message_templates) in the shape the CRM keeps."""
    header, body, footer = _component(row, "HEADER"), _component(row, "BODY"), _component(row, "FOOTER")
    buttons = _component(row, "BUTTONS").get("buttons") or []
    return {
        "meta_id": _s(row.get("id")), "name": _s(row.get("name")), "language": _s(row.get("language")) or "en",
        "category": _s(row.get("category")).upper(), "status": _s(row.get("status")).upper() or "PENDING",
        "rejected_reason": _s(row.get("rejected_reason")) if _s(row.get("rejected_reason")).upper() != "NONE" else "",
        "header_format": _s(header.get("format")).upper(), "header_text": _s(header.get("text")),
        "body": _s(body.get("text")), "footer": _s(footer.get("text")),
        "buttons": [{"type": _s(b.get("type")).upper(), "text": _s(b.get("text")), "url": _s(b.get("url"))}
                    for b in buttons if isinstance(b, dict)],
        "params": body_params(body.get("text")), "header_params": body_params(header.get("text")),
    }


def check_new_template(payload: dict) -> dict:
    """A template a person wants Meta to approve, checked the way Meta checks it, so a refusal comes back in words
    here rather than days later. Returns the clean template; raises WaError."""
    p = payload if isinstance(payload, dict) else {}
    name = _s(p.get("name")).lower()
    name = re.sub(r"[\s\-]+", "_", name)
    if not re.fullmatch(r"[a-z0-9_]{1,512}", name):
        raise WaError("Give the template a name of small letters, numbers and _ (for example diwali_offer_2026).")
    category = _s(p.get("category")).upper() or "MARKETING"
    if category not in CATEGORIES:
        raise WaError("Pick Marketing (offers, invitations) or Utility (order, delivery and payment updates).")
    language = _s(p.get("language")) or "en"
    if language not in LANGUAGES:
        raise WaError("Pick one of the languages offered.")
    body = _s(p.get("body"))
    if not body:
        raise WaError("Write the message.")
    if len(body) > MAX_BODY:
        raise WaError(f"Keep the message under {MAX_BODY} characters.")
    n = body_params(body)
    used = sorted({int(x) for x in re.findall(r"\{\{\s*(\d+)\s*\}\}", body)})
    if used and used != list(range(1, n + 1)):
        raise WaError("Number the fields in order: {{1}}, then {{2}}, and so on, with none skipped.")
    if re.match(r"^\s*\{\{", body) or re.search(r"\{\{\s*\d+\s*\}\}\s*[.!?]?\s*$", body):
        raise WaError("Meta refuses a message that starts or ends with a field. Put words before and after it.")
    examples = [_s(x) for x in (p.get("examples") or [])][:n]
    if len(examples) < n or not all(examples):
        raise WaError("Give an example for every field (Meta asks for them to approve the template).")
    header = _s(p.get("header_text"))
    if len(header) > MAX_HEADER:
        raise WaError(f"Keep the heading under {MAX_HEADER} characters.")
    if body_params(header):
        raise WaError("Keep fields out of the heading; put them in the message.")
    footer = _s(p.get("footer"))
    if len(footer) > MAX_FOOTER:
        raise WaError(f"Keep the footer under {MAX_FOOTER} characters.")
    quick = [_s(b)[:25] for b in (p.get("quick_replies") or []) if _s(b)][:MAX_QUICK_REPLIES]
    url_text, url = _s(p.get("url_text"))[:25], _s(p.get("url"))
    if url and not re.fullmatch(r"https://[^\s]+", url):
        raise WaError("The button link must start with https://")
    if bool(url) != bool(url_text):
        raise WaError("A link button needs both its words and its link.")
    return {"name": name, "category": category, "language": language, "header_text": header, "body": body,
            "footer": footer, "examples": examples, "quick_replies": quick, "url_text": url_text, "url": url,
            "params": n}


def meta_payload(t: dict) -> dict:
    """The request body Meta takes to create a template (POST /{waba}/message_templates)."""
    comps: list = []
    if t.get("header_text"):
        comps.append({"type": "HEADER", "format": "TEXT", "text": t["header_text"]})
    body = {"type": "BODY", "text": t["body"]}
    if t.get("params"):
        body["example"] = {"body_text": [t["examples"]]}
    comps.append(body)
    if t.get("footer"):
        comps.append({"type": "FOOTER", "text": t["footer"]})
    buttons = [{"type": "QUICK_REPLY", "text": q} for q in t.get("quick_replies") or []]
    if t.get("url"):
        buttons.append({"type": "URL", "text": t["url_text"], "url": t["url"]})
    if buttons:
        comps.append({"type": "BUTTONS", "buttons": buttons})
    return {"name": t["name"], "category": t["category"], "language": t["language"], "components": comps}


def fill_params(tpl: dict, values: Iterable[Any]) -> list:
    """The template's fields filled in order. Every field needs a value: WhatsApp refuses a template message with
    one missing (an empty name would read "Hi ,")."""
    vals = [_s(v)[:1000] for v in (values or [])]
    n = int(tpl.get("params") or 0)
    vals = (vals + [""] * n)[:n]
    missing = [i + 1 for i, v in enumerate(vals) if not v]
    if missing:
        raise WaError("Fill in " + ", ".join("{{%d}}" % i for i in missing) + ".")
    return vals


def template_message(tpl: dict, values: list) -> dict:
    """The Cloud API message body for a template send (`type: template`)."""
    body: dict = {"name": tpl["name"], "language": {"code": tpl.get("language") or "en"}}
    if values:
        body["components"] = [{"type": "body", "parameters": [{"type": "text", "text": v} for v in values]}]
    return {"type": "template", "template": body}


def template_text(tpl: dict, values: list) -> str:
    """What the customer reads, kept on the CRM's copy of the message (heading, message, footer)."""
    def put(text: str) -> str:
        return re.sub(r"\{\{\s*(\d+)\s*\}\}",
                      lambda m: values[int(m.group(1)) - 1] if 0 < int(m.group(1)) <= len(values) else m.group(0),
                      text or "")
    parts = [p for p in (put(tpl.get("header_text", "")), put(tpl.get("body", "")), tpl.get("footer", "")) if p]
    return "\n\n".join(parts)


def unsupported(tpl: dict) -> str:
    """Why the CRM can't send this template, "" when it can. The CRM fills body fields only: a template whose
    heading is a picture / document / video or carries a field, or whose link button takes a field, is left out
    (Meta would refuse it without those parts)."""
    if _s(tpl.get("header_format")).upper() not in ("", "TEXT"):
        return "It has a picture, video or document heading, which the CRM doesn't send yet."
    if int(tpl.get("header_params") or 0):
        return "Its heading has a field, which the CRM doesn't fill yet."
    if any(_s(b.get("type")).upper() == "URL" and body_params(b.get("url")) for b in tpl.get("buttons") or []
           if isinstance(b, dict)):
        return "Its link button takes a field, which the CRM doesn't fill yet."
    return ""


def usable(tpl: dict) -> bool:
    return _s(tpl.get("status")).upper() == "APPROVED" and not unsupported(tpl)


# ---------- broadcasts ----------

def check_mapping(tpl: dict, mapping: Any) -> list:
    """What fills each field of the template for each person: [{source, text}] one per {{n}}."""
    n = int(tpl.get("params") or 0)
    rows = mapping if isinstance(mapping, list) else []
    out = []
    for i in range(n):
        r = rows[i] if i < len(rows) and isinstance(rows[i], dict) else {}
        source = _s(r.get("source")) or "text"
        if source not in PARAM_SOURCES:
            raise WaError(f"{{{{{i + 1}}}}}: pick what fills it.")
        text = _s(r.get("text"))[:200]
        if source == "text" and not text:
            raise WaError(f"{{{{{i + 1}}}}}: type the text it should say.")
        out.append({"source": source, "text": text})
    return out


def person_values(mapping: list, person: dict) -> list:
    """One person's field values. A per-person value they don't have falls back to the fixed text typed beside it,
    else a neutral word, so nobody gets "Hi ,"."""
    out = []
    for m in mapping:
        src = m["source"]
        if src == "text":
            v = m["text"]
        elif src == "first_name":
            v = wac.first_name(person.get("name"))
            v = "" if v == "there" else v
        else:
            v = _s(person.get(src))
        out.append(v or m.get("text") or ("there" if src in ("first_name", "name") else "us"))
    return out


def recipients(people: Iterable[dict], opted_out: Iterable[str] = ()) -> dict:
    """Who a broadcast goes to. Each person: {name, phone, phone_country_code, ...}. Numbers are checked the way the
    composer checks them; a number met twice goes once (the first person keeps it); opted-out numbers are left out.
    Returns {send: [...], skipped: {invalid, repeated, opted_out}}."""
    # Opt-out rows already hold the full WhatsApp number (country code + digits), so read them without a default
    # code: a +971 number kept as 9715… must still match.
    blocked = {phone_key(p, "") for p in opted_out if phone_key(p, "")}
    seen, send = set(), []
    skipped = {"invalid": 0, "repeated": 0, "opted_out": 0}
    for p in people:
        key = phone_key(p.get("phone"), p.get("phone_country_code") or "+91")
        if not key:
            skipped["invalid"] += 1
        elif key in seen:
            skipped["repeated"] += 1
        elif key in blocked:
            skipped["opted_out"] += 1
            seen.add(key)
        else:
            seen.add(key)
            send.append({**p, "wa": key})
    return {"send": send, "skipped": skipped}


def parse_numbers(text: Any) -> list:
    """People from a pasted list: one per line, "name, number" or just a number."""
    out = []
    for line in _s(text).splitlines()[:MAX_RECIPIENTS + 1]:
        line = line.strip()
        if not line:
            continue
        m = re.search(r"\+?[\d][\d\s\-()]{6,}\d", line)
        if not m:
            continue
        number = m.group(0)
        name = (line[:m.start()] + line[m.end():]).strip(" ,;:-\t")
        code = "+" + re.sub(r"\D", "", number)[:2] if number.startswith("+") else "+91"
        digits = re.sub(r"\D", "", number)
        if number.startswith("+") and code == "+91":
            digits = digits[2:]
        elif number.startswith("+"):
            code, digits = "", digits
        out.append({"name": name, "phone": digits, "phone_country_code": code})
    return out


def next_state(current: str, incoming: str) -> str:
    """A recipient's state never goes backwards: a late "delivered" after "read" is ignored; "failed" only lands on
    a message not yet delivered."""
    cur, inc = _s(current) or "queued", _s(incoming).lower()
    if inc == "failed":
        return "failed" if _LADDER.get(cur, 0) < _LADDER["delivered"] else cur
    if inc not in _LADDER:
        return cur
    if cur in ("failed", "skipped"):
        return inc if inc in ("delivered", "read", "replied") else cur
    return inc if _LADDER[inc] > _LADDER.get(cur, 0) else cur


def stats(rows: Iterable[dict]) -> dict:
    """Totals for a broadcast: how many were sent, delivered, read, replied, failed. "delivered" counts everyone
    who got it (read and replied included), the way a person reads the funnel."""
    c = {k: 0 for k in RECIPIENT_STATES}
    total = 0
    for r in rows:
        total += 1
        st = _s(r.get("status")) or "queued"
        c[st if st in c else "queued"] += 1
    reached = c["delivered"] + c["read"] + c["replied"]
    sent = reached + c["sent"]
    read = c["read"] + c["replied"]

    def pct(a, b):
        return round(100 * a / b) if b else 0
    return {"total": total, "queued": c["queued"], "sent": sent, "delivered": reached, "read": read,
            "replied": c["replied"], "failed": c["failed"], "skipped": c["skipped"],
            "delivered_pct": pct(reached, sent), "read_pct": pct(read, reached), "replied_pct": pct(c["replied"], reached)}


RETARGET = {"not_read": ("sent", "delivered"), "not_replied": ("sent", "delivered", "read"), "failed": ("failed",)}


def retarget(rows: Iterable[dict], who: str) -> list:
    """The people of an earlier broadcast to send again: those who didn't read it, didn't reply, or whose send
    failed."""
    states = RETARGET.get(who)
    if not states:
        raise WaError("Pick who to send it to again.")
    return [{"name": r.get("name", ""), "phone": r.get("phone", ""), "phone_country_code": r.get("phone_country_code", ""),
             "ref_type": r.get("ref_type", ""), "ref_id": r.get("ref_id", ""), "division": r.get("division", ""),
             "staff": r.get("staff", "")}
            for r in rows if _s(r.get("status")) in states]


# ---------- auto-replies ----------

def _hhmm(v: Any, default: str) -> str:
    v = _s(v)
    return v if re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", v) else default


def clean_hours(h: Any) -> dict:
    h = h if isinstance(h, dict) else {}
    days = sorted({int(d) for d in (h.get("days") or []) if str(d).isdigit() and 0 <= int(d) <= 6})
    return {"days": days if "days" in h else DEFAULT_HOURS["days"],
            "start": _hhmm(h.get("start"), DEFAULT_HOURS["start"]), "end": _hhmm(h.get("end"), DEFAULT_HOURS["end"])}


def within_hours(hours: dict, now: datetime | None = None) -> bool:
    """True during business hours (India time)."""
    h = clean_hours(hours)
    t = (now or now_utc()).astimezone(IST)
    hm = t.strftime("%H:%M")
    if h["start"] <= h["end"]:
        return t.weekday() in h["days"] and h["start"] <= hm < h["end"]
    # Open past midnight (22:00 – 03:00): the hours belong to the day they open on, so 01:00 on Tuesday is
    # Monday's evening still running.
    if hm >= h["start"]:
        return t.weekday() in h["days"]
    return hm < h["end"] and (t.weekday() - 1) % 7 in h["days"]


def clean_rules(rows: Any) -> list:
    """The company's auto-replies, checked. Each: kind welcome | keyword | away, keywords (keyword rules), match,
    reply text, optional assign_to / tag, on/off. Raises WaError."""
    if not isinstance(rows, list):
        raise WaError("Send the auto-replies as a list.")
    if len(rows) > MAX_RULES:
        raise WaError(f"Keep it to {MAX_RULES} auto-replies or fewer.")
    out = []
    for i, r in enumerate(rows, 1):
        if not isinstance(r, dict):
            raise WaError(f"Auto-reply {i} isn't valid.")
        kind = _s(r.get("kind")) or "keyword"
        if kind not in RULE_KINDS:
            raise WaError(f"Auto-reply {i}: pick welcome, keyword or away.")
        reply = _s(r.get("reply"))
        try:
            menu = wa_menu.clean_menu(r.get("menu"))
        except wa_menu.MenuError as e:
            raise WaError(f"Auto-reply {i}: {e}")
        if menu and not reply:
            raise WaError(f"Auto-reply {i}: write the message that goes with the menu.")
        if not reply and not _s(r.get("assign_to")) and not _s(r.get("tag")):
            raise WaError(f"Auto-reply {i}: write the reply, or pick who it goes to.")
        if len(reply) > 1000:
            raise WaError(f"Auto-reply {i}: keep the reply under 1000 characters.")
        keywords = [k for k in (_s(x).lower() for x in (r.get("keywords") or [])) if k][:20]
        if kind == "keyword" and not keywords:
            raise WaError(f"Auto-reply {i}: give at least one word that sets it off.")
        match = _s(r.get("match")) or "contains"
        if match not in MATCH_KINDS:
            match = "contains"
        try:
            cooldown = max(0, min(int(r.get("cooldown_hours", DEFAULT_COOLDOWN_HOURS)), 24 * 30))
        except (TypeError, ValueError):
            cooldown = DEFAULT_COOLDOWN_HOURS
        out.append({"id": _s(r.get("id")) or f"r{i}", "kind": kind, "name": _s(r.get("name"))[:60] or kind.title(),
                    "keywords": keywords, "match": match, "reply": reply, "assign_to": _s(r.get("assign_to"))[:80],
                    "tag": clean_tag(r.get("tag")), "cooldown_hours": cooldown, "active": r.get("active", True) is not False,
                    "menu": menu})
    ids = [r["id"] for r in out]
    for i, r in enumerate(out):
        if ids.index(r["id"]) != i:
            r["id"] = f"{r['id']}-{i + 1}"
    return out


def _matches(rule: dict, text: str) -> bool:
    t = re.sub(r"\s+", " ", _s(text).lower())
    for k in rule["keywords"]:
        if rule["match"] == "exact" and t.strip(" .!?") == k:
            return True
        if rule["match"] == "starts" and t.startswith(k):
            return True
        if rule["match"] == "contains" and re.search(r"(?<!\w)" + re.escape(k) + r"(?!\w)", t):
            return True
    return False


def pick_rules(rules: list, text: str, *, first_message: bool, open_now: bool, fired: dict,
               now: datetime | None = None) -> list:
    """The auto-replies an inbound message sets off, in order: a welcome on someone's first message, the first
    matching keyword rule, and an away message outside business hours. A rule fires at most once per
    `cooldown_hours` in a conversation (`fired`: rule id -> when it last fired there), so a customer writing five
    times in a row gets one away message, not five."""
    now = now or now_utc()

    def ready(r):
        last = _when(fired.get(r["id"]))
        return not last or now - last >= timedelta(hours=r["cooldown_hours"] or 0) or r["cooldown_hours"] == 0
    live = [r for r in rules if r.get("active", True)]
    out = []
    if first_message:
        out += [r for r in live if r["kind"] == "welcome" and ready(r)][:1]
    kw = next((r for r in live if r["kind"] == "keyword" and _matches(r, text)), None)
    if kw and ready(kw):
        out.append(kw)
    if not open_now:
        out += [r for r in live if r["kind"] == "away" and ready(r)][:1]
    return out


def fill_reply(text: str, values: dict) -> str:
    """{first_name} / {company} in an auto-reply, filled like the composer's ready messages."""
    return wac.fill(text, values)


# ---------- tags ----------

def clean_tag(v: Any) -> str:
    return re.sub(r"\s+", " ", _s(v))[:30]


def clean_tags(rows: Any) -> list:
    seen, out = set(), []
    for t in rows if isinstance(rows, list) else []:
        t = clean_tag(t)
        if t and t.lower() not in seen:
            seen.add(t.lower())
            out.append(t)
    return out[:20]


# ---------- click-to-WhatsApp ads ----------

def ad_source(msg: dict) -> dict:
    """The ad (or Facebook / Instagram post) a message came from, when Meta says so (`referral`), else {}."""
    ref = msg.get("referral") if isinstance(msg, dict) else None
    if not isinstance(ref, dict) or not ref:
        return {}
    return {"source_type": _s(ref.get("source_type")), "source_id": _s(ref.get("source_id")),
            "source_url": _s(ref.get("source_url"))[:500], "headline": _s(ref.get("headline"))[:200],
            "body": _s(ref.get("body"))[:500], "media_type": _s(ref.get("media_type")),
            "ctwa_clid": _s(ref.get("ctwa_clid"))[:200]}


def ad_label(src: dict) -> str:
    if not src:
        return ""
    if _s(src.get("source_type")).lower() == "link":
        return "From the click-to-chat link" + (f": {src['headline']}" if src.get("headline") else "")
    kind = "ad" if _s(src.get("source_type")).lower() == "ad" else "post"
    return f"From a click-to-WhatsApp {kind}" + (f": {src['headline']}" if src.get("headline") else "")
