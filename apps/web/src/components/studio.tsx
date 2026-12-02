"use client";

import { AlertTriangle, Check, CheckCircle2, Clock, Download, Heart, Maximize2, Upload, XCircle } from "lucide-react";
import { useCallback, useEffect, useRef, useState } from "react";
import { useDropzone } from "react-dropzone";
import { Dialog } from "@/components/ui/overlays";
import { Badge, Button, Progress, Select, Spinner } from "@/components/ui/primitives";
import { api, downloadBlob, fileUrl } from "@/lib/api";
import { useAction, useApi, useJob } from "@/lib/hooks";
import type { ImageAsset, Job, ModelProfile, Paged } from "@/lib/types";
import { cn, TERMINAL, titleCase } from "@/lib/utils";

export function StatusBadge({ status }: { status: string }) {
  const tone =
    status === "succeeded" || status === "completed" || status === "active"
      ? "success"
      : status === "failed" || status === "blocked"
        ? "danger"
        : status === "running" || status === "generating"
          ? "info"
          : status === "cancelled" || status === "archived"
            ? "default"
            : "warning";
  return <Badge tone={tone}>{titleCase(status)}</Badge>;
}

/** Live job status card. Shows the queue message verbatim (e.g. "no worker online") and never fakes output. */
export function JobCard({ job, onCancel, compact }: { job: Job; onCancel?: () => void; compact?: boolean }) {
  const waiting = job.status === "queued" && /no .* worker/i.test(job.message);
  return (
    <div className={cn("rounded-xl border border-border bg-card p-3", waiting && "border-amber-500/40")}>
      <div className="flex items-center gap-2">
        {job.status === "running" ? <Spinner className="size-4" /> : job.status === "queued" ? <Clock className="size-4 text-amber-500" /> : job.status === "succeeded" ? <CheckCircle2 className="size-4 text-emerald-500" /> : <XCircle className="size-4 text-red-500" />}
        <span className="text-sm font-medium">{titleCase(job.job_type)}</span>
        <StatusBadge status={job.status} />
        {job.pool && <span className="text-xs text-muted-foreground">pool: {job.pool}</span>}
        {onCancel && !TERMINAL.has(job.status) && (
          <Button size="sm" variant="ghost" className="ml-auto" onClick={onCancel}>
            Cancel
          </Button>
        )}
      </div>
      {!TERMINAL.has(job.status) && <Progress className="mt-2" value={job.status === "running" ? job.progress : 0} />}
      {!compact && (job.message || job.error) && (
        <p className={cn("mt-2 text-xs", job.error ? "text-red-500" : waiting ? "text-amber-500" : "text-muted-foreground")}>
          {waiting && <AlertTriangle className="mr-1 inline size-3" />}
          {job.error || job.message}
        </p>
      )}
    </div>
  );
}

/** Tracks a job, renders progress then results; caller can act on images (select/compare). */
export function JobResults({
  jobId,
  selectable,
  selected,
  onToggle,
  onDone,
  columns = 4,
}: {
  jobId: string;
  selectable?: boolean;
  selected?: string[];
  onToggle?: (img: ImageAsset) => void;
  onDone?: (job: Job) => void;
  columns?: number;
}) {
  const { data: job } = useJob(jobId);
  const cancel = useAction(() => api.post(`/generation/jobs/${jobId}/cancel`), { invalidate: [`/generation/jobs/${jobId}`] });
  const notified = useRef(false);
  useEffect(() => {
    if (job && TERMINAL.has(job.status) && !notified.current) {
      notified.current = true;
      onDone?.(job);
    }
  }, [job, onDone]);
  if (!job) return <Spinner />;
  return (
    <div className="space-y-3">
      <JobCard job={job} onCancel={() => cancel.mutate(undefined)} />
      {job.status === "succeeded" && !job.images?.length && <p className="text-sm text-muted-foreground">Job finished without image outputs.</p>}
      {!!job.images?.length && <ImageGrid images={job.images} selectable={selectable} selected={selected} onToggle={onToggle} columns={columns} />}
    </div>
  );
}

export function QualityBadges({ img }: { img: ImageAsset }) {
  const q = img.quality ?? {};
  return (
    <div className="flex flex-wrap gap-1">
      {typeof q.identity_similarity === "number" && (
        <Badge tone={q.identity_similarity >= 0.72 ? "success" : "warning"} title="Identity similarity to approved references">
          ID {(q.identity_similarity * 100).toFixed(0)}%
        </Badge>
      )}
      {q.garment && (
        <Badge tone={q.garment.passed ? "success" : "danger"} title="Garment colour fidelity (CIEDE2000)">
          ΔE {q.garment.delta_e?.toFixed(1) ?? "?"}
        </Badge>
      )}
      {(q.flags ?? []).map((f) => (
        <Badge key={f} tone="warning">
          {titleCase(f)}
        </Badge>
      ))}
    </div>
  );
}

