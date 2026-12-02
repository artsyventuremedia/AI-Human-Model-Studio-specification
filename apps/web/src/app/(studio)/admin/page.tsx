"use client";

import { Ban, CheckCircle2, Download, FileText, RefreshCw, ShieldAlert, XCircle } from "lucide-react";
import { useEffect, useState } from "react";
import { JobCard, StatusBadge } from "@/components/studio";
import { Dialog, TabPanel, Tabs } from "@/components/ui/overlays";
import { Badge, Button, Card, CardBody, CardHeader, Checkbox, EmptyState, Field, Input, PageHeader, Select, Spinner, Stat, Textarea } from "@/components/ui/primitives";
import { api, downloadBlob } from "@/lib/api";
import { toast, useAction, useApi } from "@/lib/hooks";
import { formatBytes } from "@/lib/image-tools";
import { hasPermission, isAdmin, useApp } from "@/lib/store";
import type { Consent, Job, Paged, User } from "@/lib/types";
import { cn, timeAgo, titleCase } from "@/lib/utils";

function Table({ head, children }: { head: string[]; children: React.ReactNode }) {
  return (
    <div className="overflow-x-auto">
      <table className="w-full text-sm">
        <thead className="text-left text-xs uppercase text-muted-foreground"><tr>{head.map((h) => <th key={h} className="whitespace-nowrap py-2 pr-3">{h}</th>)}</tr></thead>
        <tbody className="[&_td]:py-2 [&_td]:pr-3 [&_tr]:border-t [&_tr]:border-border">{children}</tbody>
      </table>
    </div>
  );
}

function Overview() {
  const { data } = useApi<Record<string, unknown>>("/admin/overview", undefined, { refetchInterval: 15_000 });
  if (!data) return <Spinner />;
  const n = (k: string) => (data[k] as number) ?? 0;
  return (
    <div className="space-y-4">
      <div className="grid grid-cols-2 gap-3 md:grid-cols-4 xl:grid-cols-6">
        <Stat label="Users" value={n("users")} /><Stat label="Organisations" value={n("organizations")} /><Stat label="Models" value={n("models")} />
        <Stat label="Images" value={n("images")} /><Stat label="Units today" value={n("units_today")} /><Stat label="GPU-s today" value={n("gpu_seconds_today").toFixed(0)} />
        <Stat label="Workers online" value={n("workers_online")} /><Stat label="Workers unavailable" value={n("workers_unavailable")} /><Stat label="Storage" value={formatBytes(n("storage_bytes"))} />
        <Stat label="Open reports" value={n("open_reports")} /><Stat label="Pending consents" value={n("pending_consents")} /><Stat label="Errors 24h" value={n("errors_24h")} />
      </div>
      <div className="grid gap-4 md:grid-cols-2">
        <Card><CardHeader title="Jobs by status" /><CardBody className="flex flex-wrap gap-2">{Object.entries((data.jobs_by_status as Record<string, number>) ?? {}).map(([k, v]) => <Badge key={k}>{k}: {v}</Badge>)}</CardBody></Card>
        <Card><CardHeader title="Queued by pool" /><CardBody className="flex flex-wrap gap-2">{Object.entries((data.queue_by_pool as Record<string, number>) ?? {}).map(([k, v]) => <Badge key={k} tone="warning">{k}: {v}</Badge>)}{!Object.keys((data.queue_by_pool as object) ?? {}).length && <span className="text-sm text-muted-foreground">Queue empty</span>}</CardBody></Card>
      </div>
    </div>
  );
}

function Users() {
  const [q, setQ] = useState("");
  const [page, setPage] = useState(0);
  const { data } = useApi<Paged<User & { units_today: number; storage_bytes: number; mfa_enabled: boolean }>>("/admin/users", { q: q || undefined, limit: 50, offset: page * 50 });
  const { data: roles } = useApi<{ roles: { name: string }[] }>("/admin/roles");
  const [suspend, setSuspend] = useState<{ id: string; reason: string } | null>(null);
  const inv = ["/admin/users"];
  const upd = useAction((v: { id: string; body: Record<string, unknown> }) => api.patch(`/admin/users/${v.id}`, v.body), { invalidate: inv, success: "User updated" });
  const doSuspend = useAction(() => api.post(`/admin/users/${suspend!.id}/suspend`, { reason: suspend!.reason }), { invalidate: inv, success: "User suspended", onSuccess: () => setSuspend(null) });
  const unsuspend = useAction((id: string) => api.post(`/admin/users/${id}/unsuspend`), { invalidate: inv, success: "User reinstated" });
  return (
    <Card>
      <CardHeader title={`Users (${data?.total ?? 0})`} actions={<Input className="w-64" placeholder="Search email or name" value={q} onChange={(e) => { setQ(e.target.value); setPage(0); }} />} />
      <CardBody>
        <Table head={["User", "Roles", "Status", "MFA", "Today", "Storage", "Last login", ""]}>
          {data?.items.map((u) => (
            <tr key={u.id}>
              <td><p>{u.full_name || "—"}</p><p className="text-xs text-muted-foreground">{u.email}</p></td>
              <td><Select className="h-8 w-32" value={u.roles[0] ?? ""} onChange={(e) => upd.mutate({ id: u.id, body: { roles: [e.target.value] } })} options={(roles?.roles ?? []).map((r) => r.name)} /></td>
              <td>{u.is_suspended ? <Badge tone="danger" title={u.suspension_reason ?? ""}>Suspended</Badge> : u.is_active ? <Badge tone="success">Active</Badge> : <Badge>Inactive</Badge>}</td>
              <td>{u.mfa_enabled ? "✓" : "—"}</td><td>{u.units_today}</td><td>{formatBytes(u.storage_bytes)}</td><td>{timeAgo(u.last_login_at)}</td>
              <td className="whitespace-nowrap text-right">
                <Button size="sm" variant="ghost" onClick={() => upd.mutate({ id: u.id, body: { is_active: !u.is_active } })}>{u.is_active ? "Deactivate" : "Activate"}</Button>
                {u.is_suspended ? <Button size="sm" variant="ghost" onClick={() => unsuspend.mutate(u.id)}>Unsuspend</Button> : <Button size="sm" variant="ghost" onClick={() => setSuspend({ id: u.id, reason: "" })}><Ban /> Suspend</Button>}
              </td>
            </tr>
          ))}
        </Table>
        <div className="mt-3 flex justify-end gap-2"><Button size="sm" variant="outline" disabled={page === 0} onClick={() => setPage(page - 1)}>Prev</Button><Button size="sm" variant="outline" disabled={!data || (page + 1) * 50 >= data.total} onClick={() => setPage(page + 1)}>Next</Button></div>
      </CardBody>
      <Dialog open={!!suspend} onOpenChange={(o) => !o && setSuspend(null)} title="Suspend account" description="Revokes all sessions and cancels queued jobs (credits refunded)." footer={<Button variant="destructive" disabled={(suspend?.reason.length ?? 0) < 3} loading={doSuspend.isPending} onClick={() => doSuspend.mutate(undefined)}>Suspend</Button>}>
        <Field label="Reason (shown to the user)"><Textarea value={suspend?.reason ?? ""} onChange={(e) => setSuspend({ ...suspend!, reason: e.target.value })} /></Field>
      </Dialog>
    </Card>
  );
}

