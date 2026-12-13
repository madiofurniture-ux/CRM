import React, { act } from "react";
import { createRoot } from "react-dom/client";
import { CleanupReport } from "./StaffNamesCleanup";

jest.mock("@/lib/api", () => ({ __esModule: true, default: { get: jest.fn(), post: jest.fn() } }));
jest.mock("@/components/Topbar", () => ({ __esModule: true, default: () => null }));
global.IS_REACT_ACT_ENVIRONMENT = true;

test("the trial run shows counts per record kind, the changes and the switched-off accounts", () => {
  const host = document.createElement("div");
  document.body.appendChild(host);
  const root = createRoot(host);
  const report = {
    applied: false, total: 5, payouts: 1, accounts: ["Old Hand"], unknown: [{ where: "leads", typed: "Zed", count: 2 }],
    collections: {
      visitors: { count: 3, changes: [{ typed: "G.K", to: "Ganesh Kumar", count: 3 }] },
      leads: { count: 2, changes: [{ typed: "Rooth/Gk", to: "Rooth (shared)", count: 2 }] },
    },
  };
  act(() => root.render(<CleanupReport report={report} />));
  expect(host.querySelector('[data-testid="count-visitors"]').textContent).toBe("3");
  expect(host.querySelector('[data-testid="count-total"]').textContent).toBe("5");
  expect(host.textContent).toContain("Will make 1 switched-off account(s)");
  expect(host.textContent).toContain("Old Hand");
  expect(host.textContent).toContain("Rooth (shared)");
  expect(host.textContent).toContain("Zed");
  act(() => root.unmount());
});
