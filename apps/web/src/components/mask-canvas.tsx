"use client";

import { Brush, Eraser, Trash2, Undo2 } from "lucide-react";
import { useCallback, useEffect, useRef, useState } from "react";
import { Button } from "@/components/ui/primitives";
import { normalisePoint, renderStrokes, type Stroke } from "@/lib/mask";
import { cn } from "@/lib/utils";

/** Paint a mask over an image. Strokes are kept in normalised coordinates so the export can match source resolution. */
export function MaskCanvas({ src, strokes, onChange, enabled }: { src: string; strokes: Stroke[]; onChange: (s: Stroke[]) => void; enabled: boolean }) {
  const canvasRef = useRef<HTMLCanvasElement>(null);
  const imgRef = useRef<HTMLImageElement>(null);
  const drawing = useRef<Stroke | null>(null);
  const [size, setSize] = useState(0.04);
  const [erase, setErase] = useState(false);
  const [dims, setDims] = useState({ w: 0, h: 0 });

  const redraw = useCallback((list: Stroke[]) => {
    const c = canvasRef.current;
    if (!c) return;
    const ctx = c.getContext("2d");
    if (ctx) renderStrokes(ctx, list, c.width, c.height, false);
  }, []);

  useEffect(() => {
    const img = imgRef.current;
    if (!img) return;
    const ro = new ResizeObserver(() => setDims({ w: img.clientWidth, h: img.clientHeight }));
    ro.observe(img);
    return () => ro.disconnect();
  }, [src]);

  useEffect(() => {
    const c = canvasRef.current;
    if (!c || !dims.w) return;
    c.width = dims.w;
    c.height = dims.h;
    redraw(strokes);
  }, [dims, strokes, redraw]);

  const point = (e: React.PointerEvent) => normalisePoint(e.clientX, e.clientY, canvasRef.current!.getBoundingClientRect());
  const down = (e: React.PointerEvent) => {
    if (!enabled) return;
    (e.target as HTMLElement).setPointerCapture(e.pointerId);
    drawing.current = { points: [point(e)], size, erase };
    redraw([...strokes, drawing.current]);
  };
  const move = (e: React.PointerEvent) => {
    if (!drawing.current) return;
    drawing.current.points.push(point(e));
    redraw([...strokes, drawing.current]);
  };
  const up = () => {
    if (!drawing.current) return;
    onChange([...strokes, drawing.current]);
    drawing.current = null;
  };

  return (
    <div className="space-y-2">
      {enabled && (
        <div className="flex flex-wrap items-center gap-2">
          <Button size="sm" variant={erase ? "outline" : "default"} onClick={() => setErase(false)}><Brush /> Brush</Button>
          <Button size="sm" variant={erase ? "default" : "outline"} onClick={() => setErase(true)}><Eraser /> Eraser</Button>
          <label className="flex items-center gap-2 text-xs text-muted-foreground">Size
            <input type="range" min={0.005} max={0.15} step={0.005} value={size} onChange={(e) => setSize(Number(e.target.value))} className="accent-[var(--primary)]" />
          </label>
          <Button size="sm" variant="ghost" disabled={!strokes.length} onClick={() => onChange(strokes.slice(0, -1))}><Undo2 /> Undo</Button>
          <Button size="sm" variant="ghost" disabled={!strokes.length} onClick={() => onChange([])}><Trash2 /> Clear</Button>
        </div>
      )}
      <div className="relative inline-block max-w-full">
        <img ref={imgRef} src={src} alt="Source" crossOrigin="anonymous" className="checkerboard block max-h-[70vh] max-w-full rounded-lg" onLoad={(e) => setDims({ w: e.currentTarget.clientWidth, h: e.currentTarget.clientHeight })} />
        <canvas
          ref={canvasRef}
          className={cn("absolute left-0 top-0 rounded-lg", enabled ? "cursor-crosshair touch-none" : "pointer-events-none")}
          onPointerDown={down}
          onPointerMove={move}
          onPointerUp={up}
          onPointerLeave={up}
        />
      </div>
    </div>
  );
}
