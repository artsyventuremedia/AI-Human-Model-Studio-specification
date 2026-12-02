"use client";

import { ImagePlus, Megaphone, Pencil, Plus, Trash2 } from "lucide-react";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { useEffect, useState } from "react";
import { ImageGrid, ImagePicker, StatusBadge } from "@/components/studio";
import { Dialog } from "@/components/ui/overlays";
import { Button, Card, CardBody, CardHeader, EmptyState, Field, Input, PageHeader, Select, Spinner, Textarea } from "@/components/ui/primitives";
import { api } from "@/lib/api";
import { useAction, useApi } from "@/lib/hooks";
import type { Brand, Campaign, Influencer, Project } from "@/lib/types";
import { cn, titleCase } from "@/lib/utils";

const STATUSES = ["planning", "active", "paused", "completed"];
interface Form { name: string; brand: string; brand_id: string; influencer_id: string; project_id: string; objective: string; status: string; start_date: string; end_date: string; notes: string }
const blank = (p?: Partial<Form>): Form => ({ name: "", brand: "", brand_id: "", influencer_id: "", project_id: "", objective: "", status: "planning", start_date: "", end_date: "", notes: "", ...p });
const toBody = (f: Form) => ({ ...f, brand_id: f.brand_id || null, influencer_id: f.influencer_id || null, project_id: f.project_id || null, start_date: f.start_date || null, end_date: f.end_date || null });

function CampaignForm({ f, setF }: { f: Form; setF: (f: Form) => void }) {
  const { data: brands } = useApi<Brand[]>("/brands");
  const { data: personas } = useApi<Influencer[]>("/influencers");
  const { data: projects } = useApi<Project[]>("/projects");
  const k = (key: keyof Form) => ({ value: f[key], onChange: (e: React.ChangeEvent<HTMLInputElement | HTMLTextAreaElement | HTMLSelectElement>) => setF({ ...f, [key]: e.target.value }) });
  return (
    <div className="grid gap-3 md:grid-cols-2">
      <Field label="Campaign name"><Input {...k("name")} /></Field>
      <Field label="Status"><Select {...k("status")} options={STATUSES.map((s) => ({ value: s, label: titleCase(s) }))} /></Field>
      <Field label="Brand"><Select {...k("brand_id")} placeholder="None / free text" options={(brands ?? []).map((b) => ({ value: b.id, label: b.name }))} /></Field>
      {!f.brand_id && <Field label="Brand (text)"><Input {...k("brand")} /></Field>}
      <Field label="Influencer / ambassador"><Select {...k("influencer_id")} placeholder="None" options={(personas ?? []).map((p) => ({ value: p.id, label: `${p.name} (${p.kind ?? "influencer"})` }))} /></Field>
      <Field label="Project"><Select {...k("project_id")} placeholder="None" options={(projects ?? []).map((p) => ({ value: p.id, label: p.name }))} /></Field>
      <Field label="Start date"><Input type="date" {...k("start_date")} /></Field>
      <Field label="End date"><Input type="date" {...k("end_date")} /></Field>
      <Field label="Objective" className="md:col-span-2"><Textarea {...k("objective")} /></Field>
      <Field label="Notes" className="md:col-span-2"><Textarea {...k("notes")} /></Field>
    </div>
  );
}

