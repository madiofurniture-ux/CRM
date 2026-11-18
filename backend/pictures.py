"""Stock pictures: one clean-up for every picture that reaches a stock item (Stock screen, bulk upload, the go-live
Stock list), and the rules for an item's pictures. docs/STOCK_PICTURES.md.

Clean-up (`prepare`): the picture is turned the right way up (camera rotation), flattened on white, trimmed of a
plain border around the product, given a little more contrast when it looks washed out (never enough to change the
product's colour), sharpened slightly, and saved as a JPEG of at most 1000 px. A picture is never enlarged: a small original stays small (and is reported as small). The original
file is not kept; nothing outside the picture (camera, place, author) survives the re-encoding.

An item keeps up to MAX_PICTURES pictures in `images` (JPEG data: URLs, like every stored picture in this app); the
first is the main one and is mirrored in `image_url`, which quotations, PDFs and pickers read."""
from __future__ import annotations

import base64
import io
import re

MAX_PX = 1000                # longest side of a stored stock picture
SMALL_PX = 400               # a stored picture this small is an old low-resolution copy ("Reload sharper")
QUALITY = 82
MAX_PICTURES = 8
MAX_BYTES = 15 * 1024 * 1024
MAX_PIXELS = 50_000_000      # refuse a decompression bomb before decoding it
BORDER_TOLERANCE = 18        # how far from the border colour still counts as border (0-255)
MAX_LEVEL_SHIFT = 24         # clean-up moves the black / white point by at most this much (0-255)


class PictureError(ValueError):
    """A file that is not a usable picture (the message is shown to the person)."""


def _open(raw: bytes, target: int = 0):
    """The picture, upright, flattened onto white. With `target` (the longest side wanted), a JPEG is decoded at a
    reduced scale (never below twice the target) and anything still larger is shrunk to twice the target before any
    other work: a 12-megapixel phone photo then needs ~15 MB of memory instead of ~150 MB (the API server has 512 MB)."""
    from PIL import Image, ImageOps

    if not raw:
        raise PictureError("The file is empty.")
    if len(raw) > MAX_BYTES:
        raise PictureError("That picture is over 15 MB.")
    Image.MAX_IMAGE_PIXELS = MAX_PIXELS
    try:
        img = Image.open(io.BytesIO(raw))
        if img.width * img.height > MAX_PIXELS:
            raise PictureError("That picture is too large.")
        if target and img.format == "JPEG" and max(img.size) > target * 2:
            k = target * 2 / max(img.size)                 # decode at 1/2, 1/4 or 1/8 scale where that's enough
            img.draft("RGB", (max(1, int(img.width * k)), max(1, int(img.height * k))))
        img.load()
    except PictureError:
        raise
    except Exception as e:                       # not an image, truncated, or a decompression bomb
        raise PictureError("That file is not a picture the CRM can read (use JPG, PNG or WebP).") from e
    img = ImageOps.exif_transpose(img)
    if img.mode in ("RGBA", "LA", "P"):
        rgba = img.convert("RGBA")
        bg = Image.new("RGB", rgba.size, (255, 255, 255))
        bg.paste(rgba, mask=rgba.split()[-1])
        img = bg
    elif img.mode != "RGB":
        img = img.convert("RGB")
    if target and max(img.size) > target * 2:
        img.thumbnail((target * 2, target * 2), Image.LANCZOS)   # border trim and contrast don't need more than this
    return img


def trim_border(img, tolerance: int = BORDER_TOLERANCE, pad_share: float = 0.03):
    """Cut a plain border (the colour of the corners: usually the white of a catalogue page or a sheet cell) down to a
    small margin around the product. A picture with no plain border, or whose content is mostly border-coloured, is
    left as it is."""
    from PIL import Image, ImageChops

    w, h = img.size
    if w < 40 or h < 40:
        return img
    corners = [img.getpixel(p) for p in ((0, 0), (w - 1, 0), (0, h - 1), (w - 1, h - 1))]
    border = tuple(sorted(c[i] for c in corners)[1] for i in range(3))       # robust to one odd corner
    diff = ImageChops.difference(img, Image.new("RGB", img.size, border)).convert("L")
    mask = diff.point(lambda v: 255 if v > tolerance else 0)
    box = mask.getbbox()
    if not box:
        return img
    bw, bh = box[2] - box[0], box[3] - box[1]
    if bw * bh < 0.05 * w * h or (bw >= w - 2 and bh >= h - 2):
        return img                               # almost nothing, or nothing to trim
    pad = int(max(bw, bh) * pad_share)
    box = (max(box[0] - pad, 0), max(box[1] - pad, 0), min(box[2] + pad, w), min(box[3] + pad, h))
    return img.crop(box)


