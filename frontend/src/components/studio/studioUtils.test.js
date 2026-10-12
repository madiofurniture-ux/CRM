import { errText, isConflict, variantText, money, requestId, readLocal } from "./studioUtils";

test("errText reads text, {message}, validation lists, and a dropped connection", () => {
  expect(errText({ response: { data: { detail: "Nope" } } })).toBe("Nope");
  expect(errText({ response: { data: { detail: { message: "Final" } } } })).toBe("Final");
  expect(errText({ response: { data: { detail: [{ msg: "bad" }] } } })).toBe("bad");
  expect(errText({})).toMatch(/Can't reach the server/);
  expect(errText({ response: { status: 500, data: {} } }, "fallback")).toBe("fallback");
});

test("conflict, variant text and money formatting", () => {
  expect(isConflict({ response: { status: 409 } })).toBe(true);
  expect(isConflict({ response: { status: 400 } })).toBe(false);
  expect(variantText({ finish: "Matt", colour: "", material: "Oak" })).toBe("Matt · Oak");
  expect(money(109200)).toBe("₹1,09,200");
  expect(money(undefined)).toBe("");
});

test("request ids are unique and local storage failures are survivable", () => {
  expect(requestId()).not.toBe(requestId());
  const spy = jest.spyOn(Storage.prototype, "getItem").mockImplementation(() => { throw new Error("blocked"); });
  expect(readLocal("x", ["fallback"])).toEqual(["fallback"]);
  spy.mockRestore();
});
