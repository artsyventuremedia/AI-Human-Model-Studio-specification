import { describe, expect, it } from "vitest";
import { brushPixels, hasMask, maskBounds, normalisePoint, renderStrokes, type Stroke } from "./mask";

const rect = { left: 10, top: 20, width: 200, height: 100 };

function fakeCtx() {
  const calls: string[] = [];
  const ctx = {
    globalCompositeOperation: "source-over",
    strokeStyle: "",
    fillStyle: "",
    lineWidth: 0,
    lineCap: "",
    lineJoin: "",
    save: () => calls.push("save"),
    restore: () => calls.push("restore"),
    clearRect: () => calls.push("clear"),
    fillRect: () => calls.push(`fillRect:${ctx.fillStyle}`),
    beginPath: () => calls.push("begin"),
    moveTo: () => calls.push("moveTo"),
    lineTo: () => calls.push("lineTo"),
    stroke: () => calls.push(`stroke:${ctx.strokeStyle}:${ctx.globalCompositeOperation}`),
    arc: () => calls.push("arc"),
    fill: () => calls.push(`fill:${ctx.fillStyle}`),
  };
  return { ctx: ctx as unknown as CanvasRenderingContext2D, calls };
}

describe("mask utilities", () => {
  it("normalises and clamps pointer coordinates", () => {
    expect(normalisePoint(110, 70, rect)).toEqual({ x: 0.5, y: 0.5 });
    expect(normalisePoint(0, 500, rect)).toEqual({ x: 0, y: 1 });
  });

  it("detects painted area and bounds, ignoring erase strokes", () => {
    const strokes: Stroke[] = [
      { points: [{ x: 0.2, y: 0.3 }, { x: 0.4, y: 0.5 }], size: 0.1, erase: false },
      { points: [{ x: 0.9, y: 0.9 }], size: 0.1, erase: true },
    ];
    expect(hasMask(strokes)).toBe(true);
    expect(hasMask([strokes[1]])).toBe(false);
    const b = maskBounds(strokes)!;
    expect(b.x0).toBeCloseTo(0.15);
    expect(b.y1).toBeCloseTo(0.55);
    expect(maskBounds([])).toBeNull();
  });

  it("scales the brush to the target width", () => {
    expect(brushPixels({ points: [], size: 0.05, erase: false }, 1024)).toBeCloseTo(51.2);
    expect(brushPixels({ points: [], size: 0, erase: false }, 1024)).toBe(1);
  });

  it("exports white-on-black and paints erase strokes black", () => {
    const { ctx, calls } = fakeCtx();
    renderStrokes(
      ctx,
      [
        { points: [{ x: 0.1, y: 0.1 }, { x: 0.2, y: 0.2 }], size: 0.05, erase: false },
        { points: [{ x: 0.5, y: 0.5 }], size: 0.05, erase: true },
      ],
      100,
      100,
      true,
    );
    expect(calls).toContain("fillRect:#000");
    expect(calls).toContain("stroke:#fff:source-over");
    expect(calls).toContain("fill:#000");
  });

  it("uses destination-out for erasing in the display overlay", () => {
    const { ctx, calls } = fakeCtx();
    renderStrokes(ctx, [{ points: [{ x: 0.1, y: 0.1 }, { x: 0.3, y: 0.3 }], size: 0.05, erase: true }], 100, 100, false);
    expect(calls.some((c) => c.endsWith(":destination-out"))).toBe(true);
    expect(calls.some((c) => c.startsWith("fillRect"))).toBe(false);
  });
});
