"use client";

import { Camera, RefreshCw, Trash2 } from "lucide-react";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { useMemo, useState } from "react";
import { ImageGrid, JobCard, ModelSelect, PolicyNotice, StatusBadge } from "@/components/studio";
import { Badge, Button, Card, CardBody, CardHeader, Checkbox, EmptyState, Field, Input, PageHeader, Select, Spinner, Textarea } from "@/components/ui/primitives";
import { api } from "@/lib/api";
import { useAction, useApi } from "@/lib/hooks";
import { ASPECT_PRESETS, generationSize } from "@/lib/image-tools";
import type { Campaign, ImageAsset, Outfit, Photoshoot, Presets, Project } from "@/lib/types";
import { cn, timeAgo, titleCase } from "@/lib/utils";

const o = (t?: Record<string, string>) => Object.keys(t ?? {}).map((k) => ({ value: k, label: titleCase(k) }));

function ShootView({ id }: { id: string }) {
  const router = useRouter();
  const { data, isLoading } = useApi<Photoshoot>(`/photoshoots/${id}`, undefined, {
    refetchInterval: (q) => ((q.state.data as Photoshoot | undefined)?.status === "generating" ? 4000 : false),
  });
  const rerun = useAction(() => api.post(`/photoshoots/${id}/rerun`), { invalidate: [`/photoshoots/${id}`, "/photoshoots"], success: "Photoshoot re-queued" });
  const remove = useAction(() => api.del(`/photoshoots/${id}`), { invalidate: ["/photoshoots"], success: "Deleted", onSuccess: () => router.replace("/photoshoot") });
  const byPose = useMemo(() => {
    const g: Record<string, ImageAsset[]> = {};
    for (const img of data?.images ?? []) (g[String(img.meta?.pose ?? "other")] ??= []).push(img);
    return g;
  }, [data]);
  if (isLoading || !data) return <Spinner />;
  return (
    <Card>
      <CardHeader title={<span className="flex items-center gap-2">{data.name} <StatusBadge status={data.status} /></span>} description={`${titleCase(data.scene)} · ${timeAgo(data.created_at)}`}
        actions={<>
          <Button size="sm" variant="outline" loading={rerun.isPending} onClick={() => rerun.mutate(undefined)}><RefreshCw /> Re-run</Button>
          <Button size="sm" variant="ghost" onClick={() => confirm("Delete this photoshoot?") && remove.mutate(undefined)}><Trash2 /></Button>
        </>} />
      <CardBody className="space-y-5">
        <div className="grid gap-2 md:grid-cols-2">{data.jobs?.filter((j) => j.status !== "succeeded").map((j) => <JobCard key={j.id} job={j} />)}</div>
        {Object.entries(byPose).map(([pose, imgs]) => (
          <div key={pose}>
            <p className="mb-2 text-sm font-medium">{titleCase(pose)} <span className="text-muted-foreground">({imgs.length})</span></p>
            <ImageGrid images={imgs} columns={5} />
          </div>
        ))}
        {!data.images?.length && data.status !== "generating" && <p className="text-sm text-muted-foreground">No images were produced. Check the job errors above.</p>}
      </CardBody>
    </Card>
  );
}

