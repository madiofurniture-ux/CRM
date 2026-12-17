// Brochure rebrand (pages/BrochureRebrand.jsx, docs/BROCHURE_REBRAND.md): which page of the made PDF is which.

/** The made PDF's pages in order, each as the original page it shows (our cover shows on the partner's cover's
 * place, page 0; our back cover on their last page's): pages left out, or replaced, aren't in it. */
export function resultOrder(count, drop, look) {
  const last = count - 1;
  const cover = !!(look?.cover?.on && look.cover.picture);
  const back = !!(look?.back?.on && look.back.picture);
  const backReplaces = back && !!look.back.replace && count > 1; // a one-page brochure keeps its page and gains ours
  const out = [];
  if (cover) out.push(look.cover.replace ? 0 : "cover");
  for (let k = 0; k < count; k += 1) {
    if (drop.includes(k)) continue;
    if (cover && look.cover.replace && k === 0) continue;
    if (backReplaces && k === last) continue;
    out.push(k);
  }
  if (back) out.push(backReplaces ? last : "back");
  return out;
}

// The server's limits (backend/brochure_rebrand.py MAX_PAGES, catalogues.MAX_CATALOGUE_BYTES), checked here first so
// a brochure that can't be read is turned away before a long upload, with the reason.
export const MAX_BROCHURE_BYTES = 50 * 1024 * 1024;
export const MAX_BROCHURE_PAGES = 80;

const mb = (n) => `${(n / (1024 * 1024)).toFixed(1)} MB`;

/** Why this brochure can't be read, or "" when it can. `pages` is null when the browser couldn't count them. */
export function brochureProblem({ name = "", size = 0, pages = null, locked = false }) {
  if (!/\.pdf$/i.test(name)) return "Upload the partner's brochure as a PDF";
  if (size > MAX_BROCHURE_BYTES) {
    return `This brochure is ${mb(size)}; up to ${mb(MAX_BROCHURE_BYTES)} can be read. Make a smaller copy `
      + "(in Acrobat: File > Reduce File Size, or any online PDF compressor) and try again.";
  }
  if (locked) {
    return "This brochure is locked with a password. Ask the partner for an unlocked copy, "
      + "or open it and save a copy without the password, then try again.";
  }
  if (pages != null && pages > MAX_BROCHURE_PAGES) {
    return `This brochure has ${pages} pages; up to ${MAX_BROCHURE_PAGES} can be rebranded at once. `
      + `Split it into parts of ${MAX_BROCHURE_PAGES} pages or fewer and rebrand each part.`;
  }
  return "";
}

/** The words to show when reading or making a brochure fails: the server's reason when it gave one. */
export function rebrandError(e, fallback) {
  const detail = e?.response?.data?.detail;
  if (typeof detail === "string" && detail.trim()) return detail;
  if (detail?.message) return detail.message;
  if (e?.code === "ECONNABORTED") return `${fallback}: it took too long. Try again, or with a smaller copy of the brochure.`;
  if (!e?.response) return `${fallback}: the CRM couldn't be reached. Check the internet connection and try again.`;
  return `${fallback} (error ${e.response.status}).`;
}
