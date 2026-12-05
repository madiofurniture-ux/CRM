"""Paint buckets in the brochure's photos made black (docs/BROCHURE_REBRAND.md "Black buckets").

MAP sells its paints in black buckets, so a partner's white bucket in a product photo is repainted black: the bucket
is cut out of the box drawn around it (or found by the photo search) by where the plain background around it stops,
then its plastic turns black with its own light and shade kept, and the print on it reads light on the black.
Coloured parts of the label (a blue panel, a texture swatch) keep their colour. Pure functions over Pillow images.
"""
from __future__ import annotations

from collections import deque

SIDE = 800            # the cut-out is worked out on a copy this size (px, longest side)
EDGE = 6.0            # the colour change between neighbouring pixels that ends the background
GREY = 0.22           # below this colourfulness a pixel is the bucket's plastic or print, not its coloured label
BLACK = (20, 20, 22)  # the plastic's colour where the white one was brightest


def mask(img, box=None):
    """The bucket inside `box` (left, top, right, bottom px; whole picture when None) as an 'L' mask of the picture's
    size: 255 on the bucket, softened at its edge. None when nothing stands out from the background."""
    import numpy as np
    from PIL import Image, ImageFilter

    W, H = img.size
    x0, y0, x1, y1 = box or (0, 0, W, H)
    x0, y0, x1, y1 = max(0, int(x0)), max(0, int(y0)), min(W, int(x1)), min(H, int(y1))
    if x1 - x0 < 8 or y1 - y0 < 8:
        return None
    crop = img.convert("RGB").crop((x0, y0, x1, y1))
    k = min(1.0, SIDE / max(crop.size))
    sm = crop.resize((max(8, int(crop.size[0] * k)), max(8, int(crop.size[1] * k))), Image.LANCZOS)
    a = np.asarray(sm.filter(ImageFilter.GaussianBlur(1)), dtype=np.float32)
    h, w = a.shape[:2]
    g = np.zeros((h, w), np.float32)
    g[:, 1:] += np.abs(np.diff(a, axis=1)).sum(2)
    g[1:, :] += np.abs(np.diff(a, axis=0)).sum(2)
    open_ = g < EDGE
    # The background: everything reached from the box's edge without crossing an edge.
    seen = np.zeros((h, w), bool)
    q = deque()
    for x in range(w):
        q.extend(((0, x), (h - 1, x)))
    for y in range(h):
        q.extend(((y, 0), (y, w - 1)))
    for y, x in q:
        seen[y, x] = True
    while q:
        y, x = q.popleft()
        for ny, nx in ((y + 1, x), (y - 1, x), (y, x + 1), (y, x - 1)):
            if 0 <= ny < h and 0 <= nx < w and not seen[ny, nx] and open_[ny, nx]:
                seen[ny, nx] = True
                q.append((ny, nx))
    fg = Image.fromarray(((~seen) * 255).astype("uint8"))
    # Specks and the background's texture fall away; the bucket is the largest piece left.
    fg = fg.filter(ImageFilter.MinFilter(5))
    part = _largest(np.asarray(fg) > 0)
    if part is None or part.sum() < 0.05 * h * w:
        return None
    hull = _hull(part)
    out = Image.new("L", (w, h), 0)
    from PIL import ImageDraw
    ImageDraw.Draw(out).polygon([(float(x), float(y)) for x, y in hull], fill=255)
    out = out.filter(ImageFilter.MaxFilter(3))             # back the pixel the clean-up took
    out = out.resize(crop.size, Image.BILINEAR).filter(ImageFilter.GaussianBlur(0.8))
    full = Image.new("L", (W, H), 0)
    full.paste(out, (x0, y0))
    return full


def blacken(img, m):
    """The picture with the bucket under mask `m` made black: plastic and grey print turn over (white → black,
    dark lettering → light), coloured label parts are kept. RGB Pillow image out."""
    import numpy as np
    from PIL import Image

    a = np.asarray(img.convert("RGB"), dtype=np.float32)
    mk = np.asarray(m, dtype=np.float32)[..., None] / 255.0
    mx, mn = a.max(2), a.min(2)
    sat = np.where(mx > 0, (mx - mn) / np.maximum(mx, 1), 0)[..., None]
    lum = (0.299 * a[..., 0] + 0.587 * a[..., 1] + 0.114 * a[..., 2])[..., None]
    # The plastic is the bucket's grey-white: its own light and shade, without the print on it.
    inside = (mk[..., 0] > 0.9) & (sat[..., 0] < GREY)
    body = lum[..., 0][inside] if inside.any() else lum[..., 0].ravel()
    mid = float(np.median(body))
    lo, hi = np.percentile(body[body > mid - 60], [3, 99.5]) if (body > mid - 60).any() else (0.0, 255.0)
    # The plastic: its brightest white → BLACK, its shade a little lighter, so the bucket keeps its shape.
    t = np.clip((hi - lum) / max(hi - lo, 40.0), 0, 1)     # a flat white bucket stays one black
    plastic = np.array(BLACK, np.float32) + t * 60.0
    # Print darker than the plastic around it turns light: grey lettering white, coloured lettering a light tint of
    # its own colour (navy → pale blue), so it reads on the black.
    ink = np.clip((lo - 45 - lum) / 30.0, 0, 1)
    light = 255.0 - lum * 0.75
    tint = light + (a - lum) * 0.5
    grey = plastic * (1 - ink) + tint * ink
    # Mid-tone colour (a texture swatch, a coloured band) is kept as it is.
    keep = np.clip((sat - GREY) / 0.15, 0, 1) * (1 - ink)
    new = grey * (1 - keep) + a * keep
    out = a * (1 - mk) + new * mk
    return Image.fromarray(np.clip(out, 0, 255).astype("uint8"), "RGB")


def _largest(fg):
    import numpy as np
    h, w = fg.shape
    lab = np.zeros((h, w), np.int32)
    best, best_n, cur = None, 0, 0
    for sy, sx in zip(*np.nonzero(fg)):
        if lab[sy, sx]:
            continue
        cur += 1
        lab[sy, sx] = cur
        q, n = deque([(sy, sx)]), 0
        while q:
            y, x = q.popleft()
            n += 1
            for ny, nx in ((y + 1, x), (y - 1, x), (y, x + 1), (y, x - 1)):
                if 0 <= ny < h and 0 <= nx < w and fg[ny, nx] and not lab[ny, nx]:
                    lab[ny, nx] = cur
                    q.append((ny, nx))
        if n > best_n:
            best, best_n = cur, n
    return (lab == best) if best else None


def _hull(part):
    """The convex outline of the piece's pixels (a bucket has no hollows)."""
    import numpy as np
    ys, xs = np.nonzero(part)
    pts = sorted(set(zip(xs.tolist(), ys.tolist())))
    # Only each row's ends matter for the outline.
    rows: dict = {}
    for x, y in pts:
        lo_hi = rows.setdefault(y, [x, x])
        lo_hi[0], lo_hi[1] = min(lo_hi[0], x), max(lo_hi[1], x)
    pts = sorted({(v[0], y) for y, v in rows.items()} | {(v[1], y) for y, v in rows.items()})
    def cross(o, a, b):
        return (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0])
    lower, upper = [], []
    for p in pts:
        while len(lower) >= 2 and cross(lower[-2], lower[-1], p) <= 0:
            lower.pop()
        lower.append(p)
    for p in reversed(pts):
        while len(upper) >= 2 and cross(upper[-2], upper[-1], p) <= 0:
            upper.pop()
        upper.append(p)
    return lower[:-1] + upper[:-1]
