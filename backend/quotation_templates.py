"""Pre-built industry templates for the visual Quotation Builder.

Plain Python data, not a DB collection — same pattern as tenancy.py's
DEFAULT_WORKFLOWS: a small, fixed catalog a tenant instantiates from, never
edited in place. Applying one stamps its `sections`/`layout_config` onto a
real Quote document (see server.py's normalize_quote_template) rather than
creating a second, disconnected record type.

Section types match Quote.sections' contract: ITEM_GRID, TEXT_BLOCK,
PAYMENT_MILESTONES, TERMS_CONDITIONS, SIGNATURE_BLOCK. Every item carries the
same shape: description, dimensions, finish, qty, unit_rate, discount_pct,
gst_rate — line_total is always computed, never trusted from a template.
"""
from __future__ import annotations

import copy
import re


def _item(description, dimensions="", finish="", qty=1, unit_rate=0, discount_pct=0, gst_rate=18):
    return {
        "description": description, "dimensions": dimensions, "finish": finish,
        "qty": qty, "unit_rate": unit_rate, "discount_pct": discount_pct, "gst_rate": gst_rate,
    }


def _milestones(*stages):
    """stages: [(label, pct), ...] — must sum to 100."""
    return [{"label": label, "pct": pct} for label, pct in stages]


TEMPLATES = [
    {
        "id": "interior-modular-joinery",
        "name": "Interior & Modular Joinery",
        "division": "Furniture",
        "sections": [
            {
                "id": "sec-living", "type": "ITEM_GRID", "title": "Living Room",
                "items": [
                    _item("TV Unit — Wall Mounted", "8ft x 2ft x 1.5ft", "Laminate + Veneer", unit_rate=45000),
                    _item("Crockery Unit", "6ft x 7ft x 1.5ft", "PU Matte", unit_rate=62000),
                ],
            },
            {
                "id": "sec-kitchen", "type": "ITEM_GRID", "title": "Modular Kitchen",
                "items": [
                    _item("Base Cabinets", "10ft run", "Marine Ply + Acrylic", unit_rate=1200, qty=10),
                    _item("Wall Cabinets", "8ft run", "Marine Ply + Acrylic", unit_rate=950, qty=8),
                    _item("Soft-Close Hardware (Hinges + Channels)", "", "Hettich", unit_rate=8500, qty=1),
                ],
            },
            {
                "id": "sec-bedroom", "type": "ITEM_GRID", "title": "Master Bedroom",
                "items": [
                    _item("Wardrobe — Sliding Shutter", "10ft x 8ft", "PU Matte + Mirror", unit_rate=95000),
                ],
            },
            {
                "id": "sec-payment", "type": "PAYMENT_MILESTONES", "title": "Payment Schedule",
                "items": [], "milestones": _milestones(("Advance on order confirmation", 40),
                                                        ("On material delivery to site", 40),
                                                        ("On completion & handover", 20)),
            },
            {
                "id": "sec-terms", "type": "TERMS_CONDITIONS", "title": "Terms & Scope",
                "items": [],
                "text": "Quote valid for 15 days. Site measurements to be reconfirmed before production. "
                        "Civil, electrical and plumbing work outside scope unless listed above.",
            },
            {"id": "sec-sign", "type": "SIGNATURE_BLOCK", "title": "Sign-off", "items": []},
        ],
    },
    {
        "id": "architectural-doors-glazing",
        "name": "Architectural Doors & Glazing",
        "division": "D&W",
        "sections": [
            {
                "id": "sec-doors", "type": "ITEM_GRID", "title": "Doors",
                "items": [
                    _item("Main Door — Solid Core", "3.5ft x 7ft", "Teak Veneer", unit_rate=38000),
                    _item("Internal Flush Doors", "3ft x 7ft", "Laminate Finish", unit_rate=9500, qty=4),
                ],
            },
            {
                "id": "sec-glazing", "type": "ITEM_GRID", "title": "Windows & Glazing (per sqft)",
                "items": [
                    _item("uPVC Sliding Window", "5ft x 4ft = 20 sqft", "5mm Toughened Glass", unit_rate=420, qty=20),
                    _item("Aluminium Fixed Glazing", "8ft x 6ft = 48 sqft", "8mm Toughened, Frosted", unit_rate=650, qty=48),
                ],
            },
            {
                "id": "sec-payment", "type": "PAYMENT_MILESTONES", "title": "Payment Schedule",
                "items": [], "milestones": _milestones(("Advance on order confirmation", 50),
                                                        ("Before dispatch to site", 30),
                                                        ("On installation completion", 20)),
            },
            {
                "id": "sec-terms", "type": "TERMS_CONDITIONS", "title": "Installation Terms",
                "items": [],
                "text": "Profile and glass specification as listed; frame color subject to sample approval. "
                        "Site to be ready (structural opening finished) before installation date. "
                        "Warranty: 5 years on hardware, 10 years on profile against manufacturing defects.",
            },
            {"id": "sec-sign", "type": "SIGNATURE_BLOCK", "title": "Sign-off", "items": []},
        ],
    },
    {
        "id": "surface-coatings-texture-paint",
        "name": "Surface Coatings & Texture Paint",
        "division": "MAP",
        "sections": [
            {
                "id": "sec-interior", "type": "ITEM_GRID", "title": "Interior Walls (per sqft)",
                "items": [
                    _item("Primer + Putty (2 coats)", "1200 sqft", "Wall Putty", unit_rate=18, qty=1200),
                    _item("Premium Emulsion Topcoat (2 coats)", "1200 sqft", "Luxury Emulsion", unit_rate=32, qty=1200),
                ],
            },
            {
                "id": "sec-texture", "type": "ITEM_GRID", "title": "Feature Wall Texture",
                "items": [
                    _item("Textured Coating — Accent Wall", "180 sqft", "Stone/Sand Finish", unit_rate=95, qty=180),
                ],
            },
            {
                "id": "sec-payment", "type": "PAYMENT_MILESTONES", "title": "Payment Schedule",
                "items": [], "milestones": _milestones(("Advance on order confirmation", 50),
                                                        ("On completion", 50)),
            },
            {
                "id": "sec-terms", "type": "TERMS_CONDITIONS", "title": "Warranty & Scope",
                "items": [],
                "text": "Coverage rates are per single coat as specified; actual consumption may vary with "
                        "surface porosity. Warranty: 5 years against peeling/flaking on interior emulsion, "
                        "2 years on exterior texture coating, subject to no structural dampness.",
            },
            {"id": "sec-sign", "type": "SIGNATURE_BLOCK", "title": "Sign-off", "items": []},
        ],
    },
]

