"use client";

import { useQueryClient } from "@tanstack/react-query";
import { Copy, KeyRound, LaptopMinimal, Plus, ShieldCheck, Trash2, UserPlus } from "lucide-react";
import { useRouter, useSearchParams } from "next/navigation";
import QRCode from "qrcode";
import { useEffect, useState } from "react";
import { StatusBadge } from "@/components/studio";
import { Dialog, TabPanel, Tabs } from "@/components/ui/overlays";
import { Badge, Button, Card, CardBody, CardHeader, Checkbox, Field, Input, PageHeader, Select, Switch } from "@/components/ui/primitives";
import { api } from "@/lib/api";
import { toast, useAction, useApi } from "@/lib/hooks";
import { useApp } from "@/lib/store";
import type { User } from "@/lib/types";
import { passwordProblems, timeAgo, titleCase } from "@/lib/utils";

function Profile() {
  const s = useApp();
  const [name, setName] = useState(s.user?.full_name ?? "");
  const [candidates, setCandidates] = useState(String(s.user?.settings?.default_candidates ?? 4));
  const [apiUrl, setApiUrl] = useState(s.apiUrl);
  const save = useAction(() => api.patch<User>("/auth/me/settings", { full_name: name, theme: s.theme, advanced_mode: s.advancedMode, default_candidates: Number(candidates) }), { success: "Preferences saved", onSuccess: (u) => s.setUser(u) });
  return (
    <div className="grid gap-6 lg:grid-cols-2">
      <Card>
        <CardHeader title="Profile & preferences" />
        <CardBody className="space-y-4">
          <Field label="Full name"><Input value={name} onChange={(e) => setName(e.target.value)} /></Field>
          <Field label="Email"><Input value={s.user?.email ?? ""} disabled /></Field>
          <div className="flex items-center justify-between"><span className="text-sm">Dark theme</span><Switch checked={s.theme === "dark"} onCheckedChange={(v) => s.setTheme(v ? "dark" : "light")} /></div>
          <div className="flex items-center justify-between"><span className="text-sm">Advanced controls by default</span><Switch checked={s.advancedMode} onCheckedChange={s.setAdvancedMode} /></div>
          <Field label="Default candidates per generation"><Select value={candidates} onChange={(e) => setCandidates(e.target.value)} options={["1", "2", "4", "6", "8"]} /></Field>
          <Button loading={save.isPending} onClick={() => save.mutate(undefined)}>Save preferences</Button>
        </CardBody>
      </Card>
      <Card>
        <CardHeader title="Server connection" description="The studio API this app talks to (useful for desktop/private deployments)." />
        <CardBody className="space-y-3">
          <Field label="API base URL"><Input value={apiUrl} onChange={(e) => setApiUrl(e.target.value)} /></Field>
          <Button variant="outline" onClick={() => { s.setApiUrl(apiUrl); toast.success("API URL updated", "Sign in again if the server changed."); }}>Apply</Button>
        </CardBody>
      </Card>
    </div>
  );
}

