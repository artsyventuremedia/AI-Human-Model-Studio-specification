"use client";

import { Archive, ArchiveRestore, Copy, Folder as FolderIcon, FolderKanban, FolderPlus, History, Pencil, Plus, Trash2 } from "lucide-react";
import { useRouter, useSearchParams } from "next/navigation";
import { useState } from "react";
import { ImageCard } from "@/components/studio";
import { Dialog } from "@/components/ui/overlays";
import { Badge, Button, Card, CardBody, CardHeader, Checkbox, EmptyState, Field, Input, PageHeader, Select, Spinner, Textarea } from "@/components/ui/primitives";
import { api } from "@/lib/api";
import { useAction, useApi } from "@/lib/hooks";
import type { Folder, Project, ProjectAsset } from "@/lib/types";
import { cn, splitList, timeAgo } from "@/lib/utils";

function FolderTree({ folders, parent, depth, active, onSelect, onRename, onDelete }: { folders: Folder[]; parent: string | null; depth: number; active: string; onSelect: (id: string) => void; onRename: (f: Folder) => void; onDelete: (f: Folder) => void }) {
  return (
    <>
      {folders.filter((f) => f.parent_id === parent).map((f) => (
        <div key={f.id}>
          <div className={cn("group flex items-center gap-1 rounded-lg px-2 py-1 text-sm hover:bg-muted", active === f.id && "bg-primary/10 text-primary")} style={{ paddingLeft: 8 + depth * 14 }}>
            <button className="flex flex-1 items-center gap-2 text-left" onClick={() => onSelect(f.id)}><FolderIcon className="size-4" /> {f.name}</button>
            <button className="opacity-0 group-hover:opacity-100" aria-label="Rename" onClick={() => onRename(f)}><Pencil className="size-3" /></button>
            <button className="opacity-0 group-hover:opacity-100" aria-label="Delete" onClick={() => onDelete(f)}><Trash2 className="size-3" /></button>
          </div>
          <FolderTree folders={folders} parent={f.id} depth={depth + 1} active={active} onSelect={onSelect} onRename={onRename} onDelete={onDelete} />
        </div>
      ))}
    </>
  );
}

