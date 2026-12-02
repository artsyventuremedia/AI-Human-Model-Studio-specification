"use client";

import { ImagePlus, Palette, Plus, RefreshCw, Shirt, Trash2 } from "lucide-react";
import { useState } from "react";
import { Dropzone, ImageGrid, ImagePicker, JobResults } from "@/components/studio";
import { Dialog, TabPanel, Tabs } from "@/components/ui/overlays";
import { Badge, Button, Card, CardBody, CardHeader, Checkbox, EmptyState, Field, Input, PageHeader, Select, Spinner, Textarea } from "@/components/ui/primitives";
import { api, fileUrl } from "@/lib/api";
import { useAction, useApi } from "@/lib/hooks";
import { GARMENT_CATEGORIES } from "@/lib/constants";
import type { ImageAsset, Job, Outfit, Product, Project } from "@/lib/types";
import { cn, splitList, titleCase } from "@/lib/utils";



function UploadProduct({ open, onOpenChange }: { open: boolean; onOpenChange: (o: boolean) => void }) {
  const { data: projects } = useApi<Project[]>(open ? "/projects" : null);
  const [f, setF] = useState({ name: "", category: "top", sku: "", description: "", project_id: "", auto_cutout: true });
  const [files, setFiles] = useState<{ front?: File; back?: File; side?: File }>({});
  const upload = useAction(() => {
    const d = new FormData();
    d.append("name", f.name);
    d.append("category", f.category);
    if (f.sku) d.append("sku", f.sku);
    d.append("description", f.description);
    if (f.project_id) d.append("project_id", f.project_id);
    d.append("auto_cutout", String(f.auto_cutout));
    d.append("file", files.front!);
    if (files.back) d.append("back_view", files.back);
    if (files.side) d.append("side_view", files.side);
    return api.upload<Product>("/products", d);
  }, { invalidate: ["/products"], success: "Product uploaded", onSuccess: () => { onOpenChange(false); setFiles({}); } });
  return (
    <Dialog open={open} onOpenChange={onOpenChange} title="Upload clothing product" wide
      footer={<Button disabled={!f.name || !files.front} loading={upload.isPending} onClick={() => upload.mutate(undefined)}>Upload</Button>}>
      <div className="grid gap-4 md:grid-cols-2">
        <div className="space-y-3">
          <Field label="Product name"><Input value={f.name} onChange={(e) => setF({ ...f, name: e.target.value })} /></Field>
          <div className="grid grid-cols-2 gap-3">
            <Field label="Clothing type"><Select value={f.category} onChange={(e) => setF({ ...f, category: e.target.value })} options={GARMENT_CATEGORIES.map((c) => ({ value: c, label: titleCase(c) }))} /></Field>
            <Field label="SKU"><Input value={f.sku} onChange={(e) => setF({ ...f, sku: e.target.value })} /></Field>
          </div>
          <Field label="Details to preserve" hint="Fabric, pattern, print, logo, embroidery, stitching"><Textarea value={f.description} onChange={(e) => setF({ ...f, description: e.target.value })} /></Field>
          <Field label="Project"><Select value={f.project_id} onChange={(e) => setF({ ...f, project_id: e.target.value })} placeholder="None" options={(projects ?? []).map((p) => ({ value: p.id, label: p.name }))} /></Field>
          <Checkbox checked={f.auto_cutout} onChange={(v) => setF({ ...f, auto_cutout: v })} label="Remove product background automatically" />
        </div>
        <div className="space-y-3">
          {(["front", "back", "side"] as const).map((v) => (
            <Field key={v} label={`${titleCase(v)} view${v === "front" ? " (required)" : ""}`}>
              <Dropzone compact onFiles={(fl) => setFiles({ ...files, [v]: fl[0] })} label={files[v]?.name ?? `Drop ${v} photo`} />
            </Field>
          ))}
        </div>
      </div>
    </Dialog>
  );
}

