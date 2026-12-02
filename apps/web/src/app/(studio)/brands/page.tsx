"use client";

import { ImageUp, Palette, Plus, Save, Trash2, UserPlus } from "lucide-react";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { useEffect, useState } from "react";
import { emptyPersona, formToPayload, PersonaFields, PersonaWorkspace } from "@/components/persona";
import { ModelChip, StatusBadge } from "@/components/studio";
import { Dialog } from "@/components/ui/overlays";
import { Badge, Button, Card, CardBody, CardHeader, EmptyState, Field, Input, PageHeader, Spinner, Textarea } from "@/components/ui/primitives";
import { api, fileUrl } from "@/lib/api";
import { useAction, useApi } from "@/lib/hooks";
import type { Brand, Influencer } from "@/lib/types";
import { cn, splitList } from "@/lib/utils";

interface BrandForm { name: string; description: string; palette: string; tone: string; dos: string; donts: string; styling: string; disclosure: string }
const toForm = (b?: Brand): BrandForm => ({
  name: b?.name ?? "", description: b?.description ?? "", palette: (b?.guidelines.palette ?? []).join(", "), tone: b?.guidelines.tone ?? "",
  dos: (b?.guidelines.dos ?? []).join("\n"), donts: (b?.guidelines.donts ?? []).join("\n"), styling: b?.guidelines.styling ?? "", disclosure: b?.guidelines.disclosure ?? "#ad · AI-generated brand ambassador",
});
const toBody = (f: BrandForm) => ({
  name: f.name, description: f.description,
  guidelines: { palette: splitList(f.palette), tone: f.tone, dos: f.dos.split("\n").map((x) => x.trim()).filter(Boolean), donts: f.donts.split("\n").map((x) => x.trim()).filter(Boolean), styling: f.styling, disclosure: f.disclosure },
});

function BrandFields({ f, setF }: { f: BrandForm; setF: (f: BrandForm) => void }) {
  const k = (key: keyof BrandForm) => ({ value: f[key], onChange: (e: React.ChangeEvent<HTMLInputElement | HTMLTextAreaElement>) => setF({ ...f, [key]: e.target.value }) });
  return (
    <div className="grid gap-3 md:grid-cols-2">
      <Field label="Brand name"><Input {...k("name")} /></Field>
      <Field label="Colour palette" hint="Comma-separated hex or names"><Input {...k("palette")} placeholder="#0F172A, ivory, gold" /></Field>
      <Field label="Description" className="md:col-span-2"><Textarea {...k("description")} /></Field>
      <Field label="Tone of voice"><Input {...k("tone")} placeholder="confident, warm, premium" /></Field>
      <Field label="Styling rules"><Input {...k("styling")} placeholder="clean tailoring, natural makeup" /></Field>
      <Field label="Do (one per line)"><Textarea {...k("dos")} /></Field>
      <Field label="Don't (one per line)"><Textarea {...k("donts")} /></Field>
      <Field label="Required disclosure" className="md:col-span-2"><Input {...k("disclosure")} /></Field>
    </div>
  );
}

