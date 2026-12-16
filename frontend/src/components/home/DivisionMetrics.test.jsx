import React, { act } from "react";
import { createRoot } from "react-dom/client";
import api from "@/lib/api";
import DivisionMetrics from "./DivisionMetrics";

jest.mock("@/lib/api", () => ({ __esModule: true, default: { get: jest.fn() } }));

const row = (w, l, q, qv, s, sv) => ({ walkins: w, leads: l, quotes: q, quote_value: qv, sales: s, sale_value: sv });
const DATA = {
  periods: [{ key: "week", label: "This week" }, { key: "month", label: "This month" }, { key: "fy", label: "FY 2026-27 to date" }],
  divisions: ["Furniture", "MAP", "D&W"],
  table: {
    week: { Furniture: row(3, 2, 1, 100000, 1, 200000), MAP: row(1, 0, 0, 0, 0, 0), "D&W": row(0, 0, 0, 0, 0, 0), Total: row(4, 2, 1, 100000, 1, 200000) },
    month: { Furniture: row(9, 6, 4, 400000, 2, 300000), MAP: row(2, 1, 1, 50000, 0, 0), "D&W": row(1, 1, 1, 70000, 1, 70000), Total: row(12, 8, 6, 520000, 3, 370000) },
    fy: { Furniture: row(90, 60, 40, 4000000, 20, 3000000), MAP: row(20, 10, 10, 500000, 4, 200000), "D&W": row(10, 10, 10, 700000, 5, 600000), Total: row(120, 80, 60, 5200000, 29, 3800000) },
  },
  monthly: [{ month: "2026-12", Furniture: row(9, 6, 4, 400000, 2, 300000), MAP: row(2, 1, 1, 50000, 0, 0), "D&W": row(1, 1, 1, 70000, 1, 70000), Total: row(12, 8, 6, 520000, 3, 370000) }],
};

let host;
let root;
beforeEach(() => {
  globalThis.IS_REACT_ACT_ENVIRONMENT = true;
  api.get.mockResolvedValue({ data: DATA });
  host = document.createElement("div");
  document.body.appendChild(host);
  root = createRoot(host);
});
afterEach(() => { act(() => root.unmount()); host.remove(); });

const q = (id) => host.querySelector(`[data-testid="${id}"]`);

test("shows the four counts for this month and switches period", async () => {
  await act(async () => { root.render(<DivisionMetrics />); });
  expect(api.get).toHaveBeenCalledWith("/analytics/division-metrics", { skipCache: true });
  expect(q("metrics-total-walkins").textContent).toBe("12");
  expect(q("metrics-total-sales").textContent).toBe("3");
  await act(async () => { q("metrics-period-fy").click(); });
  expect(q("metrics-total-walkins").textContent).toBe("120");
  expect(host.textContent).toContain("Architectural Plasters");
  await act(async () => { q("metrics-months-toggle").click(); });
  expect(q("metrics-monthly")).not.toBeNull();
});
