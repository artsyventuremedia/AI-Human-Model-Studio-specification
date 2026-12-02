"use client";

import { Archive, Download, Flag, FolderPlus, HardDriveDownload, Heart, Images, Trash2, Wand2 } from "lucide-react";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { useState } from "react";
import { ImageCard, ModelSelect, QualityBadges } from "@/components/studio";
import { Dialog, Drawer } from "@/components/ui/overlays";
import { Badge, Button, Card, Checkbox, EmptyState, Field, Input, PageHeader, Select, Spinner, Textarea } from "@/components/ui/primitives";
import { api, downloadBlob, fileUrl } from "@/lib/api";
import { desktop, isDesktop } from "@/lib/desktop";
import { toast, useAction, useApi } from "@/lib/hooks";
import { formatBytes } from "@/lib/image-tools";
import type { Folder, ImageAsset, Job, Paged, Project } from "@/lib/types";
import { splitList, timeAgo, titleCase } from "@/lib/utils";

const PAGE = 48;

function Detail({ id, onClose }: { id: string; onClose: () => void }) {
  const { data } = useApi<ImageAsset & { job: Job | null; lineage: ImageAsset[] }>(`/assets/images/${id}`);
  const [tags, setTags] = useState<string | null>(null);
  const [report, setReport] = useState<{ reason: string; details: string } | null>(null);
  const inv = ["/assets/images"];
  const patch = useAction((body: Record<string, unknown>) => api.patch(`/assets/images/${id}`, body), { invalidate: inv, success: "Updated" });
  const del = useAction(() => api.del(`/assets/images/${id}`), { invalidate: inv, success: "Moved to trash (retention policy applies)", onSuccess: onClose });
  const send = useAction(() => api.post("/reports", { reason: report!.reason, details: report!.details, asset_id: id }), { success: "Report submitted to moderators", onSuccess: () => setReport(null) });
  if (!data) return <Spinner />;
  const desktopMode = isDesktop();
  return (
    <div className="space-y-4">
      <img src={fileUrl(data.url)} alt="" className="checkerboard w-full rounded-lg" />
      <div className="flex flex-wrap gap-2">
        <Button size="sm" variant="outline" onClick={() => patch.mutate({ is_favorite: !data.is_favorite })}><Heart className={data.is_favorite ? "fill-fuchsia-500 text-fuchsia-500" : ""} /> {data.is_favorite ? "Unfavourite" : "Favourite"}</Button>
        <Button size="sm" variant="outline" asChild><Link href={`/editor?image=${id}`}><Wand2 /> Edit</Link></Button>
        <Button size="sm" variant="outline" onClick={async () => downloadBlob(await fetch(fileUrl(data.url)).then((r) => r.blob()), `${id}.png`)}><Download /> {desktopMode ? "Save to disk" : "Download"}</Button>
        {desktopMode && <Button size="sm" variant="outline" onClick={() => desktop.cacheAsset(fileUrl(data.url), id, `${id}.png`).then(() => toast.success("Available offline")).catch((e) => toast.fromError(e))}><HardDriveDownload /> Make available offline</Button>}
        <Button size="sm" variant="ghost" onClick={() => setReport({ reason: "impersonation", details: "" })}><Flag /> Report</Button>
        <Button size="sm" variant="ghost" onClick={() => del.mutate(undefined)}><Trash2 /> Delete</Button>
      </div>
      <QualityBadges img={data} />
      <div className="space-y-1 text-sm">
        <p><span className="text-muted-foreground">Size:</span> {data.width}×{data.height} · {formatBytes(data.size_bytes)}</p>
        <p><span className="text-muted-foreground">Seed:</span> {data.seed ?? "—"} · <span className="text-muted-foreground">Created:</span> {timeAgo(data.created_at)}</p>
        <p><span className="text-muted-foreground">Label:</span> <Badge tone="info">AI-generated</Badge></p>
        {data.job?.parameters?.prompt && <p className="text-xs text-muted-foreground"><span className="font-medium text-foreground">Prompt:</span> {data.job.parameters.prompt}</p>}
        {data.model_id && <Link className="text-primary" href={`/identity?model=${data.model_id}`}>View model identity →</Link>}
      </div>
      <div className="space-y-2">
        <p className="text-sm font-medium">Tags</p>
        {tags === null ? (
          <div className="flex flex-wrap items-center gap-1">{data.tags.map((t) => <Badge key={t}>{t}</Badge>)}<Button size="sm" variant="ghost" onClick={() => setTags(data.tags.join(", "))}>Edit tags</Button></div>
        ) : (
          <div className="flex gap-2"><Input value={tags} onChange={(e) => setTags(e.target.value)} /><Button size="sm" onClick={() => { patch.mutate({ tags: splitList(tags) }); setTags(null); }}>Save</Button></div>
        )}
      </div>
      {!!data.lineage.length && (
        <div>
          <p className="mb-2 text-sm font-medium">Version lineage</p>
          <div className="flex gap-2 overflow-x-auto">{data.lineage.map((l) => <img key={l.id} src={fileUrl(l.thumbnail_url)} alt="" title={String(l.meta?.job_type ?? "")} className="h-24 rounded-lg" />)}</div>
        </div>
      )}
      <Dialog open={!!report} onOpenChange={(o) => !o && setReport(null)} title="Report misuse" footer={<Button loading={send.isPending} onClick={() => send.mutate(undefined)}>Submit report</Button>}>
        {report && (
          <div className="space-y-3">
            <Field label="Reason"><Select value={report.reason} onChange={(e) => setReport({ ...report, reason: e.target.value })} options={["impersonation", "non_consensual", "minor", "sexual", "deceptive_endorsement", "copyright", "other"].map((r) => ({ value: r, label: titleCase(r) }))} /></Field>
            <Field label="Details"><Textarea value={report.details} onChange={(e) => setReport({ ...report, details: e.target.value })} /></Field>
          </div>
        )}
      </Dialog>
    </div>
  );
}

