import React, { act } from "react";
import { createRoot } from "react-dom/client";
import Deals, { columnTotals, weighted } from "./Deals";
import api from "@/lib/api";
import { toast } from "sonner";

// Deals board (docs/DEALS_BOARD.md): one card per deal, column totals, and a drag that saves through the deal's own route.
jest.mock("@/lib/api", () => ({ __esModule: true, default: { get: jest.fn(), post: jest.fn() },
  formatApiError: (d) => (typeof d === "string" ? d : "") }));
jest.mock("react-router-dom", () => ({ Link: ({ to, children }) => <a href={to}>{children}</a> }));
jest.mock("@/components/Topbar", () => () => null);
jest.mock("@/components/SectionTabs", () => () => null);
jest.mock("@/components/ColorKey", () => () => null);
jest.mock("@/components/LostReasonDialog", () => ({ useWhyLost: () => (save) => save({}) }));
jest.mock("@/hooks/useWorkflow", () => ({ __esModule: true, default: () => ({
  labels: ["Quoted", "Negotiation", "Won", "Lost"],
  probabilityOf: (s) => ({ Quoted: 40, Negotiation: 70, Won: 100, Lost: 0 }[s] ?? 0), stageOf: () => null }) }));
jest.mock("@/context/TenantConfigContext", () => ({ useTenantConfig: () => ({ divisions: [{ id: "d1", slug: "Furniture" }] }) }));
let mockCanEdit = true;
jest.mock("@/context/AuthContext", () => ({ useAuth: () => ({ canDo: () => mockCanEdit }) }));
jest.mock("sonner", () => ({ toast: { success: jest.fn(), error: jest.fn(), info: jest.fn() } }));
global.IS_REACT_ACT_ENVIRONMENT = true;

const DEALS = [
  { id: "o1", name: "ZZ Rao", division: "Furniture", stage: "Quoted", status: "Open", value: 100000, probability: null,
    owner: "Asha", quote_count: 3, primary_quote_id: "q1", expected_close: "2026-12-31" },
  { id: "o2", name: "ZZ Iyer", division: "Furniture", stage: "Quoted", status: "Open", value: 50000, probability: 90,
    owner: "Ravi", quote_count: 1, primary_quote_id: "q2" },
  { id: "o3", name: "ZZ Khan", division: "Furniture", stage: "Negotiation", status: "Open", value: 200000,
    owner: "Asha", quote_count: 1, primary_quote_id: "q3" },
];
let root;
beforeEach(() => {
  mockCanEdit = true;
  api.get.mockImplementation(() => Promise.resolve({ data: DEALS }));
  api.post.mockResolvedValue({ data: {} });
});
afterEach(() => { if (root) act(() => root.unmount()); document.body.innerHTML = ""; root = undefined; jest.clearAllMocks(); });
const $ = (s) => document.querySelector(s);
const mount = async () => {
  const host = document.createElement("div");
  document.body.appendChild(host);
  root = createRoot(host);
  await act(async () => { root.render(<Deals />); });
  await act(async () => {});
};

test("weighted value is value times probability", () => {
  expect(weighted(100000, 40)).toBe(40000);
  expect(columnTotals(DEALS.slice(0, 2), (d) => d.probability ?? 40)).toEqual({ count: 2, total: 150000, weighted: 85000 });
});

test("opens on the open deals, one card each, with each column's count, total and weighted total", async () => {
  await mount();
  expect(api.get).toHaveBeenCalledWith("/opportunities?status=Open");
  const board = $("[data-testid=deals-board]");
  expect(board.querySelectorAll("[data-testid^=deal-card-]").length).toBe(3);
  expect($("[data-testid=deals-count-Quoted]").textContent).toBe("2");
  expect($("[data-testid=deals-count-Negotiation]").textContent).toBe("1");
  // ₹1,00,000 at the stage's 40% plus ₹50,000 at the deal's own 90%.
  expect($("[data-testid=deals-weighted-Quoted]").textContent).toMatch(/85/);
  expect(board.querySelector("[data-testid=deal-quotes-o1]").textContent).toBe("3 quotations");
  expect(board.querySelector("[data-testid=deal-quotes-o2]")).toBeNull();
});

