import { blankRow, moveCell, parseClipboard, pasteInto, rowsForSave, duplicateRow, deleteRow, printHtml } from "./orderSheetGrid";

test("keys move around the grid like a spreadsheet and Tab or Enter on the last row asks for a new row", () => {
  expect(moveCell({ r: 0, c: 0 }, "ArrowRight", 3)).toEqual({ r: 0, c: 1 });
  expect(moveCell({ r: 0, c: 0 }, "ArrowUp", 3)).toEqual({ r: 0, c: 0 });
  expect(moveCell({ r: 1, c: 3 }, "Tab", 3)).toEqual({ r: 2, c: 0 });
  expect(moveCell({ r: 2, c: 3 }, "Tab", 3)).toEqual({ r: 3, c: 0, grow: true });
  expect(moveCell({ r: 1, c: 0 }, "Tab", 3, 4, true)).toEqual({ r: 0, c: 3 });
  expect(moveCell({ r: 2, c: 1 }, "Enter", 3)).toEqual({ r: 3, c: 1, grow: true });
});

test("cells copied from Excel paste in, multi-line cells included", () => {
  const block = parseClipboard('1\tPearl polo\tSame as Pannel\t"1) Pearl polo 4kg\n2) ABC 2kg"\tAF/26-27/236\r\n2\tSilcol\t8301 Coal Mine\t80sft\tAF/26-27/235\r\n');
  expect(block).toHaveLength(2);
  expect(block[0][3]).toBe("1) Pearl polo 4kg\n2) ABC 2kg");
  const rows = pasteInto([blankRow()], { r: 0, c: 0 }, block);
  expect(rows).toHaveLength(2);
  expect(rows[0].finish).toBe("Pearl polo");                       // the S no column is dropped
  expect(rows[1].po_no).toBe("AF/26-27/235");
});

test("rows are duplicated, deleted and saved without blanks or made-up ids", () => {
  let rows = [{ id: "r1", finish: "Pearl", colour: "", materials_text: "4kg", po_no: "", po_id: "p1" }, blankRow()];
  rows = duplicateRow(rows, 0);
  expect(rows[1].finish).toBe("Pearl");
  expect(rows[1].id).not.toBe("r1");
  expect(rowsForSave(rows)).toEqual([
    { id: "r1", finish: "Pearl", colour: "", materials_text: "4kg", po_no: "" },
    { finish: "Pearl", colour: "", materials_text: "4kg", po_no: "" },
  ]);
  expect(deleteRow([rows[0]], 0)).toHaveLength(1);
});

test("the printed sheet escapes what was typed and carries the note", () => {
  const html = printHtml({ sheet_no: "OS-2612-001", note: "Please Send Stainer Seperately" },
    [{ finish: "<b>x</b>", colour: "", materials_text: "a\nb", po_no: "AF/26-27/236" }]);
  expect(html).toContain("&lt;b&gt;x&lt;/b&gt;");
  expect(html).toContain("a<br>b");
  expect(html).toContain("Note: Please Send Stainer Seperately");
});

test("a row's remarks go with it on save, and empty remarks are left off", () => {
  const rows = [{ ...blankRow(), finish: "Pearl", materials_text: "4kg", remarks: "Deliver to Bollaram" },
    { ...blankRow(), finish: "Silcol", materials_text: "80sft", remarks: "  " }];
  const out = rowsForSave(rows);
  expect(out[0].remarks).toBe("Deliver to Bollaram");
  expect(out[1]).not.toHaveProperty("remarks");
});
