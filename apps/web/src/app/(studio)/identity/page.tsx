"use client";

import { Check, FileCheck2, GraduationCap, ImagePlus, Layers, ShieldCheck, Sparkles, Star, Trash2, Upload, X } from "lucide-react";
import { useRouter, useSearchParams } from "next/navigation";
import { useMemo, useState } from "react";
import { Dropzone, ImagePicker, JobCard, JobResults, ModelSelect, PolicyNotice, StatusBadge } from "@/components/studio";
import { Dialog, TabPanel, Tabs } from "@/components/ui/overlays";
import { Badge, Button, Card, CardBody, CardHeader, Checkbox, EmptyState, Field, Input, PageHeader, Range, Select, Spinner, Stat, Switch, Textarea } from "@/components/ui/primitives";
import { api, fileUrl } from "@/lib/api";
import { toast, useAction, useApi, useJobs } from "@/lib/hooks";
import { ASPECT_PRESETS, generationSize } from "@/lib/image-tools";
import type { Consent, ImageAsset, Job, ModelProfile, Presets, Reference } from "@/lib/types";
import { cn, timeAgo, titleCase } from "@/lib/utils";

const VIEWS = ["front", "three_quarter", "profile", "full_body"];
const EXPRS = ["neutral", "smile", "serious", "laugh"];

function References({ model }: { model: ModelProfile }) {
  const inv = [`/models/${model.id}`];
  const patch = useAction((v: { ref: Reference; approved?: boolean; is_primary?: boolean }) =>
    api.request("PATCH", `/models/${model.id}/references/${v.ref.id}`, { query: { approved: v.approved, is_primary: v.is_primary } }), { invalidate: inv });
  const del = useAction((ref: Reference) => api.del(`/models/${model.id}/references/${ref.id}`), { invalidate: inv, success: "Reference removed" });
  const refs = model.references ?? [];
  const pending = refs.filter((r) => !r.approved);
  return (
    <div className="space-y-3">
      {!!pending.length && <p className="rounded-lg bg-amber-500/10 p-2 text-sm text-amber-500">{pending.length} generated reference(s) await your approval before they condition future generations.</p>}
      {!refs.length && <EmptyState title="No references" />}
      <div className="grid grid-cols-2 gap-3 md:grid-cols-4 xl:grid-cols-6">
        {refs.map((r) => (
          <div key={r.id} className={cn("overflow-hidden rounded-xl border", r.is_primary ? "border-primary ring-2 ring-primary" : r.approved ? "border-border" : "border-amber-500/60")}>
            <img src={fileUrl(r.url)} alt="" className="aspect-square w-full object-cover" />
            <div className="space-y-1.5 p-2">
              <div className="flex flex-wrap gap-1">
                <Badge>{titleCase(r.view)}</Badge>
                <Badge>{r.expression}</Badge>
                {r.is_primary && <Badge tone="primary">Primary</Badge>}
                {r.real_person && <Badge tone="warning">Real person · consent</Badge>}
                {!r.approved && <Badge tone="warning">Pending</Badge>}
              </div>
              <div className="flex gap-1">
                <Button size="icon" variant="ghost" title={r.approved ? "Unapprove" : "Approve"} onClick={() => patch.mutate({ ref: r, approved: !r.approved })}>{r.approved ? <X /> : <Check />}</Button>
                <Button size="icon" variant="ghost" title="Make primary" disabled={r.is_primary} onClick={() => patch.mutate({ ref: r, is_primary: true })}><Star /></Button>
                <Button size="icon" variant="ghost" title="Delete" onClick={() => del.mutate(r)}><Trash2 /></Button>
              </div>
            </div>
          </div>
        ))}
      </div>
    </div>
  );
}

