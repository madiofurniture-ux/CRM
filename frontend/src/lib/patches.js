// Covers for something printed inside a photo (a logo on a bucket, a name on a tool), made from the page as
// PDF.js drew it, for the brochure rebrand (pages/BrochureRebrand.jsx, docs/BROCHURE_REBRAND.md).
const MAX_SIDE = 480;

function region(canvas, sx, sy, w, h) {
  const k = Math.min(1, MAX_SIDE / Math.max(w, h));
  const out = document.createElement("canvas");
  out.width = Math.max(2, Math.round(w * k));
  out.height = Math.max(2, Math.round(h * k));
  out.getContext("2d").drawImage(canvas, sx, sy, w, h, 0, 0, out.width, out.height);
  return out;
}

/** Each pixel blended from the box's own edges (left/right and top/bottom), nearer edges counting more:
 * a smooth fill that follows the light and colour around it. Pure, for tests: rgba in, rgba out. */
export function heal(rgba, w, h) {
  const out = new Uint8ClampedArray(rgba.length);
  const px = (x, y, c) => rgba[(y * w + x) * 4 + c];
  for (let y = 0; y < h; y += 1) {
    const fy = h > 1 ? y / (h - 1) : 0;
    for (let x = 0; x < w; x += 1) {
      const fx = w > 1 ? x / (w - 1) : 0;
      const wh = 1 / (Math.min(fx, 1 - fx) + 0.05);
      const wv = 1 / (Math.min(fy, 1 - fy) + 0.05);
      for (let c = 0; c < 3; c += 1) {
        const hz = px(0, y, c) * (1 - fx) + px(w - 1, y, c) * fx;
        const vt = px(x, 0, c) * (1 - fy) + px(x, h - 1, c) * fy;
        out[(y * w + x) * 4 + c] = (hz * wh + vt * wv) / (wh + wv);
      }
      out[(y * w + x) * 4 + 3] = 255;
    }
  }
  return out;
}

export function healPatch(canvas, sx, sy, w, h) {
  const c = region(canvas, sx, sy, w, h);
  const ctx = c.getContext("2d");
  const img = ctx.getImageData(0, 0, c.width, c.height);
  img.data.set(heal(img.data, c.width, c.height));
  ctx.putImageData(img, 0, 0);
  if ("filter" in ctx) {                       // soften the seams a little
    const soft = document.createElement("canvas");
    soft.width = c.width; soft.height = c.height;
    const sctx = soft.getContext("2d");
    sctx.filter = "blur(2px)";
    sctx.drawImage(c, 0, 0);
    return soft.toDataURL("image/png");
  }
  return c.toDataURL("image/png");
}

export function blurPatch(canvas, sx, sy, w, h) {
  const c = region(canvas, sx, sy, w, h);
  const ctx = c.getContext("2d");
  if (!("filter" in ctx)) return healPatch(canvas, sx, sy, w, h);
  const out = document.createElement("canvas");
  out.width = c.width; out.height = c.height;
  const octx = out.getContext("2d");
  octx.filter = `blur(${Math.max(4, Math.round(Math.min(c.width, c.height) / 6))}px)`;
  // Blur a copy drawn a little larger, so the edges don't fade to transparent.
  octx.drawImage(c, -8, -8, c.width + 16, c.height + 16);
  return out.toDataURL("image/jpeg", 0.88);
}

/** The middle colour of the box's border, as #rrggbb. */
export function edgeColour(canvas, sx, sy, w, h) {
  const c = region(canvas, sx, sy, w, h);
  const { data } = c.getContext("2d").getImageData(0, 0, c.width, c.height);
  const ring = [];
  for (let x = 0; x < c.width; x += 1) {
    for (const y of [0, c.height - 1]) ring.push(x + y * c.width);
  }
  for (let y = 0; y < c.height; y += 1) {
    for (const x of [0, c.width - 1]) ring.push(x + y * c.width);
  }
  const cols = ring.map((i) => [data[i * 4], data[i * 4 + 1], data[i * 4 + 2]]).sort((a, b) => (a[0] + a[1] + a[2]) - (b[0] + b[1] + b[2]));
  const m = cols[Math.floor(cols.length / 2)] || [255, 255, 255];
  return `#${m.map((v) => v.toString(16).padStart(2, "0")).join("")}`;
}