function Roles() {
  const { data } = useApi<{ permissions: { code: string; description: string }[]; roles: { id: string; name: string; description: string; daily_generation_quota: number | null; storage_quota_mb: number | null; permissions: string[] }[] }>("/admin/roles");
  const [edit, setEdit] = useState<{ name: string; description: string; permissions: string[]; daily_generation_quota: string; storage_quota_mb: string } | null>(null);
  const save = useAction(() => api.post("/admin/roles", { ...edit, daily_generation_quota: edit!.daily_generation_quota ? Number(edit!.daily_generation_quota) : null, storage_quota_mb: edit!.storage_quota_mb ? Number(edit!.storage_quota_mb) : null }), { invalidate: ["/admin/roles"], success: "Role saved", onSuccess: () => setEdit(null) });
  const del = useAction((name: string) => api.del(`/admin/roles/${name}`), { invalidate: ["/admin/roles"], success: "Role deleted" });
  return (
    <Card>
      <CardHeader title="Roles & permissions" actions={<Button size="sm" onClick={() => setEdit({ name: "", description: "", permissions: ["studio:use"], daily_generation_quota: "", storage_quota_mb: "" })}>New role</Button>} />
      <CardBody>
        <Table head={["Role", "Permissions", "Daily quota", "Storage", ""]}>
          {data?.roles.map((r) => (
            <tr key={r.id}><td><p className="font-medium">{r.name}</p><p className="text-xs text-muted-foreground">{r.description}</p></td>
              <td><div className="flex flex-wrap gap-1">{r.permissions.map((p) => <Badge key={p}>{p}</Badge>)}</div></td>
              <td>{r.daily_generation_quota ?? "∞"}</td><td>{r.storage_quota_mb ? `${r.storage_quota_mb} MB` : "∞"}</td>
              <td className="whitespace-nowrap text-right"><Button size="sm" variant="ghost" onClick={() => setEdit({ name: r.name, description: r.description, permissions: r.permissions, daily_generation_quota: String(r.daily_generation_quota ?? ""), storage_quota_mb: String(r.storage_quota_mb ?? "") })}>Edit</Button>
                {!["admin", "creator", "moderator", "basic"].includes(r.name) && <Button size="sm" variant="ghost" onClick={() => del.mutate(r.name)}>Delete</Button>}</td></tr>
          ))}
        </Table>
      </CardBody>
      <Dialog open={!!edit} onOpenChange={(o) => !o && setEdit(null)} title="Role" footer={<Button disabled={!edit?.name} loading={save.isPending} onClick={() => save.mutate(undefined)}>Save</Button>}>
        {edit && (
          <div className="space-y-3">
            <Field label="Name"><Input value={edit.name} onChange={(e) => setEdit({ ...edit, name: e.target.value.toLowerCase() })} /></Field>
            <Field label="Description"><Input value={edit.description} onChange={(e) => setEdit({ ...edit, description: e.target.value })} /></Field>
            <div className="grid grid-cols-2 gap-3">
              <Field label="Daily quota"><Input type="number" value={edit.daily_generation_quota} onChange={(e) => setEdit({ ...edit, daily_generation_quota: e.target.value })} /></Field>
              <Field label="Storage MB"><Input type="number" value={edit.storage_quota_mb} onChange={(e) => setEdit({ ...edit, storage_quota_mb: e.target.value })} /></Field>
            </div>
            <Field label="Permissions"><div className="space-y-1">{data?.permissions.map((p) => <Checkbox key={p.code} checked={edit.permissions.includes(p.code)} onChange={(c) => setEdit({ ...edit, permissions: c ? [...edit.permissions, p.code] : edit.permissions.filter((x) => x !== p.code) })} label={<span><span className="font-mono text-xs">{p.code}</span> <span className="text-muted-foreground">— {p.description}</span></span>} />)}</div></Field>
          </div>
        )}
      </Dialog>
    </Card>
  );
}

