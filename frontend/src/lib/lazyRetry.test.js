import { importWithRetry } from "./lazyRetry";

test("a screen that fails to download once loads on the next try", async () => {
  let calls = 0;
  const factory = () => {
    calls += 1;
    return calls < 3 ? Promise.reject(new Error("Loading chunk 4506 failed.")) : Promise.resolve({ default: "Page" });
  };
  await expect(importWithRetry(factory, [0, 0, 0])).resolves.toEqual({ default: "Page" });
  expect(calls).toBe(3);
});

test("gives up after the last try and passes the error on", async () => {
  let calls = 0;
  const factory = () => {
    calls += 1;
    return Promise.reject(new Error("Loading chunk 4506 failed."));
  };
  await expect(importWithRetry(factory, [0, 0])).rejects.toThrow("Loading chunk 4506 failed.");
  expect(calls).toBe(3);
});

test("finds the file that failed in a webpack chunk error", () => {
  const { failedChunkUrl } = require("./lazyRetry");
  expect(failedChunkUrl({ request: "https://crm.madio.in/static/js/1.a.chunk.js" })).toBe("https://crm.madio.in/static/js/1.a.chunk.js");
  expect(failedChunkUrl(new Error("Loading chunk 4506 failed.\n(error: https://crm.madio.in/static/js/4506.723aeea8.chunk.js)")))
    .toBe("https://crm.madio.in/static/js/4506.723aeea8.chunk.js");
  expect(failedChunkUrl(new Error("something else"))).toBe("");
});

test("asks the server again (bypassing the browser cache) before retrying", async () => {
  const calls = [];
  global.fetch = jest.fn((url, opts) => { calls.push([url, opts.cache]); return Promise.resolve({ ok: true }); });
  let n = 0;
  const err = Object.assign(new Error("Loading chunk 4506 failed."), { request: `${window.location.origin}/static/js/4506.x.chunk.js` });
  const factory = () => (++n < 2 ? Promise.reject(err) : Promise.resolve({ default: "Page" }));
  await importWithRetry(factory, [0]);
  expect(calls).toEqual([[`${window.location.origin}/static/js/4506.x.chunk.js`, "reload"]]);
  delete global.fetch;
});
