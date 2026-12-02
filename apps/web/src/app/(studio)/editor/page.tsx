"use client";

import { Crop, Download, History, ImagePlus, Wand2 } from "lucide-react";
import { useSearchParams } from "next/navigation";
import { useEffect, useState } from "react";
import { MaskCanvas } from "@/components/mask-canvas";
import { CompareSlider, Dropzone, ImagePicker, JobResults } from "@/components/studio";
import { Badge, Button, Card, CardBody, CardHeader, EmptyState, Field, Input, PageHeader, Range, Select, Textarea } from "@/components/ui/primitives";
import { api, downloadBlob, fileUrl } from "@/lib/api";
import { toast, useAction, useApi } from "@/lib/hooks";
import { ASPECT_PRESETS, centerCropForAspect, convertedFilename, transformImage, type ExportFormat } from "@/lib/image-tools";
import { exportMask, hasMask, type Stroke } from "@/lib/mask";
import type { ImageAsset, Job, Presets } from "@/lib/types";
import { timeAgo, titleCase } from "@/lib/utils";

const OPS = [
  { id: "inpaint", label: "Inpaint (masked edit)", mask: true, prompt: true },
  { id: "remove_object", label: "Remove object", mask: true },
  { id: "outpaint", label: "Outpaint (extend canvas)", prompt: true },
  { id: "remove_background", label: "Remove background" },
  { id: "replace_background", label: "Replace background", prompt: true },
  { id: "face_refine", label: "Face & hair refinement", prompt: true },
  { id: "restore", label: "Restore / clean up" },
  { id: "upscale", label: "Upscale (super-resolution)" },
  { id: "relight", label: "Lighting & colour correction" },
  { id: "variation", label: "Variations", prompt: true },
  { id: "img2img", label: "Image-to-image transform", prompt: true },
] as const;
type OpId = (typeof OPS)[number]["id"];

interface Source { url: string; width: number; height: number; image_id?: string; upload_key?: string; name: string }

