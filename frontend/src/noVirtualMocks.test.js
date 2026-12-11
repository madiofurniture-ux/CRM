// Guard: no test may mock a module with { virtual: true }.
//
// Jest keeps one module resolver per worker and caches each "file + module name" → module id in it, without noting
// whether the id came from a virtual mock. A virtual mock of an installed package (react-router-dom, react-router...)
// therefore leaves a cached id behind that the next suite in the same worker inherits: that suite's own (non-virtual)
// mock is registered under the real id, the component's import uses the stale virtual one, and the real package loads.
// That is how OpportunitiesCard, ArchitectPage and the Lead/Quote record pages failed at random on main
// ("Cannot destructure property 'basename'…", "useLocation() may be used only in the context of a <Router>").
// Installed packages never need virtual mocks, so the flag is simply not allowed.
const fs = require("fs");
const path = require("path");

const SRC = __dirname;
const SELF = __filename;

function testFiles(dir) {
  return fs.readdirSync(dir, { withFileTypes: true }).flatMap((e) => {
    const p = path.join(dir, e.name);
    if (e.isDirectory()) return e.name === "node_modules" ? [] : testFiles(p);
    return /\.test\.(js|jsx|ts|tsx)$/.test(e.name) && p !== SELF ? [p] : [];
  });
}

test("no jest.mock(..., { virtual: true }) in any test file", () => {
  const offenders = testFiles(SRC)
    .filter((f) => /virtual\s*:\s*true/.test(fs.readFileSync(f, "utf8")))
    .map((f) => path.relative(SRC, f));
  expect(offenders).toEqual([]);
});
