"""E-way bill for a tax invoice (docs/EWAY_BILL.md).

Pure rules, no database: whether an invoice needs an e-way bill, the checks the NIC portal makes on the data, the
validity of a generated bill, and the JSON the portal's offline bulk upload takes
(ewaybillgst.gov.in → e-Way Bill → Generate Bulk). The CRM never talks to the portal: the accounts team downloads the
file, uploads it there, and types the e-way bill number back in.

Codes follow the NIC e-way bill JSON: supplyType O (outward) / I (inward); subSupplyType 1 Supply, 4 Job Work, ...;
docType INV (tax invoice) / CHL (delivery challan); transMode 1 Road, 2 Rail, 3 Air, 4 Ship; vehicleType R (regular)
/ O (over-dimensional cargo); transType 1 regular, 2 bill-to ship-to.
"""
from __future__ import annotations

import math
import re
from datetime import date, datetime, time, timedelta
from typing import Any, Iterable

# The version string the portal's offline tool writes at the top of its file.
JSON_VERSION = "1.0.0621"

# GST state codes (the first two digits of a GSTIN), as the portal numbers them.
GST_STATES = {
    "Jammu and Kashmir": 1, "Himachal Pradesh": 2, "Punjab": 3, "Chandigarh": 4, "Uttarakhand": 5, "Haryana": 6,
    "Delhi": 7, "Rajasthan": 8, "Uttar Pradesh": 9, "Bihar": 10, "Sikkim": 11, "Arunachal Pradesh": 12,
    "Nagaland": 13, "Manipur": 14, "Mizoram": 15, "Tripura": 16, "Meghalaya": 17, "Assam": 18, "West Bengal": 19,
    "Jharkhand": 20, "Odisha": 21, "Chhattisgarh": 22, "Madhya Pradesh": 23, "Gujarat": 24,
    "Dadra and Nagar Haveli and Daman and Diu": 26, "Maharashtra": 27, "Karnataka": 29, "Goa": 30,
    "Lakshadweep": 31, "Kerala": 32, "Tamil Nadu": 33, "Puducherry": 34, "Andaman and Nicobar Islands": 35,
    "Telangana": 36, "Andhra Pradesh": 37, "Ladakh": 38, "Other Territory": 97,
}
_STATE_ALIASES = {
    "j&k": 1, "jammu & kashmir": 1, "new delhi": 7, "nct of delhi": 7, "up": 9, "orissa": 21, "pondicherry": 34,
    "daman and diu": 26, "dadra and nagar haveli": 26, "andaman & nicobar islands": 35, "ts": 36, "ap": 37,
    "tamilnadu": 33, "chattisgarh": 22,
}
_BY_NAME = {k.lower(): v for k, v in GST_STATES.items()}
_BY_CODE = {v: k for k, v in GST_STATES.items()}

TRANS_MODES = {"Road": 1, "Rail": 2, "Air": 3, "Ship": 4}
VEHICLE_TYPES = {"Regular": "R", "ODC": "O"}
SUPPLY_TYPES = {"Outward": "O", "Inward": "I"}
SUB_SUPPLY_TYPES = {"Supply": 1, "Job Work": 4, "For Own Use": 5, "Sales Return": 7, "Others": 8,
                    "Line Sales": 10, "Recipient Not Known": 11, "Exhibition or Fairs": 12}
DOC_TYPES = {"Tax Invoice": "INV", "Delivery Challan": "CHL"}
STATUSES = ("Draft", "JSON Exported", "Generated", "Cancelled")
# Which document each supply sub-type takes on the portal (it refuses any other pair). A tax invoice is "Supply" (or
# "Others"); a delivery challan goes with job work, own use (branch or godown transfer), exhibitions, line sales,
# recipient not known, or "Others" with a short description.
ALLOWED_DOCS = {
    ("O", "Supply"): {"INV"}, ("O", "Job Work"): {"CHL"}, ("O", "For Own Use"): {"CHL"},
    ("O", "Exhibition or Fairs"): {"CHL"}, ("O", "Line Sales"): {"CHL"}, ("O", "Recipient Not Known"): {"CHL"},
    ("O", "Others"): {"INV", "CHL"},
    ("I", "Supply"): {"INV"}, ("I", "Sales Return"): {"CHL"}, ("I", "For Own Use"): {"CHL"},
    ("I", "Exhibition or Fairs"): {"CHL"}, ("I", "Others"): {"INV", "CHL"},
}
SAME_PIN_MAX_KM = 100          # the portal caps the distance at 100 km when both PIN codes are the same
EXTEND_WINDOW_HOURS = 8        # a bill can be extended on the portal from 8 hours before to 8 hours after it expires
CHALLAN_DOC_STATUSES = ("Draft", "Dispatched")   # a challan whose goods are still to move

