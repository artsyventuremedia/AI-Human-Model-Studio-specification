/**
 * Mask painting utilities for inpainting / object removal.
 * The editor paints on a display-sized canvas; the exported mask is rendered at the source image resolution
 * as a single-channel-style PNG: white = edit region, black = keep.
 */

export interface Stroke {
  points: { x: number; y: number }[]; // normalised 0..1 coordinates
  size: number; // brush diameter as a fraction of image width
  erase: boolean;
}

export function normalisePoint(clientX: number, clientY: number, rect: { left: number; top: number; width: number; height: number }) {
  return {
    x: Math.min(1, Math.max(0, (clientX - rect.left) / rect.width)),
    y: Math.min(1, Math.max(0, (clientY - rect.top) / rect.height)),
  };
}

/** Brush diameter in pixels for a target canvas width. */
export function brushPixels(stroke: Stroke, width: number): number {
  return Math.max(1, stroke.size * width);
}

/** Draws strokes. `forExport` renders opaque white-on-black; otherwise a translucent overlay for display. */
export function renderStrokes(
  ctx: CanvasRenderingContext2D,
  strokes: Stroke[],
  width: number,
  height: number,
  forExport: boolean,
) {
  ctx.save();
  ctx.clearRect(0, 0, width, height);
  if (forExport) {
    ctx.fillStyle = "#000";
    ctx.fillRect(0, 0, width, height);
  }
  ctx.lineCap = "round";
  ctx.lineJoin = "round";
  for (const s of strokes) {
    if (s.points.length === 0) continue;
    ctx.globalCompositeOperation = s.erase && !forExport ? "destination-out" : "source-over";
    const colour = forExport ? (s.erase ? "#000" : "#fff") : "rgba(236, 72, 153, 0.55)";
    ctx.strokeStyle = colour;
    ctx.fillStyle = colour;
    ctx.lineWidth = brushPixels(s, width);
    if (s.points.length === 1) {
      const p = s.points[0];
      ctx.beginPath();
      ctx.arc(p.x * width, p.y * height, ctx.lineWidth / 2, 0, Math.PI * 2);
      ctx.fill();
      continue;
    }
    ctx.beginPath();
    ctx.moveTo(s.points[0].x * width, s.points[0].y * height);
    for (const p of s.points.slice(1)) ctx.lineTo(p.x * width, p.y * height);
    ctx.stroke();
  }
  ctx.restore();
}

/** True when at least one painting (non-erase) stroke exists. */
export function hasMask(strokes: Stroke[]): boolean {
  return strokes.some((s) => !s.erase && s.points.length > 0);
}

/** Bounding box of painted strokes in normalised coordinates (useful for previews / validation). */
export function maskBounds(strokes: Stroke[]): { x0: number; y0: number; x1: number; y1: number } | null {
  const pts = strokes.filter((s) => !s.erase).flatMap((s) => s.points.map((p) => ({ ...p, r: s.size / 2 })));
  if (!pts.length) return null;
  return {
    x0: Math.max(0, Math.min(...pts.map((p) => p.x - p.r))),
    y0: Math.max(0, Math.min(...pts.map((p) => p.y - p.r))),
    x1: Math.min(1, Math.max(...pts.map((p) => p.x + p.r))),
    y1: Math.min(1, Math.max(...pts.map((p) => p.y + p.r))),
  };
}

export async function exportMask(strokes: Stroke[], width: number, height: number): Promise<Blob> {
  const canvas = document.createElement("canvas");
  canvas.width = width;
  canvas.height = height;
  const ctx = canvas.getContext("2d");
  if (!ctx) throw new Error("Canvas unsupported");
  renderStrokes(ctx, strokes, width, height, true);
  return new Promise((resolve, reject) => canvas.toBlob((b) => (b ? resolve(b) : reject(new Error("mask export failed"))), "image/png"));
}
