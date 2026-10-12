"""Architect Studio catalogue management: structured attributes, pictures and datasheets.

Pure functions (no database, no FastAPI); server.py's "Architect Studio" block does the I/O and the permission
checks. See docs/ARCHITECT_STUDIO.md section 11.

Design rules, because architects and customers read this:
* Attributes are an optional `attributes` object on a virtual_items document. Nothing is derived from free text
  and nothing is invented: a product with no attributes loads exactly as before and simply does not match an
  attribute filter. Controlled values come from the company's own picklists (Master Data → Lists); an EMPTY list
  accepts anything, so there is no invented vocabulary and no second source of truth.
* Sizes: `dimensions` (the printed text, with its units) stays the one display field. The optional numeric
  `width_mm` / `depth_mm` / `height_mm` exist only so a size RANGE can be filtered; they are millimetres, entered by staff, never
  parsed from text, and they describe the PRODUCT or system size, never a project opening.
* Attributes describe a catalogue item for choosing. They are not an engineering configuration and nothing here prices,
  sizes or approves anything.
* Pictures stay in the product's existing `images` list (first = primary); alt text and captions sit beside it in
  `image_meta`, keyed by a content hash, so reordering or replacing a picture can never leave a caption on the wrong one.
* A datasheet is a `documents` row (the existing file store and download rules) that names the product; it is
  `internal` until a person marks it `architect`.
"""
from __future__ import annotations

import hashlib
import re
from typing import Optional

import quotation_templates

class CatalogueError(ValueError):
    """A request refused, with a message fit to show the person."""


# ── attributes ─────────────────────────────────────────────────────────────────────────────────────

CONFIGURATIONS = ("Sliding", "Fixed", "Openable", "Ventilator")      # the four D&W configurations MADIO names; stored only when staff set them
MULTI_MAX, VALUE_MAX, CODE_MAX = 8, 60, 40
MM_MIN, MM_MAX = 10, 20000

# division -> [(key, label, kind, picklist key or fixed choices)]; kind: one | many | text | bool | mm
SCHEMA = {
    "Furniture": [
        ("room", "Room", "one", "studio_rooms"), ("material", "Material", "many", "studio_materials"),
        ("finish", "Finish", "one", "studio_finishes"), ("colour", "Colour", "one", "studio_colours"),
        ("style", "Style", "one", "studio_styles"),
        ("width_mm", "Width (mm)", "mm", None), ("depth_mm", "Depth (mm)", "mm", None), ("height_mm", "Height (mm)", "mm", None),
    ],
    "D&W": [
        ("series", "Series / system", "one", "dw_series"), ("configuration", "Configuration", "one", CONFIGURATIONS),
        ("profile_finish", "Profile finish", "one", "dw_color_types"), ("colour", "Profile colour", "one", "dw_color_names"),
        ("glass_spec", "Glass", "one", "dw_spec_glass"),
        ("width_mm", "Width (mm)", "mm", None), ("height_mm", "Height (mm)", "mm", None),
    ],
    "MAP": [
        ("finish_type", "Finish type", "one", "map_finishes"), ("texture", "Texture", "one", "map_textures"),
        ("colour_name", "Colour name", "one", "map_colours"), ("colour_code", "Colour code (as printed on the shade card)", "text", None),
        ("application", "Application", "many", "map_applications"), ("sample_available", "Sample available", "bool", None),
    ],
}
RANGE_PARAMS = {"width": "width_mm", "depth": "depth_mm", "height": "height_mm"}   # query: width_min / width_max …
PICKLIST_KEYS = sorted({s[3] for rows in SCHEMA.values() for s in rows if isinstance(s[3], str)})
NEW_PICKLISTS = ("studio_rooms", "studio_materials", "studio_finishes", "studio_colours", "studio_styles",
                 "map_textures", "map_colours", "map_applications")


def division_of(value: str) -> str:
    return quotation_templates.division_key(value)


def fields_for(division: str) -> list:
    return SCHEMA.get(division_of(division), [])


def _spec(division: str, key: str):
    return next((s for s in fields_for(division) if s[0] == key), None)


def text(value, limit: int) -> str:
    return re.sub(r"\s+", " ", str(value or "")).strip()[:limit]


def _canon(value: str, allowed) -> str:
    """The value as the controlled list (or the values already in use) spells it."""
    hit = next((a for a in allowed if str(a).lower() == value.lower()), None)
    return hit if hit is not None else value


