import { heal } from "./patches";

test("heal fills a box from its edges and keeps it opaque", () => {
  const w = 5; const h = 5;
  const rgba = new Uint8ClampedArray(w * h * 4);
  for (let y = 0; y < h; y += 1) {
    for (let x = 0; x < w; x += 1) {
      const i = (y * w + x) * 4;
      const edge = x === 0 || y === 0 || x === w - 1 || y === h - 1;
      rgba.set(edge ? [200, 200, 180, 255] : [0, 0, 0, 255], i);   // a dark mark in a cream label
    }
  }
  const out = heal(rgba, w, h);
  const mid = (2 * w + 2) * 4;
  expect(out[mid]).toBe(200);
  expect(out[mid + 2]).toBe(180);
  expect(out[mid + 3]).toBe(255);
});
