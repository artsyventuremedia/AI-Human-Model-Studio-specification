"use client";

import { Archive, ArchiveRestore, Camera, Copy, Heart, MoreHorizontal, Pencil, ScanFace, Search, Sparkles, Trash2 } from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useMemo, useState } from "react";
import { StatusBadge } from "@/components/studio";
import { DropdownContent, DropdownItem, DropdownMenu, DropdownSeparator, DropdownTrigger } from "@/components/ui/overlays";
import { Badge, Button, Card, Checkbox, EmptyState, Input, PageHeader, Select, Spinner } from "@/components/ui/primitives";
import { api, fileUrl } from "@/lib/api";
import { useAction, useApi } from "@/lib/hooks";
import type { Category, ModelProfile } from "@/lib/types";
import { cn, timeAgo } from "@/lib/utils";

const PAGE = 12;

export default function ModelLibraryPage() {
  const router = useRouter();
  const [q, setQ] = useState("");
  const [search, setSearch] = useState("");
  const [gender, setGender] = useState("");
  const [status, setStatus] = useState("");
  const [category, setCategory] = useState("");
  const [favOnly, setFavOnly] = useState(false);
  const [page, setPage] = useState(0);
  const { data: categories } = useApi<Category[]>("/categories");
  const { data, isLoading } = useApi<ModelProfile[]>("/models", { q: search || undefined, gender: gender || undefined, status: status || undefined, category_id: category || undefined });

  const filtered = useMemo(() => (data ?? []).filter((m) => !favOnly || m.is_favorite), [data, favOnly]);
  const pageItems = filtered.slice(page * PAGE, (page + 1) * PAGE);
  const inv = ["/models", "/dashboard"];
  const fav = useAction((m: ModelProfile) => api.patch(`/models/${m.id}`, { is_favorite: !m.is_favorite }), { invalidate: inv });
  const duplicate = useAction((id: string) => api.post<ModelProfile>(`/models/${id}/duplicate`), { invalidate: inv, success: (m) => `Duplicated as ${m.model_code}` });
  const archive = useAction((m: ModelProfile) => api.post(`/models/${m.id}/${m.status === "archived" ? "restore" : "archive"}`), { invalidate: inv, success: "Updated" });
  const remove = useAction((id: string) => api.del(`/models/${id}`), { invalidate: inv, success: "Model deleted" });
  const catName = (id: string | null) => categories?.find((c) => c.id === id)?.name;

  return (
    <div className="space-y-6">
      <PageHeader title="Model Library" description="Every saved model has a permanent identity record (HM-ID), references and version history."
        actions={<Button variant="gradient" asChild><Link href="/create"><Sparkles /> New model</Link></Button>} />
      <Card className="flex flex-wrap items-center gap-2 p-3">
        <form className="flex flex-1 gap-2" onSubmit={(e) => { e.preventDefault(); setSearch(q); setPage(0); }}>
          <Input placeholder="Search name or HM-ID" value={q} onChange={(e) => setQ(e.target.value)} className="min-w-48" />
          <Button type="submit" variant="secondary"><Search /></Button>
        </form>
        <Select className="w-36" value={gender} onChange={(e) => { setGender(e.target.value); setPage(0); }} placeholder="Any gender" options={["female", "male"]} />
        <Select className="w-44" value={category} onChange={(e) => { setCategory(e.target.value); setPage(0); }} placeholder="All categories" options={(categories ?? []).map((c) => ({ value: c.id, label: c.name }))} />
        <Select className="w-36" value={status} onChange={(e) => { setStatus(e.target.value); setPage(0); }} placeholder="Active & drafts" options={["active", "draft", "archived"]} />
        <Checkbox checked={favOnly} onChange={(v) => { setFavOnly(v); setPage(0); }} label="Favourites" />
      </Card>
      {isLoading && <Spinner />}
      {!isLoading && !filtered.length && <EmptyState icon={<ScanFace />} title="No models found" description="Create a model and save your favourite candidates as an identity." />}
      <div className="grid grid-cols-2 gap-4 md:grid-cols-3 xl:grid-cols-4">
        {pageItems.map((m) => (
          <Card key={m.id} className="overflow-hidden">
            <Link href={`/identity?model=${m.id}`}>
              {m.cover_url ? <img src={fileUrl(m.cover_url)} alt="" className="aspect-[4/5] w-full object-cover" /> : <div className="aspect-[4/5] bg-muted" />}
            </Link>
            <div className="space-y-2 p-3">
              <div className="flex items-start justify-between gap-2">
                <div className="min-w-0">
                  <p className="truncate font-medium">{m.name}</p>
                  <p className="font-mono text-xs text-muted-foreground">{m.model_code} · v{m.current_version}</p>
                </div>
                <div className="flex">
                  <Button size="icon" variant="ghost" aria-label="Favourite" onClick={() => fav.mutate(m)}>
                    <Heart className={cn(m.is_favorite && "fill-fuchsia-500 text-fuchsia-500")} />
                  </Button>
                  <DropdownMenu>
                    <DropdownTrigger asChild><Button size="icon" variant="ghost" aria-label="Actions"><MoreHorizontal /></Button></DropdownTrigger>
                    <DropdownContent>
                      <DropdownItem onSelect={() => router.push(`/identity?model=${m.id}`)}><ScanFace /> Identity studio</DropdownItem>
                      <DropdownItem onSelect={() => router.push(`/models/edit?id=${m.id}`)}><Pencil /> Customize & history</DropdownItem>
                      <DropdownItem onSelect={() => router.push(`/photoshoot?model=${m.id}`)}><Camera /> New photoshoot</DropdownItem>
                      <DropdownItem onSelect={() => duplicate.mutate(m.id)}><Copy /> Duplicate</DropdownItem>
                      <DropdownItem onSelect={() => archive.mutate(m)}>{m.status === "archived" ? <><ArchiveRestore /> Restore</> : <><Archive /> Archive</>}</DropdownItem>
                      <DropdownSeparator />
                      <DropdownItem danger onSelect={() => confirm(`Delete ${m.name} permanently?`) && remove.mutate(m.id)}><Trash2 /> Delete</DropdownItem>
                    </DropdownContent>
                  </DropdownMenu>
                </div>
              </div>
              <div className="flex flex-wrap gap-1">
                <StatusBadge status={m.status} />
                <Badge>{m.gender}</Badge>
                {catName(m.category_id) && <Badge tone="primary">{catName(m.category_id)}</Badge>}
                {m.has_lora && <Badge tone="info">LoRA</Badge>}
              </div>
              <p className="text-xs text-muted-foreground">Updated {timeAgo(m.updated_at)}</p>
            </div>
          </Card>
        ))}
      </div>
      {filtered.length > PAGE && (
        <div className="flex items-center justify-center gap-2">
          <Button variant="outline" size="sm" disabled={page === 0} onClick={() => setPage(page - 1)}>Previous</Button>
          <span className="text-sm text-muted-foreground">Page {page + 1} / {Math.ceil(filtered.length / PAGE)}</span>
          <Button variant="outline" size="sm" disabled={(page + 1) * PAGE >= filtered.length} onClick={() => setPage(page + 1)}>Next</Button>
        </div>
      )}
    </div>
  );
}