def _choice(value, spec, lists: dict, used: dict) -> str:
    key, label, _, source = spec
    v = text(value, VALUE_MAX)
    if not v:
        return ""
    allowed = list(source) if isinstance(source, tuple) else list((lists.get(source) or {}).get("values") or [])
    if allowed:
        if v.lower() not in {str(a).lower() for a in allowed}:
            raise CatalogueError(f"“{v}” isn't one of the allowed {label.lower()} values. Pick from the list, "
                                 "or an administrator can add it in Master Data → Lists.")
        return _canon(v, allowed)
    return _canon(v, used.get(key) or [])


def clean_attributes(division: str, raw, lists: dict, used: Optional[dict] = None) -> tuple[dict, list]:
    """(values to set, keys to clear) for a partial update. `used` = {key: [values already on products]} so free text
    keeps one spelling. Unknown keys, or keys that don't apply to the division, are refused, not dropped."""
    if not isinstance(raw, dict):
        raise CatalogueError("Send the attributes as a set of name and value.")
    used = used or {}
    div = division_of(division)
    allowed = {s[0] for s in fields_for(div)}
    setv, clear = {}, []
    for key, value in raw.items():
        spec = _spec(div, key)
        if not spec:
            raise CatalogueError(f"“{key}” isn't an attribute of {div} products. Allowed: {', '.join(sorted(allowed))}.")
        _, label, kind, _ = spec
        if value is None or value == "" or value == []:
            clear.append(key)
            continue
        if kind == "one":
            v = _choice(value, spec, lists, used)
            (setv.__setitem__(key, v) if v else clear.append(key))
        elif kind == "many":
            vals = value if isinstance(value, list) else [value]
            out = []
            for item in vals:
                c = _choice(item, spec, lists, used)
                if c and c.lower() not in {o.lower() for o in out}:
                    out.append(c)
            if len(out) > MULTI_MAX:
                raise CatalogueError(f"{label}: at most {MULTI_MAX} values.")
            (setv.__setitem__(key, out) if out else clear.append(key))
        elif kind == "text":
            v = text(value, CODE_MAX)
            if v and not re.fullmatch(r"[A-Za-z0-9 ._/#-]+", v):
                raise CatalogueError(f"{label}: use letters, numbers and . _ / # - only.")
            (setv.__setitem__(key, v) if v else clear.append(key))
        elif kind == "bool":
            if not isinstance(value, bool):
                raise CatalogueError(f"{label}: Yes or No (leave it empty if unknown).")
            setv[key] = value
        elif kind == "mm":
            try:
                n = round(float(value), 1)
            except (TypeError, ValueError):
                raise CatalogueError(f"{label}: a number of millimetres.")
            if not MM_MIN <= n <= MM_MAX:
                raise CatalogueError(f"{label}: between {MM_MIN} and {MM_MAX} mm.")
            setv[key] = n
    return setv, clear


def shown_attributes(division: str, attrs) -> dict:
    """The attributes worth showing: those valid for the division and not empty, in schema order."""
    attrs = attrs if isinstance(attrs, dict) else {}
    out = {}
    for key, *_ in fields_for(division):
        v = attrs.get(key)
        if v in (None, "", []):
            continue
        out[key] = v
    return out


# A variant a person chose on a board (finish, colour, material) is the choice; the product's own attribute of the same
# meaning is then left out so the two never print side by side and disagree.
OVERRIDDEN_BY = {"finish": {"finish", "finish_type"}, "colour": {"colour", "colour_name", "colour_code"}, "material": {"material"}}
QUOTE_LINE_KEYS = {"Furniture": ("material", "finish", "colour"),
                   "MAP": ("finish_type", "texture", "colour_name", "colour_code", "application")}


def display_pairs(division: str, attrs, variant: Optional[dict] = None, keys: Optional[tuple] = None) -> list:
    """[(label, text)] for the attributes worth printing: valid for the division, not empty, not a numeric size (the printed
    `dimensions` text is the one size shown), and not overridden by a variant the person chose. `keys` limits and orders them."""
    skip = set()
    for name, covers in OVERRIDDEN_BY.items():
        if (variant or {}).get(name):
            skip |= covers
    shown = shown_attributes(division, attrs)
    out = []
    for key, label, kind, _ in fields_for(division):
        if key not in shown or key in skip or kind == "mm" or (keys is not None and key not in keys):
            continue
        v = shown[key]
        out.append((label.split(" (")[0], ("Yes" if v else "No") if kind == "bool" else ", ".join(v) if isinstance(v, list) else str(v)))
    return out


