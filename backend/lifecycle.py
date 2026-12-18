"""Lifecycle engine — pure domain logic ported from the live web CRM (index.html).

Everything here is side-effect free so it can be unit-tested without Mongo. The rules
encoded below come from the production single-file app and must stay behaviour-compatible
with it, because both read the same historical data:

  * dates arrive in a dozen formats (dd/mm/yy, dd-mm-yyyy, ISO, and real typos like
    "24/o1/2026" or "17/01.2026") and a parser that throws takes a whole page render
    down with it — parse_date never raises;
  * any field can come back from the sheet as a NUMBER instead of a string, so every
    text operation coerces with str() first;
  * a money value above 1e10 is a Unix-timestamp that leaked into an amount column,
    never a real amount.
"""
from __future__ import annotations

import csv
import math
import io
import re
from datetime import date, datetime, timedelta, timezone
from typing import Any, Iterable, Optional

# Divisions the business reports on. Anything else rolls up into "Other".
DIVISIONS = ["Furniture", "MAP", "D&W"]

# Operational stages a quotation moves through (the sheet's own vocabulary).
QUOTE_STAGES = [
    "Quoted", "Adv Received", "Design & Lock", "Site Not Ready",
    "Rescheduled", "Delivered", "Cancelled",
]
# Stages that mean the deal is won.
_WON_STAGES = {"Adv Received", "Design & Lock", "Site Not Ready", "Rescheduled", "Delivered"}

# Sales-status axis, derived from the ops stage above.
QUOTE_STATUSES = ["Draft", "Sent", "Negotiation", "Won", "Lost", "Expired"]

LEAD_STAGES = ["New", "Contacted", "Follow-Up", "Qualified", "Dormant", "Lost", "Converted"]
LEAD_CLOSED = {"Converted", "Lost"}

MAP_STAGES = [
    "Customer Enquiry", "Site Measurement", "Quotation", "Material Allocation",
    "Applicator Assignment", "Site Readiness", "Project Execution", "Payment & Review",
]

DWS_TYPES = ["Window", "Door", "Sliding", "French Door", "Ventilator", "Partition"]
DWS_FRAMES = ["uPVC", "Aluminium", "Wood", "MS", "WPC"]
DWS_GLASS = ["Single", "Double (DGU)", "Toughened", "Frosted", "Tinted", "None"]

# The one list of stock statuses (docs/INVENTORY_REVAMP_PLAN.md step 3): the Inventory form, its filter, the save check
# (server.INVENTORY_STATUSES) and every report read this. Sold is also set by the orders that hold every piece
# (server._sync_sold_by_orders).
INVENTORY_STATUSES = ["In Stock", "Display", "Sold", "Missing", "Reserved"]
SELLABLE_STATUSES = ("In Stock", "Display")       # free to sell: what dead-stock and stock value look at
# Dealer-catalog rows are a supplier's catalogue page, not owned stock — they are
# searchable and quotable but must never count towards stock value (virtual_items, vendor_catalogue.VIRTUAL_STATUS).
NON_STOCK_STATUSES = {"Sold", "Dealer Catalog"}
# Words found on older or imported items, and the status each most likely means. A word with no safe meaning
# (Damaged, Blocked) is not guessed: an admin picks one in Inventory → Fix statuses.
_STATUS_WORDS = {
    "in stock": "In Stock", "instock": "In Stock", "in-stock": "In Stock", "available": "In Stock", "stock": "In Stock",
    "active": "In Stock", "new": "In Stock", "display": "Display", "on display": "Display", "showroom": "Display",
    "displayed": "Display", "sold": "Sold", "sold out": "Sold", "soldout": "Sold", "missing": "Missing",
    "lost": "Missing", "not found": "Missing", "reserved": "Reserved", "booked": "Reserved", "hold": "Reserved",
    "on hold": "Reserved",
}


def suggest_stock_status(word: Any) -> str:
    """The status on the one list that an older or typed status word means ("available" → In Stock), "" when it isn't
    clear. A status already on the list is returned as spelled there."""
    w = re.sub(r"\s+", " ", str(word or "")).strip().lower()
    if not w:
        return "In Stock"            # a blank status reads as stock on hand, as the form's default does
    for s in INVENTORY_STATUSES:
        if s.lower() == w:
            return s
    return _STATUS_WORDS.get(w, "")

# A discount above this share of the subtotal needs an admin to approve the quote.
APPROVAL_DISC_PCT = 10.0
# Anything larger than this in a money column is timestamp corruption, not an amount.
MONEY_SANITY_LIMIT = 1e10


# ---------------------------------------------------------------- primitives
def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def today_iso() -> str:
    return date.today().isoformat()


def day_start_utc_iso() -> str:
    """Today's start in business time (IST), as a UTC timestamp, to compare with `created_at` (now_iso).
    today_iso() alone runs a day behind those between 00:00 and 05:30 IST."""
    return datetime.combine(date.today(), datetime.min.time()).astimezone(timezone.utc).isoformat()


def yymm(when: Optional[date] = None) -> str:
    d = when or date.today()
    return f"{d.year % 100:02d}{d.month:02d}"


def norm_phone(value: Any) -> str:
    """Digits only. This is the join key across every dataset."""
    return re.sub(r"\D", "", str(value or ""))


def phone_key(value: Any) -> str:
    """Last 10 digits — folds +91 / 0091 / 0-prefixed variants onto one customer."""
    digits = norm_phone(value)
    return digits[-10:] if len(digits) >= 10 else digits


def phone_regex(value: Any, whole: bool = True) -> str:
    """A MongoDB $regex that finds a stored phone field holding this number however it was typed: "9885162668",
    "+91 98851 62668", "098851-62668", "919885162668". Stored numbers from before the country code was asked for
    (or loaded from spreadsheets / Tally) keep spaces, dashes and prefixes, so a plain "9885162668$" misses them.

    whole=True: the number is the last ten digits of the field (trailing spaces allowed): an identity match, as
    duplicate checks and links use. whole=False: the digits appear anywhere in the field, in order (a search box,
    a part of a number). '' when there are no digits (callers skip the clause)."""
    digits = norm_phone(value)
    if whole and len(digits) >= 10:
        digits = digits[-10:]
    if not digits:
        return ""
    body = r"\D*".join(digits)
    return body + r"\D*$" if whole else body


def search_digits(value: Any) -> str:
    """The digits of a number typed into a search box, ready to look for inside stored numbers (docs/PHONE_NUMBERS.md
    "Finding a number"): a full number keeps its last ten digits ("+91 85199 81203", "085199 81203", "918519981203" →
    "8519981203"), and a part typed with the country code in front loses the code ("+91 85199" → "85199"), because a
    number saved without its code ("8519981203", code kept in `phone_country_code`) holds no "91" to match."""
    text = str(value or "").strip()
    digits = norm_phone(text)
    if len(digits) > 10:
        return digits[-10:]
    if text.startswith("+91") or text.startswith("0091"):
        digits = digits[4:] if text.startswith("0091") else digits[2:]
    elif len(digits) == 11 and digits.startswith("0"):
        digits = digits[1:]
    return digits


def phone_search_regex(value: Any) -> str:
    """A $regex that finds what was typed in a search box anywhere in a stored phone, however either was typed
    (spaces, dashes, +91 or none). '' below four digits (a name, a code: callers skip the phone clause)."""
    digits = search_digits(value)
    return phone_regex(digits, whole=False) if len(digits) >= 4 else ""


_PHONE_ALLOWED = re.compile(r"^\+?[0-9][0-9\s-]*$")
_PHONE_VALID = re.compile(r"^[6-9]\d{9}$")


def normalize_indian_phone(raw: Any) -> str:
    """Validate + normalize to bare 10 digits. '' passes through (field is
    optional); anything else must be a real Indian mobile number, with or
    without a +91/91 country code. Raises ValueError with a caller-facing
    message on anything invalid — the caller decides how to surface it
    (HTTPException on the backend, inline error on the frontend)."""
    s = str(raw or "").strip()
    if not s:
        return ""
    if not _PHONE_ALLOWED.match(s):
        raise ValueError("Enter a valid 10-digit Indian mobile number, e.g. 9876543210 or +919876543210.")
    digits = re.sub(r"[\s-]", "", s).lstrip("+")
    if len(digits) == 12 and digits.startswith("91"):
        digits = digits[2:]
    if not _PHONE_VALID.match(digits):
        raise ValueError(
            "Enter a valid 10-digit Indian mobile number starting with 6, 7, 8 or 9 "
            "(e.g. 9876543210 or +919876543210).")
    return digits


_PHONE_LOOSE_DIGITS = re.compile(r"^\d{6,14}$")
_PHONE_TYPED = re.compile(r"^(\+|00)?[0-9(][0-9\s().-]*$")

# Country codes the screens offer (frontend lib/phone.js COUNTRY_CODES): a number typed or pasted with its own
# "+<code>" in front is split on these, longest first, so "+971 50 123 4567" is +971 / 501234567.
KNOWN_COUNTRY_CODES = ("+91", "+971", "+966", "+974", "+968", "+965", "+973", "+1", "+44", "+61", "+64", "+65",
                       "+60", "+49", "+33", "+31", "+353", "+977", "+94", "+880")
_CODES_LONGEST_FIRST = sorted(KNOWN_COUNTRY_CODES, key=len, reverse=True)


def clean_country_code(code: Any) -> str:
    """"+91" from "+91", "91", " +91 " or nothing; "" when it can't be a calling code."""
    digits = re.sub(r"[\s+]", "", str(code or ""))
    if not digits:
        return "+91"
    return f"+{digits}" if re.fullmatch(r"[1-9]\d{0,3}", digits) else ""


def split_phone(raw: Any, country_code: Any = "+91") -> tuple:
    """A typed phone number as (country code, national number) — the Salesforce-style pair every person record keeps
    (`phone_country_code` + `phone`; together the E.164 number, `phone_e164`).

    * Spaces, dashes, dots and brackets are dropped; '' passes through as (code, '').
    * A number typed with its own "+<code>" / "00<code>" in front keeps that code when it is one we know (so a pasted
      "+971 50 123 4567" is (+971, 501234567) whatever the picker said); the picker's own code in front is dropped.
    * +91 (India): "919876543210" and "09876543210" are 9876543210, and it must be a real mobile (10 digits, 6-9 first).
    * Any other code: a leading trunk 0 is dropped; 6-14 digits.

    Raises ValueError with a message for the person typing it."""
    code = clean_country_code(country_code)
    if not code:
        raise ValueError("The country code must look like +91")
    s = str(raw or "").strip()
    if not s:
        return code, ""
    if not _PHONE_TYPED.match(s) or re.search(r"\d\s*[/,;]\s*\d", s):
        raise ValueError("Enter one phone number, digits only (spaces, - and a leading + are fine), "
                         "e.g. 9876543210 or +919876543210.")
    international = s.startswith("+") or s.startswith("00")
    digits = re.sub(r"\D", "", s)
    if s.startswith("00"):
        digits = digits[2:]
    if international:
        own = code[1:]
        if not (digits.startswith(own) and len(digits) - len(own) >= 6):
            for c in _CODES_LONGEST_FIRST:
                if digits.startswith(c[1:]) and len(digits) - len(c) + 1 >= 6:
                    code = c
                    break
        if digits.startswith(code[1:]) and len(digits) - len(code) + 1 >= 6:
            digits = digits[len(code) - 1:]
    if code == "+91":
        if len(digits) == 12 and digits.startswith("91"):
            digits = digits[2:]
        elif len(digits) == 11 and digits.startswith("0"):
            digits = digits[1:]
        if not _PHONE_VALID.match(digits):
            raise ValueError(
                "Enter a valid 10-digit Indian mobile number starting with 6, 7, 8 or 9 "
                "(e.g. 9876543210 or +919876543210).")
        return code, digits
    own = code[1:]
    if not international and digits.startswith(own) and len(digits) > 10 and len(digits) - len(own) >= 6:
        digits = digits[len(own):]                  # "971501234567" typed under +971
    if digits.startswith("0") and len(digits) > 6:
        digits = digits.lstrip("0")                 # the trunk 0 is not dialled from abroad
    if not _PHONE_LOOSE_DIGITS.match(digits):
        raise ValueError(f"Enter a valid phone number for {code} (6-14 digits).")
    return code, digits


def normalize_phone_for_country(raw: Any, country_code: str) -> str:
    """The national number of `raw` under `country_code` (split_phone's second half; '' passes through, ValueError
    otherwise). A number typed with ANOTHER country's code in front is refused here, because this caller keeps the
    code it was given: callers that can store a new code use split_phone."""
    code = clean_country_code(country_code) or "+91"
    got_code, digits = split_phone(raw, code)
    if digits and got_code != code:
        raise ValueError(f"This number starts with {got_code}: choose {got_code} as its country code.")
    return digits


def phone_e164(phone: Any, country_code: Any = "+91") -> str:
    """"+919876543210": the number as one international string (tel: links, WhatsApp, integrations), or '' when the
    stored number can't be read."""
    try:
        code, digits = split_phone(phone, country_code or "+91")
    except ValueError:
        return ""
    return f"{code}{digits}" if digits else ""


def latest_remark_text(remarks: Any) -> str:
    """Visitors' `remarks` is either a legacy plain string or the newer list of
    dated entries ([{"text": ..., "at": ...}, ...]). Either way, return the
    most recent note as plain text for callers (like the journey timeline)
    that just want one line, not the whole history."""
    if isinstance(remarks, str):
        return remarks
    if isinstance(remarks, list) and remarks:
        latest = max(remarks, key=lambda r: (r.get("at") or "") if isinstance(r, dict) else "")
        if isinstance(latest, dict):
            return latest.get("text") or ""
        return str(latest)
    return ""


_ISO_RE = re.compile(r"^(\d{4})-(\d{2})-(\d{2})")
_DMY_RE = re.compile(r"(\d{1,2})[\/\-.]+(\d{1,2})[\/\-.]+(\d{2,4})")


