"use client";

import { Check, Download, ShoppingBag, X } from "lucide-react";
import { useMemo, useState } from "react";
import { ImageGrid, JobCard, ModelChip, useModels } from "@/components/studio";
import { Badge, Button, Card, CardBody, CardHeader, Checkbox, EmptyState, Field, Input, PageHeader, Range, Select } from "@/components/ui/primitives";
import { api, downloadBlob, fileUrl } from "@/lib/api";
import { MARKETPLACE_FORMATS } from "@/lib/constants";
import { toast, useAction, useApi, useJobs } from "@/lib/hooks";
import { centerCropForAspect, transformImage } from "@/lib/image-tools";
import type { ImageAsset, Job, Paged, Presets, Product, Project } from "@/lib/types";
import { cn, titleCase } from "@/lib/utils";

function reviewState(img: ImageAsset): "approved" | "rejected" | null {
  return img.review_status === "approved" || img.review_status === "rejected" ? img.review_status : null;
}

export default function EcommerceStudioPage() {
  const { data: products } = useApi<Product[]>("/products");
  const { data: models } = useModels();
  const { data: presets } = useApi<Presets>("/presets");
  const { data: projects } = useApi<Project[]>("/projects");
  const [sel, setSel] = useState<{ products: string[]; models: string[] }>({ products: [], models: [] });
  const [views, setViews] = useState<("front" | "back" | "side")[]>(["front"]);
  const [f, setF] = useState({ scene: "studio", background: "seamless light grey", preserve_strength: 0.85, images_per_view: 1, extra_prompt: "", project_id: "", format: "3x4" });
  const [jobIds, setJobIds] = useState<string[]>([]);
  const jobs = useJobs(jobIds);
  const done = (jobs.data ?? []).filter((j) => j.status === "succeeded").map((j) => j.id);
  const { data: results } = useApi<Paged<ImageAsset>>(done.length ? "/assets/images" : null, { limit: 300 }, { refetchInterval: jobIds.length && done.length < jobIds.length ? 5000 : false });
  const batchImages = useMemo(() => (results?.items ?? []).filter((i) => i.job_id && jobIds.includes(i.job_id)), [results, jobIds]);
  const fmt = MARKETPLACE_FORMATS.find((m) => m.id === f.format)!;

  const toggle = (k: "products" | "models", id: string) => setSel((s) => ({ ...s, [k]: s[k].includes(id) ? s[k].filter((x) => x !== id) : [...s[k], id] }));
  const combos = sel.products.length * sel.models.length * views.length;
  const run = useAction(() => api.post<{ jobs: Job[]; count: number }>("/garments/tryon", {
    product_ids: sel.products, model_ids: sel.models, views, scene: f.scene, background: f.background, preserve_strength: f.preserve_strength,
    images_per_view: f.images_per_view, project_id: f.project_id || null,
    extra_prompt: [f.extra_prompt, `composed for a ${fmt.aspect === 1 ? "square" : "portrait"} ${fmt.label.split(" ")[1]} marketplace crop, garment fully in frame`].filter(Boolean).join(", "),
  }), { success: (r) => `${r.count} try-on jobs queued`, onSuccess: (r) => setJobIds(r.jobs.map((j) => j.id)) });

  const review = useAction((v: { img: ImageAsset; state: "approved" | "rejected" }) => api.patch(`/assets/images/${v.img.id}`, { review_status: v.state }), { invalidate: ["/assets/images"] });

  const exportFormatted = async () => {
    const approved = batchImages.filter((i) => reviewState(i) !== "rejected");
    for (const img of approved) {
      const crop = centerCropForAspect({ width: img.width, height: img.height }, fmt.aspect);
      const blob = await transformImage(fileUrl(img.url), { crop, width: fmt.width, height: fmt.height, format: "jpeg", quality: 0.92 });
      await downloadBlob(blob, `${String(img.meta?.product_id ?? "product").slice(0, 8)}_${img.meta?.view ?? "front"}_${img.id.slice(0, 6)}.jpg`);
    }
    toast.success(`Exported ${approved.length} images as ${fmt.width}×${fmt.height} JPEG`);
  };

  return (
    <div className="space-y-6">
      <PageHeader title="E-commerce Studio" description="Batch virtual try-on: every product × model × view. Garment fidelity is scored automatically — review before publishing." />
      <div className="grid gap-6 xl:grid-cols-[440px_1fr]">
        <div className="space-y-4">
          <Card>
            <CardHeader title={`Products (${sel.products.length})`} />
            <CardBody className="grid max-h-72 grid-cols-3 gap-2 overflow-y-auto">
              {!products?.length && <p className="col-span-3 text-sm text-muted-foreground">Upload products in the Clothing Studio first.</p>}
              {products?.map((p) => (
                <button key={p.id} onClick={() => toggle("products", p.id)} className={cn("overflow-hidden rounded-lg border text-left", sel.products.includes(p.id) ? "border-primary ring-2 ring-primary" : "border-border")}>
                  <img src={fileUrl(p.cutout_url || p.image_url)} alt="" className="checkerboard aspect-square w-full object-contain" />
                  <p className="truncate px-1 py-0.5 text-[11px]">{p.name}</p>
                </button>
              ))}
            </CardBody>
          </Card>
          <Card>
            <CardHeader title={`Models (${sel.models.length})`} description="Choose different builds and sizes for size-inclusive catalogues." />
            <CardBody className="max-h-64 space-y-1 overflow-y-auto">
              {models?.map((m) => (
                <label key={m.id} className={cn("flex cursor-pointer items-center justify-between rounded-lg border p-2", sel.models.includes(m.id) ? "border-primary bg-primary/10" : "border-border")}>
                  <ModelChip model={m} />
                  <span className="flex items-center gap-2 text-xs text-muted-foreground">{String(m.attributes.body_build ?? "")}<input type="checkbox" checked={sel.models.includes(m.id)} onChange={() => toggle("models", m.id)} /></span>
                </label>
              ))}
            </CardBody>
          </Card>
          <Card>
            <CardHeader title="Catalogue settings" />
            <CardBody className="space-y-3">
              <Field label="Views"><div className="flex gap-4">{(["front", "back", "side"] as const).map((v) => <Checkbox key={v} label={titleCase(v)} checked={views.includes(v)} onChange={(c) => setViews(c ? [...views, v] : views.filter((x) => x !== v))} />)}</div></Field>
              <div className="grid grid-cols-2 gap-3">
                <Field label="Scene"><Select value={f.scene} onChange={(e) => setF({ ...f, scene: e.target.value })} options={Object.keys(presets?.scenes ?? { studio: "" }).map((s) => ({ value: s, label: titleCase(s) }))} /></Field>
                <Field label="Images per view"><Select value={String(f.images_per_view)} onChange={(e) => setF({ ...f, images_per_view: Number(e.target.value) })} options={["1", "2", "3", "4"]} /></Field>
              </div>
              <Field label="Product background"><Input value={f.background} onChange={(e) => setF({ ...f, background: e.target.value })} /></Field>
              <Field label="Marketplace format"><Select value={f.format} onChange={(e) => setF({ ...f, format: e.target.value })} options={MARKETPLACE_FORMATS.map((m) => ({ value: m.id, label: m.label }))} /></Field>
              <Range label="Garment detail preservation" min={0.3} max={1} step={0.05} value={f.preserve_strength} onChange={(v) => setF({ ...f, preserve_strength: v })} format={(v) => v.toFixed(2)} />
              <Field label="Extra direction"><Input value={f.extra_prompt} onChange={(e) => setF({ ...f, extra_prompt: e.target.value })} placeholder="hands relaxed, neutral expression" /></Field>
              <Field label="Project"><Select value={f.project_id} onChange={(e) => setF({ ...f, project_id: e.target.value })} placeholder="None" options={(projects ?? []).map((p) => ({ value: p.id, label: p.name }))} /></Field>
              <Button variant="gradient" size="lg" className="w-full" disabled={!combos || combos > 200} loading={run.isPending} onClick={() => run.mutate(undefined)}>
                <ShoppingBag /> Generate {combos} combination{combos === 1 ? "" : "s"}
              </Button>
              {combos > 200 && <p className="text-xs text-red-500">Maximum 200 combinations per batch.</p>}
            </CardBody>
          </Card>
        </div>
        <div className="space-y-4">
          {!jobIds.length && <EmptyState icon={<ShoppingBag />} title="Select products and models" description="Results show garment ΔE (colour fidelity) and pass/fail flags. Approve or reject each image before export." />}
          {!!jobIds.length && (
            <Card>
              <CardHeader title={`Batch progress: ${done.length}/${jobIds.length} done`} actions={<Button size="sm" variant="outline" disabled={!batchImages.length} onClick={exportFormatted}><Download /> Export {fmt.id} (non-rejected)</Button>} />
              <CardBody className="grid gap-2 md:grid-cols-2">{jobs.data?.filter((j) => j.status !== "succeeded").map((j) => <JobCard key={j.id} job={j} compact />)}</CardBody>
            </Card>
          )}
          {!!batchImages.length && (
            <Card>
              <CardHeader title="Review results" description={`${batchImages.filter((i) => reviewState(i) === "approved").length} approved · ${batchImages.filter((i) => reviewState(i) === "rejected").length} rejected · ${batchImages.filter((i) => i.quality?.garment?.passed === false).length} failed automatic QC`} />
              <CardBody>
                <ImageGrid images={batchImages} columns={4} footer={(img) => {
                  const st = reviewState(img);
                  return (
                    <div className="flex items-center gap-1">
                      <Badge>{titleCase(String(img.meta?.view ?? ""))}</Badge>
                      {st && <Badge tone={st === "approved" ? "success" : "danger"}>{st}</Badge>}
                      <Button size="icon" variant="ghost" className="ml-auto size-7" title="Approve" onClick={() => review.mutate({ img, state: "approved" })}><Check /></Button>
                      <Button size="icon" variant="ghost" className="size-7" title="Reject" onClick={() => review.mutate({ img, state: "rejected" })}><X /></Button>
                    </div>
                  );
                }} />
              </CardBody>
            </Card>
          )}
        </div>
      </div>
    </div>
  );
}