TEMPLATES_BY_ID = {t["id"]: t for t in TEMPLATES}


def list_templates() -> list[dict]:
    """Summary cards for the template picker — full sections fetched only on apply."""
    return [{"id": t["id"], "name": t["name"], "division": t["division"],
             "section_count": len(t["sections"])} for t in TEMPLATES]


def get_template(template_id: str) -> dict | None:
    return TEMPLATES_BY_ID.get(template_id)


# ── Per-division quotation presets ─────────────────────────────────────────
# How each division's quotation reads and prints: the logo, the line layout
# (Doors & Windows in millimetres with an opening specification per line),
# the rounding of the net payable, and the standard highlights and terms a
# new quote starts with. One engine; only these settings differ by division.
#
# GENERIC applies to every company. COMPANY_PRESETS layers a company's own
# branding on top (logo files live in backend/assets/brand/<tenant>/).

# Specification printed under each line. `list` names the Master Data list
# the value comes from; `strict` lists refuse other values (the others only
# suggest); `column` prints the value in its own column rather than in the
# description (Furniture's colour, MAP's finish); `print` is the label the
# quotation prints when it differs from the screen's ("Finish: Akzonobel Coating").
DW_SPEC_FIELDS = [
    {"key": "pattern", "label": "Pattern"},
    {"key": "series", "label": "Series", "list": "dw_series", "strict": True},
    {"key": "section", "label": "Section Company", "print": "Section", "list": "dw_sections", "strict": True},
    {"key": "glass", "label": "Glass", "list": "dw_spec_glass", "strict": True},
    {"key": "color_type", "label": "Color Type", "print": "Finish", "list": "dw_color_types", "strict": True},
    {"key": "color_name", "label": "Color Name", "list": "dw_color_names"},
    {"key": "location", "label": "Location", "list": "dw_locations"},
    {"key": "make", "label": "Make", "list": "dw_makes", "strict": True},
    {"key": "brand", "label": "Brand", "list": "dw_brands", "strict": True},
]
FURNITURE_SPEC_FIELDS = [
    {"key": "colour", "label": "Colour / Finish", "column": True},
    {"key": "size", "label": "Size"},
]
# Kitchens and wardrobes (Lucente Kitchens): a module is priced per unit; its size, carcass and shutter finish
# print under the description (W × D × H in mm), so sizes never turn the rate into a per-area price.
KITCHEN_SPEC_FIELDS = [
    {"key": "size", "label": "Size (W × D × H mm)"},
    {"key": "carcass", "label": "Carcass"},
    {"key": "shutter", "label": "Shutter / Finish", "column": True},
    {"key": "hardware", "label": "Hardware"},
]
MAP_SPEC_FIELDS = [
    {"key": "finish", "label": "Finish", "list": "map_finishes", "column": True},
    {"key": "colour", "label": "Colour code"},
]

