/* Phone and tablet layout rules in index.css (docs/UI_BASELINE.md). Read as text: jsdom applies no media queries. */
const fs = require("fs");
const path = require("path");

const css = fs.readFileSync(path.join(__dirname, "..", "index.css"), "utf8");

test("a column hidden on small screens stays hidden on the phone card", () => {
  expect(css).toMatch(/main table\.rt-stack tbody td\.hidden \{ display: none; \}/);
});

test("close buttons are thumb-sized on touch screens", () => {
  expect(css).toMatch(/@media \(pointer: coarse\)[\s\S]*button\[aria-label="Close"\][\s\S]*min-height: 40px/);
});

test("touch-only controls show only on touch screens", () => {
  expect(css).toMatch(/\.touch-only \{ display: none; \}/);
  expect(css).toMatch(/@media \(pointer: coarse\) \{ \.touch-only \{ display: block; \} \}/);
});

test("line-item editors keep their grid on a phone", () => {
  for (const [file, count] of [["pages/Invoices.jsx", 2], ["pages/PurchaseOrders.jsx", 1]]) {
    const src = fs.readFileSync(path.join(__dirname, "..", file), "utf8");
    expect((src.match(/data-no-stack/g) || []).length).toBeGreaterThanOrEqual(count);
  }
});