function Security() {
  const s = useApp();
  const me = useApi<User>("/auth/me");
  const [pw, setPw] = useState({ current_password: "", new_password: "" });
  const [setup, setSetup] = useState<{ secret: string; otpauth_uri: string; qr: string } | null>(null);
  const [code, setCode] = useState("");
  const [disable, setDisable] = useState({ code: "", password: "" });
  const sessions = useApi<{ id: string; user_agent: string; ip_address: string | null; created_at: string; last_used_at: string | null; device_id: string | null }[]>("/auth/sessions");
  const change = useAction(() => api.post("/auth/me/password", pw), { success: "Password changed; other sessions signed out", onSuccess: () => setPw({ current_password: "", new_password: "" }) });
  const start = useAction(() => api.post<{ secret: string; otpauth_uri: string }>("/auth/mfa/setup"), {
    onSuccess: async (r) => setSetup({ ...r, qr: await QRCode.toDataURL(r.otpauth_uri, { margin: 1, width: 220 }) }),
  });
  const enable = useAction(() => api.post("/auth/mfa/enable", { code }), { invalidate: ["/auth/me"], success: "Two-factor authentication enabled", onSuccess: () => { setSetup(null); setCode(""); } });
  const off = useAction(() => api.post("/auth/mfa/disable", disable), { invalidate: ["/auth/me"], success: "Two-factor authentication disabled", onSuccess: () => setDisable({ code: "", password: "" }) });
  const revoke = useAction((id: string) => api.del(`/auth/sessions/${id}`), { invalidate: ["/auth/sessions"], success: "Session revoked" });
  const mfa = me.data?.mfa_enabled ?? s.user?.mfa_enabled;
  const problems = passwordProblems(pw.new_password);
  return (
    <div className="grid gap-6 lg:grid-cols-2">
      <Card>
        <CardHeader title={<span className="flex items-center gap-2"><ShieldCheck className="size-4" /> Two-factor authentication</span>} actions={<Badge tone={mfa ? "success" : "warning"}>{mfa ? "Enabled" : "Off"}</Badge>} />
        <CardBody className="space-y-3">
          {!mfa && !setup && <Button onClick={() => start.mutate(undefined)} loading={start.isPending}>Set up authenticator app</Button>}
          {setup && (
            <div className="space-y-3">
              <img src={setup.qr} alt="Scan with your authenticator app" className="rounded-lg bg-white p-2" />
              <p className="break-all font-mono text-xs text-muted-foreground">{setup.secret}</p>
              <Field label="6-digit code"><Input inputMode="numeric" maxLength={6} value={code} onChange={(e) => setCode(e.target.value.replace(/\D/g, ""))} /></Field>
              <Button disabled={code.length !== 6} loading={enable.isPending} onClick={() => enable.mutate(undefined)}>Verify & enable</Button>
            </div>
          )}
          {mfa && (
            <div className="space-y-2">
              <Field label="Current password"><Input type="password" value={disable.password} onChange={(e) => setDisable({ ...disable, password: e.target.value })} /></Field>
              <Field label="Authenticator code"><Input inputMode="numeric" maxLength={6} value={disable.code} onChange={(e) => setDisable({ ...disable, code: e.target.value.replace(/\D/g, "") })} /></Field>
              <Button variant="destructive" disabled={!disable.password || disable.code.length !== 6} loading={off.isPending} onClick={() => off.mutate(undefined)}>Disable 2FA</Button>
            </div>
          )}
        </CardBody>
      </Card>
      <Card>
        <CardHeader title={<span className="flex items-center gap-2"><KeyRound className="size-4" /> Change password</span>} />
        <CardBody className="space-y-3">
          <Field label="Current password"><Input type="password" value={pw.current_password} onChange={(e) => setPw({ ...pw, current_password: e.target.value })} /></Field>
          <Field label="New password" hint={pw.new_password && problems.length ? `Needs ${problems.join(", ")}` : undefined}><Input type="password" value={pw.new_password} onChange={(e) => setPw({ ...pw, new_password: e.target.value })} /></Field>
          <Button disabled={!pw.current_password || problems.length > 0} loading={change.isPending} onClick={() => change.mutate(undefined)}>Change password</Button>
        </CardBody>
      </Card>
      <Card className="lg:col-span-2">
        <CardHeader title="Active sessions" />
        <CardBody className="space-y-2">
          {sessions.data?.map((x) => (
            <div key={x.id} className="flex items-center justify-between rounded-lg border border-border p-3 text-sm">
              <div><p className="line-clamp-1">{x.user_agent || "Unknown client"}</p><p className="text-xs text-muted-foreground">{x.ip_address ?? "—"} · signed in {timeAgo(x.created_at)}{x.device_id && " · desktop device"}</p></div>
              <Button size="sm" variant="ghost" onClick={() => revoke.mutate(x.id)}>Revoke</Button>
            </div>
          ))}
        </CardBody>
      </Card>
    </div>
  );
}