# layout: "catalogue" (picture, model number, colour, description, unit price,
# qty), "openings" (Doors & Windows: typology, specification, W×H mm, sft),
# "finish" (MAP: picture, finish, description, rate per sft, area) or
# "area" (W×H / sft lines when a line has dimensions, else qty × rate).
#
# Money behaviour, all off unless a division/company turns it on:
#   tax_transport  GST is charged on transport / H&T too
#   gst_extra      the quotation's grand total is before GST, with "GST extra"
#                  (the order value kept by the CRM still includes it)
#   discount_style "less" prints Less : Discount then the taxable value;
#                  "after" prints the value after discount (Furniture)
#   markup         customer rate = MFG rate × markup on lines that carry one
#   catalogue_markup  MADIO price = vendor (landing) price × this, for products
#                  imported from vendors' catalogues (0 = use `markup`)
#   validity_days  a new quotation's validity (0 = the CRM default)
#   payment_plans  [{"above": ₹, "stages": [{"label", "pct"}]}]
#   quote_fields   per-quotation facts printed as terms, e.g. the aluminium rate
_BLANK = {"tax_pct": None, "spec_fields": [], "spec_defaults": {}, "terms": [], "highlights": [], "bank": [], "contact": "",
          "note": "", "logo": "", "tagline": "", "invocation": "", "tax_transport": False, "gst_extra": False,
          "discount_style": "less", "total_label": "NET AMOUNT PAYABLE (₹)", "markup": 0, "validity_days": 0,
          "payment_plans": [], "quote_fields": [], "wastage": False, "typologies": False, "catalogue_markup": 0,
          # [low, high]: the markups a quotation or a line may choose (D&W at MADIO: 1.4 – 1.8); [] = any.
          "markup_range": [],
          # The standard term that states the GST rate ("{gst}" = the quotation's rate). It sits in `terms` too;
          # when a quotation's rate changes, retarget_gst_terms rewrites it. `gst_term_legacy`: earlier wordings.
          "gst_term": "", "gst_term_legacy": []}
GENERIC = {
    "Furniture": {**_BLANK, "layout": "catalogue", "dims": "ft", "round_to": 1, "line_label": "Items",
                  "transport_label": "H&T", "spec_fields": FURNITURE_SPEC_FIELDS, "discount_style": "after",
                  "total_label": "TOTAL"},
    "MAP": {**_BLANK, "layout": "finish", "dims": "ft", "round_to": 1, "line_label": "Areas",
            "transport_label": "Transport / Handling", "spec_fields": MAP_SPEC_FIELDS, "wastage": True,
            "total_label": "GRAND TOTAL"},
    "Kitchens": {**_BLANK, "layout": "catalogue", "dims": "mm", "round_to": 1, "line_label": "Modules",
                 "transport_label": "Installation & Transport", "spec_fields": KITCHEN_SPEC_FIELDS,
                 "total_label": "GRAND TOTAL"},
    "Wardrobes": {**_BLANK, "layout": "catalogue", "dims": "mm", "round_to": 1, "line_label": "Units",
                  "transport_label": "Installation & Transport", "spec_fields": KITCHEN_SPEC_FIELDS,
                  "total_label": "GRAND TOTAL"},
    "D&W": {**_BLANK, "layout": "openings", "dims": "mm", "round_to": 100, "round_mode": "down", "line_label": "Windows",
            "spec_fields": DW_SPEC_FIELDS, "transport_label": "Transport / Handling", "typologies": True},
}