function Orgs() {
  const [q, setQ] = useState("");
  const { data } = useApi<{ id: string; name: string; plan: string; is_personal: boolean; is_suspended: boolean; credit_balance: number; policies: Record<string, unknown>; members: number; storage_bytes: number }[]>("/admin/organizations", { q: q || undefined });
  const quotas = useApi<{ id: string; org_id: string; user_id: string | null; metric: string; limit_value: number }[]>("/admin/quotas");
  const [credits, setCredits] = useState<{ id: string; n: string } | null>(null);
  const [quota, setQuota] = useState<{ org_id: string; metric: string; limit_value: string } | null>(null);
  const inv = ["/admin/organizations", "/admin/quotas"];
  const upd = useAction((v: { id: string; body: Record<string, unknown> }) => api.patch(`/admin/organizations/${v.id}`, v.body), { invalidate: inv, success: "Organisation updated", onSuccess: () => setCredits(null) });
  const setQ2 = useAction(() => api.put("/admin/quotas", { org_id: quota!.org_id, metric: quota!.metric, limit_value: Number(quota!.limit_value) }), { invalidate: inv, success: "Quota set", onSuccess: () => setQuota(null) });
  return (
    <Card>
      <CardHeader title="Organisations, plans & limits" actions={<Input className="w-56" placeholder="Search" value={q} onChange={(e) => setQ(e.target.value)} />} />
      <CardBody>
        <Table head={["Organisation", "Plan", "Members", "Credits", "Storage", "Quotas", ""]}>
          {data?.map((o) => (
            <tr key={o.id}>
              <td><p className="font-medium">{o.name}</p><p className="text-xs text-muted-foreground">{o.is_personal ? "personal" : "team"} {o.is_suspended && <Badge tone="danger">suspended</Badge>}</p></td>
              <td><Select className="h-8 w-32" value={o.plan} onChange={(e) => upd.mutate({ id: o.id, body: { plan: e.target.value } })} options={["creator", "professional", "business", "enterprise"]} /></td>
              <td>{o.members}</td><td>{o.credit_balance}</td><td>{formatBytes(o.storage_bytes)}</td>
              <td className="text-xs">{quotas.data?.filter((x) => x.org_id === o.id).map((x) => `${x.metric}=${x.limit_value}`).join(", ") || "plan defaults"}</td>
              <td className="whitespace-nowrap text-right">
                <Button size="sm" variant="ghost" onClick={() => setCredits({ id: o.id, n: "1000" })}>Credits</Button>
                <Button size="sm" variant="ghost" onClick={() => setQuota({ org_id: o.id, metric: "daily_units", limit_value: "500" })}>Quota</Button>
                <Button size="sm" variant="ghost" onClick={() => upd.mutate({ id: o.id, body: { is_suspended: !o.is_suspended } })}>{o.is_suspended ? "Unsuspend" : "Suspend"}</Button>
              </td>
            </tr>
          ))}
        </Table>
      </CardBody>
      <Dialog open={!!credits} onOpenChange={(o) => !o && setCredits(null)} title="Adjust credits" footer={<Button onClick={() => upd.mutate({ id: credits!.id, body: { grant_credits: Number(credits!.n) } })}>Apply</Button>}>
        <Field label="Credits (negative to deduct)"><Input type="number" value={credits?.n ?? ""} onChange={(e) => setCredits({ ...credits!, n: e.target.value })} /></Field>
      </Dialog>
      <Dialog open={!!quota} onOpenChange={(o) => !o && setQuota(null)} title="Set organisation quota" footer={<Button loading={setQ2.isPending} onClick={() => setQ2.mutate(undefined)}>Save</Button>}>
        {quota && <div className="space-y-3">
          <Field label="Metric"><Select value={quota.metric} onChange={(e) => setQuota({ ...quota, metric: e.target.value })} options={["daily_units", "storage_mb"]} /></Field>
          <Field label="Limit"><Input type="number" value={quota.limit_value} onChange={(e) => setQuota({ ...quota, limit_value: e.target.value })} /></Field>
        </div>}
      </Dialog>
    </Card>
  );
}

function Billing() {
  const [status, setStatus] = useState("pending");
  const { data } = useApi<{ id: string; org_id: string; kind: string; description: string; amount_cents: number; credits: number; status: string; created_at: string }[]>("/admin/billing/transactions", { status: status || undefined });
  const usage = useApi<{ daily: { day: string; kind: string; units: number; gpu_seconds: number }[]; top_orgs: { org_id: string; units: number }[] }>("/admin/usage", { days: 30 });
  const paid = useAction((id: string) => api.post(`/admin/billing/transactions/${id}/mark-paid`), { invalidate: ["/admin/billing"], success: "Marked as paid and applied" });
  const totals = (usage.data?.daily ?? []).reduce<Record<string, number>>((a, r) => ({ ...a, [r.kind]: (a[r.kind] ?? 0) + r.units }), {});
  return (
    <div className="space-y-4">
      <Card>
        <CardHeader title="Billing transactions" actions={<Select value={status} onChange={(e) => setStatus(e.target.value)} placeholder="All" options={["pending", "completed"]} />} />
        <CardBody><Table head={["Date", "Org", "Type", "Description", "Amount", "Credits", "Status", ""]}>
          {data?.map((t) => <tr key={t.id}><td>{timeAgo(t.created_at)}</td><td className="font-mono text-xs">{t.org_id.slice(0, 8)}</td><td>{t.kind}</td><td>{t.description}</td><td>${(t.amount_cents / 100).toFixed(2)}</td><td>{t.credits}</td><td><StatusBadge status={t.status} /></td>
            <td>{t.status === "pending" && <Button size="sm" onClick={() => paid.mutate(t.id)}>Mark paid</Button>}</td></tr>)}
        </Table></CardBody>
      </Card>
      <Card>
        <CardHeader title="Usage (30 days)" />
        <CardBody className="space-y-2 text-sm">
          <div className="flex flex-wrap gap-2">{Object.entries(totals).map(([k, v]) => <Badge key={k}>{k}: {v}</Badge>)}</div>
          <p className="text-xs text-muted-foreground">Top organisations: {usage.data?.top_orgs.map((o) => `${o.org_id.slice(0, 8)} (${o.units})`).join(", ") || "—"}</p>
        </CardBody>
      </Card>
    </div>
  );
}

