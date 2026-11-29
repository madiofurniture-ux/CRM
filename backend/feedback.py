"""Customer feedback after a project closes (docs/FEEDBACK.md).

When a project reaches its finished stage ("Completed") a feedback request is made for it, once. It carries an
unguessable token: the customer opens `<app>/f/<token>` (no login), gives a 1-5 star rating and an optional comment,
once. A happy customer (4 or 5 stars) is then shown the company's Google review link, if one is set (settings key
`feedback`, `google_review_url`), so the public review is theirs to write: nothing is posted for them.

Pure helpers; the routes are the "Customer feedback" block of server.py.
"""
from __future__ import annotations

import re
import secrets
from typing import Optional

DEFAULTS = {"google_review_url": "", "ask_on_complete": True}
TOKEN_PREFIX = "fb_"
MAX_COMMENT = 2000
HAPPY = 4                     # this many stars or more: offer the Google review link

ASK = ("Hi {customer}, thank you for choosing {company}! Your {what} is complete. We'd love to hear how we did - "
       "it takes under a minute: {link}")


class FeedbackError(ValueError):
    pass


def new_token() -> str:
    return TOKEN_PREFIX + secrets.token_urlsafe(18)


def valid_token(token: str) -> bool:
    return bool(re.fullmatch(TOKEN_PREFIX + r"[A-Za-z0-9_-]{16,40}", str(token or "")))


def clean_settings(raw: Optional[dict]) -> dict:
    raw = raw or {}
    url = str(raw.get("google_review_url") or "").strip()
    if url and not re.fullmatch(r"https://[^\s\"<>]{4,400}", url):
        raise FeedbackError("The Google review link must be a web address starting with https://")
    return {"google_review_url": url, "ask_on_complete": bool(raw.get("ask_on_complete", True))}


def clean_answer(payload: dict) -> dict:
    try:
        rating = int(payload.get("rating"))
    except (TypeError, ValueError):
        rating = 0
    if not 1 <= rating <= 5:
        raise FeedbackError("Choose between 1 and 5 stars")
    comment = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", "", str(payload.get("comment") or "")).strip()[:MAX_COMMENT]
    return {"rating": rating, "comment": comment}


def ask_message(request: dict, link: str, company: str = "") -> str:
    name = str(request.get("customer") or "").strip().split(" ")[0] or "there"
    division = {"D&W": "Doors & Windows"}.get(request.get("division") or "", request.get("division") or "")
    what = f"{division} project" if division else "project"
    return ASK.format(customer=name, company=company or "us", what=what, link=link)


def public_view(request: dict, company: dict, google_url: str) -> dict:
    """What the customer's page shows: never staff names, money or anything about other customers."""
    answered = bool(request.get("rating"))
    return {"customer": str(request.get("customer") or "").strip().split(" ")[0],
            "company": company.get("name", ""), "logo_url": company.get("logo_url", ""),
            "project": request.get("project_label", ""), "answered": answered,
            "rating": request.get("rating") if answered else None,
            "google_review_url": google_url if answered and (request.get("rating") or 0) >= HAPPY else ""}


def summary(requests: list) -> dict:
    answered = [r for r in requests if r.get("rating")]
    avg = round(sum(r["rating"] for r in answered) / len(answered), 2) if answered else None
    return {"asked": len(requests), "answered": len(answered), "average": avg,
            "happy": sum(1 for r in answered if r["rating"] >= HAPPY),
            "unhappy": sum(1 for r in answered if r["rating"] <= 2)}
