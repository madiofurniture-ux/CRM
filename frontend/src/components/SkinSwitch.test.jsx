import React, { act } from "react";
import { createRoot } from "react-dom/client";
import SkinSwitch, { SkinSync } from "./SkinSwitch";
import { _resetSkinsForTests, adoptCompanySkin } from "@/lib/skin";
import api from "@/lib/api";

jest.mock("@/lib/api", () => ({ __esModule: true, default: { put: jest.fn(() => Promise.resolve({ data: {} })) } }));
let mockUser = { id: "u1", name: "Test" };
let mockCompany = null;
jest.mock("@/context/AuthContext", () => ({ useAuth: () => ({ user: mockUser }) }));
jest.mock("@/context/TenantConfigContext", () => ({ useTenantConfig: () => ({ uiSkin: mockCompany }) }));

global.IS_REACT_ACT_ENVIRONMENT = true;
let host, root;
const mount = async (el) => { host = document.createElement("div"); document.body.appendChild(host); root = createRoot(host); await act(async () => { root.render(el); }); };
const click = async (el) => { await act(async () => { el.dispatchEvent(new MouseEvent("click", { bubbles: true })); }); };
const opt = (v) => host.querySelector(`[data-testid="skin-${v}"]`);
const shown = () => document.documentElement.getAttribute("data-skin");
afterEach(() => {
  if (root) { act(() => root.unmount()); host.remove(); root = undefined; }
  window.localStorage.clear(); api.put.mockClear(); _resetSkinsForTests();
  mockUser = { id: "u1", name: "Test" }; mockCompany = null;
});

test("with no choices anywhere the screen shows Pebble", async () => {
  await mount(<><SkinSync /><SkinSwitch /></>);
  expect(shown()).toBe("pebble");
  expect(opt("company").getAttribute("aria-checked")).toBe("true");
});

test("the company's look shows until the person picks their own, and following the company again brings it back", async () => {
  mockCompany = "heritage";
  await mount(<><SkinSync /><SkinSwitch /></>);
  expect(shown()).toBe("heritage");
  expect(opt("company").textContent).toContain("Heritage");
  await click(opt("midnight"));
  expect(shown()).toBe("midnight");
  expect(document.documentElement.getAttribute("data-skin-mode")).toBe("dark");
  expect(window.localStorage.getItem("madio.skin")).toBe("midnight");
  expect(api.put).toHaveBeenCalledWith("/me/preferences", { skin: "midnight" });
  await act(async () => { adoptCompanySkin("sage"); });              // an admin changes the company look
  expect(shown()).toBe("midnight");                                   // the person's own pick still wins
  await click(opt("company"));
  expect(api.put).toHaveBeenLastCalledWith("/me/preferences", { skin: null });
  expect(shown()).toBe("sage");
  expect(document.documentElement.getAttribute("data-skin-mode")).toBe("light");
});

test("the look saved on the account wins once the profile loads", async () => {
  mockUser = { id: "u1", ui_prefs: { skin: "pebble-night" } };
  mockCompany = "classic";
  await mount(<SkinSync />);
  expect(shown()).toBe("pebble-night");
});
