import { labelTable, watchTables } from "@/lib/responsiveTables";

const build = (html) => {
  const root = document.createElement("main");
  root.innerHTML = html;
  document.body.appendChild(root);
  return root;
};

afterEach(() => { document.body.innerHTML = ""; });

test("each cell carries its column heading, the name column is the card title, a button-only cell is the action row", () => {
  const root = build(`<table><thead><tr><th>Date</th><th>Name</th><th>Stage</th><th></th></tr></thead>
    <tbody><tr><td>01 Dec 26</td><td>Karthik</td><td>Quoted</td><td><button aria-label="Edit"><svg></svg></button></td></tr>
    <tr><td colspan="4">No more leads</td></tr></tbody></table>`);
  const table = root.querySelector("table");
  expect(labelTable(table)).toBe(true);
  expect(table.classList.contains("rt-stack")).toBe(true);
  const [date, name, stage, actions] = table.tBodies[0].rows[0].cells;
  expect(date.dataset.label).toBe("Date");
  expect(name.dataset.title).toBe("");
  expect(date.dataset.title).toBeUndefined();
  expect(stage.dataset.label).toBe("Stage");
  expect(actions.dataset.actions).toBe("");
  expect(table.tBodies[0].rows[1].cells[0].dataset.fullRow).toBe("");
});

test("opted-out, header-less and two-column tables stay tables", () => {
  const root = build(`
    <table data-no-stack><thead><tr><th>A</th><th>B</th><th>C</th></tr></thead><tbody><tr><td>1</td><td>2</td><td>3</td></tr></tbody></table>
    <table><tbody><tr><td>1</td><td>2</td><td>3</td></tr></tbody></table>
    <table><thead><tr><th>A</th><th>B</th></tr></thead><tbody><tr><td>1</td><td>2</td></tr></tbody></table>
    <div class="print-view"><table><thead><tr><th>A</th><th>B</th><th>C</th></tr></thead></table></div>`);
  root.querySelectorAll("table").forEach((t) => expect(labelTable(t)).toBe(false));
  expect(root.querySelector(".rt-stack")).toBeNull();
});

test("rows that arrive later are labelled too", async () => {
  const root = build(`<table><thead><tr><th>Customer</th><th>Value</th><th>Status</th></tr></thead><tbody></tbody></table>`);
  const stop = watchTables(root);
  root.querySelector("tbody").innerHTML = "<tr><td>Uma Villa</td><td>85,000</td><td>Open</td></tr>";
  await new Promise((r) => setTimeout(r, 50));
  expect(root.querySelector("td").dataset.title).toBe("");
  expect(root.querySelectorAll("td")[1].dataset.label).toBe("Value");
  stop();
});