# Lucente Kitchens (tenant "lucente"): name, tagline, address, email, website and logo as supplied by Lucente, and the
# milestone plan from the brief (50 / 40 / 10). GSTIN, phone, bank and standard terms are left blank until the
# company provides them (nothing is invented here); they print as soon as they are set.
_LUCENTE_PLAN = [{"above": 0, "stages": [{"label": "Advance with order", "pct": 50},
                                         {"label": "On material readiness", "pct": 40},
                                         {"label": "After installation & handover", "pct": 10}]}]
COMPANY_PRESETS = {
    "lucente": {
        "_all": {"tax_pct": 18, "name": "Lucente Kitchens", "tagline": "The Art Of Contemporary Living",
                 "address": "100 Feet Rd & Ayyappa Society Rd, Siddhi Vinayak Nagar, Madhapur, Hyderabad, "
                            "Telangana 500081",
                 "email": "raghu.lucente@gmail.com", "website": "www.lucentekitchens.com",
                 "validity_days": 15, "payment_plans": _LUCENTE_PLAN,
                 "pdf_colors": {"dark": "#2B2B2B", "accent": "#C9A55C", "pale": "#F4F1EA"}},
        "Kitchens": {"name": "Lucente Kitchens", "logo": "kitchens.png"},
        "Wardrobes": {"name": "Lucente Wardrobes", "logo": "kitchens.png"},
    },
    "madio": {
        "_all": {
            "tax_pct": 18,
            "address": "Plot No. 25, Road No. 1, Shilpa Hills, Izzath Nagar, Kondapur, Hyderabad – 500 084",
            "phone": "040-3520 9199 • +91 99486 01899",
            "contact": "Manager: +91 99486 01899 / +91 91007 88899",
            # Vendor catalogue products sell at 2.6 × the brochure (landing) price.
            "catalogue_markup": 2.6,
        },
        # As on MADIO's Doors & Windows quotation template (AF-2610-182,
        # Oct 2026): rate = MFG ₹/sft × 1.6, "Less : Discount", GST @ 18% on
        # the taxable value and transport, net payable rounded.
        "D&W": {
            "invocation": "|| Shree Ganeshaya Namah ||",
            "name": "Madio Doors & Windows", "logo": "dw.png", "tagline": "Premium Aluminium Doors & Windows",
            "payable_to": "MADIO DOORS & WINDOWS",
            "markup": 1.6, "tax_transport": True, "validity_days": 3,
            # The markup a D&W quotation (or one of its lines) may choose over the vendor's rate
            # (docs/DW_VENDOR_ESTIMATES.md); the 1.6 above is the default until someone picks one.
            "markup_range": [1.1, 2.0],
            "spec_defaults": {"series": "Madio Domal 27", "section": "CPHN REGULAR", "glass": "5 mm Clear Toughen",
                              "color_type": "Akzonobel Coating", "make": "Hivik", "brand": "MDW"},
            "payment_plans": [
                {"above": 100000, "stages": [{"label": "Advance with PO", "pct": 70},
                                             {"label": "Before dispatch", "pct": 20},
                                             {"label": "After delivery", "pct": 10}]},
                {"above": 0, "stages": [{"label": "Advance with confirmed order", "pct": 100}]},
            ],
            "quote_fields": [{"key": "aluminium_rate", "label": "Aluminium 6063 rate (₹/kg)", "type": "number",
                              "term": "Aluminium Alloy 6063 price at the time of quotation: ₹{value}/kg plus GST."}],
            "gst_term": "GST @ {gst}% will be applied on all applicable charges.",
            "gst_term_legacy": ["{gst}% GST will be applied on all applicable charges."],
            "highlights": [
                "6063 Virgin Aluminium — Certified premium grade, produced from primary aluminium for purity and consistency.",
                "T6 Temper — Heat-treated for maximum strength and rigidity, ensuring structural reliability.",
                "AkzoNobel Powder Coating — World-class finish with superior UV resistance, colour stability and corrosion protection.",
                "Custom Glass Solutions — This project integrates {glass} as specified, with diversified glass options "
                "available to suit bespoke architectural visions.",
            ],
            "terms": [
                "Area calculation is accurate only for simple rectangular frames.",
                "All windows and doors are manufactured by MADIO DOORS & WINDOWS.",
                "Glass will be float / toughened glass of a reputed make, as per quotation.",
                "Quotation is based on client-approved dimensions and specifications.",
                "Payment for orders above ₹1,00,000: 70% advance with PO, 20% before dispatch, 10% after delivery.",
                "Payment for orders up to ₹1,00,000: 100% advance with confirmed order.",
                "All payments to be made in favour of MADIO DOORS & WINDOWS.",
                "Materials will be delivered within 30 days from receipt of advance payment.",
                "Scaffolding, security, water and electricity at site to be provided free of cost by the client.",
                "Transport / handling is charged as shown above; installation or re-delivery, if required, will be charged extra.",
                "This rate is valid for 3 days from the date of quotation due to aluminium price fluctuation.",
                "GST @ {gst}% will be applied on all applicable charges.",
                "After installation, any glass breakage at site is entirely the client’s liability.",
                "Our liability is limited to rectifying or replacing materials with manufacturing defects only.",
            ],
        },
        # Terms as on MADIO's MAP quotations (e.g. AF-2610-178, Oct 2026).
        # GST is added on the sheet: Total Before GST (areas + H & T), GST (18%) in rupees, GRAND TOTAL incl. GST
        # (the order value the CRM keeps). It was "GST (18%) Extra" with a total before GST (AF-2610-178).
        "MAP": {"name": "MAP — Madio Architectural Plasters", "logo": "map.png",
                # MAP's own numbers and website (jags, 2026-12-05): brochures, QR codes and quotations.
                "phone": "040-3520 9199 • +91 99486 01899 • +91 99486 01799", "website": "www.madio.in/map",
                "tagline": "Premium Architectural Plasters", "transport_label": "H & T Charges",
                "gst_extra": True, "tax_transport": True,
                "gst_term": "GST ({gst}%) is shown above and included in the grand total.",
                "gst_term_legacy": ["GST ({gst}%) is extra and will be added to the invoice: the amount above is before GST."],
                "payment_plans": [{"above": 0, "stages": [{"label": "Before delivery", "pct": 100}]}],
                "terms": [
                    "Scaffolding / stools / ladders, power and water on site are in the customer's scope.",
                    "Applicators' accommodation is in the customer's scope.",
                    "The customer checks colours, patterns and finishes on the first coat / sample only; "
                    "the company is not responsible for changes after that.",
                    "100% payment before delivery (cheque payments after clearance only).",
                    "Area includes wastage.",
                    "GST ({gst}%) is shown above and included in the grand total.",
                ]},
        # Subtotal → After Discount → H&T (untaxed) → GST 18% on the value
        # after discount → TOTAL (Sohini Builders, AF-2602-100).
        "Furniture": {
            "name": "Madio Furniture", "logo": "furniture.png", "tagline": "Madio Furniture",
            "validity_days": 7,
            # 90% advance with PO, the balance before delivery above ₹1,00,000: the same split the terms below
            # state (owner's decision, Nov 2026; it was 80% / 20% on the Jul 2026 quotes).
            "payment_plans": [
                {"above": 100000, "stages": [{"label": "Advance with PO", "pct": 90},
                                             {"label": "Before delivery", "pct": 10}]},
                {"above": 0, "stages": [{"label": "Before dispatch / delivery", "pct": 100}]},
            ],
            "print_layouts": [{"key": "", "label": "Catalogue (standard)"},
                              {"key": "pricelist", "label": "Picture price list (MRP / offer price)"}],
            "note": "Thank you for considering Madio Furniture. We appreciate the opportunity to collaborate on "
                    "your project and remain committed to delivering exceptional craftsmanship, quality, and service.",
            # As on MADIO Furniture's quotation sheet (AF-2610-181, Oct 2026): payment & pricing, customised
            # orders, then delivery, installation & warranty.
            "terms": [
                "Individual product prices quoted are exclusive of GST, which will be charged extra at the applicable rate.",
                "Unloading, handling and transportation charges are extra and in the customer's scope.",
                "Customised orders are confirmed only on receipt of a 90% advance. The balance must be paid in full "
                "before delivery; cheque payments are treated as received only after clearance.",
                "Quoted prices are valid until the date stated above, after which they are subject to revision.",
                "Designs and prices for customised items are indicative until final design approval and may vary "
                "based on actual site measurements and the accessories selected.",
                "Final design, dimensions, fabric/leather, colour and finish must be approved in writing by the "
                "customer before production. Changes after approval may incur additional cost and time.",
                "Once production has started, customised orders cannot be cancelled, returned or exchanged, and the "
                "advance paid is non-refundable.",
                "Slight variations in colour, shade, texture and grain of fabric, leather, wood and other natural "
                "materials compared with samples or images are natural and are not defects.",
                "Handcrafted items may vary by up to ±1 inch from the specified dimensions. Product images are for "
                "reference only.",
                "Delivery timelines for customised items are indicative and start from the date of final design "
                "approval and receipt of the advance.",
                "The customer must ensure clear site access (doorways, lifts, staircases). The company is not "
                "responsible if items cannot be moved in due to site constraints.",
                "For ceiling-mounted items such as the Jhula, the customer is responsible for the structural suitability "
                "of the ceiling/slab. Installation hardware and fixing charges are extra unless stated.",
                "The customer must check furniture colour, finish and any damage at the time of delivery. The company "
                "is not responsible for claims raised after delivery is accepted.",
                "Goods not taken within 7 days of being ready may attract storage charges and are held at the "
                "customer's risk.",
                "Warranty covers manufacturing defects only and excludes normal wear and tear, misuse, moisture, "
                "direct sunlight and fading.",
                "All disputes are subject to Hyderabad jurisdiction.",
            ],
            "bank": ["Name: MADIO FURNITURE", "Ac no: 99927276363999", "Bank: HDFC BANK", "Branch: Hitech City",
                     "IFSC: HDFC0000545"],
        },
    },
}

