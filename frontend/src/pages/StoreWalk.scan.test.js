import { codeFromScan } from "./StoreWalk";

jest.mock("@/lib/api", () => ({ __esModule: true, default: { get: jest.fn() } }));
jest.mock("react-router-dom", () => ({ Link: () => null }), { virtual: true });
jest.mock("@/context/AuthContext", () => ({ useAuth: () => ({}) }));
jest.mock("@/context/TenantConfigContext", () => ({ useTenantConfig: () => ({}) }));
jest.mock("@/components/CustomerProjectPicker", () => () => null);

test("a price tag's QR address gives its product code; a barcode is the code itself", () => {
  expect(codeFromScan("https://crm.madio.in/scan/MF-0101")).toBe("MF-0101");
  expect(codeFromScan("https://crm.madio.in/scan/MF%2001%2F2?x=1")).toBe("MF 01/2");
  expect(codeFromScan("  MF-0101 ")).toBe("MF-0101");
  expect(codeFromScan("")).toBe("");
});