function Jobs() {
  const [f, setF] = useState({ status: "", pool: "", job_type: "" });
  const { data } = useApi<Paged<Job>>("/admin/jobs", { status: f.status || undefined, pool: f.pool || undefined, job_type: f.job_type || undefined, limit: 100 }, { refetchInterval: 8000 });
  const queue = useApi<Record<string, { queued: number; running: number; oldest_wait_seconds?: number }>>("/admin/queue", undefined, { refetchInterval: 8000 });
  const inv = ["/admin/jobs", "/admin/queue"];
  const cancel = useAction((id: string) => api.post(`/admin/jobs/${id}/cancel`), { invalidate: inv, success: "Cancelled" });
  const retry = useAction((id: string) => api.post(`/admin/jobs/${id}/retry`), { invalidate: inv, success: "Re-queued" });
  const prio = useAction((v: { id: string; p: number }) => api.post(`/admin/jobs/${v.id}/priority`, { priority: v.p }), { invalidate: inv, success: "Priority updated" });
  return (
    <div className="space-y-4">
      <div className="grid grid-cols-2 gap-3 md:grid-cols-5">
        {Object.entries(queue.data ?? {}).map(([pool, q]) => <Stat key={pool} label={`${pool} pool`} value={`${q.queued} / ${q.running}`} hint={`queued / running${q.oldest_wait_seconds ? ` · oldest ${Math.round(q.oldest_wait_seconds / 60)} min` : ""}`} />)}
        {!Object.keys(queue.data ?? {}).length && <p className="text-sm text-muted-foreground">Queue empty.</p>}
      </div>
      <Card>
        <CardHeader title={`Generation jobs (${data?.total ?? 0})`} actions={<>
          <Select className="w-32" value={f.status} onChange={(e) => setF({ ...f, status: e.target.value })} placeholder="Status" options={["queued", "running", "succeeded", "failed", "cancelled", "blocked"]} />
          <Select className="w-28" value={f.pool} onChange={(e) => setF({ ...f, pool: e.target.value })} placeholder="Pool" options={["image", "edit", "training", "cpu"]} />
          <Input className="w-32" placeholder="job type" value={f.job_type} onChange={(e) => setF({ ...f, job_type: e.target.value })} />
        </>} />
        <CardBody className="space-y-2">
          {data?.items.map((j) => (
            <div key={j.id} className="flex flex-wrap items-center gap-2">
              <div className="min-w-0 flex-1"><JobCard job={j} /></div>
              <div className="flex items-center gap-1 text-xs">
                <span className="text-muted-foreground">{j.execution_mode} · p</span>
                <Select className="h-8 w-16" value={String(j.priority)} onChange={(e) => prio.mutate({ id: j.id, p: Number(e.target.value) })} options={Array.from({ length: 11 }, (_, i) => String(i))} />
                {["queued", "running"].includes(j.status) && <Button size="sm" variant="ghost" onClick={() => cancel.mutate(j.id)}>Cancel</Button>}
                {["failed", "cancelled"].includes(j.status) && <Button size="sm" variant="ghost" onClick={() => retry.mutate(j.id)}><RefreshCw /> Retry</Button>}
              </div>
            </div>
          ))}
        </CardBody>
      </Card>
    </div>
  );
}

function Workers() {
  const { data } = useApi<{ id: string; worker_id: string; hostname: string; location: string; pools: string[]; engine: string; gpus: { name?: string; util?: number; mem_used?: number; mem_total?: number; temp?: number }[]; status: string; status_detail: string; loaded_models: string[]; jobs_completed: number; jobs_failed: number; last_seen_at: string; current_job_id: string | null }[]>("/admin/workers", undefined, { refetchInterval: 10_000 });
  const set = useAction((v: { id: string; status: string }) => api.post(`/admin/workers/${v.id}/status`, { status: v.status }), { invalidate: ["/admin/workers"], success: "Worker updated" });
  if (!data) return <Spinner />;
  if (!data.length) return <EmptyState title="No GPU workers registered" description="Start a cloud/private worker (ims-worker) or enable a desktop local agent." />;
  return (
    <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-3">
      {data.map((w) => (
        <Card key={w.id}>
          <CardHeader title={<span className="font-mono text-sm">{w.worker_id}</span>} description={`${w.hostname} · ${titleCase(w.location)} · ${w.engine}`} actions={<StatusBadge status={w.status === "online" ? "active" : w.status} />} />
          <CardBody className="space-y-2 text-sm">
            <div className="flex flex-wrap gap-1">{w.pools.map((p) => <Badge key={p} tone="primary">{p}</Badge>)}</div>
            {w.status_detail && <p className="text-xs text-amber-500">{w.status_detail}</p>}
            {w.gpus.map((g, i) => (
              <div key={i} className="space-y-1">
                <div className="flex justify-between text-xs"><span>{g.name ?? "GPU"}</span><span>{g.util ?? "?"}% · {g.temp ?? "?"}°C</span></div>
                <div className="h-2 rounded-full bg-muted"><div className="h-2 rounded-full bg-violet-500" style={{ width: `${g.mem_total ? Math.round(((g.mem_used ?? 0) / g.mem_total) * 100) : 0}%` }} /></div>
                <p className="text-[11px] text-muted-foreground">VRAM {g.mem_used ?? "?"} / {g.mem_total ?? "?"} MB</p>
              </div>
            ))}
            <p className="text-xs text-muted-foreground">✓ {w.jobs_completed} · ✗ {w.jobs_failed} · seen {timeAgo(w.last_seen_at)}{w.current_job_id && " · busy"}</p>
            {!!w.loaded_models.length && <p className="text-xs text-muted-foreground">Loaded: {w.loaded_models.join(", ")}</p>}
            <Button size="sm" variant="outline" onClick={() => set.mutate({ id: w.id, status: w.status === "draining" ? "online" : "draining" })}>{w.status === "draining" ? "Resume" : "Drain"}</Button>
          </CardBody>
        </Card>
      ))}
    </div>
  );
}

