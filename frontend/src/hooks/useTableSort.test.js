import React, { act } from "react";
import { createRoot } from "react-dom/client";
import useTableSort from "@/hooks/useTableSort";

globalThis.IS_REACT_ACT_ENVIRONMENT = true;

// A minimal renderHook: the hook's latest value is on result.current.
function renderHook(hook) {
  const result = { current: null };
  function Probe() { result.current = hook(); return null; }
  const host = document.createElement("div");
  const root = createRoot(host);
  act(() => root.render(<Probe />));
  return { result };
}

const rows = [
  { id: "a", no: "AF-2611-9", date: "2026-11-02", value: 500, name: "Zed" },
  { id: "b", no: "AF-2611-10", date: "2026-11-09", value: 12000, name: "amy" },
  { id: "c", no: "AF-2611-2", date: "", value: null, name: "Bob" },
  { id: "d", no: "AF-2610-181", date: "2026-10-20", value: 700, name: "" },
];
const COLUMNS = { no: { first: "desc" }, date: { first: "desc" }, value: { first: "desc" }, name: {} };
const ids = (list) => list.map((r) => r.id).join("");

beforeEach(() => window.localStorage.clear());

test("with no column chosen the rows stay exactly as the server sent them", () => {
  const { result } = renderHook(() => useTableSort("t1", COLUMNS));
  expect(ids(result.current.apply(rows))).toBe("abcd");
});

test("a date column starts newest first, a second click reverses, a third goes back to the sent order", () => {
  const { result } = renderHook(() => useTableSort("t2", COLUMNS));
  act(() => result.current.toggle("date"));
  expect(ids(result.current.apply(rows))).toBe("badc");           // newest first, the blank date last
  act(() => result.current.toggle("date"));
  expect(ids(result.current.apply(rows))).toBe("dabc");           // oldest first, the blank date still last
  act(() => result.current.toggle("date"));
  expect(ids(result.current.apply(rows))).toBe("abcd");
  expect(result.current.sort.key).toBe("");
});

test("document numbers sort the way a person counts, not letter by letter", () => {
  const { result } = renderHook(() => useTableSort("t3", COLUMNS));
  act(() => result.current.toggle("no"));                          // numbers start highest first
  expect(ids(result.current.apply(rows))).toBe("bacd");           // -10, -9, -2, then the October one
  act(() => result.current.toggle("no"));
  expect(ids(result.current.apply(rows))).toBe("dcab");
});

test("amounts sort as numbers and text ignores capitals; blanks always go last", () => {
  const { result } = renderHook(() => useTableSort("t4", COLUMNS));
  act(() => result.current.toggle("value"));
  expect(ids(result.current.apply(rows))).toBe("bdac");
  act(() => result.current.toggle("name"));                        // text starts A to Z
  expect(ids(result.current.apply(rows))).toBe("bcad");           // amy, Bob, Zed, then the blank
});

test("sorting does not change the list it was given, and the choice is remembered per page", () => {
  const { result } = renderHook(() => useTableSort("t5", COLUMNS));
  act(() => result.current.toggle("value"));
  const before = ids(rows);
  result.current.apply(rows);
  expect(ids(rows)).toBe(before);
  const again = renderHook(() => useTableSort("t5", COLUMNS));
  expect(again.result.current.sort).toEqual({ key: "value", dir: "desc" });
  expect(renderHook(() => useTableSort("t6", COLUMNS)).result.current.sort.key).toBe("");
});
