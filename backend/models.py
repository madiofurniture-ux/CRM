"""Pydantic models for MADIO CRM."""
import re
from pydantic import AliasChoices, BaseModel, Field, ConfigDict, field_validator, model_validator, ValidationInfo
from typing import Any, Dict, List, Literal, Optional
from datetime import datetime, timezone
import secrets
import string
import uuid

import lifecycle as lc


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def new_id() -> str:
    return str(uuid.uuid4())


_PUBLIC_ID_ALPHABET = string.ascii_lowercase + string.digits


def new_public_id(length: int = 11) -> str:
    """A short, random, opaque id safe to put in a URL in place of a record's real database id.
    Unlike a sequential display number ("C-0042"), it carries no information about how many
    records exist or which one came before it, so it can't be walked by incrementing. Generated
    with `secrets` (cryptographically random), not `random`. Collision handling (retry against the
    database) is the caller's job — see relations.assign_public_id."""
    return "".join(secrets.choice(_PUBLIC_ID_ALPHABET) for _ in range(length))


# The GST actually charged on a received bank transfer is a property of that
# payment (it mirrors the tax invoice raised against it), so it keeps a real
# default rather than 0.
GST_DEFAULT = 18.0

# Documents (quotes, invoices, PO lines) default to 0%
# instead: a pre-filled 18% silently taxed drafts that were never meant to
# carry GST, and it is far safer for a rate to be visibly missing than
# invisibly wrong. The UI offers these slabs as one-click choices.
GST_DOC_DEFAULT = 0.0
GST_SLABS = [0.0, 5.0, 12.0, 18.0, 28.0]


# ------- Users -------
class UserBase(BaseModel):
    model_config = ConfigDict(extra="ignore")
    username: str
    name: str
    role: str = "user"  # "admin" or "user" — the absolute superuser bypass; never governed by role_id
    icon: str = "U"  # short label or emoji
    color: str = "#C85A32"
    pages: Optional[List[str]] = None  # None == all pages (admin) — legacy grant, still honored when role_id is unset
    team_id: Optional[str] = ""
    role_id: Optional[str] = ""   # "" = legacy role/pages behavior (every pre-P2 account)
    phone: Optional[str] = ""
    email: Optional[str] = ""
    active: bool = True
    shared_login: bool = False   # a role login shared by several people, not a person (left out of staff pickers)
    can_view_cost: bool = False  # may see landing price / margin (admin and accountant always can)
    # Works in every division whatever their Role's "Divisions this role works in" says (docs/ROLE_DIVISIONS.md
    # "People who work in every division"). Not given = a new person starts in every division (a shared role
    # login does not); an account saved before this existed reads as not set (None = limited by the Role).
    all_divisions: Optional[bool] = None
    # Permission sets (roles with kind "permission_set") given to this person on top of their Role: they only add.
    permission_set_ids: List[str] = Field(default_factory=list)
    # Last day each permission set counts for this person ({set_id: "YYYY-MM-DD"}, India time; permissions.py
    # "Access until a date"). A set with no entry counts until it is taken away.
    permission_set_until: Dict[str, str] = Field(default_factory=dict)
    # True once this person's own "Other pages" ticks have moved into a permission set (backend/screens.py): their
    # Role and permission sets then decide those screens, not `pages`. Set only by the move, or a restore.
    screens_in_sets: bool = False
    # --- Payroll (all optional with defaults: every account that existed
    # before this feature reads back as an unpaid 'monthly' record with a zero
    # rate, which produces a zero payout rather than a crash or a guess.) ---
    division: Optional[str] = ""          # Furniture / Finishes / Doors & Windows — payroll filter
    pay_model: str = "monthly"            # "monthly" (salaried) | "daily" (wage)
    base_pay_rate: float = 0.0            # monthly salary, or per-day wage
    overtime_eligible: bool = False
    overtime_rate_multiplier: float = 1.0
    # Sites this user may check in at. Empty == fall back to the single office
    # geofence in OfficeSettings, which is how attendance worked before sites
    # existed. String ids (new_id()), consistent with every other link here.
    assigned_site_ids: List[str] = Field(default_factory=list)
    # Reporting manager (a users.id in the same tenant) — first approver of
    # this person's money requests. "" = none; finance approves directly.
    reports_to: Optional[str] = ""
    # Where this person lands after login, as a lib/nav.js page id (e.g.
    # "leads", "quotes"). "" = work it out from their Role: the first page
    # in nav order they can open (Dashboard itself if they can see it).
    # Not validated against the Role's own grants here — a Role can change
    # after this is set, and the frontend falls back the same way if the
    # chosen page is no longer open to them.
    landing_page: Optional[str] = ""


class UserCreate(UserBase):
    # A temporary password (the person chooses their own at first sign-in). `pin` is the older way and
    # still accepted: a PIN account also chooses a password at first sign-in.
    password: Optional[str] = Field(default=None, max_length=128)
    pin: Optional[str] = Field(default=None, max_length=64)


class UserUpdate(BaseModel):
    name: Optional[str] = None
    role: Optional[str] = None
    icon: Optional[str] = None
    color: Optional[str] = None
    pages: Optional[List[str]] = None
    pin: Optional[str] = None
    password: Optional[str] = Field(default=None, max_length=128)   # temporary: must be changed at next sign-in
    team_id: Optional[str] = None
    role_id: Optional[str] = None
    phone: Optional[str] = None
    email: Optional[str] = None
    active: Optional[bool] = None
    shared_login: Optional[bool] = None
    can_view_cost: Optional[bool] = None
    all_divisions: Optional[bool] = None
    permission_set_ids: Optional[List[str]] = None
    permission_set_until: Optional[Dict[str, str]] = None
    division: Optional[str] = None
    pay_model: Optional[str] = None
    base_pay_rate: Optional[float] = None
    overtime_eligible: Optional[bool] = None
    overtime_rate_multiplier: Optional[float] = None
    assigned_site_ids: Optional[List[str]] = None
    reports_to: Optional[str] = None
    landing_page: Optional[str] = None


class UserPublic(UserBase):
    id: str
    created_at: str
    # Computed at sign-in: true when this person has no valid Role, so every module is closed to them.
    needs_role: bool = False
    # True while this session must choose a password before anything else (auth.password_setup_required).
    must_set_password: bool = False


class LoginRequest(BaseModel):
    username: str = Field(max_length=120)        # username, or the email on the staff account
    password: Optional[str] = Field(default=None, max_length=128)
    pin: Optional[str] = Field(default=None, max_length=64)   # an account that has not chosen a password yet
    shared_device: bool = False          # "This is a shared computer": signed out after the company's idle limit


class LoginResponse(BaseModel):
    token: str
    user: UserPublic
    must_set_password: bool = False
    session: Optional[dict] = None


class PasswordSet(BaseModel):
    current: str = Field(default="", max_length=128)        # the PIN or password the account has now
    new_password: str = Field(max_length=128)


class GoogleSignIn(BaseModel):
    credential: str = Field(max_length=8192)                 # the ID token from Google Identity Services
    shared_device: bool = False


# ------- Visitors -------
class VisitorRemark(BaseModel):
    """One dated remark entry. Visitors carry a list of these instead of one
    flat string, so a follow-up note never overwrites the one before it."""
    model_config = ConfigDict(extra="ignore")
    id: Optional[str] = None
    text: str
    at: Optional[str] = None  # ISO timestamp, stamped server-side if missing


class VisitorBase(BaseModel):
    model_config = ConfigDict(extra="ignore")
    date: str
    # `name` stays the canonical display/search field, same convention as Lead — first_name/surname
    # are the structured input; normalize_visitor composes `name = f"{first_name} {surname}"` on every
    # write that touches either, so the two can never drift apart. See LeadBase for the fuller rationale.
    name: str
    first_name: Optional[str] = ""
    surname: Optional[str] = ""
    # "Male" / "Female" / "Company" — "" means legacy/unset, kept for records
    # created before this field existed.
    customer_type: Optional[str] = ""
    location: Optional[str] = ""
    source: Optional[str] = ""          # how they found us (Master Data → Lists → Lead sources, shared with Lead)
    reference: Optional[str] = ""       # display name, kept for legacy rows / CSV export
    reference_id: Optional[str] = ""    # Architect.id when linked via the picker
    referred_by: Optional[str] = ""     # a referral partner (e.g. "Navaki"), for walk-ins counted by referrer
    # Who walked in (docs/VISITOR_TO_LEAD.md "Architects at the store"): "" / "customer" = a customer's walk-in;
    # "architect" = an architect on their own (reference_id is that architect; no customer, never a lead).
    visit_kind: Optional[str] = ""
    # A customer's walk-in where the linked architect (reference_id) came to the store with them.
    architect_came: Optional[bool] = False
    # Visitor type (backend/visit_types.py, docs/FOOTFALL.md): regular / architect_referral / customer_referral /
    # navaki / architect / with_architect. Shaped into the fields above by server._shape_visit_type.
    visit_type: Optional[str] = ""
    referrer_customer_id: Optional[str] = ""   # Customer.id of the customer who referred them (customer_referral)
    phone: Optional[str] = ""
    phone_country_code: Optional[str] = "+91"   # beside `phone` (lifecycle.normalize_phone_for_country)
    requirement: Optional[str] = ""
    attend_person: Optional[str] = ""     # display name, kept for legacy rows / CSV export
    attend_person_id: Optional[str] = ""  # Staff (users) id when linked via the picker
    # Shared credit (docs/STAFF_NAMES.md): [{id, name, pct}] when two or three staff handled it together, the owner
    # included, shares adding up to 100. Checked server-side (staff_names.shape_owner).
    team_credit: List[dict] = Field(default_factory=list)
    site_visit: Optional[str] = ""
    customer_id: Optional[str] = ""       # Customer.id — set when resolved to (or created as) an existing customer
    # What the walk-in wants, possibly from several divisions (MAP + Furniture …): `divisions` in the order picked,
    # `division` = the first (main) one; server._shape_divisions keeps the two together.
    division: Optional[str] = ""
    divisions: List[str] = []
    # Accepts either the new list-of-entries shape or a legacy plain string;
    # normalize_visitor() upgrades a legacy string to a single entry on write.
    remarks: Optional[Any] = Field(default_factory=list)
    status: Optional[str] = "New"  # New / Quoted / Negotiation / Delivered / Lost
    stage: Optional[str] = "New"
    ticket_value: Optional[float] = 0


class VisitorCreate(VisitorBase):
    # first_name/surname/location are deliberately NOT hard-required here (same tradeoff as
    # LeadCreate) — the interactive Log Visitor form is what insists on them, client-side.
    @model_validator(mode="before")
    @classmethod
    def _compose_name(cls, data):
        # Safety net for any caller that sends the split fields without composing `name` itself
        # (the frontend already sends it composed, same as the Lead form).
        if isinstance(data, dict) and not str(data.get("name") or "").strip():
            composed = " ".join(p for p in (str(data.get("first_name") or "").strip(),
                                             str(data.get("surname") or "").strip()) if p)
            if composed:
                data["name"] = composed
        return data


class Visitor(VisitorBase):
    id: str
    created_at: str


# ------- Leads -------
class RemarkEntry(BaseModel):
    """One timestamped remark on a Lead. Leads carry a list of these so a
    follow-up note never overwrites the one before it. Distinct from
    VisitorRemark above: that one predates this and uses {id, text, at}; this
    also records who wrote it, the same way `log` entries carry `by`."""
    model_config = ConfigDict(extra="ignore")
    id: Optional[str] = None
    text: str
    created_at: Optional[str] = None   # ISO timestamp, stamped server-side if missing
    author_name: Optional[str] = ""    # acting user's name, stamped server-side if missing


class LeadBase(BaseModel):
    model_config = ConfigDict(extra="ignore")
    # Who / which project this record is for (relations.py keeps these right).
    customer_id: Optional[str] = ""
    contact_id: Optional[str] = ""        # Contact lookup: the person's card (server-owned, server._fill_contact_lookup)
    project_id: Optional[str] = ""
    date: str
    # `name` stays the canonical display/search field — every existing reader
    # (search, CSV export, relations.py customer linking, quotes/invoices,
    # WhatsApp) expects a plain person name, not "Name - Location". first_name
    # /surname are the structured input on the form; normalize_lead composes
    # `name = f"{first_name} {surname}"` server-side on every write that
    # touches either, so the two can never drift apart.
    name: str
    first_name: Optional[str] = ""
    surname: Optional[str] = ""
    # Country code for `phone`, e.g. "+91". Default is India; normalize_lead
    # only applies the strict 10-digit Indian mobile rule when this is "+91" —
    # any other code gets a loose digits-only length check, since this app
    # has no per-country validation rules.
    phone_country_code: Optional[str] = "+91"
    # Ticked when a lead is taken without a phone number in hand (e.g. a
    # walk-in who'll confirm later) — LeadCreate's _phone_required_unless_...
    # validator only requires `phone` when this is false. Declared before
    # `phone` below on purpose: a Pydantic field_validator can only see
    # sibling fields that were already validated, i.e. declared earlier.
    check_with_manager: bool = False
    phone: Optional[str] = ""
    source: Optional[str] = ""    # channel the lead came through, e.g. "Referral" / "Instagram"
    architect_id: Optional[str] = ""    # Architect.id, set when source == "Architect"
    architect_name: Optional[str] = ""  # display name, prepopulated from the picker
    architect_came: Optional[bool] = False  # the architect came to the store with the customer (from the walk-in)
    reference: Optional[str] = ""  # the specific person/campaign/handle, e.g. "Ramesh Kumar" / "@madiointeriors"
    # The record `reference` names, when picked from the Reference picker (or carried from the walk-in):
    # architect / customer / staff / contact = that record's id; partner = a referral partner by name only ("Navaki").
    # Blank = typed text (a campaign, a handle). server.normalize_lead checks the id is this company's.
    reference_type: Optional[str] = ""
    reference_id: Optional[str] = ""
    stage: str = "New"  # New, Contacted, Qualified, Quoted, Won, Lost
    follow_up_date: Optional[str] = ""
    # Kept a plain string on purpose: CSV export and the leads list filter
    # still read it, and old rows only have this. New notes are appended to
    # `remarks_history` instead — a legacy string surfaces there as the first
    # entry on read (see normalize_remarks_history), never migrated in place.
    remarks: Optional[str] = ""
    remarks_history: List[RemarkEntry] = Field(default_factory=list)
    assigned_to: Optional[str] = ""     # display name, kept for legacy rows / CSV export
    assigned_to_id: Optional[str] = ""  # Staff (users) id when linked via the picker
    # Shared credit (docs/STAFF_NAMES.md): [{id, name, pct}] when two or three staff handled it together, the owner
    # included, shares adding up to 100. Checked server-side (staff_names.shape_owner).
    team_credit: List[dict] = Field(default_factory=list)
    attended_by: Optional[str] = ""       # who met the lead — linked to Team/Users by name
    confidence_level: Optional[float] = None  # 0-100 — sales rep's read on close probability
    team_id: Optional[str] = ""           # direct team link for reporting; independent of assigned_to's own team_id
    visitor_id: Optional[str] = ""        # lineage when converted from a Visitor
    value: Optional[float] = 0
    # Go-live CRM fields. All optional so every existing row and client keeps
    # working; server.normalize_lead validates email/division/priority/whatsapp.
    division: Optional[str] = ""          # Furniture / D&W / MAP — the main one of `divisions`
    divisions: List[str] = []             # every division the customer wants (from the walk-in)
    email: Optional[str] = ""
    whatsapp: Optional[str] = ""          # blank = same as phone
    # Short locality word (e.g. "Miyapur", "Kukatpally") — mandatory on
    # creation, shown next to the name ("FirstName Surname - Location") in
    # the list. Not the full postal address — see `address`/`map_link` below.
    location: Optional[str] = ""
    # The actual full address, free text, for someone to go find the place —
    # distinct from the short `location` word above. `map_link` is a pasted
    # Google Maps pin/share URL, kept as-is (not validated as a real Maps
    # link — any URL the rep finds useful is fine).
    address: Optional[str] = ""
    map_link: Optional[str] = ""
    requirement: Optional[str] = ""
    priority: Optional[str] = "Medium"    # Low / Medium / High / Hot
    next_action: Optional[str] = ""       # what happens at follow_up_date
    # Dated, multi-entry audit trail: [{at, by, by_id, text, confidence_level, kind}].
    # `remarks` above stays a plain string (unmigrated) — old screens still read it.
    log: List[dict] = Field(default_factory=list)
    custom_fields: dict = Field(default_factory=dict)  # key (CustomFieldDef.key) -> value
    # Why it was lost: one of the Master Data "Lost reasons" list, plus a free note. Required when an edit moves
    # the lead into a lost stage (server.validate_stage); `lost_at` / `lost_by` are stamped by the server then.
    lost_reason: Optional[str] = ""
    lost_note: Optional[str] = ""


