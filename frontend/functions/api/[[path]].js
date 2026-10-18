// Cloudflare Pages Function: forward /api/* to a FastAPI backend, the same job netlify.toml's /api/* redirect does.
//
// The backend is taken from the Pages environment variable BACKEND_URL, set per environment in the Cloudflare
// dashboard (Settings → Environment variables): the staging API for Preview, and only if this project is ever used
// for production, the production API for Production. With BACKEND_URL unset the function refuses (503) instead of
// falling back to production: a branch preview must never become a second front door to live customer data.
// (Until 2026-10-17 this file hard-coded https://madio-crm-api.onrender.com, so every branch preview without
// REACT_APP_BACKEND_URL wrote to production.)
//
// The two public domains also have a fixed API each (HOST_BACKENDS), used when BACKEND_URL is unset, so moving
// crm.madio.in to this code cannot take it down for want of a dashboard setting; branch previews (*.pages.dev) still
// get nothing. A BACKEND_URL that crosses them (staging.madio.in -> production API, crm.madio.in -> a staging API)
// is refused.
const PRODUCTION_API = "https://madio-crm-api.onrender.com";
const STAGING_API = "https://madio-crm-api-staging.onrender.com";
const HOST_BACKENDS = { "crm.madio.in": PRODUCTION_API, "staging.madio.in": STAGING_API };

const refuse = (detail) => new Response(JSON.stringify({ detail }), {
  status: 503, headers: { "content-type": "application/json" },
});

export async function onRequest({ request, env }) {
  const url = new URL(request.url);
  const host = url.hostname.toLowerCase();
  const backend = String((env && env.BACKEND_URL) || HOST_BACKENDS[host] || "").replace(/\/+$/, "");
  if (!/^https:\/\//.test(backend)) return refuse("This deployment has no API configured (BACKEND_URL is not set).");
  if (host === "staging.madio.in" && backend === PRODUCTION_API) return refuse("Staging must not use the production API.");
  if (host === "crm.madio.in" && /staging/.test(backend)) return refuse("Production must not use a staging API.");
  const init = {
    method: request.method,
    headers: request.headers,
    body: ["GET", "HEAD"].includes(request.method) ? undefined : request.body,
    redirect: "manual",
  };
  return fetch(backend + url.pathname + url.search, init);
}
