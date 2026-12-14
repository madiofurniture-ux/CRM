import api from "@/lib/api";
import { _resetListCaps, capsFor, getSnapshot, listName, noteListAnswer } from "@/lib/listCap";

const cut = (limit = 3000) => ({ headers: { "x-list-truncated": "true", "x-list-limit": String(limit) } });
const whole = { headers: {} };

beforeEach(() => { window.history.pushState({}, "", "/leads"); _resetListCaps(); });

test("a cut answer is noted for the screen it came in on, and a whole answer for the same list clears it", () => {
  noteListAnswer("/leads", cut());
  expect(capsFor("/leads")).toEqual([{ key: "leads", name: "leads", limit: 3000 }]);
  expect(capsFor("/quotes")).toEqual([]);
  noteListAnswer("/leads", whole);
  expect(capsFor("/leads")).toEqual([]);
});

test("another address answering in full leaves the cut list noted", () => {
  noteListAnswer("/leads", cut());
  noteListAnswer("/leads?lite=1", whole);
  noteListAnswer("/search?q=ravi", whole);
  expect(capsFor("/leads").map((c) => c.name)).toEqual(["leads"]);
});

test("notes from a screen the person has left are dropped", () => {
  noteListAnswer("/leads", cut());
  window.history.pushState({}, "", "/quotes");
  noteListAnswer("/quotes", cut(3000));
  expect(getSnapshot().map((c) => c.route)).toEqual(["/quotes"]);
  expect(capsFor("/quotes")[0].name).toBe("quotations");
});

test("lists are named as on screen, anything else by its address", () => {
  expect(listName("visitors")).toBe("walk-ins");
  expect(listName("/inventory?x=1")).toBe("stock items");
  expect(listName("dw-openings")).toBe("dw openings");
});

test("headers read through axios's own header object count too", () => {
  noteListAnswer("/customers", { headers: { get: (n) => ({ "X-List-Truncated": "true", "X-List-Limit": "5000" }[n]) } });
  expect(capsFor("/leads")).toEqual([{ key: "customers", name: "customers", limit: 5000 }]);
});

test("api.get notes a cut answer, fresh and again from its cache", async () => {
  api.defaults.adapter = (config) => Promise.resolve({
    data: [1, 2], status: 200, statusText: "OK", config,
    headers: config.url === "/leads" ? { "x-list-truncated": "true", "x-list-limit": "3000" } : {},
  });
  try {
    await api.post("/clear");
    await api.get("/leads");
    expect(capsFor("/leads")).toHaveLength(1);
    _resetListCaps();
    await api.get("/leads");                      // served from the cache: still noted
    expect(capsFor("/leads")).toHaveLength(1);
    await api.get("/quotes");
    expect(capsFor("/leads").map((c) => c.name)).toEqual(["leads"]);
  } finally {
    delete api.defaults.adapter;
  }
});