# Optional print layouts a quote can choose (quote.print_layout), per division.
PRINT_LAYOUTS = {"pricelist": "Picture price list (MRP / offer price)"}

DIVISION_ALIASES = {"dw": "D&W", "d&w": "D&W", "doors & windows": "D&W", "doors and windows": "D&W",
                    "map": "MAP", "furniture": "Furniture",
                    "kitchen": "Kitchens", "kitchens": "Kitchens", "lucente kitchens": "Kitchens",
                    "modular kitchen": "Kitchens", "wardrobe": "Wardrobes", "wardrobes": "Wardrobes"}


def division_key(division: str) -> str:
    d = str(division or "").strip()
    return DIVISION_ALIASES.get(d.lower(), d if d in GENERIC else "Furniture")


def division_preset(tenant_id: str, division: str, settings: dict | None = None) -> dict:
    """The quotation preset for a company's division (always a fresh copy).
    `settings` is the company's saved quotation settings (Master Data →
    Quotations): a markup (or vendor catalogue markup) set there replaces the
    preset's."""
    key = division_key(division)
    company = COMPANY_PRESETS.get(str(tenant_id or ""), {})
    out = {"division": key, "name": "", "invocation": "", "address": "", "phone": "", "email": "", "website": "",
           "payable_to": "",
           **copy.deepcopy(GENERIC[key])}
    for layer in (company.get("_all") or {}, company.get(key) or {}):
        for k, v in layer.items():
            out[k] = copy.deepcopy(v)
    for field in ("markup", "catalogue_markup"):
        saved = ((settings or {}).get(field) or {}).get(key)
        if saved is not None:
            try:
                out[field] = max(0.0, float(saved))
            except (TypeError, ValueError):
                pass
    out["terms"] = [gst_text(t, out.get("tax_pct")) for t in out.get("terms") or []]
    return out