class LeadCreate(LeadBase):
    # Redeclared as required (no default): Pydantic v2 doesn't run
    # field_validators against a value that was never supplied and fell
    # back to LeadBase's "" default, so a payload that omits the key
    # entirely would otherwise sail through. Required + the validators
    # below together close both gaps (missing key AND empty string).
    # Redeclared required (no default) so the field stays required *for
    # Pydantic introspection purposes* (forms-engine/PUT-blanking guards both
    # key off field.is_required()) — but an empty string is still a valid
    # str, so this alone doesn't reject "". _phone_required_unless_... below
    # is what actually rejects blank/missing, and only when check_with_manager
    # isn't ticked.
    phone: str
    #
    # first_name/surname/location are deliberately NOT required here, even
    # though the Leads form treats all three as mandatory (blocks Save
    # client-side) — CSV bulk import (csv_engine.py) creates leads through
    # this same model from files that only ever had a plain `name` column,
    # with no first_name/surname/location to map. Making them hard-required
    # here would silently fail every imported row. The interactive form is
    # the only place that needs to insist on them, so it does.
    source: str
    reference: str
    # "Yes, this is a new enquiry": saves a lead even though the customer already has an open lead on this number in
    # the same division (server._alert_open_lead). Never stored.
    confirm_new_lead: Optional[bool] = None

    @model_validator(mode="before")
    @classmethod
    def _reference_from_architect(cls, data):
        # Source Architect with the architect picked: that architect is the Reference, so it isn't asked twice.
        if isinstance(data, dict) and not str(data.get("reference") or "").strip() \
                and str(data.get("source") or "").strip() == "Architect" and str(data.get("architect_name") or "").strip():
            data = {**data, "reference": str(data["architect_name"]).strip()}
            if str(data.get("architect_id") or "").strip():
                data["reference_type"], data["reference_id"] = "architect", str(data["architect_id"]).strip()
        return data

    @field_validator("source")
    @classmethod
    def _source_required(cls, v):
        if not str(v or "").strip():
            raise ValueError("Source is required")
        return v

    @field_validator("reference")
    @classmethod
    def _reference_required(cls, v):
        if not str(v or "").strip():
            raise ValueError("Reference is required")
        return v

    @field_validator("name")
    @classmethod
    def _valid_name(cls, v):
        return lc.validate_person_name(v)

    @field_validator("confidence_level", mode="before")
    @classmethod
    def _snap_confidence(cls, v):
        return lc.snap_confidence(v)

    @field_validator("phone")
    @classmethod
    def _phone_required_unless_check_with_manager(cls, v, info: ValidationInfo):
        # A field_validator (not model_validator) on purpose: its error carries
        # loc=("phone",), which is what lets validate_partial_update's PUT
        # guard (server.py) recognise this as blocking an edit that actually
        # touches `phone` — a model-level error has no field loc and that
        # guard would silently let it through. check_with_manager is declared
        # earlier in LeadBase so it's already in info.data here.
        if not info.data.get("check_with_manager") and not str(v or "").strip():
            raise ValueError("Phone number is required (or tick \"Check with manager\")")
        return v

    @model_validator(mode="before")
    @classmethod
    def _compose_name(cls, data):
        # The frontend sends `name` already composed from first_name+surname;
        # this is a safety net for any other caller that sends the split
        # fields without doing so itself.
        if isinstance(data, dict) and not str(data.get("name") or "").strip():
            composed = " ".join(p for p in (str(data.get("first_name") or "").strip(),
                                             str(data.get("surname") or "").strip()) if p)
            if composed:
                data["name"] = composed
        return data


class Lead(LeadBase):
    id: str
    created_at: str


# ------- Floors (stock-ledger warehouse/floor color coding) -------
class FloorBase(BaseModel):
    model_config = ConfigDict(extra="ignore")
    name: str
    color: Optional[str] = ""  # one of PALETTE_KEYS (server.py) — assigned server-side if blank


class FloorCreate(FloorBase):
    pass


class Floor(FloorBase):
    id: str
    created_at: str


# ------- Architects / Contacts -------
class ArchitectBase(BaseModel):
    model_config = ConfigDict(extra="ignore")
    name: str
    firm: Optional[str] = ""
    type: Optional[str] = "Architect"  # Architect / Builder / Designer / Vendor
    location: Optional[str] = ""
    phone: Optional[str] = ""
    phone_country_code: Optional[str] = "+91"   # beside `phone` (lifecycle.normalize_phone_for_country)
    email: Optional[str] = ""   # optional; captured by the Lead modal's inline create sub-form
    # Optional extra contacts, e.g. a site PM or second number — [{name, phone}].
    alternate_contacts: Optional[Any] = Field(default_factory=list)
    last_contact: Optional[str] = ""
    visited: bool = False
    assigned_to: Optional[str] = ""     # display name, kept for legacy rows / CSV export
    assigned_to_id: Optional[str] = ""  # Staff (users) id when linked via the picker
    remarks: Optional[str] = ""


class ArchitectCreate(ArchitectBase):
    pass


class Architect(ArchitectBase):
    id: str
    created_at: str


# ------- Quotes -------
class QuoteBase(BaseModel):
    model_config = ConfigDict(extra="ignore")
    # Who / which project this record is for (relations.py keeps these right).
    customer_id: Optional[str] = ""
    contact_id: Optional[str] = ""        # Contact lookup: the person's card (server-owned, server._fill_contact_lookup)
    project_id: Optional[str] = ""
    # Auto-number, given by the server on save (server._next_quote_no); never typed, never changed.
    quote_no: Optional[str] = ""
    date: str
    customer: str
    reference: Optional[str] = ""
    # Who referred the deal (Architect / referral partner / customer / staff / referrer contact), from the same
    # ReferencePicker as leads (server._shape_quote_reference). An architect also sits in `architect_id`.
    reference_type: Optional[str] = ""
    reference_id: Optional[str] = ""
    architect_id: Optional[str] = ""
    architect_name: Optional[str] = ""
    phone: Optional[str] = ""
    division: str = "Furniture"  # Furniture / MAP / D&W
    by_user: Optional[str] = ""
    # Shared credit (docs/STAFF_NAMES.md): [{id, name, pct}] when two or three staff handled it together, the owner
    # included, shares adding up to 100. Checked server-side (staff_names.shape_owner).
    team_credit: List[dict] = Field(default_factory=list)
    stage: str = "Quoted"
    lead_id: Optional[str] = ""           # lineage back to the originating lead
    value: float = 0
    # Settlement split on the quote. `other` was called `cash` before the
    # Other / Direct Settlement rename — the alias keeps pre-rename quote
    # rows and older clients readable.
    other: Optional[float] = Field(0, validation_alias=AliasChoices("other", "cash"))
    bank: Optional[float] = 0
    mode: Optional[str] = "Walk-in"
    remarks: Optional[str] = ""
    # Remarks & terms as separate points (warranty, payment, delivery…), in
    # print order. `remarks` mirrors them as one text block for older
    # screens, exports and lists; see lifecycle.quote_terms.
    terms: List[str] = Field(default_factory=list)
    line_items: Optional[List[dict]] = []
    subtotal: Optional[float] = 0
    tax_pct: Optional[float] = GST_DOC_DEFAULT
    tax_total: Optional[float] = 0
    grand_total: Optional[float] = 0
    # ---- workspace: line-item builder, discount approval, versions ----
    # `discount` is an absolute rupee amount off the subtotal, not a percentage
    # (LineItem.discount_pct is the per-line percentage and is unrelated).
    version: int = 1
    # Offer validity. Defaults to quote date + QUOTE_VALIDITY_DAYS on create;
    # an open quote past it reads as expired (lc.quote_expired).
    valid_until: Optional[str] = ""
    discount: Optional[float] = 0
    # When set, the discount is this % of the subtotal and follows the lines
    # ("Less : Discount 10%"); `discount` then holds the amount it comes to.
    discount_pct: Optional[float] = 0
    # Transport / handling (taxed or not per the division preset) and the
    # rounding that makes the net payable a round figure — lifecycle.quote_total.
    transport: Optional[float] = 0
    # Per-quotation facts the division prints as terms, e.g. Doors & Windows'
    # aluminium 6063 rate at the time of quotation ({"aluminium_rate": 480}).
    extra: Optional[dict] = None
    # Server-owned: the totals come from workspace lines (kept in step with
    # them on every line change), not from a typed value.
    priced_by_lines: Optional[bool] = False
    # "" = the division's standard quotation; "pricelist" = picture price list.
    print_layout: Optional[str] = ""
    round_off: Optional[float] = 0
    # "" (none needed) | "pending" | "approved" | "rejected"
    approval: Optional[str] = ""
    approved_by: Optional[str] = ""
    approved_at: Optional[str] = ""
    # Dated, multi-entry follow-up ledger: [{at, by, by_id, text, confidence_level, kind}]
    log: List[dict] = Field(default_factory=list)
    confidence_level: Optional[float] = None   # 0-100 — latest read on close probability
    next_follow_up: Optional[str] = ""         # denormalized from the latest log entry, for dashboard bucketing
    # Why the customer said no (Master Data "Lost reasons") + a note; required on moving to a lost stage.
    lost_reason: Optional[str] = ""
    lost_note: Optional[str] = ""
    # ---- Visual drag-and-drop builder (optional — a quote can stay a plain
    # line-item quote via QuoteWorkspace and never touch these). Same quote
    # record either way: one id, one quote_no, one stage/approval workflow,
    # one deal-won path — never a second parallel "quotation" entity.
    template_id: Optional[str] = ""      # which pre-built industry template this was instantiated from, if any
    layout_config: Optional[dict] = None  # {section_order: [ids], visible: {id: bool}, column_headers: {...}}
    sections: Optional[List[dict]] = None  # [{id, type, title, tax_rate, discount_pct, items: [...]}]
    financial_summary: Optional[dict] = None  # {subtotal, total_discount, total_tax, grand_total}
    # GST details (gst_details.py, docs/GST_DETAILS.md): who the buyer is for GST and where the supply goes. Checked
    # server-side; `is_igst` follows from them (CGST + SGST in the home state, IGST across states / SEZ / export).
    gst_type: Optional[str] = ""          # Unregistered / Registered / Composition / SEZ / Export
    gstin: Optional[str] = ""
    gst_legal_name: Optional[str] = ""    # the name on the GST registration, when it differs from the customer's
    place_of_supply: Optional[str] = ""   # state; blank = the company's home state
    is_igst: Optional[bool] = False


class QuoteCreate(QuoteBase):
    @field_validator("confidence_level", mode="before")
    @classmethod
    def _snap_confidence(cls, v):
        return lc.snap_confidence(v)


class Quote(QuoteBase):
    id: str
    created_at: str


# ------- Sales (a.k.a. Sales Orders — same collection, "balance" is the
# order's balance_due) -------
class SaleBase(BaseModel):
    model_config = ConfigDict(extra="ignore")
    # Who / which project this record is for (relations.py keeps these right).
    customer_id: Optional[str] = ""
    contact_id: Optional[str] = ""        # Contact lookup: the person's card (server-owned, server._fill_contact_lookup)
    project_id: Optional[str] = ""
    sale_no: str
    date: str
    customer: str
    division: str = "Furniture"
    quote_ref: Optional[str] = ""
    quote_id: Optional[str] = ""          # links back to the source quote, for idempotent auto-conversion
    lead_id: Optional[str] = ""           # lineage back to the originating lead
    # The architect / interior designer on the deal (from the quotation, else its lead): the order's Architect lookup.
    architect_id: Optional[str] = ""
    architect_name: Optional[str] = ""
    by_user: Optional[str] = ""
    # Shared credit (docs/STAFF_NAMES.md): [{id, name, pct}] when two or three staff handled it together, the owner
    # included, shares adding up to 100. Checked server-side (staff_names.shape_owner).
    team_credit: List[dict] = Field(default_factory=list)
    value: float = 0
    paid: float = 0
    balance: float = 0                    # balance_due
    tax_total: Optional[float] = 0       # GST inside value; P&L counts value − tax_total
    status: str = "PENDING"               # PENDING / PARTIAL / PAID
    stage: str = "Delivered"
    remarks: Optional[str] = ""
    line_items: Optional[List[dict]] = []  # snapshot of quote lines at conversion time
    # "" / Partly dispatched / Dispatched / Partly delivered / Delivered — follows the order's
    # delivery challans (delivery_challans.py), never typed.
    delivery_status: Optional[str] = ""
    # awaiting_procurement / partially_ready / ready_for_dispatch / dispatched / installed — rolled up from the
    # order's lines (sales_order_items, docs/HYBRID_FULFILMENT.md), never typed.
    fulfilment_status: Optional[str] = ""
    # GST details (gst_details.py, docs/GST_DETAILS.md): who the buyer is for GST and where the supply goes. Checked
    # server-side; `is_igst` follows from them (CGST + SGST in the home state, IGST across states / SEZ / export).
    gst_type: Optional[str] = ""          # Unregistered / Registered / Composition / SEZ / Export
    gstin: Optional[str] = ""
    gst_legal_name: Optional[str] = ""    # the name on the GST registration, when it differs from the customer's
    place_of_supply: Optional[str] = ""   # state; blank = the company's home state
    is_igst: Optional[bool] = False


class SaleCreate(SaleBase):
    pass


class Sale(SaleBase):
    id: str
    created_at: str


# ------- Vendors -------
VENDOR_TYPES = ("Supplier", "Applicator", "Manufacturer")


class VendorBase(BaseModel):
    model_config = ConfigDict(extra="ignore")
    name: str
    code: Optional[str] = ""  # VEN-NNN, assigned server-side (see lifecycle.next_vendor_code)
    vendor_type: Optional[str] = "Supplier"   # Supplier / Applicator (MAP painting crews) / Manufacturer
    division: Optional[str] = ""              # "" = any division
    phone: Optional[str] = ""
    contact_person: Optional[str] = ""
    gstin: Optional[str] = Field("", max_length=20)   # matches the vendor's own documents (read vendor document)
    active: bool = True

    @field_validator("gstin", mode="before")
    @classmethod
    def _clean_gstin(cls, v):
        return re.sub(r"\s+", "", str(v or "")).upper()


class VendorCreate(VendorBase):
    pass


class Vendor(VendorBase):
    id: str
    created_at: str


