"""The lead assistant: a chat that gathers a lead the way a colleague would, and answers two quick questions.

Each turn is stateless on the server: the screen sends the person's message with the lead so far (`draft`), what the
assistant last asked (`asking`) and where the chat is (`stage`: collecting / confirming), and gets back the reply, the
updated draft and the next step. The assistant never saves anything: when the person says yes it answers `create:
true` and the screen makes the lead through the normal Leads API, so every lead rule still applies. Reading what was
said uses voice_lead (rules always, Claude when the company has set it up); the wording of the replies is fixed text,
so the assistant never invents anything. docs/LEAD_ASSISTANT.md
"""
from __future__ import annotations

import re
from datetime import date
from typing import Awaitable, Callable, Optional

import voice_lead as vl

REQUIRED = ["name", "phone", "source", "reference"]
FIELDS = ["name", "phone", "requirement", "division", "source", "reference", "value", "follow_up_date", "location"]
YES = {"yes", "yeah", "yep", "y", "ok", "okay", "sure", "confirm", "confirmed", "create", "create it", "save", "save it", "correct",
       "right", "go ahead", "do it", "done", "haan", "han", "avunu", "ha", "theek hai", "sahi hai", "yes create it", "yes, create it"}
NO = {"no", "nope", "n", "nahi", "kaadu", "wrong", "change", "change something", "edit"}
SKIP = {"no", "nope", "skip", "none", "nothing", "nothing else", "that's all", "thats all", "no thanks", "na", "n/a", "nahi", "not now",
        "later", "no number", "dont have", "don't have"}
NO_NUMBER = ("no number", "don't have", "dont have", "not have", "no phone", "check with manager", "will confirm later", "no mobile")
CANCEL = ("cancel", "start over", "reset", "discard", "never mind", "nevermind", "forget it", "clear")
NEW = ("new lead", "add a lead", "add lead", "create a lead", "create lead", "another lead", "next lead", "one more")
HELP = ("help", "what can you do", "what can i say", "how does this work", "options")
FOLLOWUPS = re.compile(r"\b(follow[- ]?ups?|tasks?|reminders?|callbacks?)\b.*\b(today|due|overdue|pending|left|have)\b|"
                       r"\b(my|today'?s|what'?s due)\b.*\b(follow[- ]?ups?|tasks?)\b|\bfollow[- ]?ups? (for )?today\b", re.I)
LOOKUP = re.compile(r"^\s*(?:please\s+)?(?:find|search(?: for)?|look ?up|show(?: me)?|status of|details of|check|open|get)\s+(?:the\s+)?(?:lead\s+)?(.+?)\s*[?.!]*$", re.I)

QUESTIONS = {
    "name": "What is the customer's name?",
    "phone": "What is {who} mobile number? (Say \"no number\" if you don't have it yet.)",
    "source": "How did {who} hear about us?",
    "reference": "Who referred {who}, or which campaign or page? (Say \"none\" if not applicable.)",
    "extra": "Anything else to add: what {who} wants, budget, area, or when to follow up? (Say \"no\" to skip.)",
}
LABELS = {"name": "Name", "phone": "Phone", "source": "Source", "reference": "Reference", "requirement": "Wants", "division": "Division",
          "location": "Area", "value": "Budget", "follow_up_date": "Follow-up"}


def _norm(text: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"[^\w' ]+", " ", str(text or "").lower())).strip()


def classify(message: str, stage: str, asking: str) -> str:
    """What the person is doing: cancel, new, help, followups, lookup, confirm, change, skip or fill."""
    t = _norm(message)
    if not t:
        return "empty"
    if any(t == c or t.startswith(c + " ") for c in CANCEL):
        return "cancel"
    if t in NEW or any(t.startswith(n) for n in NEW) and len(t.split()) <= 4:
        return "new"
    if t in HELP or (len(t.split()) <= 5 and any(t.startswith(h) for h in HELP)):
        return "help"
    if FOLLOWUPS.search(message) and not vl.find_phone(message):
        return "followups"
    m = LOOKUP.match(message)
    if m and not (asking and asking != "extra" and len(message.split()) <= 3):
        return "lookup"
    if stage == "confirming":
        if t in YES:
            return "confirm"
        if t in NO:
            return "change"
    if asking == "extra" and (t in SKIP or t.startswith("no ") and len(t.split()) <= 4):
        return "skip"
    return "fill"


def _title(text: str) -> str:
    return " ".join(w[:1].upper() + w[1:] for w in text.split())


