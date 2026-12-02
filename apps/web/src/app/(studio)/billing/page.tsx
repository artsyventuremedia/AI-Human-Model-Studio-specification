"use client";

import { Check, Coins, CreditCard, HardDrive } from "lucide-react";
import { useEffect, useMemo, useState } from "react";
import { Badge, Button, Card, CardBody, CardHeader, PageHeader, Select, Spinner, Stat } from "@/components/ui/primitives";
import { api } from "@/lib/api";
import { toast, useAction, useApi } from "@/lib/hooks";
import { formatBytes } from "@/lib/image-tools";
import { cn, timeAgo, titleCase } from "@/lib/utils";

interface Plan { id: string; name: string; monthly_cents: number | null; annual_cents: number | null; features: string[]; limits_daily_units: number | null; limits_storage_mb: number | null; limits_monthly_credits: number }
interface Summary {
  plan: string; credit_balance: number; can_manage: boolean; storage_bytes: number; storage_quota_mb: number | null;
  subscription: { plan: string; billing_cycle: string; status: string; current_period_end: string | null; monthly_credits: number } | null;
  usage_this_month: { kind: string; units: number; credits: number; gpu_seconds: number }[];
  provider?: "manual" | "stripe"; has_billing_account?: boolean;
}
interface CheckoutResponse { transaction_id: string; status: string; message?: string; checkout_url?: string }

