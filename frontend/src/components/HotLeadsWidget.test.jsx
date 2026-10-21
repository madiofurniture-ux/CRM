import React, { act } from "react";
import { createRoot } from "react-dom/client";
import HotLeadsWidget from "./HotLeadsWidget";
import LeadScoreBadge from "./LeadScoreBadge";
import api from "@/lib/api";

jest.mock("react-router-dom", () => ({ Link: ({ to, children, ...p }) => <a href={to} {...p}>{children}</a> }), { virtual: true });
jest.mock("@/components/ui/popover", () => ({
  Popover: ({ children }) => <>{children}</>, PopoverTrigger: ({ children }) => <>{children}</>, PopoverContent: () => null,
}));
jest.mock("@/lib/api", () => ({ __esModule: true, default: { get: jest.fn() }, formatApiError: () => "" }));
global.IS_REACT_ACT_ENVIRONMENT = true;

let root;
afterEach(() => { if (root) act(() => root.unmount()); document.body.innerHTML = ""; root = undefined; jest.clearAllMocks(); });
const mount = async (el) => { const host = document.createElement("div"); document.body.appendChild(host); root = createRoot(host); await act(async () => { root.render(el); }); };

test("home card lists the hottest leads with their next best action and grade counts", async () => {
  api.get.mockResolvedValue({ data: {
    counts: { Hot: 1, Warm: 2, Cool: 0, Cold: 3 },
    top: [{ id: "a", name: "Asha Rao", score: 82, grade: "Hot", assigned_to: "Ravi",
            next_action: { label: "Call back", urgent: true } }],
  } });
  await mount(<HotLeadsWidget />);
  const text = document.body.textContent;
  expect(api.get).toHaveBeenCalledWith("/leads/scores", { skipCache: true });
  expect(text).toContain("Asha Rao");
  expect(text).toContain("Call back · Ravi");
  expect(text).toContain("Cold 3");
});

test("score badge shows score and grade, and nothing without a score", async () => {
  await mount(<><LeadScoreBadge leadId="a" score={{ score: 55, grade: "Warm" }} /><LeadScoreBadge leadId="b" /></>);
  expect(document.querySelector('[data-testid="lead-score-a"]').textContent).toBe("55 · Warm");
  expect(document.querySelector('[data-testid="lead-score-b"]')).toBeNull();
});