function ProjectDetail({ id }: { id: string }) {
  const router = useRouter();
  const { data: p, isLoading } = useApi<Project>(`/projects/${id}`);
  const [folder, setFolder] = useState("");
  const [q, setQ] = useState("");
  const [tag, setTag] = useState("");
  const { data: assets } = useApi<ProjectAsset[]>(`/projects/${id}/assets`, { folder_id: folder || undefined, q: q || undefined, tag: tag || undefined });
  const [edit, setEdit] = useState<{ name: string; description: string; tags: string; saved_settings: string } | null>(null);
  const [folderDlg, setFolderDlg] = useState<{ id?: string; name: string; parent_id: string } | null>(null);
  const [assetDlg, setAssetDlg] = useState<ProjectAsset | null>(null);
  const [assetForm, setAssetForm] = useState({ folder_id: "", tags: "", note: "" });
  const inv = [`/projects/${id}`, "/projects"];
  const save = useAction(() => {
    let settings: unknown = {};
    try { settings = JSON.parse(edit!.saved_settings || "{}"); } catch { throw new Error("Saved settings must be valid JSON"); }
    return api.patch(`/projects/${id}`, { name: edit!.name, description: edit!.description, tags: splitList(edit!.tags), saved_settings: settings });
  }, { invalidate: inv, success: "Project saved", onSuccess: () => setEdit(null) });
  const action = useAction((a: "duplicate" | "archive" | "unarchive") => api.post<Project>(`/projects/${id}/${a}`), { invalidate: inv, success: "Done", onSuccess: (r, a) => a === "duplicate" && router.push(`/projects?id=${r.id}`) });
  const del = useAction(() => api.del(`/projects/${id}`), { invalidate: ["/projects"], success: "Project deleted", onSuccess: () => router.replace("/projects") });
  const saveFolder = useAction(() => folderDlg!.id
    ? api.patch(`/projects/${id}/folders/${folderDlg!.id}`, { name: folderDlg!.name })
    : api.post(`/projects/${id}/folders`, { name: folderDlg!.name, parent_id: folderDlg!.parent_id || null }), { invalidate: inv, onSuccess: () => setFolderDlg(null) });
  const delFolder = useAction((f: Folder) => api.del(`/projects/${id}/folders/${f.id}`), { invalidate: inv, success: "Folder deleted" });
  const saveAsset = useAction(() => api.patch(`/projects/${id}/assets/${assetDlg!.id}`, { folder_id: assetForm.folder_id || null, clear_folder: !assetForm.folder_id, tags: splitList(assetForm.tags), note: assetForm.note }), { invalidate: [`/projects/${id}`], success: "Asset updated", onSuccess: () => setAssetDlg(null) });
  const removeAsset = useAction((aid: string) => api.del(`/projects/${id}/assets/${aid}`), { invalidate: [`/projects/${id}`], success: "Removed from project" });

  if (isLoading || !p) return <Spinner />;
  const folders = p.folders ?? [];
  return (
    <div className="space-y-4">
      <Card>
        <CardHeader title={<span className="flex items-center gap-2">{p.name} {p.archived && <Badge>Archived</Badge>} <Badge tone="info">rev {p.revision}</Badge></span>} description={p.description}
          actions={<>
            <Button size="sm" variant="outline" onClick={() => setEdit({ name: p.name, description: p.description, tags: p.tags.join(", "), saved_settings: JSON.stringify(p.saved_settings, null, 2) })}><Pencil /> Edit</Button>
            <Button size="sm" variant="outline" onClick={() => action.mutate("duplicate")}><Copy /> Duplicate</Button>
            <Button size="sm" variant="outline" onClick={() => action.mutate(p.archived ? "unarchive" : "archive")}>{p.archived ? <><ArchiveRestore /> Unarchive</> : <><Archive /> Archive</>}</Button>
            <Button size="sm" variant="ghost" onClick={() => confirm("Delete project and its folders? Images stay in the gallery.") && del.mutate(undefined)}><Trash2 /></Button>
          </>} />
        <CardBody className="flex flex-wrap gap-2 text-sm">
          <Badge>{p.asset_count} assets</Badge><Badge>{p.image_count} images</Badge><Badge>{p.model_count} models</Badge>
          {p.tags.map((t) => <Badge key={t} tone="primary">{t}</Badge>)}
        </CardBody>
      </Card>
      <div className="grid gap-4 lg:grid-cols-[240px_1fr]">
        <Card className="h-fit p-2">
          <div className="mb-1 flex items-center justify-between px-2"><span className="text-xs uppercase text-muted-foreground">Folders</span>
            <Button size="icon" variant="ghost" aria-label="New folder" onClick={() => setFolderDlg({ name: "", parent_id: folder })}><FolderPlus /></Button></div>
          <button className={cn("w-full rounded-lg px-2 py-1 text-left text-sm hover:bg-muted", !folder && "bg-primary/10 text-primary")} onClick={() => setFolder("")}>All assets</button>
          <FolderTree folders={folders} parent={null} depth={0} active={folder} onSelect={setFolder} onRename={(f) => setFolderDlg({ id: f.id, name: f.name, parent_id: f.parent_id ?? "" })} onDelete={(f) => confirm(`Delete folder ${f.name}?`) && delFolder.mutate(f)} />
        </Card>
        <div className="space-y-3">
          <div className="flex gap-2"><Input placeholder="Search notes/tags" value={q} onChange={(e) => setQ(e.target.value)} /><Input className="w-40" placeholder="Tag" value={tag} onChange={(e) => setTag(e.target.value)} /></div>
          {!assets?.length && <EmptyState title="No assets here" description="Add images from the Asset Gallery (select → Add to project)." />}
          <div className="grid grid-cols-2 gap-3 md:grid-cols-3 xl:grid-cols-5">
            {assets?.map((a) => a.image && (
              <ImageCard key={a.id} img={a.image} onOpen={() => { setAssetDlg(a); setAssetForm({ folder_id: a.folder_id ?? "", tags: a.tags.join(", "), note: a.note }); }}
                footer={<div className="flex flex-wrap gap-1">{a.tags.map((t) => <Badge key={t}>{t}</Badge>)}{a.note && <p className="w-full truncate text-xs text-muted-foreground">{a.note}</p>}</div>} />
            ))}
          </div>
        </div>
      </div>
      <Card>
        <CardHeader title={<span className="flex items-center gap-2"><History className="size-4" /> Revision log</span>} />
        <CardBody className="space-y-1 text-sm">{[...p.revision_log].reverse().map((r) => <div key={r.rev + r.at} className="flex justify-between"><span>r{r.rev} · {r.action}</span><span className="text-xs text-muted-foreground">{timeAgo(r.at)}</span></div>)}</CardBody>
      </Card>
      <Dialog open={!!edit} onOpenChange={(o) => !o && setEdit(null)} title="Edit project" footer={<Button loading={save.isPending} onClick={() => save.mutate(undefined)}>Save</Button>}>
        {edit && (
          <div className="space-y-3">
            <Field label="Name"><Input value={edit.name} onChange={(e) => setEdit({ ...edit, name: e.target.value })} /></Field>
            <Field label="Description"><Textarea value={edit.description} onChange={(e) => setEdit({ ...edit, description: e.target.value })} /></Field>
            <Field label="Tags"><Input value={edit.tags} onChange={(e) => setEdit({ ...edit, tags: e.target.value })} /></Field>
            <Field label="Saved generation settings (JSON)"><Textarea className="min-h-32 font-mono text-xs" value={edit.saved_settings} onChange={(e) => setEdit({ ...edit, saved_settings: e.target.value })} /></Field>
          </div>
        )}
      </Dialog>
      <Dialog open={!!folderDlg} onOpenChange={(o) => !o && setFolderDlg(null)} title={folderDlg?.id ? "Rename folder" : "New folder"} footer={<Button disabled={!folderDlg?.name} loading={saveFolder.isPending} onClick={() => saveFolder.mutate(undefined)}>Save</Button>}>
        {folderDlg && (
          <div className="space-y-3">
            <Field label="Name"><Input value={folderDlg.name} onChange={(e) => setFolderDlg({ ...folderDlg, name: e.target.value })} /></Field>
            {!folderDlg.id && <Field label="Parent"><Select value={folderDlg.parent_id} onChange={(e) => setFolderDlg({ ...folderDlg, parent_id: e.target.value })} placeholder="Root" options={folders.map((f) => ({ value: f.id, label: f.name }))} /></Field>}
          </div>
        )}
      </Dialog>
      <Dialog open={!!assetDlg} onOpenChange={(o) => !o && setAssetDlg(null)} title="Organise asset" footer={<>
        <Button variant="ghost" onClick={() => { removeAsset.mutate(assetDlg!.id); setAssetDlg(null); }}>Remove from project</Button>
        <Button loading={saveAsset.isPending} onClick={() => saveAsset.mutate(undefined)}>Save</Button></>}>
        <div className="space-y-3">
          <Field label="Folder"><Select value={assetForm.folder_id} onChange={(e) => setAssetForm({ ...assetForm, folder_id: e.target.value })} placeholder="Project root" options={folders.map((f) => ({ value: f.id, label: f.name }))} /></Field>
          <Field label="Tags"><Input value={assetForm.tags} onChange={(e) => setAssetForm({ ...assetForm, tags: e.target.value })} /></Field>
          <Field label="Note"><Textarea value={assetForm.note} onChange={(e) => setAssetForm({ ...assetForm, note: e.target.value })} /></Field>
        </div>
      </Dialog>
    </div>
  );
}