def parse_date(value: Any) -> Optional[date]:
    """Parse the mixed date formats in the live data. Never raises, returns None instead."""
    if value in (None, ""):
        return None
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    s = str(value).strip()
    m = _ISO_RE.match(s)
    if m:
        try:
            return date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
        except ValueError:
            return None
    # Typos like "24/o1/2026" use a letter o for a zero.
    s2 = s.replace("o", "0").replace("O", "0")
    m = _DMY_RE.search(s2)
    if m:
        day, month, year = int(m.group(1)), int(m.group(2)), int(m.group(3))
        if year < 100:
            year += 2000
        try:
            return date(year, month, day)
        except ValueError:
            return None
    return None


def days_since(value: Any) -> Optional[int]:
    d = parse_date(value)
    if not d:
        return None
    return max(0, (date.today() - d).days)


def days_until(value: Any) -> Optional[int]:
    d = parse_date(value)
    if not d:
        return None
    return (d - date.today()).days


def clean_price_tiers(tiers) -> list:
    """Quantity price breaks [{min_qty, price}]: price per unit (same basis
    as the item's MRP) once the quantity reaches min_qty. Sorted, one per
    quantity, only positive values; a break at 1 or below is the MRP itself
    and is dropped."""
    out = {}
    for t in tiers or []:
        if not isinstance(t, dict):
            continue
        q, p = money(t.get("min_qty")), money(t.get("price"))
        if q > 1 and p > 0:
            out[q] = round(p, 2)
    return [{"min_qty": q, "price": out[q]} for q in sorted(out)]


def tier_price(mrp, tiers, qty) -> float:
    """Unit price for this quantity: the price of the highest break the
    quantity reaches, else the MRP."""
    price, q = money(mrp), money(qty)
    for t in clean_price_tiers(tiers):
        if q >= t["min_qty"]:
            price = t["price"]
    return round(price, 2)


def money(value: Any) -> float:
    """Coerce to a float, treating timestamp corruption as zero.

    NaN and infinity (spreadsheet imports store "nan"; float("nan") accepts
    it) also become zero: NaN passes every comparison, poisons every sum, and
    a response containing one can't be encoded as JSON at all."""
    try:
        n = float(value or 0)
    except (TypeError, ValueError):
        return 0.0
    if n != n or n in (float("inf"), float("-inf")) or abs(n) > MONEY_SANITY_LIMIT:
        return 0.0
    return n


def is_corrupt_money(value: Any) -> bool:
    try:
        return abs(float(value or 0)) > MONEY_SANITY_LIMIT
    except (TypeError, ValueError):
        return False


def norm_division(value: Any) -> str:
    v = str(value or "").strip()
    return v if v in DIVISIONS else "Other"


# ------------------------------------------------------------ document ids
def _max_suffix(items: Iterable[dict], field: str, prefix: str) -> int:
    top = 0
    for it in items:
        raw = str(it.get(field) or "")
        if raw.startswith(prefix):
            m = re.search(r"(\d+)\s*$", raw[len(prefix):])
            if m:
                top = max(top, int(m.group(1)))
    return top


# Each company numbers its quotations in its own series: MADIO "AF" (AF-2612-232), Lucente Kitchens "LK". An admin
# can change it (Master Data → Quotations, settings quote_settings.quote_no_prefix); each prefix keeps its own
# running number. A company with no saved prefix and none below takes the first two letters of its tenant id.
QUOTE_NO_PREFIX_DEFAULTS = {"madio": "AF", "lucente": "LK"}
_QUOTE_SERIES = re.compile(r"^[A-Z][A-Z0-9]{0,5}$")


def clean_quote_series(text: Any) -> Optional[str]:
    """"LK" for " lk "; None for anything that can't head a quotation number (1-6 letters / digits, a letter first)."""
    s = re.sub(r"[\s-]+", "", str(text or "")).upper()
    return s if _QUOTE_SERIES.match(s) else None


def default_quote_series(tenant_id: Any) -> str:
    tid = str(tenant_id or "").strip().lower()
    if tid in QUOTE_NO_PREFIX_DEFAULTS:
        return QUOTE_NO_PREFIX_DEFAULTS[tid]
    return re.sub(r"[^A-Za-z]", "", tid)[:2].upper() or "Q"


def quote_no_prefix(when: Optional[date] = None, series: str = "AF") -> str:
    """"AF-YYMM-": the month a quotation is numbered in (IST). The running number after it does not restart."""
    return f"{series}-{yymm(when)}-"


def _quote_no_re(series: str):
    return re.compile(r"^\s*" + re.escape(series) + r"-(\d{4})-0*(\d{1,6})\s*$")


def parse_quote_no(no: Any, series: str = "AF") -> Optional[tuple[str, int]]:
    """("2611", 231) for "AF-2611-231"; None for anything outside the series' PREFIX-YYMM-NNN numbers (sheet numbers
    like AF-ZZ-001, another prefix's numbers)."""
    m = _quote_no_re(series).match(str(no or ""))
    return (m.group(1), int(m.group(2))) if m else None


def quote_no_top(quotes: Iterable[dict], when: Optional[date] = None, series: str = "AF") -> int:
    """The running number the series has reached: the highest NNN in the latest month (up to `when`) that has
    PREFIX-YYMM-NNN quotations. One sequence that carries on across months (AF-2611-231 is followed by AF-2612-232);
    numbers from older months / years, and other prefixes' numbers, don't count."""
    now = yymm(when)
    best_month, top = "", 0
    for q in quotes:
        p = parse_quote_no(q.get("quote_no"), series)
        if not p or p[0] > now:
            continue
        if p[0] > best_month:
            best_month, top = p[0], p[1]
        elif p[0] == best_month:
            top = max(top, p[1])
    return top


def format_quote_no(prefix: str, seq: int) -> str:
    return f"{prefix}{int(seq):03d}"


def next_quote_no(quotes: Iterable[dict], when: Optional[date] = None, series: str = "AF") -> str:
    """PREFIX-YYMM-NNN: this month's YYMM and the next running number (AF-2611-231 -> AF-2612-232). A pure helper:
    saves get their number from server._next_quote_no, which hands each one out once even when two people save at
    the same moment (docs/QUOTATIONS.md "Quotation numbers")."""
    return format_quote_no(quote_no_prefix(when, series), quote_no_top(quotes, when, series) + 1)


def sale_payment_state(value: Any, paid: Any) -> tuple[float, str]:
    """(balance, status) of an order from its value and what has been received against it.
    Nothing received is PENDING (even for a zero-value order); everything covered is PAID;
    anything in between is PARTIAL. An overpayment closes the balance at 0 and leaves `paid`
    showing the cash actually received."""
    value, paid = money(value), money(paid)
    balance = max(0.0, value - paid)
    if paid <= 0:
        return balance, "PENDING"
    return balance, "PAID" if balance == 0 else "PARTIAL"


def next_sale_no(sales: Iterable[dict]) -> str:
    """MF NNN — one running series, never restarted."""
    top = 0
    for s in sales:
        m = re.search(r"(\d+)\s*$", str(s.get("sale_no") or ""))
        if m:
            top = max(top, int(m.group(1)))
    return f"MF {top + 1:03d}"


def next_vendor_code(vendors: Iterable[dict]) -> str:
    """VEN-NNN — one running series, never restarted or reused after a delete."""
    top = 0
    for v in vendors:
        m = re.search(r"(\d+)\s*$", str(v.get("code") or ""))
        if m:
            top = max(top, int(m.group(1)))
    return f"VEN-{top + 1:03d}"


def next_project_no(projects: Iterable[dict]) -> str:
    """PRJ-YYMM-NNN — same monthly-series convention as next_quote_no."""
    prefix = f"PRJ-{yymm()}-"
    return f"{prefix}{_max_suffix(projects, 'project_no', prefix) + 1:03d}"


DEFAULT_PROJECT_MILESTONES = ["Production", "Delivery", "Installation"]
# Projects created before this rename carry "Assembly" — same physical work as
# "Installation" under the old name. Alias it on read so old rows still match
# the 11-stage progress bar instead of silently showing as un-started.
MILESTONE_ALIASES = {"Assembly": "Installation"}


def default_milestones() -> list:
    return [{"name": name, "status": "Pending", "completed_at": ""}
            for name in DEFAULT_PROJECT_MILESTONES]


def canonical_milestone_name(name: str) -> str:
    return MILESTONE_ALIASES.get(str(name or ""), str(name or ""))


# Permissive on purpose: real seeded customer names carry locality/unit info
# ("Uma - Villa 64, Kollur", "Ar Manoj - Hi-Tech City"), so a letters-only
# rule would reject live production data. Blocks only junk (empty, or no
# letters at all e.g. pure symbols/digits).
_NAME_RE = re.compile(r"^[A-Za-z][A-Za-z0-9\s,.\-'&()/]*$")


def validate_customer_name(name: str) -> str:
    name = str(name or "").strip()
    if not name or not _NAME_RE.match(name):
        raise ValueError(
            "Name must start with a letter and contain only letters, numbers, "
            "spaces, and , . - ' & ( ) /")
    return name


# Same rule, used for Lead.name too — one shared definition of "a valid
# person name" so Lead and Customer can never drift apart on this.
validate_person_name = validate_customer_name


# ---- Confidence: a 1-5 star rating stored as the pre-existing 0-100
# `confidence_level` percentage, NOT as a new field. The star widget is the
# only way to set it now, so new writes always land on one of these buckets;
# the ~arbitrary percentages older rows carry (a free-text 0-100 number input
# is what the UI used to offer) still have to render, so reads map to the
# nearest star instead of migrating the data. Same on-read shim approach as
# normalize_settlement()/normalize_remarks_history().
CONFIDENCE_STARS = [20.0, 40.0, 60.0, 80.0, 100.0]


def confidence_stars(pct: Any) -> int:
    """0-100 percentage -> 0-5 stars. 0 means "not rated" (None/blank/0), which
    is why this is `round(pct/20)` and not `ceil`: a stored 10% is genuinely
    closer to 1 star than to 0, but an unset value must stay 0 stars."""
    if pct is None or pct == "":
        return 0
    try:
        value = float(pct)
    except (TypeError, ValueError):
        return 0
    if value <= 0:
        return 0
    return max(1, min(5, round(value / 20)))


def pct_from_stars(stars: Any) -> Optional[float]:
    """0-5 stars -> the 20/40/60/80/100 percentage confidence_level stores.
    Mirrors frontend/src/components/StarRating.jsx's pctFromStars — used at
    the CSV import boundary, where a cell holds the 1-5 rating a person
    actually sees in the UI, not the raw percentage."""
    if stars is None or stars == "":
        return None
    try:
        value = float(stars)
    except (TypeError, ValueError):
        raise ValueError("Confidence must be a number from 1 to 5 (stars)")
    if not 0 <= value <= 5:
        raise ValueError("Confidence must be between 1 and 5 stars")
    n = max(1, min(5, round(value))) if value > 0 else 0
    return CONFIDENCE_STARS[n - 1] if n else None


def snap_confidence(pct: Any) -> Optional[float]:
    """Validate a 0-100 confidence and snap it to its nearest star bucket.

    Raises ValueError outside 0-100 — the old free-number input had no range
    check at all, so a typo'd 1000 could be stored and would then render as a
    5-star rating with no way to tell it was junk. None/blank stays unset.
    """
    if pct is None or pct == "":
        return None
    try:
        value = float(pct)
    except (TypeError, ValueError):
        raise ValueError("Confidence must be a number between 0 and 100")
    if not 0 <= value <= 100:
        raise ValueError("Confidence must be between 0 and 100")
    stars = confidence_stars(value)
    return CONFIDENCE_STARS[stars - 1] if stars else 0.0


_FLOOR_RE = re.compile(r"(ground|\d+)\s*(st|nd|rd|th)?\s*floor", re.I)


def normalize_location(value: str) -> str:
    """Collapse dirty free-text floor locations ('1 st floor', 'GROUND FLOOR')
    into a canonical 'Ground Floor' / '1st Floor' label. Non-floor locations
    (e.g. 'Warehouse') pass through unchanged."""
    raw = str(value or "").strip()
    m = _FLOOR_RE.search(raw)
    if not m:
        return raw
    token = m.group(1).lower()
    if token == "ground":
        return "Ground Floor"
    n = int(token)
    suffix = "th" if 10 <= n % 100 <= 20 else {1: "st", 2: "nd", 3: "rd"}.get(n % 10, "th")
    return f"{n}{suffix} Floor"


# ------------------------------------------------- one item, several places
# An item's `location` is where most of it is; `places` lists the pieces somewhere else
# ([{location, qty}]: 2 on display, 2 on the floor, the rest in the godown). The rest, qty minus the pieces, is
# at the main `location`, so the places can never add up to more than what is in stock (docs/STOCK_PLACES.md).
MAX_PLACES = 12


def _place_key(value) -> str:
    return " ".join(str(normalize_location(value) or "").casefold().split())


def clean_places(places, main_location: str = "", qty=None) -> list:
    """The pieces kept elsewhere, tidied: each place spelt as floors are (normalize_location), a place named twice
    added up, a blank place, a zero quantity and a piece at the main location (that is just "the rest") dropped.
    Raises ValueError for a bad quantity, too many places, or pieces that add up to more than `qty`."""
    if places in (None, ""):
        return []
    if not isinstance(places, (list, tuple)):
        raise ValueError("Places must be a list.")
    main, merged = _place_key(main_location), {}
    for p in places:
        p = p if isinstance(p, dict) else getattr(p, "model_dump", lambda: {})()
        name = " ".join(str(normalize_location(p.get("location") or "")).split())[:80]
        try:
            n = round(float(p.get("qty") or 0), 3)
        except (TypeError, ValueError):
            raise ValueError("Each place needs a quantity that is a number.")
        if n != n or n < 0:
            raise ValueError("A place's quantity cannot be negative.")
        if not name or n == 0 or _place_key(name) == main:
            continue
        key = _place_key(name)
        place = merged.setdefault(key, {"location": name, "qty": 0.0})
        place["qty"] = round(place["qty"] + n, 3)
    out = [{"location": v["location"], "qty": int(v["qty"]) if v["qty"] == int(v["qty"]) else v["qty"]} for v in merged.values()]
    if len(out) > MAX_PLACES:
        raise ValueError(f"An item can be in at most {MAX_PLACES} other places.")
    total = sum(p["qty"] for p in out)
    if qty is not None and total > money(qty) + 1e-9:
        raise ValueError(f"The places add up to {total:g}, but only {money(qty):g} are in stock.")
    return out