function ProductDetail({ id, onClose }: { id: string; onClose: () => void }) {
  const { data: p } = useApi<Product>(`/products/${id}`, undefined, { refetchInterval: (q) => ((q.state.data as Product | undefined)?.cutout_url ? false : 5000) });
  const [edit, setEdit] = useState<{ name: string; sku: string; description: string; tags: string } | null>(null);
  const cutout = useAction(() => api.post(`/products/${id}/cutout`), { success: "Background removal queued" });
  const save = useAction(() => api.patch(`/products/${id}`, { ...edit, tags: splitList(edit!.tags) }), { invalidate: ["/products"], success: "Saved", onSuccess: () => setEdit(null) });
  const del = useAction(() => api.del(`/products/${id}`), { invalidate: ["/products"], success: "Product deleted", onSuccess: onClose });
  if (!p) return <Spinner />;
  return (
    <div className="space-y-4">
      <div className="grid grid-cols-2 gap-3 md:grid-cols-4">
        <div><p className="mb-1 text-xs text-muted-foreground">Original</p><img src={fileUrl(p.image_url)} alt="" className="rounded-lg" /></div>
        <div>
          <p className="mb-1 text-xs text-muted-foreground">Cut-out</p>
          {p.cutout_url ? <img src={fileUrl(p.cutout_url)} alt="" className="checkerboard rounded-lg" /> : <div className="flex aspect-square items-center justify-center rounded-lg border border-dashed text-xs text-muted-foreground">Pending / not run</div>}
        </div>
        {Object.entries(p.extra_views).map(([k, u]) => <div key={k}><p className="mb-1 text-xs text-muted-foreground">{titleCase(k)}</p><img src={fileUrl(u)} alt="" className="rounded-lg" /></div>)}
      </div>
      <div className="flex flex-wrap items-center gap-2">
        <span className="text-xs text-muted-foreground">Colour profile:</span>
        {(p.color_profile.dominant ?? []).map((c, i) => <span key={i} title={`${Math.round(c.share * 100)}%`} className="size-6 rounded-full border" style={{ background: `rgb(${c.rgb.join(",")})` }} />)}
      </div>
      {edit ? (
        <div className="space-y-2">
          <Input value={edit.name} onChange={(e) => setEdit({ ...edit, name: e.target.value })} />
          <Input value={edit.sku} placeholder="SKU" onChange={(e) => setEdit({ ...edit, sku: e.target.value })} />
          <Textarea value={edit.description} onChange={(e) => setEdit({ ...edit, description: e.target.value })} />
          <Input value={edit.tags} placeholder="tags" onChange={(e) => setEdit({ ...edit, tags: e.target.value })} />
          <Button size="sm" loading={save.isPending} onClick={() => save.mutate(undefined)}>Save</Button>
        </div>
      ) : (
        <div className="flex flex-wrap gap-2">
          <Button size="sm" variant="outline" onClick={() => setEdit({ name: p.name, sku: p.sku ?? "", description: p.description, tags: p.tags.join(", ") })}>Edit</Button>
          <Button size="sm" variant="outline" loading={cutout.isPending} onClick={() => cutout.mutate(undefined)}><RefreshCw /> Re-run cut-out</Button>
          <Button size="sm" variant="ghost" onClick={() => confirm("Delete product?") && del.mutate(undefined)}><Trash2 /> Delete</Button>
        </div>
      )}
      <div>
        <p className="mb-2 text-sm font-medium">Generated visuals ({p.visuals?.length ?? 0})</p>
        {p.visuals?.length ? <ImageGrid images={p.visuals} columns={4} /> : <p className="text-sm text-muted-foreground">Use the E-commerce Studio to generate on-model visuals.</p>}
      </div>
    </div>
  );
}

