"use client";

import { ChevronLeft, ChevronRight, Plus, Trash2 } from "lucide-react";
import { useMemo, useState } from "react";
import { Dialog } from "@/components/ui/overlays";
import { Badge, Button, Card, CardBody, CardHeader, Field, Input, Select, Textarea } from "@/components/ui/primitives";
import { api } from "@/lib/api";
import { useAction, useApi } from "@/lib/hooks";
import type { CalendarEntry, Campaign } from "@/lib/types";
import { cn, splitList } from "@/lib/utils";

export function monthGrid(year: number, month: number): Date[] {
  const first = new Date(year, month, 1);
  const start = new Date(first);
  start.setDate(1 - ((first.getDay() + 6) % 7)); // Monday-first
  return Array.from({ length: 42 }, (_, i) => new Date(start.getFullYear(), start.getMonth(), start.getDate() + i));
}

const sameDay = (a: Date, b: Date) => a.getFullYear() === b.getFullYear() && a.getMonth() === b.getMonth() && a.getDate() === b.getDate();
const toLocalInput = (d: Date) => new Date(d.getTime() - d.getTimezoneOffset() * 60000).toISOString().slice(0, 16);

interface Draft { id?: string; scheduled_for: string; platform: string; title: string; caption: string; hashtags: string; status: CalendarEntry["status"]; campaign_id: string }

export function ContentCalendar({ influencerId, initialCaption }: { influencerId: string; initialCaption?: string }) {
  const [cursor, setCursor] = useState(() => { const d = new Date(); return { y: d.getFullYear(), m: d.getMonth() }; });
  const days = useMemo(() => monthGrid(cursor.y, cursor.m), [cursor]);
  const { data: entries } = useApi<CalendarEntry[]>("/calendar", { influencer_id: influencerId, start: days[0].toISOString(), end: days[41].toISOString() });
  const { data: campaigns } = useApi<Campaign[]>("/campaigns", { influencer_id: influencerId });
  const [draft, setDraft] = useState<Draft | null>(null);
  const inv = ["/calendar"];
  const save = useAction(() => {
    const body = { influencer_id: influencerId, scheduled_for: new Date(draft!.scheduled_for).toISOString(), platform: draft!.platform, title: draft!.title,
      caption: draft!.caption, hashtags: splitList(draft!.hashtags), status: draft!.status, campaign_id: draft!.campaign_id || null };
    return draft!.id ? api.patch(`/calendar/${draft!.id}`, body) : api.post("/calendar", body);
  }, { invalidate: inv, success: "Calendar updated", onSuccess: () => setDraft(null) });
  const del = useAction((id: string) => api.del(`/calendar/${id}`), { invalidate: inv, success: "Entry deleted", onSuccess: () => setDraft(null) });

  const open = (day: Date, e?: CalendarEntry) =>
    setDraft(e ? { id: e.id, scheduled_for: toLocalInput(new Date(e.scheduled_for)), platform: e.platform, title: e.title, caption: e.caption, hashtags: e.hashtags.join(", "), status: e.status, campaign_id: e.campaign_id ?? "" }
      : { scheduled_for: toLocalInput(new Date(day.getFullYear(), day.getMonth(), day.getDate(), 10)), platform: "instagram", title: "", caption: initialCaption ?? "", hashtags: "", status: "draft", campaign_id: "" });

  return (
    <Card>
      <CardHeader title={new Date(cursor.y, cursor.m).toLocaleString(undefined, { month: "long", year: "numeric" })}
        actions={<>
          <Button size="icon" variant="ghost" aria-label="Previous month" onClick={() => setCursor((c) => (c.m === 0 ? { y: c.y - 1, m: 11 } : { y: c.y, m: c.m - 1 }))}><ChevronLeft /></Button>
          <Button size="icon" variant="ghost" aria-label="Next month" onClick={() => setCursor((c) => (c.m === 11 ? { y: c.y + 1, m: 0 } : { y: c.y, m: c.m + 1 }))}><ChevronRight /></Button>
          <Button size="sm" onClick={() => open(new Date())}><Plus /> Entry</Button>
        </>} />
      <CardBody className="p-2">
        <div className="grid grid-cols-7 gap-px text-center text-xs text-muted-foreground">{["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"].map((d) => <div key={d} className="py-1">{d}</div>)}</div>
        <div className="grid grid-cols-7 gap-1">
          {days.map((d) => {
            const list = (entries ?? []).filter((e) => sameDay(new Date(e.scheduled_for), d));
            return (
              <div key={d.toISOString()} onDoubleClick={() => open(d)} className={cn("min-h-24 rounded-lg border border-border p-1 text-left", d.getMonth() !== cursor.m && "opacity-40", sameDay(d, new Date()) && "border-primary")}>
                <div className="flex justify-between text-xs"><span>{d.getDate()}</span><button className="text-muted-foreground hover:text-primary" aria-label="Add entry" onClick={() => open(d)}>+</button></div>
                {list.map((e) => (
                  <button key={e.id} onClick={() => open(d, e)} className={cn("mt-0.5 block w-full truncate rounded px-1 text-left text-[11px]", e.status === "published" ? "bg-emerald-500/20" : e.status === "ready" ? "bg-sky-500/20" : "bg-muted")}>
                    {e.title || e.platform}
                  </button>
                ))}
              </div>
            );
          })}
        </div>
      </CardBody>
      <Dialog open={!!draft} onOpenChange={(o) => !o && setDraft(null)} title={draft?.id ? "Edit calendar entry" : "New calendar entry"}
        footer={<>{draft?.id && <Button variant="ghost" onClick={() => del.mutate(draft.id!)}><Trash2 /> Delete</Button>}<Button loading={save.isPending} onClick={() => save.mutate(undefined)}>Save</Button></>}>
        {draft && (
          <div className="space-y-3">
            <div className="grid grid-cols-2 gap-3">
              <Field label="Scheduled for"><Input type="datetime-local" value={draft.scheduled_for} onChange={(e) => setDraft({ ...draft, scheduled_for: e.target.value })} /></Field>
              <Field label="Platform"><Select value={draft.platform} onChange={(e) => setDraft({ ...draft, platform: e.target.value })} options={["instagram", "tiktok", "linkedin", "x", "facebook", "pinterest"]} /></Field>
              <Field label="Status"><Select value={draft.status} onChange={(e) => setDraft({ ...draft, status: e.target.value as Draft["status"] })} options={["draft", "ready", "published"]} /></Field>
              <Field label="Campaign"><Select value={draft.campaign_id} onChange={(e) => setDraft({ ...draft, campaign_id: e.target.value })} placeholder="None" options={(campaigns ?? []).map((c) => ({ value: c.id, label: c.name }))} /></Field>
            </div>
            <Field label="Title"><Input value={draft.title} onChange={(e) => setDraft({ ...draft, title: e.target.value })} /></Field>
            <Field label="Caption"><Textarea className="min-h-32" value={draft.caption} onChange={(e) => setDraft({ ...draft, caption: e.target.value })} /></Field>
            <Field label="Hashtags"><Input value={draft.hashtags} onChange={(e) => setDraft({ ...draft, hashtags: e.target.value })} /></Field>
            <p className="text-xs text-muted-foreground"><Badge tone="info">Note</Badge> Publishing integrations are a future module; mark entries “published” after posting manually.</p>
          </div>
        )}
      </Dialog>
    </Card>
  );
}
