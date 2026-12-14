import axios from "axios";
import { startLoading, stopLoading } from "@/lib/loadingStore";
import { noteListAnswer } from "@/lib/listCap";

// If REACT_APP_BACKEND_URL is unset the old code produced the literal string
// "undefined/api" and every request failed. Fall back to same-origin "/api",
// which is what a reverse-proxied / single-domain deployment wants anyway.
const BASE = (process.env.REACT_APP_BACKEND_URL || "").replace(/\/+$/, "");
export const API = BASE ? `${BASE}/api` : "/api";

const api = axios.create({ baseURL: API });

api.interceptors.request.use((config) => {
  const token = localStorage.getItem("crm_token");
  if (token) config.headers.Authorization = `Bearer ${token}`;
  // Every real network call drives the global loading indicator, except
  // silent background cache revalidation (config.background below) — that
  // one's invisible by design, so it must not flash the overlay.
  if (!config.background) {
    startLoading();
    config._trackedLoading = true;
  }
  return config;
});

api.interceptors.response.use(
  (response) => {
    if (response.config?._trackedLoading) stopLoading();
    return response;
  },
  (error) => {
    if (error.config?._trackedLoading) stopLoading();
    return Promise.reject(error);
  }
);

// ── GET cache (stale-while-revalidate) ──────────────────────────────────
// Every page fetches its data fresh on mount, so switching tabs and coming
// back always paid a full network round trip. A revisit within TTL is
// served from cache with nothing else happening. A revisit after TTL is
// STILL served from cache instantly — no visible reload — while a real
// request quietly refreshes that entry in the background for next time.
// So a page is never more than one visit behind, but a visit is never
// blocked waiting on the network. Any write clears the cache outright so
// an edit is never shown stale.
const CACHE_TTL_MS = 20_000;
const _cache = new Map(); // url -> { response, expiry }
// structuredClone is missing on older phones (iOS Safari before 15.4); API data is plain JSON, so this copy is exact.
const cloneData = (d) => (typeof structuredClone === "function" ? structuredClone(d) : JSON.parse(JSON.stringify(d ?? null)));

const rawGet = api.get.bind(api);
// Requests already on their way, by url. Without this a screen whose parts all ask for the same thing at the same
// moment (the Leads page asked for /notifications/templates 15 times at once, one per row) sent every one of them to
// the server, because the cache above only fills when a response arrives. Callers that ask while it is in flight
// share the one answer; each still gets its own copy of the data. `_generation` moves on with every write, so an
// answer that was already on its way when something was saved is not kept as if it were fresh.
const _inflight = new Map();
let _generation = 0;
const copyOf = (response) => ({ ...response, data: cloneData(response.data) });
const cachedGet = (url, config) => {
  if (config?.skipCache) return rawGet(url, config);
  const cached = _cache.get(url);
  if (cached) {
    if (Date.now() >= cached.expiry) {
      const generation = _generation;
      rawGet(url, { ...config, background: true })
        .then((response) => { if (generation === _generation) _cache.set(url, { response, expiry: Date.now() + CACHE_TTL_MS }); })
        .catch(() => {}); // stale data is still shown; a failed refresh just tries again next visit
    }
    return Promise.resolve(copyOf(cached.response));
  }
  // Only a plain read is shared: one with its own params, headers, type or abort signal is its own request.
  const shareable = !config || !(config.params || config.responseType || config.signal || config.headers);
  const joined = shareable ? _inflight.get(url) : null;
  if (joined) return joined.then(copyOf);
  const generation = _generation;
  const request = rawGet(url, config).then((response) => {
    if (generation === _generation) _cache.set(url, { response, expiry: Date.now() + CACHE_TTL_MS });
    return response;
  });
  if (shareable) {
    _inflight.set(url, request);
    const done = () => { if (_inflight.get(url) === request) _inflight.delete(url); };
    request.then(done, done);
  }
  return request.then(copyOf);
};
// Every answer, fresh or from the cache, tells lib/listCap.js whether its list was cut at the server's limit.
const noted = (url) => (response) => { noteListAnswer(url, response); return response; };
api.get = (url, config) => cachedGet(url, config).then(noted(url));

for (const method of ["post", "put", "patch", "delete"]) {
  const raw = api[method].bind(api);
  api[method] = (url, ...args) =>
    raw(url, ...args).then((response) => {
      // Records are linked: saving a customer updates their projects and
      // leads, converting a quotation creates an order and a project. So a
      // write clears every cached read, not just its own resource's.
      _cache.clear();
      _inflight.clear();
      _generation += 1;
      return response;
    });
}

api.interceptors.response.use(
  (r) => r,
  (err) => {
    if (err.response?.status === 401) {
      // Why the session ended (signed out on another device, idle on a shared computer…), shown on the sign-in screen.
      const detail = err.response?.data?.detail;
      if (typeof detail === "string" && localStorage.getItem("crm_token") && !/invalid username/i.test(detail)) {
        try { sessionStorage.setItem("madio.signedOutReason", detail); } catch { /* storage off */ }
      }
      localStorage.removeItem("crm_token");
      localStorage.removeItem("crm_user");
      localStorage.removeItem("crm_session");
      // Public pages (a shared catalogue at /c/<token>) are opened by people
      // who never log in; a background 401 there must not bounce them.
      if (window.location.pathname !== "/login" && !window.location.pathname.startsWith("/c/") && !window.location.pathname.startsWith("/q/")) {
        window.location.href = "/login";
      }
    }
    return Promise.reject(err);
  }
);

export function formatApiError(detail) {
  if (detail == null) return "Something went wrong.";
  if (typeof detail === "string") return detail;
  if (Array.isArray(detail))
    return detail.map((e) => (e?.msg ? e.msg : JSON.stringify(e))).join(" ");
  if (detail?.msg) return detail.msg;
  // Structured 400/409s ({message, code, ...}) from the workflow gates and
  // other validators — used to render as "[object Object]".
  if (detail?.message) return detail.message;
  return String(detail);
}

export default api;
