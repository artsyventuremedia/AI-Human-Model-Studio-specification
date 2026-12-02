"use client";

import { Copy, Lightbulb, MessageSquareText, Save, Sparkles, Trash2 } from "lucide-react";
import Link from "next/link";
import { useEffect, useState } from "react";
import { ContentCalendar } from "@/components/calendar";
import { ImageGrid, JobResults, ModelSelect, StatusBadge } from "@/components/studio";
import { TabPanel, Tabs } from "@/components/ui/overlays";
import { Badge, Button, Card, CardBody, CardHeader, Field, Input, Select, Spinner, Textarea } from "@/components/ui/primitives";
import { api } from "@/lib/api";
import { toast, useAction, useApi } from "@/lib/hooks";
import type { Brand, Influencer, Job, Presets } from "@/lib/types";
import { splitList, titleCase } from "@/lib/utils";

export const TONES = ["warm", "bold", "professional", "playful", "elegant"];
export const EMOJI = ["none", "low", "medium", "high"];

export interface PersonaForm {
  name: string; handle: string; bio: string; model_id: string; brand_id: string; tone: string; emoji_level: string; traits: string;
  brand_positioning: string; scene: string; lighting: string; photography_style: string; clothing: string; makeup: string;
  content_themes: string; hashtags: string; disclosure_text: string;
}

export function emptyPersona(brandId = ""): PersonaForm {
  return { name: "", handle: "", bio: "", model_id: "", brand_id: brandId, tone: "warm", emoji_level: "low", traits: "", brand_positioning: "", scene: "", lighting: "", photography_style: "", clothing: "", makeup: "", content_themes: "", hashtags: "", disclosure_text: "AI-generated virtual persona" };
}

export function personaToForm(i: Influencer): PersonaForm {
  return {
    name: i.name, handle: i.handle ?? "", bio: i.bio, model_id: i.model_id ?? "", brand_id: i.brand_id ?? "", tone: i.personality.tone ?? "warm",
    emoji_level: i.personality.emoji_level ?? "low", traits: i.personality.traits ?? "", brand_positioning: i.brand_positioning,
    scene: i.visual_style.scene ?? "", lighting: i.visual_style.lighting ?? "", photography_style: i.visual_style.photography_style ?? "",
    clothing: i.visual_style.clothing ?? "", makeup: i.visual_style.makeup ?? "", content_themes: i.content_themes.join(", "), hashtags: i.hashtags.join(", "),
    disclosure_text: i.disclosure_text,
  };
}

