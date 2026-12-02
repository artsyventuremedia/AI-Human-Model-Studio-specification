/** Client-side image utilities: format conversion, crop, resize, aspect presets. Pure helpers are unit-tested. */

export type ExportFormat = "png" | "jpeg" | "webp";

export const MIME: Record<ExportFormat, string> = { png: "image/png", jpeg: "image/jpeg", webp: "image/webp" };

export function extensionFor(format: ExportFormat): string {
  return format === "jpeg" ? "jpg" : format;
}

export function convertedFilename(name: string, format: ExportFormat): string {
  const base = name.replace(/\.[a-z0-9]+$/i, "") || "image";
  return `${base}.${extensionFor(format)}`;
}

export interface Size {
  width: number;
  height: number;
}

/** Fit inside max box keeping aspect ratio, never upscaling unless allowUpscale. */
export function fitWithin(src: Size, max: Size, allowUpscale = false): Size {
  const scale = Math.min(max.width / src.width, max.height / src.height, allowUpscale ? Infinity : 1);
  return { width: Math.max(1, Math.round(src.width * scale)), height: Math.max(1, Math.round(src.height * scale)) };
}

export interface CropRect {
  x: number;
  y: number;
  width: number;
  height: number;
}

/** Largest centred crop with the requested aspect ratio (w/h). */
export function centerCropForAspect(src: Size, aspect: number): CropRect {
  const srcAspect = src.width / src.height;
  if (srcAspect > aspect) {
    const width = Math.round(src.height * aspect);
    return { x: Math.round((src.width - width) / 2), y: 0, width, height: src.height };
  }
  const height = Math.round(src.width / aspect);
  return { x: 0, y: Math.round((src.height - height) / 2), width: src.width, height };
}

/** Generation sizes must be multiples of 8 within the API's 512–1536 range. */
export function generationSize(aspect: number, longSide = 1152): Size {
  const clamp = (v: number) => Math.min(1536, Math.max(512, Math.round(v / 8) * 8));
  return aspect >= 1
    ? { width: clamp(longSide), height: clamp(longSide / aspect) }
    : { width: clamp(longSide * aspect), height: clamp(longSide) };
}

export const ASPECT_PRESETS: { id: string; label: string; aspect: number }[] = [
  { id: "1:1", label: "Square 1:1 (marketplace)", aspect: 1 },
  { id: "4:5", label: "Portrait 4:5 (Instagram)", aspect: 4 / 5 },
  { id: "3:4", label: "Portrait 3:4 (catalogue)", aspect: 3 / 4 },
  { id: "2:3", label: "Portrait 2:3", aspect: 2 / 3 },
  { id: "9:16", label: "Story 9:16", aspect: 9 / 16 },
  { id: "16:9", label: "Landscape 16:9", aspect: 16 / 9 },
];

export function loadImage(src: string): Promise<HTMLImageElement> {
  return new Promise((resolve, reject) => {
    const img = new Image();
    img.crossOrigin = "anonymous";
    img.onload = () => resolve(img);
    img.onerror = () => reject(new Error("Could not load image"));
    img.src = src;
  });
}

export function canvasToBlob(canvas: HTMLCanvasElement, format: ExportFormat, quality = 0.92): Promise<Blob> {
  return new Promise((resolve, reject) =>
    canvas.toBlob((b) => (b ? resolve(b) : reject(new Error("Encoding failed"))), MIME[format], quality),
  );
}

/** Crop + resize + convert in one pass. */
export async function transformImage(
  src: string,
  opts: { crop?: CropRect; width?: number; height?: number; format: ExportFormat; quality?: number },
): Promise<Blob> {
  const img = await loadImage(src);
  const crop = opts.crop ?? { x: 0, y: 0, width: img.naturalWidth, height: img.naturalHeight };
  const canvas = document.createElement("canvas");
  canvas.width = opts.width ?? crop.width;
  canvas.height = opts.height ?? crop.height;
  const ctx = canvas.getContext("2d");
  if (!ctx) throw new Error("Canvas unsupported");
  if (opts.format === "jpeg") {
    ctx.fillStyle = "#ffffff"; // JPEG has no alpha
    ctx.fillRect(0, 0, canvas.width, canvas.height);
  }
  ctx.imageSmoothingQuality = "high";
  ctx.drawImage(img, crop.x, crop.y, crop.width, crop.height, 0, 0, canvas.width, canvas.height);
  return canvasToBlob(canvas, opts.format, opts.quality);
}

export function formatBytes(n: number | null | undefined): string {
  if (!n) return "0 B";
  const units = ["B", "KB", "MB", "GB", "TB"];
  const i = Math.min(units.length - 1, Math.floor(Math.log(n) / Math.log(1024)));
  return `${(n / 1024 ** i).toFixed(i === 0 ? 0 : 1)} ${units[i]}`;
}
