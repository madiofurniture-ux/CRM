// node frontend/functions-tests/proxy.test.mjs (kept outside functions/, where every file would become a route) — no framework needed.
import assert from "node:assert/strict";
import { onRequest } from "../functions/api/[[path]].js";

const req = new Request("https://preview.example.pages.dev/api/auth/roles?x=1");
let res = await onRequest({ request: req, env: {} });
assert.equal(res.status, 503, "no BACKEND_URL: refuse, never fall back to production");
res = await onRequest({ request: req, env: { BACKEND_URL: "http://insecure.example" } });
assert.equal(res.status, 503, "plain http refused");
let seen;
globalThis.fetch = async (target) => { seen = target; return new Response("{}", { status: 200 }); };
res = await onRequest({ request: req, env: { BACKEND_URL: "https://madio-crm-api-staging.onrender.com/" } });
assert.equal(res.status, 200);
assert.equal(seen, "https://madio-crm-api-staging.onrender.com/api/auth/roles?x=1");
// The public domains work with no BACKEND_URL, each to its own API; crossing them is refused.
res = await onRequest({ request: new Request("https://crm.madio.in/api/health"), env: {} });
assert.equal(seen, "https://madio-crm-api.onrender.com/api/health");
res = await onRequest({ request: new Request("https://staging.madio.in/api/health"), env: {} });
assert.equal(seen, "https://madio-crm-api-staging.onrender.com/api/health");
res = await onRequest({ request: new Request("https://staging.madio.in/api/health"), env: { BACKEND_URL: "https://madio-crm-api.onrender.com" } });
assert.equal(res.status, 503, "staging host -> production API refused");
res = await onRequest({ request: new Request("https://crm.madio.in/api/health"), env: { BACKEND_URL: "https://madio-crm-api-staging.onrender.com" } });
assert.equal(res.status, 503, "production host -> staging API refused");
res = await onRequest({ request: new Request("https://abc123.madio-crm.pages.dev/api/health"), env: {} });
assert.equal(res.status, 503, "a branch preview still gets no API");
console.log("proxy ok");
