"""WhatsApp chat menus, click-to-chat links and WhatsApp reports (docs/WHATSAPP.md "Chat menus, links and reports").

Pure helpers, no database: server.py reads and writes, these check and shape.

- A chat menu is up to 3 reply buttons, or a list of up to 10 choices behind one button, sent with a message
  (Meta's "interactive" message). It can go out with an auto-reply or a reply from the Inbox, only inside the
  24-hour window, like any free-form message. The customer's tap comes back as an ordinary message whose text is
  the choice's title, so keyword auto-replies can answer it.
- A click-to-chat link is a wa.me address with a ready-written first message ending in a short reference
  ("(Ref WEB)"). When a chat starts with that reference the chat, and the lead made from it, keep which link it came
  from, the same way a click-to-WhatsApp ad is kept.
- report() turns conversations, messages and broadcasts into the numbers the WhatsApp reports screen shows.
"""
from __future__ import annotations

import re
from datetime import datetime, timedelta, timezone
from statistics import median
from typing import Any, Iterable, Optional
from urllib.parse import quote


class MenuError(ValueError):
    """A menu or link that can't be saved; the message is for the person who made it."""


MAX_BUTTONS = 3
MAX_ROWS = 10
BUTTON_TITLE = 20          # Meta's limit on a reply button's title
ROW_TITLE = 24             # and on a list row's title
ROW_DESCRIPTION = 72
LIST_BUTTON = 20           # the button that opens the list
FOOTER = 60
BODY = 1024                # an interactive message's body text
MAX_LINKS = 50
REF_RE = re.compile(r"\(Ref ([A-Z0-9][A-Z0-9-]{0,15})\)\s*$")


def _s(v: Any) -> str:
    return str(v).strip() if v is not None else ""


def _slug(text: str, n: int = 20) -> str:
    return re.sub(r"[^a-z0-9]+", "-", _s(text).lower()).strip("-")[:n]


# ---------- chat menus ----------

def clean_menu(raw: Any) -> dict:
    """A menu as typed, checked. {} when there is none. Raises MenuError.
    {"kind": "buttons", "buttons": [{"id", "title"}], "footer"} or
    {"kind": "list", "button": "See options", "rows": [{"id", "title", "description"}], "footer"}."""
    if not raw:
        return {}
    if not isinstance(raw, dict):
        raise MenuError("The menu isn't valid.")
    kind = _s(raw.get("kind"))
    if kind in ("", "none"):
        return {}
    footer = _s(raw.get("footer"))[:FOOTER]
    if kind == "buttons":
        titles = [_s(b.get("title") if isinstance(b, dict) else b) for b in (raw.get("buttons") or [])]
        titles = [t for t in titles if t]
        if not titles:
            raise MenuError("Add at least one button.")
        if len(titles) > MAX_BUTTONS:
            raise MenuError(f"WhatsApp allows {MAX_BUTTONS} buttons at most. Use a list for more choices.")
        for t in titles:
            if len(t) > BUTTON_TITLE:
                raise MenuError(f"Keep each button to {BUTTON_TITLE} characters (\"{t[:BUTTON_TITLE]}…\").")
        if len({t.lower() for t in titles}) != len(titles):
            raise MenuError("Give each button a different name.")
        return {"kind": "buttons", "buttons": [{"id": _choice_id(t, i), "title": t} for i, t in enumerate(titles)],
                "footer": footer}
    if kind == "list":
        rows = []
        for r in raw.get("rows") or []:
            title = _s(r.get("title") if isinstance(r, dict) else r)
            if not title:
                continue
            if len(title) > ROW_TITLE:
                raise MenuError(f"Keep each choice to {ROW_TITLE} characters (\"{title[:ROW_TITLE]}…\").")
            desc = _s(r.get("description")) if isinstance(r, dict) else ""
            rows.append({"title": title, "description": desc[:ROW_DESCRIPTION]})
        if not rows:
            raise MenuError("Add at least one choice to the list.")
        if len(rows) > MAX_ROWS:
            raise MenuError(f"WhatsApp allows {MAX_ROWS} choices in a list at most.")
        if len({r["title"].lower() for r in rows}) != len(rows):
            raise MenuError("Give each choice a different name.")
        button = _s(raw.get("button")) or "See options"
        if len(button) > LIST_BUTTON:
            raise MenuError(f"Keep the list's button to {LIST_BUTTON} characters.")
        return {"kind": "list", "button": button,
                "rows": [{"id": _choice_id(r["title"], i), **r} for i, r in enumerate(rows)], "footer": footer}
    raise MenuError("Pick buttons or a list for the menu.")


def _choice_id(title: str, i: int) -> str:
    return f"c{i + 1}-{_slug(title) or 'choice'}"


