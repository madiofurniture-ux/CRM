import { estimateMessage } from "./productText";

const lines = [{ qty: 2, item: { name: "ZZ Chair", sku: "MV-1", mrp: 1000 } }];

test("the estimate says its prices are before GST, never a vendor's 'GST included' terms", () => {
  const plain = estimateMessage({ client: "Asha", lines, brand: "MADIO", terms: "" });
  expect(plain).toContain("Total: ₹2,000 (prices before GST, GST extra; made to order)");
  const vendor = estimateMessage({ client: "Asha", lines, brand: "MADIO", terms: "GST included, transport extra" });
  expect(vendor).not.toMatch(/GST included/);
  expect(estimateMessage({ lines, terms: "transport extra" })).toContain("GST extra; transport extra");
});
