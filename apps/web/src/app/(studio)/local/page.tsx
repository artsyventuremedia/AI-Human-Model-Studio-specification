"use client";

import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Cpu, FolderOpen, HardDrive, Play, Square } from "lucide-react";
import { useEffect, useState } from "react";
import { Badge, Button, Card, CardBody, CardHeader, Checkbox, EmptyState, Field, Input, PageHeader, Spinner } from "@/components/ui/primitives";
import { api, errorMessage } from "@/lib/api";
import { desktop, isDesktop, type GpuReport } from "@/lib/desktop";
import { toast, useAction } from "@/lib/hooks";
import { formatBytes } from "@/lib/image-tools";
import { useApp } from "@/lib/store";

const POOLS = ["image", "edit", "training", "cpu"];

export default function LocalGpuPage() {
  const qc = useQueryClient();
  const s = useApp();
  const [ready, setReady] = useState(false);
  useEffect(() => setReady(isDesktop()), []);
  const creds = useQuery({ queryKey: ["desktop:creds"], queryFn: desktop.getDeviceCredentials, enabled: ready });
  const gpus = useQuery<GpuReport>({ queryKey: ["desktop:gpus"], queryFn: desktop.detectGpus, enabled: ready });
  const status = useQuery({ queryKey: ["desktop:agent"], queryFn: desktop.agentStatus, enabled: ready, refetchInterval: 3000 });
  const models = useQuery({ queryKey: ["desktop:models"], queryFn: desktop.listLocalModels, enabled: ready });
  const cached = useQuery({ queryKey: ["desktop:cache"], queryFn: desktop.listCachedAssets, enabled: ready });
  const info = useQuery({ queryKey: ["desktop:info"], queryFn: desktop.appInfo, enabled: ready });
  const [name, setName] = useState("My workstation");
  const [pools, setPools] = useState<string[]>(["image", "edit", "cpu"]);

  const register = useAction(async () => {
    const report = gpus.data;
    const d = await api.post<{ id: string; device_secret: string }>("/devices", {
      name, platform: "windows", app_version: info.data?.version ?? "", agent_enabled: true,
      gpus: (report?.gpus ?? []).map((g) => ({ name: g.name, mem_total: g.vram_mb, driver: g.driver, cuda: g.cuda })),
    });
    await desktop.storeDeviceCredentials({ deviceId: d.id, deviceSecret: d.device_secret, apiUrl: s.apiUrl });
    return d;
  }, { success: "Device registered — credentials stored in the OS vault", onSuccess: (d) => { s.setTargetDevice(d.id); qc.invalidateQueries({ queryKey: ["desktop:creds"] }); } });

  const run = async (fn: () => Promise<unknown>, ok: string, key: string) => {
    try { await fn(); toast.success(ok); } catch (e) { toast.error("Desktop action failed", errorMessage(e)); }
    qc.invalidateQueries({ queryKey: [key] });
  };

  if (!ready) return <EmptyState icon={<Cpu />} title="Desktop app required" description="Local GPU execution, local model management and offline assets are available in the Windows desktop app." />;
  const registered = !!creds.data?.hasSecret;
  return (
    <div className="space-y-6">
      <PageHeader title="Local GPU & Offline" description="Run generation jobs on this workstation's GPU through the local agent. The agent pulls jobs over HTTPS — nothing on this machine is exposed to the network." />
      <div className="grid gap-6 lg:grid-cols-2">
        <Card>
          <CardHeader title={<span className="flex items-center gap-2"><Cpu className="size-4" /> Hardware</span>} actions={<Button size="sm" variant="ghost" onClick={() => gpus.refetch()}>Re-detect</Button>} />
          <CardBody className="space-y-2 text-sm">
            {gpus.isLoading && <Spinner />}
            {gpus.error && <p className="text-red-500">{errorMessage(gpus.error)}</p>}
            {gpus.data && !gpus.data.gpus.length && <p className="text-amber-500">No supported GPU detected. Local generation is unavailable; jobs will run on cloud/private workers in Auto mode.</p>}
            {gpus.data?.gpus.map((g, i) => (
              <div key={i} className="flex items-center justify-between rounded-lg border border-border p-2">
                <span>{g.name}</span>
                <span className="flex gap-1"><Badge>{g.vram_mb ? formatBytes(g.vram_mb * 1024 * 1024) : "? VRAM"}</Badge>{g.cuda ? <Badge tone="success">CUDA</Badge> : <Badge tone="warning">no CUDA</Badge>}{g.driver && <Badge>{g.driver}</Badge>}</span>
              </div>
            ))}
            {gpus.data?.system_memory_mb && <p className="text-xs text-muted-foreground">System RAM {formatBytes(gpus.data.system_memory_mb * 1024 * 1024)} · source {gpus.data.source}</p>}
          </CardBody>
        </Card>
        <Card>
          <CardHeader title="This device" description={registered ? `Registered as ${creds.data?.deviceId}` : "Register to allow the local agent to claim your organisation's jobs."} />
          <CardBody className="space-y-3">
            {!registered ? (
              <>
                <Field label="Device name"><Input value={name} onChange={(e) => setName(e.target.value)} /></Field>
                <Button loading={register.isPending} onClick={() => register.mutate(undefined)}>Register this device</Button>
              </>
            ) : (
              <>
                <div className="flex items-center gap-2 text-sm">Agent: {status.data?.running ? <Badge tone="success">running</Badge> : <Badge>stopped</Badge>} {status.data?.status && <Badge tone={status.data.status === "online" ? "success" : "warning"}>{status.data.status}</Badge>}</div>
                {status.data?.detail && <p className="text-xs text-amber-500">{status.data.detail}</p>}
                <Field label="Pools to serve"><div className="flex flex-wrap gap-3">{POOLS.map((p) => <Checkbox key={p} label={p} checked={pools.includes(p)} onChange={(c) => setPools(c ? [...pools, p] : pools.filter((x) => x !== p))} />)}</div></Field>
                <div className="flex gap-2">
                  {status.data?.running
                    ? <Button variant="outline" onClick={() => run(desktop.agentStop, "Agent stopped", "desktop:agent")}><Square /> Stop agent</Button>
                    : <Button disabled={!pools.length} onClick={() => run(() => desktop.agentStart(s.apiUrl, pools), "Agent started", "desktop:agent")}><Play /> Start agent</Button>}
                  <Button variant="ghost" onClick={() => { s.setExecutionMode("local"); s.setTargetDevice(creds.data!.deviceId); toast.info("Execution mode set to Local", "New jobs will target this device."); }}>Use for my jobs</Button>
                  <Button variant="ghost" onClick={() => run(desktop.clearDeviceCredentials, "Credentials removed", "desktop:creds")}>Forget</Button>
                </div>
              </>
            )}
          </CardBody>
        </Card>
      </div>
      <Card>
        <CardHeader title="Local AI models" description="Only weights with allowed/restricted commercial-use status can be installed (enforced by the agent's licence gate)." />
        <CardBody className="space-y-2">
          {models.error && <p className="text-sm text-red-500">{errorMessage(models.error)}</p>}
          {models.data?.map((m) => (
            <div key={m.name} className="flex items-center justify-between rounded-lg border border-border p-2 text-sm">
              <div><p className="font-medium">{m.name}</p><p className="text-xs text-muted-foreground">{m.task} · {m.size_bytes ? formatBytes(m.size_bytes) : "size unknown"}</p></div>
              <div className="flex items-center gap-2">
                <Badge tone={m.commercial_use === "allowed" ? "success" : m.commercial_use === "prohibited" ? "danger" : "warning"}>{m.commercial_use}</Badge>
                {m.installed
                  ? <Button size="sm" variant="ghost" onClick={() => run(() => desktop.removeLocalModel(m.name), "Model removed", "desktop:models")}>Remove</Button>
                  : <Button size="sm" disabled={!["allowed", "restricted"].includes(m.commercial_use)} onClick={() => run(() => desktop.installLocalModel(m.name), "Install started", "desktop:models")}>Install</Button>}
              </div>
            </div>
          ))}
        </CardBody>
      </Card>
      <Card>
        <CardHeader title={<span className="flex items-center gap-2"><HardDrive className="size-4" /> Offline assets</span>} description="Assets you marked “Make available offline” in the gallery." />
        <CardBody className="space-y-1">
          {!cached.data?.length && <p className="text-sm text-muted-foreground">No cached assets.</p>}
          {cached.data?.map((c) => (
            <div key={c.assetId} className="flex items-center justify-between rounded-lg p-2 text-sm hover:bg-muted">
              <span className="truncate font-mono text-xs">{c.path}</span>
              <span className="flex items-center gap-2"><span className="text-xs text-muted-foreground">{formatBytes(c.size_bytes)}</span><Button size="sm" variant="ghost" onClick={() => run(() => desktop.openPath(c.path), "Opened", "desktop:cache")}><FolderOpen /></Button></span>
            </div>
          ))}
        </CardBody>
      </Card>
    </div>
  );
}
