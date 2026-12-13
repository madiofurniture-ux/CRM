import React, { act } from "react";
import { createRoot } from "react-dom/client";
import TeamCredit from "./TeamCredit";

const STAFF = [
  { id: "u-ann", name: "Ann Rao" }, { id: "u-bo", name: "Bo" }, { id: "u-cy", name: "Cy Das" },
  { id: "u-desk", name: "Front Desk", shared_login: true },
];
jest.mock("@/components/StaffPicker", () => ({
  __esModule: true,
  loadStaff: () => Promise.resolve(STAFF),
  // A picker stub: a button per person, so a test can "pick" one.
  default: ({ onChange, testId }) => (
    <div data-testid={testId}>
      {STAFF.map((u) => <button key={u.id} type="button" data-testid={`${testId}-${u.id}`} onClick={() => onChange(u.name, u)}>{u.name}</button>)}
    </div>
  ),
}));
global.IS_REACT_ACT_ENVIRONMENT = true;

let root, host;
afterEach(() => {
  if (root) act(() => root.unmount());
  root = null; document.body.innerHTML = "";
});
const $ = (sel) => document.querySelector(sel);

async function mount(props) {
  host = document.createElement("div");
  document.body.appendChild(host);
  root = createRoot(host);
  await act(async () => { root.render(<TeamCredit {...props} />); });
}

test("shares credit with a second person, the owner keeping the rest", async () => {
  const onChange = jest.fn();
  await mount({ ownerName: "Ann Rao", value: [], onChange, testId: "tc" });
  await act(async () => { $("[data-testid='tc-add']").click(); });
  await act(async () => { $("[data-testid='tc-person-new-u-bo']").click(); });
  expect(onChange).toHaveBeenLastCalledWith([{ id: "u-ann", name: "Ann Rao", pct: 50 }, { id: "u-bo", name: "Bo", pct: 50 }]);
});

test("shows the owner's share and warns when nothing is left", async () => {
  await mount({ ownerName: "Ann Rao", value: [{ id: "u-ann", name: "Ann Rao", pct: 60 }, { id: "u-bo", name: "Bo", pct: 40 }],
                onChange: jest.fn(), testId: "tc" });
  expect($("[data-testid='tc-owner-share']").textContent).toContain("Ann Rao keeps 60%");
  act(() => root.unmount()); root = null; document.body.innerHTML = "";
  await mount({ ownerName: "Ann Rao", value: [{ id: "u-ann", name: "Ann Rao", pct: 0 }, { id: "u-bo", name: "Bo", pct: 100 }],
                onChange: jest.fn(), testId: "tc" });
  expect($("[data-testid='tc-owner-share']").textContent).toContain("leave nothing for Ann Rao");
});

test("removing the last other person clears the sharing", async () => {
  const onChange = jest.fn();
  await mount({ ownerName: "Ann Rao", value: [{ id: "u-ann", name: "Ann Rao", pct: 50 }, { id: "u-bo", name: "Bo", pct: 50 }],
                onChange, testId: "tc" });
  await act(async () => { $("[data-testid='tc-remove-0']").click(); });
  expect(onChange).toHaveBeenLastCalledWith([]);
});

test("hidden until someone is handling it; an unlinked owner only shows the stored sharing", async () => {
  await mount({ ownerName: "", value: [], onChange: jest.fn(), testId: "tc" });
  expect($("[data-testid='tc']")).toBeNull();
  act(() => root.unmount()); root = null; document.body.innerHTML = "";
  await mount({ ownerName: "Rooth/Gk", value: [{ id: "u-ann", name: "Ann Rao", pct: 50 }, { id: "u-bo", name: "Bo", pct: 50 }],
                onChange: jest.fn(), testId: "tc" });
  expect($("[data-testid='tc-unlinked']").textContent).toContain("Bo (50%)");
  expect($("[data-testid='tc-add']")).toBeNull();
});
