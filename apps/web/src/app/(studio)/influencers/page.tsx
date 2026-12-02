"use client";

import { Plus, Star } from "lucide-react";
import { useRouter, useSearchParams } from "next/navigation";
import { useState } from "react";
import { emptyPersona, formToPayload, PersonaFields, PersonaWorkspace } from "@/components/persona";
import { Dialog } from "@/components/ui/overlays";
import { Button, Card, EmptyState, PageHeader, Spinner } from "@/components/ui/primitives";
import { api, fileUrl } from "@/lib/api";
import { useAction, useApi } from "@/lib/hooks";
import type { Influencer } from "@/lib/types";
import { cn } from "@/lib/utils";

export default function InfluencerStudioPage() {
  const router = useRouter();
  const selected = useSearchParams().get("id");
  const { data, isLoading } = useApi<(Influencer & { model?: { cover_url: string | null } | null })[]>("/influencers", { kind: "influencer" });
  const [open, setOpen] = useState(false);
  const [f, setF] = useState(emptyPersona());
  const create = useAction(() => api.post<Influencer>("/influencers", formToPayload(f, "influencer")), {
    invalidate: ["/influencers", "/dashboard"], success: "Influencer created", onSuccess: (i) => { setOpen(false); setF(emptyPersona()); router.push(`/influencers?id=${i.id}`); },
  });
  return (
    <div className="space-y-6">
      <PageHeader title="Influencer Studio" description="Virtual influencers with a saved identity, personality, visual style, content calendar, captions and campaign history. Every persona is disclosed as AI-generated."
        actions={<Button variant="gradient" onClick={() => setOpen(true)}><Plus /> New influencer</Button>} />
      <div className="grid gap-6 lg:grid-cols-[280px_1fr]">
        <Card className="h-fit p-2">
          {isLoading && <Spinner />}
          {!isLoading && !data?.length && <p className="p-3 text-sm text-muted-foreground">No influencers yet.</p>}
          {data?.map((i) => (
            <button key={i.id} onClick={() => router.push(`/influencers?id=${i.id}`)} className={cn("flex w-full items-center gap-3 rounded-lg p-2 text-left hover:bg-muted", selected === i.id && "bg-primary/10")}>
              {i.model?.cover_url ? <img src={fileUrl(i.model.cover_url)} alt="" className="size-10 rounded-full object-cover" /> : <div className="size-10 rounded-full bg-muted" />}
              <div className="min-w-0"><p className="truncate text-sm font-medium">{i.name}</p><p className="truncate text-xs text-muted-foreground">{i.handle || i.content_themes.join(", ")}</p></div>
            </button>
          ))}
        </Card>
        <div>{selected ? <PersonaWorkspace key={selected} id={selected} kind="influencer" onDeleted={() => router.replace("/influencers")} /> : <EmptyState icon={<Star />} title="Select or create an influencer" />}</div>
      </div>
      <Dialog open={open} onOpenChange={setOpen} title="New virtual influencer" wide footer={<Button disabled={!f.name} loading={create.isPending} onClick={() => create.mutate(undefined)}>Create</Button>}>
        <PersonaFields f={f} setF={setF} kind="influencer" />
      </Dialog>
    </div>
  );
}
