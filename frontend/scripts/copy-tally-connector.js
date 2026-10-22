// Publishes the MADIO Tally Connector on the website (public/downloads/tally-connector/), so the Windows setup that
// Finance → Tally makes can download it. The source of truth stays in tools/tally_connector; this copy is not committed.
const fs = require("fs");
const path = require("path");

const from = path.resolve(__dirname, "../../tools/tally_connector");
const to = path.resolve(__dirname, "../public/downloads/tally-connector");
const FILES = ["madio_tally_connector.py", "install_windows.bat", "uninstall_windows.bat", "tally_connector.example.ini"];

if (!fs.existsSync(from)) {
  console.warn(`copy-tally-connector: ${from} not found; the setup download will not work in this build`);
  process.exit(0);
}
fs.mkdirSync(to, { recursive: true });
for (const f of FILES) fs.copyFileSync(path.join(from, f), path.join(to, f));
console.log(`copy-tally-connector: ${FILES.length} files → public/downloads/tally-connector`);