def direct_answer(field: str, message: str, sources: list) -> dict:
    """The person answered the question just asked with a bare reply ("Ramesh Kumar", "Instagram", "Suresh")."""
    text = re.sub(r"\s+", " ", message).strip().strip(".,;!?")
    low = text.lower()
    if field == "name":
        text = re.sub(r"^(?:it'?s|its|this is|name is|the name is|he is|she is|they are|customer is|customer name is)\s+", "", text, flags=re.I)
        words = [w for w in re.findall(r"[A-Za-z][A-Za-z.'\-]*", text)]
        return {"name": _title(" ".join(words[:4]))} if 1 <= len(words) <= 4 and len(text.split()) <= 5 else {}
    if field == "source":
        own = {s.lower(): s for s in sources}
        if low in own:
            return {"source": own[low]}
        hit = [s for s in sources if low and (low in s.lower() or s.lower() in low)]
        return {"source": hit[0]} if len(hit) == 1 else {}
    if field == "reference":
        return {"reference": "" if low in SKIP else text[:80]}
    if field in ("requirement", "location"):
        return {field: text[:300 if field == "requirement" else 60]}
    return {}


def apply_fields(draft: dict, found: dict) -> list:
    """Put what was found into the draft (later words win); returns the fields that changed."""
    changed = []
    for k in FIELDS:
        v = found.get(k)
        if v in (None, "", 0, 0.0):
            continue
        if draft.get(k) != v:
            draft[k] = v
            changed.append(k)
    return changed


def money(v) -> str:
    """Rupees in the Indian grouping the CRM uses everywhere: 4,00,000."""
    digits = f"{round(float(v or 0)):d}"
    head, tail = (digits[:-3], digits[-3:]) if len(digits) > 3 else ("", digits)
    groups = []
    while len(head) > 2:
        groups.insert(0, head[-2:])
        head = head[:-2]
    if head:
        groups.insert(0, head)
    return "₹" + ",".join([*groups, tail])


def summary(draft: dict) -> str:
    rows = [("Name", draft.get("name")), ("Phone", "no number yet (check with manager)" if draft.get("check_with_manager") and not draft.get("phone") else draft.get("phone")),
            ("Source", draft.get("source")), ("Reference", draft.get("reference")), ("Wants", draft.get("requirement")),
            ("Division", draft.get("division")), ("Area", draft.get("location")), ("Budget", money(draft["value"]) if draft.get("value") else ""),
            ("Follow-up", draft.get("follow_up_date"))]
    return "\n".join(f"• {k}: {v}" for k, v in rows if v)


def missing(draft: dict) -> list:
    return [k for k in REQUIRED if not draft.get(k) and not (k == "phone" and draft.get("check_with_manager"))]


def _who(draft: dict, possessive: bool) -> str:
    first = (draft.get("name") or "").split(" ")[0]
    return (f"{first}'s" if possessive else first) if first else ("their" if possessive else "the customer")


def question(field: str, draft: dict, sources: list) -> tuple:
    who = _who(draft, field == "phone")
    q = QUESTIONS[field].format(who=who if field == "phone" else _who(draft, False))
    quick = []
    if field == "source" and sources:
        q += " " + ", ".join(sources[:10]) + "."
        quick = sources[:6]
    elif field == "phone":
        quick = ["No number yet"]
    elif field == "reference":
        quick = ["None"]
    elif field == "extra":
        quick = ["No, that's all"]
    return q, quick


def clean_draft(raw: dict, today: date, sources: list) -> dict:
    """The draft the screen sent back, checked again (it is the client's word): only valid values survive."""
    raw = raw if isinstance(raw, dict) else {}
    out = vl.clean(raw, today, sources)
    out["check_with_manager"] = bool(raw.get("check_with_manager"))
    out.pop("notes", None)
    return {k: v for k, v in out.items() if v not in ("", 0, None) or k == "check_with_manager"}


def next_step(draft: dict, stage: str, extra_done: bool, sources: list) -> dict:
    """What to say next: the first thing still needed, the one extra question, or the summary to confirm."""
    need = missing(draft)
    if need:
        q, quick = question(need[0], draft, sources)
        return {"stage": "collecting", "asking": need[0], "reply": q, "quick": quick}
    if not extra_done:
        q, quick = question("extra", draft, sources)
        return {"stage": "collecting", "asking": "extra", "reply": q, "quick": quick}
    return {"stage": "confirming", "asking": "", "quick": ["Yes, create it", "Change something", "Cancel"],
            "reply": "Here's the lead:\n" + summary(draft) + "\n\nShall I create it?"}