function Products() {
  const [cat, setCat] = useState("");
  const [q, setQ] = useState("");
  const [open, setOpen] = useState(false);
  const [detail, setDetail] = useState<string | null>(null);
  const { data, isLoading } = useApi<Product[]>("/products", { category: cat || undefined, q: q || undefined });
  return (
    <div className="space-y-4">
      <div className="flex flex-wrap gap-2">
        <Input className="w-64" placeholder="Search name / SKU" value={q} onChange={(e) => setQ(e.target.value)} />
        <Select className="w-44" value={cat} onChange={(e) => setCat(e.target.value)} placeholder="All types" options={GARMENT_CATEGORIES} />
        <Button className="ml-auto" onClick={() => setOpen(true)}><Plus /> Upload product</Button>
      </div>
      {isLoading && <Spinner />}
      {!isLoading && !data?.length && <EmptyState icon={<Shirt />} title="No products" description="Upload clothing photographs (front, back, side) to visualise them on your models." />}
      <div className="grid grid-cols-2 gap-3 md:grid-cols-4 xl:grid-cols-6">
        {data?.map((p) => (
          <button key={p.id} onClick={() => setDetail(p.id)} className="overflow-hidden rounded-xl border border-border bg-card text-left hover:ring-2 hover:ring-primary">
            <img src={fileUrl(p.cutout_url || p.image_url)} alt="" className="checkerboard aspect-square w-full object-contain" />
            <div className="p-2">
              <p className="truncate text-sm font-medium">{p.name}</p>
              <div className="flex gap-1"><Badge>{p.category}</Badge>{p.cutout_url ? <Badge tone="success">cut-out</Badge> : <Badge tone="warning">no cut-out</Badge>}</div>
            </div>
          </button>
        ))}
      </div>
      <UploadProduct open={open} onOpenChange={setOpen} />
      <Dialog open={!!detail} onOpenChange={(o) => !o && setDetail(null)} title="Product" wide>{detail && <ProductDetail id={detail} onClose={() => setDetail(null)} />}</Dialog>
    </div>
  );
}

function OutfitReplacement() {
  const { data: products } = useApi<Product[]>("/products");
  const [img, setImg] = useState<ImageAsset | null>(null);
  const [picker, setPicker] = useState(false);
  const [product, setProduct] = useState("");
  const [jobs, setJobs] = useState<string[]>([]);
  const replace = useAction(() => {
    const d = new FormData();
    d.append("image_id", img!.id);
    d.append("product_id", product);
    return api.upload<Job>("/garments/tryon/replace-outfit", d);
  }, { onSuccess: (j) => setJobs((x) => [j.id, ...x]) });
  return (
    <div className="grid gap-6 lg:grid-cols-[360px_1fr]">
      <Card><CardBody className="space-y-3">
        <Button variant="outline" onClick={() => setPicker(true)}><ImagePlus /> {img ? "Change image" : "Choose a generated image"}</Button>
        {img && <img src={fileUrl(img.thumbnail_url)} alt="" className="rounded-lg" />}
        <Field label="Replace outfit with"><Select value={product} onChange={(e) => setProduct(e.target.value)} placeholder="Select product" options={(products ?? []).map((p) => ({ value: p.id, label: `${p.name} (${p.category})` }))} /></Field>
        <Button variant="gradient" disabled={!img || !product} loading={replace.isPending} onClick={() => replace.mutate(undefined)}>Replace outfit</Button>
        <p className="text-xs text-muted-foreground">The garment region is segmented and re-generated with garment conditioning; identity is preserved where possible and each result receives a garment-fidelity score.</p>
      </CardBody></Card>
      <div className="space-y-4">{jobs.map((id) => <Card key={id}><CardBody><JobResults jobId={id} columns={3} /></CardBody></Card>)}</div>
      <ImagePicker open={picker} onOpenChange={setPicker} onPick={setImg} />
    </div>
  );
}

function ColourVariations() {
  const [img, setImg] = useState<ImageAsset | null>(null);
  const [picker, setPicker] = useState(false);
  const [colors, setColors] = useState("emerald green, navy blue, blush pink");
  const [garment, setGarment] = useState("dress");
  const [jobs, setJobs] = useState<string[]>([]);
  const run = useAction(() => api.post<Job>("/garments/color-variations", { image_id: img!.id, colors: splitList(colors).slice(0, 8), garment_prompt: garment }), { onSuccess: (j) => setJobs((x) => [j.id, ...x]) });
  return (
    <div className="grid gap-6 lg:grid-cols-[360px_1fr]">
      <Card><CardBody className="space-y-3">
        <Button variant="outline" onClick={() => setPicker(true)}><ImagePlus /> {img ? "Change image" : "Choose an image"}</Button>
        {img && <img src={fileUrl(img.thumbnail_url)} alt="" className="rounded-lg" />}
        <Field label="Garment to recolour"><Input value={garment} onChange={(e) => setGarment(e.target.value)} /></Field>
        <Field label="Colours (max 8)" hint="Comma separated"><Input value={colors} onChange={(e) => setColors(e.target.value)} /></Field>
        <Button variant="gradient" disabled={!img} loading={run.isPending} onClick={() => run.mutate(undefined)}><Palette /> Generate variations</Button>
      </CardBody></Card>
      <div className="space-y-4">{jobs.map((id) => <Card key={id}><CardBody><JobResults jobId={id} columns={4} /></CardBody></Card>)}</div>
      <ImagePicker open={picker} onOpenChange={setPicker} onPick={setImg} />
    </div>
  );
}

