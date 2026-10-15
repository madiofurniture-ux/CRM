import React, { act, useState } from "react";
import { createRoot } from "react-dom/client";
import Alert from "./Alert";
import Breadcrumbs from "./Breadcrumbs";
import Button, { IconButton } from "./Button";
import DataTable from "./DataTable";
import Dialog from "./Dialog";
import Pagination from "./Pagination";
import SearchInput from "./SearchInput";
import { Plus } from "lucide-react";

jest.mock("react-router-dom", () => ({ Link: ({ to, children, ...p }) => <a href={to} {...p}>{children}</a> }));
global.IS_REACT_ACT_ENVIRONMENT = true;

let host, root;
const mount = async (el) => { host = document.createElement("div"); document.body.appendChild(host); root = createRoot(host); await act(async () => { root.render(el); }); };
const click = async (el) => { await act(async () => { el.dispatchEvent(new MouseEvent("click", { bubbles: true })); }); };
const key = async (k, opts = {}) => { await act(async () => { document.dispatchEvent(new KeyboardEvent("keydown", { key: k, bubbles: true, cancelable: true, ...opts })); }); };
afterEach(() => { if (root) { act(() => root.unmount()); host.remove(); root = undefined; } });

describe("Button", () => {
  test("loading disables it, announces busy, and a second click does nothing", async () => {
    const onClick = jest.fn();
    await mount(<Button loading onClick={onClick}>Save</Button>);
    const b = host.querySelector("button");
    expect(b.disabled).toBe(true);
    expect(b.getAttribute("aria-busy")).toBe("true");
    await click(b);
    expect(onClick).not.toHaveBeenCalled();
  });
  test("never submits a form unless asked, and an icon button is named", async () => {
    const onSubmit = jest.fn((e) => e.preventDefault());
    await mount(<form onSubmit={onSubmit}><Button>Plain</Button><IconButton label="Add item" icon={Plus} /></form>);
    await click(host.querySelector("button"));
    expect(onSubmit).not.toHaveBeenCalled();
    expect(host.querySelector('button[aria-label="Add item"]').getAttribute("title")).toBe("Add item");
  });
});

describe("Alert", () => {
  test("warnings and errors are announced at once, the rest politely", async () => {
    await mount(<><Alert tone="danger" title="Failed">x</Alert><Alert tone="warning">y</Alert><Alert tone="success">z</Alert><Alert>i</Alert></>);
    expect([...host.children].map((n) => n.getAttribute("role"))).toEqual(["alert", "alert", "status", "status"]);
  });
  test("can be dismissed", async () => {
    const onDismiss = jest.fn();
    await mount(<Alert onDismiss={onDismiss}>x</Alert>);
    await click(host.querySelector('button[aria-label="Dismiss"]'));
    expect(onDismiss).toHaveBeenCalled();
  });
});

