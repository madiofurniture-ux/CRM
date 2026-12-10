import React, { act } from "react";
import { createRoot } from "react-dom/client";
import OpportunitiesCard from "./OpportunitiesCard";
import api from "@/lib/api";

let mockCan = true;
jest.mock("@/lib/api", () => ({ __esModule: true, default: { get: jest.fn() } }));
jest.mock("react-router-dom", () => ({ Link: ({ to, children, ...p }) => <a href={to} {...p}>{children}</a> }), { virtual: true });
jest.mock("@/context/AuthContext", () => ({ useAuth: () => ({ canDo: () => mockCan }) }));
jest.mock("@/components/StageBadge", () => ({ __esModule: true, default: ({ stage }) => <span data-testid="stage">{stage}</span> }));
jest.mock("@/components/record/RecordPage", () => ({
  RelatedCard: ({ title, count, children, testid }) => <div data-testid={testid}>{title} ({count}){children}</div>,
}));
global.IS_REACT_ACT_ENVIRONMENT = true;

const DEALS = [
  { id: "o2", division: "MAP", division_key: "map", status: "Won", stage: "Adv Received", value: 90000, closed_at: "2026-12-05",
    primary_quote_id: "q9", primary_quote_no: "AF-2612-009", quote_count: 1, owner: "ZZ Rep" },
  { id: "o1", division: "Furniture", division_key: "furniture", status: "Open", stage: "Negotiation", value: 250000,
    expected_close: "2026-12-31", primary_quote_id: "q2", primary_quote_no: "AF-2612-002", quote_count: 3, owner: "ZZ Rep" },
];

let root, el;
beforeEach(() => { el = document.createElement("div"); document.body.appendChild(el); root = createRoot(el); jest.clearAllMocks(); mockCan = true; });
afterEach(() => { act(() => root.unmount()); el.remove(); });
const flush = () => act(async () => { await Promise.resolve(); await Promise.resolve(); });

test("one row per division with stage, value and the primary quotation", async () => {
  api.get.mockResolvedValue({ data: DEALS });
  await act(async () => root.render(<OpportunitiesCard leadId="L1" testid="oc" />));
  await flush();
  expect(api.get).toHaveBeenCalledWith("/opportunities?lead_id=L1", { skipCache: true });
  expect(el.textContent).toContain("Opportunities (2)");
  const rows = [...el.querySelectorAll("li")].map((li) => li.getAttribute("data-testid"));
  expect(rows).toEqual(["oc-furniture", "oc-map"]);                     // sorted by division
  const furn = el.querySelector("[data-testid=oc-furniture-quote]");
  expect(furn.getAttribute("href")).toBe("/quotes/q2");
  expect(furn.textContent).toBe("AF-2612-002 +2");                      // two more options on that deal
  const stages = [...el.querySelectorAll("[data-testid=stage]")].map((s) => s.textContent);
  expect(stages).toEqual(["Negotiation", "Won"]);                        // a closed deal shows its outcome
});

test("an empty lead says how a deal starts, and no grant shows nothing", async () => {
  api.get.mockResolvedValue({ data: [] });
  await act(async () => root.render(<OpportunitiesCard leadId="L1" testid="oc" />));
  await flush();
  expect(el.textContent).toContain("first quotation in a division");
  act(() => root.unmount());
  root = createRoot(el);
  mockCan = false;
  await act(async () => root.render(<OpportunitiesCard leadId="L1" testid="oc" />));
  expect(el.innerHTML).toBe("");
  expect(api.get).toHaveBeenCalledTimes(1);
});
