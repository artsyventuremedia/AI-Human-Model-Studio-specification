"use client";

import { History, RotateCcw, Save } from "lucide-react";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { useEffect, useState } from "react";
import { ImageGrid, ModelChip } from "@/components/studio";
import { Badge, Button, Card, CardBody, CardHeader, EmptyState, Field, Input, PageHeader, Range, Spinner, Textarea } from "@/components/ui/primitives";
import { api } from "@/lib/api";
import { useAction, useApi } from "@/lib/hooks";
import type { ImageAsset, ModelProfile } from "@/lib/types";
import { splitList, timeAgo, titleCase } from "@/lib/utils";

const EDITABLE = ["age", "regional_style", "skin_tone", "complexion", "face_shape", "facial_features", "eye_color", "hair_color", "hair_length", "hairstyle", "facial_hair", "body_build", "height", "expression", "clothing", "accessories", "makeup", "grooming", "photography_style", "lighting", "background"];

export default function ModelCustomizePage() {
  const id = useSearchParams().get("id");
  const { data: model, isLoading } = useApi<ModelProfile>(id ? `/models/${id}` : null);
  const { data: images } = useApi<ImageAsset[]>(id ? `/models/${id}/images` : null, { limit: 24 });
  const [form, setForm] = useState<{ name: string; base_prompt: string; negative_prompt: string; identity_strength: number; lora_scale: number; tags: string; note: string; attributes: Record<string, string> }>();

  useEffect(() => {
    if (model)
      setForm({
        name: model.name, base_prompt: model.base_prompt, negative_prompt: model.negative_prompt, identity_strength: model.identity_strength,
        lora_scale: model.lora_scale, tags: model.tags.join(", "), note: "",
        attributes: Object.fromEntries(Object.entries(model.attributes).map(([k, v]) => [k, String(v ?? "")])),
      });
  }, [model]);

  const inv = [`/models/${id}`, "/models"];
  const save = useAction(() => {
    const attrs: Record<string, unknown> = Object.fromEntries(Object.entries(form!.attributes).filter(([, v]) => v !== ""));
    if (attrs.age) attrs.age = Number(attrs.age);
    return api.patch<ModelProfile>(`/models/${id}`, {
      name: form!.name, base_prompt: form!.base_prompt, negative_prompt: form!.negative_prompt, identity_strength: form!.identity_strength,
      lora_scale: form!.lora_scale, tags: splitList(form!.tags), attributes: attrs, note: form!.note,
    });
  }, { invalidate: inv, success: (m) => `Saved version ${m.current_version}` });
  const restore = useAction((v: number) => api.post<ModelProfile>(`/models/${id}/versions/${v}/restore`), { invalidate: inv, success: (m) => `Restored — now v${m.current_version}` });

  if (!id) return <EmptyState title="No model selected" action={<Button asChild><Link href="/models">Open library</Link></Button>} />;
  if (isLoading || !model || !form) return <Spinner />;
  const keys = Array.from(new Set([...EDITABLE, ...Object.keys(form.attributes)]));
  return (
    <div className="space-y-6">
      <PageHeader title="Model Customization" description="Changes create a new identity version; any version can be restored."
        actions={<><ModelChip model={model} /><Button variant="outline" asChild><Link href={`/identity?model=${model.id}`}>Identity studio</Link></Button></>} />
      <div className="grid gap-6 xl:grid-cols-[1fr_380px]">
        <div className="space-y-6">
          <Card>
            <CardHeader title="Identity configuration" actions={<Button variant="gradient" loading={save.isPending} onClick={() => save.mutate(undefined)}><Save /> Save new version</Button>} />
            <CardBody className="space-y-4">
              <div className="grid gap-3 md:grid-cols-2">
                <Field label="Name"><Input value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} /></Field>
                <Field label="Tags"><Input value={form.tags} onChange={(e) => setForm({ ...form, tags: e.target.value })} /></Field>
              </div>
              <Field label="Base prompt" hint="Always included for this identity"><Textarea value={form.base_prompt} onChange={(e) => setForm({ ...form, base_prompt: e.target.value })} /></Field>
              <Field label="Negative prompt"><Input value={form.negative_prompt} onChange={(e) => setForm({ ...form, negative_prompt: e.target.value })} /></Field>
              <div className="grid gap-4 md:grid-cols-2">
                <Range label="Identity strength" min={0} max={1} step={0.05} value={form.identity_strength} onChange={(v) => setForm({ ...form, identity_strength: v })} format={(v) => v.toFixed(2)} />
                <Range label={`LoRA scale${model.has_lora ? "" : " (no LoRA trained)"}`} min={0} max={1.5} step={0.05} value={form.lora_scale} onChange={(v) => setForm({ ...form, lora_scale: v })} format={(v) => v.toFixed(2)} />
              </div>
              <Field label="Version note"><Input value={form.note} onChange={(e) => setForm({ ...form, note: e.target.value })} placeholder="What changed?" /></Field>
            </CardBody>
          </Card>
          <Card>
            <CardHeader title="Appearance attributes" description="Age must stay between 21 and 80." />
            <CardBody className="grid gap-3 md:grid-cols-3">
              {keys.map((k) => (
                <Field key={k} label={titleCase(k)}>
                  <Input type={k === "age" ? "number" : "text"} min={21} max={80} value={form.attributes[k] ?? ""} onChange={(e) => setForm({ ...form, attributes: { ...form.attributes, [k]: e.target.value } })} />
                </Field>
              ))}
            </CardBody>
          </Card>
          <Card>
            <CardHeader title="Generation history" />
            <CardBody>{images?.length ? <ImageGrid images={images} columns={5} /> : <p className="text-sm text-muted-foreground">No images generated with this identity yet.</p>}</CardBody>
          </Card>
        </div>
        <Card>
          <CardHeader title={<span className="flex items-center gap-2"><History className="size-4" /> Version history</span>} />
          <CardBody className="space-y-2">
            {[...(model.versions ?? [])].reverse().map((v) => (
              <div key={v.id} className="rounded-lg border border-border p-3">
                <div className="flex items-center justify-between">
                  <span className="font-medium">v{v.version} {v.version === model.current_version && <Badge tone="success">current</Badge>}</span>
                  {v.version !== model.current_version && (
                    <Button size="sm" variant="ghost" onClick={() => restore.mutate(v.version)}><RotateCcw /> Restore</Button>
                  )}
                </div>
                <p className="text-sm text-muted-foreground">{v.note || "—"}</p>
                <p className="text-xs text-muted-foreground">{timeAgo(v.created_at)}</p>
              </div>
            ))}
          </CardBody>
        </Card>
      </div>
    </div>
  );
}
