import React, { act } from "react";
import { createRoot } from "react-dom/client";
import AssetsCard from "./AssetsCard";
import api from "@/lib/api";

jest.mock("@/lib/api", () => ({ __esModule: true, default: { get: jest.fn() } }));
jest.mock("@/components/record/RecordPage", () => ({
  RelatedCard: ({ title, count, children, testid }) => <div data-testid={testid}>{title} ({count}){children}</div>,
}));
global.IS_REACT_ACT_ENVIRONMENT = true;

let root, el;
beforeEach(() => { el = document.createElement("div"); document.body.appendChild(el); root = createRoot(el); jest.clearAllMocks(); });
afterEach(() => { act(() => root.unmount()); el.remove(); });
const flush = () => act(async () => { await Promise.resolve(); await Promise.resolve(); });

test("lists the project's installed items with their tickets", async () => {
  api.get.mockResolvedValue({ data: [
    { id: "a1", label: "ZZ Window #1 (Living)", installed_on: "2026-12-10", tickets: 2 },
    { id: "a2", label: "ZZ Door", installed_on: "", tickets: 0 },
  ] });
  await act(async () => root.render(<AssetsCard projectId="P1" testid="pa" />));
  await flush();
  expect(api.get).toHaveBeenCalledWith("/projects/P1/assets", { skipCache: true });
  expect(el.textContent).toContain("Installed items (2)");
  const rows = el.querySelectorAll("[data-testid=pa-row]");
  expect(rows).toHaveLength(2);
  expect(rows[0].textContent).toContain("2 tickets");
});

test("an empty project says when items are recorded", async () => {
  api.get.mockResolvedValue({ data: [] });
  await act(async () => root.render(<AssetsCard projectId="P1" testid="pa" />));
  await flush();
  expect(el.textContent).toContain("Installation (or Application) is ticked");
});