def trim_places(places: list, qty) -> list:
    """Pieces after the stock fell to `qty` (a sale, an issue): the main location's rest goes first, then pieces
    from the end of the list, so the places never add up to more than is in stock."""
    left, out = max(money(qty), 0.0), []
    for p in places or []:
        take = min(money(p.get("qty")), left)
        left = round(left - take, 3)
        if take > 0:
            out.append({"location": p.get("location", ""), "qty": int(take) if take == int(take) else take})
    return out


def stock_places(item: dict) -> list:
    """Where an item is, every place with its quantity: the main location with the rest, then the other pieces.
    An item with no places is simply [{location, qty}]."""
    qty, pieces = money(item.get("qty")), [p for p in (item.get("places") or []) if money(p.get("qty")) > 0]
    rest = round(qty - sum(money(p.get("qty")) for p in pieces), 3)
    main = str(item.get("location") or "").strip()
    out = [{"location": main, "qty": int(rest) if rest == int(rest) else rest}] if (rest > 0 or not pieces) else []
    return out + [{"location": p.get("location", ""), "qty": p.get("qty")} for p in pieces]


def place_of(item: dict, wanted: str) -> str:
    """The item's own spelling of the place `wanted` (its main location or one of its pieces), or "" if it is not there."""
    key = _place_key(wanted)
    for p in stock_places(item):
        if _place_key(p["location"]) == key:
            return p["location"]
    return ""


def qty_at(item: dict, place: str) -> float:
    """How many of the item are at `place` (0 where it is not)."""
    key = _place_key(place)
    return round(sum(money(p["qty"]) for p in stock_places(item) if _place_key(p["location"]) == key), 3)


def move_piece(item: dict, place: str, diff: float) -> list:
    """The item's `places` after `diff` more (or fewer) are found at `place`. At the main location nothing changes (it
    holds the rest, which follows the quantity); at another place that piece grows or shrinks, and goes when it
    reaches 0; a piece not listed yet is added. Never below 0."""
    key, out, hit = _place_key(place), [], False
    for p in item.get("places") or []:
        if _place_key(p.get("location")) == key:
            hit = True
            n = round(max(money(p.get("qty")) + diff, 0.0), 3)
            if n > 0:
                out.append({"location": p.get("location", ""), "qty": int(n) if n == int(n) else n})
        else:
            out.append({"location": p.get("location", ""), "qty": p.get("qty")})
    if not hit and key != _place_key(item.get("location")) and diff > 0:
        out.append({"location": normalize_location(place), "qty": int(diff) if diff == int(diff) else diff})
    return out


def in_place(item: dict, wanted: str) -> bool:
    """Is any of the item at `wanted` (main location or a piece elsewhere)? Case and spacing don't matter."""
    key = _place_key(wanted)
    return key == _place_key(item.get("location")) or any(_place_key(p.get("location")) == key for p in item.get("places") or [])


def _next_dated_id(items: Iterable[dict], field: str, tag: str, when: Optional[date] = None) -> str:
    prefix = f"{tag}-{yymm(when)}-"
    return f"{prefix}{_max_suffix(items, field, prefix) + 1:03d}"


# A company's own purchase-order series, as MADIO's book numbers them: "AF/25-26/174" = prefix / financial year /
# a running number that carries on across years (AF/25-26/174 is followed by AF/26-27/175). Once any PO is numbered
# like this, new POs carry on that series instead of starting PO-YYMM-001 (docs/PO_IMPORT.md). A tail like "/2"
# (a split) counts as its base number; anything that doesn't fit the pattern is ignored.
_PO_SERIES = re.compile(r"^\s*([A-Za-z]{1,6})\s*/\s*\d{2}\s*-\s*\d{2}\s*/\s*0*(\d{1,6})(?:\s*/\s*\d+)?\s*$")


def fin_year_short(when: Optional[date] = None) -> str:
    """Indian financial year as printed in PO numbers: 2026-11-12 -> "26-27"."""
    d = when or date.today()
    start = d.year if d.month >= 4 else d.year - 1
    return f"{start % 100:02d}-{(start + 1) % 100:02d}"


def po_series(pos: Iterable[dict]) -> Optional[tuple]:
    """(prefix, highest running number) of the company's own series, or None when none of its POs follow one.
    When several prefixes appear (a typo in an old book), the one with the highest number wins."""
    best: Optional[tuple] = None
    for p in pos:
        m = _PO_SERIES.match(str(p.get("po_no") or ""))
        if m:
            cand = (m.group(1).upper(), int(m.group(2)))
            if best is None or cand[1] > best[1]:
                best = cand
    return best


def next_po_no(pos, when: Optional[date] = None):
    pos = list(pos)
    series = po_series(pos)
    if series:
        prefix, top = series
        return f"{prefix}/{fin_year_short(when)}/{top + 1:03d}"
    return _next_dated_id(pos, "po_no", "PO", when)
def next_lead_id(leads):     return _next_dated_id(leads, "lead_id", "LD")
def next_payment_id(pays):   return _next_dated_id(pays, "payment_id", "PY")
def next_project_id(projs):  return _next_dated_id(projs, "id", "PM")
def next_survey_id(surveys): return _next_dated_id(surveys, "survey_id", "DW")
def next_manufacturer_order_no(orders): return _next_dated_id(orders, "order_code", "MO")


# ------------------------------------------------------- quote status axis
# Stage names that close a quotation when no company workflow is to hand: the default quote workflow's Won / Lost
# (tenancy.DEFAULT_WORKFLOWS, also what the go-live load writes), the older order stages (_WON_STAGES) and Cancelled.
_WON_STAGE_NAMES = {s.lower() for s in _WON_STAGES} | {"won"}
_LOST_STAGE_NAMES = {"lost", "cancelled"}
_OPEN_STATUSES = ("Draft", "Sent", "Negotiation")


def _stage_outcome(stage: Any, stages: Optional[list] = None) -> str:
    """"Won" / "Lost" when the stage closes the quotation, else "". A company workflow (`stages`, tenancy stage dicts)
    decides first: its terminal stages are won or lost as configured, its open stages stay open whatever they are
    called. A stage it doesn't list falls back to the built-in names."""
    if not isinstance(stage, str) or not stage.strip():
        return ""
    label = stage.strip()
    key = re.sub(r"[^a-z0-9]+", "_", label.lower()).strip("_")
    for s in stages or ():
        if s.get("key") == key or str(s.get("label") or "").strip().lower() == label.lower():
            return ("Won" if s.get("won") else "Lost") if s.get("terminal") else ""
    low = label.lower()
    return "Won" if low in _WON_STAGE_NAMES else "Lost" if low in _LOST_STAGE_NAMES else ""


def quote_status(q: dict, stages: Optional[list] = None) -> str:
    """The quotation's sales status: Draft / Sent / Negotiation (open), Won, Lost or Expired.

    - A stored closing status (Won, Lost, Expired, …) stands: it was set on purpose (an order conversion, an import).
    - A stored open status is written only by a revision, which "reopens the quote as Sent" without touching the
      stage. It stands, unless the quotation was moved to its stage after that revision (`stage_entered_at` later
      than `revised_at`): revised, then won, is won. Without both times it stands, as it always did.
    - Otherwise the stage decides when it closes the quotation (the workflow's Won / Lost, or `stages` when given).
    - Otherwise "Sent".
    Expiry is separate (quote_expired): a lapsed offer is neither won nor lost. Pure: reading never writes."""
    stored = q.get("status")
    stored = stored.strip() if isinstance(stored, str) else ""
    if stored and stored not in _OPEN_STATUSES:
        return stored
    outcome = _stage_outcome(q.get("stage"), stages)
    if stored and not (outcome and _stage_moved_after_revision(q)):
        return stored
    return outcome or "Sent"


def _quote_newest_key(q: dict) -> tuple:
    return (str(q.get("date") or ""), str(q.get("created_at") or ""), str(q.get("id") or ""))


def deal_division(q: dict) -> str:
    """The division a quotation sells for, as the primary rule compares it: trimmed, case-insensitive, '' for none."""
    return str((q or {}).get("division") or "").strip().lower()


def deal_key(q: dict) -> str:
    """The deal a quotation belongs to (docs/DATA_MODEL_FIXES.md "One primary quotation per lead and division"): its
    lead and its division. A walk-in who wants Furniture and D&W is one lead with two deals, each with its own primary
    quotation. '' for a quotation with no lead."""
    lid = str((q or {}).get("lead_id") or "")
    return f"{lid}|{deal_division(q)}" if lid else ""


def primary_quote_ids(open_quotes: Iterable[dict]) -> dict:
    """{deal_key: id of the deal's primary quotation} among OPEN quotations (docs/LEAD_TO_CASH.md "One primary quotation
    per lead", Salesforce's synced quote), one per lead and division: the one marked `is_primary`, else the newest."""
    by_deal: dict = {}
    for q in open_quotes or ():
        key = deal_key(q)
        if key:
            by_deal.setdefault(key, []).append(q)
    return {key: max([q for q in rows if q.get("is_primary")] or rows, key=_quote_newest_key).get("id", "")
            for key, rows in by_deal.items()}


def deal_closed(q: dict, closed: set) -> bool:
    """`closed` holds lead ids (the whole lead is over: lost, or won with no won quotation to say in which division)
    and deal keys (won in that division only)."""
    return str(q.get("lead_id") or "") in closed or deal_key(q) in closed


def closed_deals(leads: Iterable[dict], won_quotes: Iterable[dict], won_stages=(), lost_stages=()) -> list:
    """What leaves the pipeline: every lost lead; for a won lead, the divisions it was won in (deal keys of its won
    quotations), or the whole lead when none of its quotations is marked won."""
    won_keys = {deal_key(q) for q in won_quotes or () if deal_key(q)}
    won_by_lead = {k.split("|", 1)[0] for k in won_keys}
    out = set(won_keys)
    for lead in leads or ():
        lid, stage = str(lead.get("id") or ""), str(lead.get("stage") or "").strip().lower()
        if not lid:
            continue
        if stage in lost_stages or (stage in won_stages and lid not in won_by_lead):
            out.add(lid)
    return sorted(out)


def one_per_lead(open_quotes: Iterable[dict], closed_leads: Iterable[str] = (),
                 opportunities: Optional[Iterable[dict]] = None) -> list:
    """Of the OPEN quotations given, the ones the pipeline counts: each deal's (lead + division) primary quotation (its
    alternatives and older options left out), none for a deal already closed (`closed_leads`: lead ids and / or deal
    keys, see `closed_deals`), and every quotation with no lead. Keeps the order.

    `opportunities` (docs/DATA_MODEL_FIXES.md "Opportunities"): when given, a deal's opportunity decides: a Won / Lost
    one is closed, an open one counts its `primary_quote_id` (when that quotation is among those given). A deal with no
    opportunity yet (saved before the backfill) is worked out from its quotations as before."""
    rows = list(open_quotes or ())
    closed = {str(x) for x in closed_leads or () if x}
    primary = primary_quote_ids(rows)
    if opportunities is not None:
        ids = {q.get("id") for q in rows}
        for o in opportunities:
            key = str(o.get("deal_key") or "")
            if not key:
                continue
            if o.get("status") in ("Won", "Lost"):
                closed.add(key)
            elif o.get("primary_quote_id") in ids:
                primary[key] = o["primary_quote_id"]
    return [q for q in rows if not q.get("lead_id")
            or (not deal_closed(q, closed) and primary.get(deal_key(q)) == q.get("id"))]


def pipeline_quotes(quotes: Iterable[dict], stages: Optional[list] = None, closed_leads: Iterable[str] = ()) -> list:
    """The open quotations (quote_is_open) that make up the pipeline, each deal counted once (one_per_lead)."""
    return one_per_lead([q for q in quotes or () if quote_is_open(q, stages)], closed_leads)


def _stage_moved_after_revision(q: dict) -> bool:
    entered, revised = q.get("stage_entered_at"), q.get("revised_at")
    return isinstance(entered, str) and isinstance(revised, str) and bool(entered and revised) and entered > revised


MAX_QUOTE_TERMS = 30


def quote_terms(terms: Any, remarks: Any = "") -> tuple[list[str], str]:
    """(terms list, remarks text) kept in step. A list wins; an old quote
    with only a remarks block is read as one term per line."""
    if isinstance(terms, list):
        items = [re.sub(r"\s+", " ", str(t)).strip()[:500] for t in terms]
    else:
        items = [ln.strip(" •-\t") for ln in str(remarks or "").splitlines()]
    items = [t for t in items if t][:MAX_QUOTE_TERMS]
    return items, "\n".join(items)


def removed_terms(saved: list, new: list) -> list:
    """Saved points no longer present (each counted as often as it appears)."""
    left = list(new)
    missing = []
    for t in saved:
        if t in left:
            left.remove(t)
        else:
            missing.append(t)
    return missing


QUOTE_VALIDITY_DAYS = 30


def quote_valid_until(quote_date: Any, days: int = QUOTE_VALIDITY_DAYS) -> str:
    d = parse_date(quote_date) or date.today()
    return (d + timedelta(days=days)).isoformat()


def quote_expired(q: dict, today: Any = None, stages: Optional[list] = None) -> bool:
    """An open quote whose validity date has passed. Won/lost quotes never expire."""
    if not quote_is_open(q, stages):
        return False
    until = parse_date(q.get("valid_until"))
    ref = parse_date(today) if today else date.today()
    return bool(until and ref and until < ref)


def quote_is_open(q: dict, stages: Optional[list] = None) -> bool:
    return quote_status(q, stages) in _OPEN_STATUSES


def quote_age_days(q: dict) -> Optional[int]:
    return days_since(q.get("date"))


def quote_due_flag(q: dict) -> str:
    """'overdue' / 'stale' / '' — drives the ⚠ and ⏳ markers in the quote list."""
    if quote_status(q) in ("Won", "Lost"):
        return ""
    due = days_until(q.get("next_action_date"))
    if due is not None and due < 0:
        return "overdue"
    age = quote_age_days(q)
    if age is not None and age >= 3 and quote_status(q) == "Sent":
        return "stale"
    return ""


