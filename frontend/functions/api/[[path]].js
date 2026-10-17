// Cloudflare Pages Function: forward /api/* to a FastAPI backend, the same job netlify.toml's /api/* redirect does.
//
// The backend is taken from the Pages environment variable BACKEND_URL, set per environment in the Cloudflare
// dashboard (Settings → Environment variables): the staging API for Preview, and only if this project is ever used
// for production, the production API for Production. With BACKEND_URL unset the function refuses (503) instead of
// falling back to production: a branch preview must never become a second front door to live customer data.
// (Until 2026-10-17 this file hard-coded https://madio-crm-api.onrender.com, so every branch preview without
// REACT_APP_BACKEND_URL wrote to production.)
export async function onRequest({ request, env }) {
  const backend = String((env && env.BACKEND_URL) || "").replace(/\/+$/, "");
  if (!/^https:\/\//.test(backend)) {
    return new Response(JSON.stringify({ detail: "This deployment has no API configured (BACKEND_URL is not set)." }), {
      status: 503, headers: { "content-type": "application/json" },
    });
  }
  const url = new URL(request.url);
  const init = {
    method: request.method,
    headers: request.headers,
    body: ["GET", "HEAD"].includes(request.method) ? undefined : request.body,
    redirect: "manual",
  };
  return fetch(backend + url.pathname + url.search, init);
}