async def turn(message: str, draft: dict, asking: str, stage: str, extra_done: bool, sources: list, today: date, *,
               language: str = "", phone_exists: Optional[Callable[[str], Awaitable[bool]]] = None,
               extract: Optional[Callable] = None, intent: Optional[str] = None) -> dict:
    """One turn of collecting a lead. Returns {reply, draft, asking, stage, extra_done, quick, create, intent}."""
    intent = intent or classify(message, stage, asking)
    base = {"draft": draft, "asking": asking, "stage": stage, "extra_done": extra_done, "quick": [], "create": False, "intent": intent}
    if intent == "empty":
        return {**base, "reply": "Say or type something about the customer, for example their name and number."}
    if intent == "cancel":
        return {**base, "draft": {}, "asking": "", "stage": "collecting", "extra_done": False, "quick": ["New lead", "My follow-ups today"],
                "reply": "Okay, I've dropped that one. Say \"new lead\" whenever you're ready."}
    if intent == "new":
        return {**base, "draft": {}, "asking": "name", "stage": "collecting", "extra_done": False,
                "reply": "Okay, a new lead. What is the customer's name? You can also tell me everything at once."}
    if intent == "confirm":
        if missing(draft):
            return {**base, **next_step(draft, "collecting", extra_done, sources)}
        return {**base, "create": True, "reply": "Creating the lead…"}
    if intent == "change":
        return {**base, "asking": "change", "quick": [],
                "reply": "What should I change? For example: \"phone is 98480 12345\", \"budget 6 lakh\" or \"follow up on Friday\"."}
    if intent == "skip":
        return {**base, "extra_done": True, **next_step(draft, "collecting", True, sources)}

    # fill: read the message, then fall back to a bare answer to the question that was just asked
    low = _norm(message)
    notes = []
    if any(p in low for p in NO_NUMBER) and not vl.find_phone(message):
        draft = {**draft, "check_with_manager": True}
        draft.pop("phone", None)
        notes.append("No problem, I'll mark the number to check with your manager.")
    quick_answer = asking in FIELDS and len(message.split()) <= 6 and not vl.find_phone(message) and asking != "extra"
    if extract is not None and not (quick_answer and asking in ("source", "reference", "name")):
        found = await extract(message)
    else:
        found = {}
    draft = dict(draft)
    changed = apply_fields(draft, found)
    if asking in FIELDS and asking not in changed and asking not in found:
        answer = direct_answer(asking, message, sources)
        if answer:
            if asking == "reference" and answer.get("reference") == "" and draft.get("source"):
                answer = {"reference": draft["source"]}
            changed += apply_fields(draft, answer)
    if asking == "phone" and not draft.get("phone") and not draft.get("check_with_manager") and re.search(r"\d{5,}", message) and "phone" not in changed:
        return {**base, "draft": draft, "reply": "That doesn't look like a 10-digit mobile number (it should start with 6, 7, 8 or 9). Could you say it again?",
                "quick": ["No number yet"]}
    if "phone" in changed and phone_exists is not None and await phone_exists(draft["phone"]):
        gone = draft.pop("phone")
        return {**base, "draft": draft, "asking": "phone", "stage": "collecting", "quick": ["No number yet"],
                "reply": f"A lead with {gone} already exists in the CRM, so I can't create it again. Is the number right? Give me a different one, or say \"no number\"."}
    if asking == "extra" and not changed and not notes:
        extra_done = True                                        # they answered the extra question with nothing useful
    if asking == "change":
        extra_done = True
    if asking == "extra" and changed:
        extra_done = True
    if not changed and not notes and asking not in ("extra", "change"):
        if not draft.get("name") and not any(draft.get(k) for k in FIELDS):
            return {**base, "draft": draft, "reply": "I didn't catch a customer's details in that. Tell me the name and mobile number, or say \"help\".",
                    "quick": ["Help"]}
        step = next_step(draft, stage, extra_done, sources)
        return {**base, "draft": draft, "extra_done": extra_done, **step, "reply": "Sorry, I didn't get that. " + step["reply"]}
    step = next_step(draft, stage, extra_done, sources)
    seen = [LABELS[k] for k in changed if k in LABELS]
    lead_in = (" ".join(notes) + " " if notes else "") + (f"Got it ({', '.join(seen)}). " if seen and step["stage"] == "collecting" else "")
    return {**base, "draft": draft, "extra_done": extra_done, **step, "reply": (lead_in + step["reply"]).strip()}


HELP_TEXT = ("I can help with three things:\n"
             "• Add a lead: say \"new lead\", or just tell me about the customer (name, number, what they want, budget). I'll ask for what's missing.\n"
             "• Find a lead: \"find Ramesh\" or \"find 98480 12345\".\n"
             "• Your follow-ups: \"my follow-ups today\".\n"
             "You can type or press the microphone to speak.")


def lookup_term(message: str) -> str:
    m = LOOKUP.match(message)
    return re.sub(r"\s+", " ", m.group(1)).strip(" ?.!") if m else ""


def match_leads(leads: list, term: str, limit: int = 5) -> list:
    """Leads whose name contains the words typed, or whose phone ends with the digits typed."""
    digits = re.sub(r"\D", "", vl._digits_from_words(term))
    words = [w for w in re.findall(r"\w+", term.lower()) if w not in ("lead", "for", "of", "the", "details")]
    out = []
    for l in leads:
        name = str(l.get("name") or "").lower()
        if (len(digits) >= 4 and str(l.get("phone") or "").endswith(digits[-10:])) or (words and not digits and all(w in name for w in words)):
            out.append(l)
    return out[:limit]
