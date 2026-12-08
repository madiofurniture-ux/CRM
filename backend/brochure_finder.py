"""The partner's logo and name inside the brochure's photos (docs/BROCHURE_REBRAND.md "Logos inside photos").

A logo printed on a product (a bucket's label), pressed into a tool (a trowel) or shown in any script (Hindi,
Telugu) is part of the photo, not a separate picture or text, so the PDF itself can't say where it is. When the
company has set ANTHROPIC_API_KEY (as for reading vendor documents, docs/PO_READER.md), the brochure's photos are
shown to Claude, which marks where the partner's logo, name, QR code or contacts appear. Each place becomes a cover
box (healed from its surroundings, our logo on it for a logo or name) that the reviewer sees and can change before
anything is made. Paint buckets are marked too: MAP's are black, so each becomes a "black" box (brochure_bucket).
Without the key nothing leaves the server and the boxes are drawn by hand as before.
"""
from __future__ import annotations

import base64
import io
import json
import logging

import po_reader

logger = logging.getLogger(__name__)

MAX_PHOTOS = 20          # photos shown per brochure
SIDE = 1024              # longest side sent (px)
MIN_AREA = 0.02          # a photo covers at least 2% of its page
PAD = 0.12               # each box grows by this share of its size on every side
BUCKET_PAD = 0.06        # a bucket's box: a little background round it, where the cut-out starts

SCHEMA = {
    "type": "object",
    "properties": {"marks": {"type": "array", "items": {
        "type": "object",
        "properties": {
            "picture": {"type": "string"},
            "kind": {"type": "string", "enum": ["logo", "name", "qr", "contact", "bucket"]},
            "text": {"type": "string"},
            "box": {"type": "array", "items": {"type": "integer"}},
        },
        "required": ["picture", "kind", "text", "box"], "additionalProperties": False}}},
    "required": ["marks"], "additionalProperties": False,
}


def available() -> bool:
    return po_reader.ai_available()


def photos(images: list, sizes: list, photo, skip=()) -> list:
    """The photos worth searching, largest first: [{id, page, bbox, jpeg, w, h}]. `photo(obj, side)` decodes one."""
    out = []
    for im in images:
        if im.get("remove") or im.get("id") in skip or "obj" not in im:
            continue
        b = im["bbox"]
        pw, ph = sizes[im["page"]]
        area = max(b[2] - b[0], 0) * max(b[3] - b[1], 0)
        if area < MIN_AREA * pw * ph:
            continue
        out.append((area, im))
    out.sort(key=lambda t: -t[0])
    # One look per photo; every place it is printed (the same photo on several pages) gets the covers.
    places: dict = {}
    for _, im in out:
        places.setdefault(im.get("hash") or im["id"], []).append(
            {"id": im["id"], "page": im["page"], "bbox": list(im["bbox"]), "ctm": list(im.get("ctm") or [])})
    found, seen = [], set()
    for _, im in out:
        if len(found) >= MAX_PHOTOS or im.get("hash") in seen:
            continue
        try:
            img = photo(im["obj"], SIDE)
        except Exception:
            img = None
        if img is None:
            continue
        buf = io.BytesIO()
        img.save(buf, "JPEG", quality=80)
        found.append({"id": im["id"], "page": im["page"], "bbox": list(im["bbox"]), "jpeg": buf.getvalue(),
                      "w": img.size[0], "h": img.size[1], "places": places.get(im.get("hash") or im["id"], [])})
        seen.add(im.get("hash"))
    return found


def prompt(terms: list, replacement: str) -> str:
    names = ", ".join(terms) or "the partner"
    ours = f' Our own name "{replacement}" and our logo are not the partner\'s: never mark them.' if replacement else ""
    return (
        f"These are the photos of a product brochure made by our partner ({names}). We are rebranding the brochure as "
        f"our own, so every trace of the partner inside the photos must be found. For each photo (named before it), "
        f"list every place where the partner's logo (its symbol, with or without the name), the partner's name "
        f"(in any script: English, Hindi / Devanagari, Telugu or other; printed, painted, embossed or pressed into a "
        f"tool or product, even small, faint, curved or at an angle), the partner's QR code, or their phone number, "
        f"e-mail, website or address appears.{ours} The product's own name (for example a shade or product range) "
        f"is not the partner's name. Give each place as box = [left, top, right, bottom] measured 0 to 1000 across "
        f"the photo's width and height from its top-left corner, covering the whole mark tightly. kind is logo (the "
        f"symbol, or symbol and name together), name (the name alone), qr or contact; text is what it says. A photo "
        f"with nothing of the partner gets no entries. Also mark every paint bucket, tub or tin of the product in the "
        f"photos as kind bucket (box = the whole container with its lid, tightly; text = bucket): we show our paint in "
        f"black buckets. Never guess: list only what you can see.")