def sanitize_quote(q: dict) -> dict:
    """Idempotent backfill + corruption guard, run on every quote read."""
    if is_corrupt_money(q.get("value")):
        q["value"] = 0
    stage = q.get("stage")
    if isinstance(stage, (int, float)) or str(stage or "").isdigit():
        q["stage"] = "Quoted"
    q.setdefault("version", 1)
    if not q.get("status"):
        q["status"] = quote_status(q)
    return q


def enrich_quote(q: dict) -> dict:
    """Attach the derived fields the UI renders. Never persisted, computed per read."""
    q = sanitize_quote(dict(q))
    q["derived_status"] = quote_status(q)
    q["age_days"] = quote_age_days(q)
    q["due_flag"] = quote_due_flag(q)
    q["is_open"] = quote_is_open(q)
    return q


def quote_view_predicate(view: str, q: dict, me: str = "") -> bool:
    """The saved-view chips on the quote list."""
    if view in ("", "all"):
        return True
    status, age = quote_status(q), quote_age_days(q)
    if view == "myopen":
        return quote_is_open(q) and (q.get("by_user") == me or not me)
    if view == "awaiting":
        return status == "Sent" and age is not None and 3 <= age <= 7
    if view == "hot":
        return quote_is_open(q) and money(q.get("value")) > 200000
    if view == "overdue":
        due = days_until(q.get("next_action_date"))
        return quote_is_open(q) and (
            (due is not None and due < 0) or (status == "Sent" and age is not None and age > 7)
        )
    if view == "wonmtd":
        d = parse_date(q.get("date"))
        first = date.today().replace(day=1)
        return status == "Won" and d is not None and d >= first
    return True


# ------------------------------------------------------------- quote lines
# Doors & Windows quote in millimetres: square feet per opening = W×H / 90,000
# (the trade's own rounding of 92,903 mm² per sq ft, as on MADIO's quotes).
MM_PER_SFT = 90000


def calc_line(line: dict) -> dict:
    """sft = W×H×qty (feet in, square feet out); amount bills by area when there is one.
    A line with dim_unit "mm" takes W and H in millimetres (Doors & Windows):
    sft_each = W×H / MM_PER_SFT, sft = sft_each × qty.

    wastage_pct (MAP plasters, "area includes wastage") bills the measured
    area plus that much: sft_measured keeps the wall area as measured."""
    w, h = money(line.get("w")), money(line.get("h"))
    qty, rate = money(line.get("qty")), money(line.get("rate"))
    if line.get("dim_unit") == "mm":
        # The template bills the exact area (W×H / 90,000 × qty × rate); the 2-decimal figures are for display.
        exact = w * h / MM_PER_SFT if w > 0 and h > 0 else 0
        line["sft_each"] = round(exact, 2)
        line["sft"] = round(exact * (qty or 1), 2)
        line["amount"] = round((exact * (qty or 1) or qty or 0) * rate, 2)
        return line
    else:
        line["sft"] = round(w * h * (qty or 1), 2) if w > 0 and h > 0 else 0
        wastage = min(max(money(line.get("wastage_pct")), 0), 100)
        if wastage and line["sft"]:
            line["sft_measured"] = line["sft"]
            line["sft"] = round(line["sft"] * (1 + wastage / 100), 2)
    line["amount"] = round((line["sft"] or qty or 0) * rate, 2)
    return line


def markup_rate(cost_rate: Any, markup: Any) -> float:
    """Customer rate from the manufacturer's rate (Doors & Windows: MFG ₹/sft
    × the markup factor, 1.6 at MADIO)."""
    cost, factor = money(cost_rate), money(markup)
    return round(cost * factor, 2) if cost > 0 and factor > 0 else 0.0


def line_cost(line: dict, unit_cost: Any = None) -> float:
    """What a line costs MADIO: its MFG rate over the same base the rate bills
    (sft, else qty), or a stock item's landing price × qty."""
    base = money(line.get("sft")) or money(line.get("qty")) or 0
    w, h = money(line.get("w")), money(line.get("h"))
    if line.get("dim_unit") == "mm" and w > 0 and h > 0:
        base = w * h / MM_PER_SFT * (money(line.get("qty")) or 1)     # the exact area the amount bills, not 2 decimals
    if money(line.get("cost_rate")) > 0:
        return round(money(line["cost_rate"]) * base, 2)
    if unit_cost is not None and money(unit_cost) > 0:
        return round(money(unit_cost) * (money(line.get("qty")) or 1), 2)
    return 0.0


# ── P&L is stated before GST ───────────────────────────────────────────────
# GST charged to a customer is owed to the government and GST paid to a vendor
# is claimed back as input credit, so neither is income or cost. A record that
# doesn't say how much GST it carries (an imported sale) counts as booked.
def net_of_gst(doc: dict, gross_field: str = "value", tax_field: str = "tax_total") -> float:
    gross = money(doc.get(gross_field))
    tax = money(doc.get(tax_field))
    return round(gross - tax, 2) if 0 < tax < gross else gross


def po_cash_part(subtotal, billing_pct) -> float:
    """The part of a purchase paid in cash, off the vendor's bill. A PO "billed at 50%" carries half the real cost
    (plus GST on that half); the other half is the cash part: subtotal × (100 / billing % − 1). docs/PURCHASE_RECEIPT.md"""
    b = money(billing_pct)
    if not 0 < b < 100:
        return 0.0
    return round(money(subtotal) * (100 / b - 1), 2)


# ── The order every list comes in ───────────────────────────────────────────
# A list shows the record's own date (newest first), then its document number, so quotation AF-2611-012 sits above
# AF-2611-011 and today's work above last month's. Then when it was made and its id, so records of one day, or a batch
# loaded in one go (the go-live import stamps every record of a day alike), come in a steady order instead of however
# the database held them. Lists with no date are in code / name order. A record missing the field sorts last.
LIST_ORDER = {
    "visitors": [("date", -1)],
    "leads": [("date", -1), ("lead_id", -1)],
    "calls": [("date", -1)],
    "quotes": [("date", -1), ("quote_no", -1)],
    "opportunities": [("expected_close", -1), ("updated_at", -1)],
    "payment_allocations": [("date", -1), ("created_at", -1)],
    "assets": [("installed_on", -1), ("created_at", -1)],
    "site_visits": [("scheduled_at", -1), ("visit_no", -1)],
    "finish_selections": [("created_at", -1)],
    "sales": [("date", -1), ("sale_no", -1)],
    "credit_notes": [("date", -1), ("credit_note_no", -1)],
    "recycle_bin": [("deleted_at", -1)],
    "invoices": [("date", -1), ("invoice_no", -1)],
    "purchase_orders": [("date", -1), ("po_no", -1)],
    "manufacturer_orders": [("date", -1), ("order_code", -1)],
    "vendor_rfqs": [("date", -1), ("rfq_no", -1)],
    "order_sheets": [("date", -1), ("sheet_no", -1)],
    "dw_price_lists": [("price_date", -1), ("created_at", -1)],
    "delivery_challans": [("date", -1), ("dc_no", -1)],
    "payments": [("date", -1), ("payment_id", -1)],
    "finance_payments": [("date", -1)],
    "stock_movements": [("date", -1), ("movement_no", -1)],
    "material_receipts": [("date", -1), ("receipt_no", -1)],
    "stock_transfers": [("date", -1), ("transfer_no", -1)],
    "product_sets": [("name", 1)],
    "samples": [("record_type", 1), ("name", 1)],
    "sample_checkouts": [("out_date", -1), ("created_at", -1)],
    "petty_cash": [("date", -1)],
    "cashbook_entries": [("date", -1)],
    "cashbook_transactions": [("date", -1)],
    "meets": [("date", -1), ("start_time", -1)],
    "projects": [("project_no", -1)],
    "service_tickets": [("visit_date", -1)],
    "site_surveys": [("survey_date", -1)],
    "customers": [("code", -1)],
    "vendors": [("code", 1)],
    "inventory": [("sku", 1)],
    "architects": [("name", 1)],
    "contacts": [("name", 1)],
    "feedback_requests": [("created_at", -1)],
    "payment_reminder_log": [("at", -1)],
    "teams": [("name", 1)],
    "roles": [("name", 1)],
    "sites": [("name", 1)],
    "floors": [("name", 1)],
}


def list_order(collection: str) -> list:
    """The sort for a collection's list: LIST_ORDER, then newest made first, then id (a fixed last word)."""
    spec = list(LIST_ORDER.get(collection, []))
    have = {f for f, _ in spec}
    return spec + [(f, -1) for f in ("created_at", "id") if f not in have]


COST_SPLITS = ("value", "qty", "equal")


def po_extra_total(po: dict) -> float:
    """Costs on top of the vendor's bill that belong in the stock's landing cost (transport, unloading, ...)."""
    return round(sum(max(money(c.get("amount")), 0) for c in (po.get("extra_costs") or []) if isinstance(c, dict)), 2)


def _cost_parts(po: dict) -> tuple:
    """(lines, each line's real value, which lines are charges, the pool the charges and extra costs make)."""
    lines = [ln for ln in (po.get("line_items") or [])]
    share = money(po.get("billing_pct")) or 100
    gross = (lambda v: v * 100 / share) if 0 < share < 100 else (lambda v: v)
    amounts = [gross(po_line_amount(ln)) for ln in lines]
    charge = [bool(ln.get("is_charge")) for ln in lines]
    if all(charge):
        charge = [False] * len(lines)
    return lines, amounts, charge, sum(a for a, c in zip(amounts, charge) if c) + po_extra_total(po)


def po_spread_pool(po: dict) -> float:
    """What gets spread over the products: the charge lines (real value) plus the extra costs."""
    return round(_cost_parts(po)[3], 2)


def po_landing_units(po: dict) -> list:
    """One unit's real cost before GST for every PO line, in line order (0 for a charge line, which is not stock).

    - A product line costs its billed value grossed up by the PO's billed share (billed at 50% -> x 2).
    - A line marked as a charge (`is_charge`: the vendor billed transport, packing, loading ...) is not stock: its
      value, grossed up the same way, and the PO's own extra costs (`extra_costs`, real amounts) are one pool,
      spread over the product lines by `cost_split`: "value" (each line's share of the products' real value, the
      default), "qty" (per unit) or "equal" (the same amount for every product line). The per-unit figure divides a
      line's share by its qty.
    With no product line at all (everything is a charge) the lines are all treated as products: nothing to spread over.
    Over the product lines, qty x unit adds up to the PO's real cost (`landing_total`) plus the extra costs, to the paisa
    per unit. docs/PURCHASE_RECEIPT.md"""
    lines, amounts, charge, pool = _cost_parts(po)
    products = [i for i, c in enumerate(charge) if not c]
    split = po.get("cost_split") if po.get("cost_split") in COST_SPLITS else "value"
    weights = {"value": [amounts[i] for i in products],
               "qty": [money(lines[i].get("qty")) or 1 for i in products],
               "equal": [1.0 for _ in products]}[split]
    if sum(weights) <= 0:                         # products with no value: spread by quantity instead
        weights = [money(lines[i].get("qty")) or 1 for i in products]
    total_w = sum(weights) or 1.0
    out = [0.0] * len(lines)
    for i, w in zip(products, weights):
        qty = money(lines[i].get("qty")) or 1
        out[i] = round((amounts[i] + pool * w / total_w) / qty, 2)
    return out


def po_net(po: dict) -> float:
    """A purchase order's cost before GST: the billed value plus its cash part."""
    cash = money(po.get("cash_part"))
    if po.get("subtotal") not in (None, "") and money(po.get("subtotal")) > 0:
        return round(money(po.get("subtotal")) + cash, 2)
    return round(net_of_gst(po, "grand_total", "tax_total") + cash, 2)


def po_payable(po: dict) -> float:
    """What a purchase order costs to pay off: the vendor's bill with GST plus the cash part."""
    return round(money(po.get("grand_total")) + money(po.get("cash_part")), 2)


def mo_net(mo: dict) -> float:
    """A vendor (manufacturer) order's cost before GST."""
    if money(mo.get("actual_amount")) > 0:
        return money(mo.get("actual_amount"))
    return net_of_gst(mo, "final_total", "tax_amount")


def lines_subtotal(lines: Iterable[dict]) -> float:
    return round(sum(money(l.get("amount")) for l in lines), 2)


def needs_approval(subtotal: float, discount: float) -> bool:
    return subtotal > 0 and money(discount) > subtotal * APPROVAL_DISC_PCT / 100


# ---- A line's own discount (Furniture: unit price, discount %, "After Discount") ----
# The line keeps its list price in `mrp` and the discounted price in `rate`, so its amount, the quotation's
# subtotal and everything made from it (order, invoice, P&L) are already after the discount.

def discounted_rate(list_rate: Any, discount_pct: Any) -> float:
    return round(money(list_rate) * (1 - min(max(money(discount_pct), 0), 100) / 100), 2)


def line_list_amount(line: dict) -> float:
    """What the line comes to at its list price (its amount before its own discount)."""
    if money(line.get("discount_pct")) <= 0 or money(line.get("mrp")) <= 0:
        return money(line.get("amount"))
    return calc_line({**line, "rate": money(line["mrp"])})["amount"]


def lines_list_total(lines: Iterable[dict]) -> float:
    return round(sum(line_list_amount(l) for l in lines), 2)


def lines_over_discount(lines: Iterable[dict], limit: Any) -> list:
    """[(line id, discount %)] for lines discounted past the company's limit, in a stable order."""
    cap = money(limit)
    return sorted((str(l.get("id") or ""), round(money(l.get("discount_pct")), 2))
                  for l in lines if money(l.get("discount_pct")) > cap)


def discount_sig(over: list) -> str:
    return ";".join(f"{i}:{p:g}" for i, p in over)


def discounts_covered(approved_sig: str, over: list) -> bool:
    """Was every over-limit line discount signed off at this % or more? (Lowering one needs no new sign-off;
    raising one, or discounting another line, does.)"""
    ok = {}
    for part in str(approved_sig or "").split(";"):
        line_id, _, pct = part.rpartition(":")
        if line_id:
            ok[line_id] = money(pct)
    return all(ok.get(i, 0) >= p for i, p in over)


# A purchase order committing more than this needs admin/accountant sign-off
# before it can leave Draft — same shape as the quote discount gate above,
# but keyed on absolute spend rather than a discount percentage since a PO
# has no "reasonable default" price to discount against.
PO_APPROVAL_AMOUNT = 100_000


