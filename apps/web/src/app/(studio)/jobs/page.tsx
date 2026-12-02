"use client";

import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { useState } from "react";
import { JobCard, JobResults } from "@/components/studio";
import { Button, Card, CardBody, CardHeader, PageHeader, Select } from "@/components/ui/primitives";
import { api } from "@/lib/api";
import { useAction, useApi, useJob } from "@/lib/hooks";
import type { Job } from "@/lib/types";

function JobDetail({ id }: { id: string }) {
  const { data: job } = useJob(id);
  const regenerate = useAction(() => api.post<Job>(`/generation/regenerate/${id}`), { success: "Regenerating with a new seed", invalidate: ["/generation/jobs"] });
  return (
    <Card>
      <CardHeader title="Job details" description={id} actions={job && ["succeeded", "failed"].includes(job.status) ? <Button size="sm" variant="outline" loading={regenerate.isPending} onClick={() => regenerate.mutate(undefined)}>Regenerate</Button> : undefined} />
      <CardBody className="space-y-4">
        <JobResults jobId={id} />
        {job?.parameters && (
          <div className="space-y-2 text-sm">
            <p><span className="text-muted-foreground">Prompt:</span> {job.parameters.prompt || "—"}</p>
            <p className="text-xs text-muted-foreground">
              {job.parameters.width}×{job.parameters.height} · {job.parameters.steps} steps · CFG {job.parameters.guidance_scale} · seed {job.parameters.seed ?? "random"} · attempts {job.attempts}
            </p>
          </div>
        )}
      </CardBody>
    </Card>
  );
}

export default function JobsPage() {
  const params = useSearchParams();
  const id = params.get("id");
  const [status, setStatus] = useState("");
  const { data } = useApi<Job[]>("/generation/jobs", { status: status || undefined, limit: 100 }, { refetchInterval: 5000 });
  return (
    <div className="space-y-6">
      <PageHeader title="Generation jobs" description="Every request, its queue state, worker and result. Failed jobs are never hidden." actions={
        <Select value={status} onChange={(e) => setStatus(e.target.value)} placeholder="All statuses" options={["queued", "running", "succeeded", "failed", "cancelled", "blocked"]} />
      } />
      {id && <JobDetail id={id} />}
      <div className="grid gap-2 md:grid-cols-2">
        {data?.map((j) => (
          <Link key={j.id} href={`/jobs?id=${j.id}`}><JobCard job={j} /></Link>
        ))}
      </div>
    </div>
  );
}
