import { checkGstForm, cleanGstin, gstSplit, gstinProblem, quoteGstLabel, showsQuoteRate, stateCode, stateOfGstin } from "./gst";

// Same rules as backend/gst_details.py (docs/GST_DETAILS.md).
test("reads a GSTIN: its state, its check character, and what's wrong with a bad one", () => {
  expect(gstinProblem("27AAPFU0939F1ZV")).toBe("");
  expect(gstinProblem(" 36abcde1234f1z1 ")).toBe("");
  expect(stateOfGstin("27AAPFU0939F1ZV")).toBe("Maharashtra");
  expect(stateOfGstin("36ABCDE1234F1Z1")).toBe("Telangana");
  expect(stateOfGstin("28AAPFU0939F1ZV")).toBe("Andhra Pradesh");        // old AP code reads as today's
  expect(gstinProblem("27AAPFU0939F1Z")).toContain("15 characters");
  expect(gstinProblem("27AAPFU0939F1ZX")).toContain("mistyped");
  expect(gstinProblem("99AAPFU0939F1ZV")).toContain("state code");
  expect(gstinProblem("ABCDEFGHIJKLMNO")).toContain("isn't a GSTIN");
  expect(cleanGstin("27 aapfu-0939f1zv")).toBe("27AAPFU0939F1ZV");
  expect(stateCode("Telangana")).toBe("36");
});

test("splits GST into CGST + SGST in state and IGST across states", () => {
  expect(gstSplit(9000, false)).toEqual({ cgst: 4500, sgst: 4500, igst: 0 });
  expect(gstSplit(100.01, false)).toEqual({ cgst: 50.01, sgst: 50, igst: 0 });
  expect(gstSplit(9000, true)).toEqual({ cgst: 0, sgst: 0, igst: 9000 });
});

test("checks the GST form as the server does", () => {
  expect(checkGstForm({ gst_type: "Registered", gstin: "27aapfu0939f1zv", gst_legal_name: " Acme ", place_of_supply: "Maharashtra" }))
    .toEqual({ patch: { gst_type: "Registered", gstin: "27AAPFU0939F1ZV", gst_legal_name: "Acme", place_of_supply: "Maharashtra" } });
  expect(checkGstForm({ gst_type: "Registered", gstin: "" }).problem).toContain("needs their GSTIN");
  expect(checkGstForm({ gst_type: "Unregistered", gstin: "27AAPFU0939F1ZV" }).problem).toContain("unregistered");
  expect(checkGstForm({ gst_type: "Export", gstin: "27AAPFU0939F1ZV" }).problem).toContain("export");
  expect(checkGstForm({ gst_type: "Registered", gstin: "27AAPFU0939F1ZV", place_of_supply: "Other Country" }).problem).toContain("Other Country");
  expect(checkGstForm({ gst_type: "Unregistered", gstin: "", place_of_supply: "Karnataka" }).patch.place_of_supply).toBe("Karnataka");
});

// A quotation shows its GST rate only at the standard 18% (backend gst_details.shows_rate).
test("a quotation's GST label carries the rate only at 18%", () => {
  expect(quoteGstLabel(18)).toBe("GST (18%)");
  expect(quoteGstLabel("18.00")).toBe("GST (18%)");
  expect(quoteGstLabel(undefined)).toBe("GST (18%)");          // no rate set = the standard 18%
  expect(quoteGstLabel(null)).toBe("GST (18%)");
  expect(quoteGstLabel(9)).toBe("GST");                         // negotiated: amount only, no %
  expect(quoteGstLabel(12.5)).toBe("GST");
  expect(quoteGstLabel(0)).toBe("GST");
  expect(quoteGstLabel(28)).toBe("GST");
  expect(showsQuoteRate(17.99)).toBe(false);
});