# Units of quantity code (UQC) the portal takes, from the CRM's line units.
_UQC = {"pcs": "PCS", "piece": "PCS", "pieces": "PCS", "nos": "NOS", "no": "NOS", "sqft": "SQF", "sq ft": "SQF",
        "sqm": "SQM", "rft": "OTH", "mtr": "MTR", "m": "MTR", "kg": "KGS", "kgs": "KGS", "ltr": "LTR", "l": "LTR",
        "litre": "LTR", "box": "BOX", "set": "SET", "sets": "SET", "pair": "PRS", "roll": "ROL", "bag": "BAG",
        "can": "CAN", "bucket": "BKL", "drum": "DRM", "pack": "PAC", "sheet": "OTH"}

GSTIN_RE = re.compile(r"^[0-9]{2}[A-Z]{5}[0-9]{4}[A-Z][1-9A-Z]Z[0-9A-Z]$")
PIN_RE = re.compile(r"^[1-9][0-9]{5}$")
# TS09AB1234, TS9A1234, TS091234, TS09ABC1234 and the Bharat series 22BH1234AB.
VEHICLE_RES = (re.compile(r"^[A-Z]{2}[0-9]{1,2}[A-Z]{0,3}[0-9]{4}$"), re.compile(r"^[0-9]{2}BH[0-9]{4}[A-Z]{1,2}$"))
EWB_NO_RE = re.compile(r"^[0-9]{12}$")
DOC_NO_RE = re.compile(r"^[A-Za-z0-9/-]{1,16}$")
HSN_RE = re.compile(r"^[0-9]{4,8}$")
_GSTIN_CHARS = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ"
MAX_DISTANCE_KM = 4000


def _f(v: Any) -> float:
    try:
        return float(v or 0)
    except (TypeError, ValueError):
        return 0.0


def state_code(name: Any) -> int | None:
    """GST state code for a state name ("Telangana" → 36), a code ("36") or None."""
    s = str(name or "").strip()
    if not s:
        return None
    if s.isdigit():
        n = int(s)
        return n if n in _BY_CODE else None
    low = s.lower()
    return _BY_NAME.get(low) or _STATE_ALIASES.get(low)


def state_name(code: Any) -> str:
    c = state_code(code)
    return _BY_CODE.get(c, "") if c else ""


def clean_gstin(v: Any) -> str:
    return re.sub(r"\s+", "", str(v or "")).upper()


def gstin_check_char(first14: str) -> str:
    """The 15th character of a GSTIN, from the first fourteen (the mod-36 check the portal applies)."""
    total = 0
    for i, ch in enumerate(first14):
        product = _GSTIN_CHARS.index(ch) * (2 if i % 2 else 1)
        total += product // 36 + product % 36
    return _GSTIN_CHARS[(36 - total % 36) % 36]


def gstin_problem(v: Any, label: str = "GSTIN") -> str:
    """Why a GSTIN is not valid, or "" when it is."""
    g = clean_gstin(v)
    if not g:
        return f"{label} is missing."
    if len(g) != 15:
        return f"{label} {g} must be 15 characters (it has {len(g)})."
    if not GSTIN_RE.match(g):
        return f"{label} {g} isn't in the GSTIN format (2 digits, PAN, entity number, Z, check character)."
    if int(g[:2]) not in _BY_CODE:
        return f"{label} {g} starts with {g[:2]}, which isn't a GST state code."
    if gstin_check_char(g[:14]) != g[14]:
        return f"{label} {g} has a wrong last character; check it for a typing mistake."
    return ""


def clean_pin(v: Any) -> str:
    return re.sub(r"\s+", "", str(v or ""))


def pin_problem(v: Any, label: str = "PIN code") -> str:
    p = clean_pin(v)
    if not p:
        return f"{label} is missing."
    return "" if PIN_RE.match(p) else f"{label} {p} must be 6 digits and not start with 0."