def gst_text(template: str, pct) -> str:
    """A term with "{gst}" filled by a rate: 18 -> "18", 9.5 -> "9.5" (no rate given = 18)."""
    try:
        rate = float(pct) if pct not in (None, "") else 18.0
    except (TypeError, ValueError):
        rate = 18.0
    return str(template).replace("{gst}", f"{rate:g}")


def retarget_gst_terms(terms: list, preset: dict, pct) -> list:
    """`terms` with the division's standard GST term restated at `pct`. Only the standard wording (current or
    an earlier one, at whatever rate it was written) is rewritten: a term someone worded themselves is theirs."""
    current = preset.get("gst_term") or ""
    if not current:
        return list(terms or [])
    shapes = [re.compile(re.escape(t).replace(re.escape("{gst}"), r"\d+(?:\.\d+)?"))
              for t in [current, *(preset.get("gst_term_legacy") or [])] if "{gst}" in t]
    wanted = gst_text(current, pct)
    return [wanted if any(sh.fullmatch(str(t)) for sh in shapes) else t for t in terms or []]


def glass_highlight(text: str, lines: list) -> str:
    """Fill "{glass}" in a highlight with the glass the quotation's lines use."""
    if "{glass}" not in text:
        return text
    seen = []
    for l in lines or []:
        g = str(((l.get("specs") or {}).get("glass")) or "").strip()
        if g and g.lower() not in [x.lower() for x in seen]:
            seen.append(g)
    # "6 mm Toughen" reads "6 mm Toughened glass", as the template's own sentence does.
    glass = " / ".join(re.sub(r"(?i)\btoughen$", "Toughened", g) for g in seen) + " glass" if seen else "toughened glass"
    return text.replace("{glass}", glass)