def interactive_body(text: str, menu: dict) -> dict:
    """The Cloud API message body (everything but messaging_product and to) for a text with a menu."""
    body = _s(text)[:BODY] or "Please choose an option."
    if menu.get("kind") == "buttons":
        action = {"buttons": [{"type": "reply", "reply": {"id": b["id"], "title": b["title"]}} for b in menu["buttons"]]}
        kind = "button"
    else:
        rows = [{"id": r["id"], "title": r["title"], **({"description": r["description"]} if r.get("description") else {})}
                for r in menu["rows"]]
        action = {"button": menu["button"], "sections": [{"title": "Options", "rows": rows}]}
        kind = "list"
    out = {"type": kind, "body": {"text": body}, "action": action}
    if menu.get("footer"):
        out["footer"] = {"text": menu["footer"]}
    return {"type": "interactive", "interactive": out}


def menu_text(text: str, menu: dict) -> str:
    """How a sent menu reads in the Inbox thread."""
    if not menu:
        return _s(text)
    titles = [b["title"] for b in menu.get("buttons") or []] or [r["title"] for r in menu.get("rows") or []]
    return (_s(text) + "\n" if _s(text) else "") + " | ".join(f"[{t}]" for t in titles)


def inbound_choice(msg: dict) -> dict:
    """The customer's tap on a menu (or a template's quick-reply button): {"id", "title"}, else {}."""
    if not isinstance(msg, dict):
        return {}
    inter = msg.get("interactive")
    if isinstance(inter, dict):
        for k in ("button_reply", "list_reply"):
            v = inter.get(k)
            if isinstance(v, dict) and (v.get("title") or v.get("id")):
                return {"id": _s(v.get("id"))[:80], "title": _s(v.get("title"))[:80]}
    btn = msg.get("button")
    if isinstance(btn, dict) and (btn.get("text") or btn.get("payload")):
        return {"id": _s(btn.get("payload"))[:80], "title": _s(btn.get("text") or btn.get("payload"))[:80]}
    return {}


# ---------- click-to-chat links ----------

def clean_code(raw: Any, name: str = "") -> str:
    code = re.sub(r"[^A-Z0-9-]+", "", _s(raw).upper())[:16].strip("-")
    if not code:
        code = re.sub(r"[^A-Z0-9]+", "", _s(name).upper())[:10]
    return code


def clean_links(rows: Any) -> list:
    """The company's click-to-chat links, checked. Each: id, name, code (the reference), number (the WhatsApp
    number, digits with country code), text (the first message), division, lead_source, active. Raises MenuError."""
    if not isinstance(rows, list):
        raise MenuError("Send the links as a list.")
    if len(rows) > MAX_LINKS:
        raise MenuError(f"Keep it to {MAX_LINKS} links or fewer.")
    out, codes = [], set()
    for i, r in enumerate(rows, 1):
        if not isinstance(r, dict):
            raise MenuError(f"Link {i} isn't valid.")
        name = _s(r.get("name"))[:60]
        if not name:
            raise MenuError(f"Link {i}: give it a name, like Website or Showroom QR.")
        code = clean_code(r.get("code"), name)
        if not code:
            raise MenuError(f"Link {i}: give it a short reference of letters or numbers.")
        if code in codes:
            raise MenuError(f"Two links use the reference {code}. Give each its own.")
        codes.add(code)
        number = re.sub(r"\D+", "", _s(r.get("number")))
        if len(number) == 10:
            number = "91" + number
        if not 11 <= len(number) <= 15:
            raise MenuError(f"Link {i}: give the WhatsApp number with its country code, like 91 98765 43210.")
        text = _s(r.get("text"))[:500]
        out.append({"id": _s(r.get("id")) or f"l{i}-{code.lower()}", "name": name, "code": code, "number": number,
                    "text": text, "division": _s(r.get("division"))[:60], "lead_source": _s(r.get("lead_source"))[:80],
                    "active": r.get("active", True) is not False})
    return out


def link_text(link: dict) -> str:
    """The first message the customer finds typed for them, ending in the link's reference."""
    return (f"{_s(link.get('text'))} " if _s(link.get("text")) else "") + f"(Ref {link['code']})"


def link_url(link: dict) -> str:
    return f"https://wa.me/{link['number']}?text={quote(link_text(link), safe='')}"


def find_link(text: str, links: Iterable[dict]) -> dict:
    """The active link whose reference ends the customer's message, else {}."""
    m = REF_RE.search(_s(text))
    if not m:
        return {}
    code = m.group(1)
    return next((l for l in links or [] if l.get("code") == code and l.get("active", True)), {})


def link_source(link: dict) -> dict:
    """A link kept on the chat and its lead, in the same shape as a click-to-WhatsApp ad (wa_business.ad_source)."""
    return {"source_type": "link", "source_id": link["code"], "source_url": "", "headline": link["name"],
            "body": "", "media_type": "", "ctwa_clid": "", "lead_source": link.get("lead_source", ""),
            "division": link.get("division", "")}


# ---------- reports ----------

def _parse(v: Any) -> Optional[datetime]:
    try:
        d = datetime.fromisoformat(_s(v).replace("Z", "+00:00"))
    except ValueError:
        return None
    return d if d.tzinfo else d.replace(tzinfo=timezone.utc)