function StorageConfig() {
  const storage = useApi<{ by_purpose: { purpose: string; files: number; bytes: number }[]; top_orgs: { org_id: string | null; bytes: number }[]; soft_deleted_images: number }>("/admin/storage");
  const config = useApi<{ key: string; value: unknown; description: string }[]>("/admin/config");
  const [draft, setDraft] = useState<Record<string, string>>({});
  const save = useAction((key: string) => {
    let value: unknown;
    try { value = JSON.parse(draft[key]); } catch { value = draft[key]; }
    return api.put(`/admin/config/${key}`, { value });
  }, { invalidate: ["/admin/config"], success: "Configuration saved" });
  return (
    <div className="grid gap-4 lg:grid-cols-2">
      <Card>
        <CardHeader title="Storage" description={`${storage.data?.soft_deleted_images ?? 0} soft-deleted images awaiting retention purge`} />
        <CardBody><Table head={["Purpose", "Files", "Size"]}>{storage.data?.by_purpose.map((p) => <tr key={p.purpose}><td>{p.purpose}</td><td>{p.files}</td><td>{formatBytes(p.bytes)}</td></tr>)}</Table></CardBody>
      </Card>
      <Card>
        <CardHeader title="System configuration" />
        <CardBody className="space-y-2">
          {config.data?.map((c) => (
            <div key={c.key} className="space-y-1 rounded-lg border border-border p-2">
              <div className="flex items-center justify-between"><span className="font-mono text-xs">{c.key}</span>
                <Button size="sm" variant="ghost" disabled={draft[c.key] === undefined} onClick={() => save.mutate(c.key)}>Save</Button></div>
              <p className="text-xs text-muted-foreground">{c.description}</p>
              <Input className="h-8 font-mono text-xs" value={draft[c.key] ?? JSON.stringify(c.value)} onChange={(e) => setDraft({ ...draft, [c.key]: e.target.value })} />
            </div>
          ))}
        </CardBody>
      </Card>
    </div>
  );
}

interface AIModel { id: string; name: string; task: string; source: string; revision: string | null; version: string; architecture: string; hardware: Record<string, unknown>; checksum_sha256: string | null; license: string; license_url: string | null; commercial_use: string; license_reviewed_by: string | null; license_reviewed_at: string | null; is_active: boolean; config: Record<string, unknown> }
const CU_TONE: Record<string, "success" | "warning" | "danger" | "default"> = { allowed: "success", restricted: "warning", prohibited: "danger", review_required: "default" };