def po_needs_approval(grand_total: float) -> bool:
    return money(grand_total) > PO_APPROVAL_AMOUNT


# A petty-cash *outflow* past this amount needs sign-off before it's trusted
# — mirrors the Cashbook CASH_OUT approval pattern already used elsewhere.
PETTY_CASH_APPROVAL_AMOUNT = 5_000


def petty_cash_needs_approval(kind: str, amount: float) -> bool:
    return str(kind or "") == "Out" and money(amount) > PETTY_CASH_APPROVAL_AMOUNT


# prompt_2_attendance_payroll_link.md's payroll approval gate: a payroll
# period with unresolved attendance exceptions (late/missing-punch/etc.)
# can't move to Approved without an explicit override. Pure predicate —
# api_hr.py owns the DB read and the override/audit logic.
def payroll_approval_blocked(attendance_exceptions: list) -> bool:
    return bool(attendance_exceptions)


def quote_total(subtotal: float, discount: float, tax_pct: float,
                transport: float = 0, round_to: float = 0, *,
                tax_transport: bool = False, discount_pct: Any = None, round_mode: str = "nearest",
                deal_price: Any = None, deal_basis: str = "incl") -> dict:
    """Roll lines → subtotal → discount → tax → grand total.

    Discount is an absolute ₹, or with `discount_pct` that percentage of the
    subtotal ("Less : Discount 10%" on the Doors & Windows quotation), so it
    follows the lines as they change.

    `transport` (transport / handling, H&T) is added after the discount.
    With `tax_transport` GST is charged on it too ("18% GST on all applicable
    charges": Doors & Windows); without, it is added untaxed (Furniture's H&T).
    `round_to` (e.g. 1 or 100) rounds the grand total to that many rupees
    and reports the difference as round_off; 0 keeps the exact figure.
    `round_mode` "down" rounds down to that step (the Doors & Windows template: ROUNDDOWN(total, -2)),
    otherwise to the nearest.
    `before_tax` is taxable value + transport: the "GST extra" total MAP prints.

    `deal_price` closes the deal at a round figure ("₹5,00,000 all-in", docs/QUOTATIONS.md "Deal price"): the
    discount is worked back so the grand total (`deal_basis` "incl", with GST) or the total before GST ("excl")
    comes to exactly that figure, and follows the lines as they change. It replaces `discount` / `discount_pct`.
    An incl. GST deal is not rounded again (it is already the figure agreed); `deal_met` is False when the lines
    come to less than the deal price, or the price is below what transport alone costs."""
    sub = round(money(subtotal), 2)
    carriage = round(max(money(transport), 0), 2)
    rate = money(tax_pct) / 100
    deal = round(money(deal_price), 2) if deal_price not in (None, "") else 0.0
    deal = max(deal, 0.0)
    basis = "excl" if str(deal_basis or "").lower().startswith("excl") else "incl"
    tax_of = lambda taxable: round((taxable + (carriage if tax_transport else 0)) * money(tax_pct) / 100, 2)  # noqa: E731
    pct = 0
    if deal:
        if basis == "excl":
            disc = round(sub - (deal - carriage), 2)
        else:
            want = (deal - carriage * (1 + (rate if tax_transport else 0))) / (1 + rate)
            disc = round(sub - want, 2)
            # GST is worked to the paisa, so a nearby discount may land on the figure exactly; take it if so.
            for d in sorted((round(disc + k / 100, 2) for k in range(-3, 4)), key=lambda d: abs(d - disc)):
                if round(sub - d + tax_of(round(sub - d, 2)) + carriage, 2) == deal:
                    disc = d
                    break
    else:
        pct = min(max(money(discount_pct), 0), 100) if discount_pct not in (None, "") else 0
        disc = round(sub * pct / 100, 2) if pct else money(discount)
    met = not deal or 0 <= disc <= sub
    disc = min(max(disc, 0), sub)               # a discount never exceeds the subtotal
    taxable = round(sub - disc, 2)
    tax = tax_of(taxable)
    total = round(taxable + tax + carriage, 2)
    step = money(round_to)
    if deal and basis == "incl":
        # The agreed figure is the total; any paisa GST leaves over shows as round off.
        rounded = deal if met and abs(deal - total) < 1 else total
    elif step > 0:
        rounded = round((math.floor(round(total / step, 6)) if round_mode == "down" else round(total / step)) * step, 2)
    else:
        rounded = total
    out = {"subtotal": sub, "discount": round(disc, 2), "discount_pct": pct, "tax_total": tax,
           "transport": carriage, "tax_on_transport": bool(tax_transport),
           "before_tax": round(taxable + carriage, 2), "round_off": round(rounded - total, 2),
           "grand_total": rounded, "value": round(taxable, 2)}
    if deal:
        out.update(deal_price=deal, deal_basis=basis, deal_met=met,
                   deal_discount_pct=round(disc / sub * 100, 2) if sub else 0)
    return out


# ── payment schedule ───────────────────────────────────────────────────────
# A division's payment terms as stages with amounts, e.g. Doors & Windows:
# orders above ₹1,00,000 pay 70% with the PO, 20% before dispatch, 10% after
# delivery; smaller orders 100% in advance. `plans` is [{"above": ₹,
# "stages": [{"label", "pct"}]}], most specific (highest `above`) first.
def payment_schedule(total: Any, plans: Iterable[dict]) -> list[dict]:
    amount = round(money(total), 2)
    if amount <= 0:
        return []
    plan = next((p for p in sorted(plans or [], key=lambda p: -money(p.get("above")))
                 if amount > money(p.get("above"))), None)
    stages = [s for s in (plan or {}).get("stages") or [] if money(s.get("pct")) > 0]
    if not stages:
        return []
    out, left = [], amount
    for i, s in enumerate(stages):
        part = left if i == len(stages) - 1 else round(amount * money(s["pct"]) / 100)
        left = round(left - part, 2)
        out.append({"label": str(s.get("label") or f"Stage {i + 1}"), "pct": money(s["pct"]),
                    "amount": round(part, 2)})
    return out


# --------------------------------------------------------- purchase orders
# Deliberately NOT quote_total() above: that one applies a single tax_pct to
# the whole document, which is right for a customer quote but wrong for a PO,
# where each line carries its own HSN/SAC and therefore its own GST slab (a
# plywood line at 18% and a hardware line at 28% on one order). Rolling those
# up with one rate would misstate the tax payable to the vendor.
def po_line_amount(line: dict) -> float:
    """Net-of-discount line value, before tax."""
    gross = money(line.get("qty")) * money(line.get("rate"))
    return round(gross * (1 - money(line.get("discount_pct")) / 100), 2)


def po_totals(lines: Iterable[dict]) -> dict:
    """Roll PO lines up, taxing each at its own rate. `tax_breakup` is per
    slab so the PDF can print the GST summary a vendor invoice is matched
    against."""
    subtotal = tax_total = 0.0
    by_slab: dict[float, float] = {}
    for line in lines or []:
        amount = po_line_amount(line)
        rate = money(line.get("tax_pct"))
        tax = round(amount * rate / 100, 2)
        subtotal += amount
        tax_total += tax
        by_slab[rate] = round(by_slab.get(rate, 0.0) + tax, 2)
    subtotal = round(subtotal, 2)
    tax_total = round(tax_total, 2)
    return {
        "subtotal": subtotal,
        "tax_total": tax_total,
        "grand_total": round(subtotal + tax_total, 2),
        "tax_breakup": [{"rate": r, "tax": t} for r, t in sorted(by_slab.items())],
    }


# --------------------------------------------------------------- invoices
# Same per-line, per-slab GST rollup as po_totals() (a furniture line at 18%
# and a hardware line at 28% on one invoice must not be blended into a single
# rate), but split into CGST/SGST (intrastate) or IGST (interstate) the way
# an Indian tax invoice is legally required to show it. Computed server-side
# and never trusted from the client, same precedent as po_totals().
def invoice_totals(lines: Iterable[dict], is_igst: bool) -> dict:
    subtotal = tax_total = discount_total = 0.0
    by_slab: dict[float, float] = {}
    for line in lines or []:
        gross = money(line.get("qty")) * money(line.get("rate"))
        amount = po_line_amount(line)  # net of line discount — unit-agnostic (sqft/rft is just qty)
        discount_total += gross - amount
        rate = money(line.get("tax_pct"))
        tax = round(amount * rate / 100, 2)
        subtotal += amount
        tax_total += tax
        by_slab[rate] = round(by_slab.get(rate, 0.0) + tax, 2)
    subtotal = round(subtotal, 2)
    tax_total = round(tax_total, 2)
    igst = tax_total if is_igst else 0.0
    cgst = 0.0 if is_igst else round(tax_total / 2, 2)
    sgst = 0.0 if is_igst else round(tax_total - cgst, 2)
    # Invoice value is rounded to the rupee with a visible round-off line, as
    # on most GST invoices: paise-rounded taxable + tax can't always land on
    # a whole-rupee price (e.g. 3,02,900 incl. 18% GST).
    exact = round(subtotal + tax_total, 2)
    total = float(round(exact))
    return {
        "subtotal": subtotal,
        "discount_total": round(max(0.0, discount_total), 2),
        "cgst": cgst, "sgst": sgst, "igst": igst,
        "round_off": round(total - exact, 2),
        "total": total,
        "tax_breakup": [{"rate": r, "tax": t} for r, t in sorted(by_slab.items())],
    }


def next_invoice_no(existing: Iterable[dict], prefix: str, fy: str) -> str:
    """PREFIX/26-27/0001: one running series per financial year."""
    fy_short = fy[2:] if len(fy) == 7 else fy          # '2026-27' -> '26-27'
    stem = f"{prefix or 'INV'}/{fy_short}/"
    top = 0
    for inv in existing:
        no = str(inv.get("invoice_no") or "")
        if no.startswith(stem):
            m = re.search(r"(\d+)\s*$", no)
            if m:
                top = max(top, int(m.group(1)))
    return f"{stem}{top + 1:04d}"


def is_interstate(place_of_supply: Any, home_state: Any) -> bool:
    pos = str(place_of_supply or "").strip().lower()
    home = str(home_state or "").strip().lower()
    return bool(pos and home and pos != home)


def invoice_payment_state(total: Any, paid: Any, status: Any, credited: Any = 0) -> dict:
    """paid/balance/status from the money actually received. Paid is never a
    typed-in status: it follows the balance, and a cancelled invoice stays so.
    `credited` is what its credit notes took off (docs/CREDIT_NOTES.md): the
    customer owes the total less that."""
    t, p = max(0.0, money(total) - money(credited)), max(0.0, money(paid))
    p = min(p, t) if t > 0 else p
    balance = round(max(0.0, t - p), 2)
    st = str(status or "Draft")
    # A Draft stays a Draft however much is received: issuing a tax invoice is a deliberate step (it locks the
    # invoice, takes its stock out and queues it for Tally), never a side effect of a payment. Once issued, Paid
    # follows the balance (Business Central: only a posted invoice is settled).
    if st not in ("Cancelled", "Draft"):
        if t > 0 and balance == 0:
            st = "Paid"
        elif st == "Paid":
            st = "Sent"
    return {"paid": round(p, 2), "balance": balance, "status": st}


def _taxable_for_total(total: float, tax_pct: float) -> float:
    """The paise-exact pre-tax amount whose GST brings it to `total` (taxable
    and tax are each rounded to paise, so a plain division can be a paisa off).
    Falls back to the nearest when no exact amount exists."""
    if not tax_pct:
        return round(total, 2)
    guess = round(total / (1 + tax_pct / 100), 2)
    best = guess
    for delta in (0, -1, 1, -2, 2, -3, 3):
        t = round(guess + delta / 100, 2)
        if round(t + round(t * tax_pct / 100, 2), 2) == round(total, 2):
            return t
    return best


def invoice_lines_from_sale(sale_lines: Iterable[dict], discount: Any, tax_pct: Any,
                            fallback_value: Any, fallback_label: str, transport: Any = 0,
                            transport_tax_pct: Any = 0) -> list[dict]:
    """Quote/sale lines (w/h/sft, rate, amount) -> invoice LineItems. The
    quote's absolute discount is spread as the same % on every line so the
    invoice total matches the quote's grand total. Transport carries GST
    (transport_tax_pct) when the quotation's division taxes it."""
    lines = [calc_line(dict(l)) for l in sale_lines or []]
    subtotal = lines_subtotal(lines)
    tax = money(tax_pct)
    # Kept unrounded: rounding the % or the back-computed rate drifts the
    # invoice total off the quote by a paisa.
    disc_pct = min(money(discount), subtotal) / subtotal * 100 if subtotal > 0 else 0
    out = []
    for l in lines:
        by_area = money(l.get("sft")) > 0
        qty = money(l.get("sft")) if by_area else (money(l.get("qty")) or 1)
        out.append({
            "sku": str(l.get("sku") or ""), "hsn": str(l.get("hsn") or ""),
            "description": str(l.get("description") or l.get("item") or l.get("name") or "Item"),
            "qty": qty, "rate": money(l.get("rate")),
            "unit": "sqft" if by_area else str(l.get("unit") or ""),
            "discount_pct": disc_pct, "tax_pct": tax,
        })
    if out and money(transport) > 0:
        out.append({"sku": "", "hsn": "996511", "description": "Transport / Handling", "qty": 1,
                    "rate": round(money(transport), 2), "unit": "", "discount_pct": 0,
                    "tax_pct": money(transport_tax_pct)})
    if not out:
        base = money(fallback_value)
        out = [{"sku": "", "hsn": "", "description": fallback_label, "qty": 1,
                "rate": _taxable_for_total(base, tax),
                "unit": "", "discount_pct": 0, "tax_pct": tax}]
    return out


# ---------------------------------------------------------------- payroll
# Statutory deductions are per-company switches (all off by default): a
# business turns on what it is registered for. Rates are the current Indian
# defaults and stay editable in the policy.
PAYROLL_POLICY_DEFAULTS = {
    "basic_pct": 50.0,            # basic as % of gross
    "hra_pct_of_basic": 40.0,     # HRA as % of basic (non-metro default)
    "pf_enabled": False, "pf_rate": 12.0, "pf_employer_rate": 12.0, "pf_wage_ceiling": 15000.0,
    "esi_enabled": False, "esi_rate": 0.75, "esi_employer_rate": 3.25, "esi_gross_limit": 21000.0,
    "pt_enabled": False,
    # Telangana slabs: gross up to 15,000 nil; 15,001-20,000 Rs 150; above Rs 200.
    "pt_slabs": [{"upto": 15000, "amount": 0}, {"upto": 20000, "amount": 150}, {"upto": None, "amount": 200}],
}