function AddReferences({ model }: { model: ModelProfile }) {
  const inv = [`/models/${model.id}`];
  const { data: consents } = useApi<Consent[]>("/identity/consents");
  const [file, setFile] = useState<File | null>(null);
  const [meta, setMeta] = useState({ view: "front", expression: "neutral", real_person: false, consent_id: "", confirm_rights: false });
  const [picker, setPicker] = useState(false);
  const [setJobs, setSetJobs] = useState<string[]>([]);
  const [views, setViews] = useState<string[]>(["front", "three_quarter", "profile", "full_body"]);
  const [exprs, setExprs] = useState<string[]>(["neutral", "smile"]);
  const jobs = useJobs(setJobs);
  const upload = useAction(() => {
    const f = new FormData();
    f.append("file", file!);
    f.append("view", meta.view);
    f.append("expression", meta.expression);
    f.append("real_person", String(meta.real_person));
    if (meta.real_person && meta.consent_id) f.append("consent_id", meta.consent_id);
    f.append("confirm_rights", String(meta.confirm_rights));
    return api.upload(`/models/${model.id}/references/upload`, f);
  }, { invalidate: inv, success: "Reference uploaded", onSuccess: () => setFile(null) });
  const fromImage = useAction((img: ImageAsset) => api.post(`/models/${model.id}/references/from-image`, { image_id: img.id, view: meta.view, expression: meta.expression }), { invalidate: inv, success: "Reference added" });
  const genSet = useAction(() => api.post<Job[]>(`/models/${model.id}/references/generate-set`, { views, expressions: exprs }), {
    onSuccess: (js) => { setSetJobs(js.map((j) => j.id)); toast.info(`${js.length} reference jobs queued`, "Approve the results when they arrive."); },
  });
  const usable = (consents ?? []).filter((c) => c.verified && !c.revoked);
  return (
    <div className="grid gap-6 lg:grid-cols-2">
      <Card>
        <CardHeader title={<span className="flex items-center gap-2"><Layers className="size-4" /> Generate a reference set</span>} description="Angles × expressions conditioned on the current identity. Results arrive as pending references." />
        <CardBody className="space-y-3">
          <Field label="Views"><div className="flex flex-wrap gap-3">{VIEWS.map((v) => <Checkbox key={v} label={titleCase(v)} checked={views.includes(v)} onChange={(c) => setViews(c ? [...views, v] : views.filter((x) => x !== v))} />)}</div></Field>
          <Field label="Expressions"><div className="flex flex-wrap gap-3">{EXPRS.map((v) => <Checkbox key={v} label={titleCase(v)} checked={exprs.includes(v)} onChange={(c) => setExprs(c ? [...exprs, v] : exprs.filter((x) => x !== v))} />)}</div></Field>
          <Button variant="gradient" disabled={!views.length || !exprs.length} loading={genSet.isPending} onClick={() => genSet.mutate(undefined)}><Sparkles /> Generate {views.length * exprs.length} references</Button>
          <div className="space-y-2">{jobs.data?.map((j) => <JobCard key={j.id} job={j} compact />)}</div>
        </CardBody>
      </Card>
      <Card>
        <CardHeader title={<span className="flex items-center gap-2"><Upload className="size-4" /> Add a reference image</span>} />
        <CardBody className="space-y-3">
          <div className="grid grid-cols-2 gap-3">
            <Field label="View"><Select value={meta.view} onChange={(e) => setMeta({ ...meta, view: e.target.value })} options={VIEWS.map((v) => ({ value: v, label: titleCase(v) }))} /></Field>
            <Field label="Expression"><Select value={meta.expression} onChange={(e) => setMeta({ ...meta, expression: e.target.value })} options={EXPRS} /></Field>
          </div>
          <Button variant="outline" onClick={() => setPicker(true)}><ImagePlus /> Use a generated image</Button>
          <Dropzone compact onFiles={(f) => setFile(f[0])} label={file ? `Selected: ${file.name}` : "Upload a reference photo"} />
          <div className="flex items-center justify-between rounded-lg border border-border p-2 text-sm">
            <span>This depicts a real person</span>
            <Switch checked={meta.real_person} onCheckedChange={(v) => setMeta({ ...meta, real_person: v })} />
          </div>
          {meta.real_person && (
            <Field label="Verified consent record" hint={usable.length ? undefined : "No verified consent yet — create one in the Consent tab and wait for moderator verification."}>
              <Select value={meta.consent_id} onChange={(e) => setMeta({ ...meta, consent_id: e.target.value })} placeholder="Select consent" options={usable.map((c) => ({ value: c.id, label: c.subject_name }))} />
            </Field>
          )}
          <Checkbox checked={meta.confirm_rights} onChange={(v) => setMeta({ ...meta, confirm_rights: v })} label="I hold the rights to use this image as a reference" />
          <Button disabled={!file || !meta.confirm_rights || (meta.real_person && !meta.consent_id)} loading={upload.isPending} onClick={() => upload.mutate(undefined)}>Upload reference</Button>
        </CardBody>
      </Card>
      <ImagePicker open={picker} onOpenChange={setPicker} onPick={(img) => fromImage.mutate(img)} filter={{ model_id: model.id }} />
    </div>
  );
}

