import React, { act } from "react";
import { createRoot } from "react-dom/client";
import { DivisionPacks } from "./Flows";
import api from "@/lib/api";
import { toast } from "sonner";

jest.mock("@/lib/api", () => ({ __esModule: true, default: { get: jest.fn(), post: jest.fn() },
  formatApiError: (d) => (typeof d === "string" ? d : "") }));
jest.mock("sonner", () => ({ toast: { success: jest.fn(), error: jest.fn() } }));
jest.mock("@/components/Topbar", () => ({ __esModule: true, default: () => null }));
jest.mock("@/components/ApprovalProcesses", () => ({ __esModule: true, default: () => null }));
global.IS_REACT_ACT_ENVIRONMENT = true;

const PACKS = [
  { id: "map", division: "MAP", division_name: "Madio Architectural Plasters", summary: "Site visit and sample.",
    flows: [{ key: "a", name: "Plasters: book a site visit and sample", entity: "lead", added: false },
            { key: "b", name: "Plasters: book the applicator", entity: "sale", added: true }] },
  { id: "dw", division: "D&W", division_name: "Doors & Windows", summary: "Measure first.",
    flows: [{ key: "c", name: "Doors & Windows: book a site measurement", entity: "lead", added: true }] },
];

let root;
afterEach(() => { if (root) act(() => root.unmount()); document.body.innerHTML = ""; root = undefined; jest.clearAllMocks(); });

const mount = async (onAdded = jest.fn()) => {
  api.get.mockResolvedValue({ data: PACKS });
  const div = document.createElement("div"); document.body.appendChild(div);
  root = createRoot(div);
  await act(async () => root.render(<DivisionPacks onAdded={onAdded} />));
  return onAdded;
};

test("lists each division's pack and what is already added", async () => {
  await mount();
  const map = document.querySelector('[data-testid="pack-map"]');
  expect(map.textContent).toContain("Madio Architectural Plasters");
  expect(map.textContent).toContain("Added");
  expect(document.querySelector('[data-testid="pack-add-map"]').textContent).toBe("Add 1 flow, switched off");
  const dw = document.querySelector('[data-testid="pack-add-dw"]');
  expect(dw.textContent).toBe("All added");
  expect(dw.disabled).toBe(true);
});

test("adding a pack says the flows are off and reloads the flows", async () => {
  api.post.mockResolvedValue({ data: { added: [{ id: "f1" }], skipped: [] } });
  const onAdded = await mount();
  await act(async () => document.querySelector('[data-testid="pack-add-map"]').click());
  expect(api.post).toHaveBeenCalledWith("/flows/packs/map/install");
  expect(toast.success.mock.calls[0][0]).toContain("switched off");
  expect(onAdded).toHaveBeenCalled();
});
