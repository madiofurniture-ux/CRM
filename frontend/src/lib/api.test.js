import api from "@/lib/api";

let calls;
const answer = (data, { fail = false, delay = 5 } = {}) => {
  api.defaults.adapter = (config) => new Promise((resolve, reject) => {
    calls.push(config.url);
    setTimeout(() => (fail ? reject(Object.assign(new Error("boom"), { config })) : resolve({ data: data(config.url), status: 200, statusText: "OK", headers: {}, config })), delay);
  });
};
beforeEach(async () => { calls = []; answer(() => ({})); await api.post("/clear"); });       // a write empties the cache
afterAll(() => { delete api.defaults.adapter; });

test("fifteen screens asking for the same thing at once make one request, and each gets its own copy", async () => {
  answer((u) => ({ list: [1, 2, 3], u }));
  const got = await Promise.all(Array.from({ length: 15 }, () => api.get("/notifications/templates")));
  expect(calls.filter((u) => u === "/notifications/templates")).toHaveLength(1);
  expect(got.every((r) => r.data.list.length === 3)).toBe(true);
  got[0].data.list.push(99);                                          // one caller changing its data...
  expect(got[1].data.list).toEqual([1, 2, 3]);                        // ...does not change anyone else's
  expect((await api.get("/notifications/templates")).data.list).toEqual([1, 2, 3]);    // nor the cache
  expect(calls).toHaveLength(2);                                      // (the 2 are the write's own call and the one read)
});

test("different addresses, a read with its own params, and skipCache are separate requests", async () => {
  answer((u) => ({ u }));
  await Promise.all([api.get("/a"), api.get("/b"), api.get("/c", { params: { x: 1 } }), api.get("/c", { params: { x: 2 } }), api.get("/d", { skipCache: true }), api.get("/d", { skipCache: true })]);
  expect(calls.filter((u) => u !== "/clear").sort()).toEqual(["/a", "/b", "/c", "/c", "/d", "/d"]);
});

test("a failed read fails every caller waiting on it and is asked for again next time", async () => {
  answer(() => ({}), { fail: true });
  const results = await Promise.allSettled([api.get("/e"), api.get("/e"), api.get("/e")]);
  expect(results.every((r) => r.status === "rejected")).toBe(true);
  expect(calls.filter((u) => u === "/e")).toHaveLength(1);
  answer((u) => ({ ok: true, u }));
  expect((await api.get("/e")).data.ok).toBe(true);
});

test("a read that was already on its way when something was saved is not kept as fresh", async () => {
  let version = 1;
  answer(() => ({ version }), { delay: 20 });
  const before = api.get("/f");                                       // on its way...
  version = 2;
  await api.post("/save", {});                                        // ...a save lands meanwhile
  await before;
  const after = await api.get("/f");                                  // the old answer was not cached
  expect(after.data.version).toBe(2);
});
