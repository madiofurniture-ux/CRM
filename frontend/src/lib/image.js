/**
 * Shrink a captured photo to a small JPEG data URL before it is stored.
 *
 * Site photos come straight off a phone camera at 3–8 MB. Storing those raw
 * would blow past MongoDB's 16 MB document limit within a few shots and make
 * every survey load painfully slow over mobile data. We downscale to a long
 * edge of ~900px and re-encode as JPEG, which keeps a window/door opening
 * perfectly legible at roughly 60–120 KB.
 */
export function shrinkImage(file, maxPx = 900, quality = 0.72) {
  if (!file) return Promise.reject(new Error("No file"));
  if (!looksLikeImage(file)) return Promise.reject(new Error("Not an image"));
  return decodePicture(file).then(({ source, width, height, release }) => {
    try {
      let w = width;
      let h = height;
      if (!w || !h) throw new Error("Could not decode that image");
      if (w > maxPx || h > maxPx) {
        const scale = maxPx / Math.max(w, h);
        w = Math.round(w * scale);
        h = Math.round(h * scale);
      }
      const canvas = document.createElement("canvas");
      canvas.width = w;
      canvas.height = h;
      const ctx = canvas.getContext("2d");
      if (!ctx) throw new Error("Could not decode that image");
      // white matte: JPEG has no alpha, and PNGs with transparency would
      // otherwise composite onto black.
      ctx.fillStyle = "#fff";
      ctx.fillRect(0, 0, w, h);
      ctx.drawImage(source, 0, 0, w, h);
      let out = canvas.toDataURL("image/jpeg", quality);
      // Very large originals can still land big; step down once more.
      if (out.length > 400_000) out = canvas.toDataURL("image/jpeg", 0.55);
      if (!/^data:image\/jpeg/.test(out)) throw new Error("Could not decode that image");
      return out;
    } finally { release(); }
  });
}

/** Picture file names the phone may hand over with no type at all (some Android galleries and file apps do). */
const PICTURE_NAME = /\.(jpe?g|jfif|png|webp|gif|bmp|heic|heif|avif)$/i;

/** A file that is a picture: by its type, or (when the phone sent no type) by its name. */
export function looksLikeImage(file) {
  if (!file) return false;
  if (/^image\//.test(file.type || "")) return true;
  return !file.type && PICTURE_NAME.test(file.name || "");
}

/**
 * Decode a picture for drawing. createImageBitmap reads the file straight into a bitmap (and turns a phone photo
 * upright); it needs no 10 MB data URL in memory, which is what made big camera photos fail on lower-end phones.
 * Older browsers fall back to an <img> over an object URL, then over a data URL.
 */
function decodePicture(file) {
  if (typeof createImageBitmap === "function") {
    return createImageBitmap(file, { imageOrientation: "from-image" })
      .then((bmp) => ({ source: bmp, width: bmp.width, height: bmp.height, release: () => bmp.close?.() }))
      .catch(() => decodeWithImg(file));
  }
  return decodeWithImg(file);
}

function decodeWithImg(file) {
  return new Promise((resolve, reject) => {
    const img = new Image();
    let url = "";
    const release = () => { if (url) { try { URL.revokeObjectURL(url); } catch { /* already gone */ } url = ""; } };
    img.onerror = () => { release(); reject(new Error("Could not decode that image")); };
    img.onload = () => resolve({ source: img, width: img.naturalWidth || img.width, height: img.naturalHeight || img.height, release });
    if (typeof URL !== "undefined" && typeof URL.createObjectURL === "function") {
      try { url = URL.createObjectURL(file); img.src = url; return; } catch { url = ""; }
    }
    const reader = new FileReader();
    reader.onerror = () => reject(new Error("Could not read that file"));
    reader.onload = () => { img.src = reader.result; };
    reader.readAsDataURL(file);
  });
}

/**
 * shrinkImage, then once more at a smaller size if the phone ran out of room for the first try (a 50-megapixel
 * camera photo on a low-memory phone). Used for the stock picture on a new item.
 */
export async function shrinkPhoto(file, maxPx = 1800, quality = 0.9) {
  try { return await shrinkImage(file, maxPx, quality); }
  catch (e) {
    if (!looksLikeImage(file)) throw e;
    return shrinkImage(file, Math.min(1200, maxPx), 0.82);
  }
}

/** Rough decoded size of a data URL, for showing the user what they're storing. */
export function dataUrlKb(dataUrl) {
  if (!dataUrl) return 0;
  const b64 = String(dataUrl).split(",")[1] || "";
  return Math.round((b64.length * 3) / 4 / 1024);
}

/** A data URL (from shrinkImage) back to a File, for a multipart upload. */
export function dataUrlToFile(dataUrl, name = "photo.jpg") {
  const [head, b64 = ""] = String(dataUrl || "").split(",");
  const type = (head.match(/^data:([^;]+)/) || [])[1] || "image/jpeg";
  const bin = atob(b64);
  const bytes = new Uint8Array(bin.length);
  for (let i = 0; i < bin.length; i += 1) bytes[i] = bin.charCodeAt(i);
  const base = String(name || "photo").replace(/\.[^.]+$/, "") || "photo";
  return new File([bytes], `${base}.jpg`, { type });
}

/** Picture types the stock-picture upload reads (JPG, PNG, WebP); anything else must be converted on the phone. */
const SERVER_READS = /^image\/(jpeg|png|webp)$/i;

/** A photo the browser couldn't turn into a JPEG and the server can't read either (an iPhone HEIC, for example). */
export class UnreadablePhotoError extends Error {
  constructor(file) {
    super(`${file?.name || "That photo"} is in a format that can't be read here. Set the camera to "Most Compatible" (JPEG) or pick another photo.`);
    this.name = "UnreadablePhotoError";
  }
}

/**
 * Make a phone photo small before it is uploaded (stock pictures: docs/STOCK_PICTURES.md "Taking pictures with the
 * phone camera"). A camera shot is 3–8 MB; this sends a JPEG of at most `maxPx` on the long side (a few hundred KB),
 * which uploads fast on mobile data and keeps the server's memory low. The server still cleans it up and stores
 * ≤1000 px, so 1600 px leaves room for its border trim. A JPG / PNG / WebP already small enough, or one the browser
 * can't decode in time, goes as it is (the server checks and shrinks it as before). Any other picture type (HEIC …) is
 * always converted to JPEG, whatever its size; if the browser can't read it, this throws UnreadablePhotoError rather
 * than send a file the server would refuse.
 */
export async function shrinkForUpload(file, { maxPx = 1600, quality = 0.85, skipBelowBytes = 600_000, timeoutMs = 20_000 } = {}) {
  if (!looksLikeImage(file)) return file;
  const serverReads = SERVER_READS.test(file.type || "") || (!file.type && /\.(jpe?g|jfif|png|webp)$/i.test(file.name || ""));
  if (serverReads && file.size && file.size <= skipBelowBytes) return file;
  let out;
  try {
    const url = await Promise.race([
      shrinkImage(file, maxPx, quality),
      new Promise((_, reject) => setTimeout(() => reject(new Error("too slow")), timeoutMs)),
    ]);
    out = dataUrlToFile(url, file.name);
  } catch {
    if (serverReads) return file;
    throw new UnreadablePhotoError(file);
  }
  if (!serverReads) return out;
  return out.size && out.size < (file.size || Infinity) ? out : file;
}
