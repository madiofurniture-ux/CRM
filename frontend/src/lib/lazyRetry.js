import { lazy } from "react";

// Screens are code-split: opening one fetches its own file
// (/static/js/<n>.<hash>.chunk.js). That fetch can fail for a moment on a
// weak phone signal or while Cloudflare is rolling out a new release, and
// React then shows "Loading chunk N failed" even though the file is there.
// Asking again a couple of times fixes nearly all of these without the
// person noticing. Webpack forgets a failed chunk, so a second import()
// really goes back to the network.
const WAITS_MS = [400, 1200, 2500];

const wait = (ms) => new Promise((resolve) => setTimeout(resolve, ms));

// The file webpack could not load: ChunkLoadError carries it in `request`,
// and the message ends "(error: https://…/static/js/4506.723aeea8.chunk.js)".
export function failedChunkUrl(error) {
  const direct = error && typeof error.request === "string" ? error.request : "";
  if (direct) return direct;
  const m = /\((?:error|missing|timeout):\s*([^)\s]+)\)/.exec(String((error && error.message) || ""));
  return m ? m[1] : "";
}

// Hashed files are cached for a year. If the browser once got a bad copy of
// one (on 2026-12-13 a browser held the website's index page in place of
// 4506.723aeea8.chunk.js, so every load and even a hard refresh failed),
// asking again would only read that bad copy back. cache: "reload" goes to
// the server and replaces the cached copy before the next try.
async function refreshCachedChunk(error) {
  const url = failedChunkUrl(error);
  if (!url || typeof fetch !== "function") return;
  try {
    const target = new URL(url, window.location.href);
    if (target.origin !== window.location.origin) return;
    await fetch(target.href, { cache: "reload", credentials: "same-origin" });
  } catch {
    // offline or blocked: the retry below reports the real failure
  }
}

export async function importWithRetry(factory, waits = WAITS_MS) {
  let lastError;
  for (let attempt = 0; attempt <= waits.length; attempt += 1) {
    try {
      return await factory();
    } catch (error) {
      lastError = error;
      if (attempt === waits.length) break;
      await wait(waits[attempt]);
      await refreshCachedChunk(error);
    }
  }
  // Still failing: if the tab is running an old release, ErrorBoundary
  // reloads once to pick up the new one.
  throw lastError;
}

/** React.lazy that retries a failed screen download before giving up. */
export default function lazyRetry(factory) {
  return lazy(() => importWithRetry(factory));
}