function Devices() {
  const { data } = useApi<{ id: string; name: string; platform: string; app_version: string; agent_enabled: boolean; revoked: boolean; last_seen_at: string | null; gpus: { name?: string }[] }[]>("/devices");
  const toggle = useAction((v: { id: string; agent_enabled: boolean }) => api.patch(`/devices/${v.id}`, { agent_enabled: v.agent_enabled }), { invalidate: ["/devices"] });
  const revoke = useAction((id: string) => api.del(`/devices/${id}`), { invalidate: ["/devices"], success: "Device revoked" });
  return (
    <Card>
      <CardHeader title={<span className="flex items-center gap-2"><LaptopMinimal className="size-4" /> Registered devices</span>} description="Desktop installations and local GPU agents. Register a device from the desktop app's Local GPU page." />
      <CardBody className="space-y-2">
        {!data?.length && <p className="text-sm text-muted-foreground">No devices registered.</p>}
        {data?.map((d) => (
          <div key={d.id} className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-border p-3 text-sm">
            <div><p className="font-medium">{d.name} {d.revoked && <Badge tone="danger">revoked</Badge>}</p>
              <p className="text-xs text-muted-foreground">{d.platform} {d.app_version} · {d.gpus.map((g) => g.name).filter(Boolean).join(", ") || "no GPU reported"} · seen {timeAgo(d.last_seen_at)}</p></div>
            {!d.revoked && (
              <div className="flex items-center gap-3">
                <label className="flex items-center gap-2 text-xs">Local agent <Switch checked={d.agent_enabled} onCheckedChange={(v) => toggle.mutate({ id: d.id, agent_enabled: v })} /></label>
                <Button size="sm" variant="ghost" onClick={() => confirm("Revoke this device?") && revoke.mutate(d.id)}>Revoke</Button>
              </div>
            )}
          </div>
        ))}
      </CardBody>
    </Card>
  );
}

function ApiKeys() {
  const { data } = useApi<{ id: string; name: string; prefix: string; scopes: string[]; revoked: boolean; created_at: string; last_used_at: string | null }[]>("/api-keys");
  const [name, setName] = useState("");
  const [shown, setShown] = useState<string | null>(null);
  const create = useAction(() => api.post<{ key: string }>("/api-keys", { name, scopes: ["studio"] }), { invalidate: ["/api-keys"], onSuccess: (r) => { setShown(r.key); setName(""); } });
  const revoke = useAction((id: string) => api.del(`/api-keys/${id}`), { invalidate: ["/api-keys"], success: "Key revoked" });
  return (
    <Card>
      <CardHeader title="API keys" description="For automation against the internal API. Keys are scoped to the active organisation and shown only once." />
      <CardBody className="space-y-3">
        <div className="flex gap-2"><Input placeholder="Key name" value={name} onChange={(e) => setName(e.target.value)} /><Button disabled={!name} loading={create.isPending} onClick={() => create.mutate(undefined)}><Plus /> Create</Button></div>
        {data?.map((k) => (
          <div key={k.id} className="flex items-center justify-between rounded-lg border border-border p-3 text-sm">
            <div><p className="font-medium">{k.name} {k.revoked && <Badge tone="danger">revoked</Badge>}</p><p className="font-mono text-xs text-muted-foreground">{k.prefix}… · last used {timeAgo(k.last_used_at)}</p></div>
            {!k.revoked && <Button size="sm" variant="ghost" onClick={() => revoke.mutate(k.id)}><Trash2 /></Button>}
          </div>
        ))}
      </CardBody>
      <Dialog open={!!shown} onOpenChange={(o) => !o && setShown(null)} title="Copy your API key now" description="It will not be shown again.">
        <div className="flex gap-2"><Input readOnly value={shown ?? ""} className="font-mono text-xs" /><Button onClick={() => { navigator.clipboard.writeText(shown ?? ""); toast.success("Copied"); }}><Copy /></Button></div>
      </Dialog>
    </Card>
  );
}

const POLICY_MODES = ["auto", "local", "cloud", "private"];