def schema_view(lists: dict) -> dict:
    """What the screens need: per division, each attribute's label, kind and the allowed values (empty = free text)."""
    out = {}
    for div, rows in SCHEMA.items():
        out[div] = [{"key": k, "label": label, "kind": kind,
                     "choices": list(src) if isinstance(src, tuple) else list((lists.get(src) or {}).get("values") or []) if src else [],
                     "controlled": bool(isinstance(src, tuple) or (src and (lists.get(src) or {}).get("values")))}
                    for k, label, kind, src in rows]
    return out


def attribute_query(division: str, params: dict) -> dict:
    """Mongo conditions for attribute filters. `params` = {key: [values]} (repeat a key for "any of"); width_min …
    ranges; sample_available. Only keys of the chosen division count: anything else is refused, never ignored."""
    div = division_of(division)
    q: dict = {}
    for key, values in params.items():
        m = re.fullmatch(r"(width|depth|height)_(min|max)", key)
        if m:
            field = RANGE_PARAMS[m.group(1)]
            if not _spec(div, field):
                raise CatalogueError(f"{m.group(1).capitalize()} isn't a filter for {div} products.")
            try:
                n = float(values[0])
            except (TypeError, ValueError, IndexError):
                raise CatalogueError("Sizes in filters are numbers of millimetres.")
            q.setdefault(f"attributes.{field}", {})["$gte" if m.group(2) == "min" else "$lte"] = n
            continue
        spec = _spec(div, key)
        if not spec:
            raise CatalogueError(f"“{key}” isn't a filter for {div} products.")
        if spec[2] == "bool":
            q[f"attributes.{key}"] = str(values[0]).lower() in ("1", "true", "yes")
        elif spec[2] == "mm":
            raise CatalogueError("Use width_min / width_max style filters for sizes.")
        else:
            q[f"attributes.{key}"] = values[0] if len(values) == 1 else {"$in": list(values)}
    return q


def facets(division: str, rows: list) -> dict:
    """What can be filtered for this division, from the products that really have values: {key: {value: n}} and size ranges."""
    div = division_of(division)
    out: dict = {"attributes": {}, "ranges": {}}
    for key, label, kind, _ in fields_for(div):
        if kind == "text":
            continue                         # codes are looked up by exact value, not browsed
        if kind == "mm":
            nums = [r["attributes"][key] for r in rows if isinstance((r.get("attributes") or {}).get(key), (int, float))]
            if nums:
                out["ranges"][key] = {"min": min(nums), "max": max(nums), "count": len(nums)}
            continue
        counts: dict = {}
        for r in rows:
            v = (r.get("attributes") or {}).get(key)
            vals = v if isinstance(v, list) else [v] if v not in (None, "") else []
            for x in vals:
                name = ("Yes" if x else "No") if kind == "bool" else str(x)
                counts[name] = counts.get(name, 0) + 1
        if counts:
            out["attributes"][key] = dict(sorted(counts.items(), key=lambda kv: (-kv[1], kv[0].lower())))
    return out


# ── pictures ──────────────────────────────────────────────────────────────────────────────────────

MAX_PRODUCT_IMAGES = 8
ALT_MAX, CAPTION_MAX = 160, 200
IMAGE_EXTENSIONS = (".jpg", ".jpeg", ".png", ".webp")
IMAGE_TYPES = {"image/jpeg": ".jpg", "image/png": ".png", "image/webp": ".webp"}


def sniff_image(data: bytes) -> str:
    """The real type of an image from its first bytes ('' if it isn't a JPEG, PNG or WEBP)."""
    if data[:3] == b"\xff\xd8\xff":
        return "image/jpeg"
    if data[:8] == b"\x89PNG\r\n\x1a\n":
        return "image/png"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp"
    return ""


def image_id(data_url: str) -> str:
    """A stable id for a stored picture: a hash of its bytes, so nothing needs migrating and a caption can only
    ever belong to the picture it was written for."""
    return hashlib.sha1(str(data_url).encode()).hexdigest()[:12]


def clean_image_meta(raw) -> dict:
    raw = raw if isinstance(raw, dict) else {}
    out = {}
    if "alt" in raw:
        out["alt"] = text(raw.get("alt"), ALT_MAX)
    if "caption" in raw:
        out["caption"] = text(raw.get("caption"), CAPTION_MAX)
    return out


def manifest(images: list, meta: Optional[dict], product_name: str = "") -> list:
    """The pictures in order: [{id, primary, alt, caption}]. A picture with no alt text reads as the product's name."""
    meta = meta if isinstance(meta, dict) else {}
    out = []
    for n, src in enumerate(images or []):
        iid = image_id(src)
        m = meta.get(iid) or {}
        out.append({"id": iid, "primary": n == 0, "alt": m.get("alt") or product_name, "has_alt": bool(m.get("alt")),
                    "caption": m.get("caption", "")})
    return out


