import { dataUrlToFile, shrinkForUpload, UnreadablePhotoError } from "./image";

describe("dataUrlToFile", () => {
  it("turns a data URL into a JPEG file with the original's name", () => {
    const f = dataUrlToFile("data:image/jpeg;base64,AAEC", "IMG_2001.HEIC");
    expect(f.name).toBe("IMG_2001.jpg");
    expect(f.type).toBe("image/jpeg");
    expect(f.size).toBe(3);
  });
});

describe("shrinkForUpload", () => {
  it("leaves a file that isn't a picture alone", async () => {
    const f = new File(["x"], "list.pdf", { type: "application/pdf" });
    expect(await shrinkForUpload(f)).toBe(f);
  });
  it("leaves a small picture alone", async () => {
    const f = new File(["x".repeat(1000)], "small.jpg", { type: "image/jpeg" });
    expect(await shrinkForUpload(f)).toBe(f);
  });
  it("sends a JPG as it is when the browser can't read it in time (the server shrinks it)", async () => {
    const f = new File(["x".repeat(700_000)], "big.jpg", { type: "image/jpeg" });
    expect(await shrinkForUpload(f, { timeoutMs: 50 })).toBe(f);
  });
  it("refuses a HEIC the browser can't read, small or big, instead of sending it to a server that can't either", async () => {
    const small = new File(["x"], "IMG_1.HEIC", { type: "image/heic" });
    await expect(shrinkForUpload(small, { timeoutMs: 50 })).rejects.toBeInstanceOf(UnreadablePhotoError);
    const big = new File(["x".repeat(700_000)], "IMG_2.HEIC", { type: "image/heic" });
    await expect(shrinkForUpload(big, { timeoutMs: 50 })).rejects.toThrow(/IMG_2\.HEIC.*Most Compatible/);
  });
});

describe("pictures phones send without a type", () => {
  it("are known by their name", () => {
    const { looksLikeImage } = require("./image");
    expect(looksLikeImage(new File(["x"], "IMG_20261219.jpg", { type: "" }))).toBe(true);
    expect(looksLikeImage(new File(["x"], "IMG_1.HEIC", { type: "" }))).toBe(true);
    expect(looksLikeImage(new File(["x"], "list.pdf", { type: "" }))).toBe(false);
    expect(looksLikeImage(new File(["x"], "a.png", { type: "image/png" }))).toBe(true);
    expect(looksLikeImage(null)).toBe(false);
  });
  it("a JPG with no type that the browser can't read in time still goes to the server", async () => {
    const f = new File(["x".repeat(700_000)], "IMG_9.jpg", { type: "" });
    expect(await shrinkForUpload(f, { timeoutMs: 50 })).toBe(f);
  });
});