def enhance(img, cutoff: float = 0.005, max_shift: int = MAX_LEVEL_SHIFT):
    """Lift a hazy black point and a greyish white point, at most `max_shift` levels each, with one curve for all
    three channels: a washed-out phone photo gets its contrast back, while a product's own colour (a beige sofa, a
    brown veneer) is never stretched to black or white. The extreme 0.5% at each end is ignored."""
    hist = img.convert("L").histogram()
    total, skip = sum(hist), sum(hist) * cutoff
    lo, run = 0, 0
    while lo < 255 and run + hist[lo] <= skip:
        run += hist[lo]
        lo += 1
    hi, run = 255, 0
    while hi > 0 and run + hist[hi] <= skip:
        run += hist[hi]
        hi -= 1
    lo, hi = min(lo, max_shift), max(hi, 255 - max_shift)
    if (lo == 0 and hi == 255) or hi <= lo or not total:
        return img
    lut = [min(255, max(0, round((v - lo) * 255 / (hi - lo)))) for v in range(256)]
    return img.point(lut * 3)


def to_data_url(img, quality: int = QUALITY) -> str:
    buf = io.BytesIO()
    img.save(buf, "JPEG", quality=quality, optimize=True, progressive=True)
    return "data:image/jpeg;base64," + base64.b64encode(buf.getvalue()).decode()


def prepare(raw: bytes, *, clean: bool = True, max_px: int = MAX_PX) -> dict:
    """{"url": JPEG data URL, "width", "height", "small": the original was under SMALL_PX}. Raises PictureError."""
    from PIL import Image, ImageFilter

    img = _open(raw, target=max_px)
    small = max(img.size) < SMALL_PX
    if clean:
        img = trim_border(img)
        img = enhance(img)
    if max(img.size) > max_px:
        img.thumbnail((max_px, max_px), Image.LANCZOS)
    if clean:
        img = img.filter(ImageFilter.UnsharpMask(radius=1.2, percent=60, threshold=3))
    return {"url": to_data_url(img), "width": img.width, "height": img.height, "small": small}


def data_url_bytes(url: str) -> bytes:
    m = re.match(r"data:image/[a-z0-9.+-]+;base64,(.+)$", str(url or ""), re.S | re.I)
    if not m:
        return b""
    try:
        return base64.b64decode(m.group(1), validate=False)
    except Exception:
        return b""


def pixel_size(url: str) -> tuple:
    """(width, height) of a stored data: URL picture, (0, 0) when it isn't one."""
    raw = data_url_bytes(url)
    if not raw:
        return (0, 0)
    try:
        from PIL import Image
        with Image.open(io.BytesIO(raw)) as im:
            return im.size
    except Exception:
        return (0, 0)


def is_small(url: str) -> bool:
    """An old low-resolution copy (or no stored picture): "Reload sharper" replaces these."""
    w, h = pixel_size(url)
    return max(w, h) < SMALL_PX


def item_images(item: dict) -> list:
    """An item's pictures, main first. Items from before galleries have only `image_url`."""
    imgs = [str(u) for u in (item.get("images") or []) if str(u or "").startswith("data:image/")]
    if not imgs and str(item.get("image_url") or "").startswith("data:image/"):
        imgs = [str(item["image_url"])]
    return imgs[:MAX_PICTURES]


# ── matching picture files to stock items (bulk upload) ────────────────────
# "_2", " 2", "-2", "-b", " (3)" after the name: another picture of the same item. ("-12" is part of a code.)
_SUFFIX = re.compile(r"(?:[\s_]+\d{1,2}|-\d|[\s_-][a-z]|\s*\(\d+\))$", re.I)


def name_key(text: str) -> str:
    """Lower case, letters and digits only: "SOFA-12" == "sofa 12" == "Sofa_12"."""
    return re.sub(r"[^a-z0-9]", "", str(text or "").lower())


def file_stems(filename: str) -> list:
    """The keys a picture file may be named by: "SOFA-12.jpg" → [sofa12]; "SOFA-12_2.jpg" / "SOFA-12 (3).jpg" /
    "SOFA-12-b.jpg" also try sofa12, so several pictures of one item can be uploaded together."""
    stem = re.sub(r"\.[A-Za-z0-9]{2,5}$", "", str(filename or "").strip().split("/")[-1].split("\\")[-1])
    keys = [name_key(stem)]
    shorter = _SUFFIX.sub("", stem.strip())
    if shorter and shorter != stem:
        keys.append(name_key(shorter))
    return [k for k in dict.fromkeys(keys) if k]


def match_files(filenames: list, items: list) -> list:
    """For each file name: the stock item it names (by SKU, else model number), or None. An SKU wins over a model
    number; a model number shared by several items matches none of them (ambiguous)."""
    by_sku, by_model = {}, {}
    for it in items:
        k = name_key(it.get("sku"))
        if k:
            by_sku.setdefault(k, it)
        m = name_key(it.get("model_no"))
        if m:
            by_model.setdefault(m, []).append(it)
    out = []
    for name in filenames:
        hit, how = None, ""
        for key in file_stems(name):
            if key in by_sku:
                hit, how = by_sku[key], "sku"
                break
            if len(by_model.get(key, [])) == 1:
                hit, how = by_model[key][0], "model number"
                break
        out.append({"file": name, "item": hit, "by": how})
    return out
