// Colour and finish of a stock item, for the Stock filters (docs/STOCK_COLOUR_FINISH.md).
// An item carries its own `colour` and `finish` once someone sets them. Older items don't, so the filters read the
// colour and finish words from the item's material and name ("Walnut veneer, matte" → Walnut, Matte) until they do.

const COLOURS = [
  // two-word names first, so "off white" isn't read as "white"
  "off white", "dark grey", "light grey", "dark brown", "light brown", "rose gold", "navy blue", "sky blue",
  "bottle green", "olive green", "sage green", "wine red", "jet black",
  "white", "ivory", "cream", "beige", "grey", "gray", "charcoal", "black", "brown", "chocolate", "coffee",
  "walnut", "teak", "oak", "wenge", "natural", "honey", "gold", "golden", "silver", "champagne", "copper", "brass",
  "bronze", "blue", "navy", "teal", "turquoise", "aqua", "green", "olive", "sage", "emerald", "yellow", "mustard",
  "orange", "rust", "terracotta", "red", "maroon", "burgundy", "wine", "pink", "blush", "peach", "purple",
  "lavender", "violet", "tan", "camel", "taupe", "sand", "stone", "mocha",
];

const FINISHES = [
  "high gloss", "semi gloss", "powder coated", "powder coat", "brushed steel", "faux leather",
  "matte", "matt", "gloss", "glossy", "satin", "veneer", "laminate", "lacquer", "duco", "pu", "polished", "polish",
  "brushed", "chrome", "fabric", "velvet", "leather", "leatherette", "boucle", "suede", "linen", "marble", "glass",
  "metal", "cane", "rattan", "texture", "textured", "acrylic", "mirror", "rustic", "distressed", "antique",
];

const SAME = { gray: "grey", matt: "matte", glossy: "gloss", golden: "gold", polish: "polished", "powder coat": "powder coated",
  navy: "navy blue", wine: "wine red", "faux leather": "leatherette", textured: "texture" };

const title = (s) => String(s || "").trim().replace(/\s+/g, " ").toLowerCase()
  .replace(/\b([a-z])/g, (m) => m.toUpperCase()).replace(/\bPu\b/, "PU");

function firstWord(text, words) {
  const t = ` ${String(text || "").toLowerCase().replace(/[^a-z]+/g, " ")} `;
  for (const w of words) {
    if (t.includes(` ${w} `)) return title(SAME[w] || w);
  }
  return "";
}

/** The colour typed on the item, else the first colour word in its material, then its name ("" when none). */
export function colourOf(item) {
  if (!item) return "";
  if (String(item.colour || "").trim()) return title(item.colour);
  return firstWord(item.material_finish, COLOURS) || firstWord(item.name, COLOURS);
}

/** The finish typed on the item, else the first finish word in its material, then its name ("" when none). */
export function finishOf(item) {
  if (!item) return "";
  if (String(item.finish || "").trim()) return title(item.finish);
  return firstWord(item.material_finish, FINISHES) || firstWord(item.name, FINISHES);
}

/** Suggestions for the form: what the company's stock already uses, then the common names. */
export function suggestions(rows, kind) {
  const read = kind === "finish" ? finishOf : colourOf;
  const base = (kind === "finish" ? FINISHES : COLOURS).filter((w) => !SAME[w]).map(title);
  return Array.from(new Set([...(rows || []).map(read).filter(Boolean), ...base]));
}

/** {value: count} over the rows ("" = none), for the filter lists. */
export function counts(rows, kind) {
  const read = kind === "finish" ? finishOf : colourOf;
  const m = {};
  (rows || []).forEach((r) => { const v = read(r); m[v] = (m[v] || 0) + 1; });
  return m;
}