def payroll_policy_from(doc: Optional[dict]) -> dict:
    out = {**PAYROLL_POLICY_DEFAULTS, "pt_slabs": list(PAYROLL_POLICY_DEFAULTS["pt_slabs"])}
    for k, v in (doc or {}).items():
        if k not in out:
            continue
        if isinstance(out[k], bool):
            out[k] = bool(v)
        elif k == "pt_slabs":
            slabs = []
            for sl in v or []:
                upto = sl.get("upto") if isinstance(sl, dict) else None
                slabs.append({"upto": money(upto) if upto not in (None, "") else None,
                              "amount": money((sl or {}).get("amount"))})
            out[k] = slabs or out[k]
        else:
            out[k] = max(0.0, money(v))
    return out


def professional_tax(gross: Any, slabs: Iterable[dict]) -> float:
    g = money(gross)
    if g <= 0:
        return 0.0
    for sl in slabs:
        if sl.get("upto") is None or g <= money(sl.get("upto")):
            return money(sl.get("amount"))
    return 0.0


def payroll_statutory(gross: Any, policy: dict) -> dict:
    """Salary split and statutory deductions for one month's earned gross."""
    g = round(money(gross), 2)
    basic = round(g * money(policy.get("basic_pct")) / 100, 2)
    hra = round(min(basic * money(policy.get("hra_pct_of_basic")) / 100, g - basic), 2)
    special = round(max(0.0, g - basic - hra), 2)
    pf_wage = min(basic, money(policy.get("pf_wage_ceiling")) or basic)
    pf_emp = pf_er = esi_emp = esi_er = pt = 0.0
    if policy.get("pf_enabled"):
        pf_emp = round(pf_wage * money(policy.get("pf_rate")) / 100)
        pf_er = round(pf_wage * money(policy.get("pf_employer_rate")) / 100)
    if policy.get("esi_enabled") and 0 < g <= money(policy.get("esi_gross_limit")):
        esi_emp = math.ceil(g * money(policy.get("esi_rate")) / 100)
        esi_er = math.ceil(g * money(policy.get("esi_employer_rate")) / 100)
    if policy.get("pt_enabled"):
        pt = professional_tax(g, policy.get("pt_slabs") or [])
    return {
        "basic": basic, "hra": hra, "special_allowance": special,
        "pf_employee": float(pf_emp), "pf_employer": float(pf_er),
        "esi_employee": float(esi_emp), "esi_employer": float(esi_er),
        "professional_tax": float(pt),
        "statutory_deductions": float(pf_emp + esi_emp + pt),
        "employer_contributions": float(pf_er + esi_er),
    }


PAYROLL_TRANSITIONS = {"Draft": {"Approved"}, "Approved": {"Draft", "Paid"}, "Paid": set()}


def payroll_cost(period: dict) -> float:
    """What a paid payroll period costs the company. Commission incentives are
    excluded: the P&L already counts them on the incentives line."""
    return round(money(period.get("gross_pay")) + money(period.get("bonuses"))
                 + money(period.get("employer_contributions")), 2)


# ------------------------------------------------------------- D&W surveys
def calc_opening(opening: dict) -> dict:
    """W and H are captured in INCHES in the field; area is square feet."""
    w, h = money(opening.get("w")), money(opening.get("h"))
    qty = money(opening.get("qty"))
    opening["area"] = round(w * h * (qty or 1) / 144, 2) if w > 0 and h > 0 else 0
    return opening


# --------------------------------------------------------------- reporting
def report_range(period: str) -> tuple[Optional[date], date, str]:
    """(start, end, label). Weeks start Monday. start=None means all time."""
    today = date.today()
    dow = today.weekday()  # Monday = 0
    if period == "thisweek":
        s = today - timedelta(days=dow)
        return s, today, f"This Week ({s:%d %b} → today)"
    if period == "lastweek":
        e = today - timedelta(days=dow + 1)
        s = e - timedelta(days=6)
        return s, e, f"Last Week ({s:%d %b} – {e:%d %b})"
    if period == "thismonth":
        s = today.replace(day=1)
        return s, today, f"This Month ({s:%B %Y})"
    if period == "lastmonth":
        e = today.replace(day=1) - timedelta(days=1)
        s = e.replace(day=1)
        return s, e, f"Last Month ({s:%B %Y})"
    return None, today, "All Time"


def _blank_row() -> dict:
    return {"leads": 0, "quotes": 0, "qval": 0.0, "won": 0, "wval": 0.0, "collected": 0.0, "due": 0.0}


def build_report(period, leads, quotes, sales, payments) -> dict:
    """Division rollup for the period. Outstanding is deliberately all-time, not periodised —
    an open balance does not stop being owed because the week rolled over."""
    start, end, label = report_range(period)

    def in_range(value) -> bool:
        d = parse_date(value)
        if not d:
            return False
        return (start is None or d >= start) and d <= end

    rows = {d: _blank_row() for d in DIVISIONS + ["Other", "TOTAL"]}

    def add(division, key, amount):
        rows[norm_division(division)][key] += amount
        rows["TOTAL"][key] += amount

    for l in leads:
        if in_range(l.get("intake_date") or l.get("date")):
            add(l.get("division"), "leads", 1)
    for q in quotes:
        if in_range(q.get("date")):
            add(q.get("division"), "quotes", 1)
            add(q.get("division"), "qval", money(q.get("value")))
    for s in sales:
        if in_range(s.get("date")):
            add(s.get("division"), "won", 1)
            add(s.get("division"), "wval", money(s.get("value")))
            add(s.get("division"), "collected", money(s.get("paid")))
        add(s.get("division"), "due", max(0.0, money(s.get("balance"))))
    for p in payments:
        if in_range(p.get("date")) and p.get("direction") != "Refund":
            add(p.get("division"), "collected", money(p.get("amount")))

    return {"period": period, "label": label,
            "start": start.isoformat() if start else None, "end": end.isoformat(),
            "divisions": rows}


def whatsapp_summary(report: dict) -> str:
    """The WhatsApp-pasteable digest the team sends every Monday."""
    rows, icons = report["divisions"], {"Furniture": "🛋", "MAP": "🎨", "D&W": "🚪"}

    def fmt(n: float) -> str:
        n = float(n or 0)
        if abs(n) >= 1e7:
            return f"₹{n / 1e7:.2f}Cr"
        if abs(n) >= 1e5:
            return f"₹{n / 1e5:.2f}L"
        if abs(n) >= 1e3:
            return f"₹{n / 1e3:.1f}k"
        return f"₹{n:.0f}"

    lines = [f"📊 *MADIO {report['label']}*"]
    for d in DIVISIONS:
        r = rows[d]
        if not any((r["leads"], r["quotes"], r["won"], r["collected"])):
            continue
        lines.append(
            f"{icons[d]} *{d}*: {r['leads']} leads | {r['quotes']} quotes ({fmt(r['qval'])})"
            f" | {r['won']} sales ({fmt(r['wval'])}) | collected {fmt(r['collected'])}"
        )
    t = rows["TOTAL"]
    lines += [
        "━━━━━━━━━",
        f"Σ *TOTAL*: {t['leads']} leads | {t['quotes']} quotes ({fmt(t['qval'])})"
        f" | {t['won']} sales ({fmt(t['wval'])}) | collected {fmt(t['collected'])}",
        f"⚠ Outstanding: {fmt(t['due'])}",
    ]
    return "\n".join(lines)


# ------------------------------------------------------------- outstanding
AGING_BUCKETS = ["0-30", "31-60", "61-90", "90+"]


def aging_bucket(days: Optional[int]) -> str:
    if days is None:
        return "90+"
    if days <= 30:
        return "0-30"
    if days <= 60:
        return "31-60"
    if days <= 90:
        return "61-90"
    return "90+"


def sale_phone(sale: dict, quotes_by_no: dict) -> str:
    """Imported won-deals carry no phone of their own; fall back to the linked quote.
    Without this, payment reminders silently reach nobody."""
    direct = norm_phone(sale.get("phone"))
    if len(direct) >= 10:
        return direct
    ref = sale.get("quote_ref")
    if ref and ref in quotes_by_no:
        return norm_phone(quotes_by_no[ref].get("phone"))
    return ""


def balance_is_meaningful(sale: dict) -> bool:
    """Legacy rows carry paid=0, bal=0 meaning 'settled, never itemised'. Recomputing
    balance = value - paid on those resurrects lakhs of phantom outstanding, so a
    zero-paid legacy row is never treated as a balance discrepancy."""
    return money(sale.get("paid")) > 0


# ------------------------------------------------------------------ alerts
def build_alerts(leads, sales, quotes, inventory, max_no_date: int = 25) -> list[dict]:
    """Grouped follow-up + money + stock alerts, ordered overdue → today → week → money → nodate."""
    alerts: list[dict] = []
    follow_ups = []

    for l in leads:
        if str(l.get("stage") or "") in LEAD_CLOSED:
            continue
        follow_ups.append({
            "name": l.get("name"), "phone": l.get("phone"),
            "date": l.get("next_action_date"), "stage": l.get("stage"),
            "src": f"Lead ({l.get('source') or ''})", "coll": "leads", "id": l.get("id"),
        })

    no_date = 0
    for f in follow_ups:
        first = str(f.get("name") or "").split(" ")[0]
        base = {"name": f["name"], "phone": f["phone"], "coll": f["coll"], "record_id": f["id"]}
        if f["date"]:
            diff = days_until(f["date"])
            if diff is None:
                continue
            if diff < 0:
                alerts.append({**base, "group": "overdue", "severity": "danger", "icon": "🔴",
                               "title": f["name"],
                               "detail": f"{f['src']} · was due {abs(diff)}d ago · stage: {f.get('stage') or '—'}",
                               "wa_text": f"Hi {first}, hope you are doing well. Following up on your enquiry — can we schedule a visit?"})
            elif diff == 0:
                alerts.append({**base, "group": "today", "severity": "warn", "icon": "⚡",
                               "title": f["name"],
                               "detail": f"{f['src']} · follow-up today · stage: {f.get('stage') or '—'}",
                               "wa_text": f"Hi {first}, today is our scheduled follow-up. How can we assist you?"})
            elif diff <= 7:
                alerts.append({**base, "group": "week", "severity": "info", "icon": "📅",
                               "title": f["name"],
                               "detail": f"{f['src']} · due in {diff}d · stage: {f.get('stage') or '—'}",
                               "wa_text": f"Hi {first}, just a reminder — we have a follow-up scheduled."})
        elif str(f.get("stage") or "") in ("New", "New Lead", "Follow-Up", "Contacted", "Qualified"):
            no_date += 1
            if no_date <= max_no_date:
                alerts.append({**base, "group": "nodate", "severity": "info", "icon": "🆕",
                               "title": f["name"],
                               "detail": f"{f['src']} · stage {f.get('stage')} · no follow-up date — set one"})
    if no_date > max_no_date:
        alerts.append({"group": "nodate", "severity": "info", "icon": "🆕",
                       "title": f"… and {no_date - max_no_date} more without a date",
                       "detail": "Open Leads to triage the rest"})

    quotes_by_no = {q.get("quote_no"): q for q in quotes if q.get("quote_no")}
    for s in sales:
        bal = money(s.get("balance"))
        if bal <= 50000:
            continue
        first = str(s.get("customer") or "").split(" ")[0]
        alerts.append({"group": "money", "severity": "danger", "icon": "⚠",
                       "title": f"{s.get('customer')} — balance ₹{bal:,.0f}",
                       "detail": f"{s.get('sale_no')} · sale value ₹{money(s.get('value')):,.0f} · {s.get('stage') or ''}",
                       "coll": "sales", "record_id": s.get("id"),
                       "phone": sale_phone(s, quotes_by_no), "name": s.get("customer"),
                       "amount": bal,
                       "wa_text": f"Hi {first}, this is a friendly reminder about the pending balance of "
                                  f"₹{bal:,.0f} for your order {s.get('sale_no')}. Please let us know a "
                                  f"convenient time for payment."})

    for q in quotes:
        if money(q.get("value")) <= 200000:
            continue
        if str(q.get("stage") or "") not in ("Quoted", "Site Not Ready", "Rescheduled"):
            continue
        first = str(q.get("customer") or "").split(" ")[0]
        alerts.append({"group": "money", "severity": "warn", "icon": "💰",
                       "title": f"₹{money(q.get('value')):,.0f} quote unclosed — {q.get('customer')}",
                       "detail": f"{q.get('quote_no')} · {q.get('stage')} · {q.get('by_user') or ''}",
                       "coll": "quotes", "record_id": q.get("id"),
                       "phone": norm_phone(q.get("phone")), "name": q.get("customer"),
                       "wa_text": f"Hi {first}, this is {q.get('by_user') or 'MADIO'}. Following up on your "
                                  f"quote {q.get('quote_no')}. Can we discuss next steps?"})

    # Pieces still free to sell (on the one status list) that came in 90+ days ago.
    dead = [i for i in inventory
            if suggest_stock_status(i.get("status")) in SELLABLE_STATUSES and money(i.get("qty", 1)) > 0
            and (days_since(i.get("date_added") or str(i.get("created_at") or "")[:10]) or 0) >= 90]
    if dead:
        idle = sum(money(i.get("mrp")) * max(money(i.get("qty", 1)), 1) for i in dead)
        alerts.append({"group": "money", "severity": "warn", "icon": "📦",
                       "title": f"Dead stock: {len(dead)} items unsold 90+ days",
                       "detail": f"₹{idle:,.0f} MRP idle — see Inventory Analytics"})

    order = {"overdue": 0, "today": 1, "week": 2, "money": 3, "nodate": 4}
    alerts.sort(key=lambda a: order.get(a.get("group"), 9))
    return alerts


