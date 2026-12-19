import React, { act } from "react";
import { createRoot } from "react-dom/client";
import SendBrochureButton from "./SendBrochureButton";
import { pickCatalogue, whatsappHref } from "./CatalogueShare";
import api from "@/lib/api";

jest.mock("@/lib/api", () => ({ __esModule: true, default: { get: jest.fn(), post: jest.fn(), delete: jest.fn() }, formatApiError: () => "" }));
jest.mock("react-router-dom", () => ({ Link: ({ to, children, ...p }) => <a href={to} {...p}>{children}</a> }));
jest.mock("sonner", () => ({ toast: { success: jest.fn(), error: jest.fn() } }));
jest.mock("@/components/CustomerProjectPicker", () => () => <div data-testid="cust-picker" />);
jest.mock("@/components/SearchSelect", () => () => <div data-testid="arch-picker" />);
jest.mock("@/context/TenantConfigContext", () => ({ useTenantConfig: () => ({ divisions: [] }) }));
let mockCan = true;
jest.mock("@/context/AuthContext", () => ({
  useAuth: () => ({ tenant: { display_name: "MADIO" }, canDo: (m, a) => mockCan && m === "documents" && a === "view" }),
}));
global.IS_REACT_ACT_ENVIRONMENT = true;

const CATS = [
  { id: "c1", title: "Sofa price list", kind: "Price list", division: "All", audience: "external", status: "Current", version: 2, created_at: "2026-12-01" },
  { id: "c2", title: "MAP shade card", kind: "Brochure", division: "map", audience: "external", status: "Current", version: 1, created_at: "2026-12-10" },
  { id: "c3", title: "MADIO Brochure 2026", kind: "Brochure", division: "All", audience: "external", status: "Current", version: 1, created_at: "2026-12-19" },
  { id: "c4", title: "Old staff brochure", kind: "Brochure", division: "All", audience: "internal", status: "Current", version: 1, created_at: "2026-12-20" },
];

let root;
afterEach(() => { if (root) act(() => root.unmount()); document.body.innerHTML = ""; root = undefined; jest.clearAllMocks(); mockCan = true; window.localStorage.clear(); });
const mount = async (el, cats = CATS) => {
  api.get.mockImplementation((url) => Promise.resolve({ data: url.startsWith("/catalogues?") ? cats : [] }));
  const host = document.createElement("div");
  document.body.appendChild(host);
  root = createRoot(host);
  await act(async () => { root.render(el); });
};
const $ = (sel) => document.querySelector(sel);
const click = async (el) => { await act(async () => { el.click(); }); };

test("pickCatalogue takes the newest company-wide brochure for customers, never a staff-only one", () => {
  expect(pickCatalogue(CATS, "Brochure").id).toBe("c3");
  expect(pickCatalogue(CATS, "brochure", "map").id).toBe("c3");
  expect(pickCatalogue(CATS.filter((c) => c.id !== "c3"), "Brochure", "map").id).toBe("c2");
  expect(pickCatalogue(CATS.filter((c) => c.kind !== "Brochure" || c.audience !== "external"), "Brochure")).toBeNull();
});

test("whatsappHref follows the Web / app choice and opens WhatsApp's chat picker with no number", () => {
  expect(whatsappHref("98765 43210", "hi", "app")).toBe("https://wa.me/919876543210?text=hi");
  expect(whatsappHref("9876543210", "hi", "web")).toBe("https://web.whatsapp.com/send?phone=919876543210&text=hi");
  expect(whatsappHref("", "hi there", "app")).toBe("https://wa.me/?text=hi%20there");
  expect(whatsappHref("", "hi", "web")).toBe("https://web.whatsapp.com/send?text=hi");
});

test("hidden without the documents grant", async () => {
  mockCan = false;
  await mount(<SendBrochureButton testid="sb" />);
  expect($("[data-testid=sb]")).toBeNull();
});

test("from a quotation without a customer card: brochure picked, person filled in, link made for them", async () => {
  await mount(<SendBrochureButton testid="sb" division="furniture" recipient={{ recipient_name: "Anil", recipient_phone: "9876543210" }} />);
  await click($("[data-testid=sb]"));
  expect($("[data-testid=catalogue-share-dialog]").textContent).toContain("Send the MADIO brochure");
  expect($("[data-testid=share-catalogue]").value).toBe("c3");
  // staff-only catalogues aren't offered
  expect([...$("[data-testid=share-catalogue]").options].map((o) => o.value)).not.toContain("c4");
  expect($("[data-testid=share-other-name]").value).toBe("Anil");
  api.post.mockResolvedValue({ data: { id: "s1", token: "cat_abc", recipient_name: "Anil", recipient_phone: "9876543210",
                                       catalogue_title: "MADIO Brochure 2026", catalogue_division: "", follow_latest: true, expires_at: "" } });
  await act(async () => { $("[data-testid=share-create]").closest("form").dispatchEvent(new Event("submit", { bubbles: true, cancelable: true })); });
  expect(api.post).toHaveBeenCalledWith("/catalogues/c3/shares", expect.objectContaining({
    recipient_type: "other", recipient_name: "Anil", recipient_phone: "9876543210", follow_latest: true }));
  expect($("[data-testid=share-url]").value).toMatch(/\/c\/cat_abc$/);
  const wa = $("[data-testid=share-whatsapp-s1]");
  expect(wa.getAttribute("href")).toContain("919876543210");
  expect(decodeURIComponent(wa.getAttribute("href"))).toContain("/c/cat_abc");
  expect(decodeURIComponent(wa.getAttribute("href"))).not.toMatch(/₹|price/i);
  await click($("[data-testid=share-wa-mode-app]"));
  expect($("[data-testid=share-whatsapp-s1]").getAttribute("href")).toMatch(/^https:\/\/wa\.me\/919876543210/);
  expect(window.localStorage.getItem("madio.whatsapp.mode")).toBe("app");
});

test("from an architect's page the architect is fixed", async () => {
  await mount(<SendBrochureButton testid="sb" architect={{ id: "a1", name: "Ar. Rao" }} />);
  await click($("[data-testid=sb]"));
  expect($("[data-testid=share-architect-fixed]").textContent).toBe("Ar. Rao");
  expect($("[data-testid=arch-picker]")).toBeNull();
  expect(api.get.mock.calls.some(([u]) => u === "/architects")).toBe(false);
});

test("no brochure published yet: says where an admin adds it", async () => {
  await mount(<SendBrochureButton testid="sb" />, CATS.filter((c) => c.kind !== "Brochure"));
  await click($("[data-testid=sb]"));
  expect($("[data-testid=share-catalogue]").value).toBe("");
  expect($("[data-testid=share-no-kind]").textContent).toContain("Catalogues");
});