export default function ProjectsPage() {
  const router = useRouter();
  const params = useSearchParams();
  const selected = params.get("id");
  const [archived, setArchived] = useState(false);
  const [q, setQ] = useState("");
  const { data, isLoading } = useApi<Project[]>("/projects", { archived, q: q || undefined });
  const [open, setOpen] = useState(false);
  const [f, setF] = useState({ name: "", description: "", tags: "" });
  const create = useAction(() => api.post<Project>("/projects", { name: f.name, description: f.description, tags: splitList(f.tags), saved_settings: {} }), {
    invalidate: ["/projects", "/dashboard"], success: "Project created", onSuccess: (p) => { setOpen(false); setF({ name: "", description: "", tags: "" }); router.push(`/projects?id=${p.id}`); },
  });
  return (
    <div className="space-y-6">
      <PageHeader title="Projects" description="Organise assets into projects and folders with tags, notes, saved settings and revision tracking." actions={<Button variant="gradient" onClick={() => setOpen(true)}><Plus /> New project</Button>} />
      <div className="grid gap-6 lg:grid-cols-[300px_1fr]">
        <div className="space-y-3">
          <Card className="space-y-2 p-3">
            <Input placeholder="Search projects" value={q} onChange={(e) => setQ(e.target.value)} />
            <Checkbox checked={archived} onChange={setArchived} label="Show archived" />
          </Card>
          <Card className="p-2">
            {isLoading && <Spinner />}
            {!isLoading && !data?.length && <p className="p-3 text-sm text-muted-foreground">No projects.</p>}
            {data?.map((p) => (
              <button key={p.id} onClick={() => router.push(`/projects?id=${p.id}`)} className={cn("w-full rounded-lg p-2 text-left hover:bg-muted", selected === p.id && "bg-primary/10")}>
                <p className="truncate text-sm font-medium">{p.name}</p>
                <p className="text-xs text-muted-foreground">{p.asset_count ?? 0} assets · {timeAgo(p.updated_at)}</p>
              </button>
            ))}
          </Card>
        </div>
        <div>{selected ? <ProjectDetail key={selected} id={selected} /> : <EmptyState icon={<FolderKanban />} title="Select or create a project" />}</div>
      </div>
      <Dialog open={open} onOpenChange={setOpen} title="New project" footer={<Button disabled={!f.name} loading={create.isPending} onClick={() => create.mutate(undefined)}>Create</Button>}>
        <div className="space-y-3">
          <Field label="Name"><Input value={f.name} onChange={(e) => setF({ ...f, name: e.target.value })} /></Field>
          <Field label="Description"><Textarea value={f.description} onChange={(e) => setF({ ...f, description: e.target.value })} /></Field>
          <Field label="Tags"><Input value={f.tags} onChange={(e) => setF({ ...f, tags: e.target.value })} /></Field>
        </div>
      </Dialog>
    </div>
  );
}