# ----------------------------------------------------------------- journey
def build_journey(phone: Any, *, visitors, leads, quotes, sales, payments, activities) -> dict:
    """Customer-360: every record for one phone number, on one timeline.
    Phone is the only identifier shared by all six datasets."""
    key = phone_key(phone)
    if not key:
        return {"phone": "", "events": [], "totals": {}, "linked": {}}

    def matches(value) -> bool:
        return bool(key) and phone_key(value) == key

    events, quoted, sold, balance, collected = [], 0.0, 0.0, 0.0, 0.0
    linked_quotes = [q for q in quotes if matches(q.get("phone"))]
    linked_quote_nos = {q.get("quote_no") for q in linked_quotes}

    for v in visitors:
        if matches(v.get("phone")):
            events.append({"date": v.get("date"), "icon": "🚶", "kind": "Walk-in visit",
                           "title": f"{v.get('requirement') or 'Visit'} · attended by {v.get('attend_person') or '—'}",
                           "detail": latest_remark_text(v.get("remarks")), "link": "/visitors"})
    for l in leads:
        if matches(l.get("phone")):
            events.append({"date": l.get("intake_date") or l.get("date"), "icon": "⚇",
                           "kind": f"Lead ({l.get('source') or ''})",
                           "title": f"{l.get('lead_id') or ''} · {l.get('division') or ''} · Stage: {l.get('stage') or ''}",
                           "detail": l.get("remarks") or "", "link": "/leads"})
    for q in linked_quotes:
        val = money(q.get("value"))
        quoted += val
        events.append({"date": q.get("date"), "icon": "◇", "kind": "Quotation",
                       "title": f"{q.get('quote_no')} · {q.get('division') or ''} · ₹{val:,.0f}",
                       "detail": f"Stage: {q.get('stage') or ''}",
                       "link": f"/quotes/{q.get('id')}", "value": val})
    linked_sales = [s for s in sales
                    if matches(s.get("phone")) or (s.get("quote_ref") in linked_quote_nos)]
    for s in linked_sales:
        val, paid, bal = money(s.get("value")), money(s.get("paid")), money(s.get("balance"))
        sold += val
        balance += bal
        events.append({"date": s.get("date"), "icon": "◆", "kind": "Sale",
                       "title": f"{s.get('sale_no')} · ₹{val:,.0f}"
                                + (f" (from {s.get('quote_ref')})" if s.get("quote_ref") else ""),
                       "detail": f"Paid ₹{paid:,.0f} · Balance ₹{bal:,.0f} · {s.get('stage') or ''}",
                       "link": "/sales", "value": val})
    for p in payments:
        if matches(p.get("phone")) or p.get("against_quote_no") in linked_quote_nos:
            amt = money(p.get("amount"))
            collected += amt
            events.append({"date": p.get("date"), "icon": "₹", "kind": "Payment",
                           "title": f"₹{amt:,.0f} · {p.get('mode') or ''} · {p.get('kind') or ''}",
                           "detail": (f"Against {p.get('against_quote_no')}" if p.get("against_quote_no") else "")
                                     + (f" · by {p.get('received_by')}" if p.get("received_by") else ""),
                           "link": "/outstanding"})
    for a in activities:
        if matches(a.get("phone")):
            events.append({"date": a.get("date"), "icon": "⚐", "kind": a.get("type") or "Activity",
                           "title": f"{a.get('outcome') or ''}"
                                    + (f" · {a.get('ref_id')}" if a.get("ref_id") else ""),
                           "detail": f"by {a.get('by_user')}" if a.get("by_user") else "", "link": "/tasks"})

    events.sort(key=lambda e: (parse_date(e.get("date")) or date(1970, 1, 1)))
    lead = next((l for l in leads if matches(l.get("phone"))), None)
    name = next((e for e in (
        (lead or {}).get("name"),
        next((s.get("customer") for s in linked_sales), None),
        next((q.get("customer") for q in linked_quotes), None),
    ) if e), "")

    return {
        "phone": key, "name": name,
        "lead_stage": (lead or {}).get("stage"),
        "divisions": sorted({d for d in (
            [q.get("division") for q in linked_quotes] + [s.get("division") for s in linked_sales]
        ) if d}),
        "totals": {"quoted": quoted, "sold": sold, "collected": collected or
                   sum(money(s.get("paid")) for s in linked_sales), "balance": balance},
        "linked": {"quotes": linked_quotes, "sales": linked_sales},
        "events": events,
    }


# ------------------------------------------------------ 9-stage pipeline bar
PIPELINE_STAGES = ["lead", "project", "quote", "follow_up", "order", "production",
                   "installation", "payment", "customer"]
PIPELINE_LABELS = {
    "lead": "Lead", "project": "Project", "quote": "Quote", "follow_up": "Follow-up",
    "order": "Order", "production": "Production", "installation": "Installation",
    "payment": "Payment", "customer": "Customer",
}


def build_pipeline(phone: Any, *, leads, quotes, tasks, sales, projects, payments,
                   customers) -> list:
    """
    Where the deal for `phone` sits across the 9 operational stages, for the
    progress bar on Quote/Journey detail views. Read-only — derived from
    records that already exist (same phone/lead_id/quote_id/sale_id lineage
    the rest of lifecycle.py uses), never written back.
    """
    key = phone_key(phone)
    at = {s: None for s in PIPELINE_STAGES}

    def earliest(cur, candidate):
        if not candidate:
            return cur
        cd = parse_date(candidate)
        if cur is None:
            return candidate if cd else cur
        kd = parse_date(cur)
        return candidate if (cd and kd and cd < kd) else cur

    linked_leads = [l for l in leads if phone_key(l.get("phone")) == key]
    lead_ids = {l.get("id") for l in linked_leads}
    for l in linked_leads:
        at["lead"] = earliest(at["lead"], l.get("date"))

    linked_quotes = [q for q in quotes if phone_key(q.get("phone")) == key
                     or q.get("lead_id") in lead_ids]
    quote_ids = {q.get("id") for q in linked_quotes}
    quote_nos = {q.get("quote_no") for q in linked_quotes}
    for q in linked_quotes:
        at["quote"] = earliest(at["quote"], q.get("date"))

    for t in tasks:
        ref_hit = ((t.get("ref_type") == "quote" and t.get("ref") in quote_ids)
                   or (t.get("ref_type") == "lead" and t.get("ref") in lead_ids))
        if ref_hit and str(t.get("category") or "").lower() == "follow-up":
            at["follow_up"] = earliest(at["follow_up"], t.get("created_at"))

    linked_sales = [s for s in sales if phone_key(s.get("phone")) == key
                     or s.get("quote_ref") in quote_nos or s.get("lead_id") in lead_ids]
    sale_ids = {s.get("id") for s in linked_sales}
    for s in linked_sales:
        at["order"] = earliest(at["order"], s.get("date"))

    linked_projects = [p for p in projects if phone_key(p.get("phone")) == key
                        or p.get("sale_id") in sale_ids or p.get("lead_id") in lead_ids]
    for p in linked_projects:
        at["project"] = earliest(at["project"], p.get("start_date") or p.get("created_at"))
        for m in p.get("milestones") or []:
            name = canonical_milestone_name(m.get("name"))
            if m.get("status") != "Done":
                continue
            if name == "Production":
                at["production"] = earliest(at["production"], m.get("completed_at"))
            elif name in ("Installation", "Application"):  # MAP applies, others install
                at["installation"] = earliest(at["installation"], m.get("completed_at"))

    for pay in payments:
        if phone_key(pay.get("phone")) == key or pay.get("against_sale_id") in sale_ids:
            at["payment"] = earliest(at["payment"], pay.get("date"))

    for c in customers:
        if phone_key(c.get("phone")) == key and str(c.get("stage") or "") == "Active":
            at["customer"] = earliest(at["customer"], c.get("customer_since") or c.get("created_at"))

    return [{"key": s, "label": PIPELINE_LABELS[s], "done": at[s] is not None, "at": at[s] or ""}
            for s in PIPELINE_STAGES]


# ------------------------------------------------------------- stock ledger
# Movement types and the sign each applies to on-hand quantity. A transfer is
# modelled as two rows (an Issue from one warehouse + a Receipt into another) so
# the global on-hand nets to zero while per-warehouse balances move.
STOCK_MOVE_TYPES = ["Receipt", "Issue", "Transfer", "Adjustment", "Return", "Reservation"]
_MOVE_SIGN = {"Receipt": 1, "Return": 1, "Issue": -1, "Transfer": -1, "Adjustment": 1}
# A reservation holds stock for a project/sale without moving it — it must
# not change physical on-hand qty (absent from _MOVE_SIGN => signed_qty 0
# below), but it is still tracked so stock_reserved() can report what's
# spoken for. A negative qty row releases a reservation, same convention as
# Adjustment.


def next_movement_id(moves: Iterable[dict]) -> str:
    return _next_dated_id(moves, "movement_no", "MV")


def signed_qty(move: dict) -> float:
    """Quantity contribution to on-hand. Adjustment keeps its own sign (can be negative)."""
    q = money(move.get("qty"))
    t = str(move.get("type") or "")
    if t == "Adjustment":
        return q
    return _MOVE_SIGN.get(t, 0) * abs(q)


def stock_on_hand(movements: Iterable[dict]) -> dict:
    """product_id → net on-hand quantity across every movement."""
    on_hand: dict = {}
    for m in movements:
        pid = m.get("product_id")
        if not pid:
            continue
        on_hand[pid] = on_hand.get(pid, 0) + signed_qty(m)
    return on_hand


def stock_reserved(movements: Iterable[dict]) -> dict:
    """product_id → net reserved quantity (Reservation rows only, own sign —
    a negative row releases stock previously held)."""
    reserved: dict = {}
    for m in movements:
        if str(m.get("type") or "") != "Reservation":
            continue
        pid = m.get("product_id")
        if not pid:
            continue
        reserved[pid] = reserved.get(pid, 0) + money(m.get("qty"))
    return reserved


def stock_position(on_hand: Any, reserved: Any) -> dict:
    """What the product picker and warnings show for one item."""
    oh, rs = round(money(on_hand), 3), round(max(0.0, money(reserved)), 3)
    return {"on_hand": oh, "reserved": rs, "available": round(oh - rs, 3)}


def low_stock(items: Iterable[dict], positions: dict) -> list:
    """Stock items at or below their reorder level (docs/STOCK_REORDER.md), lowest first relative to the level.

    `positions` is {sku: {on_hand, reserved, available}} (_stock_positions); an item there is judged on what is free
    to sell (on hand − reserved by orders), else on its own qty. Items without a reorder level, sold or written off
    ("Sold", "Missing") are not watched. `to_order` is the item's reorder quantity, else enough to bring it back up to
    the level (never less than one)."""
    out = []
    for it in items:
        level = it.get("reorder_level")
        if level is None or level == "" or str(it.get("status") or "") in ("Sold", "Missing"):
            continue
        level = money(level)
        pos = positions.get(str(it.get("sku") or "")) or stock_position(it.get("qty"), 0)
        available = money(pos.get("available"))
        if available > level:
            continue
        rq = money(it.get("reorder_qty"))
        out.append({"id": it.get("id"), "sku": it.get("sku") or "", "name": it.get("name") or "",
                    "category": it.get("category") or "", "division": it.get("division") or "",
                    "location": it.get("location") or "", "on_hand": money(pos.get("on_hand")),
                    "reserved": money(pos.get("reserved")), "available": available, "reorder_level": level,
                    "reorder_qty": rq or None, "to_order": rq if rq > 0 else max(1.0, round(level - available, 3)),
                    "out": available <= 0})
    out.sort(key=lambda r: (r["available"] - r["reorder_level"], r["name"].lower()))
    return out


def stock_split(lines: Iterable[dict], positions: dict) -> list:
    """For quotation lines [{sku, qty}], how much of each comes from stock and how much is to order, given
    positions {sku: {on_hand, reserved, available}} (available = on hand − reserved by confirmed orders). The same item
    on several lines (another room, picked twice) shares its stock in line order. A line without a stock item (made to
    order, typed by hand) is None."""
    used: dict = {}
    out = []
    for ln in lines:
        sku = str((ln or {}).get("sku") or "").strip()
        qty = money((ln or {}).get("qty"))
        pos = positions.get(sku) if sku else None
        if not pos or qty <= 0:
            out.append(None)
            continue
        free = max(0.0, money(pos.get("available")) - used.get(sku, 0.0))
        from_stock = min(qty, free)
        used[sku] = used.get(sku, 0.0) + qty
        out.append({"sku": sku, "qty": qty, "available": money(pos.get("available")),
                    "on_hand": money(pos.get("on_hand")), "from_stock": round(from_stock, 3),
                    "to_order": round(qty - from_stock, 3)})
    return out


def stock_over(wanted: dict, positions: dict, held: dict | None = None, at_site: dict | None = None) -> list:
    """The stock items asked for beyond what is free to sell (docs/STOCK_FLOW.md "Never more than is free"):
    [{sku, wanted, free}]. `wanted` is {sku: pieces} (sets already turned into their pieces), `positions` the
    _stock_positions answer (available = on hand − what confirmed orders hold). `held` adds back what the document
    being checked already holds (an order being amended, an invoice for its own order); `at_site`, when the order or
    invoice names a site, caps it at the pieces kept there. An sku with no position is not a stock item (made to
    order, typed by hand) and is never short."""
    out = []
    for sku, qty in (wanted or {}).items():
        pos = positions.get(sku)
        qty = money(qty)
        if not pos or qty <= 0:
            continue
        free = money(pos.get("available")) + money((held or {}).get(sku))
        if at_site is not None and sku in at_site:
            free = min(free, money(at_site[sku]))
        free = max(0.0, round(free, 3))
        if qty > free + 0.0005:
            out.append({"sku": sku, "wanted": round(qty, 3), "free": free})
    return out


def stock_summary(movements, inventory) -> dict:
    """On-hand per product joined to its inventory name, plus movement-type counts."""
    on_hand = stock_on_hand(movements)
    by_name = {i.get("sku"): i.get("name") for i in inventory}
    rows = [{"product_id": pid, "name": by_name.get(pid, pid), "on_hand": round(qty, 2)}
            for pid, qty in sorted(on_hand.items())]
    type_counts: dict = {}
    for m in movements:
        t = str(m.get("type") or "?")
        type_counts[t] = type_counts.get(t, 0) + 1
    return {"products": rows, "total_movements": len(list(movements) if not isinstance(movements, list) else movements),
            "by_type": type_counts}