# ------- Inventory -------
class InventoryBase(BaseModel):
    model_config = ConfigDict(extra="ignore")
    sku: str
    name: str
    category: Optional[str] = ""
    vendor: Optional[str] = ""       # vendor name — derived server-side from vendor_id, admin/accountant only on read
    vendor_id: Optional[str] = ""    # Vendor.id, set via the picker
    vendor_code: Optional[str] = ""  # vendor's serial code — derived server-side, visible to everyone
    model_no: Optional[str] = ""
    qty: int = 1
    cost: float = 0
    mrp: float = 0
    price_tiers: List[dict] = Field(default_factory=list)   # [{min_qty, price}] — quantity price breaks, MRP basis
    # Reorder point (docs/STOCK_REORDER.md): when what is free to sell (on hand − reserved by orders) falls to
    # `reorder_level` the item is low on stock; `reorder_qty` is how many to buy then. None = not watched.
    reorder_level: Optional[float] = Field(None, ge=0)
    reorder_qty: Optional[float] = Field(None, ge=0)
    margin: float = 0
    status: str = "In Stock"  # In Stock / Display / Sold / Missing / Reserved
    location: Optional[str] = "Warehouse"     # where most of it is; the rest of the quantity (see `places`) is here
    # Pieces kept somewhere else: [{location, qty}], e.g. 2 on display, 2 on the floor, the rest in the godown
    # (lifecycle.clean_places keeps them tidy and never above `qty`). docs/STOCK_PLACES.md
    places: List[dict] = Field(default_factory=list)
    # Pieces kept at the company's other stock sites [{site_id, qty}]; the main site holds the rest
    # (stock_sites.clean_site_stock, docs/STOCK_SITES.md). `in_transit` (on a dispatched transfer) is server-owned.
    site_stock: Optional[List[dict]] = None
    image_url: Optional[str] = ""
    vendor_code: Optional[str] = ""
    division: Optional[str] = ""  # Division.slug, for the price-tag's division logo/brand color
    # Always stored in millimetres regardless of what the entry form was set
    # to — the price-tag PDF and every report read these directly, so a row
    # whose numbers meant inches would silently corrupt them. `dimension_unit`
    # records only which unit to DISPLAY and re-edit in; it never changes what
    # the three *_mm fields mean.
    width_mm: Optional[float] = None
    height_mm: Optional[float] = None
    depth_mm: Optional[float] = None
    dimension_unit: Optional[str] = "mm"  # "mm" | "in" — display/entry unit only
    material_finish: Optional[str] = ""
    # Colour and finish for the Stock filters (docs/STOCK_COLOUR_FINISH.md): free text with the company's own words
    # offered; an item without them is filtered by the colour / finish words in its material and name.
    colour: Optional[str] = Field("", max_length=60)
    finish: Optional[str] = Field("", max_length=60)
    # The size as printed on the showroom price tag ("L-8.9*W-3.2*H-1.7", "141 x 52 x 77 cm"): free text, because a
    # sofa set or a recliner is not three numbers. The *_mm fields above stay the measured size.
    dimensions: Optional[str] = Field("", max_length=160)
    # Billing details the quote/invoice product picker fills in.
    hsn: Optional[str] = ""
    gst_pct: Optional[float] = None
    unit: Optional[str] = "pcs"
    # Tally's view of this item (server-owned, set only by the Tally import).
    # The CRM's own `qty` stays the stock of record; these sit alongside it.
    tally_name: Optional[str] = ""
    tally_qty: Optional[float] = None
    tally_rate: Optional[float] = None
    tally_synced_at: Optional[str] = ""

    @field_validator("dimension_unit")
    @classmethod
    def _valid_dimension_unit(cls, v):
        v = str(v or "mm")
        if v not in ("mm", "in"):
            raise ValueError("dimension_unit must be mm or in")
        return v


class InventoryCreate(InventoryBase):
    # Left blank, the server gives the next code in the item's division series (docs/STOCK_SKU.md).
    sku: Optional[str] = ""
    # Optional: a new item can be saved before its vendor is known and shows as "Vendor missing"
    # on Inventory until one is set (docs/INVENTORY_REVAMP_PLAN.md step 5). A vendor that is set can
    # be changed but not removed (normalize_inventory in server.py).
    vendor_code: Optional[str] = ""

    @field_validator("location")
    @classmethod
    def _canonical_floor(cls, v):
        return lc.normalize_location(v)


class InventoryItem(InventoryBase):
    id: str
    created_at: str


# ------- Tasks -------
class TaskBase(BaseModel):
    model_config = ConfigDict(extra="ignore")
    # Who / which project this record is for (relations.py keeps these right).
    customer_id: Optional[str] = ""
    project_id: Optional[str] = ""
    title: str
    priority: str = "Medium"  # Low / Medium / High / Urgent
    due_date: Optional[str] = ""
    due_time: Optional[str] = ""          # "HH:MM" (IST) — with due_date, when the reminder pops up
    remind_minutes: Optional[int] = None  # pop up this many minutes before; None = no reminder
    assigned_to: Optional[str] = ""
    category: Optional[str] = "General"
    division: Optional[str] = ""  # Division.slug the task is for ("" = not division-specific)
    ref: Optional[str] = ""
    ref_type: Optional[str] = ""  # "" / lead / quote / sale / project — what `ref` points at
    linked_entity_name: Optional[str] = ""  # display name for ref/ref_type, e.g. the project's customer name
    architect_id: Optional[str] = ""    # Architect.id when the task is about an architect (name set server-side)
    architect_name: Optional[str] = ""
    notes: Optional[str] = ""
    done: bool = False
    # Optional — turn a to-do into a timed appointment (what Meet Planner used to be for): due_time is then the
    # start, end_time the end, and location/attendees are shown alongside, same as a meeting (normalize_task
    # checks end_time is after due_time). A task with no end_time stays a plain to-do.
    end_time: Optional[str] = ""
    location: Optional[str] = ""
    attendees: List[str] = []
    # Daily Planner fields — `date` is the day this task is planned for
    # (distinct from `due_date`, which is a deadline, not a plan slot).
    # `status` is the richer state Daily Planner needs; `done` stays the
    # boolean the original Tasks page reads — normalize_task keeps both in
    # sync regardless of which UI made the edit.
    date: Optional[str] = ""
    time_slot: Optional[str] = ""
    status: str = "Pending"  # Pending / In Progress / Completed / Rolled Over
    completed_at: Optional[str] = ""
    is_recurring: bool = False
    updated_at: Optional[str] = ""


class TaskCreate(TaskBase):
    pass


class Task(TaskBase):
    id: str
    created_at: str
    created_by: Optional[str] = ""
    created_by_id: Optional[str] = ""  # stamped server-side; personal-visibility key


# ------- Stock reception and delivery (docs/STOCK_FLOW.md) -------
# The workflow builder's field catalog for these two (workflow_rules.ENTITY_MODELS): what a stage may require and an
# automation may set. The records themselves are written by their own routes, never through these models.
GRN_STATUSES = ["Expected", "Arrived", "Checked", "Received", "Cancelled"]
DC_STATUSES = ["Draft", "Dispatched", "Delivered", "Cancelled"]


class GoodsReceiptCreate(BaseModel):
    model_config = ConfigDict(extra="ignore")
    expected_date: Optional[str] = ""
    assigned_to: Optional[str] = ""      # who receives it at the store
    check_note: Optional[str] = ""       # what the check found (damage, shortage)
    notes: Optional[str] = ""
    status: str = "Expected"


class StockCountCreate(BaseModel):
    """Stock counts (stock_counts.py): the fields a stage may require. Lines and status are route-owned."""
    model_config = ConfigDict(extra="ignore")
    title: Optional[str] = ""
    assigned_to: Optional[str] = ""      # who counts
    approver: Optional[str] = ""         # who approves it (their task when it is sent in)
    location: Optional[str] = ""         # the floor / area counted ("" = everywhere)
    category: Optional[str] = ""
    notes: Optional[str] = ""
    reject_reason: Optional[str] = ""
    status: str = "Draft"


class DeliveryChallanCreate(BaseModel):
    model_config = ConfigDict(extra="ignore")
    date: Optional[str] = ""
    delivery_by: Optional[str] = ""      # who takes it to the customer
    vehicle_no: Optional[str] = ""
    driver_name: Optional[str] = ""
    driver_phone: Optional[str] = ""
    transporter: Optional[str] = ""
    delivery_address: Optional[str] = ""
    remarks: Optional[str] = ""
    received_by: Optional[str] = ""
    status: str = "Draft"


# ------- Line item (shared by Quotes / Invoices / POs) -------
class LineItem(BaseModel):
    model_config = ConfigDict(extra="ignore")
    sku: Optional[str] = ""
    description: str = ""
    hsn: Optional[str] = ""
    qty: float = 1
    rate: float = 0
    # Free-text unit of measure for furniture/interiors line items priced by
    # area or length rather than piece count (e.g. laminate/glazing by sqft,
    # beading/edge-banding by rft). Purely descriptive — qty*rate math is
    # already unit-agnostic (a 20 sqft line is just qty=20), so this only
    # needs to round-trip for display on the quote/invoice PDF.
    unit: Optional[str] = ""
    discount_pct: Optional[float] = 0
    tax_pct: Optional[float] = GST_DOC_DEFAULT  # GST slab for this line (HSN/SAC dependent)
    # Purchase order lines read from a vendor's PDF: the row's pictures (po_pictures) and a small preview.
    picture_id: Optional[str] = ""
    thumb: Optional[str] = ""
    price_auto: Optional[bool] = False   # rate follows the stock item's quantity price breaks
    # A cost the vendor billed on the PO (transport, packing, loading ...), not a product: never a stock item; its
    # value is spread over the product lines' landing cost (lifecycle.po_landing_units).
    is_charge: Optional[bool] = False
    # Services (application, installation) carry a SAC code instead of an HSN; Tally keeps them apart.
    sac: Optional[str] = ""
    # Bought for a sales order (docs/HYBRID_FULFILMENT.md): the order line this PO line fills. Written by the server
    # when it raises the PO; a client can't add one (normalize_purchase_order keeps only those already on the PO).
    sales_order_item_id: Optional[str] = ""
    sale_line_id: Optional[str] = ""
    # Goods Receipt Note: the vendor's real unit price, before GST, when it differs from the agreed one.
    actual_unit_cost: Optional[float] = None


class PurchaseLineItem(LineItem):
    """A purchase order line. Lines entered on an order sheet (docs/ORDER_SHEETS.md) also carry the sheet's columns
    (finish, colour, the numbered material quantities) and which sheet row they are, so the sheet and the PO stay one."""
    finish: Optional[str] = ""
    colour: Optional[str] = ""
    materials: Optional[List[Dict[str, Any]]] = None
    sheet_id: Optional[str] = ""
    sheet_row_id: Optional[str] = ""
    # Unit conversion set at Receive goods (docs/PURCHASE_RECEIPT.md): stock units per ordered unit, and the stock
    # unit. Kept through PO edits so a later receipt converts the same way.
    per_unit: Optional[float] = None
    stock_unit: Optional[str] = ""


class PurchaseExtraCost(BaseModel):
    """A cost of getting the goods here that is not on the vendor's bill (transport paid in cash, unloading ...).
    Counted in the stock's landing cost only: pay and book it through Money requests / Cashbook as usual."""
    model_config = ConfigDict(extra="ignore")
    label: str = ""
    amount: float = 0


# ------- Purchase Orders (outbound: what WE buy from a vendor) -------
# Reuses LineItem above rather than defining a PO-specific line: it already
# carries exactly what a PO line needs (sku, description, hsn, qty, rate,
# discount_pct, tax_pct). Totals are computed server-side via lc.po_totals,
# never trusted from the client.
PO_STATUSES = ["Draft", "Issued", "Received", "Cancelled"]
# A PO only becomes real committed spend once it leaves Draft, and a
# Cancelled one stops being spend — this is the set project P&L counts.
PO_COMMITTED_STATUSES = {"Issued", "Received"}


class PurchaseOrderBase(BaseModel):
    model_config = ConfigDict(extra="ignore")
    customer_id: Optional[str] = ""   # from its project (relations.py)
    po_no: Optional[str] = ""        # PO-YYMM-NNN, assigned server-side
    date: str = ""
    vendor_id: str = ""
    vendor_name: Optional[str] = ""  # derived server-side from vendor_id
    vendor_code: Optional[str] = ""  # derived server-side from vendor_id
    project_id: Optional[str] = ""   # when this PO is bought against a project — feeds project P&L
    # One sale order can have many POs: the sale this PO is bought for (filled from
    # the project's order by relations.py), so margin per order = sale value − its POs.
    sale_id: Optional[str] = ""
    quote_id: Optional[str] = ""
    # 1-1 with the vendor order placed for the same work. Server-owned: set from
    # ManufacturerOrder.po_id, never taken from a client.
    manufacturer_order_id: Optional[str] = ""
    division: Optional[str] = ""
    line_items: List[PurchaseLineItem] = Field(default_factory=list)
    # Raised from an order sheet (docs/ORDER_SHEETS.md): the sheet's id. Written by the server only.
    order_sheet_id: Optional[str] = ""
    subtotal: float = 0
    tax_total: float = 0
    grand_total: float = 0
    # Half billing (docs/PURCHASE_RECEIPT.md): the vendor bills `billing_pct` % of the real price, the rest is paid
    # in cash. cash_part, landing_total (real cost before GST) and payable_total are server-computed; all four are
    # seen only by people who may see landing prices.
    billing_pct: Optional[float] = None
    cash_part: float = 0
    landing_total: float = 0
    payable_total: float = 0
    # Landing cost of the stock (docs/PURCHASE_RECEIPT.md): costs beyond the vendor's bill and how they (and the
    # lines marked as charges) are spread over the products. extra_total and stock_cost_total are server-computed;
    # all four are for people who may see landing prices, and none of them changes the PO's money (lc.po_net / po_payable).
    extra_costs: List[PurchaseExtraCost] = Field(default_factory=list)
    cost_split: Optional[str] = None      # value (default) | qty | equal
    extra_total: float = 0
    stock_cost_total: float = 0
    payment_terms: Optional[str] = ""
    delivery_address: Optional[str] = ""
    expected_date: Optional[str] = ""
    # Draft never counts as committed spend; Cancelled stops counting. Only
    # Issued/Received feed project P&L material cost (see compute_project_pnl).
    status: str = "Draft"            # Draft / Issued / Received / Cancelled
    by_user: Optional[str] = ""
    remarks: Optional[str] = ""
    # "" (no approval needed) | "pending" | "approved" | "rejected" — derived
    # server-side from lc.po_needs_approval(grand_total), same shape as
    # Quote.approval. A "pending" PO cannot move to Issued/Received.
    approval: Optional[str] = ""
    approved_by: Optional[str] = ""
    approved_at: Optional[str] = ""
    # Cumulative received qty per line_items index (GRN) — index-aligned,
    # padded with 0 for lines not yet received. Populated by
    # POST /purchase-orders/{id}/receive, never by the client directly.
    received_qty: List[float] = Field(default_factory=list)

    @field_validator("status")
    @classmethod
    def _valid_status(cls, v):
        v = str(v or "Draft")
        if v not in PO_STATUSES:
            raise ValueError(f"status must be one of {PO_STATUSES}")
        return v


class PurchaseOrderCreate(PurchaseOrderBase):
    @field_validator("vendor_id")
    @classmethod
    def _vendor_required(cls, v):
        if not str(v or "").strip():
            raise ValueError("A vendor is required on a purchase order")
        return v


class PurchaseOrder(PurchaseOrderBase):
    id: str
    created_at: str


# ------- Manufacturer Orders (job-work placed WITH a manufacturer) -------
# Deliberately its own collection rather than more optional columns on
# PurchaseOrderBase above. The two documents disagree on almost everything
# that matters: a PO is a multi-line, per-HSN document with a procurement
# status axis (Draft/Issued/Received/Cancelled) and no settlement split at
# all, whereas this carries ONE agreed amount at one rate, a production
# status axis, a reference photo, and a bank/Other split settlement with a
# running balance. Bolting the second status enum onto PurchaseOrder would
# also have silently changed PO_COMMITTED_STATUSES, which project P&L reads.
#
# What IS reused: the manufacturer is a `vendors` row (no parallel
# Manufacturer entity — server.py's _can_see_vendor_names/redact_vendor
# boundary then applies to manufacturers for free), lc.quote_total does the
# tax, and lc.next_manufacturer_order_no is the same dated sequence as PO
# numbering. An optional po_id links the job back to the internal PO raised
# for the same work.
# "Ready" (made, waiting to be sent) and "Cancelled" come from the Doors & Windows tracking sheet
# (docs/VENDOR_ORDERS.md); Cancelled is closed and never money owed.
MO_STATUSES = ["Quoted", "Confirmed", "In Production", "Ready", "Dispatched", "Delivered", "Installed", "Cancelled"]
# "Quoted" is this document's "Draft": an unaccepted quotation from a
# manufacturer is not money the business owes anyone, so it does not reach
# project P&L. Everything past it does. Same rule, same reasons, as
# PO_COMMITTED_STATUSES above.
MO_COMMITTED_STATUSES = {"Confirmed", "In Production", "Ready", "Dispatched", "Delivered", "Installed"}