def quote_field_terms(preset: dict, extra: dict | None) -> list[str]:
    """Terms carrying a per-quotation fact (the aluminium rate), when filled."""
    out = []
    for f in preset.get("quote_fields") or []:
        value = str((extra or {}).get(f["key"]) or "").strip()
        if value and f.get("term"):
            out.append(f["term"].replace("{value}", value))
    return out


def office_bank_lines(office: dict) -> list:
    """The company's bank account as saved in Master Data → Company & GST (the one its tax invoices print)."""
    o = office or {}
    rows = [("Name", o.get("bank_account_name") or o.get("legal_name")), ("Ac no", o.get("bank_account_no")),
            ("Bank", o.get("bank_name")), ("Branch", o.get("bank_branch")), ("IFSC", o.get("bank_ifsc")),
            ("UPI", o.get("upi_id"))]
    if not (o.get("bank_account_no") or o.get("upi_id")):
        return []
    return [f"{k}: {str(v).strip()}" for k, v in rows if str(v or "").strip()]


def with_seller(preset: dict, saved: dict | None, office: dict | None) -> dict:
    """The preset with MADIO's own GSTIN and bank details for the quotation (docs/QUOTATIONS.md "Our GSTIN and bank
    details on every quotation"). Each comes from the first place it is saved: the division's own (Master Data →
    Quotations → Seller details), the division's standard preset, then the company's Company & GST record. Nothing is
    made up: what isn't saved anywhere isn't printed."""
    out = dict(preset)
    own = ((saved or {}).get(out.get("division") or "") or {})
    o = office or {}
    out["seller_gstin"] = str(own.get("gstin") or out.get("seller_gstin") or o.get("gstin") or "").strip().upper()
    out["seller_legal_name"] = str(own.get("legal_name") or out.get("seller_legal_name") or o.get("legal_name") or "").strip()
    bank = [str(b).strip() for b in (own.get("bank") or []) if str(b).strip()]
    out["bank"] = bank or list(out.get("bank") or []) or office_bank_lines(o)
    return out