function GenerateWithIdentity({ model }: { model: ModelProfile }) {
  const { data: presets } = useApi<Presets>("/presets");
  const [form, setForm] = useState({ prompt: "", scene: "", pose: "", strength: model.identity_strength, use_lora: true, num_images: 4, aspect: "3:4", outfit: "" });
  const [jobIds, setJobIds] = useState<string[]>([]);
  const gen = useAction(() => api.post<Job>(`/models/${model.id}/generate`, {
    prompt: form.prompt, scene: form.scene || null, pose: form.pose || null, identity_strength: form.strength, use_lora: form.use_lora,
    appearance_overrides: form.outfit ? { clothing: form.outfit } : {},
    settings: { ...generationSize(ASPECT_PRESETS.find((a) => a.id === form.aspect)!.aspect), num_images: form.num_images },
  }), { onSuccess: (j) => setJobIds((x) => [j.id, ...x]) });
  return (
    <div className="grid gap-6 xl:grid-cols-[380px_1fr]">
      <Card>
        <CardBody className="space-y-3">
          <Field label="Direction"><Textarea value={form.prompt} onChange={(e) => setForm({ ...form, prompt: e.target.value })} placeholder="sipping coffee at a sunlit café" /></Field>
          <Field label="Outfit override"><Input value={form.outfit} onChange={(e) => setForm({ ...form, outfit: e.target.value })} placeholder="red silk saree" /></Field>
          <div className="grid grid-cols-2 gap-3">
            <Field label="Scene"><Select value={form.scene} onChange={(e) => setForm({ ...form, scene: e.target.value })} placeholder="None" options={Object.keys(presets?.scenes ?? {}).map((s) => ({ value: s, label: titleCase(s) }))} /></Field>
            <Field label="Pose"><Select value={form.pose} onChange={(e) => setForm({ ...form, pose: e.target.value })} placeholder="Default" options={Object.keys(presets?.poses ?? {}).map((s) => ({ value: s, label: titleCase(s) }))} /></Field>
            <Field label="Aspect"><Select value={form.aspect} onChange={(e) => setForm({ ...form, aspect: e.target.value })} options={ASPECT_PRESETS.map((a) => ({ value: a.id, label: a.id }))} /></Field>
            <Field label="Images"><Select value={String(form.num_images)} onChange={(e) => setForm({ ...form, num_images: Number(e.target.value) })} options={["1", "2", "4", "6", "8"]} /></Field>
          </div>
          <Range label="Identity strength" min={0} max={1} step={0.05} value={form.strength} onChange={(v) => setForm({ ...form, strength: v })} format={(v) => v.toFixed(2)} />
          <div className="flex items-center justify-between text-sm"><span>Use identity LoRA {model.has_lora ? "" : "(none trained)"}</span><Switch checked={form.use_lora} disabled={!model.has_lora} onCheckedChange={(v) => setForm({ ...form, use_lora: v })} /></div>
          <p className="text-xs text-muted-foreground">Identity preservation is reference-based and not guaranteed; each output gets a measured similarity score. Use quality mode “Max identity” in the top bar for best-of-N selection.</p>
          <Button variant="gradient" className="w-full" loading={gen.isPending} onClick={() => gen.mutate(undefined)}><Sparkles /> Generate</Button>
        </CardBody>
      </Card>
      <div className="space-y-4">
        {!jobIds.length && <EmptyState title="Generate this identity in new scenes, outfits and poses" />}
        {jobIds.map((id) => <Card key={id}><CardBody><JobResults jobId={id} /></CardBody></Card>)}
      </div>
    </div>
  );
}