# The two settlement legs, named for this codebase's real terminology:
# BANK_TRANSFER is the official/invoiceable leg, OTHER is the direct
# settlement the privacy mask exists to redact. Never "cash" — see
# normalize_settlement/OtherComponent above for the rename.
MO_PAYMENT_MODES = ["BANK_TRANSFER", "OTHER"]


class ManufacturerPayment(BaseModel):
    """One disbursement against a manufacturer order.

    Embedded on the order rather than given its own collection: a payment is
    never read outside the context of its order, there are a handful per
    order, and every write has to touch the order's due buckets in the same
    breath anyway. A separate collection would buy a second tenancy scope
    and a second CRUD surface for nothing.
    """
    model_config = ConfigDict(extra="ignore")
    id: str = ""
    date: str = ""
    mode: Literal["BANK_TRANSFER", "OTHER"] = "BANK_TRANSFER"
    amount: float = 0
    reference_no: Optional[str] = ""     # UTR for a bank transfer, voucher no otherwise
    wallet_id: Optional[str] = ""        # optional Cashbook wallet the money left
    by_user: Optional[str] = ""
    created_at: str = ""


class VendorPaymentIn(BaseModel):
    """One payment to a vendor, spread over that vendor's open orders oldest first (the tracking sheet's FIFO rule,
    docs/VENDOR_ORDERS.md). `preview` shows the split without saving anything."""
    model_config = ConfigDict(extra="ignore")
    vendor_id: str
    mode: Literal["BANK_TRANSFER", "OTHER"] = "BANK_TRANSFER"
    amount: float = 0
    date: Optional[str] = ""
    reference_no: Optional[str] = ""
    wallet_id: Optional[str] = ""
    division: Optional[str] = ""
    preview: bool = False


class ManufacturerOrderBase(BaseModel):
    model_config = ConfigDict(extra="ignore")
    customer_id: Optional[str] = ""   # from its project (relations.py)
    order_code: Optional[str] = ""    # MO-YYMM-NNN, assigned server-side
    date: str = ""
    division: Optional[str] = ""      # Division.slug — "Furniture" / "MAP" / "D&W"
    project_id: Optional[str] = ""    # when placed against a project — feeds project P&L
    sale_id: Optional[str] = ""       # the sales order this work fulfils (relations.py fills it)
    quote_id: Optional[str] = ""
    site_location: Optional[str] = ""
    client_name: Optional[str] = ""   # "Client / Party" on the tracking sheet, when no customer is linked
    description: Optional[str] = ""
    import_ref: Optional[str] = ""    # the sheet's own Order ID (ORD-009) when loaded from it; re-imports skip it
    vendor_id: str = ""               # the manufacturer, a vendors row
    vendor_name: Optional[str] = ""   # derived server-side, admin/accountant only on read
    vendor_code: Optional[str] = ""   # derived server-side, visible to everyone
    image_url: Optional[str] = ""     # shrunk JPEG data URL — this app has no blob store
    quote_no: Optional[str] = ""      # the manufacturer's own quotation reference
    rfq_id: Optional[str] = ""        # the vendor quotation request whose chosen quote made it (vendor_rfq.py)
    po_id: Optional[str] = ""         # optional link to the internal PurchaseOrder
    notes: Optional[str] = ""
    # Promised vs actual delivery. delivered_date is stamped server-side when
    # the order first reaches Delivered/Installed without one.
    promised_date: Optional[str] = ""
    delivered_date: Optional[str] = ""

    # Money. Every figure below is recomputed server-side — see
    # server.normalize_manufacturer_order and record_manufacturer_payment.
    actual_amount: float = 0          # agreed manufacturing cost, pre-tax
    tax_rate: float = GST_DOC_DEFAULT
    # Half billing (the D&W sheet: "Add 9%"): the share of the amount the vendor bills with GST. The rest is paid
    # direct (cash). None = an older order whose bank / direct split was typed by hand.
    billing_pct: Optional[float] = None
    tax_amount: float = 0
    final_total: float = 0
    bank_part: float = 0              # server: billed share + GST (paid by bank transfer)
    other_part: float = 0             # server: the unbilled share (paid direct)

    # Split settlement: what is still owed on each leg, what has been paid.
    bank_due: float = 0
    other_due: float = 0
    total_paid: float = 0
    total_balance_due: float = 0
    payments: List[ManufacturerPayment] = Field(default_factory=list)
    # Server: Unbilled / Unpaid / Partially Settled / Fully Settled (or Quoted / Cancelled), and the share paid.
    settlement_status: Optional[str] = ""
    pct_settled: float = 0

    status: str = "Quoted"
    by_user: Optional[str] = ""

    @field_validator("status")
    @classmethod
    def _valid_status(cls, v):
        v = str(v or "Quoted")
        if v not in MO_STATUSES:
            raise ValueError(f"status must be one of {MO_STATUSES}")
        return v

    @field_validator("billing_pct", mode="before")
    @classmethod
    def _share(cls, v):
        return billing_share(v)


class ManufacturerOrderCreate(ManufacturerOrderBase):
    @field_validator("vendor_id")
    @classmethod
    def _manufacturer_required(cls, v):
        if not str(v or "").strip():
            raise ValueError("A manufacturer is required on a manufacturer order")
        return v


class ManufacturerOrder(ManufacturerOrderBase):
    id: str
    created_at: str


# ------- Vendor quotation requests (RFQ, vendor_rfq.py, docs/VENDOR_RFQ.md) -------
class VendorRfqBase(BaseModel):
    model_config = ConfigDict(extra="ignore")
    rfq_no: Optional[str] = ""        # RFQ-YYMM-NNN, assigned server-side
    title: str = ""
    date: str = ""
    division: Optional[str] = ""
    respond_by: Optional[str] = ""    # when the vendors' quotes are wanted
    required_by: Optional[str] = ""   # when the goods are needed on site
    site_location: Optional[str] = ""
    client_name: Optional[str] = ""
    description: Optional[str] = ""   # scope, sent to the vendors
    notes: Optional[str] = ""         # internal, never sent
    lines: List[dict] = Field(default_factory=list)
    # What it is for: a lead, the customer quotation, its project / order (customer follows them).
    lead_id: Optional[str] = ""
    quote_id: Optional[str] = ""
    project_id: Optional[str] = ""
    sale_id: Optional[str] = ""
    customer_id: Optional[str] = ""
    copy_quote_lines: Optional[bool] = False   # on create: take the quotation's lines (never its prices)
    vendor_ids: List[str] = Field(default_factory=list)   # on create: the vendors to ask
    # Server-owned: the vendors asked and what each quoted, the status, the award.
    responses: List[dict] = Field(default_factory=list)
    status: Optional[str] = "Draft"
    awarded_response_id: Optional[str] = ""
    manufacturer_order_id: Optional[str] = ""
    closed_reason: Optional[str] = ""
    by_user: Optional[str] = ""


class VendorRfqCreate(VendorRfqBase):
    pass


class VendorRfq(VendorRfqBase):
    id: str
    created_at: str


def manufacturer_order_totals(doc: dict) -> dict:
    """actual_amount -> tax -> final_total, via the existing document tax
    helper rather than a third parallel calculator.

    lc.quote_total is the right one of the two: this order carries a single
    agreed amount at a single rate, which is exactly its shape. po_totals /
    invoice_totals both roll per-line HSN slabs up, and there are no lines
    here to roll. The zero discount is passed explicitly — a manufacturer
    order has no discount concept of its own.
    """
    pct = billing_share(doc.get("billing_pct"))
    if pct is None:
        t = lc.quote_total(lc.money(doc.get("actual_amount")), 0, lc.money(doc.get("tax_rate")))
        return {"actual_amount": t["subtotal"], "tax_amount": t["tax_total"],
                "final_total": t["grand_total"]}
    # Half billing: GST only on the billed share (the sheet's "Add 9%" on an 18% rate at 50%).
    actual = round(lc.money(doc.get("actual_amount")), 2)
    billed = round(actual * pct / 100, 2)
    tax = round(billed * lc.money(doc.get("tax_rate")) / 100, 2)
    return {"actual_amount": actual, "billing_pct": pct, "tax_amount": tax, "final_total": round(actual + tax, 2),
            "bank_part": round(billed + tax, 2), "other_part": round(actual - billed, 2)}


def billing_share(value) -> Optional[float]:
    """The billed share as a percentage 0–100, or None when not stated."""
    if value is None or value == "":
        return None
    try:
        v = float(value)
    except (TypeError, ValueError):
        return None
    return max(0.0, min(100.0, round(v, 2)))


def manufacturer_paid(doc: dict) -> dict:
    """What has been paid on each leg, from the order's own payments."""
    out = {"BANK_TRANSFER": 0.0, "OTHER": 0.0}
    for p in doc.get("payments") or []:
        mode = p.get("mode") if p.get("mode") in out else "BANK_TRANSFER"
        out[mode] = round(out[mode] + lc.money(p.get("amount")), 2)
    return out


def manufacturer_settlement(doc: dict) -> dict:
    """The tracking sheet's "FIFO Status" for one order: Quoted / Cancelled, Unbilled (no amount yet), Unpaid,
    Partially Settled or Fully Settled, and the share of the final total paid."""
    status = doc.get("status") or "Quoted"
    final = lc.money(doc.get("final_total"))
    paid = lc.money(doc.get("total_paid"))
    pct = round(min(1.0, paid / final), 4) if final > 0 else 0.0
    if status in ("Quoted", "Cancelled"):
        label = status
    elif final <= 0:
        label = "Unbilled"
    elif round(lc.money(doc.get("total_balance_due")), 2) <= 0:
        label = "Fully Settled"
    elif paid > 0:
        label = "Partially Settled"
    else:
        label = "Unpaid"
    return {"settlement_status": label, "pct_settled": pct}


# The Other / Direct Settlement leg of a manufacturer order, and everything
# that inverts to it. Same defect class mask_settlement and mask_pnl each had
# to close, and the same rule decides the boundary: a figure that RECONCILES
# is a figure that inverts.
#
# The whole settlement ledger goes, because it is an allocation of a total
# that has to stay visible:
#
#     bank_due + other_due = final_total - total_paid
#
# `final_total` cannot be masked — it is the manufacturing cost that feeds
# project P&L as material_cost, where it is deliberately NOT masked (it is
# the official, invoiceable leg, exactly as mask_pnl reasons about PO spend),
# and it is on the manufacturer's own tax document. Masking it here while
# P&L publishes it would just move the leak one screen over.
#
# Given that, `bank_due` cannot stay either, however tempting the parallel
# with mask_settlement's visible bank-transfer component. That one is an
# independently recorded receipt with its own UTR. This one is one half of a
# partition of a visible total, so publishing it IS publishing the other
# half: final_total - bank_due - total_paid = other_due. Same shape as the
# initial_balance/current_balance pair in mask_cashbook — both halves have
# to go, or neither is hidden.
#
# `payments` is emptied rather than amount-masked, for the reason mask_pnl
# drops recent_entries wholesale: an itemised list a viewer can merely COUNT
# tells them whether anything has been paid at all, and knowing total_paid
# is 0 collapses the equation above to a single subtraction. An empty list
# leaves them unable to tell "nothing paid yet" from "partly paid".
#
# What stays: actual_amount, tax_rate, tax_amount, final_total — the cost of
# the order, the same line mask_pnl draws when it keeps contract_value — plus
# the production status and every non-monetary field, so the screen stays
# usable under the mask instead of collapsing to blanks.
#
# Masked fields are None, not 0 — a zero renders as a real figure and reads
# as "nothing outstanding", which is worse than an obvious redaction.
MANUFACTURER_ORDER_MASKED_FIELDS = ("bank_due", "other_due", "total_paid", "total_balance_due",
                                    "bank_part", "other_part", "settlement_status", "pct_settled")
# On a half-billed order the GST covers only the billed share, so tax, final total and the share itself would give
# the direct part back (actual − tax ÷ rate): they go too.
MANUFACTURER_ORDER_HALF_BILLED_MASKED = ("billing_pct", "tax_amount", "final_total")


def mask_manufacturer_order(doc: dict) -> dict:
    """Redact the direct-settlement leg of one order. Returns a new dict —
    make_crud's list hands out shared references, so this must never mutate
    in place."""
    out = {**doc, **{f: None for f in MANUFACTURER_ORDER_MASKED_FIELDS}, "payments": []}
    pct = billing_share(doc.get("billing_pct"))
    if pct is not None and pct < 100:
        out.update({f: None for f in MANUFACTURER_ORDER_HALF_BILLED_MASKED})
    return out


# ------- Invoice -------
class InvoiceBase(BaseModel):
    model_config = ConfigDict(extra="ignore")
    invoice_no: Optional[str] = ""   # blank -> assigned server-side, PREFIX/FY/NNNN
    date: str
    due_date: Optional[str] = ""
    customer: str
    # Lineage. A sale-linked invoice is a tax document for money tracked on
    # the sale: its paid/balance mirror the sale's (see _sync_invoices).
    sale_id: Optional[str] = ""
    project_id: Optional[str] = ""
    quote_id: Optional[str] = ""
    customer_id: Optional[str] = ""
    billing_address: Optional[str] = ""
    phone: Optional[str] = ""
    gstin: Optional[str] = ""
    place_of_supply: Optional[str] = "Telangana"
    is_igst: bool = False  # interstate → IGST, else CGST+SGST
    gst_type: Optional[str] = ""          # from the order (gst_details.py): SEZ / Export are IGST wherever they are
    gst_legal_name: Optional[str] = ""
    line_items: List[LineItem] = []
    subtotal: float = 0
    discount_total: float = 0
    cgst: float = 0
    sgst: float = 0
    igst: float = 0
    round_off: float = 0     # to the rupee; see lifecycle.invoice_totals
    # Server-owned: stock taken out for this invoice, shortfalls found when it
    # was issued, and where it came from ("" = raised in the CRM, "tally").
    stock_posted: bool = False
    stock_warnings: List[str] = []
    source: Optional[str] = ""
    tally_guid: Optional[str] = ""
    total: float = 0
    paid: float = 0
    balance: float = 0
    by_user: Optional[str] = ""
    status: str = "Draft"  # Draft / Sent / Paid / Cancelled
    notes: Optional[str] = ""


class InvoiceCreate(InvoiceBase):
    pass


class Invoice(InvoiceBase):
    id: str
    created_at: str


# ------- Meet Planner -------
class MeetBase(BaseModel):
    model_config = ConfigDict(extra="ignore")
    customer_id: Optional[str] = ""   # from its project (relations.py)
    title: str
    date: str  # ISO date
    start_time: str = "10:00"
    end_time: str = ""                # "" = open-ended; when given it must be after start_time
    location: Optional[str] = ""
    attendees: List[str] = []
    with_person: Optional[str] = ""
    ref_type: Optional[str] = ""  # Lead / Architect / Customer / Internal
    ref_name: Optional[str] = ""
    # A meeting with an architect / designer points at their Architects
    # record (a customer meeting uses customer_id); ref_name keeps the name.
    architect_id: Optional[str] = ""
    # Direct project linkage. Tasks already had this via their generic
    # ref/ref_type pair ("project" is one of the accepted ref_type values);
    # meetings had no equivalent, so a site meeting could not be tied to the
    # project it was about.
    project_id: Optional[str] = ""
    agenda: Optional[str] = ""
    status: str = "Scheduled"  # Scheduled / Done / Cancelled
    remind_minutes: Optional[int] = 15    # pop-up reminder this many minutes before start; None = off
    created_by: Optional[str] = ""
    created_by_id: Optional[str] = ""  # stamped server-side; personal-visibility key


class MeetCreate(MeetBase):
    pass


class Meet(MeetBase):
    id: str
    created_at: str