async def find(shots: list, terms: list, replacement: str) -> list:
    """Claude's marks over the photos: [{picture, kind, text, box}] (box 0–1000 of the photo, from top-left).
    Raises po_reader.ReadError (shown to the person) when the reader can't be used."""
    import anthropic

    if not shots:
        return []
    content = []
    for s in shots:
        content.append({"type": "text", "text": f"Photo {s['id']} (page {s['page'] + 1}):"})
        content.append({"type": "image", "source": {"type": "base64", "media_type": "image/jpeg",
                                                    "data": base64.standard_b64encode(s["jpeg"]).decode("ascii")}})
    content.append({"type": "text", "text": prompt(terms, replacement)})
    client = anthropic.AsyncAnthropic(timeout=150.0, max_retries=1)
    try:
        resp = await client.beta.messages.create(
            model=po_reader.AI_MODEL, max_tokens=8000,
            betas=["server-side-fallback-2026-07-01"], fallbacks="default",
            output_config={"effort": "low", "format": {"type": "json_schema", "schema": SCHEMA}},
            messages=[{"role": "user", "content": content}],
        )
    except anthropic.AuthenticationError as e:
        raise po_reader.ReadError("The Anthropic API key on the server is not valid.") from e
    except anthropic.RateLimitError as e:
        raise po_reader.ReadError("The photo search is busy. Read the brochure again in a minute.") from e
    except (anthropic.APIStatusError, anthropic.APIConnectionError) as e:
        raise po_reader.ReadError("The photo search is not reachable right now.") from e
    if resp.stop_reason in ("refusal", "max_tokens"):
        raise po_reader.ReadError("The photo search couldn't finish on this brochure.")
    text = next((b.text for b in resp.content if b.type == "text"), "")
    try:
        marks = json.loads(text).get("marks") or []
    except (ValueError, AttributeError) as e:
        raise po_reader.ReadError("The photo search returned something unreadable.") from e
    return [m for m in marks if isinstance(m, dict)]


def boxes(marks: list, shots: list, brightness=None) -> list:
    """Cover boxes on the pages for Claude's marks: healed from around them, our logo on a logo or name.
    `brightness(shot, box_px)` → 0–1 under the box (picks a white or dark logo)."""
    by_id = {s["id"]: s for s in shots}
    brightness = brightness or _brightness
    out = []
    for m in marks:
        s = by_id.get(str(m.get("picture") or ""))
        b = m.get("box") or []
        if not s or len(b) != 4:
            continue
        try:
            x0, y0, x1, y1 = (max(0.0, min(1000.0, float(v))) / 1000.0 for v in b)
        except (TypeError, ValueError):
            continue
        kind = m.get("kind") if m.get("kind") in ("logo", "name", "qr", "contact", "bucket") else "logo"
        if x1 <= x0 or y1 <= y0 or (x1 - x0) * (y1 - y0) > (0.98 if kind == "bucket" else 0.5):
            continue                                        # empty, or half the photo: not a mark
        pw, ph = x1 - x0, y1 - y0
        pad = BUCKET_PAD if kind == "bucket" else PAD       # a bucket's box keeps some background round it
        x0, x1 = max(0.0, x0 - pw * pad), min(1.0, x1 + pw * pad)
        y0, y1 = max(0.0, y0 - ph * pad), min(1.0, y1 + ph * pad)
        tone = None
        for place in s.get("places") or [{"id": s["id"], "page": s["page"], "bbox": s["bbox"], "ctm": []}]:
            box = _on_page(place, x0, y0, x1, y1)
            if box[2] - box[0] < 3 or box[3] - box[1] < 3:
                continue
            logo = ""
            if kind in ("logo", "name") and min(box[2] - box[0], box[3] - box[1]) >= 8:
                if tone is None:
                    tone = brightness(s, (int(x0 * s["w"]), int(y0 * s["h"]), int(x1 * s["w"]) + 1, int(y1 * s["h"]) + 1))
                logo = "light" if tone < 0.45 else "dark"
            out.append({"page": place["page"], "box": box, "mode": "black" if kind == "bucket" else "heal", "fill": "", "patch": "",
                        "picture": place["id"], "logo": logo, "angle": 0, "opacity": 1.0, "found": kind,
                        "text": str(m.get("text") or "")[:80]})
    return out


def _on_page(place: dict, x0: float, y0: float, x1: float, y1: float) -> list:
    """A box on the photo (0–1 from its top-left) on the page: through the photo's own placement (turned or
    flipped photos too), else its frame."""
    ctm = place.get("ctm") or []
    if len(ctm) == 6:
        a, b, c, d, e, f = ctm
        pts = [(a * u + c * v + e, b * u + d * v + f) for u, v in ((x0, 1 - y0), (x1, 1 - y0), (x0, 1 - y1), (x1, 1 - y1))]
        xs, ys = [p[0] for p in pts], [p[1] for p in pts]
        return [round(min(xs), 2), round(min(ys), 2), round(max(xs), 2), round(max(ys), 2)]
    fr = place["bbox"]
    fw, fh = fr[2] - fr[0], fr[3] - fr[1]
    return [round(fr[0] + x0 * fw, 2), round(fr[3] - y1 * fh, 2), round(fr[0] + x1 * fw, 2), round(fr[3] - y0 * fh, 2)]


def _brightness(shot: dict, box) -> float:
    """Mean brightness 0–1 of the photo under a box (pixels, from top-left)."""
    try:
        from PIL import Image, ImageStat
        img = Image.open(io.BytesIO(shot["jpeg"])).convert("L").crop(box)
        return ImageStat.Stat(img).mean[0] / 255.0 if img.size[0] and img.size[1] else 0.7
    except Exception:
        return 0.7