function IdentityReport({ model }: { model: ModelProfile }) {
  const { data: images } = useApi<ImageAsset[]>(`/models/${model.id}/images`, { limit: 200 });
  const scores = useMemo(() => (images ?? []).map((i) => i.quality?.identity_similarity).filter((x): x is number => typeof x === "number"), [images]);
  // Server-side rolling report (all generations) takes precedence; image scores feed the distribution chart.
  const rep = model.identity_report as { count?: number; mean_similarity?: number; min_similarity?: number; below_threshold?: number } | undefined;
  const mean = rep?.count ? rep.mean_similarity ?? null : scores.length ? scores.reduce((a, b) => a + b, 0) / scores.length : null;
  const below = rep?.count ? rep.below_threshold ?? 0 : scores.filter((s) => s < 0.72).length;
  const drift = (images ?? []).filter((i) => typeof i.quality?.identity_similarity === "number" && i.quality.identity_similarity < 0.72);
  return (
    <div className="space-y-4">
      <div className="grid grid-cols-2 gap-3 md:grid-cols-4">
        <Stat label="Scored outputs" value={rep?.count ?? scores.length} />
        <Stat label="Mean similarity" value={mean === null ? "—" : `${(mean * 100).toFixed(1)}%`} />
        <Stat label="Lowest" value={rep?.count && rep.min_similarity !== undefined ? `${(rep.min_similarity * 100).toFixed(1)}%` : scores.length ? `${(Math.min(...scores) * 100).toFixed(1)}%` : "—"} />
        <Stat label="Below 72% threshold" value={below} />
      </div>
      <Card>
        <CardHeader title="Similarity distribution" description="Measured by the worker's identity evaluator against approved references." />
        <CardBody>
          {!scores.length ? <p className="text-sm text-muted-foreground">No scored generations yet.</p> : (
            <div className="flex h-32 items-end gap-1">
              {Array.from({ length: 10 }, (_, b) => scores.filter((s) => Math.min(9, Math.floor(s * 10)) === b).length).map((n, b) => (
                <div key={b} className="flex flex-1 flex-col items-center gap-1">
                  <div className={cn("w-full rounded-t", b >= 7 ? "bg-emerald-500/70" : "bg-amber-500/70")} style={{ height: `${(n / Math.max(1, scores.length)) * 100}%` }} title={`${n}`} />
                  <span className="text-[10px] text-muted-foreground">{b / 10}</span>
                </div>
              ))}
            </div>
          )}
        </CardBody>
      </Card>
      {!!drift.length && (
        <Card>
          <CardHeader title="Outputs flagged for identity drift" description="Review these and regenerate if needed." />
          <CardBody className="grid grid-cols-3 gap-2 md:grid-cols-6">
            {drift.slice(0, 12).map((i) => <img key={i.id} src={fileUrl(i.thumbnail_url)} alt="" className="rounded-lg" />)}
          </CardBody>
        </Card>
      )}
    </div>
  );
}