function CampaignDetail({ id }: { id: string }) {
  const router = useRouter();
  const { data: c, isLoading } = useApi<Campaign>(`/campaigns/${id}`);
  const [edit, setEdit] = useState<Form | null>(null);
  const [picker, setPicker] = useState(false);
  const inv = ["/campaigns"];
  const save = useAction(() => api.patch(`/campaigns/${id}`, toBody(edit!)), { invalidate: inv, success: "Campaign updated", onSuccess: () => setEdit(null) });
  const del = useAction(() => api.del(`/campaigns/${id}`), { invalidate: inv, success: "Campaign deleted", onSuccess: () => router.replace("/campaigns") });
  const add = useAction((imageId: string) => api.post(`/campaigns/${id}/images`, { image_ids: [imageId] }), { invalidate: inv, success: "Image attached" });
  const detach = useAction((imageId: string) => api.patch(`/campaigns/${id}`, { image_ids: c!.image_ids.filter((x) => x !== imageId) }), { invalidate: inv });
  if (isLoading || !c) return <Spinner />;
  return (
    <div className="space-y-4">
      <Card>
        <CardHeader title={<span className="flex items-center gap-2">{c.name} <StatusBadge status={c.status} /></span>} description={`${c.brand || "No brand"} · ${c.start_date ?? "?"} → ${c.end_date ?? "?"}`}
          actions={<>
            <Button size="sm" variant="outline" onClick={() => setEdit(blank({ name: c.name, brand: c.brand, brand_id: c.brand_id ?? "", influencer_id: c.influencer_id ?? "", project_id: c.project_id ?? "", objective: c.objective, status: c.status, start_date: c.start_date ?? "", end_date: c.end_date ?? "", notes: c.notes }))}><Pencil /> Edit</Button>
            <Button size="sm" variant="ghost" onClick={() => confirm("Delete campaign?") && del.mutate(undefined)}><Trash2 /></Button>
          </>} />
        <CardBody className="space-y-2 text-sm">
          {c.objective && <p><span className="text-muted-foreground">Objective:</span> {c.objective}</p>}
          {c.notes && <p className="text-muted-foreground">{c.notes}</p>}
          <div className="flex gap-2">
            {c.influencer_id && <Button size="sm" variant="ghost" asChild><Link href={`/influencers?id=${c.influencer_id}`}>Open persona</Link></Button>}
            <Button size="sm" variant="ghost" asChild><Link href={`/photoshoot`}>New photoshoot for campaign</Link></Button>
          </div>
        </CardBody>
      </Card>
      <Card>
        <CardHeader title={`Creative collection (${c.images?.length ?? 0})`} actions={<Button size="sm" onClick={() => setPicker(true)}><ImagePlus /> Attach image</Button>} />
        <CardBody>{c.images?.length ? <ImageGrid images={c.images} columns={5} footer={(img) => <Button size="sm" variant="ghost" onClick={() => detach.mutate(img.id)}>Detach</Button>} /> : <p className="text-sm text-muted-foreground">No images attached.</p>}</CardBody>
      </Card>
      <Card>
        <CardHeader title="Photoshoots" />
        <CardBody className="space-y-1">
          {!c.photoshoots?.length && <p className="text-sm text-muted-foreground">Choose this campaign when creating a photoshoot.</p>}
          {c.photoshoots?.map((s) => <Link key={s.id} href={`/photoshoot?id=${s.id}`} className="flex justify-between rounded-lg p-2 text-sm hover:bg-muted"><span>{s.name}</span><StatusBadge status={s.status} /></Link>)}
        </CardBody>
      </Card>
      <ImagePicker open={picker} onOpenChange={setPicker} onPick={(img) => add.mutate(img.id)} />
      <Dialog open={!!edit} onOpenChange={(o) => !o && setEdit(null)} title="Edit campaign" wide footer={<Button loading={save.isPending} onClick={() => save.mutate(undefined)}>Save</Button>}>
        {edit && <CampaignForm f={edit} setF={setEdit} />}
      </Dialog>
    </div>
  );
}

export default function CampaignsPage() {
  const router = useRouter();
  const params = useSearchParams();
  const selected = params.get("id");
  const [filter, setFilter] = useState({ status: "", brand_id: "" });
  const { data: brands } = useApi<Brand[]>("/brands");
  const { data, isLoading } = useApi<Campaign[]>("/campaigns", { status: filter.status || undefined, brand_id: filter.brand_id || undefined });
  const [open, setOpen] = useState(false);
  const [f, setF] = useState(blank());
  useEffect(() => {
    if (params.get("new")) { setF(blank({ influencer_id: params.get("influencer") ?? "", brand_id: params.get("brand") ?? "" })); setOpen(true); }
  }, [params]);
  const create = useAction(() => api.post<Campaign>("/campaigns", { ...toBody(f), image_ids: [] }), { invalidate: ["/campaigns", "/dashboard"], success: "Campaign created", onSuccess: (c) => { setOpen(false); router.push(`/campaigns?id=${c.id}`); } });
  return (
    <div className="space-y-6">
      <PageHeader title="Campaign Management" description="Plan campaigns by brand and persona, attach creative collections and photoshoots, and track status."
        actions={<Button variant="gradient" onClick={() => { setF(blank()); setOpen(true); }}><Plus /> New campaign</Button>} />
      <div className="grid gap-6 lg:grid-cols-[320px_1fr]">
        <div className="space-y-3">
          <Card className="space-y-2 p-3">
            <Select value={filter.status} onChange={(e) => setFilter({ ...filter, status: e.target.value })} placeholder="All statuses" options={STATUSES} />
            <Select value={filter.brand_id} onChange={(e) => setFilter({ ...filter, brand_id: e.target.value })} placeholder="All brands" options={(brands ?? []).map((b) => ({ value: b.id, label: b.name }))} />
          </Card>
          <Card className="p-2">
            {isLoading && <Spinner />}
            {!isLoading && !data?.length && <p className="p-3 text-sm text-muted-foreground">No campaigns.</p>}
            {data?.map((c) => (
              <button key={c.id} onClick={() => router.push(`/campaigns?id=${c.id}`)} className={cn("w-full rounded-lg p-2 text-left hover:bg-muted", selected === c.id && "bg-primary/10")}>
                <div className="flex items-center justify-between"><span className="truncate text-sm font-medium">{c.name}</span><StatusBadge status={c.status} /></div>
                <p className="text-xs text-muted-foreground">{c.brand || "—"} · {c.image_ids.length} images</p>
              </button>
            ))}
          </Card>
        </div>
        <div>{selected ? <CampaignDetail key={selected} id={selected} /> : <EmptyState icon={<Megaphone />} title="Select or create a campaign" />}</div>
      </div>
      <Dialog open={open} onOpenChange={setOpen} title="New campaign" wide footer={<Button disabled={!f.name} loading={create.isPending} onClick={() => create.mutate(undefined)}>Create</Button>}>
        <CampaignForm f={f} setF={setF} />
      </Dialog>
    </div>
  );
}