function AIModels() {
  const me = useApp((s) => s.user);
  const { data } = useApi<AIModel[]>("/admin/ai-models");
  const [review, setReview] = useState<{ m: AIModel; commercial_use: string; license: string; reviewer: string; evidence: string } | null>(null);
  const [create, setCreate] = useState<{ name: string; task: string; source: string; license: string; license_url: string } | null>(null);
  const [hist, setHist] = useState<string | null>(null);
  const licenses = useApi<{ license_name: string; commercial_use: string; reviewed_by: string; reviewed_at: string; evidence: string }[]>(hist ? `/admin/ai-models/${hist}/licenses` : null);
  const inv = ["/admin/ai-models"];
  const patch = useAction((v: { id: string; body: Record<string, unknown> }) => api.patch(`/admin/ai-models/${v.id}`, v.body), { invalidate: inv, success: "Model registry updated", onSuccess: () => setReview(null) });
  const add = useAction(() => api.post("/admin/ai-models", { ...create, commercial_use: "review_required", config: {} }), { invalidate: inv, success: "Registered (inactive until reviewed)", onSuccess: () => setCreate(null) });
  return (
    <Card>
      <CardHeader title="AI model registry" description="Weights may only be activated after a recorded licence review with allowed/restricted commercial use." actions={<Button size="sm" onClick={() => setCreate({ name: "", task: "base", source: "", license: "", license_url: "" })}>Register model</Button>} />
      <CardBody>
        <Table head={["Model", "Task", "Licence", "Commercial use", "Reviewed", "Active", ""]}>
          {data?.map((m) => {
            const activatable = ["allowed", "restricted"].includes(m.commercial_use) && !!m.license_reviewed_by;
            return (
              <tr key={m.id}>
                <td><p className="font-medium">{m.name}</p><p className="font-mono text-[11px] text-muted-foreground">{m.source}{m.revision ? `@${m.revision}` : ""}</p></td>
                <td>{m.task}</td>
                <td className="text-xs">{m.license_url ? <a className="text-primary" href={m.license_url} target="_blank" rel="noreferrer">{m.license}</a> : m.license}</td>
                <td><Badge tone={CU_TONE[m.commercial_use]}>{titleCase(m.commercial_use)}</Badge></td>
                <td className="text-xs">{m.license_reviewed_by ? `${m.license_reviewed_by} · ${timeAgo(m.license_reviewed_at)}` : "—"}</td>
                <td>{m.is_active ? <CheckCircle2 className="size-4 text-emerald-500" /> : <XCircle className="size-4 text-muted-foreground" />}</td>
                <td className="whitespace-nowrap text-right">
                  <Button size="sm" variant="ghost" onClick={() => setReview({ m, commercial_use: m.commercial_use, license: m.license, reviewer: me?.email ?? "", evidence: "" })}><FileText /> Review</Button>
                  <Button size="sm" variant="ghost" onClick={() => setHist(m.id)}>History</Button>
                  {m.is_active ? <Button size="sm" variant="ghost" onClick={() => patch.mutate({ id: m.id, body: { is_active: false } })}>Deactivate</Button>
                    : <Button size="sm" variant="ghost" disabled={!activatable} title={activatable ? "" : "Requires licence review with allowed/restricted commercial use"} onClick={() => patch.mutate({ id: m.id, body: { is_active: true } })}>Activate</Button>}
                </td>
              </tr>
            );
          })}
        </Table>
      </CardBody>
      <Dialog open={!!review} onOpenChange={(o) => !o && setReview(null)} title={`Licence review — ${review?.m.name ?? ""}`} footer={<Button disabled={!review?.reviewer} loading={patch.isPending} onClick={() => patch.mutate({ id: review!.m.id, body: { commercial_use: review!.commercial_use, license: review!.license, license_reviewed_by: review!.reviewer, config: { ...review!.m.config, review_evidence: review!.evidence } } })}>Record review</Button>}>
        {review && <div className="space-y-3">
          <Field label="Licence"><Input value={review.license} onChange={(e) => setReview({ ...review, license: e.target.value })} /></Field>
          <Field label="Commercial-use status"><Select value={review.commercial_use} onChange={(e) => setReview({ ...review, commercial_use: e.target.value })} options={["allowed", "restricted", "prohibited", "review_required"]} /></Field>
          <Field label="Reviewed by"><Input value={review.reviewer} onChange={(e) => setReview({ ...review, reviewer: e.target.value })} /></Field>
          <Field label="Evidence / notes"><Textarea value={review.evidence} onChange={(e) => setReview({ ...review, evidence: e.target.value })} placeholder="Licence text reviewed on …, restrictions …" /></Field>
        </div>}
      </Dialog>
      <Dialog open={!!create} onOpenChange={(o) => !o && setCreate(null)} title="Register model weights" footer={<Button disabled={!create?.name || !create?.source || !create?.license} loading={add.isPending} onClick={() => add.mutate(undefined)}>Register</Button>}>
        {create && <div className="space-y-3">
          <Field label="Name"><Input value={create.name} onChange={(e) => setCreate({ ...create, name: e.target.value })} /></Field>
          <Field label="Task"><Select value={create.task} onChange={(e) => setCreate({ ...create, task: e.target.value })} options={["base", "inpaint", "identity", "garment", "pose", "segmentation", "upscale", "safety", "face_similarity"]} /></Field>
          <Field label="Source (HF repo or path)"><Input value={create.source} onChange={(e) => setCreate({ ...create, source: e.target.value })} /></Field>
          <Field label="Licence"><Input value={create.license} onChange={(e) => setCreate({ ...create, license: e.target.value })} /></Field>
          <Field label="Licence URL"><Input value={create.license_url} onChange={(e) => setCreate({ ...create, license_url: e.target.value })} /></Field>
        </div>}
      </Dialog>
      <Dialog open={!!hist} onOpenChange={(o) => !o && setHist(null)} title="Licence review history">
        {licenses.data?.length ? licenses.data.map((l, i) => <div key={i} className="mb-2 rounded-lg border border-border p-2 text-sm"><p>{l.license_name} · <Badge tone={CU_TONE[l.commercial_use]}>{l.commercial_use}</Badge></p><p className="text-xs text-muted-foreground">{l.reviewed_by} · {timeAgo(l.reviewed_at)}</p>{l.evidence && <p className="text-xs">{l.evidence}</p>}</div>) : <p className="text-sm text-muted-foreground">No reviews recorded.</p>}
      </Dialog>
    </Card>
  );
}