function Training({ model }: { model: ModelProfile }) {
  const [form, setForm] = useState({ steps: 1200, rank: 16, learning_rate: 0.0001, trigger_word: "" });
  const { data: history } = useApi<{ id: string; status: string; steps: number; rank: number; trigger_word: string; trigger?: string; reference_count?: number | null; generation_job_id: string | null; created_at: string; metrics: Record<string, unknown> }[]>(`/models/${model.id}/training`, undefined, { refetchInterval: 10_000 });
  const approved = (model.references ?? []).filter((r) => r.approved).length;
  const lastTrained = history?.find((t) => t.status === "succeeded")?.reference_count ?? null;
  const selfTrain = useAction((on: boolean) => api.patch(`/models/${model.id}`, { auto_train: on }), {
    invalidate: [`/models/${model.id}`, `/models/${model.id}/training`],
    success: "Self-training setting saved",
  });
  const selfStatus = !model.auto_train
    ? "Off - train manually below."
    : approved < 4
      ? `Waiting for references: ${approved}/4 approved. Approve candidates in the References tab.`
      : history?.some((t) => t.status === "queued" || t.status === "running")
        ? "Training queued/running (needs a GPU worker in the training pool)."
        : lastTrained !== null
          ? `Up to date: ${Math.max(0, approved - lastTrained)}/4 new approved references since the last training.`
          : "Will train automatically.";
  const train = useAction(() => api.post(`/models/${model.id}/train`, { ...form, trigger_word: form.trigger_word || null }), { invalidate: [`/models/${model.id}/training`], success: "LoRA training queued (training pool)" });
  return (
    <div className="grid gap-6 lg:grid-cols-2">
      <Card className="lg:col-span-2">
        <CardHeader title={<span className="flex items-center gap-2"><Sparkles className="size-4" /> Trains itself</span>}
          description="When the model has 4+ approved references it trains its own identity adapter automatically, and retrains after 4 more are approved. Strong new images are proposed as reference candidates for your approval - nothing is used for training without your approval."
          actions={<Switch checked={!!model.auto_train} disabled={selfTrain.isPending} onCheckedChange={(v) => selfTrain.mutate(v)} aria-label="Trains itself" />} />
        <CardBody className="flex flex-wrap items-center gap-3 text-sm">
          <Badge tone={model.auto_train ? "success" : "default"}>{model.auto_train ? "On" : "Off"}</Badge>
          <span className="text-muted-foreground">{selfStatus}</span>
          {!!model.reference_candidates && <Badge tone="warning">{model.reference_candidates} candidate{model.reference_candidates === 1 ? "" : "s"} awaiting approval</Badge>}
        </CardBody>
      </Card>
      <Card>
        <CardHeader title={<span className="flex items-center gap-2"><GraduationCap className="size-4" /> Train identity LoRA now</span>} description={`Uses ${approved} approved references (minimum 4). Costs 50 credits; runs in the dedicated training pool.`} />
        <CardBody className="space-y-3">
          <Range label="Steps" min={200} max={6000} step={100} value={form.steps} onChange={(v) => setForm({ ...form, steps: v })} />
          <Range label="Rank" min={4} max={128} step={4} value={form.rank} onChange={(v) => setForm({ ...form, rank: v })} />
          <Field label="Learning rate"><Input type="number" step="0.00001" value={form.learning_rate} onChange={(e) => setForm({ ...form, learning_rate: Number(e.target.value) })} /></Field>
          <Field label="Trigger word" hint="3-30 chars, lowercase letters, digits, underscore. Leave blank for automatic."><Input value={form.trigger_word} onChange={(e) => setForm({ ...form, trigger_word: e.target.value.toLowerCase().replace(/[^a-z0-9_]/g, "") })} /></Field>
          <Button variant="gradient" disabled={approved < 4} loading={train.isPending} onClick={() => train.mutate(undefined)}>Start training</Button>
        </CardBody>
      </Card>
      <Card>
        <CardHeader title="Training history" />
        <CardBody className="space-y-2">
          {!history?.length && <p className="text-sm text-muted-foreground">No training runs.</p>}
          {history?.map((t) => (
            <div key={t.id} className="flex items-center justify-between rounded-lg border border-border p-3 text-sm">
              <div><p className="font-medium">{t.trigger_word} {t.trigger === "auto" && <Badge tone="info">auto</Badge>}</p><p className="text-xs text-muted-foreground">{t.steps} steps · rank {t.rank}{t.reference_count ? ` · ${t.reference_count} references` : ""} · {timeAgo(t.created_at)}</p></div>
              <StatusBadge status={t.status} />
            </div>
          ))}
        </CardBody>
      </Card>
    </div>
  );
}

function ConsentManager() {
  const { data: consents } = useApi<Consent[]>("/identity/consents");
  const [open, setOpen] = useState(false);
  const [form, setForm] = useState({ subject_name: "", subject_contact: "", scope: "", subject_is_adult: false });
  const [doc, setDoc] = useState<File | null>(null);
  const create = useAction(() => {
    const f = new FormData();
    f.append("subject_name", form.subject_name);
    f.append("subject_is_adult", String(form.subject_is_adult));
    f.append("scope", form.scope);
    if (form.subject_contact) f.append("subject_contact", form.subject_contact);
    f.append("document", doc!);
    return api.upload("/identity/consents", f);
  }, { invalidate: ["/identity/consents"], success: "Consent submitted for verification", onSuccess: () => setOpen(false) });
  const revoke = useAction((id: string) => api.post(`/identity/consents/${id}/revoke`), { invalidate: ["/identity/consents"], success: "Consent revoked" });
  return (
    <Card>
      <CardHeader title={<span className="flex items-center gap-2"><ShieldCheck className="size-4" /> Real-person consent records</span>}
        description="Required before any real person's likeness can be used as a reference. A moderator verifies each record."
        actions={<Button size="sm" onClick={() => setOpen(true)}><FileCheck2 /> New consent</Button>} />
      <CardBody className="space-y-2">
        {!consents?.length && <p className="text-sm text-muted-foreground">No consent records.</p>}
        {consents?.map((c) => (
          <div key={c.id} className="flex items-center justify-between rounded-lg border border-border p-3 text-sm">
            <div><p className="font-medium">{c.subject_name}</p><p className="line-clamp-1 text-xs text-muted-foreground">{c.scope}</p></div>
            <div className="flex items-center gap-2">
              {c.revoked ? <Badge tone="danger">Revoked</Badge> : c.verified ? <Badge tone="success">Verified</Badge> : <Badge tone="warning">Pending verification</Badge>}
              {!c.revoked && <Button size="sm" variant="ghost" onClick={() => revoke.mutate(c.id)}>Revoke</Button>}
            </div>
          </div>
        ))}
      </CardBody>
      <Dialog open={open} onOpenChange={setOpen} title="Record likeness consent" footer={<Button disabled={!doc || !form.subject_is_adult || form.scope.length < 10 || form.subject_name.length < 2} loading={create.isPending} onClick={() => create.mutate(undefined)}>Submit</Button>}>
        <div className="space-y-3">
          <Field label="Subject full name"><Input value={form.subject_name} onChange={(e) => setForm({ ...form, subject_name: e.target.value })} /></Field>
          <Field label="Subject contact (encrypted at rest)"><Input value={form.subject_contact} onChange={(e) => setForm({ ...form, subject_contact: e.target.value })} /></Field>
          <Field label="Scope of permitted use"><Textarea value={form.scope} onChange={(e) => setForm({ ...form, scope: e.target.value })} placeholder="Commercial catalogue imagery for Brand X, 12 months, no editorial or intimate use" /></Field>
          <Field label="Signed release (PDF or image)"><Dropzone compact accept={{ "application/pdf": [".pdf"], "image/*": [".png", ".jpg", ".jpeg", ".webp"] }} onFiles={(f) => setDoc(f[0])} label={doc ? doc.name : "Upload signed release"} /></Field>
          <Checkbox checked={form.subject_is_adult} onChange={(v) => setForm({ ...form, subject_is_adult: v })} label="I confirm the subject is an adult and signed this release" />
          <PolicyNotice />
        </div>
      </Dialog>
    </Card>
  );
}