/** Stripe-hosted checkout/portal: card data never touches this app. */
function goToStripe(url: string) {
  if (!/^https:\/\/(checkout|billing)\.stripe\.com\//.test(url)) throw new Error("Unexpected payment URL");
  window.location.assign(url);
}
interface Tx { id: string; kind: string; description: string; amount_cents: number; currency: string; credits: number; status: string; created_at: string }

const money = (c: number | null) => (c === null ? "Contact sales" : `$${(c / 100).toLocaleString(undefined, { minimumFractionDigits: 0 })}`);

function UsageChart({ rows }: { rows: { day: string; kind: string; units: number }[] }) {
  const days = useMemo(() => {
    const m = new Map<string, number>();
    for (const r of rows) m.set(r.day, (m.get(r.day) ?? 0) + r.units);
    return Array.from(m.entries());
  }, [rows]);
  const max = Math.max(1, ...days.map(([, v]) => v));
  if (!days.length) return <p className="text-sm text-muted-foreground">No usage in this period.</p>;
  const w = 640, h = 160, bw = w / days.length;
  return (
    <svg viewBox={`0 0 ${w} ${h + 20}`} className="w-full" role="img" aria-label="Daily usage">
      {days.map(([d, v], i) => (
        <g key={d}>
          <rect x={i * bw + 2} y={h - (v / max) * h} width={Math.max(2, bw - 4)} height={(v / max) * h} rx={3} className="fill-fuchsia-500/70"><title>{`${d}: ${v} units`}</title></rect>
          {(i === 0 || i === days.length - 1) && <text x={i * bw + bw / 2} y={h + 15} textAnchor="middle" className="fill-current text-[10px] text-muted-foreground">{d.slice(5)}</text>}
        </g>
      ))}
    </svg>
  );
}

export default function BillingPage() {
  const { data: plans } = useApi<(Plan | { credit_packs: Record<string, { credits: number; price_cents: number }> })[]>("/billing/plans");
  const { data: s, isLoading } = useApi<Summary>("/billing/summary");
  const [days, setDays] = useState("30");
  const { data: usage } = useApi<{ day: string; kind: string; units: number; gpu_seconds: number }[]>("/billing/usage", { days });
  const { data: txs } = useApi<Tx[]>("/billing/transactions");
  const [cycle, setCycle] = useState<"monthly" | "annual">("monthly");
  const subscribe = useAction((plan: string) => api.post<CheckoutResponse>("/billing/subscribe", { plan, billing_cycle: cycle }), {
    invalidate: ["/billing"],
    onSuccess: (r) => (r.checkout_url ? goToStripe(r.checkout_url) : toast.info("Invoice created", r.message ?? "")),
  });
  const credits = useAction((pack: string) => api.post<CheckoutResponse>("/billing/credits", { pack }), {
    invalidate: ["/billing"],
    onSuccess: (r) => (r.checkout_url ? goToStripe(r.checkout_url) : toast.info("Credit purchase pending", "Credits are added when payment is confirmed.")),
  });
  const portal = useAction(() => api.post<{ url: string }>("/billing/portal"), { onSuccess: (r) => goToStripe(r.url) });
  // Returning from Stripe Checkout: payment is confirmed by the signed webhook, which may land a few seconds later.
  useEffect(() => {
    const q = new URLSearchParams(window.location.search).get("checkout");
    if (q === "success") toast.success("Payment received", "Your plan or credits update as soon as Stripe confirms the payment.");
    if (q === "cancelled") toast.info("Checkout cancelled", "No charge was made.");
    if (q) window.history.replaceState(null, "", window.location.pathname);
  }, []);
  if (isLoading || !s) return <Spinner />;
  const editions = (plans ?? []).filter((p): p is Plan => "id" in p);
  const packs = (plans ?? []).find((p): p is { credit_packs: Record<string, { credits: number; price_cents: number }> } => "credit_packs" in p)?.credit_packs ?? {};
  return (
    <div className="space-y-6">
      <PageHeader title="Billing & usage" description="Subscriptions, credits, GPU metering and billing history for the active organisation." />
      <div className="grid grid-cols-2 gap-3 md:grid-cols-4">
        <Stat label="Plan" value={titleCase(s.plan)} icon={<CreditCard />} hint={s.subscription ? `${s.subscription.billing_cycle} · renews ${s.subscription.current_period_end ? new Date(s.subscription.current_period_end).toLocaleDateString() : "—"}` : undefined} />
        <Stat label="Credits" value={s.credit_balance.toLocaleString()} icon={<Coins />} />
        <Stat label="Storage" value={formatBytes(s.storage_bytes)} icon={<HardDrive />} hint={s.storage_quota_mb ? `of ${formatBytes(s.storage_quota_mb * 1024 * 1024)}` : "unlimited"} />
        <Stat label="GPU seconds (month)" value={s.usage_this_month.reduce((a, u) => a + u.gpu_seconds, 0).toFixed(0)} />
      </div>
      {!s.can_manage && <p className="rounded-lg bg-muted p-3 text-sm text-muted-foreground">Only organisation owners/admins can change plans or buy credits.</p>}
      {s.provider === "stripe" && s.can_manage && (
        <div className="flex items-center justify-between rounded-lg border p-3 text-sm">
          <span className="text-muted-foreground">Payments are processed securely by Stripe. Update your card, download invoices or cancel in the billing portal.</span>
          <Button variant="outline" disabled={!s.has_billing_account || portal.isPending} loading={portal.isPending} onClick={() => portal.mutate(undefined)}>Manage billing</Button>
        </div>
      )}
      <Card>
        <CardHeader title="Editions" actions={<Select value={cycle} onChange={(e) => setCycle(e.target.value as typeof cycle)} options={[{ value: "monthly", label: "Monthly" }, { value: "annual", label: "Annual" }]} />} />
        <CardBody className="grid gap-4 md:grid-cols-2 xl:grid-cols-4">
          {editions.map((p) => (
            <div key={p.id} className={cn("flex flex-col rounded-xl border p-4", s.plan === p.id ? "border-primary" : "border-border")}>
              <div className="flex items-center justify-between"><p className="font-semibold">{p.name}</p>{s.plan === p.id && <Badge tone="primary">Current</Badge>}</div>
              <p className="mt-2 text-2xl font-semibold">{money(cycle === "monthly" ? p.monthly_cents : p.annual_cents)}<span className="text-sm font-normal text-muted-foreground">{p.monthly_cents !== null && (cycle === "monthly" ? "/mo" : "/yr")}</span></p>
              <p className="text-xs text-muted-foreground">{p.limits_monthly_credits.toLocaleString()} credits/month · {p.limits_daily_units ?? "unlimited"} units/day</p>
              <ul className="my-3 flex-1 space-y-1 text-sm">{p.features.map((f) => <li key={f} className="flex gap-2"><Check className="mt-0.5 size-4 shrink-0 text-emerald-500" />{f}</li>)}</ul>
              <Button variant={s.plan === p.id ? "outline" : "default"} disabled={!s.can_manage || subscribe.isPending} onClick={() => subscribe.mutate(p.id)}>{p.monthly_cents === null ? "Request enterprise" : s.plan === p.id ? "Renew / change cycle" : "Choose plan"}</Button>
            </div>
          ))}
        </CardBody>
      </Card>
      <div className="grid gap-6 lg:grid-cols-2">
        <Card>
          <CardHeader title="Buy credits" description="1 credit ≈ 1 image or edit; identity LoRA training 50." />
          <CardBody className="grid grid-cols-3 gap-3">
            {Object.entries(packs).map(([k, v]) => (
              <button key={k} disabled={!s.can_manage} onClick={() => credits.mutate(k)} className="rounded-xl border border-border p-3 text-left hover:border-primary disabled:opacity-50">
                <p className="text-lg font-semibold">{v.credits.toLocaleString()}</p><p className="text-sm text-muted-foreground">{money(v.price_cents)}</p>
              </button>
            ))}
          </CardBody>
        </Card>
        <Card>
          <CardHeader title="This month by type" />
          <CardBody className="space-y-1 text-sm">
            {!s.usage_this_month.length && <p className="text-muted-foreground">No usage yet.</p>}
            {s.usage_this_month.map((u) => <div key={u.kind} className="flex justify-between"><span>{titleCase(u.kind)}</span><span className="tabular-nums text-muted-foreground">{u.units} units · {u.credits} credits · {u.gpu_seconds.toFixed(0)} GPU-s</span></div>)}
          </CardBody>
        </Card>
      </div>
      <Card>
        <CardHeader title="Usage analytics" actions={<Select value={days} onChange={(e) => setDays(e.target.value)} options={[{ value: "7", label: "7 days" }, { value: "30", label: "30 days" }, { value: "90", label: "90 days" }]} />} />
        <CardBody><UsageChart rows={usage ?? []} /></CardBody>
      </Card>
      <Card>
        <CardHeader title="Billing history" />
        <CardBody className="overflow-x-auto">
          <table className="w-full text-sm">
            <thead className="text-left text-xs uppercase text-muted-foreground"><tr><th className="py-2">Date</th><th>Type</th><th>Description</th><th className="text-right">Credits</th><th className="text-right">Amount</th><th>Status</th></tr></thead>
            <tbody>{txs?.map((t) => (
              <tr key={t.id} className="border-t border-border"><td className="py-2">{timeAgo(t.created_at)}</td><td>{titleCase(t.kind)}</td><td>{t.description}</td>
                <td className={cn("text-right tabular-nums", t.credits < 0 ? "text-red-500" : t.credits > 0 ? "text-emerald-500" : "")}>{t.credits || "—"}</td>
                <td className="text-right tabular-nums">{t.amount_cents ? money(t.amount_cents) : "—"}</td>
                <td><Badge tone={t.status === "completed" ? "success" : "warning"}>{t.status}</Badge></td></tr>
            ))}</tbody>
          </table>
        </CardBody>
      </Card>
    </div>
  );
}
