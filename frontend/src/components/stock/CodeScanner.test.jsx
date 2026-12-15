import React, { act } from "react";
import { createRoot } from "react-dom/client";
import CodeScanner from "./CodeScanner";

global.IS_REACT_ACT_ENVIRONMENT = true;

let root;
afterEach(() => { if (root) act(() => root.unmount()); document.body.innerHTML = ""; root = undefined; delete navigator.mediaDevices; });

function camera() {
  const track = { stop: jest.fn() };
  let resolve;
  const pending = new Promise((r) => { resolve = r; });
  Object.defineProperty(navigator, "mediaDevices", {
    configurable: true, value: { getUserMedia: jest.fn(() => pending) },
  });
  return { track, grant: () => resolve({ getTracks: () => [track] }) };
}

test("the camera is turned off when the scanner closes before the permission answer comes back", async () => {
  const { track, grant } = camera();
  const host = document.createElement("div");
  document.body.appendChild(host);
  root = createRoot(host);
  await act(async () => { root.render(<CodeScanner onCode={() => {}} onClose={() => {}} />); });
  act(() => root.unmount());
  root = undefined;
  await act(async () => { grant(); });
  expect(track.stop).toHaveBeenCalled();
});