export default function IdentityStudioPage() {
  const router = useRouter();
  const modelId = useSearchParams().get("model") ?? "";
  const [tab, setTab] = useState("references");
  const { data: model, isLoading } = useApi<ModelProfile>(modelId ? `/models/${modelId}` : null);
  return (
    <div className="space-y-6">
      <PageHeader title="Identity Studio" description="Manage approved references, consistency, consent and optional identity LoRA for a saved model."
        actions={<div className="w-72"><ModelSelect value={modelId} onChange={(id) => router.replace(`/identity?model=${id}`)} /></div>} />
      {!modelId && <EmptyState title="Select a saved model" description="Pick a model above, or create one in Model Creation." />}
      {modelId && isLoading && <Spinner />}
      {model && (
        <>
          <Card className="flex flex-wrap items-center gap-4 p-4">
            {model.cover_url && <img src={fileUrl(model.cover_url)} alt="" className="size-16 rounded-xl object-cover" />}
            <div className="flex-1">
              <p className="text-lg font-semibold">{model.name}</p>
              <p className="font-mono text-xs text-muted-foreground">{model.model_code} · version {model.current_version} · {model.gender}</p>
            </div>
            <div className="flex gap-2">
              <StatusBadge status={model.status} />
              {model.has_lora && <Badge tone="info">LoRA: {model.lora_trigger}</Badge>}
              {model.auto_train && <Badge tone="success">Trains itself</Badge>}
              {!!model.reference_candidates && <Badge tone="warning">{model.reference_candidates} to review</Badge>}
              <Button size="sm" variant="outline" onClick={() => router.push(`/models/edit?id=${model.id}`)}>Customize</Button>
              <Button size="sm" variant="outline" onClick={() => router.push(`/photoshoot?model=${model.id}`)}>Photoshoot</Button>
            </div>
          </Card>
          <Tabs value={tab} onValueChange={setTab} tabs={[
            { value: "references", label: "References" }, { value: "add", label: "Add references" }, { value: "generate", label: "Generate" },
            { value: "report", label: "Consistency report" }, { value: "training", label: "LoRA training" }, { value: "consent", label: "Consent" },
          ]}>
            <TabPanel value="references"><References model={model} /></TabPanel>
            <TabPanel value="add"><AddReferences model={model} /></TabPanel>
            <TabPanel value="generate"><GenerateWithIdentity model={model} /></TabPanel>
            <TabPanel value="report"><IdentityReport model={model} /></TabPanel>
            <TabPanel value="training"><Training model={model} /></TabPanel>
            <TabPanel value="consent"><ConsentManager /></TabPanel>
          </Tabs>
        </>
      )}
    </div>
  );
}