def clean_vehicle(v: Any) -> str:
    return re.sub(r"[\s-]+", "", str(v or "")).upper()


def vehicle_problem(v: Any) -> str:
    n = clean_vehicle(v)
    if not n:
        return "Vehicle number is missing."
    return "" if any(r.match(n) for r in VEHICLE_RES) else \
        f"Vehicle number {n} isn't an Indian registration number (for example TS09AB1234)."


def is_service_hsn(hsn: Any) -> bool:
    """SAC codes (services: freight, installation) start with 99. An e-way bill carries goods only."""
    return str(hsn or "").strip().startswith("99")


def consignment_value(invoice: dict) -> float:
    """Value of the goods moved: the invoice total less service lines (with their GST)."""
    total = _f(invoice.get("total"))
    for line in invoice.get("line_items") or []:
        if isinstance(line, dict) and is_service_hsn(line.get("hsn")):
            amt = _line_taxable(line)
            total -= amt + amt * _f(line.get("tax_pct")) / 100
    return round(max(0.0, total), 2)


def requirement(invoice: dict, threshold: Any = 50000) -> dict:
    """Does this invoice need an e-way bill? By law it does when goods worth more than the threshold (₹50,000)
    move, whether inside Telangana or to another state. Draft and cancelled invoices are not moving anything."""
    limit = _f(threshold) or 50000.0
    value = consignment_value(invoice)
    status = invoice.get("status") or "Draft"
    required = value > limit and status not in ("Cancelled",)
    if required:
        reason = f"Goods worth over ₹{limit:,.0f} are moving, so an e-way bill is required."
    elif value > 0:
        reason = f"Goods worth ₹{value:,.0f} are under the ₹{limit:,.0f} limit, so no e-way bill is needed."
    else:
        reason = "No goods on this invoice."
    return {"required": bool(required), "value": value, "threshold": limit,
            "interstate": bool(invoice.get("is_igst")), "reason": reason}


def validity_days(distance_km: Any, vehicle_type: str = "R") -> int:
    """One day for every 200 km or part of it; over-dimensional cargo one day per 20 km."""
    km = max(1.0, _f(distance_km))
    per = 20 if vehicle_type == "O" else 200
    return max(1, math.ceil(km / per))


def valid_until(generated_at: datetime, distance_km: Any, vehicle_type: str = "R") -> datetime:
    """Validity runs to midnight at the end of the last day: a one-day bill made on the 5th is valid until the end
    of the 6th (the day after it was made)."""
    last_day: date = generated_at.date() + timedelta(days=validity_days(distance_km, vehicle_type))
    return datetime.combine(last_day, time(23, 59, 59), tzinfo=generated_at.tzinfo)


def combo_problem(supply_type: str, sub_supply_type: str, doc_type: str) -> str:
    """Why the portal would refuse this supply type, sub-type and document together, or "" when it takes them."""
    st = SUPPLY_TYPES.get(supply_type or "Outward", "O")
    dt = DOC_TYPES.get(doc_type or "Tax Invoice", "INV")
    allowed = ALLOWED_DOCS.get((st, sub_supply_type or "Supply"))
    if allowed is None:
        return f"{'Inward' if st == 'I' else 'Outward'} \"{sub_supply_type}\" isn't a sub-type the portal takes."
    if dt not in allowed:
        wants = " or ".join("a tax invoice" if d == "INV" else "a delivery challan" for d in sorted(allowed, reverse=True))
        return (f"Sub-type \"{sub_supply_type}\" goes with {wants} on the portal, not "
                f"{'a tax invoice' if dt == 'INV' else 'a delivery challan'}.")
    return ""


def expiry(valid_until: Any, now: datetime, done: bool = False) -> dict:
    """Where a generated bill stands against its validity. `done` = the goods have been delivered, so nothing to flag.
    Extension on the portal opens 8 hours before expiry and closes 8 hours after it."""
    try:
        until = datetime.fromisoformat(str(valid_until).replace("Z", "+00:00"))
    except ValueError:
        return {"state": "", "hours_left": None, "can_extend": False}
    if until.tzinfo is None and now.tzinfo is not None:
        until = until.replace(tzinfo=now.tzinfo)
    hours = round((until - now).total_seconds() / 3600, 1)
    if done:
        state = "Delivered"
    elif hours < 0:
        state = "Expired"
    elif hours <= EXTEND_WINDOW_HOURS:
        state = "Expiring soon"
    else:
        state = "Valid"
    can_extend = not done and -EXTEND_WINDOW_HOURS <= hours <= EXTEND_WINDOW_HOURS
    return {"state": state, "hours_left": hours, "can_extend": can_extend}


