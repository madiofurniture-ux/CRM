import { dataUrlToFile, shrinkForUpload } from "./image";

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
  it("sends the original when the browser can't read the picture", async () => {
    const f = new File(["x".repeat(700_000)], "big.heic", { type: "image/heic" });
    expect(await shrinkForUpload(f, { timeoutMs: 50 })).toBe(f);
  });
});
