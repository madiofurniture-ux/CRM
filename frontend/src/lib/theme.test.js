import { applyTenantTheme, onColor } from "@/lib/theme";

describe("company brand colour", () => {
  afterEach(() => applyTenantTheme(null));

  it("picks readable button text for the brand colour", () => {
    expect(onColor("#5040c8")).toBe("#ffffff"); // dark violet: white text
    expect(onColor("#d4af37")).toBe("#111827"); // gold: dark text
    expect(onColor("#ffd400")).toBe("#111827");
    expect(onColor("bad")).toBe("#ffffff");
  });

  it("sets and clears the text colour with the brand colour", () => {
    const root = document.documentElement.style;
    applyTenantTheme({ primary_color: "#f5c518" });
    expect(root.getPropertyValue("--color-primary")).toBe("#f5c518");
    expect(root.getPropertyValue("--color-on-primary")).toBe("#111827");
    applyTenantTheme({});
    expect(root.getPropertyValue("--color-on-primary")).toBe("");
  });
});
