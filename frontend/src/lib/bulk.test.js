import { chunks, resultLine, runBulk, keepVisible } from "./bulk";

test("a big selection goes in turns of 200 as one batch", async () => {
  const ids = Array.from({ length: 450 }, (_, i) => `L${i}`);
  expect(chunks(ids).map((c) => c.length)).toEqual([200, 200, 50]);
  const calls = [];
  const post = async (body) => {
    calls.push(body);
    return { batch_id: "b1", done: body.ids.slice(1).map((id) => ({ id })), skipped: [{ id: body.ids[0], name: "", reason: "Already set" }],
      held_messages: [] };
  };
  const seen = [];
  const res = await runBulk(post, ids, "owner", "u2", (d, all) => seen.push([d, all]));
  expect(calls.map((c) => [c.ids.length, c.batch_id])).toEqual([[200, undefined], [200, "b1"], [50, "b1"]]);
  expect(res.done_count).toBe(447);
  expect(res.skipped_count).toBe(3);
  expect(seen).toEqual([[200, 450], [400, 450], [450, 450]]);
  expect(resultLine(res, "leads")).toBe("447 changed, 3 skipped");
});

test("a turn that fails stops the run and lists what wasn't sent", async () => {
  const ids = Array.from({ length: 250 }, (_, i) => `L${i}`);
  let n = 0;
  const post = async (body) => {
    n += 1;
    if (n === 2) throw new Error("offline");
    return { batch_id: "b1", done: body.ids.map((id) => ({ id })), skipped: [], held_messages: [] };
  };
  const res = await runBulk(post, ids, "stage", { stage: "Won" });
  expect(res.error).toBeTruthy();
  expect(res.done_count).toBe(200);
  expect(res.skipped).toHaveLength(50);
  expect(res.skipped[0].reason).toMatch(/Not sent/);
});

test("the result line", () => {
  expect(resultLine({ done_count: 0, skipped_count: 0 }, "leads")).toBe("No leads changed");
  expect(resultLine({ done_count: 2, skipped_count: 0, held_messages: [{}, {}] }))
    .toBe("2 changed, 2 customer messages held back");
});

test("keepVisible drops ticks on rows that are no longer shown, and keeps the same set when none dropped", () => {
  const ticked = new Set(["a", "b"]);
  expect(keepVisible(ticked, [{ id: "a" }, { id: "b" }, { id: "c" }])).toBe(ticked);
  expect([...keepVisible(ticked, [{ id: "b" }])]).toEqual(["b"]);
  const none = new Set();
  expect(keepVisible(none, [])).toBe(none);
});