export function ImageCard({
  img,
  selected,
  onClick,
  onOpen,
  footer,
}: {
  img: ImageAsset;
  selected?: boolean;
  onClick?: () => void;
  onOpen?: () => void;
  footer?: React.ReactNode;
}) {
  return (
    <div className={cn("group relative overflow-hidden rounded-xl border bg-card", selected ? "border-primary ring-2 ring-primary" : "border-border")}>
      <button type="button" className="block w-full" onClick={onClick ?? onOpen} aria-label="Select image">
        <img src={fileUrl(img.thumbnail_url || img.url)} alt="" loading="lazy" className="checkerboard aspect-[3/4] w-full object-cover" />
      </button>
      {selected && (
        <span className="absolute left-2 top-2 flex size-6 items-center justify-center rounded-full bg-primary text-white">
          <Check className="size-4" />
        </span>
      )}
      {img.is_favorite && <Heart className="absolute right-2 top-2 size-4 fill-fuchsia-500 text-fuchsia-500" />}
      {onOpen && onClick && (
        <button type="button" onClick={onOpen} className="absolute bottom-2 right-2 rounded-lg bg-black/60 p-1.5 text-white opacity-0 transition group-hover:opacity-100" aria-label="Open">
          <Maximize2 className="size-4" />
        </button>
      )}
      <div className="space-y-1 p-2">
        <QualityBadges img={img} />
        {footer}
      </div>
    </div>
  );
}

export function ImageGrid({
  images,
  selectable,
  selected = [],
  onToggle,
  columns = 4,
  footer,
}: {
  images: ImageAsset[];
  selectable?: boolean;
  selected?: string[];
  onToggle?: (img: ImageAsset) => void;
  columns?: number;
  footer?: (img: ImageAsset) => React.ReactNode;
}) {
  const [open, setOpen] = useState<ImageAsset | null>(null);
  const cols = { 2: "sm:grid-cols-2", 3: "sm:grid-cols-3", 4: "sm:grid-cols-3 xl:grid-cols-4", 5: "sm:grid-cols-4 xl:grid-cols-5", 6: "sm:grid-cols-4 xl:grid-cols-6" }[columns] ?? "sm:grid-cols-4";
  return (
    <>
      <div className={cn("grid grid-cols-2 gap-3", cols)}>
        {images.map((img) => (
          <ImageCard
            key={img.id}
            img={img}
            selected={selected.includes(img.id)}
            onClick={selectable && onToggle ? () => onToggle(img) : undefined}
            onOpen={() => setOpen(img)}
            footer={footer?.(img)}
          />
        ))}
      </div>
      <Lightbox img={open} onClose={() => setOpen(null)} />
    </>
  );
}

export function Lightbox({ img, onClose }: { img: ImageAsset | null; onClose: () => void }) {
  const download = async () => {
    if (!img) return;
    const blob = await fetch(fileUrl(img.url)).then((r) => r.blob());
    await downloadBlob(blob, `${img.id}.png`);
  };
  return (
    <Dialog open={!!img} onOpenChange={(o) => !o && onClose()} title={img ? `${titleCase(String(img.meta?.job_type ?? img.kind))} · ${img.width}×${img.height}` : ""} wide
      footer={<Button variant="outline" onClick={download}><Download /> Download</Button>}>
      {img && (
        <div className="space-y-3">
          <img src={fileUrl(img.url)} alt="" className="checkerboard mx-auto max-h-[70vh] rounded-lg object-contain" />
          <QualityBadges img={img} />
          <p className="text-xs text-muted-foreground">AI-generated · seed {img.seed ?? "—"} · {img.id}</p>
        </div>
      )}
    </Dialog>
  );
}

/** Before/after comparison with a draggable divider. */
export function CompareSlider({ before, after, className }: { before: string; after: string; className?: string }) {
  const [pos, setPos] = useState(50);
  return (
    <div className={cn("relative select-none overflow-hidden rounded-xl border border-border", className)}>
      <img src={after} alt="After" className="checkerboard block w-full" />
      <div className="absolute inset-0 overflow-hidden" style={{ clipPath: `inset(0 ${100 - pos}% 0 0)` }}>
        <img src={before} alt="Before" className="block h-full w-full object-cover" />
      </div>
      <div className="pointer-events-none absolute inset-y-0 w-0.5 bg-white shadow" style={{ left: `${pos}%` }} />
      <span className="absolute left-2 top-2 rounded bg-black/60 px-2 py-0.5 text-xs text-white">Before</span>
      <span className="absolute right-2 top-2 rounded bg-black/60 px-2 py-0.5 text-xs text-white">After</span>
      <input aria-label="Comparison position" type="range" min={0} max={100} value={pos} onChange={(e) => setPos(Number(e.target.value))} className="absolute inset-x-4 bottom-3 accent-white" />
    </div>
  );
}