export default function PhotoshootPage() {
  const params = useSearchParams();
  const router = useRouter();
  const shootId = params.get("id");
  const { data: presets } = useApi<Presets>("/presets");
  const { data: outfits } = useApi<Outfit[]>("/garments/outfits");
  const { data: campaigns } = useApi<Campaign[]>("/campaigns");
  const { data: projects } = useApi<Project[]>("/projects");
  const { data: shoots } = useApi<Photoshoot[]>("/photoshoots");
  const [f, setF] = useState({
    name: "", model_id: params.get("model") ?? "", scene: "studio", poses: ["standing_front", "walking", "over_shoulder"], camera_angle: "eye_level", framing: "three_quarter",
    lens: "85mm", lighting: "softbox", depth_of_field: "shallow", composition: "rule_of_thirds", outfit_id: "", outfit_text: "", campaign_id: "", project_id: "",
    images_per_pose: 2, extra_prompt: "", aspect: "3:4",
  });
  const create = useAction(() => api.post<Photoshoot>("/photoshoots", {
    name: f.name || `${titleCase(f.scene)} shoot`, model_id: f.model_id, scene: f.scene, poses: f.poses, camera_angle: f.camera_angle, framing: f.framing,
    lens: f.lens, lighting: f.lighting, depth_of_field: f.depth_of_field, composition: f.composition, outfit_id: f.outfit_id || null,
    outfit_text: f.outfit_text || null, campaign_id: f.campaign_id || null, project_id: f.project_id || null, images_per_pose: f.images_per_pose,
    extra_prompt: f.extra_prompt, settings: { ...generationSize(ASPECT_PRESETS.find((a) => a.id === f.aspect)!.aspect) },
  }), { invalidate: ["/photoshoots", "/dashboard"], success: (s) => `${s.jobs?.length ?? 0} pose jobs queued`, onSuccess: (s) => router.push(`/photoshoot?id=${s.id}`) });

  const togglePose = (p: string) => setF({ ...f, poses: f.poses.includes(p) ? f.poses.filter((x) => x !== p) : [...f.poses, p].slice(0, 12) });
  return (
    <div className="space-y-6">
      <PageHeader title="Photoshoot Studio" description="Batch-generate a saved model across poses, camera setups and scenes — one job per pose." />
      <div className="grid gap-6 xl:grid-cols-[420px_1fr]">
        <div className="space-y-4">
          <Card>
            <CardHeader title="Shoot setup" />
            <CardBody className="space-y-3">
              <Field label="Name"><Input value={f.name} onChange={(e) => setF({ ...f, name: e.target.value })} placeholder="Summer lookbook" /></Field>
              <Field label="Model"><ModelSelect value={f.model_id} onChange={(id) => setF({ ...f, model_id: id })} /></Field>
              <Field label="Environment">
                <div className="grid grid-cols-2 gap-1.5">
                  {o(presets?.scenes).map((s) => (
                    <button key={s.value} onClick={() => setF({ ...f, scene: s.value })} className={cn("rounded-lg border px-2 py-1.5 text-left text-xs", f.scene === s.value ? "border-primary bg-primary/10" : "border-border hover:bg-muted")}>{s.label}</button>
                  ))}
                </div>
              </Field>
              <Field label={`Poses (${f.poses.length})`}>
                <div className="grid grid-cols-2 gap-1">{o(presets?.poses).map((p) => <Checkbox key={p.value} label={p.label} checked={f.poses.includes(p.value)} onChange={() => togglePose(p.value)} />)}</div>
              </Field>
            </CardBody>
          </Card>
          <Card>
            <CardHeader title="Camera & lighting" />
            <CardBody className="grid grid-cols-2 gap-3">
              <Field label="Camera angle"><Select value={f.camera_angle} onChange={(e) => setF({ ...f, camera_angle: e.target.value })} options={o(presets?.camera_angles)} /></Field>
              <Field label="Shot / framing"><Select value={f.framing} onChange={(e) => setF({ ...f, framing: e.target.value })} options={o(presets?.framings)} /></Field>
              <Field label="Lens"><Select value={f.lens} onChange={(e) => setF({ ...f, lens: e.target.value })} options={o(presets?.lenses)} /></Field>
              <Field label="Lighting"><Select value={f.lighting} onChange={(e) => setF({ ...f, lighting: e.target.value })} options={o(presets?.lighting)} /></Field>
              <Field label="Depth of field / blur"><Select value={f.depth_of_field} onChange={(e) => setF({ ...f, depth_of_field: e.target.value })} options={o(presets?.depth_of_field)} /></Field>
              <Field label="Composition"><Select value={f.composition} onChange={(e) => setF({ ...f, composition: e.target.value })} options={o(presets?.compositions)} /></Field>
              <Field label="Aspect"><Select value={f.aspect} onChange={(e) => setF({ ...f, aspect: e.target.value })} options={ASPECT_PRESETS.map((a) => ({ value: a.id, label: a.label }))} /></Field>
              <Field label="Images per pose"><Select value={String(f.images_per_pose)} onChange={(e) => setF({ ...f, images_per_pose: Number(e.target.value) })} options={["1", "2", "3", "4"]} /></Field>
            </CardBody>
          </Card>
          <Card>
            <CardHeader title="Styling & organisation" />
            <CardBody className="space-y-3">
              <Field label="Saved outfit"><Select value={f.outfit_id} onChange={(e) => setF({ ...f, outfit_id: e.target.value })} placeholder="None" options={(outfits ?? []).map((x) => ({ value: x.id, label: x.name }))} /></Field>
              {!f.outfit_id && <Field label="Outfit description"><Input value={f.outfit_text} onChange={(e) => setF({ ...f, outfit_text: e.target.value })} placeholder="black tailored blazer and wide trousers" /></Field>}
              <Field label="Expression / extra direction"><Textarea value={f.extra_prompt} onChange={(e) => setF({ ...f, extra_prompt: e.target.value })} placeholder="natural smile, holding a coffee cup" /></Field>
              <div className="grid grid-cols-2 gap-3">
                <Field label="Campaign"><Select value={f.campaign_id} onChange={(e) => setF({ ...f, campaign_id: e.target.value })} placeholder="None" options={(campaigns ?? []).map((c) => ({ value: c.id, label: c.name }))} /></Field>
                <Field label="Project"><Select value={f.project_id} onChange={(e) => setF({ ...f, project_id: e.target.value })} placeholder="None" options={(projects ?? []).map((p) => ({ value: p.id, label: p.name }))} /></Field>
              </div>
              <PolicyNotice />
              <Button variant="gradient" size="lg" className="w-full" disabled={!f.model_id || !f.poses.length} loading={create.isPending} onClick={() => create.mutate(undefined)}>
                <Camera /> Start photoshoot ({f.poses.length * f.images_per_pose} images)
              </Button>
            </CardBody>
          </Card>
        </div>
        <div className="space-y-4">
          {shootId ? <ShootView id={shootId} /> : <EmptyState icon={<Camera />} title="Configure a shoot to begin" description="Results are grouped by pose." />}
          <Card>
            <CardHeader title="Previous photoshoots" />
            <CardBody className="space-y-1">
              {!shoots?.length && <p className="text-sm text-muted-foreground">None yet.</p>}
              {shoots?.map((s) => (
                <Link key={s.id} href={`/photoshoot?id=${s.id}`} className={cn("flex items-center justify-between rounded-lg p-2 text-sm hover:bg-muted", s.id === shootId && "bg-muted")}>
                  <span>{s.name} <Badge>{titleCase(s.scene)}</Badge></span>
                  <span className="flex items-center gap-2"><StatusBadge status={s.status} /><span className="text-xs text-muted-foreground">{timeAgo(s.created_at)}</span></span>
                </Link>
              ))}
            </CardBody>
          </Card>
        </div>
      </div>
    </div>
  );
}
