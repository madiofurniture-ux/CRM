// Cloudflare Pages Function: serve /static/* (the hashed JS / CSS / media files), but answer 404 for a file
// that isn't in this deployment.
//
// Without it Pages answers a missing /static/js/<n>.<hash>.chunk.js with the website's index page (SPA fallback),
// status 200, and _headers' /static/* rule stamps that answer "cache for a year, immutable". A browser that asks
// for a screen's file at the wrong moment of a release (new index page at one edge, file not there yet) then keeps
// the index page as that file for a year: the script is refused (nosniff + text/html) and the screen shows
// "Loading chunk N failed" on every load, hard refresh included (seen with Quote Builder on 2026-12-13).
// A 404 with no-store is never cached, so the next try gets the real file.
export async function onRequest({ request, env }) {
  const response = await env.ASSETS.fetch(request);
  const type = response.headers.get("content-type") || "";
  if (response.status === 200 && type.includes("text/html")) {
    return new Response("Not found", {
      status: 404,
      headers: { "content-type": "text/plain; charset=utf-8", "cache-control": "no-store" },
    });
  }
  return response;
}
