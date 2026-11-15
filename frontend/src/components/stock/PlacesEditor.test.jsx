import React, { act } from "react";
import { createRoot } from "react-dom/client";
import PlacesEditor, { stockPlaces, placesTotal } from "./PlacesEditor";

global.IS_REACT_ACT_ENVIRONMENT = true;

let root;
afterEach(() => { if (root) act(() => root.unmount()); document.body.innerHTML = ""; root = undefined; });
const $ = (sel) => document.querySelector(sel);
const mount = async (props) => {
  const host = document.createElement("div");
  document.body.appendChild(host);
  root = createRoot(host);
  await act(async () => { root.render(<PlacesEditor options={["Ground Floor", "1st Floor"]} {...props} />); });
};

test("an item is in its main place plus the pieces kept elsewhere", () => {
  const item = { qty: 6, location: "Warehouse", places: [{ location: "Ground Floor", qty: 2 }, { location: "1st Floor", qty: 2 }] };
  expect(stockPlaces(item)).toEqual([{ location: "Warehouse", qty: 2 }, { location: "Ground Floor", qty: 2 }, { location: "1st Floor", qty: 2 }]);
  expect(stockPlaces({ qty: 4, location: "Warehouse" })).toEqual([{ location: "Warehouse", qty: 4 }]);
  expect(stockPlaces({ ...item, qty: 4 }).map((p) => p.location)).toEqual(["Ground Floor", "1st Floor"]);
  expect(placesTotal(item.places)).toBe(4);
});

test("it says how many stay at the main place, and warns when the pieces add up to too many", async () => {
  const onChange = jest.fn();
  await mount({ location: "Warehouse", qty: 6, places: [{ location: "Ground Floor", qty: 2 }, { location: "1st Floor", qty: 2 }], onChange });
  expect($("[data-testid=places-summary]").textContent).toBe("2 at Warehouse, 4 elsewhere, 6 in all.");
  await act(async () => { root.unmount(); });
  await mount({ location: "Warehouse", qty: 3, places: [{ location: "Ground Floor", qty: 2 }, { location: "1st Floor", qty: 2 }], onChange });
  expect($("[data-testid=places-summary]").textContent).toBe("These add up to 4, but only 3 are in stock.");
});

test("a place is added, filled in and removed", async () => {
  const onChange = jest.fn();
  await mount({ location: "Warehouse", qty: 6, places: [], onChange });
  expect($("[data-testid=place-row-0]")).toBeNull();
  await act(async () => { $("[data-testid=places-add]").click(); });
  expect(onChange).toHaveBeenLastCalledWith([{ location: "", qty: 1 }]);
  await act(async () => { root.unmount(); });
  await mount({ location: "Warehouse", qty: 6, places: [{ location: "Ground Floor", qty: 2 }], onChange });
  await act(async () => { $("[aria-label='Remove place 1']").click(); });
  expect(onChange).toHaveBeenLastCalledWith([]);
});

test("a single piece cannot be split", async () => {
  await mount({ location: "Warehouse", qty: 1, places: [], onChange: jest.fn() });
  expect($("[data-testid=places-add]").disabled).toBe(true);
});
