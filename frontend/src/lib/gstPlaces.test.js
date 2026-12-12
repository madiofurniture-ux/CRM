import { GST_STATES, gstinProblem, pinProblem } from "@/lib/gstPlaces";

describe("GST helpers", () => {
  it("accepts a GSTIN whose check character matches", () => {
    expect(gstinProblem("36ACDFA4831E1ZR")).toBe("");
    expect(gstinProblem(" 29aabcs1234f1zn ")).toBe("");
    expect(gstinProblem("")).toBe("");
  });
  it("flags a typing mistake or a short GSTIN", () => {
    expect(gstinProblem("36ACDFA4831E1ZQ")).toMatch(/last character/);
    expect(gstinProblem("36ACDFA4831")).toMatch(/15 characters/);
  });
  it("checks PIN codes", () => {
    expect(pinProblem("500084")).toBe("");
    expect(pinProblem("05008")).toMatch(/6 digits/);
  });
  it("lists Telangana", () => {
    expect(GST_STATES).toContain("Telangana");
  });
});
