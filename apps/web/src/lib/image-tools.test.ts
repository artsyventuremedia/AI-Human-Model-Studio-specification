import { describe, expect, it } from "vitest";
import { ASPECT_PRESETS, centerCropForAspect, convertedFilename, extensionFor, fitWithin, formatBytes, generationSize, MIME } from "./image-tools";

describe("format conversion helpers", () => {
  it("maps formats to mime types and extensions", () => {
    expect(MIME.webp).toBe("image/webp");
    expect(extensionFor("jpeg")).toBe("jpg");
    expect(convertedFilename("look.final.png", "jpeg")).toBe("look.final.jpg");
    expect(convertedFilename("noext", "webp")).toBe("noext.webp");
    expect(convertedFilename(".png", "png")).toBe("image.png");
  });

  it("fits within bounds without upscaling by default", () => {
    expect(fitWithin({ width: 2000, height: 1000 }, { width: 1000, height: 1000 })).toEqual({ width: 1000, height: 500 });
    expect(fitWithin({ width: 400, height: 300 }, { width: 1000, height: 1000 })).toEqual({ width: 400, height: 300 });
    expect(fitWithin({ width: 400, height: 300 }, { width: 800, height: 800 }, true)).toEqual({ width: 800, height: 600 });
  });

  it("computes centred crops for an aspect ratio", () => {
    expect(centerCropForAspect({ width: 1000, height: 1000 }, 3 / 4)).toEqual({ x: 125, y: 0, width: 750, height: 1000 });
    expect(centerCropForAspect({ width: 1200, height: 800 }, 1)).toEqual({ x: 200, y: 0, width: 800, height: 800 });
    expect(centerCropForAspect({ width: 800, height: 1600 }, 1)).toEqual({ x: 0, y: 400, width: 800, height: 800 });
  });

  it("produces API-valid generation sizes (multiples of 8 within 512-1536)", () => {
    for (const p of ASPECT_PRESETS) {
      const s = generationSize(p.aspect);
      expect(s.width % 8).toBe(0);
      expect(s.height % 8).toBe(0);
      expect(Math.min(s.width, s.height)).toBeGreaterThanOrEqual(512);
      expect(Math.max(s.width, s.height)).toBeLessThanOrEqual(1536);
    }
    expect(generationSize(1)).toEqual({ width: 1152, height: 1152 });
  });

  it("formats bytes", () => {
    expect(formatBytes(0)).toBe("0 B");
    expect(formatBytes(1536)).toBe("1.5 KB");
    expect(formatBytes(5 * 1024 ** 3)).toBe("5.0 GB");
  });
});
