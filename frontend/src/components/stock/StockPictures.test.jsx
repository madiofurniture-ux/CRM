import React, { act } from "react";
import { createRoot } from "react-dom/client";
import StockPictures from "./StockPictures";
import api from "@/lib/api";
import { shrinkForUpload } from "@/lib/image";

jest.mock("@/lib/api", () => ({ __esModule: true, default: { get: jest.fn(), post: jest.fn(), put: jest.fn(), delete: jest.fn() },
  formatApiError: (d) => (typeof d === "string" ? d : "") }));
jest.mock("@/lib/image", () => ({ shrinkForUpload: jest.fn() }));
jest.mock("sonner", () => ({ toast: { success: jest.fn(), error: jest.fn(), warning: jest.fn() } }));
global.IS_REACT_ACT_ENVIRONMENT = true;

let root;
afterEach(() => { if (root) act(() => root.unmount()); document.body.innerHTML = ""; root = undefined; jest.clearAllMocks(); });
const $ = (sel) => document.querySelector(sel);

async function mount(props = {}) {
  api.get.mockResolvedValue({ data: { images: [], max: 8, sizes: [] } });
  const host = document.createElement("div");
  document.body.appendChild(host);
  root = createRoot(host);
  await act(async () => { root.render(<StockPictures itemId="i1" canEdit {...props} />); });
  await act(async () => {});
}

test("Take photo opens the back camera and sends the picture made small on the phone", async () => {
  shrinkForUpload.mockImplementation(async () => new File(["s"], "small.jpg", { type: "image/jpeg" }));
  api.post.mockResolvedValue({ data: { images: ["data:image/jpeg;base64,AA"], added: 1, picture_count: 1 } });
  await mount();
  const cam = $("[data-testid=pictures-camera]");
  expect(cam.getAttribute("capture")).toBe("environment");
  expect(cam.getAttribute("accept")).toBe("image/*");

  const big = new File(["x".repeat(2000)], "IMG_1.jpg", { type: "image/jpeg" });
  Object.defineProperty(cam, "files", { value: [big] });
  await act(async () => { cam.dispatchEvent(new Event("change", { bubbles: true })); });
  await act(async () => {});

  expect(shrinkForUpload).toHaveBeenCalledWith(big);
  const [url, fd] = api.post.mock.calls[0];
  expect(url).toBe("/inventory/i1/pictures");
  expect(fd.getAll("files")[0].name).toBe("small.jpg");
  expect(fd.get("clean")).toBe("true");
  expect($("[data-testid=picture-0]")).not.toBeNull();
});

test("no camera or upload tiles for someone who can't edit stock", async () => {
  await mount({ canEdit: false });
  expect($("[data-testid=pictures-camera]")).toBeNull();
  expect($("[data-testid=pictures-add]")).toBeNull();
});