# ------- Petty Cash -------
class PettyCashBase(BaseModel):
    model_config = ConfigDict(extra="ignore")
    date: str
    kind: str = "Out"  # In / Out
    category: str = "Misc"
    party: Optional[str] = ""
    description: str = ""
    amount: float = 0
    mode: str = "Other"  # Other (Direct Settlement) / Bank / UPI
    by_user: Optional[str] = ""
    ref: Optional[str] = ""
    receipt_url: Optional[str] = ""  # evidence photo, shrunk JPEG data URL — same convention as ManufacturerOrder.image_url
    # Pending / Approved / Rejected — derived server-side from
    # lc.petty_cash_needs_approval(kind, amount) on create; existing rows
    # default Approved so this is purely additive.
    status: str = "Approved"
    approved_by: Optional[str] = ""
    approved_at: Optional[str] = ""
    project_id: Optional[str] = ""  # "" = overhead/operating, not linked to a project
    wallet_id: Optional[str] = ""   # server-derived — the models_wallet.Wallet this voucher posted to


class PettyCashCreate(PettyCashBase):
    pass


class PettyCash(PettyCashBase):
    id: str
    created_at: str


# ------- Cashbooks (multiple named cash boxes, each with a running
# balance — distinct from the single flat PettyCash ledger above, which
# stays untouched) -------
class CashbookBase(BaseModel):
    model_config = ConfigDict(extra="ignore")
    book_name: str
    description: Optional[str] = ""
    assigned_users: List[str] = Field(default_factory=list)  # user ids with access
    initial_balance: float = 0
    current_balance: float = 0
    status: str = "ACTIVE"  # ACTIVE / ARCHIVED
    project_id: Optional[str] = ""        # "" = not linked to a project
    imprest_limit: Optional[float] = 0    # 0 = no limit; shown as a balance-vs-limit bar
    strict_overdraft: bool = False        # when true, an expense can't be approved past current_balance


class CashbookCreate(CashbookBase):
    @field_validator("book_name")
    @classmethod
    def _name_required(cls, v):
        if not str(v or "").strip():
            raise ValueError("Book name is required")
        return v


class Cashbook(CashbookBase):
    id: str
    created_at: str


class CashbookEntryBase(BaseModel):
    model_config = ConfigDict(extra="ignore")
    cashbook_id: str
    type: str                            # CASH_IN / CASH_OUT
    amount: float = 0
    category: Optional[str] = ""         # Hardware / Fuel / Refreshments / Transport / Advances / ...
    payment_mode: str = "OTHER"           # OTHER (Direct Settlement) / UPI / ONLINE
    remark: Optional[str] = ""
    receipt_url: Optional[str] = ""
    entry_person: Optional[str] = ""
    custodian_upi_id: Optional[str] = ""  # payee VPA, e.g. user@okhdfcbank — for the UPI pay deep-link
    payout_utr: Optional[str] = ""        # bank UTR reference, set once the payout is confirmed
    # CASH_IN is pre-trusted credit and lands on current_balance immediately
    # (see create_cashbook_entry) — only a CASH_OUT (expense) is created
    # Pending and only debits the book once approved (see approve_cashbook_entry).
    status: str = "Approved"             # Pending / Approved / Rejected
    approved_by: Optional[str] = ""
    approved_at: Optional[str] = ""
    # Lineage — set when the entry is a money-request payout (server-side
    # only), so project P&L can attribute spend paid from any wallet, not just
    # a project-linked one.
    money_request_id: Optional[str] = ""
    # Recorded in the book but not spending (a transfer between wallets, a
    # payment to a vendor already costed through its PO): left out of P&L.
    pnl_exclude: bool = False
    project_id: Optional[str] = ""
    sale_id: Optional[str] = ""
    quote_id: Optional[str] = ""
    lead_id: Optional[str] = ""
    # Vendor-side lineage: a payout to a vendor says which PO / vendor order it
    # settles and to whom (vendor_id derives from them). Entries tagged with a PO
    # or vendor order are already costed there, so P&L does not count them twice.
    purchase_order_id: Optional[str] = ""
    manufacturer_order_id: Optional[str] = ""
    material_receipt_id: Optional[str] = ""   # a partner invoice loaded on MAP Materials (costed there)
    vendor_id: Optional[str] = ""
    # Customer-side lineage, 1-1: the receipt (payments.id) this CASH_IN banks,
    # or the split payment (finance_payments.id) it was credited from.
    customer_payment_id: Optional[str] = ""
    finance_payment_id: Optional[str] = ""


class CashbookEntryCreate(CashbookEntryBase):
    @field_validator("type")
    @classmethod
    def _valid_type(cls, v):
        if v not in ("CASH_IN", "CASH_OUT"):
            raise ValueError("type must be CASH_IN or CASH_OUT")
        return v

    @field_validator("amount")
    @classmethod
    def _positive_amount(cls, v):
        if v <= 0:
            raise ValueError("amount must be greater than zero")
        return v


class CashbookEntry(CashbookEntryBase):
    id: str
    created_at: str


# ------- Cashbook transactions (Tally-bound double-entry ledger) -------
# Deliberately NOT the same collection as CashbookEntry above. A CashbookEntry
# is a movement of a *specific physical cash box* and mutates that box's
# current_balance; it has no counter-ledger, so it cannot express the
# Dr/Cr pair a Tally voucher requires. This is the accounting-export ledger:
# every row names both sides (from_ledger -> to_ledger) and carries its own
# Tally sync state. The two coexist; neither writes to the other.
TALLY_PAYMENT_MODES = ("UPI", "CASH", "BANK_TRANSFER")


class CashbookTxnBase(BaseModel):
    model_config = ConfigDict(extra="ignore")
    date: str = ""                       # YYYY-MM-DD; defaults to today on create
    type: str = "OUT"                    # IN (money received) | OUT (money paid)
    payment_mode: str = "CASH"           # UPI | CASH | BANK_TRANSFER
    amount: float = 0
    from_ledger: str = ""                # credited ledger (source of funds)
    to_ledger: str = ""                  # debited ledger (destination)
    reference_no: Optional[str] = ""     # UTR / UPI ref / voucher no
    narration: Optional[str] = ""
    # UPI lands from a payment app with no human in the loop, so it is parked
    # for review by default; cash and bank transfers are entered by a person
    # who already saw the counterparty. Sync is blocked until review clears.
    needs_review: bool = True
    reviewed_by: Optional[str] = ""
    reviewed_at: Optional[str] = ""
    tally_synced: bool = False
    tally_sync_time: Optional[str] = ""
    tally_voucher_type: Optional[str] = ""   # Contra / Receipt / Payment
    tally_error: Optional[str] = ""


class CashbookTxnCreate(CashbookTxnBase):
    @field_validator("type")
    @classmethod
    def _valid_type(cls, v):
        if v not in ("IN", "OUT"):
            raise ValueError("type must be IN or OUT")
        return v

    @field_validator("payment_mode")
    @classmethod
    def _valid_mode(cls, v):
        if v not in TALLY_PAYMENT_MODES:
            raise ValueError(f"payment_mode must be one of {', '.join(TALLY_PAYMENT_MODES)}")
        return v

    @field_validator("amount")
    @classmethod
    def _positive_amount(cls, v):
        if v <= 0:
            raise ValueError("amount must be greater than zero")
        return v


class CashbookTxn(CashbookTxnBase):
    id: str
    created_at: str


class CashbookEntryApproval(BaseModel):
    approved: bool
    utr_number: Optional[str] = ""  # bank UTR once the payout is actually made


class CashbookTopUp(BaseModel):
    model_config = ConfigDict(extra="ignore")
    amount: float
    payment_mode: str = "OTHER"
    remark: Optional[str] = ""
    entry_person: Optional[str] = ""
    date: Optional[str] = ""              # the day the money went in (YYYY-MM-DD); blank = today

    @field_validator("amount")
    @classmethod
    def _positive_amount(cls, v):
        if v <= 0:
            raise ValueError("amount must be greater than zero")
        return v


class CashbookExpense(BaseModel):
    model_config = ConfigDict(extra="ignore")
    amount: float
    category: Optional[str] = ""
    payment_mode: str = "OTHER"
    remark: Optional[str] = ""
    receipt_url: Optional[str] = ""
    entry_person: Optional[str] = ""
    custodian_upi_id: Optional[str] = ""  # payee VPA, captured at expense-logging time if known
    date: Optional[str] = ""              # the day it was spent (YYYY-MM-DD); blank = today; never in the future
    # What it was spent for (checked in this company and filled along the chain, like a money request); blank =
    # the wallet's own project, else overhead.
    project_id: Optional[str] = ""
    sale_id: Optional[str] = ""
    quote_id: Optional[str] = ""
    lead_id: Optional[str] = ""
    # GST on a bill (docs/PETTY_CASH.md "GST on a bill"): only when the bill shows the seller's GSTIN. `amount` stays
    # what was paid (GST included); the GST part goes to Tally as input credit and is left out of the P&L.
    vendor_gstin: Optional[str] = ""
    gst_amount: Optional[float] = 0
    gst_igst: Optional[bool] = False      # seller in another state: IGST, else CGST + SGST halves
    bill_no: Optional[str] = ""


# Attachments/photos on a lead/quote/project/architect/sale. Created via a
# multipart upload route (not a plain create_model like other collections),
# so there's no *Create variant here — server.py builds the doc dict itself
# from the parsed UploadFile.
class Document(BaseModel):
    id: str
    tenant_id: str = ""
    entity_type: str
    entity_id: str
    file_name: str
    file_url: str
    content_type: str
    size_bytes: int
    uploaded_by: str
    uploaded_at: str
    caption: Optional[str] = ""


# General Discussion Board — not tied to one record, unlike the per-record `log`
# arrays on Lead/Quote/Project. `parent_id` makes a post a reply in a thread;
# top-level posts have parent_id == "".
class DiscussionCreate(BaseModel):
    channel: str
    text: str
    mentions: Optional[List[str]] = []
    attachments: Optional[List[str]] = []  # Document ids


class Discussion(DiscussionCreate):
    id: str
    tenant_id: str = ""
    author_id: str
    author_name: str
    parent_id: str = ""
    created_at: str
    # Set only by send_direct_message, never from a client payload — a
    # forged DiscussionCreate can't grant itself DM privacy this way.
    is_dm: bool = False
    participant_ids: List[str] = Field(default_factory=list)


# A private 1:1 conversation, distinct from DiscussionCreate: no `channel`
# (the server derives one deterministically from the two participants) and
# no `attachments` (out of scope for the first cut).
class DirectMessageCreate(BaseModel):
    text: str
    mentions: Optional[List[str]] = []


# ------- Agent tasks (a generic, durable background-job queue — "agent"
# names the shape borrowed from a reference CRM's task worker, not an AI
# capability; no LLM is involved anywhere here) -------
class AgentTaskBase(BaseModel):
    model_config = ConfigDict(extra="ignore")
    kind: str                          # free-form, e.g. "followup_reminder" — not an enum
    subject_type: Optional[str] = ""   # "lead" / "quote" / "sale" / ""
    subject_id: Optional[str] = ""
    reason: Optional[str] = ""
    payload: dict = Field(default_factory=dict)
    priority: int = 0
    due_at: Optional[str] = ""         # ISO string, matches now_iso()/today_iso() convention
    attempts: int = 0
    max_attempts: int = 3
    leased_until: Optional[str] = ""
    leased_by: Optional[str] = ""      # observability only, never load-bearing for correctness
    started_at: Optional[str] = ""
    finished_at: Optional[str] = ""
    outcome: Optional[str] = ""        # "" while open; "done" / "failed" / "abandoned" once finished
    # Reuses the same {at, by, text, kind} ledger shape as Lead.log/Quote.log
    # for attempt/error history — one convention, not a second one invented here.
    log: List[dict] = Field(default_factory=list)


class AgentTaskCreate(AgentTaskBase):
    pass


class AgentTask(AgentTaskBase):
    id: str
    created_at: str


# ------- Agent conversations (durable per-record conversation handle —
# the "shape" of a Durable Agent Bridge, in-process today; no separate
# process, no LLM, see backend/agent_bridge.py for why) -------
class AgentConversationBase(BaseModel):
    model_config = ConfigDict(extra="ignore")
    subject_type: str                          # "lead" / "quote" / "sale" / ...
    subject_id: str
    status: str = "open"                       # open / awaiting_input / closed
    pending_question: Optional[dict] = None    # durable HITL record: {id, text, options, asked_at}
    resume_cursor: Optional[str] = ""          # opaque pointer for a future remote executor
    # {at, by, by_id, text, kind} — kind: message / tool_call / question / answer.
    # Same ledger convention as Lead.log/Quote.log/AgentTask.log; this IS the
    # durable event archive, not a separate collection (see agent_bridge.py).
    log: List[dict] = Field(default_factory=list)


class AgentConversationCreate(AgentConversationBase):
    pass


class AgentConversation(AgentConversationBase):
    id: str
    created_at: str


# ------- Record contacts (a lightweight many-to-many "people on this
# record" join, e.g. a lead's site engineer or decision maker, beyond the
# single customer/assigned_to string fields Lead/Quote/Sale already carry) -------
class RecordContactBase(BaseModel):
    model_config = ConfigDict(extra="ignore")
    subject_type: str              # "lead" / "quote" / "sale" / "project"
    subject_id: Optional[str] = "" # "" is valid at request time — the create
                                    # endpoint fills it in via resolve_phone
                                    # when the caller only knows a phone number
    contact_name: str
    contact_phone: Optional[str] = ""
    role: Optional[str] = ""       # free text, e.g. "Decision Maker", "Site Engineer"


class RecordContactCreate(RecordContactBase):
    @field_validator("contact_name")
    @classmethod
    def _name_required(cls, v):
        if not str(v or "").strip():
            raise ValueError("Contact name is required")
        return v


class RecordContact(RecordContactBase):
    id: str
    created_at: str


# ------- Attendance -------
class AttendanceCheckIn(BaseModel):
    lat: float
    lng: float
    note: Optional[str] = ""
    photo_url: Optional[str] = ""
    device_id: Optional[str] = ""  # safe to surface in list views, unlike lat/lng/photo


REGULARIZE_REASONS = ["forgot_to_punch", "device_issue", "approved_field_visit", "other"]


class AttendanceRegularize(BaseModel):
    reason: str
    note: Optional[str] = ""
    photo_url: Optional[str] = ""

    @field_validator("reason")
    @classmethod
    def _valid_reason(cls, v):
        if v not in REGULARIZE_REASONS:
            raise ValueError(f"reason must be one of {REGULARIZE_REASONS}")
        return v


class AttendanceRecord(BaseModel):
    model_config = ConfigDict(extra="ignore")
    id: str
    user_id: str
    username: str
    name: str
    date: str  # YYYY-MM-DD
    check_in_at: Optional[str] = None
    check_in_lat: Optional[float] = None
    check_in_lng: Optional[float] = None
    check_in_within: Optional[bool] = None
    check_in_distance: Optional[float] = None
    check_in_photo: Optional[str] = None
    check_out_at: Optional[str] = None
    check_out_lat: Optional[float] = None
    check_out_lng: Optional[float] = None
    check_out_within: Optional[bool] = None
    check_out_distance: Optional[float] = None
    check_out_photo: Optional[str] = None
    duration_min: Optional[int] = None
    note: Optional[str] = ""
    created_at: str


# ------- Sites (named geofences for field staff) -------
# OfficeSettings already carried ONE lat/lng/radius — the head office — and
# attendance geofenced against it. A site is the same shape, but there can be
# many and a user is assigned the ones they work at. A user with no assigned
# site still geofences against OfficeSettings, unchanged.
class SiteBase(BaseModel):
    model_config = ConfigDict(extra="ignore")
    site_name: str
    latitude: float = 0.0
    longitude: float = 0.0
    radius_meters: int = 150
    division: Optional[str] = ""
    active: bool = True


class SiteCreate(SiteBase):
    @field_validator("site_name")
    @classmethod
    def _name_required(cls, v):
        if not str(v or "").strip():
            raise ValueError("Site name is required")
        return v


class Site(SiteBase):
    id: str
    created_at: str


