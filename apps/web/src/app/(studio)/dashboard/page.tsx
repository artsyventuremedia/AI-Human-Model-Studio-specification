"use client";

import { Coins, Cpu, HardDrive, Heart, Images, Loader, Palette, Search, Sparkles, Star, Users } from "lucide-react";
import Link from "next/link";
import { useState } from "react";
import { ImageGrid, JobCard, ModelChip, StatusBadge } from "@/components/studio";
import { Badge, Button, Card, CardBody, CardHeader, EmptyState, Input, PageHeader, Spinner, Stat } from "@/components/ui/primitives";
import { api } from "@/lib/api";
import { useAction, useApi } from "@/lib/hooks";
import { formatBytes } from "@/lib/image-tools";
import { useApp } from "@/lib/store";
import type { Campaign, ImageAsset, Job, ModelProfile, Photoshoot, Project } from "@/lib/types";
import { timeAgo, titleCase } from "@/lib/utils";

interface Dashboard {
  totals: Record<string, number>;
  active_jobs: Job[];
  recent_jobs: Job[];
  recent_projects: Project[];
  recent_photoshoots: Photoshoot[];
  recent_campaigns: Campaign[];
  saved_models: ModelProfile[];
  favorite_images: ImageAsset[];
  gpu_status: { pools: Record<string, { online: number; unavailable: number; busy: number }>; workers_visible: number };
  recent_activity: { action: string; target_type: string | null; at: string }[];
}

function GlobalSearch() {
  const [q, setQ] = useState("");
  const [term, setTerm] = useState("");
  const { data, isFetching } = useApi<{ models: ModelProfile[]; projects: Project[] }>(term ? "/assets/search" : null, { q: term });
  return (
    <Card>
      <CardBody className="space-y-3">
        <form className="flex gap-2" onSubmit={(e) => { e.preventDefault(); setTerm(q.trim()); }}>
          <Input placeholder="Search models (name / HM-ID) and projects…" value={q} onChange={(e) => setQ(e.target.value)} />
          <Button type="submit" variant="secondary" loading={isFetching}>
            <Search /> Search
          </Button>
        </form>
        {data && (
          <div className="grid gap-3 sm:grid-cols-2">
            <div>
              <p className="mb-1 text-xs uppercase text-muted-foreground">Models</p>
              {data.models.length ? data.models.map((m) => (
                <Link key={m.id} href={`/identity?model=${m.id}`} className="block rounded-lg p-1.5 hover:bg-muted"><ModelChip model={m} /></Link>
              )) : <p className="text-sm text-muted-foreground">No matches</p>}
            </div>
            <div>
              <p className="mb-1 text-xs uppercase text-muted-foreground">Projects</p>
              {data.projects.length ? data.projects.map((p) => (
                <Link key={p.id} href={`/projects?id=${p.id}`} className="block rounded-lg p-1.5 text-sm hover:bg-muted">{p.name}</Link>
              )) : <p className="text-sm text-muted-foreground">No matches</p>}
            </div>
          </div>
        )}
      </CardBody>
    </Card>
  );
}