export default function EditorPage() {
  const params = useSearchParams();
  const { data: presets } = useApi<Presets>("/presets");
  const [source, setSource] = useState<Source | null>(null);
  const [picker, setPicker] = useState(false);
  const [op, setOp] = useState<OpId>("inpaint");
  const [strokes, setStrokes] = useState<Stroke[]>([]);
  const [f, setF] = useState({ prompt: "", negative_prompt: "", strength: 0.75, num_images: 1, scale: 2, background: "", lighting: "softbox", seed: "" });
  const [expand, setExpand] = useState({ left: 0, right: 0, top: 0, bottom: 0 });
  const [jobs, setJobs] = useState<string[]>([]);
  const [after, setAfter] = useState<ImageAsset | null>(null);
  const [tool, setTool] = useState({ aspect: "original", width: "", format: "png" as ExportFormat });
  const opDef = OPS.find((o) => o.id === op)!;

  const initial = params.get("image");
  const { data: initialImg } = useApi<ImageAsset>(initial ? `/assets/images/${initial}` : null);
  useEffect(() => {
    if (initialImg) setSource({ url: fileUrl(initialImg.url), width: initialImg.width, height: initialImg.height, image_id: initialImg.id, name: initialImg.id });
  }, [initialImg]);
  const history = useApi<{ id: string; operation: string; job_id: string | null; result_image_id: string | null; created_at: string; params: Record<string, unknown> }[]>(
    source?.image_id ? "/editor/edits" : null, { image_id: source?.image_id });

  const pick = (img: ImageAsset) => { setSource({ url: fileUrl(img.url), width: img.width, height: img.height, image_id: img.id, name: img.id }); setStrokes([]); setAfter(null); };
  const upload = useAction(async (file: File) => {
    const d = new FormData();
    d.append("file", file);
    d.append("purpose", "edit");
    return api.upload<{ key: string; url: string; width: number; height: number }>("/assets/uploads/image", d).then((r) => ({ ...r, name: file.name }));
  }, { onSuccess: (r) => { setSource({ url: fileUrl(r.url), width: r.width, height: r.height, upload_key: r.key, name: r.name }); setStrokes([]); setAfter(null); } });

  const run = useAction(async () => {
    let mask_key: string | null = null;
    if (hasMask(strokes)) {
      const blob = await exportMask(strokes, source!.width, source!.height);
      const d = new FormData();
      d.append("file", new File([blob], "mask.png", { type: "image/png" }));
      mask_key = (await api.upload<{ key: string }>("/assets/uploads/mask", d)).key;
    }
    return api.post<Job>("/editor/edits", {
      operation: op, image_id: source!.image_id ?? null, upload_key: source!.upload_key ?? null, mask_key,
      prompt: f.prompt, negative_prompt: f.negative_prompt, strength: f.strength, num_images: f.num_images, scale: f.scale,
      expand, background: op === "replace_background" ? f.background || f.prompt : null, lighting: op === "relight" ? f.lighting : null,
      seed: f.seed ? Number(f.seed) : null,
    });
  }, { invalidate: ["/editor/edits"], onSuccess: (j) => setJobs((x) => [j.id, ...x]) });

  const applyTool = async () => {
    if (!source) return;
    const a = ASPECT_PRESETS.find((p) => p.id === tool.aspect);
    const crop = a ? centerCropForAspect({ width: source.width, height: source.height }, a.aspect) : undefined;
    const cw = crop?.width ?? source.width;
    const ch = crop?.height ?? source.height;
    const w = tool.width ? Number(tool.width) : cw;
    const blob = await transformImage(source.url, { crop, width: w, height: Math.round((w * ch) / cw), format: tool.format });
    await downloadBlob(blob, convertedFilename(source.name, tool.format));
    toast.success("Exported", `${w}×${Math.round((w * ch) / cw)} ${tool.format.toUpperCase()}`);
  };

  const needsMask = "mask" in opDef && opDef.mask;
  return (
    <div className="space-y-6">
      <PageHeader title="Image Editor" description="Mask-based editing, outpainting, background tools, restoration, upscaling and conversions — with before/after comparison and revision history." />
      <div className="grid gap-6 xl:grid-cols-[1fr_380px]">
        <div className="space-y-4">
          <Card>
            <CardHeader title="Workspace" actions={<><Button size="sm" variant="outline" onClick={() => setPicker(true)}><ImagePlus /> From gallery</Button></>} />
            <CardBody>
              {!source ? (
                <Dropzone onFiles={(fl) => upload.mutate(fl[0])} label={upload.isPending ? "Uploading…" : "Drop an image to edit, or pick one from the gallery"} />
              ) : (
                <div className="space-y-3">
                  <MaskCanvas src={source.url} strokes={strokes} onChange={setStrokes} enabled={op === "inpaint" || op === "remove_object" || op === "face_refine" || op === "img2img"} />
                  <p className="text-xs text-muted-foreground">{source.width}×{source.height} · {needsMask ? "Paint the area to edit (required)." : "Optional: paint a mask to limit the edit area."}</p>
                </div>
              )}
            </CardBody>
          </Card>
          {after && source && (
            <Card>
              <CardHeader title="Before / after" actions={<Button size="sm" variant="ghost" onClick={() => pick(after)}>Continue editing result</Button>} />
              <CardBody><CompareSlider before={source.url} after={fileUrl(after.url)} className="mx-auto max-w-3xl" /></CardBody>
            </Card>
          )}
          {jobs.map((id) => (
            <Card key={id}><CardBody><JobResults jobId={id} columns={3} onDone={(j) => j.images?.[0] && setAfter(j.images[0])} /></CardBody></Card>
          ))}
        </div>
        <div className="space-y-4">
          <Card>
            <CardHeader title="AI operation" />
            <CardBody className="space-y-3">
              <Field label="Operation"><Select value={op} onChange={(e) => setOp(e.target.value as OpId)} options={OPS.map((o) => ({ value: o.id, label: o.label }))} /></Field>
              {"prompt" in opDef && opDef.prompt && <Field label={op === "replace_background" ? "New background" : "Instruction"}><Textarea value={op === "replace_background" ? f.background : f.prompt} onChange={(e) => op === "replace_background" ? setF({ ...f, background: e.target.value }) : setF({ ...f, prompt: e.target.value })} /></Field>}
              {op === "outpaint" && (
                <div className="grid grid-cols-2 gap-2">
                  {(["left", "right", "top", "bottom"] as const).map((k) => (
                    <Field key={k} label={`${titleCase(k)} (px)`}><Input type="number" min={0} max={1024} step={64} value={expand[k]} onChange={(e) => setExpand({ ...expand, [k]: Number(e.target.value) })} /></Field>
                  ))}
                </div>
              )}
              {op === "upscale" && <Field label="Scale"><Select value={String(f.scale)} onChange={(e) => setF({ ...f, scale: Number(e.target.value) })} options={[{ value: "2", label: "2×" }, { value: "4", label: "4×" }]} /></Field>}
              {op === "relight" && <Field label="Lighting preset"><Select value={f.lighting} onChange={(e) => setF({ ...f, lighting: e.target.value })} options={Object.keys(presets?.lighting ?? {}).map((k) => ({ value: k, label: titleCase(k) }))} /></Field>}
              {["inpaint", "img2img", "variation", "face_refine", "replace_background", "outpaint"].includes(op) && (
                <>
                  <Range label="Strength" min={0.05} max={1} step={0.05} value={f.strength} onChange={(v) => setF({ ...f, strength: v })} format={(v) => v.toFixed(2)} />
                  <Field label="Outputs"><Select value={String(f.num_images)} onChange={(e) => setF({ ...f, num_images: Number(e.target.value) })} options={["1", "2", "3", "4"]} /></Field>
                  <Field label="Negative prompt"><Input value={f.negative_prompt} onChange={(e) => setF({ ...f, negative_prompt: e.target.value })} /></Field>
                  <Field label="Seed"><Input value={f.seed} placeholder="random" onChange={(e) => setF({ ...f, seed: e.target.value.replace(/\D/g, "") })} /></Field>
                </>
              )}
              <Button variant="gradient" className="w-full" disabled={!source || (needsMask && !hasMask(strokes)) || (op === "outpaint" && !Object.values(expand).some((v) => v > 0))} loading={run.isPending} onClick={() => run.mutate(undefined)}>
                <Wand2 /> Apply
              </Button>
            </CardBody>
          </Card>
          <Card>
            <CardHeader title={<span className="flex items-center gap-2"><Crop className="size-4" /> Crop, resize & convert</span>} description="Runs locally in your browser." />
            <CardBody className="space-y-3">
              <Field label="Crop"><Select value={tool.aspect} onChange={(e) => setTool({ ...tool, aspect: e.target.value })} options={[{ value: "original", label: "Original" }, ...ASPECT_PRESETS.map((a) => ({ value: a.id, label: a.label }))]} /></Field>
              <Field label="Width (px)"><Input value={tool.width} placeholder="original" onChange={(e) => setTool({ ...tool, width: e.target.value.replace(/\D/g, "") })} /></Field>
              <Field label="Format"><Select value={tool.format} onChange={(e) => setTool({ ...tool, format: e.target.value as ExportFormat })} options={[{ value: "png", label: "PNG" }, { value: "jpeg", label: "JPEG" }, { value: "webp", label: "WebP" }]} /></Field>
              <Button variant="outline" className="w-full" disabled={!source} onClick={() => applyTool().catch((e) => toast.fromError(e))}><Download /> Export</Button>
            </CardBody>
          </Card>
          <Card>
            <CardHeader title={<span className="flex items-center gap-2"><History className="size-4" /> Revision history</span>} />
            <CardBody className="space-y-1">
              {!source?.image_id && <p className="text-sm text-muted-foreground">History is tracked for gallery images.</p>}
              {source?.image_id && !history.data?.length && <EmptyState title="No edits yet" />}
              {history.data?.map((e) => (
                <button key={e.id} disabled={!e.result_image_id} onClick={async () => e.result_image_id && setAfter(await api.get<ImageAsset>(`/assets/images/${e.result_image_id}`))}
                  className="flex w-full items-center justify-between rounded-lg p-2 text-left text-sm hover:bg-muted disabled:opacity-60">
                  <span>{titleCase(e.operation)}</span>
                  <span className="flex items-center gap-2">{e.result_image_id ? <Badge tone="success">result</Badge> : <Badge>pending</Badge>}<span className="text-xs text-muted-foreground">{timeAgo(e.created_at)}</span></span>
                </button>
              ))}
            </CardBody>
          </Card>
        </div>
      </div>
      <ImagePicker open={picker} onOpenChange={setPicker} onPick={pick} />
    </div>
  );
}
