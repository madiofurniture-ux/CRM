import { scanTarget } from "./scanTarget";

test("sales staff go to Store Walk, stock staff to the item, both get a choice until they pick one", () => {
  expect(scanTarget({ canQuote: true, canStock: false, itemId: "i1" })).toBe("quote");
  expect(scanTarget({ canQuote: false, canStock: true, itemId: "i1" })).toBe("stock");
  expect(scanTarget({ canQuote: false, canStock: true, itemId: "" })).toBe("missing");
  expect(scanTarget({ canQuote: true, canStock: true, itemId: "i1" })).toBe("choose");
  expect(scanTarget({ canQuote: true, canStock: true, itemId: "i1", saved: "stock" })).toBe("stock");
  expect(scanTarget({ canQuote: true, canStock: true, itemId: "i1", saved: "quote" })).toBe("quote");
  expect(scanTarget({ canQuote: true, canStock: true, itemId: "" })).toBe("quote");
  expect(scanTarget({ canQuote: false, canStock: false, itemId: "i1" })).toBe("none");
});
