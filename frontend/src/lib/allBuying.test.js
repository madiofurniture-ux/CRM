import { mergeBuying, filterBuying } from "@/lib/allBuying";

const pos = [{ id: "p1", po_no: "PO-2612-001", date: "2026-12-10", status: "Issued", vendor_name: "Acme", grand_total: 1000, cash_part: 500 }];
const vos = [{ id: "v1", order_code: "MO-2612-002", order_date: "2026-12-12", status: "Confirmed", vendor_code: "VEN-004",
  site_location: "Kondapur", client_name: "Rao", final_total: 9000, other_part: 4000 }];
const rfqs = [{ id: "r1", rfq_no: "RFQ-2612-001", date: "2026-12-11", status: "Sent", title: "Doors", responses: [{}, {}] }];

test("lists all three kinds together, newest first, each opening its own page", () => {
  const rows = mergeBuying({ pos, vos, rfqs });
  expect(rows.map((r) => r.no)).toEqual(["MO-2612-002", "RFQ-2612-001", "PO-2612-001"]);
  expect(rows.map((r) => r.to)).toEqual(["/manufacturer-orders/v1", "/procurement/r1", "/purchase-orders?q=PO-2612-001"]);
  expect(rows[1].vendor).toBe("2 asked");
});

test("a PO shows its bill value and never its cash part", () => {
  const [po] = mergeBuying({ pos });
  expect(po.amount).toBe(1000);
  expect(JSON.stringify(po)).not.toContain("500");
});

test("a vendor order's total shows only to people who can see cash", () => {
  expect(mergeBuying({ vos })[0].amount).toBeNull();
  expect(JSON.stringify(mergeBuying({ vos })[0])).not.toContain("9000");
  expect(mergeBuying({ vos }, { canSeeCash: true })[0].amount).toBe(9000);
});

test("filters by kind and by search words", () => {
  const rows = mergeBuying({ pos, vos, rfqs });
  expect(filterBuying(rows, "vo").map((r) => r.no)).toEqual(["MO-2612-002"]);
  expect(filterBuying(rows, "all", "acme").map((r) => r.no)).toEqual(["PO-2612-001"]);
  expect(filterBuying(rows, "all", "kondapur").map((r) => r.no)).toEqual(["MO-2612-002"]);
});