function Outfits() {
  const { data } = useApi<Outfit[]>("/garments/outfits");
  const { data: products } = useApi<Product[]>("/products");
  const [f, setF] = useState({ name: "", description: "", product_ids: [] as string[], style_tags: "" });
  const create = useAction(() => api.post("/garments/outfits", { ...f, style_tags: splitList(f.style_tags) }), { invalidate: ["/garments/outfits"], success: "Outfit saved", onSuccess: () => setF({ name: "", description: "", product_ids: [], style_tags: "" }) });
  const del = useAction((id: string) => api.del(`/garments/outfits/${id}`), { invalidate: ["/garments/outfits"] });
  return (
    <div className="grid gap-6 lg:grid-cols-2">
      <Card>
        <CardHeader title="New outfit" description="Outfits can be applied in the Photoshoot Studio." />
        <CardBody className="space-y-3">
          <Field label="Name"><Input value={f.name} onChange={(e) => setF({ ...f, name: e.target.value })} /></Field>
          <Field label="Description (used in prompts)"><Textarea value={f.description} onChange={(e) => setF({ ...f, description: e.target.value })} placeholder="ivory linen shirt, olive chinos, tan loafers" /></Field>
          <Field label="Products">
            <div className="flex flex-wrap gap-2">
              {(products ?? []).map((p) => (
                <button key={p.id} onClick={() => setF({ ...f, product_ids: f.product_ids.includes(p.id) ? f.product_ids.filter((x) => x !== p.id) : [...f.product_ids, p.id] })}
                  className={cn("rounded-full border px-2.5 py-1 text-xs", f.product_ids.includes(p.id) ? "border-primary bg-primary/10" : "border-border")}>{p.name}</button>
              ))}
            </div>
          </Field>
          <Field label="Style tags"><Input value={f.style_tags} onChange={(e) => setF({ ...f, style_tags: e.target.value })} /></Field>
          <Button disabled={!f.name} loading={create.isPending} onClick={() => create.mutate(undefined)}>Save outfit</Button>
        </CardBody>
      </Card>
      <Card>
        <CardHeader title="Saved outfits" />
        <CardBody className="space-y-2">
          {!data?.length && <p className="text-sm text-muted-foreground">No outfits.</p>}
          {data?.map((o) => (
            <div key={o.id} className="flex items-start justify-between rounded-lg border border-border p-3">
              <div><p className="font-medium">{o.name}</p><p className="text-sm text-muted-foreground">{o.description}</p>
                <div className="mt-1 flex gap-1">{o.style_tags.map((t) => <Badge key={t}>{t}</Badge>)}<Badge tone="info">{o.product_ids.length} products</Badge></div></div>
              <Button size="icon" variant="ghost" onClick={() => del.mutate(o.id)}><Trash2 /></Button>
            </div>
          ))}
        </CardBody>
      </Card>
    </div>
  );
}

export default function ClothingStudioPage() {
  const [tab, setTab] = useState("products");
  return (
    <div className="space-y-6">
      <PageHeader title="Clothing Studio" description="Upload garments, replace outfits on existing images, create colour variations and build outfits." />
      <Tabs value={tab} onValueChange={setTab} tabs={[{ value: "products", label: "Products" }, { value: "replace", label: "Outfit replacement" }, { value: "colors", label: "Colour variations" }, { value: "outfits", label: "Outfits" }]}>
        <TabPanel value="products"><Products /></TabPanel>
        <TabPanel value="replace"><OutfitReplacement /></TabPanel>
        <TabPanel value="colors"><ColourVariations /></TabPanel>
        <TabPanel value="outfits"><Outfits /></TabPanel>
      </Tabs>
    </div>
  );
}
