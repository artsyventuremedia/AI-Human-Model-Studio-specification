"use client";

import { Columns2, Plus, RefreshCw, Save, Sparkles, Wand2 } from "lucide-react";
import { useRouter, useSearchParams } from "next/navigation";
import { useEffect, useMemo, useState } from "react";
import { JobResults, PolicyNotice } from "@/components/studio";
import { Dialog } from "@/components/ui/overlays";
import { Badge, Button, Card, CardBody, CardHeader, Checkbox, EmptyState, Field, Input, PageHeader, Range, Select, Switch, Textarea } from "@/components/ui/primitives";
import { api, fileUrl } from "@/lib/api";
import { toast, useAction, useApi } from "@/lib/hooks";
import { ASPECT_PRESETS, generationSize } from "@/lib/image-tools";
import { useApp } from "@/lib/store";
import type { Category, ImageAsset, Job, ModelProfile, Presets, Project } from "@/lib/types";
import { cn, splitList, titleCase } from "@/lib/utils";

const opts = (xs: string[]) => xs.map((x) => ({ value: x, label: titleCase(x) }));
const REGIONAL = ["South Asian", "East Asian", "Southeast Asian", "Middle Eastern", "West African", "East African", "Northern European", "Southern European", "Eastern European", "Latin American", "Mixed heritage", "Pacific Islander", "Indigenous American"];
const SKIN = ["fair", "light", "light-medium", "medium", "olive", "tan", "deep tan", "brown", "deep brown", "dark"];
const HAIR_COLOR = ["black", "dark brown", "chestnut", "auburn", "blonde", "platinum", "red", "grey", "silver", "pastel pink"];
const HAIR_LEN = ["buzz cut", "short", "chin", "shoulder", "long", "very long"];
const HAIRSTYLE = ["straight", "wavy", "curly", "coily", "braided", "bun", "ponytail", "slicked back", "undercut", "bob", "afro", "pixie"];
const EYES = ["brown", "dark brown", "hazel", "green", "blue", "grey", "amber"];
const EXPRESSIONS = ["neutral", "warm smile", "confident", "serious", "joyful laugh", "soft smile", "pensive", "playful"];
const FACE_SHAPES = ["oval", "round", "square", "heart", "diamond", "oblong"];
const BUILDS = ["slim", "athletic", "average", "muscular", "curvy", "plus-size", "petite frame (adult)", "tall and lean"];
const HEIGHTS = ["petite", "average height", "tall", "very tall"];

type Attrs = Record<string, string | number | undefined>;

interface FaceDetail {
  jawline: string; eyebrows: string; eyes: string; nose: string; lips: string; cheeks: string; forehead: string; symmetry: string; smile: string; intensity: number;
}
interface BodyDetail { proportions: string; posture: string; shoulders: string }

function composeFace(f: FaceDetail): string {
  return [
    f.jawline && `${f.jawline} jawline`, f.eyebrows && `${f.eyebrows} eyebrows`, f.eyes && `${f.eyes} eyes shape`, f.nose && `${f.nose} nose`,
    f.lips && `${f.lips} lips`, f.cheeks && `${f.cheeks} cheekbones`, f.forehead && `${f.forehead} forehead`, f.symmetry && `${f.symmetry} facial symmetry`,
    f.smile && `${f.smile} smile`, f.intensity !== 50 && `expression intensity ${f.intensity < 50 ? "subtle" : "pronounced"}`,
  ].filter(Boolean).join(", ");
}