class PayrollRequest(BaseModel):
    model_config = ConfigDict(extra="ignore")
    month: int
    year: int
    division: Optional[str] = ""
    # Statutory paid days in the month for monthly staff. 26 is the common
    # Indian convention (30 days less 4 weekly offs); configurable because it
    # is a policy choice, not arithmetic.
    working_days_in_month: int = 26

    @field_validator("month")
    @classmethod
    def _valid_month(cls, v):
        if not 1 <= int(v) <= 12:
            raise ValueError("month must be 1-12")
        return int(v)

    @field_validator("year")
    @classmethod
    def _valid_year(cls, v):
        if not 2000 <= int(v) <= 2100:
            raise ValueError("year out of range")
        return int(v)

    @field_validator("working_days_in_month")
    @classmethod
    def _valid_working_days(cls, v):
        if not 1 <= int(v) <= 31:
            raise ValueError("working_days_in_month must be 1-31")
        return int(v)


# ------- Settings -------
class OfficeSettings(BaseModel):
    model_config = ConfigDict(extra="ignore")
    name: str = "MADIO Head Office"
    lat: float = 17.4065
    lng: float = 78.4772
    radius_m: int = 200
    address: Optional[str] = "Hyderabad, Telangana"
    gstin: Optional[str] = ""
    invoice_prefix: Optional[str] = "MAD"
    # GST registration state: a place of supply outside it is interstate (IGST).
    home_state: Optional[str] = "Telangana"
    # Company & GST (Master Data, docs/EWAY_BILL.md): printed on tax invoices and filled into e-way bill Part A.
    legal_name: Optional[str] = ""          # name as on the GST registration
    pincode: Optional[str] = ""
    phone: Optional[str] = ""
    email: Optional[str] = ""
    bank_name: Optional[str] = ""
    bank_account_name: Optional[str] = ""
    bank_account_no: Optional[str] = ""
    bank_ifsc: Optional[str] = ""
    bank_branch: Optional[str] = ""
    upi_id: Optional[str] = ""
    signatory: Optional[str] = ""           # "Authorised signatory" line on the invoice
    # Places goods leave from (Main Store, Bollaram Godown): [{id, name, address1, address2, place, pincode, state,
    # gstin}] (eway_bill.clean_dispatch_places). Empty until the company fills them in.
    dispatch_places: List[dict] = Field(default_factory=list)
    # An invoice moving goods worth more than this needs an e-way bill (₹50,000 by law).
    eway_threshold: float = 50000


# ------- Tenant business profile: per-tenant division roster, so a sister
# entity onboarded onto this same codebase configures its own divisions
# instead of the app hardcoding Madio's three business lines. -------
# The canonical Project.stage values, unchanged across every division —
# notifications, division-pulse, and P&L all key off these exact strings.
# A division only customizes how each one is LABELED for its own trade,
# never the underlying state machine.
PROJECT_STAGE_KEYS = ["Survey", "Quoted", "Execution", "Review", "Closure", "Completed"]


class Division(BaseModel):
    model_config = ConfigDict(extra="ignore")
    id: str
    name: str
    slug: str
    brand_color: Optional[str] = "#0062D2"  # matches --brand in index.css (Aura Blue)
    logo_url: Optional[str] = ""
    custom_sku_prefix: Optional[str] = ""
    terms_and_conditions: Optional[str] = ""
    stage_labels: Optional[dict] = None  # PROJECT_STAGE_KEYS entry -> this division's display label


DEFAULT_DIVISIONS = [
    Division(id="furniture", name="Madio Furniture", slug="Furniture", custom_sku_prefix="MF", stage_labels={
        "Survey": "Site Survey", "Quoted": "3D Render & Quote", "Execution": "Execution",
        "Review": "Quality Check", "Closure": "Delivery", "Completed": "Completed",
    }),
    Division(id="map", name="MAP Madio Architectural Plasters", slug="MAP", custom_sku_prefix="MAP", stage_labels={
        "Survey": "Substrate Moisture Test", "Quoted": "Surface Prep Quote", "Execution": "Topcoat",
        "Review": "Quality Inspection", "Closure": "Warranty", "Completed": "Completed",
    }),
    Division(id="dw", name="Madio Doors & Windows", slug="D&W", custom_sku_prefix="DW", stage_labels={
        "Survey": "Site Measurement", "Quoted": "Fabrication Quote", "Execution": "Installation",
        "Review": "Quality Check", "Closure": "Handover", "Completed": "Completed",
    }),
]


class TenantBusinessProfile(BaseModel):
    model_config = ConfigDict(extra="ignore")
    divisions: List[Division] = Field(default_factory=lambda: [d.model_copy() for d in DEFAULT_DIVISIONS])
    # What this tenant calls a Division in its own UI — "Division" by default.
    # A sister entity whose trade doesn't think in "divisions" (e.g. "Product
    # line", "Brand") renames it here once, in Business Settings, and every
    # screen that shows the word picks up the new one. The underlying field
    # name (`division`) and its values (Furniture/MAP/D&W slugs) never change
    # — this only relabels the word shown next to the picker.
    division_label: str = "Division"


class TenantBusinessProfileUpdate(BaseModel):
    model_config = ConfigDict(extra="ignore")
    divisions: List[Division]
    division_label: str = "Division"


# ------- Projects Execution -------
class ProjectBase(BaseModel):
    model_config = ConfigDict(extra="ignore")
    project_no: str
    customer: str
    phone: Optional[str] = ""
    division: str = "Furniture"  # Furniture / MAP / D&W
    value: float = 0
    tax_total: Optional[float] = 0      # GST inside value (from its sale); P&L counts value − tax_total
    paid: float = 0
    stage: str = "Survey"  # Survey / Quoted / Execution / Review / Closure
    site_address: Optional[str] = ""
    assigned_engineer: Optional[str] = ""
    start_date: Optional[str] = ""
    target_date: Optional[str] = ""
    remarks: Optional[str] = ""
    quote_ref: Optional[str] = ""
    quote_id: Optional[str] = ""          # the deal this project was won from (lineage)
    sale_id: Optional[str] = ""           # links back to the sales order it was generated from
    lead_id: Optional[str] = ""           # lineage back to the originating lead
    milestones: List[dict] = Field(default_factory=list)  # [{name, status, completed_at}]
    log: List[dict] = Field(default_factory=list)  # [{at, by, by_id, text, confidence_level, kind}]
    # Incentive-pipeline lineage, set once at deal-won provisioning time —
    # sales_rep_id is a display name, matching the by_user/assigned_to
    # convention used everywhere else in this codebase, not a true user id.
    budgeted_petty_cash: Optional[float] = 0
    sales_rep_id: Optional[str] = ""
    architect_id: Optional[str] = ""
    incentive_total: Optional[float] = 0
    stakeholders: Optional["ProjectStakeholders"] = None
    current_milestone: Optional[str] = ""
    completion_percentage: Optional[int] = 0
    custom_fields: dict = Field(default_factory=dict)  # key (CustomFieldDef.key) -> value
    # Go-live project fields (all optional — existing rows stay valid).
    project_name: Optional[str] = ""
    project_type: Optional[str] = ""          # e.g. Villa / Apartment / Office / Showroom
    customer_id: Optional[str] = ""           # Customer.id — one customer, many projects
    contact_id: Optional[str] = ""        # Contact lookup: the person's card (server-owned, server._fill_contact_lookup)
    project_manager: Optional[str] = ""
    architect_name: Optional[str] = ""
    estimated_value: Optional[float] = 0
    completion_date: Optional[str] = ""
    next_payment_due: Optional[str] = ""
    # {estimated: {Material: n, ...}, actual: {...}} — written only through
    # PUT /projects/{id}/costing so categories/negatives are validated.
    costing: Optional[dict] = None
    # Who does the work: the Applicator on a MAP project, the Supplier
    # otherwise — a vendors row (vendor_type Applicator / Supplier).
    partner_id: Optional[str] = ""
    partner_code: Optional[str] = ""
    partner_name: Optional[str] = ""
    partner_role: Optional[str] = ""      # "Applicator" (MAP) / "Supplier"


class ProjectCreate(ProjectBase):
    pass


class ProjectUpdate(BaseModel):
    customer: Optional[str] = None
    phone: Optional[str] = None
    division: Optional[str] = None
    value: Optional[float] = None
    paid: Optional[float] = None
    stage: Optional[str] = None
    site_address: Optional[str] = None
    assigned_engineer: Optional[str] = None
    start_date: Optional[str] = None
    target_date: Optional[str] = None
    remarks: Optional[str] = None
    quote_ref: Optional[str] = None
    stakeholders: Optional["ProjectStakeholders"] = None
    current_milestone: Optional[str] = None
    completion_percentage: Optional[int] = None
    custom_fields: Optional[dict] = None
    project_name: Optional[str] = None
    project_type: Optional[str] = None
    customer_id: Optional[str] = None
    project_manager: Optional[str] = None
    architect_id: Optional[str] = None
    architect_name: Optional[str] = None
    sales_rep_id: Optional[str] = None
    estimated_value: Optional[float] = None
    completion_date: Optional[str] = None
    next_payment_due: Optional[str] = None
    partner_id: Optional[str] = None


class ProjectStageUpdate(BaseModel):
    stage: str


class Project(ProjectBase):
    id: str
    created_at: str


# ------- Project stakeholder linkage — four fixed slots on a project,
# each optionally pointing at an id in an existing collection (architects /
# record_contacts / customers / users) via `id`, so unlinking is just
# clearing the slot rather than deleting a record. -------
class StakeholderPerson(BaseModel):
    model_config = ConfigDict(extra="ignore")
    id: Optional[str] = ""
    name: str
    phone: str
    email: Optional[str] = ""


class ArchitectStakeholder(BaseModel):
    model_config = ConfigDict(extra="ignore")
    id: Optional[str] = ""
    name: str
    phone: Optional[str] = ""
    firm: Optional[str] = ""
    commission_rate: Optional[float] = None


class ContractorStakeholder(BaseModel):
    model_config = ConfigDict(extra="ignore")
    id: Optional[str] = ""
    name: str
    phone: str
    role: Literal["APPLICATOR", "FABRICATOR", "CARPENTER", "LEAD_INSTALLER"]


class SupervisorStakeholder(BaseModel):
    model_config = ConfigDict(extra="ignore")
    id: str
    name: str
    phone: Optional[str] = ""


class ProjectStakeholders(BaseModel):
    model_config = ConfigDict(extra="ignore")
    client_poc: Optional[StakeholderPerson] = None
    architect: Optional[ArchitectStakeholder] = None
    applicator_or_contractor: Optional[ContractorStakeholder] = None
    internal_site_supervisor: Optional[SupervisorStakeholder] = None


ProjectBase.model_rebuild()
ProjectCreate.model_rebuild()
Project.model_rebuild()
ProjectUpdate.model_rebuild()


# ------- Daily site execution log — one entry per project per day,
# capturing what a site supervisor reports. Separate collection from the
# generic `Project.log` (freeform notes/audit trail) since a daily log has
# a fixed, structured shape (labor, materials, photos) that a freeform log
# entry doesn't. -------
class MaterialReceived(BaseModel):
    model_config = ConfigDict(extra="ignore")
    item_name: str
    quantity: float = 0
    unit: str = ""


class LaborCount(BaseModel):
    model_config = ConfigDict(extra="ignore")
    skilled: int = 0
    unskilled: int = 0


class ProjectDailyLogBase(BaseModel):
    model_config = ConfigDict(extra="ignore")
    project_id: str
    division: Optional[str] = ""
    log_date: str
    supervisor_id: Optional[str] = ""
    supervisor_name: str
    work_completed_today: str
    materials_received: List[MaterialReceived] = Field(default_factory=list)
    labor_count: LaborCount = Field(default_factory=LaborCount)
    site_hindrances: Optional[str] = ""
    site_photos: List[str] = Field(default_factory=list)
    # When set, POSTing this log also advances the parent project's rollup
    # fields (current_milestone always overwrites; completion_percentage
    # only ever moves up — see create_project_daily_log in server.py).
    current_milestone: Optional[str] = None
    completion_percentage: Optional[int] = None


class ProjectDailyLogCreate(ProjectDailyLogBase):
    pass


class ProjectDailyLog(ProjectDailyLogBase):
    id: str
    tenant_id: Optional[str] = ""
    created_at: str


class QuoteLineBase(BaseModel):
    model_config = ConfigDict(extra="ignore")
    quote_id: str
    finish_selection_id: Optional[str] = ""   # Madio Architectural Plasters: the approved finish (finish_selections)
    version: int = 1
    description: str = ""
    w: float = 0
    h: float = 0
    qty: float = 1
    rate: float = 0
    sft: Optional[float] = 0
    amount: Optional[float] = 0
    # Set when the line was picked from inventory; carried to the sale and
    # invoice so stock can be reserved and issued against it.
    sku: Optional[str] = ""
    unit: Optional[str] = ""
    hsn: Optional[str] = ""
    # Doors & Windows lines: W/H in millimetres ("mm"; sft = W×H/90,000),
    # the opening's specification (pattern, series, glass, location, …) and
    # an optional typology picture printed on the quotation.
    dim_unit: Optional[str] = ""
    specs: Optional[dict] = None
    image_url: Optional[str] = ""
    # List price beside the quoted (offer) rate; the picture price-list
    # quotation prints both. Filled from the stock item when picked.
    mrp: Optional[float] = 0
    # Optional heading the line sits under on the quotation (a floor, a room,
    # "Doors" / "Windows"); lines print grouped with a subtotal per group.
    group: Optional[str] = ""
    # Picked from stock and not re-priced by hand: the rate follows the item's
    # quantity price breaks (inventory.price_tiers) whenever qty changes.
    price_auto: Optional[bool] = False
    # Manufacturer's rate (Doors & Windows: MFG ₹/sft) — a landing price, so
    # only admin, accounts and "Can see landing price" staff see or set it.
    # With rate_auto the customer rate is cost_rate × the division's markup
    # (1.6 at MADIO) until someone types a rate.
    cost_rate: Optional[float] = 0
    rate_auto: Optional[bool] = False
    # This line's own markup over its MFG rate (D&W: 1.4 – 1.8); None = the quotation's, else the division's.
    # Cost-derived (rate ÷ markup = cost), so redacted with cost_rate. docs/DW_VENDOR_ESTIMATES.md
    markup: Optional[float] = None
    # The vendor estimate the line was made from (quote_costings.estimates[].id); never leaves cost viewers.
    estimate_id: Optional[str] = ""
    # Doors & Windows typology (code in Master Data → Quotations): its
    # pattern fills the specification and its diagram prints on the quotation.
    typology: Optional[str] = ""
    # Model number printed on the Furniture quotation (stock lines take the item's).
    model_no: Optional[str] = ""
    # MAP: billed area = measured area plus this much ("area includes wastage").
    wastage_pct: Optional[float] = 0
    # The line's own discount off its list price (Furniture's "After Discount"): `mrp` is then the unit price and
    # `rate` the discounted one, worked out on the server. Past the company's limit it needs an admin's sign-off.
    discount_pct: Optional[float] = 0
    # Hybrid quotations (docs/HYBRID_FULFILMENT.md): stocked_furniture / catalog_specification / custom_requisition.
    # "" = not chosen: the default follows the line (a stock code → stocked, D&W / MAP → specification, else custom).
    behavior: Optional[str] = ""
    # The vendor this line is bought from (a `vendors` id). Supplier names are admin / accounts only, so it is
    # redacted with the cost fields (QUOTE_LINE_COST_FIELDS); `cost_rate` above is the agreed cost.
    vendor_id: Optional[str] = ""
    # A service line (application, installation) carries a SAC code instead of an HSN.
    sac: Optional[str] = ""

class DWOpeningBase(BaseModel):
    model_config = ConfigDict(extra="ignore")
    survey_id: str
    room: Optional[str] = ""
    type: str = "Window"                # see lifecycle.DWS_TYPES
    w: float = 0                        # inches
    h: float = 0                        # inches
    qty: float = 1
    area: Optional[float] = 0           # sqft, computed
    frame: str = "uPVC"
    glass: str = "Single"
    mesh: bool = False
    # Structural clear height above the aperture, in inches like w/h. A
    # fabricator needs it to know whether the frame can be top-fixed; it was
    # previously only ever captured in free-text `notes`, if at all.
    lintel: Optional[float] = 0
    hardware_finish: Optional[str] = ""  # e.g. "SS Brushed", "Black Matte"
    handle_position: Optional[str] = ""  # "" (N/A) | "RHS" | "LHS"
    notes: Optional[str] = ""
    image_url: Optional[str] = ""

    @field_validator("handle_position")
    @classmethod
    def _valid_handle_position(cls, v):
        v = str(v or "")
        if v not in ("", "RHS", "LHS"):
            raise ValueError("handle_position must be RHS, LHS, or blank (N/A)")
        return v


