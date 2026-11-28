// Brochure rebrand (pages/BrochureRebrand.jsx, docs/BROCHURE_REBRAND.md): which page of the made PDF is which.

/** The made PDF's pages in order, each as the original page it shows (our cover shows on the partner's cover's
 * place, page 0; our back cover on their last page's): pages left out, or replaced, aren't in it. */
export function resultOrder(count, drop, look) {
  const last = count - 1;
  const cover = !!(look?.cover?.on && look.cover.picture);
  const back = !!(look?.back?.on && look.back.picture && count > 1);
  const out = [];
  if (cover) out.push(look.cover.replace ? 0 : "cover");
  for (let k = 0; k < count; k += 1) {
    if (drop.includes(k)) continue;
    if (cover && look.cover.replace && k === 0) continue;
    if (back && look.back.replace && k === last) continue;
    out.push(k);
  }
  if (back) out.push(look.back.replace ? last : "back");
  return out;
}