function Organization() {
  const qc = useQueryClient();
  const router = useRouter();
  const s = useApp();
  const current = useApi<{ id: string; name: string; plan: string; is_personal: boolean; credit_balance: number; role: string; policies: Record<string, unknown>; stats: Record<string, number> }>("/organizations/current");
  const members = useApi<{ id: string; email: string; full_name: string; role: string; team: string | null; mfa_enabled: boolean }[]>("/organizations/current/members");
  const workers = useApi<{ worker_id: string; location: string; pools: string[]; status: string; status_detail: string; gpus: { name?: string; util?: number; mem_used?: number; mem_total?: number }[] }[]>("/organizations/current/workers", undefined, { refetchInterval: 15_000 });
  const [newOrg, setNewOrg] = useState("");
  const [invite, setInvite] = useState({ email: "", role: "member", team: "" });
  const [pol, setPol] = useState<Record<string, unknown>>({});
  useEffect(() => { if (current.data) setPol(current.data.policies); }, [current.data]);
  const isAdmin = ["owner", "admin"].includes(current.data?.role ?? "");
  const refreshMe = async () => s.setUser(await api.get<User>("/auth/me"));
  const create = useAction(() => api.post<{ id: string }>("/organizations", { name: newOrg }), {
    success: "Organisation created", onSuccess: async (o) => { setNewOrg(""); await refreshMe(); s.setOrg(o.id); qc.clear(); router.refresh(); },
  });
  const add = useAction(() => api.post("/organizations/current/members", { ...invite, team: invite.team || null }), { invalidate: ["/organizations/current"], success: "Member added", onSuccess: () => setInvite({ email: "", role: "member", team: "" }) });
  const upd = useAction((v: { id: string; role?: string; team?: string }) => api.patch(`/organizations/current/members/${v.id}`, v), { invalidate: ["/organizations/current/members"], success: "Member updated" });
  const rm = useAction((id: string) => api.del(`/organizations/current/members/${id}`), { invalidate: ["/organizations/current/members"], success: "Member removed" });
  const savePol = useAction(() => api.patch("/organizations/current", { policies: pol }), { invalidate: ["/organizations/current"], success: "Policies saved" });
  const modes = (pol.allowed_execution_modes as string[] | undefined) ?? POLICY_MODES;
  return (
    <div className="space-y-6">
      <div className="grid gap-6 lg:grid-cols-2">
        <Card>
          <CardHeader title={current.data?.name ?? "Organisation"} description={current.data ? `${titleCase(current.data.plan)} · your role: ${current.data.role}${current.data.is_personal ? " · personal studio" : ""}` : undefined} />
          <CardBody className="space-y-3">
            <div className="flex flex-wrap gap-2">{Object.entries(current.data?.stats ?? {}).map(([k, v]) => <Badge key={k}>{v} {k}</Badge>)}<Badge tone="info">{current.data?.credit_balance} credits</Badge></div>
            <Field label="Switch organisation"><Select value={s.orgId ?? ""} onChange={(e) => { s.setOrg(e.target.value); qc.clear(); }} options={(s.user?.organizations ?? []).map((o) => ({ value: o.id, label: `${o.name} (${o.role})` }))} /></Field>
            <div className="flex gap-2"><Input placeholder="New team organisation name" value={newOrg} onChange={(e) => setNewOrg(e.target.value)} /><Button disabled={newOrg.length < 2} loading={create.isPending} onClick={() => create.mutate(undefined)}>Create</Button></div>
          </CardBody>
        </Card>
        <Card>
          <CardHeader title="GPU workers visible to this organisation" />
          <CardBody className="space-y-2">
            {!workers.data?.length && <p className="text-sm text-amber-500">No workers have connected yet.</p>}
            {workers.data?.map((w) => (
              <div key={w.worker_id} className="rounded-lg border border-border p-2 text-sm">
                <div className="flex justify-between"><span className="font-mono text-xs">{w.worker_id}</span><StatusBadge status={w.status === "online" ? "active" : w.status} /></div>
                <p className="text-xs text-muted-foreground">{titleCase(w.location)} · pools: {w.pools.join(", ")} · {w.gpus.map((g) => `${g.name ?? "GPU"} ${g.util ?? "?"}%`).join(", ") || "no GPU telemetry"}</p>
                {w.status_detail && <p className="text-xs text-amber-500">{w.status_detail}</p>}
              </div>
            ))}
          </CardBody>
        </Card>
      </div>
      <Card>
        <CardHeader title="Members & teams" description={current.data?.is_personal ? "Personal studios cannot have members — create a team organisation." : undefined} />
        <CardBody className="space-y-3">
          {isAdmin && !current.data?.is_personal && (
            <div className="flex flex-wrap gap-2">
              <Input className="w-64" placeholder="user@company.com" value={invite.email} onChange={(e) => setInvite({ ...invite, email: e.target.value })} />
              <Select className="w-32" value={invite.role} onChange={(e) => setInvite({ ...invite, role: e.target.value })} options={["admin", "member", "viewer"]} />
              <Input className="w-40" placeholder="Team" value={invite.team} onChange={(e) => setInvite({ ...invite, team: e.target.value })} />
              <Button disabled={!invite.email} loading={add.isPending} onClick={() => add.mutate(undefined)}><UserPlus /> Add member</Button>
            </div>
          )}
          <table className="w-full text-sm">
            <thead className="text-left text-xs uppercase text-muted-foreground"><tr><th className="py-2">Member</th><th>Role</th><th>Team</th><th>MFA</th><th /></tr></thead>
            <tbody>{members.data?.map((m) => (
              <tr key={m.id} className="border-t border-border">
                <td className="py-2"><p>{m.full_name || m.email}</p><p className="text-xs text-muted-foreground">{m.email}</p></td>
                <td>{isAdmin ? <Select className="h-8 w-28" value={m.role} onChange={(e) => upd.mutate({ id: m.id, role: e.target.value })} options={["owner", "admin", "member", "viewer"]} /> : m.role}</td>
                <td>{isAdmin ? <Input className="h-8 w-32" defaultValue={m.team ?? ""} onBlur={(e) => e.target.value !== (m.team ?? "") && upd.mutate({ id: m.id, team: e.target.value })} /> : m.team}</td>
                <td>{m.mfa_enabled ? <Badge tone="success">on</Badge> : <Badge>off</Badge>}</td>
                <td className="text-right">{isAdmin && m.role !== "owner" && <Button size="sm" variant="ghost" onClick={() => rm.mutate(m.id)}>Remove</Button>}</td>
              </tr>
            ))}</tbody>
          </table>
        </CardBody>
      </Card>
      {isAdmin && (
        <Card>
          <CardHeader title="Organisation policies" actions={<Button size="sm" loading={savePol.isPending} onClick={() => savePol.mutate(undefined)}>Save policies</Button>} />
          <CardBody className="grid gap-4 md:grid-cols-2">
            <Field label="Allowed execution modes"><div className="flex flex-wrap gap-3">{POLICY_MODES.map((m) => <Checkbox key={m} label={titleCase(m)} checked={modes.includes(m)} onChange={(c) => setPol({ ...pol, allowed_execution_modes: c ? [...modes, m] : modes.filter((x) => x !== m) })} />)}</div></Field>
            <Field label="Default execution mode"><Select value={String(pol.default_execution_mode ?? "auto")} onChange={(e) => setPol({ ...pol, default_execution_mode: e.target.value })} options={modes} /></Field>
            <Field label="Daily generation quota per member (units)"><Input type="number" value={String(pol.daily_generation_quota ?? "")} onChange={(e) => setPol({ ...pol, daily_generation_quota: e.target.value ? Number(e.target.value) : undefined })} placeholder="plan default" /></Field>
            <Field label="Retention for deleted assets (days)"><Input type="number" value={String(pol.retention_days ?? "")} onChange={(e) => setPol({ ...pol, retention_days: e.target.value ? Number(e.target.value) : undefined })} placeholder="30" /></Field>
            <div className="flex items-center justify-between"><span className="text-sm">Require MFA for all members</span><Switch checked={!!pol.require_mfa} onCheckedChange={(v) => setPol({ ...pol, require_mfa: v })} /></div>
          </CardBody>
        </Card>
      )}
    </div>
  );
}

export default function SettingsPage() {
  const params = useSearchParams();
  const [tab, setTab] = useState(params.get("tab") ?? "profile");
  return (
    <div className="space-y-6">
      <PageHeader title="Settings" />
      <Tabs value={tab} onValueChange={setTab} tabs={[{ value: "profile", label: "Profile" }, { value: "security", label: "Security" }, { value: "devices", label: "Devices" }, { value: "api", label: "API keys" }, { value: "organization", label: "Organisation" }]}>
        <TabPanel value="profile"><Profile /></TabPanel>
        <TabPanel value="security"><Security /></TabPanel>
        <TabPanel value="devices"><Devices /></TabPanel>
        <TabPanel value="api"><ApiKeys /></TabPanel>
        <TabPanel value="organization"><Organization /></TabPanel>
      </Tabs>
    </div>
  );
}