export default function DashboardPage() {
  const user = useApp((s) => s.user);
  const { data, isLoading, error } = useApi<Dashboard>("/dashboard", undefined, { refetchInterval: 15_000 });
  const cancel = useAction((id: string) => api.post(`/generation/jobs/${id}/cancel`), { invalidate: ["/dashboard"], success: "Job cancelled" });

  if (isLoading) return <Spinner />;
  if (error || !data) return <EmptyState title="Could not load dashboard" description={String((error as Error)?.message ?? "")} />;
  const t = data.totals;
  const pools = Object.entries(data.gpu_status.pools);
  return (
    <div className="space-y-6">
      <PageHeader
        title={`Welcome back${user?.full_name ? `, ${user.full_name.split(" ")[0]}` : ""}`}
        description="Your creative studio at a glance."
        actions={<Button variant="gradient" asChild><Link href="/create"><Sparkles /> Create a model</Link></Button>}
      />
      <div className="grid grid-cols-2 gap-3 md:grid-cols-4 xl:grid-cols-7">
        <Stat label="Models" value={t.models} icon={<Users />} />
        <Stat label="Images" value={t.images} icon={<Images />} />
        <Stat label="Favourites" value={t.favorites} icon={<Heart />} />
        <Stat label="Influencers" value={t.influencers} icon={<Star />} />
        <Stat label="Ambassadors" value={t.ambassadors} icon={<Palette />} />
        <Stat label="Storage" value={formatBytes(t.storage_bytes)} icon={<HardDrive />} />
        <Stat label="Credits" value={t.credit_balance} icon={<Coins />} hint={<Link href="/billing" className="text-primary">Billing →</Link>} />
      </div>
      <GlobalSearch />
      <div className="grid gap-6 xl:grid-cols-3">
        <Card className="xl:col-span-2">
          <CardHeader title={<span className="flex items-center gap-2"><Loader className="size-4" /> Active generation jobs ({t.active_jobs})</span>} actions={<Button size="sm" variant="ghost" asChild><Link href="/jobs">All jobs</Link></Button>} />
          <CardBody className="space-y-2">
            {data.active_jobs.length ? data.active_jobs.map((j) => <JobCard key={j.id} job={j} onCancel={() => cancel.mutate(j.id)} />) : <p className="text-sm text-muted-foreground">No jobs running.</p>}
          </CardBody>
        </Card>
        <Card>
          <CardHeader title={<span className="flex items-center gap-2"><Cpu className="size-4" /> GPU execution status</span>} description={`${data.gpu_status.workers_visible} worker(s) visible`} />
          <CardBody className="space-y-2">
            {!pools.length && <p className="text-sm text-amber-500">No GPU workers are online. Jobs will queue until a worker connects (cloud, private or your desktop&apos;s local agent).</p>}
            {pools.map(([pool, s]) => (
              <div key={pool} className="flex items-center justify-between rounded-lg border border-border px-3 py-2 text-sm">
                <span className="font-medium">{titleCase(pool)}</span>
                <span className="flex gap-1">
                  <Badge tone={s.online ? "success" : "danger"}>{s.online} online</Badge>
                  {s.busy > 0 && <Badge tone="info">{s.busy} busy</Badge>}
                  {s.unavailable > 0 && <Badge tone="warning">{s.unavailable} unavailable</Badge>}
                </span>
              </div>
            ))}
          </CardBody>
        </Card>
      </div>
      <div className="grid gap-6 lg:grid-cols-3">
        <Card>
          <CardHeader title="Saved models" actions={<Button size="sm" variant="ghost" asChild><Link href="/models">Library</Link></Button>} />
          <CardBody className="space-y-2">
            {data.saved_models.length ? data.saved_models.map((m) => (
              <Link key={m.id} href={`/identity?model=${m.id}`} className="block rounded-lg p-1 hover:bg-muted"><ModelChip model={m} /></Link>
            )) : <p className="text-sm text-muted-foreground">No models yet.</p>}
          </CardBody>
        </Card>
        <Card>
          <CardHeader title="Recent projects" actions={<Button size="sm" variant="ghost" asChild><Link href="/projects">Projects</Link></Button>} />
          <CardBody className="space-y-1">
            {data.recent_projects.length ? data.recent_projects.map((p) => (
              <Link key={p.id} href={`/projects?id=${p.id}`} className="flex justify-between rounded-lg p-2 text-sm hover:bg-muted"><span>{p.name}</span><span className="text-xs text-muted-foreground">{timeAgo(p.updated_at)}</span></Link>
            )) : <p className="text-sm text-muted-foreground">No projects.</p>}
          </CardBody>
        </Card>
        <Card>
          <CardHeader title="Recent photoshoots & campaigns" />
          <CardBody className="space-y-1">
            {data.recent_photoshoots.map((p) => (
              <Link key={p.id} href={`/photoshoot?id=${p.id}`} className="flex items-center justify-between rounded-lg p-2 text-sm hover:bg-muted"><span>📸 {p.name}</span><StatusBadge status={p.status} /></Link>
            ))}
            {data.recent_campaigns.map((c) => (
              <Link key={c.id} href={`/campaigns?id=${c.id}`} className="flex items-center justify-between rounded-lg p-2 text-sm hover:bg-muted"><span>📣 {c.name}</span><StatusBadge status={c.status} /></Link>
            ))}
            {!data.recent_photoshoots.length && !data.recent_campaigns.length && <p className="text-sm text-muted-foreground">Nothing yet.</p>}
          </CardBody>
        </Card>
      </div>
      <Card>
        <CardHeader title="Favourite images" actions={<Button size="sm" variant="ghost" asChild><Link href="/gallery?favorite=1">Gallery</Link></Button>} />
        <CardBody>{data.favorite_images.length ? <ImageGrid images={data.favorite_images} columns={6} /> : <p className="text-sm text-muted-foreground">Mark images as favourite in the gallery.</p>}</CardBody>
      </Card>
      <div className="grid gap-6 lg:grid-cols-2">
        <Card>
          <CardHeader title="Generation history" />
          <CardBody className="space-y-2">{data.recent_jobs.map((j) => <Link key={j.id} href={`/jobs?id=${j.id}`} className="block"><JobCard job={j} compact /></Link>)}</CardBody>
        </Card>
        <Card>
          <CardHeader title="Recent activity" />
          <CardBody className="space-y-1 text-sm">
            {data.recent_activity.map((a, i) => (
              <div key={i} className="flex justify-between border-b border-border py-1.5 last:border-0">
                <span>{titleCase(a.action.replace(".", " "))}</span>
                <span className="text-xs text-muted-foreground">{timeAgo(a.at)}</span>
              </div>
            ))}
          </CardBody>
        </Card>
      </div>
    </div>
  );
}