function Logs() {
  const [which, setWhich] = useState("audit");
  const [action, setAction] = useState("");
  const errors = useApi<{ id: string; source: string; message: string; traceback: string | null; context: Record<string, unknown>; created_at: string }[]>(which === "errors" ? "/admin/errors" : null, { limit: 200 });
  const audit = useApi<{ id: string; actor_id: string | null; action: string; target_type: string | null; target_id: string | null; ip_address: string | null; details: Record<string, unknown>; created_at: string }[]>(which === "audit" ? "/admin/audit" : null, { action: action || undefined, limit: 200 });
  const mod = useApi<{ id: string; user_id: string | null; stage: string; verdict: string; reasons: string[]; excerpt: string; created_at: string }[]>(which === "moderation" ? "/admin/moderation" : null, { limit: 200 });
  const exportCsv = async () => downloadBlob(await api.get<Blob>("/admin/audit", { export: true, action: action || undefined }, { blob: true }), "audit.csv");
  return (
    <Card>
      <CardHeader title="Logs" actions={<>
        <Select className="w-40" value={which} onChange={(e) => setWhich(e.target.value)} options={[{ value: "audit", label: "Audit log" }, { value: "errors", label: "Error log" }, { value: "moderation", label: "Moderation events" }]} />
        {which === "audit" && <><Input className="w-40" placeholder="action prefix" value={action} onChange={(e) => setAction(e.target.value)} /><Button size="sm" variant="outline" onClick={exportCsv}><Download /> CSV</Button></>}
      </>} />
      <CardBody>
        {which === "audit" && <Table head={["When", "Action", "Actor", "Target", "IP", "Details"]}>{audit.data?.map((a) => <tr key={a.id}><td className="whitespace-nowrap">{timeAgo(a.created_at)}</td><td className="font-mono text-xs">{a.action}</td><td className="font-mono text-xs">{a.actor_id?.slice(0, 8)}</td><td className="text-xs">{a.target_type} {a.target_id?.slice(0, 8)}</td><td className="text-xs">{a.ip_address}</td><td className="max-w-md truncate font-mono text-[11px]">{JSON.stringify(a.details)}</td></tr>)}</Table>}
        {which === "errors" && <div className="space-y-2">{errors.data?.map((e) => <details key={e.id} className="rounded-lg border border-border p-2 text-sm"><summary className="cursor-pointer"><Badge>{e.source}</Badge> {e.message} <span className="text-xs text-muted-foreground">{timeAgo(e.created_at)}</span></summary><pre className="mt-2 max-h-64 overflow-auto whitespace-pre-wrap text-[11px] text-muted-foreground">{JSON.stringify(e.context)}{"\n"}{e.traceback}</pre></details>)}{!errors.data?.length && which === "errors" && <p className="text-sm text-muted-foreground">No errors.</p>}</div>}
        {which === "moderation" && <Table head={["When", "Stage", "Verdict", "Reasons", "Excerpt"]}>{mod.data?.map((m) => <tr key={m.id}><td>{timeAgo(m.created_at)}</td><td>{m.stage}</td><td><Badge tone={m.verdict === "blocked" ? "danger" : "warning"}>{m.verdict}</Badge></td><td>{m.reasons.join(", ")}</td><td className="max-w-md truncate text-xs">{m.excerpt}</td></tr>)}</Table>}
      </CardBody>
    </Card>
  );
}

function TrustSafety() {
  const [status, setStatus] = useState("open");
  const reports = useApi<{ id: string; reason: string; details: string; status: string; asset_id: string | null; model_id: string | null; resolution: string; created_at: string }[]>("/admin/reports", { status });
  const consents = useApi<Consent[]>("/admin/consents", { verified: false });
  const alerts = useApi<{ type: string; user_id: string; count?: number; email?: string }[]>("/admin/security/alerts", { hours: 24 });
  const [resolve, setResolve] = useState<{ id: string; status: string; resolution: string; remove_asset: boolean; archive_model: boolean } | null>(null);
  const doResolve = useAction(() => api.post(`/admin/reports/${resolve!.id}/resolve`, resolve), { invalidate: ["/admin/reports"], success: "Report resolved", onSuccess: () => setResolve(null) });
  const verify = useAction((v: { id: string; approve: boolean }) => api.post(`/admin/consents/${v.id}/verify`, { approve: v.approve }), { invalidate: ["/admin/consents"], success: "Consent decision recorded" });
  const viewDoc = async (id: string) => {
    const blob = await api.get<Blob>(`/identity/consents/${id}/document`, undefined, { blob: true });
    window.open(URL.createObjectURL(blob), "_blank", "noopener");
  };
  return (
    <div className="space-y-4">
      <Card>
        <CardHeader title={<span className="flex items-center gap-2"><ShieldAlert className="size-4" /> Security alerts (24h)</span>} />
        <CardBody className="space-y-1 text-sm">{alerts.data?.length ? alerts.data.map((a, i) => <div key={i} className="flex justify-between"><span>{titleCase(a.type)}</span><span className="font-mono text-xs">{a.email ?? a.user_id.slice(0, 8)} {a.count ? `×${a.count}` : ""}</span></div>) : <p className="text-muted-foreground">No alerts.</p>}</CardBody>
      </Card>
      <Card>
        <CardHeader title="Consent verification queue" description="Review the signed release before approving real-person likeness use." />
        <CardBody className="space-y-2">
          {!consents.data?.length && <p className="text-sm text-muted-foreground">Nothing pending.</p>}
          {consents.data?.map((c) => (
            <div key={c.id} className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-border p-3 text-sm">
              <div><p className="font-medium">{c.subject_name} {c.subject_is_adult && <Badge tone="success">adult</Badge>}</p><p className="text-xs text-muted-foreground">{c.scope}</p></div>
              <div className="flex gap-1">
                {c.has_document && <Button size="sm" variant="outline" onClick={() => viewDoc(c.id).catch((e) => toast.fromError(e))}>View document</Button>}
                <Button size="sm" onClick={() => verify.mutate({ id: c.id, approve: true })}>Approve</Button>
                <Button size="sm" variant="destructive" onClick={() => verify.mutate({ id: c.id, approve: false })}>Reject</Button>
              </div>
            </div>
          ))}
        </CardBody>
      </Card>
      <Card>
        <CardHeader title="Misuse reports" actions={<Select className="w-32" value={status} onChange={(e) => setStatus(e.target.value)} options={["open", "actioned", "dismissed"]} />} />
        <CardBody className="space-y-2">
          {!reports.data?.length && <p className="text-sm text-muted-foreground">No reports.</p>}
          {reports.data?.map((r) => (
            <div key={r.id} className="flex items-center justify-between rounded-lg border border-border p-3 text-sm">
              <div><p><Badge tone="danger">{titleCase(r.reason)}</Badge> {r.details}</p><p className="text-xs text-muted-foreground">{r.asset_id && `asset ${r.asset_id.slice(0, 8)}`} {r.model_id && `model ${r.model_id.slice(0, 8)}`} · {timeAgo(r.created_at)} {r.resolution && `· ${r.resolution}`}</p></div>
              {r.status === "open" && <Button size="sm" onClick={() => setResolve({ id: r.id, status: "actioned", resolution: "", remove_asset: !!r.asset_id, archive_model: false })}>Resolve</Button>}
            </div>
          ))}
        </CardBody>
      </Card>
      <Dialog open={!!resolve} onOpenChange={(o) => !o && setResolve(null)} title="Resolve report" footer={<Button disabled={(resolve?.resolution.length ?? 0) < 3} loading={doResolve.isPending} onClick={() => doResolve.mutate(undefined)}>Resolve</Button>}>
        {resolve && <div className="space-y-3">
          <Field label="Outcome"><Select value={resolve.status} onChange={(e) => setResolve({ ...resolve, status: e.target.value })} options={["actioned", "dismissed"]} /></Field>
          <Field label="Resolution note"><Textarea value={resolve.resolution} onChange={(e) => setResolve({ ...resolve, resolution: e.target.value })} /></Field>
          <Checkbox checked={resolve.remove_asset} onChange={(v) => setResolve({ ...resolve, remove_asset: v })} label="Remove the reported asset" />
          <Checkbox checked={resolve.archive_model} onChange={(v) => setResolve({ ...resolve, archive_model: v })} label="Archive the reported model" />
        </div>}
      </Dialog>
    </div>
  );
}