export default function GalleryPage() {
  const params = useSearchParams();
  const [filters, setFilters] = useState({ favorite: params.get("favorite") ? "true" : "", kind: "", model_id: "", project_id: "", tag: "" });
  const [page, setPage] = useState(0);
  const [selected, setSelected] = useState<string[]>([]);
  const [open, setOpen] = useState<string | null>(null);
  const [bulk, setBulk] = useState<{ project: string; folder: string; tags: string } | null>(null);
  const [fmt, setFmt] = useState<"png" | "jpeg" | "webp">("png");
  const { data: projects } = useApi<Project[]>("/projects");
  const { data: projectDetail } = useApi<Project>(bulk?.project ? `/projects/${bulk.project}` : null);
  const { data, isLoading } = useApi<Paged<ImageAsset>>("/assets/images", { favorite: filters.favorite || undefined, kind: filters.kind || undefined, model_id: filters.model_id || undefined, project_id: filters.project_id || undefined, tag: filters.tag || undefined, limit: PAGE, offset: page * PAGE });
  const setFilter = (k: keyof typeof filters, v: string) => { setFilters({ ...filters, [k]: v }); setPage(0); };
  const toggle = (img: ImageAsset) => setSelected((s) => (s.includes(img.id) ? s.filter((x) => x !== img.id) : [...s, img.id]));

  const exportZip = useAction(() => api.post<Blob>("/assets/images/export", { image_ids: selected, format: fmt, include_metadata: true }, { blob: true }), {
    onSuccess: (b) => downloadBlob(b, "ims-export.zip").then(() => toast.success(`Exported ${selected.length} assets`)),
  });
  const addToProject = useAction(() => api.post<{ added: number }>(`/projects/${bulk!.project}/assets`, { image_ids: selected, folder_id: bulk!.folder || null, tags: splitList(bulk!.tags) }), {
    invalidate: ["/projects"], success: (r) => `Added ${r.added} assets to project`, onSuccess: () => { setBulk(null); setSelected([]); },
  });
  const bulkFav = useAction(() => Promise.all(selected.map((id) => api.patch(`/assets/images/${id}`, { is_favorite: true }))), { invalidate: ["/assets/images"], success: "Marked as favourites" });
  const bulkDelete = useAction(() => Promise.all(selected.map((id) => api.del(`/assets/images/${id}`))), { invalidate: ["/assets/images"], success: "Deleted", onSuccess: () => setSelected([]) });

  return (
    <div className="space-y-6">
      <PageHeader title="Asset Gallery" description="All generated images. Select multiple to organise or export. Exports carry AI-generated labels and a manifest." />
      <Card className="flex flex-wrap items-center gap-2 p-3">
        <div className="w-56"><ModelSelect value={filters.model_id} onChange={(v) => setFilter("model_id", v)} placeholder="All models" /></div>
        <Select className="w-44" value={filters.project_id} onChange={(e) => setFilter("project_id", e.target.value)} placeholder="All projects" options={(projects ?? []).map((p) => ({ value: p.id, label: p.name }))} />
        <Input className="w-36" placeholder="Tag" value={filters.tag} onChange={(e) => setFilter("tag", e.target.value)} />
        <Checkbox checked={filters.favorite === "true"} onChange={(v) => setFilter("favorite", v ? "true" : "")} label="Favourites" />
        <span className="ml-auto text-sm text-muted-foreground">{data?.total ?? 0} assets</span>
      </Card>
      {!!selected.length && (
        <Card className="sticky top-16 z-10 flex flex-wrap items-center gap-2 p-3">
          <span className="text-sm font-medium">{selected.length} selected</span>
          <Button size="sm" variant="ghost" onClick={() => setSelected([])}>Clear</Button>
          <Button size="sm" variant="ghost" onClick={() => setSelected(data?.items.map((i) => i.id) ?? [])}>Select page</Button>
          <Select className="h-8 w-24" value={fmt} onChange={(e) => setFmt(e.target.value as typeof fmt)} options={["png", "jpeg", "webp"]} />
          <Button size="sm" variant="outline" loading={exportZip.isPending} onClick={() => exportZip.mutate(undefined)}><Archive /> ZIP export</Button>
          <Button size="sm" variant="outline" onClick={() => setBulk({ project: "", folder: "", tags: "" })}><FolderPlus /> Add to project</Button>
          <Button size="sm" variant="outline" onClick={() => bulkFav.mutate(undefined)}><Heart /> Favourite</Button>
          <Button size="sm" variant="ghost" onClick={() => confirm(`Delete ${selected.length} assets?`) && bulkDelete.mutate(undefined)}><Trash2 /> Delete</Button>
        </Card>
      )}
      {isLoading && <Spinner />}
      {!isLoading && !data?.items.length && <EmptyState icon={<Images />} title="No assets match" />}
      <div className="grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-4 xl:grid-cols-6">
        {data?.items.map((img) => <ImageCard key={img.id} img={img} selected={selected.includes(img.id)} onClick={() => toggle(img)} onOpen={() => setOpen(img.id)} />)}
      </div>
      {!!data && data.total > PAGE && (
        <div className="flex items-center justify-center gap-2">
          <Button size="sm" variant="outline" disabled={page === 0} onClick={() => setPage(page - 1)}>Previous</Button>
          <span className="text-sm text-muted-foreground">Page {page + 1} / {Math.ceil(data.total / PAGE)}</span>
          <Button size="sm" variant="outline" disabled={(page + 1) * PAGE >= data.total} onClick={() => setPage(page + 1)}>Next</Button>
        </div>
      )}
      <Drawer open={!!open} onOpenChange={(o) => !o && setOpen(null)} title="Asset details">{open && <Detail id={open} onClose={() => setOpen(null)} />}</Drawer>
      <Dialog open={!!bulk} onOpenChange={(o) => !o && setBulk(null)} title="Add to project" footer={<Button disabled={!bulk?.project} loading={addToProject.isPending} onClick={() => addToProject.mutate(undefined)}>Add</Button>}>
        {bulk && (
          <div className="space-y-3">
            <Field label="Project"><Select value={bulk.project} onChange={(e) => setBulk({ ...bulk, project: e.target.value, folder: "" })} placeholder="Choose" options={(projects ?? []).map((p) => ({ value: p.id, label: p.name }))} /></Field>
            <Field label="Folder"><Select value={bulk.folder} onChange={(e) => setBulk({ ...bulk, folder: e.target.value })} placeholder="Project root" options={(projectDetail?.folders ?? []).map((fo: Folder) => ({ value: fo.id, label: fo.name }))} /></Field>
            <Field label="Tags"><Input value={bulk.tags} onChange={(e) => setBulk({ ...bulk, tags: e.target.value })} /></Field>
          </div>
        )}
      </Dialog>
    </div>
  );
}