function SaveModelDialog({ open, onOpenChange, imageIds }: { open: boolean; onOpenChange: (o: boolean) => void; imageIds: string[] }) {
  const router = useRouter();
  const [name, setName] = useState("");
  const [primary, setPrimary] = useState("");
  const [tags, setTags] = useState("");
  const [project, setProject] = useState("");
  const { data: projects } = useApi<Project[]>(open ? "/projects" : null);
  const save = useAction(
    () => api.post<ModelProfile>("/models", { name, image_ids: imageIds, primary_image_id: primary || imageIds[0], tags: splitList(tags), project_id: project || null }),
    { invalidate: ["/models", "/dashboard"], success: (m) => `Saved ${m.name} (${m.model_code})`, onSuccess: (m) => router.push(`/identity?model=${m.id}`) },
  );
  return (
    <Dialog open={open} onOpenChange={onOpenChange} title="Save as a persistent model identity" description="Selected candidates become the approved reference images for identity consistency."
      footer={<Button variant="gradient" disabled={!name} loading={save.isPending} onClick={() => save.mutate(undefined)}><Save /> Save model</Button>}>
      <div className="space-y-4">
        <Field label="Model name"><Input value={name} onChange={(e) => setName(e.target.value)} placeholder="e.g. Aria Sen" /></Field>
        <Field label="Primary reference"><Select value={primary} onChange={(e) => setPrimary(e.target.value)} options={imageIds.map((id, i) => ({ value: id, label: `Candidate ${i + 1}` }))} /></Field>
        <Field label="Tags" hint="Comma separated"><Input value={tags} onChange={(e) => setTags(e.target.value)} /></Field>
        <Field label="Project (optional)"><Select value={project} onChange={(e) => setProject(e.target.value)} placeholder="No project" options={(projects ?? []).map((p) => ({ value: p.id, label: p.name }))} /></Field>
      </div>
    </Dialog>
  );
}

function CategoryDialog({ open, onOpenChange, onCreated }: { open: boolean; onOpenChange: (o: boolean) => void; onCreated: (c: Category) => void }) {
  const [form, setForm] = useState({ name: "", description: "", prompt_template: "", negative_prompt: "" });
  const create = useAction(() => api.post<Category>("/categories", { ...form, default_attributes: {} }), { invalidate: ["/categories"], success: "Category created", onSuccess: (c) => { onCreated(c); onOpenChange(false); } });
  return (
    <Dialog open={open} onOpenChange={onOpenChange} title="Custom model category" footer={<Button loading={create.isPending} disabled={!form.name} onClick={() => create.mutate(undefined)}>Create</Button>}>
      <div className="space-y-3">
        <Field label="Name"><Input value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} /></Field>
        <Field label="Description"><Input value={form.description} onChange={(e) => setForm({ ...form, description: e.target.value })} /></Field>
        <Field label="Prompt template" hint="Style phrases added to every generation in this category"><Textarea value={form.prompt_template} onChange={(e) => setForm({ ...form, prompt_template: e.target.value })} /></Field>
        <Field label="Negative prompt"><Input value={form.negative_prompt} onChange={(e) => setForm({ ...form, negative_prompt: e.target.value })} /></Field>
      </div>
    </Dialog>
  );
}