def pin_pair(place: dict, ship: dict) -> tuple[str, str]:
    """(from PIN, to PIN) of a bill, for remembering the distance between them."""
    return clean_pin((place or {}).get("pincode")), clean_pin((ship or {}).get("pincode"))


def challan_document(dc: dict, sale: dict, priced: dict) -> tuple[dict, list[str]]:
    """A delivery challan as the e-way bill needs it: the challan's quantities valued at the order's own selling
    rates, discount and GST (never a landing price). `priced` maps an order line's key to {"line": the invoice-shaped
    order line (lifecycle.invoice_lines_from_sale), "ordered": the order quantity in the challan's unit}. Lines with
    no price on the order (typed lines on orders loaded from sheets) can't be valued and are listed as problems."""
    problems: list[str] = []
    lines: list[dict] = []
    for l in dc.get("lines") or []:
        if not isinstance(l, dict):
            continue
        qty = _f(l.get("qty"))
        if qty <= 0:
            continue
        p = priced.get(str(l.get("key") or ""))
        if not p:
            problems.append(f"\"{_cut(l.get('description'), 40)}\" has no price on the order, so its value isn't known. "
                            "Make this e-way bill from the tax invoice instead.")
            continue
        src = p.get("line") or {}
        ordered = _f(p.get("ordered")) or 1.0
        gross = _f(src.get("qty")) * _f(src.get("rate"))           # the whole order line, before discount
        lines.append({"description": _cut(l.get("description") or src.get("description"), 100),
                      "sku": _cut(l.get("sku") or src.get("sku"), 60), "hsn": str(src.get("hsn") or "").strip(),
                      "qty": qty, "unit": l.get("unit") or src.get("unit") or "pcs",
                      "rate": gross / ordered, "discount_pct": _f(src.get("discount_pct")),
                      "tax_pct": _f(src.get("tax_pct"))})
    igst = bool(sale.get("is_igst"))
    sub = tax = 0.0
    for l in lines:
        amt = _line_taxable(l)
        sub += amt
        tax += round(amt * _f(l.get("tax_pct")) / 100, 2)
    sub, tax = round(sub, 2), round(tax, 2)
    doc = {"id": dc.get("id"), "invoice_no": dc.get("dc_no"), "date": dc.get("date"), "customer": dc.get("customer"),
           "gstin": clean_gstin(sale.get("gstin")), "billing_address": dc.get("delivery_address") or "",
           "place_of_supply": sale.get("place_of_supply") or "", "is_igst": igst, "status": dc.get("status") or "Draft",
           "division": dc.get("division"), "line_items": lines, "subtotal": sub,
           "cgst": 0.0 if igst else round(tax / 2, 2), "sgst": 0.0 if igst else round(tax - round(tax / 2, 2), 2),
           "igst": tax if igst else 0.0, "round_off": 0.0, "total": round(sub + tax, 2),
           "sale_no": dc.get("sale_no") or ""}
    return doc, problems


# The fields of a document line the e-way bill screen may show: selling values only. A line can carry a landing price
# (cost, cost_rate, unit_cost, margin) and the screen and its file never need it.
SAFE_LINE_FIELDS = ("description", "sku", "hsn", "qty", "unit", "rate", "discount_pct", "tax_pct")


def safe_lines(lines: Iterable[Any]) -> list[dict]:
    return [{k: l.get(k) for k in SAFE_LINE_FIELDS} for l in lines or [] if isinstance(l, dict)]


def _line_taxable(line: dict) -> float:
    gross = _f(line.get("qty")) * _f(line.get("rate"))
    return round(gross * (1 - _f(line.get("discount_pct")) / 100), 2)


def _ddmmyyyy(iso: Any) -> str:
    s = str(iso or "")[:10]
    try:
        return datetime.strptime(s, "%Y-%m-%d").strftime("%d/%m/%Y")
    except ValueError:
        return ""