test("the owner filter narrows the board without asking the server again", async () => {
  await mount();
  const calls = api.get.mock.calls.length;
  await act(async () => {
    const sel = $("[data-testid=deals-owner]");
    sel.value = "Ravi";
    sel.dispatchEvent(new Event("change", { bubbles: true }));
  });
  expect($("[data-testid=deals-board]").querySelectorAll("[data-testid^=deal-card-]").length).toBe(1);
  expect(api.get.mock.calls.length).toBe(calls);
});

test("dragging a deal to another stage saves it through the deal's stage route", async () => {
  await mount();
  const board = $("[data-testid=deals-board]");
  await act(async () => { board.querySelector("[data-testid=deal-card-o1]").dispatchEvent(new Event("dragstart", { bubbles: true })); });
  await act(async () => { $("[data-testid=deals-col-Negotiation]").dispatchEvent(new Event("drop", { bubbles: true })); });
  expect(api.post).toHaveBeenCalledWith("/opportunities/o1/stage", { stage: "Negotiation" });
});

test("without the edit grant a card can't be dragged", async () => {
  mockCanEdit = false;
  await mount();
  const card = $("[data-testid=deals-board]").querySelector("[data-testid=deal-card-o1]");
  expect(card.getAttribute("draggable")).toBe("false");
  await act(async () => { card.dispatchEvent(new Event("dragstart", { bubbles: true })); });
  await act(async () => { $("[data-testid=deals-col-Negotiation]").dispatchEvent(new Event("drop", { bubbles: true })); });
  expect(api.post).not.toHaveBeenCalled();
});

test("an empty board says where leads without a quotation are", async () => {
  api.get.mockImplementation(() => Promise.resolve({ data: [] }));
  await mount();
  expect(document.body.textContent).toContain("Leads without a quotation stay on the Leads board");
});

test("when another open quotation keeps the deal open, the move says so instead of claiming the deal moved", async () => {
  api.post.mockResolvedValue({ data: { opportunity: { id: "o1", status: "Open", stage: "Quoted" } } });
  await mount();
  const board = $("[data-testid=deals-board]");
  await act(async () => { board.querySelector("[data-testid=deal-card-o1]").dispatchEvent(new Event("dragstart", { bubbles: true })); });
  await act(async () => { $("[data-testid=deals-col-Lost]").dispatchEvent(new Event("drop", { bubbles: true })); });
  expect(toast.success).not.toHaveBeenCalled();
  expect(toast.info.mock.calls[0][0]).toMatch(/another open quotation keeps the deal open at Quoted/);
});

test("each open deal shows its days in stage, late ones are marked and can be shown alone", async () => {
  const timed = [
    { ...DEALS[0], days_in_stage: 12, expected_days: 7, over_by: 5, stage_since: "2026-12-04" },
    { ...DEALS[1], days_in_stage: 2, expected_days: 7, over_by: 0, stage_since: "2026-12-14" },
    DEALS[2],
  ];
  api.get.mockImplementation(() => Promise.resolve({ data: timed }));
  await mount();
  expect($("[data-testid=deal-age-o1]").textContent).toContain("5d over");
  expect($("[data-testid=deal-age-o2]").textContent).toContain("2d in stage");
  expect($("[data-testid=deal-age-o3]")).toBeNull();
  expect($("[data-testid=deals-late-Quoted]").textContent).toBe("1 over time");
  expect($("[data-testid=deals-over-only]").textContent).toContain("(1)");
  await act(async () => { $("[data-testid=deals-over-only]").click(); });
  expect($("[data-testid=deals-board]").querySelectorAll("[data-testid^=deal-card-]").length).toBe(1);
});