export default function CreatePage() {
  const params = useSearchParams();
  const { advancedMode, setAdvancedMode } = useApp();
  const { data: categories } = useApi<Category[]>("/categories");
  const { data: presets } = useApi<Presets>("/presets");
  const [categoryId, setCategoryId] = useState<string>(params.get("category") ?? "");
  const [gender, setGender] = useState<"female" | "male">("female");
  const [attrs, setAttrs] = useState<Attrs>({ age: 26 });
  const [face, setFace] = useState<FaceDetail>({ jawline: "", eyebrows: "", eyes: "", nose: "", lips: "", cheeks: "", forehead: "", symmetry: "", smile: "", intensity: 50 });
  const [body, setBody] = useState<BodyDetail>({ proportions: "", posture: "", shoulders: "" });
  const [jewellery, setJewellery] = useState("");
  const [footwear, setFootwear] = useState("");
  const [prompt, setPrompt] = useState("");
  const [negative, setNegative] = useState("");
  const [aspect, setAspect] = useState("3:4");
  const [settings, setSettings] = useState({ num_images: 4, steps: 30, guidance_scale: 6, seed: "" });
  const [jobIds, setJobIds] = useState<string[]>([]);
  const [selected, setSelected] = useState<ImageAsset[]>([]);
  const [compareOpen, setCompareOpen] = useState(false);
  const [saveOpen, setSaveOpen] = useState(false);
  const [catOpen, setCatOpen] = useState(false);
  const [refine, setRefine] = useState({ prompt: "", strength: 0.45 });

  const category = useMemo(() => categories?.find((c) => c.id === categoryId), [categories, categoryId]);
  useEffect(() => {
    if (category) setAttrs((a) => ({ ...category.default_attributes, age: a.age }));
  }, [category]);
  const set = (k: string, v: string | number) => setAttrs((a) => ({ ...a, [k]: v === "" ? undefined : v }));

  const payload = () => {
    const size = generationSize(ASPECT_PRESETS.find((p) => p.id === aspect)?.aspect ?? 0.75);
    const faceText = composeFace(face);
    const bodyText = [attrs.body_build, body.proportions && `${body.proportions} proportions`, body.posture && `${body.posture} posture`, body.shoulders && `${body.shoulders} shoulders`].filter(Boolean).join(", ");
    const accessories = [attrs.accessories, jewellery && `${jewellery} jewellery`, footwear && `${footwear} footwear`].filter(Boolean).join(", ");
    const appearance = Object.fromEntries(
      Object.entries({ ...attrs, facial_features: [attrs.facial_features, faceText].filter(Boolean).join(", ") || undefined, body_build: bodyText || undefined, accessories: accessories || undefined })
        .filter(([, v]) => v !== undefined && v !== ""),
    );
    return {
      gender,
      category_id: categoryId || null,
      appearance,
      prompt,
      negative_prompt: negative,
      settings: { ...size, num_images: settings.num_images, steps: settings.steps, guidance_scale: settings.guidance_scale, seed: settings.seed ? Number(settings.seed) : null },
    };
  };

  const generate = useAction(() => api.post<Job>("/generation/generate", payload()), {
    onSuccess: (j) => { setJobIds((ids) => [j.id, ...ids]); toast.info("Generation queued", j.message); },
  });
  const regenerate = useAction((id: string) => api.post<Job>(`/generation/regenerate/${id}`), { onSuccess: (j) => setJobIds((ids) => [j.id, ...ids]) });
  const refineAction = useAction(() => api.post<Job>("/generation/refine", { image_id: selected[0]?.id, prompt: refine.prompt, strength: refine.strength, num_images: settings.num_images }), {
    onSuccess: (j) => { setJobIds((ids) => [j.id, ...ids]); setSelected([]); },
  });
  const toggle = (img: ImageAsset) => setSelected((s) => (s.some((x) => x.id === img.id) ? s.filter((x) => x.id !== img.id) : [...s, img]));

  const P = presets;
  const builtin = (categories ?? []).filter((c) => c.is_builtin);
  const custom = (categories ?? []).filter((c) => !c.is_builtin);

  return (
    <div className="space-y-6">
      <PageHeader title="Model Creation" description="Design a fictional adult virtual model. Generate candidates, compare, refine and save the identity."
        actions={<label className="flex items-center gap-2 text-sm">Advanced controls <Switch checked={advancedMode} onCheckedChange={(v) => { setAdvancedMode(v); api.patch("/auth/me/settings", { advanced_mode: v }).catch(() => undefined); }} /></label>} />
      <div className="grid gap-6 xl:grid-cols-[420px_1fr]">
        <div className="space-y-4">
          <Card>
            <CardHeader title="Category" actions={<Button size="sm" variant="ghost" onClick={() => setCatOpen(true)}><Plus /> Custom</Button>} />
            <CardBody className="grid grid-cols-2 gap-2">
              {[...builtin, ...custom].map((c) => (
                <button key={c.id} onClick={() => setCategoryId(c.id === categoryId ? "" : c.id)} className={cn("rounded-xl border p-2.5 text-left text-xs", c.id === categoryId ? "border-primary bg-primary/10" : "border-border hover:bg-muted")}>
                  <p className="font-medium">{c.name}</p>
                  {!c.is_builtin && <Badge tone="info" className="mt-1">Custom</Badge>}
                </button>
              ))}
            </CardBody>
          </Card>
          <Card>
            <CardHeader title="Identity basics" />
            <CardBody className="space-y-4">
              <div className="grid grid-cols-2 gap-2">
                {(["female", "male"] as const).map((g) => (
                  <Button key={g} variant={gender === g ? "default" : "outline"} onClick={() => setGender(g)}>{titleCase(g)}</Button>
                ))}
              </div>
              <Range label="Age appearance (adults only)" min={21} max={80} value={Number(attrs.age ?? 26)} onChange={(v) => set("age", v)} />
              <div className="grid grid-cols-2 gap-3">
                <Field label="Regional styling"><Select value={String(attrs.regional_style ?? "")} onChange={(e) => set("regional_style", e.target.value)} placeholder="Any" options={REGIONAL} /></Field>
                <Field label="Skin tone"><Select value={String(attrs.skin_tone ?? "")} onChange={(e) => set("skin_tone", e.target.value)} placeholder="Any" options={SKIN} /></Field>
                <Field label="Hair colour"><Select value={String(attrs.hair_color ?? "")} onChange={(e) => set("hair_color", e.target.value)} placeholder="Any" options={HAIR_COLOR} /></Field>
                <Field label="Hair length"><Select value={String(attrs.hair_length ?? "")} onChange={(e) => set("hair_length", e.target.value)} placeholder="Any" options={HAIR_LEN} /></Field>
                <Field label="Eye colour"><Select value={String(attrs.eye_color ?? "")} onChange={(e) => set("eye_color", e.target.value)} placeholder="Any" options={EYES} /></Field>
                <Field label="Expression"><Select value={String(attrs.expression ?? "")} onChange={(e) => set("expression", e.target.value)} placeholder="Any" options={EXPRESSIONS} /></Field>
              </div>
              <Field label="Outfit"><Input value={String(attrs.clothing ?? "")} onChange={(e) => set("clothing", e.target.value)} placeholder="e.g. cream linen co-ord set" /></Field>
              <Field label="Background"><Input value={String(attrs.background ?? "")} onChange={(e) => set("background", e.target.value)} placeholder="e.g. seamless_studio" /></Field>
            </CardBody>
          </Card>
          {advancedMode && (
            <>
              <Card>
                <CardHeader title="Face" />
                <CardBody className="grid grid-cols-2 gap-3">
                  <Field label="Face shape"><Select value={String(attrs.face_shape ?? "")} onChange={(e) => set("face_shape", e.target.value)} placeholder="Any" options={FACE_SHAPES} /></Field>
                  <Field label="Complexion"><Input value={String(attrs.complexion ?? "")} onChange={(e) => set("complexion", e.target.value)} placeholder="e.g. dewy, freckled" /></Field>
                  {(["jawline", "eyebrows", "eyes", "nose", "lips", "cheeks", "forehead", "symmetry", "smile"] as const).map((k) => (
                    <Field key={k} label={titleCase(k)}><Input value={face[k]} onChange={(e) => setFace({ ...face, [k]: e.target.value })} placeholder={{ jawline: "defined", eyebrows: "thick arched", eyes: "almond", nose: "straight", lips: "full", cheeks: "high", forehead: "smooth", symmetry: "natural", smile: "dimpled" }[k]} /></Field>
                  ))}
                  <div className="col-span-2"><Range label="Expression intensity" min={0} max={100} value={face.intensity} onChange={(v) => setFace({ ...face, intensity: v })} /></div>
                  <Field label="Facial hair" className="col-span-2"><Input value={String(attrs.facial_hair ?? "")} onChange={(e) => set("facial_hair", e.target.value)} placeholder="e.g. light stubble, trimmed beard" /></Field>
                </CardBody>
              </Card>
              <Card>
                <CardHeader title="Body" />
                <CardBody className="grid grid-cols-2 gap-3">
                  <Field label="Build"><Select value={String(attrs.body_build ?? "")} onChange={(e) => set("body_build", e.target.value)} placeholder="Any" options={BUILDS} /></Field>
                  <Field label="Height appearance"><Select value={String(attrs.height ?? "")} onChange={(e) => set("height", e.target.value)} placeholder="Any" options={HEIGHTS} /></Field>
                  <Field label="Proportions"><Input value={body.proportions} onChange={(e) => setBody({ ...body, proportions: e.target.value })} placeholder="balanced" /></Field>
                  <Field label="Posture"><Input value={body.posture} onChange={(e) => setBody({ ...body, posture: e.target.value })} placeholder="upright, relaxed" /></Field>
                  <Field label="Shoulders" className="col-span-2"><Input value={body.shoulders} onChange={(e) => setBody({ ...body, shoulders: e.target.value })} placeholder="broad / narrow" /></Field>
                </CardBody>
              </Card>
              <Card>
                <CardHeader title="Styling" />
                <CardBody className="grid grid-cols-2 gap-3">
                  <Field label="Hairstyle"><Select value={String(attrs.hairstyle ?? "")} onChange={(e) => set("hairstyle", e.target.value)} placeholder="Any" options={HAIRSTYLE} /></Field>
                  <Field label="Makeup"><Input value={String(attrs.makeup ?? "")} onChange={(e) => set("makeup", e.target.value)} placeholder="soft glam" /></Field>
                  <Field label="Grooming"><Input value={String(attrs.grooming ?? "")} onChange={(e) => set("grooming", e.target.value)} placeholder="polished" /></Field>
                  <Field label="Accessories"><Input value={String(attrs.accessories ?? "")} onChange={(e) => set("accessories", e.target.value)} placeholder="leather watch" /></Field>
                  <Field label="Jewellery"><Input value={jewellery} onChange={(e) => setJewellery(e.target.value)} placeholder="gold hoops" /></Field>
                  <Field label="Footwear"><Input value={footwear} onChange={(e) => setFootwear(e.target.value)} placeholder="white sneakers" /></Field>
                </CardBody>
              </Card>
              <Card>
                <CardHeader title="Photography" />
                <CardBody className="grid grid-cols-2 gap-3">
                  {P && ([
                    ["photography_style", "Style", P.photography_styles], ["lighting", "Lighting", P.lighting], ["camera_angle", "Camera angle", P.camera_angles],
                    ["lens", "Lens", P.lenses], ["framing", "Framing", P.framings], ["depth_of_field", "Depth of field", P.depth_of_field],
                    ["composition", "Composition", P.compositions], ["pose", "Pose", P.poses],
                  ] as const).map(([k, label, table]) => (
                    <Field key={k} label={label}><Select value={String(attrs[k] ?? "")} onChange={(e) => set(k, e.target.value)} placeholder="Default" options={opts(Object.keys(table))} /></Field>
                  ))}
                </CardBody>
              </Card>
            </>
          )}
          <Card>
            <CardHeader title="Prompt & output" />
            <CardBody className="space-y-3">
              <Field label="Describe your model (natural language)"><Textarea value={prompt} onChange={(e) => setPrompt(e.target.value)} placeholder="A confident fashion influencer with a warm smile, editorial street-style vibe…" /></Field>
              {advancedMode && <Field label="Negative prompt"><Input value={negative} onChange={(e) => setNegative(e.target.value)} /></Field>}
              <div className="grid grid-cols-2 gap-3">
                <Field label="Aspect ratio"><Select value={aspect} onChange={(e) => setAspect(e.target.value)} options={ASPECT_PRESETS.map((a) => ({ value: a.id, label: a.label }))} /></Field>
                <Field label="Candidates"><Select value={String(settings.num_images)} onChange={(e) => setSettings({ ...settings, num_images: Number(e.target.value) })} options={["1", "2", "4", "6", "8"]} /></Field>
              </div>
              {advancedMode && (
                <div className="grid grid-cols-2 gap-3">
                  <Range label="Steps" min={10} max={80} value={settings.steps} onChange={(v) => setSettings({ ...settings, steps: v })} />
                  <Range label="Guidance" min={1} max={15} step={0.5} value={settings.guidance_scale} onChange={(v) => setSettings({ ...settings, guidance_scale: v })} />
                  <Field label="Seed" className="col-span-2"><Input value={settings.seed} inputMode="numeric" onChange={(e) => setSettings({ ...settings, seed: e.target.value.replace(/\D/g, "") })} placeholder="random" /></Field>
                </div>
              )}
              <PolicyNotice />
              <Button variant="gradient" size="lg" className="w-full" loading={generate.isPending} onClick={() => generate.mutate(undefined)}><Sparkles /> Generate candidates</Button>
            </CardBody>
          </Card>
        </div>
        <div className="space-y-4">
          <Card className="sticky top-16 z-10">
            <CardBody className="flex flex-wrap items-center gap-2 py-3">
              <span className="text-sm text-muted-foreground">{selected.length} selected</span>
              <Button size="sm" variant="outline" disabled={selected.length < 2 || selected.length > 4} onClick={() => setCompareOpen(true)}><Columns2 /> Compare</Button>
              <Button size="sm" variant="outline" disabled={selected.length !== 1} onClick={() => refineAction.mutate(undefined)} loading={refineAction.isPending}><Wand2 /> Refine</Button>
              <Input className="h-8 w-56" placeholder="Refinement prompt" value={refine.prompt} onChange={(e) => setRefine({ ...refine, prompt: e.target.value })} />
              <label className="flex items-center gap-1 text-xs text-muted-foreground">strength
                <input type="range" min={0.1} max={0.9} step={0.05} value={refine.strength} onChange={(e) => setRefine({ ...refine, strength: Number(e.target.value) })} className="accent-[var(--primary)]" />
                {refine.strength.toFixed(2)}
              </label>
              <Button size="sm" variant="gradient" className="ml-auto" disabled={!selected.length} onClick={() => setSaveOpen(true)}><Save /> Save as model</Button>
            </CardBody>
          </Card>
          {!jobIds.length && <EmptyState icon={<Sparkles />} title="No candidates yet" description="Configure your model on the left and generate candidates. Select the best ones to compare, refine or save as a persistent identity." />}
          {jobIds.map((id) => (
            <Card key={id}>
              <CardHeader title="Candidates" actions={<Button size="sm" variant="ghost" onClick={() => regenerate.mutate(id)}><RefreshCw /> Regenerate</Button>} />
              <CardBody><JobResults jobId={id} selectable selected={selected.map((s) => s.id)} onToggle={toggle} /></CardBody>
            </Card>
          ))}
        </div>
      </div>
      <Dialog open={compareOpen} onOpenChange={setCompareOpen} title="Compare candidates" wide>
        <div className={cn("grid gap-3", selected.length > 2 ? "grid-cols-2 lg:grid-cols-4" : "grid-cols-2")}>
          {selected.map((img, i) => (
            <div key={img.id} className="space-y-1">
              <img src={fileUrl(img.url)} alt="" className="w-full rounded-lg" />
              <div className="flex items-center justify-between text-xs text-muted-foreground"><span>Candidate {i + 1} · seed {img.seed}</span>
                <Checkbox checked label="keep" onChange={() => toggle(img)} />
              </div>
            </div>
          ))}
        </div>
      </Dialog>
      <SaveModelDialog open={saveOpen} onOpenChange={setSaveOpen} imageIds={selected.map((s) => s.id)} />
      <CategoryDialog open={catOpen} onOpenChange={setCatOpen} onCreated={(c) => setCategoryId(c.id)} />
    </div>
  );
}