def _cut(v: Any, n: int) -> str:
    return re.sub(r"\s+", " ", str(v or "")).strip()[:n]


def _split_address(text: Any) -> tuple[str, str]:
    """Two 120-character address lines from a free-text address."""
    s = re.sub(r"\s+", " ", str(text or "").replace("\n", ", ")).strip(" ,")
    if len(s) <= 120:
        return s, ""
    cut = s.rfind(",", 0, 120)
    cut = cut if cut > 40 else 120
    return s[:cut].strip(" ,"), s[cut:].strip(" ,")[:120]


def build(invoice: dict, office: dict, eway: dict, kind: str = "invoice") -> tuple[dict, list[str]]:
    """The portal's bulk-upload JSON for one tax invoice or delivery challan (kind "challan": `invoice` is then
    challan_document()'s output), and every problem the portal would refuse it for.

    `office` is the company's settings (legal name, GSTIN, home state, dispatch places); `eway` the saved e-way bill
    (dispatch place, ship-to, Part B). The JSON is returned even with problems so the screen can show it; only a
    file with no problems is handed out."""
    errors: list[str] = []
    challan = kind == "challan"
    noun = "challan" if challan else "invoice"
    doc_type = "Delivery Challan" if challan else (eway.get("doc_type") or "Tax Invoice")
    supply = eway.get("supply_type") or "Outward"
    sub_type = eway.get("sub_supply_type") or ("Others" if challan else "Supply")
    if (p := combo_problem(supply, sub_type, doc_type)):
        errors.append(p)
    sub_desc = _cut(eway.get("sub_supply_desc"), 20)
    if sub_type == "Others" and not sub_desc:
        errors.append("Sub-type \"Others\" needs a short description (up to 20 characters), e.g. Delivery to buyer.")
    places = {p.get("id"): p for p in office.get("dispatch_places") or [] if isinstance(p, dict)}
    place = places.get(eway.get("dispatch_place_id")) or {}
    if not place:
        errors.append("Choose where the goods leave from (Main Store, Bollaram Godown, ...).")

    from_gstin = clean_gstin(place.get("gstin") or office.get("gstin"))
    if (p := gstin_problem(from_gstin, "Company GSTIN")):
        errors.append(p + " Set it in Master Data → Company & GST.")
    from_state = state_code(place.get("state") or office.get("home_state"))
    if from_gstin and len(from_gstin) >= 2 and from_gstin[:2].isdigit() and from_state and int(from_gstin[:2]) != from_state:
        errors.append(f"Company GSTIN {from_gstin} is registered in {state_name(int(from_gstin[:2]))}, "
                      f"but the goods leave from {state_name(from_state)}.")
    if place and (p := pin_problem(place.get("pincode"), f"PIN code of {place.get('name') or 'the dispatch place'}")):
        errors.append(p + " Set it in Master Data → Company & GST.")

    ship = eway.get("ship_to") or {}
    to_gstin = clean_gstin(invoice.get("gstin")) or "URP"      # URP: unregistered person
    if to_gstin != "URP" and (p := gstin_problem(to_gstin, "Customer GSTIN")):
        errors.append(p + " Correct it on the invoice, or leave it blank for an unregistered customer.")
    bill_state = state_code(invoice.get("place_of_supply"))
    if not bill_state:
        errors.append(f"Place of supply \"{invoice.get('place_of_supply') or ''}\" isn't a state the portal knows."
                      + (" Set the GST details on the sales order." if challan else ""))
    ship_state = state_code(ship.get("state")) or bill_state
    if (p := pin_problem(ship.get("pincode"), "Ship-to PIN code")):
        errors.append(p)
    ship_addr1, ship_addr2 = (ship.get("address1") or "", ship.get("address2") or "")
    if not ship_addr1:
        ship_addr1, ship_addr2 = _split_address(invoice.get("billing_address"))
    if not ship_addr1:
        errors.append("Ship-to address is missing.")
    ship_place = ship.get("place") or ""
    if not ship_place:
        errors.append("Ship-to town or city is missing.")

    doc_no = str(invoice.get("invoice_no") or "").strip()
    if not doc_no:
        errors.append(f"The {noun} has no number yet" + ("." if challan else ": issue it first."))
    elif not DOC_NO_RE.match(doc_no):
        errors.append(f"{noun.capitalize()} number {doc_no} is longer than 16 characters or has characters the portal "
                      "refuses.")
    doc_date = _ddmmyyyy(invoice.get("date"))
    if not doc_date:
        errors.append(f"The {noun} date is missing.")
    if challan:
        if invoice.get("status") not in CHALLAN_DOC_STATUSES:
            errors.append(f"This challan is {str(invoice.get('status') or '').lower()}, so no goods are left to move "
                          "on it.")
    elif invoice.get("status") not in ("Sent", "Paid"):
        errors.append("Issue the invoice (Sent) before making its e-way bill.")

    igst = bool(invoice.get("is_igst"))
    items, taxable, cgst, sgst, igst_v, other = [], 0.0, 0.0, 0.0, 0.0, 0.0
    for line in invoice.get("line_items") or []:
        if not isinstance(line, dict):
            continue
        amt = _line_taxable(line)
        rate = _f(line.get("tax_pct"))
        tax = round(amt * rate / 100, 2)
        hsn = str(line.get("hsn") or "").strip()
        if is_service_hsn(hsn):
            other += amt + tax                # freight, installation: in the invoice value, not an item
            continue
        if not HSN_RE.match(hsn):
            errors.append(f"Line \"{_cut(line.get('description'), 40)}\" needs a 4 to 8 digit HSN code.")
        taxable += amt
        if igst:
            igst_v += tax
        else:
            half = round(tax / 2, 2)
            cgst += half
            sgst += round(tax - half, 2)
        items.append({
            "itemNo": len(items) + 1,
            "productName": _cut(line.get("description") or line.get("sku"), 100),
            "productDesc": _cut(line.get("description"), 100),
            "hsnCode": int(hsn) if hsn.isdigit() else 0,
            "quantity": round(_f(line.get("qty")), 3),
            "qtyUnit": _UQC.get(str(line.get("unit") or "pcs").strip().lower(), "OTH"),
            "taxableAmount": round(amt, 2),
            "sgstRate": 0 if igst else round(rate / 2, 3),
            "cgstRate": 0 if igst else round(rate / 2, 3),
            "igstRate": round(rate, 3) if igst else 0,
            "cessRate": 0,
            "cessNonAdvol": 0,
        })
    if not items:
        errors.append(f"The {noun} has no goods lines" + ("." if challan else " (only services), so it needs no e-way bill."))
    tot_inv = round(_f(invoice.get("total")), 2)
    other = round(other + _f(invoice.get("round_off")), 2)

    mode = TRANS_MODES.get(eway.get("trans_mode") or "Road", 1)
    distance = int(round(_f(eway.get("distance_km"))))
    if not 1 <= distance <= MAX_DISTANCE_KM:
        errors.append(f"Approximate distance must be between 1 and {MAX_DISTANCE_KM} km.")
    elif clean_pin(place.get("pincode")) and clean_pin(place.get("pincode")) == clean_pin(ship.get("pincode")) \
            and distance > SAME_PIN_MAX_KM:
        errors.append(f"Both ends have PIN {clean_pin(ship.get('pincode'))}: the portal allows at most "
                      f"{SAME_PIN_MAX_KM} km then.")
    vtype = VEHICLE_TYPES.get(eway.get("vehicle_type") or "Regular", "R")
    transporter_id = clean_gstin(eway.get("transporter_id"))
    if transporter_id and (p := gstin_problem(transporter_id, "Transporter ID")):
        errors.append(p)
    vehicle = clean_vehicle(eway.get("vehicle_no"))
    trans_doc_no = _cut(eway.get("trans_doc_no"), 15)
    trans_doc_date = _ddmmyyyy(eway.get("trans_doc_date"))
    if mode == 1:
        if vehicle and (p := vehicle_problem(vehicle)):
            errors.append(p)
        if not vehicle and not transporter_id:
            errors.append("By road, give the vehicle number, or the transporter's ID so they fill in the vehicle.")
    elif not (trans_doc_no and trans_doc_date):
        errors.append("By rail, air or ship, give the transport document (RR / airway bill / bill of lading) number and date.")
    if trans_doc_no and not trans_doc_date:
        errors.append("Give the date of the transport document (LR) too.")

    from_addr1, from_addr2 = (place.get("address1") or "", place.get("address2") or "")
    hsn_main = max(items, key=lambda i: i["taxableAmount"])["hsnCode"] if items else 0
    # Bill-to ship-to: the goods go to someone other than the buyer (a third party named on the ship-to). Delivery to
    # the buyer's own site is a regular movement with that site as the destination.
    ship_name = _cut(ship.get("name"), 100)
    differs = bool(ship_name) and ship_name.lower() != _cut(invoice.get("customer"), 100).lower()
    bill = {
        "userGstin": from_gstin,
        "supplyType": SUPPLY_TYPES.get(supply, "O"),
        "subSupplyType": SUB_SUPPLY_TYPES.get(sub_type, 1),
        "subSupplyDesc": sub_desc if sub_type == "Others" else "",
        "docType": DOC_TYPES.get(doc_type, "INV"),
        "docNo": doc_no,
        "docDate": doc_date,
        "transType": 2 if differs else 1,
        "fromGstin": from_gstin,
        "fromTrdName": _cut(office.get("legal_name") or office.get("name"), 100),
        "fromAddr1": _cut(from_addr1, 120),
        "fromAddr2": _cut(from_addr2, 120),
        "fromPlace": _cut(place.get("place"), 50),
        "fromPincode": int(clean_pin(place.get("pincode")) or 0) if clean_pin(place.get("pincode")).isdigit() else 0,
        "fromStateCode": int(from_gstin[:2]) if from_gstin[:2].isdigit() else (from_state or 0),
        "actualFromStateCode": from_state or 0,
        "toGstin": to_gstin,
        "toTrdName": _cut(invoice.get("customer"), 100),
        "toAddr1": _cut(ship_addr1, 120),
        "toAddr2": _cut(ship_addr2, 120),
        "toPlace": _cut(ship_place, 50),
        "toPincode": int(clean_pin(ship.get("pincode"))) if clean_pin(ship.get("pincode")).isdigit() else 0,
        "toStateCode": bill_state or 0,
        "actualToStateCode": ship_state or 0,
        "totalValue": round(taxable, 2),
        "cgstValue": round(cgst, 2),
        "sgstValue": round(sgst, 2),
        "igstValue": round(igst_v, 2),
        "cessValue": 0,
        "TotNonAdvolVal": 0,
        "OthValue": other,
        "totInvValue": tot_inv,
        "transMode": mode,
        "transDistance": distance,
        "transporterName": _cut(eway.get("transporter_name"), 100),
        "transporterId": transporter_id,
        "transDocNo": trans_doc_no,
        "transDocDate": trans_doc_date,
        "vehicleNo": vehicle,
        "vehicleType": vtype,
        "mainHsnCode": hsn_main,
        "itemList": items,
    }
    return {"version": JSON_VERSION, "billLists": [bill]}, errors