function BrandDetail({ id }: { id: string }) {
  const router = useRouter();
  const params = useSearchParams();
  const ambassador = params.get("ambassador");
  const { data: b, isLoading } = useApi<Brand>(`/brands/${id}`);
  const [f, setF] = useState<BrandForm | null>(null);
  const [newAmb, setNewAmb] = useState(false);
  const [pf, setPf] = useState(emptyPersona(id));
  useEffect(() => { if (b) setF(toForm(b)); }, [b]);
  const inv = ["/brands", "/influencers"];
  const save = useAction(() => api.patch(`/brands/${id}`, toBody(f!)), { invalidate: inv, success: "Brand guidelines saved" });
  const del = useAction(() => api.del(`/brands/${id}`), { invalidate: inv, success: "Brand deleted", onSuccess: () => router.replace("/brands") });
  const logo = useAction((file: File) => { const d = new FormData(); d.append("file", file); return api.upload(`/brands/${id}/logo`, d); }, { invalidate: inv, success: "Logo uploaded" });
  const createAmb = useAction(() => api.post<Influencer>("/influencers", formToPayload({ ...pf, brand_id: id }, "ambassador")), {
    invalidate: inv, success: "Ambassador created", onSuccess: (i) => { setNewAmb(false); router.push(`/brands?id=${id}&ambassador=${i.id}`); },
  });
  if (isLoading || !b || !f) return <Spinner />;
  if (ambassador) return (
    <div className="space-y-3">
      <Button size="sm" variant="ghost" onClick={() => router.push(`/brands?id=${id}`)}>← Back to {b.name}</Button>
      <PersonaWorkspace key={ambassador} id={ambassador} kind="ambassador" onDeleted={() => router.replace(`/brands?id=${id}`)} />
    </div>
  );
  return (
    <div className="space-y-6">
      <Card>
        <CardHeader title={<span className="flex items-center gap-3">{b.logo_url && <img src={fileUrl(b.logo_url)} alt="" className="size-8 rounded object-contain" />}{b.name}</span>}
          actions={<>
            <label className="inline-flex cursor-pointer items-center gap-1 rounded-lg border border-border px-3 py-1.5 text-xs hover:bg-muted"><ImageUp className="size-4" /> Logo
              <input type="file" accept="image/png,image/jpeg,image/webp" className="hidden" onChange={(e) => e.target.files?.[0] && logo.mutate(e.target.files[0])} /></label>
            <Button size="sm" variant="ghost" onClick={() => confirm("Delete brand? Ambassadors and campaigns are unlinked.") && del.mutate(undefined)}><Trash2 /></Button>
            <Button size="sm" loading={save.isPending} onClick={() => save.mutate(undefined)}><Save /> Save guidelines</Button>
          </>} />
        <CardBody className="space-y-4">
          <div className="flex gap-2">{(b.guidelines.palette ?? []).map((c) => <span key={c} title={c} className="size-8 rounded-full border" style={{ background: c }} />)}</div>
          <BrandFields f={f} setF={setF} />
        </CardBody>
      </Card>
      <Card>
        <CardHeader title="Brand ambassadors" description="Permanent virtual identities for this brand." actions={<Button size="sm" onClick={() => setNewAmb(true)}><UserPlus /> New ambassador</Button>} />
        <CardBody className="grid gap-3 md:grid-cols-2 xl:grid-cols-3">
          {!b.ambassadors?.length && <p className="text-sm text-muted-foreground">No ambassadors yet.</p>}
          {b.ambassadors?.map((a) => (
            <button key={a.id} onClick={() => router.push(`/brands?id=${id}&ambassador=${a.id}`)} className="rounded-xl border border-border p-3 text-left hover:bg-muted">
              <p className="font-medium">{a.name}</p><p className="line-clamp-2 text-xs text-muted-foreground">{a.brand_positioning || a.bio}</p>
            </button>
          ))}
        </CardBody>
      </Card>
      <div className="grid gap-6 lg:grid-cols-2">
        <Card>
          <CardHeader title="Campaigns" actions={<Button size="sm" variant="outline" asChild><Link href={`/campaigns?new=1&brand=${id}`}>New campaign</Link></Button>} />
          <CardBody className="space-y-1">
            {!b.campaigns?.length && <p className="text-sm text-muted-foreground">No campaigns.</p>}
            {b.campaigns?.map((c) => <Link key={c.id} href={`/campaigns?id=${c.id}`} className="flex justify-between rounded-lg p-2 text-sm hover:bg-muted"><span>{c.name}</span><StatusBadge status={c.status} /></Link>)}
          </CardBody>
        </Card>
        <Card>
          <CardHeader title="Brand models" />
          <CardBody className="space-y-1">
            {!b.models?.length && <p className="text-sm text-muted-foreground">Models attached to ambassadors appear here.</p>}
            {b.models?.map((m) => <Link key={m.id} href={`/identity?model=${m.id}`} className="block rounded-lg p-1 hover:bg-muted"><ModelChip model={m} /></Link>)}
          </CardBody>
        </Card>
      </div>
      <Dialog open={newAmb} onOpenChange={setNewAmb} title={`New ambassador for ${b.name}`} wide footer={<Button disabled={!pf.name} loading={createAmb.isPending} onClick={() => createAmb.mutate(undefined)}>Create</Button>}>
        <PersonaFields f={{ ...pf, brand_id: id }} setF={setPf} kind="ambassador" />
      </Dialog>
    </div>
  );
}

export default function BrandsPage() {
  const router = useRouter();
  const selected = useSearchParams().get("id");
  const { data, isLoading } = useApi<Brand[]>("/brands");
  const [open, setOpen] = useState(false);
  const [f, setF] = useState(toForm());
  const create = useAction(() => api.post<Brand>("/brands", toBody(f)), { invalidate: ["/brands"], success: "Brand created", onSuccess: (b) => { setOpen(false); setF(toForm()); router.push(`/brands?id=${b.id}`); } });
  return (
    <div className="space-y-6">
      <PageHeader title="Brand Ambassador Studio" description="Organise brands, their guidelines and dedicated AI ambassadors. One organisation can manage many brands."
        actions={<Button variant="gradient" onClick={() => setOpen(true)}><Plus /> New brand</Button>} />
      <div className="grid gap-6 lg:grid-cols-[280px_1fr]">
        <Card className="h-fit p-2">
          {isLoading && <Spinner />}
          {!isLoading && !data?.length && <p className="p-3 text-sm text-muted-foreground">No brands yet.</p>}
          {data?.map((b) => (
            <button key={b.id} onClick={() => router.push(`/brands?id=${b.id}`)} className={cn("flex w-full items-center justify-between rounded-lg p-2 text-left text-sm hover:bg-muted", selected === b.id && "bg-primary/10")}>
              <span className="truncate font-medium">{b.name}</span>
              <span className="flex gap-1"><Badge>{b.ambassador_count ?? 0} amb.</Badge><Badge tone="info">{b.campaign_count ?? 0} camp.</Badge></span>
            </button>
          ))}
        </Card>
        <div>{selected ? <BrandDetail key={selected} id={selected} /> : <EmptyState icon={<Palette />} title="Select or create a brand" />}</div>
      </div>
      <Dialog open={open} onOpenChange={setOpen} title="New brand" wide footer={<Button disabled={!f.name} loading={create.isPending} onClick={() => create.mutate(undefined)}>Create</Button>}>
        <BrandFields f={f} setF={setF} />
      </Dialog>
    </div>
  );
}