function Backups() {
  const { data } = useApi<{ id: string; kind: string; status: string; location: string | null; size_bytes: number | null; notes: string; created_at: string }[]>("/admin/backups", undefined, { refetchInterval: 10_000 });
  const [kind, setKind] = useState("database");
  const run = useAction(() => api.post("/admin/backups", { kind, notes: "manual" }), { invalidate: ["/admin/backups"], success: "Backup requested" });
  return (
    <Card>
      <CardHeader title="Backups" description="Encrypted database dumps stored in object storage. Restore procedure: scripts/restore.sh (see deployment docs)." actions={<><Select className="w-32" value={kind} onChange={(e) => setKind(e.target.value)} options={["database", "storage", "full"]} /><Button size="sm" loading={run.isPending} onClick={() => run.mutate(undefined)}>Run backup</Button></>} />
      <CardBody>
        <Table head={["Requested", "Kind", "Status", "Location", "Size", "Notes"]}>
          {data?.map((b) => <tr key={b.id}><td>{timeAgo(b.created_at)}</td><td>{b.kind}</td><td><StatusBadge status={b.status} /></td><td className="font-mono text-xs">{b.location ?? "—"}</td><td>{b.size_bytes ? formatBytes(b.size_bytes) : "—"}</td><td className={cn("max-w-sm truncate text-xs", b.status === "failed" && "text-red-500")}>{b.notes}</td></tr>)}
        </Table>
      </CardBody>
    </Card>
  );
}

export default function AdminPage() {
  const user = useApp((s) => s.user);
  const all = [
    { value: "overview", label: "Overview", perm: "admin:jobs", el: <Overview /> },
    { value: "users", label: "Users", perm: "admin:users", el: <Users /> },
    { value: "roles", label: "Roles", perm: "admin:users", el: <Roles /> },
    { value: "orgs", label: "Organisations & quotas", perm: "admin:users", el: <Orgs /> },
    { value: "billing", label: "Billing & usage", perm: "admin:users", el: <Billing /> },
    { value: "jobs", label: "Jobs & queue", perm: "admin:jobs", el: <Jobs /> },
    { value: "workers", label: "GPU workers", perm: "admin:system", el: <Workers /> },
    { value: "system", label: "Storage & config", perm: "admin:system", el: <StorageConfig /> },
    { value: "ai", label: "AI models", perm: "admin:ai_models", el: <AIModels /> },
    { value: "logs", label: "Logs", perm: "admin:audit", el: <Logs /> },
    { value: "trust", label: "Trust & safety", perm: "admin:audit", el: <TrustSafety /> },
    { value: "backups", label: "Backups", perm: "admin:system", el: <Backups /> },
  ];
  const tabs = all.filter((t) => hasPermission(user, t.perm) || (t.value === "trust" && hasPermission(user, "consent:verify")));
  const [tab, setTab] = useState(tabs[0]?.value ?? "overview");
  useEffect(() => { if (tabs.length && !tabs.some((t) => t.value === tab)) setTab(tabs[0].value); }, [tabs, tab]);
  if (!isAdmin(user)) return <EmptyState title="Administrator access required" description="Your account does not have platform administration permissions." />;
  return (
    <div className="space-y-6">
      <PageHeader title="Enterprise Administration" description="Platform-wide management. Every administrative action is written to the audit log." />
      <Tabs value={tab} onValueChange={setTab} tabs={tabs.map((t) => ({ value: t.value, label: t.label }))}>
        {tabs.map((t) => <TabPanel key={t.value} value={t.value}>{t.el}</TabPanel>)}
      </Tabs>
    </div>
  );
}