# ------------------------------------------------------------- CSV I/O
# Data-Centre import/export. Every exported cell is guarded against CSV formula
# injection — a cell that starts with = + - @ (or a control char) is prefixed with
# an apostrophe so a spreadsheet treats it as text, not a formula.
_CSV_DANGEROUS = ("=", "+", "-", "@")


def csv_cell(value: Any) -> str:
    s = "" if value is None else str(value)
    s = s.replace("\r", " ").replace("\n", " ").replace("\t", " ")
    if s and s[0] in _CSV_DANGEROUS:
        s = "'" + s
    return s


def to_csv(rows: list[dict], fields: list[str]) -> str:
    """Serialise rows to CSV text using exactly `fields` as the header/column order."""
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(fields)
    for r in rows:
        writer.writerow([csv_cell(r.get(f)) for f in fields])
    return buf.getvalue()


def from_csv(text: str) -> list[dict]:
    """Parse CSV text (first row = header) into a list of dicts. Strips a leading
    apostrophe guard so a round-trip is lossless."""
    reader = csv.reader(io.StringIO(text))
    rows = list(reader)
    if not rows:
        return []
    header = [h.strip() for h in rows[0]]
    out = []
    for raw in rows[1:]:
        if not any(c.strip() for c in raw):        # skip blank lines
            continue
        rec = {}
        for i, key in enumerate(header):
            val = raw[i] if i < len(raw) else ""
            if val.startswith("'") and len(val) > 1 and val[1] in _CSV_DANGEROUS:
                val = val[1:]
            rec[key] = val
        out.append(rec)
    return out


# ------------------------------------------------ quote follow-up dashboard
FOLLOWUP_BUCKETS = ["overdue", "today", "tomorrow", "this_week", "upcoming"]


def bucket_followup(next_follow_up: str, today: Optional[date] = None) -> Optional[str]:
    """Which dashboard section a quote's next_follow_up date falls into, or
    None if there's nothing scheduled (such quotes don't appear on the
    dashboard at all)."""
    d = parse_date(next_follow_up)
    if not d:
        return None
    today = today or date.today()
    delta = (d - today).days
    if delta < 0:
        return "overdue"
    if delta == 0:
        return "today"
    if delta == 1:
        return "tomorrow"
    if delta <= 7:
        return "this_week"
    return "upcoming"


def bucket_followups(quotes: Iterable[dict], today: Optional[date] = None) -> dict:
    """{bucket: [quote, ...]} for quotes that have a next_follow_up date, sorted
    soonest-first within each bucket."""
    out = {b: [] for b in FOLLOWUP_BUCKETS}
    for q in quotes:
        b = bucket_followup(q.get("next_follow_up"), today)
        if b:
            out[b].append(q)
    for b in out:
        out[b].sort(key=lambda q: q.get("next_follow_up") or "")
    return out


# ---------------------------------------------------------- data health audit
DATA_HEALTH_EPS = 0.01
KNOWN_LEAD_STAGES = {"New", "Contacted", "Qualified", "Quoted", "Won", "Lost"}


def _health_check(group: str, name: str, offenders: list) -> dict:
    return {
        "group": group,
        "name": name,
        "status": "failed" if offenders else "passed",
        "message": f"{len(offenders)} affected: {', '.join(str(o) for o in offenders[:5])}" if offenders else "",
    }


def data_health_checks(*, inventory: Iterable[dict], invoices: Iterable[dict],
                        sales: Iterable[dict], leads: Iterable[dict]) -> list[dict]:
    """Runtime business-invariant audit: flags data that violates core rules
    (negative stock, mismatched invoice math, overpaid sales, unknown funnel
    stages) so it surfaces to an admin instead of as a support ticket."""
    inventory, invoices, sales, leads = list(inventory), list(invoices), list(sales), list(leads)

    return [
        _health_check("Inventory", "Stock quantity never negative",
                      [i.get("sku") for i in inventory if (i.get("qty") or 0) < 0]),
        _health_check("Invoices", "Balance equals total minus paid",
                      [i.get("invoice_no") for i in invoices
                       if abs((i.get("total") or 0) - (i.get("paid") or 0) - (i.get("balance") or 0)) > DATA_HEALTH_EPS]),
        _health_check("Invoices", "Total equals subtotal minus discount plus tax",
                      [i.get("invoice_no") for i in invoices
                       if abs((i.get("subtotal") or 0) - (i.get("discount_total") or 0)
                              + (i.get("cgst") or 0) + (i.get("sgst") or 0) + (i.get("igst") or 0)
                              - (i.get("total") or 0)) > DATA_HEALTH_EPS]),
        _health_check("Sales", "Balance equals value minus paid",
                      [s.get("sale_no") for s in sales
                       if abs((s.get("value") or 0) - (s.get("paid") or 0) - (s.get("balance") or 0)) > DATA_HEALTH_EPS]),
        _health_check("Sales", "Paid never exceeds sale value",
                      [s.get("sale_no") for s in sales if (s.get("paid") or 0) > (s.get("value") or 0) + DATA_HEALTH_EPS]),
        _health_check("Leads", "Stage is a known funnel value",
                      [l.get("name") for l in leads if l.get("stage") not in KNOWN_LEAD_STAGES]),
    ]


# --------------------------------------------------------- command centre
# Real field names only — the mock had invented ones (estimated_value,
# total_amount, balance_due) that don't exist on Quote/Sale/Project/Task.
OPEN_QUOTE_STAGES = {"New", "Qualified", "Quoted", "Negotiation"}
TERMINAL_PROJECT_STAGES = {"Closure"}


def _quote_discount_pct(q: dict) -> float:
    subtotal = money(q.get("subtotal"))
    discount = money(q.get("discount"))
    return round((discount / subtotal) * 100, 1) if subtotal else 0.0


def command_centre_overview(*, quotes: Iterable[dict], sales: Iterable[dict],
                             projects: Iterable[dict], tasks: Iterable[dict], today: str) -> dict:
    """Live aggregation behind the Command Centre KPI cards, pipeline-by-unit
    chart, and pending-approval feed. `today` is injected (not date.today())
    so this stays pure and testable without freezing the clock.

    "At risk" isn't a field anywhere in the schema, so a project counts as at
    risk when its own target_date has passed, or when an open task linked to
    it (Task.ref/ref_type) is overdue — both derived from real fields, not
    invented ones.
    """
    # Every field goes through money()/parse_date(): imported rows carry
    # numbers where strings are expected, "nan" dates and text amounts, and
    # one bad row used to take the whole overview (the app's home screen)
    # down with a 500.
    quotes, sales, projects, tasks = list(quotes), list(sales), list(projects), list(tasks)
    today_d = parse_date(today) or date.today()

    def before_today(value) -> bool:
        d = parse_date(value)
        return bool(d) and d < today_d

    open_quotes = [q for q in quotes if q.get("stage") in OPEN_QUOTE_STAGES]
    open_pipeline = sum(money(q.get("value")) for q in open_quotes)

    month_sales = [s for s in sales
                   if (d := parse_date(s.get("date"))) and (d.year, d.month) == (today_d.year, today_d.month)]
    won_this_month = sum(money(s.get("value")) for s in month_sales)

    receivables = sum(money(s.get("balance")) for s in sales)

    live_projects = [p for p in projects if p.get("stage") not in TERMINAL_PROJECT_STAGES]
    overdue_task_project_ids = {
        t.get("ref") for t in tasks
        if t.get("ref_type") == "project" and not t.get("done") and before_today(t.get("due_date"))
    }
    at_risk_projects = [
        p for p in live_projects
        if before_today(p.get("target_date")) or p.get("id") in overdue_task_project_ids
    ]

    sla_breaches = [t for t in tasks if not t.get("done") and before_today(t.get("due_date"))]
    follow_ups = [t for t in tasks if t.get("category") == "Follow-up" and not t.get("done")
                  and (d := parse_date(t.get("due_date"))) and d <= today_d]

    division_split: dict = {}
    for q in open_quotes:
        div = str(q.get("division") or "Other")
        division_split[div] = division_split.get(div, 0) + money(q.get("value"))

    # Booked sales per division, cancelled orders left out — what each unit
    # actually sold, next to what it still has in the pipeline.
    revenue_split: dict = {}
    for s in sales:
        if str(s.get("stage") or "").lower() == "cancelled":
            continue
        div = str(s.get("division") or "Other")
        revenue_split[div] = revenue_split.get(div, 0) + money(s.get("value"))

    pending = sorted(
        (q for q in quotes if q.get("approval") == "pending"),
        key=lambda q: str(parse_date(q.get("date")) or ""), reverse=True,
    )

    return {
        "kpis": {
            "open_pipeline": open_pipeline,
            "won_this_month": {"value": won_this_month, "orders": len(month_sales)},
            "receivables": receivables,
            "projects_live": {"count": len(live_projects), "at_risk": len(at_risk_projects)},
            "sla_breaches": len(sla_breaches),
        },
        "pipeline_by_unit": [
            {"division": k, "value": v}
            for k, v in sorted(division_split.items(), key=lambda kv: -kv[1])
        ],
        "revenue_by_unit": [
            {"division": k, "value": v}
            for k, v in sorted(revenue_split.items(), key=lambda kv: -kv[1])
        ],
        "today": {
            "follow_ups_due": len(follow_ups),
            "follow_ups_overdue": sum(1 for t in follow_ups if before_today(t.get("due_date"))),
        },
        "pending_approvals": [
            {"id": q.get("id", ""), "quote_no": q.get("quote_no", ""), "customer": q.get("customer", ""),
             "discount_pct": _quote_discount_pct(q)}
            for q in pending[:5]
        ],
    }


# ------------------------------------------------- automatic stock codes (SKUs), docs/STOCK_SKU.md
# A new stock item left without a code gets the next one in its division's series: the division's SKU prefix
# (Business Settings → Divisions, MADIO: Furniture MF, MAP MAP, D&W DW), then a running number ("MF-0644"). The
# series follows how the company already writes that prefix (separator and number width), carries on from the
# highest number in use and never repeats one. A code typed by hand is kept as typed; existing codes never change.
SKU_DEFAULT_WIDTH = 4
SKU_DEFAULT_SEPARATOR = "-"
_SKU_PREFIX_OK = re.compile(r"^[A-Z][A-Z0-9&]{0,9}$")


def clean_sku_prefix(text: Any) -> str:
    """"MF" for " mf- "; "" for anything that can't head a stock code (1-10 letters / digits / &, a letter first)."""
    s = re.sub(r"[\s\-_/]+", "", str(text or "")).upper()
    return s if _SKU_PREFIX_OK.match(s) else ""


def sku_series(prefix: str, taken: Iterable[str]) -> tuple[str, int, int]:
    """(series text, number width, highest number in use) for `prefix` among the codes in use.

    "MF" with MF-0643 and MF-0012 in use → ("MF-", 4, 643). The separator and width are the ones the company
    already uses most for that prefix ("MF0643" style keeps no separator); with none in use, "MF-" and 4 digits.
    Codes of a longer prefix ("MFX-0001") and suffixed ones ("MF-0643-R1") are not part of the series."""
    p = clean_sku_prefix(prefix)
    if not p:
        raise ValueError("A stock code prefix needs 1-10 letters or digits, starting with a letter")
    pat = re.compile(rf"^{re.escape(p)}([-/ ]?)(\d+)$", re.IGNORECASE)
    seps: dict = {}
    widths: dict = {}
    top = 0
    for code in taken or ():
        m = pat.match(str(code or "").strip())
        if not m:
            continue
        seps[m.group(1)] = seps.get(m.group(1), 0) + 1
        widths[len(m.group(2))] = widths.get(len(m.group(2)), 0) + 1
        top = max(top, int(m.group(2)))
    sep = max(seps, key=lambda k: (seps[k], k == SKU_DEFAULT_SEPARATOR)) if seps else SKU_DEFAULT_SEPARATOR
    width = max(widths, key=lambda k: (widths[k], k)) if widths else SKU_DEFAULT_WIDTH
    return f"{p}{sep}", width, top


def format_sku(series: str, n: int, width: int) -> str:
    return f"{series}{int(n):0{int(width)}d}"


def next_sku(prefix: str, taken: Iterable[str], after: int = 0) -> str:
    """The next free code in `prefix`'s series: one past the highest in use (or past `after`, the running counter,
    when that is higher), skipping any code already taken, compared without case."""
    taken = list(taken or ())
    series, width, top = sku_series(prefix, taken)
    used = {str(t or "").strip().lower() for t in taken}
    n = max(top, int(after or 0)) + 1
    while format_sku(series, n, width).lower() in used:
        n += 1
    return format_sku(series, n, width)


def division_sku_setting(divisions: Iterable[dict], division: Any) -> str:
    """The SKU prefix exactly as saved for `division` (matched on its slug, id or name, any case), else ""."""
    want = str(division or "").strip().lower()
    if not want:
        return ""
    for d in divisions or ():
        d = d if isinstance(d, dict) else getattr(d, "model_dump", lambda: {})()
        if want in {str(d.get(k) or "").strip().lower() for k in ("slug", "id", "name")}:
            return str(d.get("custom_sku_prefix") or "").strip()
    return ""


def division_sku_prefix(divisions: Iterable[dict], division: Any) -> str:
    """The usable SKU prefix set for `division`, else "" (none set, or one that can't head a code)."""
    return clean_sku_prefix(division_sku_setting(divisions, division))


SKU_PREFIX_RULE = "1 to 10 letters or numbers, starting with a letter (like MF)"


def sku_prefix_problems(divisions: Iterable[dict]) -> list[str]:
    """One line per division whose SKU prefix is set but can't head a stock code (Business Settings → Divisions)."""
    out = []
    for d in divisions or ():
        d = d if isinstance(d, dict) else getattr(d, "model_dump", lambda: {})()
        raw = str(d.get("custom_sku_prefix") or "").strip()
        if raw and not clean_sku_prefix(raw):
            out.append(f'{d.get("name") or d.get("slug") or "A division"}: the SKU prefix "{raw}" can\'t be used. '
                       f"Use {SKU_PREFIX_RULE}.")
    return out