describe("DataTable", () => {
  const columns = [
    { key: "name", label: "Name", sortable: true },
    { key: "value", label: "Value", sortable: true, align: "right", render: (r) => `₹${r.value}` },
    { key: "note", label: "Note" },
  ];
  const rows = [{ id: "a", name: "Beta", value: 20 }, { id: "b", name: "alpha", value: 100 }, { id: "c", name: "Gamma", value: 3 }];
  const names = () => [...host.querySelectorAll("tbody tr")].map((tr) => tr.children[0].textContent);

  test("sorts by a header (text without regard to case, numbers as numbers) and says so with aria-sort", async () => {
    await mount(<DataTable columns={columns} rows={rows} caption="Things" />);
    expect(names()).toEqual(["Beta", "alpha", "Gamma"]);
    const th = (label) => [...host.querySelectorAll("th")].find((t) => t.textContent.includes(label));
    await click(th("Name").querySelector("button"));
    expect(names()).toEqual(["alpha", "Beta", "Gamma"]);
    expect(th("Name").getAttribute("aria-sort")).toBe("ascending");
    await click(th("Value").querySelector("button"));
    expect(names()).toEqual(["Gamma", "Beta", "alpha"]);                     // 3, 20, 100: not "100" < "20"
    await click(th("Value").querySelector("button"));
    expect(names()).toEqual(["alpha", "Beta", "Gamma"]);
    expect(th("Value").getAttribute("aria-sort")).toBe("descending");
    expect(th("Name").getAttribute("aria-sort")).toBe("none");
    expect(th("Note").hasAttribute("aria-sort")).toBe(false);
    expect(host.querySelector("caption").textContent).toBe("Things");
  });

  test("pages client-side and resets to the first page when the sort changes", async () => {
    const many = Array.from({ length: 12 }, (_, i) => ({ id: String(i), name: `n${String(i).padStart(2, "0")}`, value: i }));
    await mount(<DataTable columns={columns} rows={many} pageSize={5} />);
    expect(names()).toHaveLength(5);
    expect(host.textContent).toContain("1–5 of 12");
    await click([...host.querySelectorAll("button")].find((b) => b.textContent.includes("Next")));
    expect(names()[0]).toBe("n05");
    await click(host.querySelector("th button"));
    expect(names()[0]).toBe("n00");
    expect(host.textContent).toContain("1–5 of 12");
  });

  test("server-side paging and sorting hand control to the caller and show only the rows given", async () => {
    const onPageChange = jest.fn(), onSortChange = jest.fn();
    await mount(<DataTable columns={columns} rows={rows.slice(0, 2)} pageSize={2} total={7} page={2} onPageChange={onPageChange} sort={{ key: "name", dir: "asc" }} onSortChange={onSortChange} />);
    expect(names()).toEqual(["Beta", "alpha"]);                              // not re-sorted locally
    expect(host.textContent).toContain("3–4 of 7");
    await click([...host.querySelectorAll("button")].find((b) => b.textContent.includes("Next")));
    expect(onPageChange).toHaveBeenCalledWith(3);
    await click(host.querySelector("th button"));
    expect(onSortChange).toHaveBeenCalledWith({ key: "name", dir: "desc" });
  });

  test("loading shows placeholders (busy, hidden from readers); empty and error say what happened", async () => {
    await mount(<DataTable columns={columns} rows={[]} loading />);
    expect(host.querySelector("tbody").getAttribute("aria-busy")).toBe("true");
    expect(host.querySelectorAll("tbody tr").length).toBeGreaterThan(0);
    expect(host.querySelector('[role="status"]')).toBeNull();
    act(() => root.unmount()); host.remove();
    await mount(<DataTable columns={columns} rows={[]} empty={{ title: "No leads yet", hint: "Add one" }} />);
    expect(host.querySelector('[role="status"]').textContent).toContain("No leads yet");
    act(() => root.unmount()); host.remove();
    const onRetry = jest.fn();
    await mount(<DataTable columns={columns} rows={rows} error="Server said no" onRetry={onRetry} />);
    expect(host.querySelector('[role="alert"]').textContent).toContain("Server said no");
    await click([...host.querySelectorAll("button")].find((b) => b.textContent === "Retry"));
    expect(onRetry).toHaveBeenCalled();
    expect(host.querySelector("table")).toBeNull();
  });

  test("a clickable row calls back with its row, and the wrapper is a labelled, keyboard-reachable region", async () => {
    const onRowClick = jest.fn();
    await mount(<DataTable columns={columns} rows={rows} caption="Things" onRowClick={onRowClick} />);
    await click(host.querySelectorAll("tbody tr")[1]);
    expect(onRowClick).toHaveBeenCalledWith(rows[1]);
    const region = host.querySelector('[role="region"]');
    expect(region.getAttribute("aria-label")).toBe("Things");
    expect(region.getAttribute("tabindex")).toBe("0");
  });
});