def apply_image_changes(images: list, meta: Optional[dict], *, order=None, primary: str = "", edits=None) -> tuple[list, dict]:
    """New (images, meta) after reordering, choosing a primary and editing alt text / captions. Unknown ids are refused."""
    meta = dict(meta or {})
    ids = [image_id(s) for s in images]
    by_id = dict(zip(ids, images))
    if order is not None:
        order = [str(x) for x in order]
        if sorted(order) != sorted(ids):
            raise CatalogueError("The pictures changed while you were arranging them. Reload and try again.")
        images = [by_id[i] for i in order]
        ids = order
    if primary:
        if primary not in by_id:
            raise CatalogueError("That picture is no longer on this product.")
        ids = [primary] + [i for i in ids if i != primary]
        images = [by_id[i] for i in ids]
    for iid, e in (edits or {}).items():
        if iid not in by_id:
            raise CatalogueError("That picture is no longer on this product.")
        meta[iid] = {**(meta.get(iid) or {}), **clean_image_meta(e)}
    meta = {k: v for k, v in meta.items() if k in by_id and (v.get("alt") or v.get("caption"))}      # no stale captions
    return images, meta


# ── datasheets and documents ──────────────────────────────────────────────────────────────────────

DOC_TYPES = ("Datasheet", "Installation guide", "Care & maintenance", "Certificate / test report", "Brochure", "Drawing", "Other")
AUDIENCES = ("internal", "architect")
DOC_EXTENSIONS = (".pdf", ".png", ".jpg", ".jpeg", ".webp")
MAX_DOCS_PER_PRODUCT = 20
TITLE_MAX, REVISION_MAX = 120, 30
_DOC_SIGNATURES = {"application/pdf": (b"%PDF-",), "image/png": (b"\x89PNG\r\n\x1a\n",), "image/jpeg": (b"\xff\xd8\xff",)}


def sniff_document(data: bytes) -> str:
    for ct, sigs in _DOC_SIGNATURES.items():
        if any(data.startswith(s) for s in sigs):
            return ct
    return "image/webp" if data[:4] == b"RIFF" and data[8:12] == b"WEBP" else ""


def check_upload_name(filename: str, allowed: tuple) -> str:
    """The lower-cased extension of an upload, or a refusal: a name with a path, or an extension not allowed."""
    name = str(filename or "")
    if not name or "/" in name or "\\" in name or "\x00" in name or name.strip(". ") != name.strip():
        raise CatalogueError("That file name isn't allowed.")
    ext = "." + name.rsplit(".", 1)[-1].lower() if "." in name else ""
    if ext not in allowed:
        raise CatalogueError("Allowed file types: " + ", ".join(e.lstrip(".").upper() for e in allowed) + ".")
    return ext


def clean_doc_meta(raw: dict, *, partial: bool) -> dict:
    raw = raw or {}
    out = {}
    has = (lambda k: k in raw) if partial else (lambda k: True)
    if has("title"):
        out["title"] = text(raw.get("title"), TITLE_MAX)
        if not out["title"]:
            raise CatalogueError("Give the document a title.")
    if has("doc_type"):
        t = text(raw.get("doc_type"), 40) or "Datasheet"
        if t not in DOC_TYPES:
            raise CatalogueError("Document type must be one of: " + ", ".join(DOC_TYPES) + ".")
        out["doc_type"] = t
    if has("revision"):
        out["revision"] = text(raw.get("revision"), REVISION_MAX)
    if has("audience"):
        a = text(raw.get("audience"), 20) or "internal"
        if a not in AUDIENCES:
            raise CatalogueError("Audience must be internal or architect.")
        out["audience"] = a
    return out


def doc_view(d: dict, sku: str, manage: bool) -> dict:
    out = {"id": d["id"], "title": d.get("title") or d.get("file_name", ""), "doc_type": d.get("doc_type", "Datasheet"),
           "revision": d.get("revision", ""), "content_type": d.get("content_type", ""), "size_bytes": d.get("size_bytes", 0),
           "uploaded_at": d.get("uploaded_at", ""), "file_name": d.get("file_name", ""),
           "url": f"/studio/products/{sku}/datasheets/{d['id']}/file"}
    if manage:
        out.update(audience=d.get("audience", "internal"), uploaded_by=d.get("uploaded_by", ""),
                   replaced_at=d.get("replaced_at", ""), file_version=int(d.get("file_version") or 1))
    return out