def source_label(conv: dict) -> str:
    src = conv.get("ad_source") or {}
    kind = _s(src.get("source_type")).lower()
    if kind == "link":
        return "Link: " + (_s(src.get("headline")) or _s(src.get("source_id")))
    if kind == "ad":
        return "Ad" + (f": {src['headline']}" if src.get("headline") else "")
    if kind:
        return "Facebook / Instagram post"
    return "Messaged us directly"


def report(convs: Iterable[dict], messages: Iterable[dict], broadcasts: Iterable[dict], *, days: int,
           now: Optional[datetime] = None) -> dict:
    """The WhatsApp reports for the last `days` days (in IST days).
    convs: conversations (created_at, first_response_at, first_response_by, assigned_to, ad_source, division,
    lead_id, last_inbound_at). messages: whatsapp_messages (direction, created_at, by_user). broadcasts: each with
    created_at, name, total and "stats" (wa_business.stats)."""
    now = now or datetime.now(timezone.utc)
    since = now - timedelta(days=days)
    ist = timezone(timedelta(hours=5, minutes=30))
    day_keys = [(now.astimezone(ist) - timedelta(days=i)).date().isoformat() for i in range(days - 1, -1, -1)]
    per_day = {d: {"date": d, "new_chats": 0, "received": 0, "sent": 0} for d in day_keys}

    new_chats, replied, waits, by_source, staff = 0, 0, [], {}, {}
    for c in convs:
        created = _parse(c.get("created_at"))
        if not created or created < since:
            continue
        new_chats += 1
        d = created.astimezone(ist).date().isoformat()
        if d in per_day:
            per_day[d]["new_chats"] += 1
        label = source_label(c)
        row = by_source.setdefault(label, {"source": label, "chats": 0, "leads": 0})
        row["chats"] += 1
        if c.get("lead_id"):
            row["leads"] += 1
        first = _parse(c.get("first_response_at"))
        if first and first >= created:
            replied += 1
            mins = round((first - created).total_seconds() / 60)
            waits.append(mins)
            who = _s(c.get("first_response_by")) or "Someone"
            s = staff.setdefault(who, {"name": who, "chats": 0, "first_replies": 0, "sent": 0, "_waits": []})
            s["first_replies"] += 1
            s["_waits"].append(mins)
        owner = _s(c.get("assigned_to"))
        if owner:
            staff.setdefault(owner, {"name": owner, "chats": 0, "first_replies": 0, "sent": 0, "_waits": []})["chats"] += 1

    received = sent = auto = 0
    for m in messages:
        at = _parse(m.get("created_at"))
        if not at or at < since:
            continue
        d = at.astimezone(ist).date().isoformat()
        if m.get("direction") == "inbound":
            received += 1
            if d in per_day:
                per_day[d]["received"] += 1
            continue
        sent += 1
        if d in per_day:
            per_day[d]["sent"] += 1
        who = _s(m.get("by_user"))
        if who in ("Auto-reply", "Flow", "CRM"):
            auto += 1
        elif who:
            staff.setdefault(who, {"name": who, "chats": 0, "first_replies": 0, "sent": 0, "_waits": []})["sent"] += 1

    people = []
    for s in staff.values():
        w = s.pop("_waits")
        s["median_first_reply_mins"] = round(median(w)) if w else None
        people.append(s)
    people.sort(key=lambda s: (-s["chats"], -s["sent"], s["name"].lower()))

    bc_rows, totals = [], {"broadcasts": 0, "sent": 0, "delivered": 0, "read": 0, "replied": 0, "failed": 0}
    for b in broadcasts:
        at = _parse(b.get("created_at"))
        if not at or at < since:
            continue
        st = b.get("stats") or {}
        totals["broadcasts"] += 1
        for k in ("sent", "delivered", "read", "replied", "failed"):
            totals[k] += int(st.get(k) or 0)
        bc_rows.append({"name": _s(b.get("name")), "created_at": _s(b.get("created_at")), "sent": st.get("sent", 0),
                        "delivered": st.get("delivered", 0), "read": st.get("read", 0),
                        "replied": st.get("replied", 0), "failed": st.get("failed", 0)})
    bc_rows.sort(key=lambda r: r["created_at"], reverse=True)

    def pct(a, b):
        return round(100 * a / b) if b else 0
    totals.update({"delivered_pct": pct(totals["delivered"], totals["sent"]),
                   "read_pct": pct(totals["read"], totals["delivered"]),
                   "replied_pct": pct(totals["replied"], totals["delivered"])})
    return {
        "days": days,
        "summary": {"new_chats": new_chats, "replied_chats": replied, "unanswered_chats": new_chats - replied,
                    "median_first_reply_mins": round(median(waits)) if waits else None,
                    "received": received, "sent": sent, "auto_sent": auto},
        "per_day": list(per_day.values()),
        "sources": sorted(by_source.values(), key=lambda r: (-r["chats"], r["source"])),
        "staff": people,
        "broadcasts": {"totals": totals, "rows": bc_rows[:20]},
    }