test("Pagination disables Previous on the first page and Next on the last, and reads the range", async () => {
  const onPage = jest.fn();
  await mount(<Pagination page={1} pageSize={10} total={25} onPage={onPage} />);
  const [prev, next] = host.querySelectorAll("button");
  expect(prev.disabled).toBe(true);
  expect(host.textContent).toContain("1–10 of 25");
  expect(host.textContent).toContain("Page 1 of 3");
  await click(next);
  expect(onPage).toHaveBeenCalledWith(2);
  act(() => root.unmount()); host.remove();
  await mount(<Pagination page={3} pageSize={10} total={25} onPage={onPage} />);
  expect(host.querySelectorAll("button")[1].disabled).toBe(true);
  expect(host.textContent).toContain("21–25 of 25");
  act(() => root.unmount()); host.remove();
  await mount(<Pagination page={1} pageSize={10} total={0} onPage={onPage} />);
  expect(host.textContent).toContain("0–0 of 0");
});

test("SearchInput is labelled, reports typing, and clears", async () => {
  const Wrapper = () => { const [v, setV] = useState("abc"); return <SearchInput value={v} onChange={setV} label="Search leads" />; };
  await mount(<Wrapper />);
  expect(host.querySelector("input").value).toBe("abc");
  expect(host.querySelector(".sr-only").textContent).toBe("Search leads");
  await click(host.querySelector('button[aria-label="Clear search"]'));
  expect(host.querySelector("input").value).toBe("");
  expect(host.querySelector('button[aria-label="Clear search"]')).toBeNull();
});

describe("Dialog", () => {
  const Opener = ({ inner = false }) => {
    const [open, setOpen] = useState(false);
    const [two, setTwo] = useState(false);
    return (
      <div>
        <button id="opener" onClick={() => setOpen(true)}>Open</button>
        {open && (
          <Dialog title="Edit thing" onClose={() => setOpen(false)}>
            <input aria-label="field" />
            {inner && <button id="inner-opener" onClick={() => setTwo(true)}>More</button>}
            {two && <Dialog title="Inner" onClose={() => setTwo(false)}><button>ok</button></Dialog>}
          </Dialog>
        )}
      </div>
    );
  };

  test("is named by its title, takes focus, closes on Escape and gives focus back", async () => {
    await mount(<Opener />);
    const opener = host.querySelector("#opener");
    opener.focus();
    await click(opener);
    const dlg = host.querySelector('[role="dialog"]');
    expect(dlg.getAttribute("aria-modal")).toBe("true");
    expect(host.querySelector(`#${dlg.getAttribute("aria-labelledby").replace(/:/g, "\\:")}`).textContent).toBe("Edit thing");
    expect(dlg.contains(document.activeElement)).toBe(true);
    await key("Escape");
    expect(host.querySelector('[role="dialog"]')).toBeNull();
    expect(document.activeElement).toBe(opener);
  });

  test("the close button and the backdrop both close it", async () => {
    await mount(<Opener />);
    await click(host.querySelector("#opener"));
    await click(host.querySelector('[role="dialog"] button[aria-label="Close"]'));
    expect(host.querySelector('[role="dialog"]')).toBeNull();
    await click(host.querySelector("#opener"));
    await click(host.querySelector('button[aria-label="Close"][tabindex="-1"]'));
    expect(host.querySelector('[role="dialog"]')).toBeNull();
  });

  test("with two open, Escape closes only the inner one", async () => {
    await mount(<Opener inner />);
    await click(host.querySelector("#opener"));
    await click(host.querySelector("#inner-opener"));
    expect(host.querySelectorAll('[role="dialog"]').length).toBe(2);
    await key("Escape");
    expect(host.querySelectorAll('[role="dialog"]').length).toBe(1);
    await key("Escape");
    expect(host.querySelectorAll('[role="dialog"]').length).toBe(0);
  });
});

test("Breadcrumbs link the trail and mark the current page", async () => {
  await mount(<Breadcrumbs items={[{ label: "Home", to: "/" }, { label: "Sales", to: "/sales" }, { label: "Leads" }]} />);
  expect([...host.querySelectorAll("a")].map((a) => a.getAttribute("href"))).toEqual(["/", "/sales"]);
  expect(host.querySelector('[aria-current="page"]').textContent).toBe("Leads");
  expect(host.querySelector("nav").getAttribute("aria-label")).toBe("Breadcrumb");
  act(() => root.unmount()); host.remove();
  await mount(<Breadcrumbs items={[]} />);
  expect(host.innerHTML).toBe("");
});
