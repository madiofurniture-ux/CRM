import { canOpenOrder } from "./openOrder";

test("opens the order when Sales view is ticked and the order reads", async () => {
  const api = { get: jest.fn().mockResolvedValue({ data: {} }) };
  expect(await canOpenOrder(api, () => true, "S1")).toBe(true);
  expect(api.get).toHaveBeenCalledWith("/sales/S1/context", { skipCache: true });
});

test("stays put without Sales view, without asking the server", async () => {
  const api = { get: jest.fn() };
  expect(await canOpenOrder(api, (m, a) => !(m === "sales" && a === "view"), "S1")).toBe(false);
  expect(api.get).not.toHaveBeenCalled();
});

test("stays put when the order is outside this person's scope", async () => {
  const api = { get: jest.fn().mockRejectedValue({ response: { status: 404 } }) };
  expect(await canOpenOrder(api, () => true, "S1")).toBe(false);
});

test("stays put when there is no order id", async () => {
  expect(await canOpenOrder({ get: jest.fn() }, () => true, "")).toBe(false);
});
