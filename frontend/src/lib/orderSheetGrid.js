// The MAP order sheet's grid (docs/ORDER_SHEETS.md): pure helpers the screen and its tests share.
// Columns as on the team's Excel sheet; S no is the row's place and is not stored.

export const SHEET_COLUMNS = [
  { key: "finish", label: "Finish", width: "26%" },
  { key: "colour", label: "Colour", width: "18%" },
  { key: "materials_text", label: "Material Quantity", width: "30%" },
  { key: "po_no", label: "PO no", width: "16%" },
];

let seq = 0;
export const blankRow = () => ({ id: `new-${Date.now().toString(36)}-${(seq += 1)}`, finish: "", colour: "", materials_text: "", po_no: "" });

export const isBlank = (row) => SHEET_COLUMNS.every((c) => !String(row?.[c.key] || "").trim());

// Where the selection goes for a key, inside the grid. Tab past the last cell goes to the next row's first cell;
// `grow` says a new row is needed (Tab or Enter on the last row).
export function moveCell({ r, c }, key, rows, cols = SHEET_COLUMNS.length, shift = false) {
  const last = rows - 1;
  if (key === "ArrowUp") return { r: Math.max(0, r - 1), c };
  if (key === "ArrowDown") return { r: Math.min(last, r + 1), c };
  if (key === "ArrowLeft") return { r, c: Math.max(0, c - 1) };
  if (key === "ArrowRight") return { r, c: Math.min(cols - 1, c + 1) };
  if (key === "Enter") return r >= last ? { r: r + 1, c, grow: true } : { r: r + 1, c };
  if (key === "Tab") {
    if (shift) return c > 0 ? { r, c: c - 1 } : { r: Math.max(0, r - 1), c: r > 0 ? cols - 1 : 0 };
    if (c < cols - 1) return { r, c: c + 1 };
    return r >= last ? { r: r + 1, c: 0, grow: true } : { r: r + 1, c: 0 };
  }
  return { r, c };
}

// What Excel or Google Sheets puts on the clipboard: rows split by new lines, cells by tabs, and a cell with a line
// break inside double quotes (with "" for a quote mark).
export function parseClipboard(text) {
  const src = String(text || "").replace(/\r\n?/g, "\n");
  const rows = [];
  let row = [];
  let cell = "";
  let quoted = false;
  for (let i = 0; i < src.length; i += 1) {
    const ch = src[i];
    if (quoted) {
      if (ch === '"' && src[i + 1] === '"') { cell += '"'; i += 1; }
      else if (ch === '"') quoted = false;
      else cell += ch;
    } else if (ch === '"' && cell === "") quoted = true;
    else if (ch === "\t") { row.push(cell); cell = ""; }
    else if (ch === "\n") { row.push(cell); rows.push(row); row = []; cell = ""; }
    else cell += ch;
  }
  if (cell !== "" || row.length) { row.push(cell); rows.push(row); }
  return rows;
}

// Paste a block of cells starting at the selected cell. A first column that is only the row number (S no copied
// along with the rest) is dropped. Rows are added as needed; cells past the last column are ignored.
export function pasteInto(rows, at, block) {
  let cells = block.filter((r) => r.some((v) => String(v).trim() !== ""));
  if (!cells.length) return rows;
  if (at.c === 0 && cells.every((r) => r.length > SHEET_COLUMNS.length && /^\s*\d*\s*$/.test(r[0]))) {
    cells = cells.map((r) => r.slice(1));
  }
  const out = rows.map((r) => ({ ...r }));
  cells.forEach((vals, i) => {
    const ri = at.r + i;
    while (out.length <= ri) out.push(blankRow());
    vals.forEach((v, j) => {
      const col = SHEET_COLUMNS[at.c + j];
      if (col) out[ri][col.key] = String(v).trim();
    });
  });
  return out;
}

export const duplicateRow = (rows, r) => [...rows.slice(0, r + 1), { ...rows[r], id: blankRow().id, po_id: "" }, ...rows.slice(r + 1)];
export const insertRow = (rows, r) => [...rows.slice(0, r), blankRow(), ...rows.slice(r)];
export const deleteRow = (rows, r) => (rows.length <= 1 ? [blankRow()] : rows.filter((_, i) => i !== r));

// What goes to the server: the rows that have something in them. A new row's made-up id is left for the server.
// A row's remarks (read from an uploaded sheet, or saved before) go with it when it has some.
export const rowsForSave = (rows) =>
  rows.filter((r) => !isBlank(r)).map(({ id, finish, colour, materials_text, po_no, remarks }) => ({
    ...(String(id || "").startsWith("new-") ? {} : { id }), finish, colour, materials_text, po_no,
    ...(String(remarks || "").trim() ? { remarks } : {}),
  }));

const esc = (s) => String(s ?? "").replace(/[&<>"]/g, (ch) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[ch]));

// A page to print that looks like the team's sheet: orange heading row, PO no in red, the note at the foot.
export function printHtml(sheet, rows) {
  const body = rows.filter((r) => !isBlank(r)).map((r, i) => `<tr><td class="n">${i + 1}</td>${SHEET_COLUMNS.map((c) =>
    `<td class="${c.key === "po_no" ? "po" : ""}">${esc(r[c.key]).replace(/\n/g, "<br>")}</td>`).join("")}</tr>`).join("");
  const note = String(sheet.note || "").trim();
  return `<!DOCTYPE html><html><head><meta charset="utf-8"><title>${esc(`Order sheet ${sheet.sheet_no || ""}`)}</title>
<style>body{font-family:Calibri,Arial,sans-serif;margin:24px;color:#111}h1{font-size:16px;margin:0 0 4px}
p.meta{font-size:12px;margin:0 0 12px;color:#444}table{border-collapse:collapse;width:100%;font-size:13px}
th,td{border:1px solid #333;padding:6px 8px;text-align:center;vertical-align:middle}
th,tfoot td{background:#F79646;font-weight:700}td.po{color:#e00000;font-weight:700}td.n{width:40px}
@page{size:A4;margin:12mm}</style></head><body>
<h1>${esc(`Material order ${sheet.sheet_no || ""}`)}</h1>
<p class="meta">${esc([sheet.vendor_name, sheet.date].filter(Boolean).join(" · "))}</p>
<table><thead><tr><th>S no</th>${SHEET_COLUMNS.map((c) => `<th>${esc(c.label)}</th>`).join("")}</tr></thead>
<tbody>${body}</tbody>${note ? `<tfoot><tr><td colspan="${SHEET_COLUMNS.length + 1}">Note: ${esc(note)}</td></tr></tfoot>` : ""}</table>
</body></html>`;
}
