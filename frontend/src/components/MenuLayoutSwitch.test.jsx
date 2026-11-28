import React, { act } from "react";
import { createRoot } from "react-dom/client";
import MenuLayoutSwitch, { MenuLayoutSync } from "./MenuLayoutSwitch";
import { _resetMenuLayoutForTests, getMenuLayout, shellFor } from "@/lib/menuLayout";
import api from "@/lib/api";

jest.mock("@/lib/api", () => ({ __esModule: true, default: { put: jest.fn(() => Promise.resolve({ data: {} })) } }));
let mockUser = { id: "u1", name: "Test" };
jest.mock("@/context/AuthContext", () => ({ useAuth: () => ({ user: mockUser }) }));

global.IS_REACT_ACT_ENVIRONMENT = true;
let host, root;
const mount = async (el) => { host = document.createElement("div"); document.body.appendChild(host); root = createRoot(host); await act(async () => { root.render(el); }); };
const click = async (el) => { await act(async () => { el.dispatchEvent(new MouseEvent("click", { bubbles: true })); }); };
const pick = (v) => host.querySelector(`[data-testid="menu-layout-${v}"]`);
afterEach(() => {
  if (root) { act(() => root.unmount()); host.remove(); root = undefined; }
  window.localStorage.clear(); api.put.mockClear(); _resetMenuLayoutForTests(); mockUser = { id: "u1", name: "Test" };
});

test("top tabs are the default and each choice maps to its shell", () => {
  expect(getMenuLayout()).toBe("top");
  expect(shellFor("top")).toBe("lightning");
  expect(shellFor("left")).toBe("modern");
});

test("switching changes the layout at once, keeps a browser copy and saves it on the account", async () => {
  const onDone = jest.fn();
  await mount(<MenuLayoutSwitch onDone={onDone} />);
  expect(pick("top").getAttribute("aria-checked")).toBe("true");
  await click(pick("left"));
  expect(getMenuLayout()).toBe("left");
  expect(pick("left").getAttribute("aria-checked")).toBe("true");
  expect(window.localStorage.getItem("madio.menuLayout")).toBe("left");
  expect(api.put).toHaveBeenCalledWith("/me/preferences", { menu_layout: "left" });
  expect(onDone).toHaveBeenCalled();
});

test("the account's saved choice wins once the profile loads; an account with none gets the default", async () => {
  mockUser = { id: "u1", ui_prefs: { menu_layout: "left" } };
  await mount(<MenuLayoutSync />);
  expect(getMenuLayout()).toBe("left");
  act(() => root.unmount()); host.remove(); root = undefined;
  mockUser = { id: "u2" };                                     // someone else signs in on this browser
  await mount(<MenuLayoutSync />);
  expect(getMenuLayout()).toBe("top");
  expect(api.put).not.toHaveBeenCalled();                      // reading never writes
});

test("a baseplate build keeps its own layout whatever the choice", () => {
  jest.isolateModules(() => {
    const prev = process.env.REACT_APP_UI_THEME;
    process.env.REACT_APP_UI_THEME = "baseplate";
    const m = require("@/lib/menuLayout");
    expect(m.MENU_SWITCHABLE).toBe(false);
    expect(m.shellFor("left")).toBe("baseplate");
    expect(m.shellFor("top")).toBe("baseplate");
    if (prev === undefined) delete process.env.REACT_APP_UI_THEME; else process.env.REACT_APP_UI_THEME = prev;
  });
});
