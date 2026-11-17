import api from "@/lib/api";

/**
 * The app shell's page-load read (GET /bootstrap): profile, company, Roles, business profile, guide progress and
 * linked accounts in one trip instead of six. Everyone who asks during the same sign-in shares the one request.
 * Resolves to the answer, or null when it could not be had (an older server, no connection, signed out): each
 * caller then makes its own call as before, so nothing depends on this being there.
 */
let inflight = null;

export function bootstrap() {
  if (!inflight) {
    inflight = Promise.resolve()
      .then(() => api.get("/bootstrap", { skipCache: true }))
      .then((r) => (r?.data?.user ? r.data : null))
      .catch(() => null);
  }
  return inflight;
}

/** Forget the answer: a new sign-in or a sign-out, so the next reader asks again. */
export function resetBootstrap() { inflight = null; }