# ── Recovered parity models (D&W surveys, payments, stock ledger, quote lines) ──
class DWSurveyBase(BaseModel):
    model_config = ConfigDict(extra="ignore")
    survey_id: Optional[str] = ""       # DW-YYMM-NNN, assigned server-side
    date: str = ""
    customer: str = ""
    phone: Optional[str] = ""
    # Record linkage. `customer` above stays the plain display string every
    # existing survey was written with (and what the quote conversion reads);
    # these ids are additive, so a legacy survey with none of them still
    # loads and converts exactly as before.
    customer_id: Optional[str] = ""
    project_id: Optional[str] = ""
    architect_id: Optional[str] = ""
    site_address: Optional[str] = ""
    by_user: Optional[str] = ""
    status: str = "Draft"
    remarks: Optional[str] = ""
    # Site photos from the visit, stored as shrunken data URLs so a survey
    # travels as ONE document — engineers are frequently offline on site.
    photos: List[str] = Field(default_factory=list)
    # Gate for release-to-production (see server.py's create_project_daily_log):
    # a linked project can't advance current_milestone to "Production" while
    # any of its D&W surveys have client_sign_off unset.
    client_sign_off: bool = False
    client_sign_off_at: Optional[str] = ""
    client_sign_off_by: Optional[str] = ""

class DWSurveyCreate(DWSurveyBase):
    pass

class DWSurvey(DWSurveyBase):
    id: str
    created_at: str

class DWOpening(DWOpeningBase):
    id: str
    created_at: str


# ------- Stock ledger (inventory movements) -------

class PaymentBase(BaseModel):
    model_config = ConfigDict(extra="ignore")
    # Who / which project this record is for (relations.py keeps these right).
    customer_id: Optional[str] = ""
    project_id: Optional[str] = ""
    date: str
    division: str = "Furniture"
    direction: str = "In"               # In / Out / Refund
    amount: float = 0
    mode: str = "Other"                 # Other (Direct Settlement) / Bank / UPI / Cheque
    utr: Optional[str] = ""             # UTR / UPI reference / cheque no. for a bank receipt (docs/PAYMENT_SPLIT.md)
    kind: Optional[str] = "Advance"     # Advance / Part / Final / Refund
    received_by: Optional[str] = ""
    against_sale_id: Optional[str] = ""
    against_invoice_id: Optional[str] = ""
    against_quote_no: Optional[str] = ""
    phone: Optional[str] = ""
    remarks: Optional[str] = ""
    # Client-generated id for one "Record payment" attempt, kept across retries: the same id twice saves once.
    request_id: Optional[str] = ""
    # 1-1 with the Cashbook entry that banked it. Server-owned: set when a
    # wallet is chosen on the receipt (or an entry links it), never by a client.
    cashbook_entry_id: Optional[str] = ""

class PaymentCreate(PaymentBase):
    wallet_id: Optional[str] = ""       # bank this receipt into a Cashbook wallet (request-only)
    allocations: Optional[list] = None  # split over invoices [{invoice_id, amount}] (request-only, payment_allocations)

class Payment(PaymentBase):
    id: str
    created_at: str


# ------- Activity feed -------

class StockMovementBase(BaseModel):
    model_config = ConfigDict(extra="ignore")
    movement_no: Optional[str] = ""      # MV-YYMM-NNN, assigned server-side
    date: str = ""
    type: str = "Receipt"                # see lifecycle.STOCK_MOVE_TYPES
    product_id: str = ""                 # inventory sku
    qty: float = 0
    unit: str = "pc"
    warehouse: Optional[str] = "Main"
    to_warehouse: Optional[str] = ""     # for transfers
    source_doc: Optional[str] = ""       # PO / sale / project reference (display text)
    reason: Optional[str] = ""
    by_user: Optional[str] = ""
    # Typed lineage behind source_doc; _post_stock_move fills inventory_id from
    # the sku and the customer/project from the sale or invoice.
    inventory_id: Optional[str] = ""
    sale_id: Optional[str] = ""
    invoice_id: Optional[str] = ""
    purchase_order_id: Optional[str] = ""
    project_id: Optional[str] = ""
    customer_id: Optional[str] = ""
    # One id per user action (lib/requestId.js): the same id sent again returns the movement already recorded.
    request_id: Optional[str] = ""

class StockMovementCreate(StockMovementBase):
    pass

class StockMovement(StockMovementBase):
    id: str
    created_at: str


# ------- Inventory -------

class QuoteLine(QuoteLineBase):
    id: str
    created_at: str


# ------- Payments (against sales / quotes) -------


class DWOpeningCreate(DWOpeningBase):
    pass

class QuoteLineCreate(QuoteLineBase):
    pass


# ------- Commission rules (architect / sales-rep payout rates) -------
class CommissionRuleBase(BaseModel):
    model_config = ConfigDict(extra="ignore")
    name: str
    payee_type: str = "architect"       # architect / user
    payee: Optional[str] = ""           # "" = applies to every payee of that type
    rate_pct: float = 0
    flat_amount: float = 0
    division: Optional[str] = ""        # "" = all divisions
    active: bool = True
    remarks: Optional[str] = ""


class CommissionRuleCreate(CommissionRuleBase):
    pass


class CommissionRule(CommissionRuleBase):
    id: str
    created_at: str


# ------- Commission payouts (approved, persisted snapshot of a computed
# commission — the live /analytics/commissions computation is re-run every
# request, but once a manager approves a row it's frozen here so a later
# rule change or extra payment doesn't silently move an already-approved
# number) -------
class CommissionPayoutBase(BaseModel):
    model_config = ConfigDict(extra="ignore")
    period: str                         # "YYYY-MM"
    payee: str
    payee_type: str = "user"            # user / architect — mirrors CommissionRule
    division: Optional[str] = ""
    base_amount: float = 0              # sum of cleared (received) payments the payout is computed from
    rate_pct: float = 0
    flat_amount: float = 0
    commission_amount: float = 0
    # Earned = auto-provisioned at deal-won time, not yet reviewed;
    # Approved / Paid — a manually-approved row could also be created
    # directly (the pre-existing /analytics/commissions/approve flow).
    status: str = "Approved"            # Earned / Approved / Paid
    approved_by: Optional[str] = ""
    paid_at: Optional[str] = ""
    remarks: Optional[str] = ""
    project_id: Optional[str] = ""      # set when auto-provisioned from a won deal
    quote_id: Optional[str] = ""


class CommissionPayoutCreate(CommissionPayoutBase):
    pass


class CommissionPayout(CommissionPayoutBase):
    id: str
    created_at: str


# ------- Call log (cold calls and other sales calls) -------
# One row per call a rep makes or takes. Deliberately its own collection, not
# a Lead: most cold calls never become a lead, and the call record is what
# call analytics (volume, connect rate, call -> lead conversion) count.
CALL_OUTCOMES = ["Interested", "Callback", "Not interested", "No answer", "Busy", "Wrong number"]
# The outcomes that mean someone actually picked up.
CALL_CONNECTED = {"Interested", "Callback", "Not interested"}
CALL_TYPES = ["Cold call", "Follow-up", "Inbound"]


class CallBase(BaseModel):
    model_config = ConfigDict(extra="ignore")
    # Who / which project this record is for (relations.py keeps these right).
    customer_id: Optional[str] = ""
    project_id: Optional[str] = ""
    date: str = ""                        # YYYY-MM-DD; defaults to today server-side
    phone: str = ""
    name: Optional[str] = ""
    company: Optional[str] = ""           # firm / builder / society, if any
    location: Optional[str] = ""
    division: Optional[str] = ""          # "Furniture" / "MAP" / "D&W"
    call_type: str = "Cold call"
    outcome: str = "No answer"
    duration_min: Optional[float] = 0
    notes: Optional[str] = ""
    callback_date: Optional[str] = ""     # when outcome is Callback
    by_user: Optional[str] = ""           # the caller; defaults to the signed-in user
    # The deal this call is about (docs/ANALYTICS_AND_CALLS.md "Calls on the deal"): the screen may name the lead /
    # quotation / walk-in it was logged from; otherwise the server links the number's open lead, its newest walk-in and
    # the lead's only quotation. POST /calls/{id}/convert links (or makes) the lead for a call with none.
    lead_id: Optional[str] = ""
    quote_id: Optional[str] = ""
    visitor_id: Optional[str] = ""
    # Follow-up booked while logging the call (docs/ANALYTICS_AND_CALLS.md "Follow-up from the call"): a call on an open
    # lead moves the lead's follow-up date (its one Follow-up task); otherwise a call-back task for the caller is made.
    # `task_id` is that task, server-owned.
    follow_up_date: Optional[str] = ""
    task_id: Optional[str] = ""

    @field_validator("outcome")
    @classmethod
    def _valid_outcome(cls, v):
        v = str(v or "No answer")
        if v not in CALL_OUTCOMES:
            raise ValueError(f"outcome must be one of {CALL_OUTCOMES}")
        return v

    @field_validator("call_type")
    @classmethod
    def _valid_type(cls, v):
        v = str(v or "Cold call")
        if v not in CALL_TYPES:
            raise ValueError(f"call_type must be one of {CALL_TYPES}")
        return v


class CallCreate(CallBase):
    @field_validator("phone")
    @classmethod
    def _phone_required(cls, v):
        if not str(v or "").strip():
            raise ValueError("Phone number is required")
        return v


class Call(CallBase):
    id: str
    created_at: str


# ------- Money requests (expense claims / advances) -------
# See expenses.py for the flow. The client sends only these fields; status,
# approvals, request_no, raiser, links derived from the linked record, and
# the payout are all server-side.
class MoneyRequestCreate(BaseModel):
    model_config = ConfigDict(extra="ignore")
    title: str
    amount: float
    category: str = "Other"
    date: str = ""                       # spend date; defaults to today
    description: Optional[str] = ""
    receipt_url: Optional[str] = ""      # shrunk JPEG/PNG data URL
    payee_name: Optional[str] = ""       # who gets paid (defaults to the raiser)
    payee_upi: Optional[str] = ""
    project_id: Optional[str] = ""
    sale_id: Optional[str] = ""
    quote_id: Optional[str] = ""
    lead_id: Optional[str] = ""
    purchase_order_id: Optional[str] = ""      # a vendor payment: the PO / vendor order it settles
    manufacturer_order_id: Optional[str] = ""
    vendor_id: Optional[str] = ""
    division: Optional[str] = ""

    @field_validator("title")
    @classmethod
    def _title_required(cls, v):
        v = str(v or "").strip()
        if not v:
            raise ValueError("Give the request a title")
        return v[:120]

    @field_validator("amount")
    @classmethod
    def _positive(cls, v):
        if v is None or v <= 0:
            raise ValueError("Amount must be more than zero")
        if v > 1e8:
            raise ValueError("Amount is too large")
        return round(float(v), 2)


class MoneyRequestTransfer(BaseModel):
    model_config = ConfigDict(extra="ignore")
    cashbook_id: str                     # the wallet the money leaves
    payment_mode: Literal["UPI", "BANK_TRANSFER", "OTHER"] = "UPI"
    utr: Optional[str] = ""              # UTR / UPI reference; required unless OTHER
    date: Optional[str] = ""


# ------- Customers (post-sale lifecycle record) -------
class CustomerBase(BaseModel):
    model_config = ConfigDict(extra="ignore")
    code: Optional[str] = ""        # customer number, "C-0042" (server-assigned, sequential, OK to be guessable)
    public_id: Optional[str] = ""   # opaque url-safe id (server-assigned, random) — shown instead of the real
                                     # `id` in links, so the database id itself is never exposed. See
                                     # relations.assign_public_id / new_public_id.
    company: Optional[str] = ""
    source: Optional[str] = ""
    name: str
    phone: str
    phone_country_code: Optional[str] = "+91"   # beside `phone` (lifecycle.normalize_phone_for_country)
    email: Optional[str] = ""
    address: Optional[str] = ""
    gstin: Optional[str] = ""
    division: str = "Furniture"
    stage: str = "Prospect"        # Prospect / Active / Dormant — see tenancy.DEFAULT_WORKFLOWS["customer"]
    lead_id: Optional[str] = ""
    first_sale_id: Optional[str] = ""
    customer_since: Optional[str] = ""
    lifetime_value: float = 0
    balance: float = 0
    remarks: Optional[str] = ""
    confidence_level: Optional[float] = None  # 0-100
    team_id: Optional[str] = ""           # direct team link for reporting
    gender: Optional[str] = ""
    maps_url: Optional[str] = ""     # Google Maps location link
    lat: Optional[float] = None
    lng: Optional[float] = None
    alt_contact_name: Optional[str] = ""
    alt_phone: Optional[str] = ""
    custom_fields: dict = Field(default_factory=dict)  # key (CustomFieldDef.key) -> value


class CustomerCreate(CustomerBase):
    @field_validator("name")
    @classmethod
    def _valid_name(cls, v):
        return lc.validate_person_name(v)

    @field_validator("phone")
    @classmethod
    def _phone_required(cls, v):
        if not str(v or "").strip():
            raise ValueError("Phone number is required")
        return v

    @field_validator("confidence_level", mode="before")
    @classmethod
    def _snap_confidence(cls, v):
        return lc.snap_confidence(v)


class Customer(CustomerBase):
    id: str
    created_at: str


# ------- Teams -------
class TeamBase(BaseModel):
    model_config = ConfigDict(extra="ignore")
    name: str
    description: Optional[str] = ""
    active: bool = True


class TeamCreate(TeamBase):
    pass


class Team(TeamBase):
    id: str
    created_at: str


# ------- Roles & permissions (P2) -------
# Deliberately flat: module x {view,create,edit,delete,approve,export} x a
# single scope (own/team/all) — no field-level rules, no permission
# hierarchies. `role == "admin"` on the user itself remains the absolute,
# unconfigurable bypass (see permissions.py) so a role can never be
# misconfigured into locking the tenant out of itself.
class ModulePermission(BaseModel):
    model_config = ConfigDict(extra="ignore")
    module: str
    view: bool = False
    create: bool = False
    edit: bool = False
    delete: bool = False
    approve: bool = False
    export: bool = False
    scope: str = "own"  # "own" | "team" | "all"

    @field_validator("scope")
    @classmethod
    def _valid_scope(cls, v):
        if v not in ("own", "team", "all"):
            raise ValueError("scope must be own, team, or all")
        return v


class RoleBase(BaseModel):
    model_config = ConfigDict(extra="ignore")
    name: str
    permissions: List[ModulePermission] = Field(default_factory=list)
    active: bool = True
    # The divisions this Role works in (one or several). Empty = every division. Limits the sales records
    # (visitors, leads, quotations, sales orders) its people see, make and change: permissions.divisions_for.
    divisions: List[str] = Field(default_factory=list)
    # "role" = a person's base access (one each); "permission_set" = extra grants given to people on top of their
    # Role (docs/ROLE_ACCESS.md). Fixed once made.
    kind: str = "role"
    description: str = ""
    # Special access (permissions.SPECIAL_ACCESS): landing price, supplier names, project money, payroll, attendance.
    special: List[str] = Field(default_factory=list)
    # Screen ticks (backend/screens.py): menu screen id -> True (open) / False (closed). Not ticked = as before.
    # A permission set keeps only True. docs/ROLE_ACCESS.md "Screens on a Role".
    screens: Dict[str, bool] = Field(default_factory=dict)
    # Phone tabs (Salesforce-style): up to four menu page ids shown as the bottom bar on phones for people with this
    # Role, in order. Empty = picked from what the Role opens (frontend lib/navModel.js quickItems). Role only.
    mobile_tabs: List[str] = Field(default_factory=list)

    @field_validator("kind", mode="before")
    @classmethod
    def _known_kind(cls, v):
        return v if v in ("role", "permission_set") else "role"

    @field_validator("mobile_tabs", mode="before")
    @classmethod
    def _clean_mobile_tabs(cls, v):
        out = []
        for x in (v if isinstance(v, list) else []):
            x = str(x or "").strip().lower()
            if x and len(x) <= 40 and all(c.isalnum() or c == "-" for c in x) and x not in out:
                out.append(x)
        return out[:4]