def clean_dispatch_places(places: Iterable[Any]) -> list[dict]:
    """Company dispatch places (Main Store, Bollaram Godown): named, at most 10, PIN codes checked when given."""
    out, seen = [], set()
    for i, p in enumerate(places or []):
        if not isinstance(p, dict):
            continue
        name = _cut(p.get("name"), 60)
        if not name:
            continue
        pid = re.sub(r"[^a-z0-9-]", "", str(p.get("id") or "").lower())[:40] or \
            re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")[:40] or f"place-{i + 1}"
        while pid in seen:
            pid = f"{pid}-{i + 1}"
        seen.add(pid)
        pin = clean_pin(p.get("pincode"))
        if pin and not PIN_RE.match(pin):
            raise ValueError(pin_problem(pin, f"PIN code of {name}"))
        gstin = clean_gstin(p.get("gstin"))
        if gstin and (prob := gstin_problem(gstin, f"GSTIN of {name}")):
            raise ValueError(prob)
        state = _cut(p.get("state"), 60)
        if state and not state_code(state):
            raise ValueError(f"{state} isn't an Indian state or union territory.")
        out.append({"id": pid, "name": name, "address1": _cut(p.get("address1"), 120),
                    "address2": _cut(p.get("address2"), 120), "place": _cut(p.get("place"), 50), "pincode": pin,
                    "state": state_name(state) if state else "", "gstin": gstin})
        if len(out) >= 10:
            break
    return out