export function Dropzone({ onFiles, accept = { "image/*": [".png", ".jpg", ".jpeg", ".webp"] }, multiple, label, compact }: { onFiles: (files: File[]) => void; accept?: Record<string, string[]>; multiple?: boolean; label?: string; compact?: boolean }) {
  const onDrop = useCallback((f: File[]) => f.length && onFiles(f), [onFiles]);
  const { getRootProps, getInputProps, isDragActive } = useDropzone({ onDrop, accept, multiple, maxSize: 25 * 1024 * 1024 });
  return (
    <div
      {...getRootProps()}
      className={cn(
        "flex cursor-pointer flex-col items-center justify-center gap-2 rounded-xl border-2 border-dashed border-border text-center text-sm text-muted-foreground transition-colors hover:border-primary/60",
        compact ? "p-4" : "p-8",
        isDragActive && "border-primary bg-primary/5",
      )}
    >
      <input {...getInputProps()} />
      <Upload className="size-6" />
      <p>{label ?? "Drag & drop images here, or click to browse"}</p>
      <p className="text-xs">PNG, JPEG or WebP · up to 25 MB</p>
    </div>
  );
}

/** Pick an existing generated image from the gallery. */
export function ImagePicker({ open, onOpenChange, onPick, filter }: { open: boolean; onOpenChange: (o: boolean) => void; onPick: (img: ImageAsset) => void; filter?: { model_id?: string } }) {
  const [page, setPage] = useState(0);
  const { data, isLoading } = useApi<Paged<ImageAsset>>(open ? "/assets/images" : null, { limit: 24, offset: page * 24, kind: "image", ...filter });
  return (
    <Dialog open={open} onOpenChange={onOpenChange} title="Choose an image" wide
      footer={<>
        <Button variant="outline" size="sm" disabled={page === 0} onClick={() => setPage((p) => p - 1)}>Previous</Button>
        <Button variant="outline" size="sm" disabled={!data || (page + 1) * 24 >= data.total} onClick={() => setPage((p) => p + 1)}>Next</Button>
      </>}>
      {isLoading && <Spinner />}
      {data && !data.items.length && <p className="text-sm text-muted-foreground">No images yet — generate some first.</p>}
      <div className="grid grid-cols-3 gap-2 sm:grid-cols-4 lg:grid-cols-6">
        {data?.items.map((img) => (
          <button key={img.id} onClick={() => { onPick(img); onOpenChange(false); }} className="overflow-hidden rounded-lg border border-border hover:ring-2 hover:ring-primary">
            <img src={fileUrl(img.thumbnail_url || img.url)} alt="" className="aspect-[3/4] w-full object-cover" />
          </button>
        ))}
      </div>
    </Dialog>
  );
}

export function useModels(status?: string) {
  return useApi<ModelProfile[]>("/models", status ? { status } : undefined);
}

export function ModelSelect({ value, onChange, placeholder = "Select a saved model" }: { value: string; onChange: (id: string) => void; placeholder?: string }) {
  const { data } = useModels();
  return <Select value={value} onChange={(e) => onChange(e.target.value)} placeholder={placeholder} options={(data ?? []).map((m) => ({ value: m.id, label: `${m.name} · ${m.model_code}` }))} />;
}

export function ModelChip({ model }: { model: ModelProfile }) {
  return (
    <div className="flex items-center gap-2">
      {model.cover_url ? <img src={fileUrl(model.cover_url)} alt="" className="size-8 rounded-full object-cover" /> : <div className="size-8 rounded-full bg-muted" />}
      <div className="leading-tight">
        <p className="text-sm font-medium">{model.name}</p>
        <p className="text-xs text-muted-foreground">{model.model_code}</p>
      </div>
    </div>
  );
}

export function PolicyNotice() {
  return (
    <p className="rounded-lg border border-border bg-muted/40 p-3 text-xs text-muted-foreground">
      Responsible use: only fictional adults (21+ appearance), no explicit or intimate content, no impersonation of real people. Real-person
      references require verified consent. All outputs are labelled as AI-generated.
    </p>
  );
}