class RoleCreate(RoleBase):
    pass


class Role(RoleBase):
    id: str
    created_at: str
    # The company's Promoter Role (permissions.PROMOTER_FLAG): set by the server alone, never from a form (RoleCreate
    # has no such field), shown so the screens can mark it and offer its two switches.
    promoter: bool = False


# ------- Saved views (per-user or shared filter presets on a list page) -------
class SavedViewBase(BaseModel):
    model_config = ConfigDict(extra="ignore")
    entity: str                    # "leads" / "customers" / ... — matches the frontend page's own key
    name: str
    filters: dict = Field(default_factory=dict)   # opaque — replayed as-is into the page's filter state
    shared: bool = False           # visible to the whole tenant, not just the creator (only an admin may share)
    layout: str = "table"          # "table" / "board" — how the list view opens (docs/LIST_VIEWS.md)

    @field_validator("layout", mode="before")
    @classmethod
    def _known_layout(cls, v):
        return v if v in ("table", "board") else "table"


class SavedViewCreate(SavedViewBase):
    @field_validator("name")
    @classmethod
    def _name_required(cls, v):
        if not str(v or "").strip():
            raise ValueError("Name is required")
        return v


class SavedViewUpdate(BaseModel):
    """Rename, re-share, change the layout or overwrite the filters of a saved list view; unset fields stay."""
    model_config = ConfigDict(extra="ignore")
    name: Optional[str] = None
    filters: Optional[dict] = None
    shared: Optional[bool] = None
    layout: Optional[str] = None

    @field_validator("name")
    @classmethod
    def _name_not_blank(cls, v):
        if v is not None and not str(v).strip():
            raise ValueError("Name is required")
        return v

    @field_validator("layout")
    @classmethod
    def _known_layout(cls, v):
        if v is not None and v not in ("table", "board"):
            raise ValueError("Layout is table or board")
        return v


class RecentViewCreate(BaseModel):
    model_config = ConfigDict(extra="ignore")
    entity: str
    record_id: str


class SavedView(SavedViewBase):
    id: str
    created_by: Optional[str] = ""
    created_by_id: Optional[str] = ""
    created_at: str


# ------- Custom field definitions (admin-configurable extra fields per
# entity; values live directly on the entity's own document as a
# custom_fields dict, not in a separate collection) -------
class CustomFieldDefBase(BaseModel):
    model_config = ConfigDict(extra="ignore")
    entity: str                    # "lead" / "customer"
    key: str                       # server-assigned slug of label, immutable
    label: str
    type: str = "text"             # text / number / date / select / boolean
    options: List[str] = Field(default_factory=list)   # for type == "select"
    show_table: bool = False
    show_filter: bool = False
    show_detail: bool = True
    order: int = 0
    active: bool = True

    @field_validator("type")
    @classmethod
    def _valid_type(cls, v):
        if v not in ("text", "number", "date", "select", "boolean"):
            raise ValueError("type must be text, number, date, select, or boolean")
        return v


class CustomFieldDefCreate(BaseModel):
    model_config = ConfigDict(extra="ignore")
    entity: str
    label: str
    type: str = "text"
    options: List[str] = Field(default_factory=list)
    show_table: bool = False
    show_filter: bool = False
    show_detail: bool = True

    @field_validator("label")
    @classmethod
    def _label_required(cls, v):
        if not str(v or "").strip():
            raise ValueError("Label is required")
        return v

    @field_validator("type")
    @classmethod
    def _valid_type(cls, v):
        if v not in ("text", "number", "date", "select", "boolean"):
            raise ValueError("type must be text, number, date, select, or boolean")
        return v


class CustomFieldDefUpdate(BaseModel):
    model_config = ConfigDict(extra="ignore")
    label: Optional[str] = None
    options: Optional[List[str]] = None
    show_table: Optional[bool] = None
    show_filter: Optional[bool] = None
    show_detail: Optional[bool] = None
    order: Optional[int] = None
    active: Optional[bool] = None


class CustomFieldDef(CustomFieldDefBase):
    id: str
    created_at: str


# ------- Audit log (P2) -------
class AuditLogBase(BaseModel):
    model_config = ConfigDict(extra="ignore")
    action: str   # role_created | role_changed | permission_changed |
                  # user_role_assigned | user_team_assigned | user_activated | user_deactivated
    by_user: str
    by_id: str
    detail: str = ""


class AuditLog(AuditLogBase):
    id: str


# ------- Finance: split Other/bank-transfer payments with GST -------
# A separate collection/model from the existing Payment (sale/invoice
# collection ledger, no GST or deal/project linkage) — this tracks
# deal/project-level settlements with a GST-bearing bank-transfer component
# and a privacy-maskable Other component, which would be an awkward,
# backward-incompatible bolt-on to the existing flat Payment shape.
class BankTransferComponent(BaseModel):
    model_config = ConfigDict(extra="ignore")
    taxable_amount: float = 0
    gst_rate: float = GST_DEFAULT
    gst_amount: float = 0
    total_bt_amount: float = 0
    utr_reference: Optional[str] = ""
    bank_account_id: Optional[str] = ""
    tax_invoice_number: Optional[str] = ""


class OtherComponent(BaseModel):
    """The non-bank leg of a split payment — "Other" / Direct Settlement.

    Reads legacy `cash_amount` too: rows written before the terminology
    rename are still on disk, and an old client may still post that key.
    """
    model_config = ConfigDict(extra="ignore", populate_by_name=True)
    other_amount: float = Field(0, validation_alias=AliasChoices("other_amount", "cash_amount"))
    wallet_id: Optional[str] = ""
    receipt_voucher_no: Optional[str] = ""


class SplitPaymentBase(BaseModel):
    model_config = ConfigDict(extra="ignore", populate_by_name=True)
    deal_id: Optional[str] = ""
    project_id: Optional[str] = ""
    customer_id: Optional[str] = ""
    payment_mode: Literal["BANK_TRANSFER", "OTHER", "SPLIT"]
    bank_transfer_component: Optional[BankTransferComponent] = None
    other_component: Optional[OtherComponent] = Field(
        None, validation_alias=AliasChoices("other_component", "cash_component"))
    receipt_date: str

    @field_validator("payment_mode", mode="before")
    @classmethod
    def _rename_legacy_mode(cls, v):
        """Legacy callers/rows still say CASH; it is now OTHER."""
        return "OTHER" if v == "CASH" else v


class SplitPaymentCreate(SplitPaymentBase):
    pass


class SplitPayment(SplitPaymentBase):
    id: str
    tenant_id: str
    total_collected: float = 0
    status: Literal["RECORDED", "VERIFIED", "RECONCILED"] = "RECORDED"
    created_at: str


def normalize_settlement(doc: dict) -> dict:
    """Map a stored finance_payments row from the pre-rename shape
    (payment_mode "CASH", `cash_component.cash_amount`) onto the current
    Other / Direct Settlement shape. Mutates and returns `doc`.

    Applied on read rather than as a one-shot data migration so that rows
    written by an older server instance mid-deploy are also handled.
    """
    if doc.get("payment_mode") == "CASH":
        doc["payment_mode"] = "OTHER"
    legacy = doc.pop("cash_component", None)
    if legacy and not doc.get("other_component"):
        legacy["other_amount"] = legacy.pop("cash_amount", legacy.get("other_amount", 0))
        doc["other_component"] = legacy
    return doc


def normalize_remarks_history(doc: dict) -> dict:
    """Surface a Lead's legacy flat `remarks` string as the first entry of
    `remarks_history`. Mutates and returns `doc`.

    Applied on read rather than as a one-shot data migration — same reason as
    normalize_settlement above: rows written by an older server instance
    mid-deploy are handled too. `remarks` is deliberately left in place; CSV
    export and the leads list filter still read it.
    """
    if doc.get("remarks_history"):
        return doc
    legacy = str(doc.get("remarks") or "").strip()
    doc["remarks_history"] = [{
        "id": f"legacy-{doc.get('id') or ''}",
        "text": legacy,
        # No timestamp was ever recorded for a flat remark, so fall back to
        # when the lead itself was created rather than inventing "now".
        "created_at": doc.get("created_at") or doc.get("date") or "",
        # Nor an author — left blank rather than misattributed to whoever
        # happens to be assigned to the lead today.
        "author_name": "",
    }] if legacy else []
    return doc


def mask_settlement(doc: dict) -> dict:
    """Redact the Other / Direct Settlement leg for a masked viewer.

    Nulling `other_component` on its own does NOT hide the figure:
    `total_collected` is bank-transfer + Other, and the bank-transfer leg
    stays visible on purpose (it is the invoiceable, official number), so
    `total_collected - total_bt_amount` hands the hidden amount straight
    back. Under the mask the total is therefore restated as the
    bank-transfer-only figure, leaving a zero residual and nothing to
    subtract.

    It is restated from `total_bt_amount` — the exact field the masked
    response also exposes — so the two can never disagree by a rounding
    step. A row with no bank-transfer leg masks down to 0.

    Mutates and returns `doc`. Apply only to masked responses; the
    unmasked/PIN-unlocked shape must keep the real grand total.
    """
    doc["other_component"] = None
    bt = doc.get("bank_transfer_component") or {}
    doc["total_collected"] = bt.get("total_bt_amount") or 0
    return doc


class PrivacyPinSet(BaseModel):
    model_config = ConfigDict(extra="ignore")
    pin: str  # 4-digit PIN, hashed with the same bcrypt helper as login PINs


class PrivacyPinVerify(BaseModel):
    model_config = ConfigDict(extra="ignore")
    pin: str


# ------- Tally connection (per-tenant settings, Phase 5) -------
# No secrets here by design (docs/FEATURE_ROADMAP.md's Phase 5 note): Tally's
# import gateway is an unauthenticated local HTTP endpoint, so there is
# nothing to store but the company name and an optional endpoint override —
# never a token/password.
class TallyConnectionUpdate(BaseModel):
    model_config = ConfigDict(extra="ignore")
    company: str = ""
    endpoint_url: Optional[str] = ""


# ------- Service & warranty tickets (operations.py holds the rules) -------
class ServiceTicketCreate(BaseModel):
    model_config = ConfigDict(extra="ignore")
    project_id: str                      # every ticket belongs to a real project
    complaint: str
    ticket_type: Optional[str] = "Warranty"
    priority: Optional[str] = "Medium"
    assigned_to: Optional[str] = ""
    visit_date: Optional[str] = ""
    status: Optional[str] = "OPEN"
    resolution: Optional[str] = ""
    parts_used: Optional[str] = ""
    customer_signed: Optional[bool] = False
    signed_by: Optional[str] = ""
    notes: Optional[str] = ""
    asset_id: Optional[str] = ""          # the installed item it is about (one of its project's assets)


class ServiceTicketUpdate(BaseModel):
    model_config = ConfigDict(extra="ignore")
    complaint: Optional[str] = None
    ticket_type: Optional[str] = None
    priority: Optional[str] = None
    assigned_to: Optional[str] = None
    visit_date: Optional[str] = None
    status: Optional[str] = None
    resolution: Optional[str] = None
    parts_used: Optional[str] = None
    customer_signed: Optional[bool] = None
    signed_by: Optional[str] = None
    notes: Optional[str] = None
    asset_id: Optional[str] = None


# ------- Furniture / MAP site survey (D&W uses DWSurvey + openings) -------
class SiteSurveyCreate(BaseModel):
    model_config = ConfigDict(extra="ignore")
    project_id: str
    survey_date: Optional[str] = ""
    surveyor: Optional[str] = ""
    site_address: Optional[str] = ""
    notes: Optional[str] = ""
    rows: List[dict] = Field(default_factory=list)
    status: Optional[str] = "Draft"
    customer_signed: Optional[bool] = False
    signed_by: Optional[str] = ""


class SiteSurveyUpdate(BaseModel):
    model_config = ConfigDict(extra="ignore")
    survey_date: Optional[str] = None
    surveyor: Optional[str] = None
    site_address: Optional[str] = None
    notes: Optional[str] = None
    rows: Optional[List[dict]] = None
    status: Optional[str] = None
    customer_signed: Optional[bool] = None
    signed_by: Optional[str] = None


class MilestoneToggle(BaseModel):
    model_config = ConfigDict(extra="ignore")
    name: str
    done: bool = True
    note: Optional[str] = ""


class ProjectCostingUpdate(BaseModel):
    model_config = ConfigDict(extra="ignore")
    estimated: Optional[dict] = None
    actual: Optional[dict] = None
    next_payment_due: Optional[str] = None


# A tenant's own WhatsApp Business phone number(s) (Meta's phone_number_id),
# so the inbound webhook — one shared public URL — knows which tenant an
# incoming message belongs to. See server.py's "WhatsApp Cloud API webhook".
class WhatsAppNumberCreate(BaseModel):
    model_config = ConfigDict(extra="ignore")
    phone_number_id: str
    display_phone: Optional[str] = ""
    label: Optional[str] = ""


# One thread per WhatsApp number per tenant (server-created only — the webhook
# opens one on the first inbound message from a number it hasn't seen; there is
# no client-facing Create model). WhatsAppConversationUpdate covers everything
# an authorised user may change by hand.
class WhatsAppConversationUpdate(BaseModel):
    model_config = ConfigDict(extra="ignore")
    status: Optional[str] = None          # open / pending / resolved
    assigned_to: Optional[str] = None     # a user's display name, same convention as Lead.assigned_to
    division: Optional[str] = None        # never guessed — set by a person, or left blank
    tags: Optional[list] = Field(None, max_length=20)   # labels staff put on a conversation (wa_business.clean_tags)


class WhatsAppConversationLink(BaseModel):
    model_config = ConfigDict(extra="ignore")
    customer_id: Optional[str] = ""
    lead_id: Optional[str] = ""
    project_id: Optional[str] = ""


class WhatsAppReplyCreate(BaseModel):
    model_config = ConfigDict(extra="ignore")
    text: str
    menu: Optional[dict] = None     # reply buttons or a list (wa_menu.clean_menu)


class StaffImportRow(BaseModel):
    """One person on the Staff import screen, as the admin leaves it after the preview. Re-checked by the server."""
    model_config = ConfigDict(extra="ignore")
    name: str
    designation: str
    employee_id: Optional[str] = ""
    birth_date: Optional[str] = ""
    joining_date: Optional[str] = ""
    blood_group: Optional[str] = ""
    documents: List[str] = Field(default_factory=list)
    user_id: Optional[str] = ""           # the account to update ("" = none chosen)
    apply: bool = False                   # save the profile details on that account
    set_role: bool = False                # give that account the Role for the designation
    create_login: bool = False            # no account: make one (with a temporary password) and the Role


class StaffImportApply(BaseModel):
    model_config = ConfigDict(extra="ignore")
    rows: List[StaffImportRow] = Field(default_factory=list, max_length=200)


class WhatsAppQuotationSend(BaseModel):
    model_config = ConfigDict(extra="ignore")
    quote_id: str
    caption: Optional[str] = ""           # a line of text sent with the PDF


class WhatsAppConvertToLead(BaseModel):
    model_config = ConfigDict(extra="ignore")
    name: Optional[str] = ""              # the person's real name, when the thread only has "WhatsApp 1234"


class WhatsAppTaskCreate(BaseModel):
    model_config = ConfigDict(extra="ignore")
    title: str
    due_date: Optional[str] = ""
    due_time: Optional[str] = ""
    remind_minutes: Optional[int] = None
    assigned_to: Optional[str] = ""       # blank = whoever the conversation is assigned to, else the creator
    priority: str = "Medium"
    notes: Optional[str] = ""
