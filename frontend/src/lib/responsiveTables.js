/**
 * Phone list views as cards, the way Salesforce mobile and Dynamics 365 mobile show a list (docs/UI_BASELINE.md).
 *
 * Every list screen draws a plain <table>. On a phone a wide table is cut off or scrolls sideways, so each row is
 * shown as a card instead: the name column (else the first) is the card's title, every other column is "Label  value" underneath
 * and a column of only buttons becomes the card's action row. The CSS lives in index.css (.rt-stack); this file
 * only copies each column's heading onto its cells (data-label) so the CSS can show it, and keeps doing so as rows
 * load, sort and page. Nothing about the table changes on a tablet or computer.
 *
 * A table opts out with data-no-stack (line-item editors, print layouts, grids that must stay a grid). Tables
 * without a header row, or with fewer than three columns, are left alone.
 */
const MIN_COLUMNS = 3;
// The card's title is the record's name when the table has one (Salesforce's "primary field"), else the first column.
const TITLE_HEADING = /^(name|customer|lead|title|subject|party|vendor|supplier|project|architect|contact|employee|person|staff|product|item|account)\b/i;

const isActionCell = (td) => {
  if (!td.children.length) return false;
  const text = (td.textContent || "").trim();
  const controls = td.querySelectorAll("button, a, input[type=checkbox]");
  return controls.length > 0 && text.length <= 2;
};

export function labelTable(table) {
  if (!table || table.dataset.noStack !== undefined || table.closest("[data-no-stack], .print-view, .print-area")) return false;
  const headRow = table.tHead?.rows?.[table.tHead.rows.length - 1];
  if (!headRow || headRow.cells.length < MIN_COLUMNS) return false;
  const labels = [];
  for (const th of headRow.cells) {
    const span = Number(th.colSpan) || 1;
    const text = (th.getAttribute("aria-label") || th.textContent || "").replace(/\s+/g, " ").trim();
    for (let i = 0; i < span; i += 1) labels.push(text);
  }
  const titleCol = Math.max(0, labels.findIndex((l) => TITLE_HEADING.test(l)));
  table.classList.add("rt-stack");
  for (const body of table.tBodies) {
    for (const row of body.rows) {
      let col = 0;
      for (const td of row.cells) {
        const span = Number(td.colSpan) || 1;
        if (span >= labels.length - 1) td.dataset.fullRow = "";       // empty state, group heading
        const label = labels[col] || "";
        if (td.dataset.label !== label) td.dataset.label = label;
        if (isActionCell(td)) td.dataset.actions = "";
        else delete td.dataset.actions;
        if (col === titleCol && span < labels.length - 1) td.dataset.title = "";
        else delete td.dataset.title;
        col += span;
      }
    }
  }
  return true;
}

/** Label every table under `root` now and whenever its rows change. Returns a stop function. */
export function watchTables(root) {
  if (!root || typeof MutationObserver === "undefined") return () => {};
  let queued = false;
  const run = () => { queued = false; root.querySelectorAll("table").forEach(labelTable); };
  const schedule = () => {
    if (queued) return;
    queued = true;
    (window.requestAnimationFrame || setTimeout)(run);
  };
  run();
  const mo = new MutationObserver(schedule);
  mo.observe(root, { childList: true, subtree: true });
  return () => mo.disconnect();
}