export function formToPayload(f: PersonaForm, kind: "influencer" | "ambassador") {
  const style = Object.fromEntries(Object.entries({ scene: f.scene, lighting: f.lighting, photography_style: f.photography_style, clothing: f.clothing, makeup: f.makeup }).filter(([, v]) => v));
  return {
    name: f.name, handle: f.handle || null, bio: f.bio, model_id: f.model_id || null, kind, brand_id: f.brand_id || null,
    personality: { tone: f.tone, emoji_level: f.emoji_level, traits: f.traits }, brand_positioning: f.brand_positioning, visual_style: style,
    content_themes: splitList(f.content_themes), hashtags: splitList(f.hashtags).map((h) => h.replace(/^#/, "")),
  };
}

export function PersonaFields({ f, setF, kind }: { f: PersonaForm; setF: (f: PersonaForm) => void; kind: "influencer" | "ambassador" }) {
  const { data: presets } = useApi<Presets>("/presets");
  const { data: brands } = useApi<Brand[]>(kind === "ambassador" ? "/brands" : null);
  const k = (key: keyof PersonaForm) => ({ value: f[key], onChange: (e: React.ChangeEvent<HTMLInputElement | HTMLTextAreaElement | HTMLSelectElement>) => setF({ ...f, [key]: e.target.value }) });
  const o = (t?: Record<string, string>) => Object.keys(t ?? {}).map((x) => ({ value: x, label: titleCase(x) }));
  return (
    <div className="grid gap-3 md:grid-cols-2">
      <Field label="Name"><Input {...k("name")} /></Field>
      <Field label="Handle"><Input {...k("handle")} placeholder="@aria.creates" /></Field>
      <Field label="Model identity" className="md:col-span-2"><ModelSelect value={f.model_id} onChange={(id) => setF({ ...f, model_id: id })} /></Field>
      {kind === "ambassador" && <Field label="Brand" className="md:col-span-2"><Select {...k("brand_id")} placeholder="Select brand" options={(brands ?? []).map((b) => ({ value: b.id, label: b.name }))} /></Field>}
      <Field label="Bio / profile" className="md:col-span-2"><Textarea {...k("bio")} /></Field>
      <Field label="Tone"><Select {...k("tone")} options={TONES.map((t) => ({ value: t, label: titleCase(t) }))} /></Field>
      <Field label="Emoji level"><Select {...k("emoji_level")} options={EMOJI} /></Field>
      <Field label="Personality traits" className="md:col-span-2"><Input {...k("traits")} placeholder="curious, upbeat, sustainability-minded" /></Field>
      <Field label="Brand positioning" className="md:col-span-2"><Textarea {...k("brand_positioning")} /></Field>
      <Field label="Signature scene"><Select {...k("scene")} placeholder="None" options={o(presets?.scenes)} /></Field>
      <Field label="Signature lighting"><Select {...k("lighting")} placeholder="None" options={o(presets?.lighting)} /></Field>
      <Field label="Photography style"><Select {...k("photography_style")} placeholder="None" options={o(presets?.photography_styles)} /></Field>
      <Field label="Signature styling"><Input {...k("clothing")} placeholder="minimal neutrals, gold accents" /></Field>
      <Field label="Makeup"><Input {...k("makeup")} /></Field>
      <Field label="Content themes"><Input {...k("content_themes")} placeholder="fashion, travel, wellness" /></Field>
      <Field label="Hashtags" className="md:col-span-2"><Input {...k("hashtags")} placeholder="#ootd, #slowfashion" /></Field>
    </div>
  );
}

function ContentTab({ persona }: { persona: Influencer }) {
  const { data: presets } = useApi<Presets>("/presets");
  const [g, setG] = useState({ prompt: "", scene: "", num_images: 4, format: "portrait" });
  const [jobIds, setJobIds] = useState<string[]>([]);
  const [cap, setCap] = useState({ topic: "", platform: "instagram", count: 3, call_to_action: "" });
  const [captions, setCaptions] = useState<{ caption: string; hashtags: string[]; engine: string }[]>([]);
  const ideas = useApi<{ title: string; format: string; theme: string; suggested_scene: string }[]>(`/influencers/${persona.id}/ideas`, { n: 8 });
  const gen = useAction(() => api.post<Job>(`/influencers/${persona.id}/content`, { ...g, scene: g.scene || undefined }), { onSuccess: (j) => setJobIds((x) => [j.id, ...x]) });
  const mkCaptions = useAction(() => api.post<{ caption: string; hashtags: string[]; engine: string }[]>(`/influencers/${persona.id}/captions`, { ...cap, call_to_action: cap.call_to_action || null }), { onSuccess: setCaptions });
  return (
    <div className="grid gap-6 xl:grid-cols-2">
      <div className="space-y-4">
        <Card>
          <CardHeader title={<span className="flex items-center gap-2"><Sparkles className="size-4" /> Generate on-brand content</span>} description={persona.model_id ? "Uses the persona's saved identity and visual style." : "Attach a model identity in the profile first."} />
          <CardBody className="space-y-3">
            <Field label="Post concept"><Textarea value={g.prompt} onChange={(e) => setG({ ...g, prompt: e.target.value })} placeholder="weekend farmers' market, holding a linen tote" /></Field>
            <div className="grid grid-cols-3 gap-2">
              <Field label="Scene"><Select value={g.scene} onChange={(e) => setG({ ...g, scene: e.target.value })} placeholder="Signature" options={Object.keys(presets?.scenes ?? {}).map((s) => ({ value: s, label: titleCase(s) }))} /></Field>
              <Field label="Format"><Select value={g.format} onChange={(e) => setG({ ...g, format: e.target.value })} options={[{ value: "portrait", label: "Portrait 4:5" }, { value: "landscape", label: "Landscape" }]} /></Field>
              <Field label="Images"><Select value={String(g.num_images)} onChange={(e) => setG({ ...g, num_images: Number(e.target.value) })} options={["1", "2", "4", "6", "8"]} /></Field>
            </div>
            <Button variant="gradient" disabled={!persona.model_id} loading={gen.isPending} onClick={() => gen.mutate(undefined)}>Generate</Button>
          </CardBody>
        </Card>
        {jobIds.map((id) => <Card key={id}><CardBody><JobResults jobId={id} columns={3} /></CardBody></Card>)}
      </div>
      <div className="space-y-4">
        <Card>
          <CardHeader title={<span className="flex items-center gap-2"><MessageSquareText className="size-4" /> Caption generator</span>} description="Runs in-house; disclosure is appended automatically." />
          <CardBody className="space-y-3">
            <Field label="Topic"><Input value={cap.topic} onChange={(e) => setCap({ ...cap, topic: e.target.value })} placeholder="new autumn capsule wardrobe" /></Field>
            <div className="grid grid-cols-3 gap-2">
              <Field label="Platform"><Select value={cap.platform} onChange={(e) => setCap({ ...cap, platform: e.target.value })} options={["instagram", "tiktok", "linkedin", "x", "facebook", "pinterest"]} /></Field>
              <Field label="Count"><Select value={String(cap.count)} onChange={(e) => setCap({ ...cap, count: Number(e.target.value) })} options={["1", "2", "3", "4", "5", "6"]} /></Field>
              <Field label="Call to action"><Input value={cap.call_to_action} onChange={(e) => setCap({ ...cap, call_to_action: e.target.value })} /></Field>
            </div>
            <Button disabled={!cap.topic} loading={mkCaptions.isPending} onClick={() => mkCaptions.mutate(undefined)}>Write captions</Button>
            {captions.map((c, i) => (
              <div key={i} className="rounded-lg border border-border p-3">
                <pre className="whitespace-pre-wrap font-sans text-sm">{c.caption}</pre>
                <div className="mt-2 flex items-center gap-2"><Badge>{c.engine}</Badge>
                  <Button size="sm" variant="ghost" onClick={() => { navigator.clipboard.writeText(c.caption); toast.success("Copied"); }}><Copy /> Copy</Button></div>
              </div>
            ))}
          </CardBody>
        </Card>
        <Card>
          <CardHeader title={<span className="flex items-center gap-2"><Lightbulb className="size-4" /> Content ideas</span>} actions={<Button size="sm" variant="ghost" onClick={() => ideas.refetch()}>Refresh</Button>} />
          <CardBody className="space-y-1">
            {ideas.data?.map((i, n) => (
              <button key={n} onClick={() => setG({ ...g, prompt: i.title, scene: i.suggested_scene })} className="flex w-full items-center justify-between rounded-lg p-2 text-left text-sm hover:bg-muted">
                <span>{i.title}</span><span className="flex gap-1"><Badge>{i.format}</Badge><Badge tone="info">{titleCase(i.suggested_scene)}</Badge></span>
              </button>
            ))}
          </CardBody>
        </Card>
      </div>
    </div>
  );
}

export function PersonaWorkspace({ id, kind, onDeleted }: { id: string; kind: "influencer" | "ambassador"; onDeleted: () => void }) {
  const { data: p, isLoading } = useApi<Influencer>(`/influencers/${id}`);
  const [tab, setTab] = useState("profile");
  const [f, setF] = useState<PersonaForm | null>(null);
  useEffect(() => { if (p) setF(personaToForm(p)); }, [p]);
  const save = useAction(() => api.patch(`/influencers/${id}`, formToPayload(f!, kind)), { invalidate: ["/influencers", "/brands"], success: "Profile saved" });
  const del = useAction(() => api.del(`/influencers/${id}`), { invalidate: ["/influencers", "/brands"], success: "Deleted", onSuccess: onDeleted });
  if (isLoading || !p || !f) return <Spinner />;
  return (
    <Tabs value={tab} onValueChange={setTab} tabs={[{ value: "profile", label: "Profile" }, { value: "content", label: "Content & captions" }, { value: "calendar", label: "Calendar & drafts" }, { value: "campaigns", label: `Campaigns (${p.campaigns?.length ?? 0})` }, { value: "library", label: `Library (${p.images?.length ?? 0})` }]}>
      <TabPanel value="profile">
        <Card>
          <CardHeader title={p.name} description={p.disclosure_text} actions={<>
            <Button variant="ghost" size="sm" onClick={() => confirm(`Delete ${p.name}?`) && del.mutate(undefined)}><Trash2 /></Button>
            <Button size="sm" loading={save.isPending} onClick={() => save.mutate(undefined)}><Save /> Save</Button></>} />
          <CardBody><PersonaFields f={f} setF={setF} kind={kind} /></CardBody>
        </Card>
      </TabPanel>
      <TabPanel value="content"><ContentTab persona={p} /></TabPanel>
      <TabPanel value="calendar"><ContentCalendar influencerId={p.id} /></TabPanel>
      <TabPanel value="campaigns">
        <Card><CardBody className="space-y-2">
          {!p.campaigns?.length && <p className="text-sm text-muted-foreground">No campaigns linked. Create one in Campaigns and assign this persona.</p>}
          {p.campaigns?.map((c) => (
            <Link key={c.id} href={`/campaigns?id=${c.id}`} className="flex items-center justify-between rounded-lg border border-border p-3 text-sm hover:bg-muted">
              <span>{c.name} <span className="text-muted-foreground">· {c.brand}</span></span><StatusBadge status={c.status} />
            </Link>
          ))}
          <Button size="sm" variant="outline" asChild><Link href={`/campaigns?new=1&influencer=${p.id}`}>New campaign</Link></Button>
        </CardBody></Card>
      </TabPanel>
      <TabPanel value="library"><Card><CardBody>{p.images?.length ? <ImageGrid images={p.images} columns={5} /> : <p className="text-sm text-muted-foreground">No images for this identity yet.</p>}</CardBody></Card></TabPanel>
    </Tabs>
  );
}
