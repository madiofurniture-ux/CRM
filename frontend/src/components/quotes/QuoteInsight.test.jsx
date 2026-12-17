import React, { act } from "react";
import { createRoot } from "react-dom/client";
import QuoteInsight from "./QuoteInsight";

global.IS_REACT_ACT_ENVIRONMENT = true;

const mount = async (props) => {
  const host = document.createElement("div");
  document.body.appendChild(host);
  const root = createRoot(host);
  await act(async () => { root.render(<QuoteInsight {...props} />); });
  return { host, done: () => { act(() => root.unmount()); host.remove(); } };
};

test("shows health, the next step, the stage tip and the checklist", async () => {
  const { host, done } = await mount({
    health: { level: "Fair", days_quiet: 9, reasons: ["No contact for 9 days"] },
    nextStep: { text: "Call the customer today, it has been 9 days.", tip: "Call within two days." },
    readiness: [{ id: "customer", label: "Customer record linked", done: true },
                { id: "gstin", label: "Customer GSTIN", done: false, hint: "Add the buyer's GSTIN" }],
  });
  expect(host.querySelector("[data-testid=quote-health]").textContent).toContain("Fair");
  expect(host.querySelector("[data-testid=quote-next-step]").textContent).toContain("9 days");
  expect(host.querySelector("[data-testid=quote-stage-tip]")).not.toBeNull();
  expect(host.querySelector("[data-testid=quote-readiness]").textContent).toContain("1 of 2");
  expect(host.querySelector("[data-testid=ready-gstin]").textContent).toContain("Add the buyer's GSTIN");
  done();
});

test("renders nothing for a closed quotation with no next step", async () => {
  const { host, done } = await mount({ health: null, nextStep: { text: "", tip: "" }, readiness: null });
  expect(host.querySelector("[data-testid=quote-insight]")).toBeNull();
  done();
});
