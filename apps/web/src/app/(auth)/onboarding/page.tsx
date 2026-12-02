"use client";

import { Briefcase, Camera, Gem, Megaphone, ShoppingBag, Sparkles, Star } from "lucide-react";
import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import { Button, Card, Switch } from "@/components/ui/primitives";
import { api, errorMessage } from "@/lib/api";
import { useApi } from "@/lib/hooks";
import { useApp } from "@/lib/store";
import type { Category, User } from "@/lib/types";
import { cn } from "@/lib/utils";

const USE_CASES = [
  { id: "creator", label: "Content creator / influencer", icon: Star },
  { id: "photographer", label: "Photographer / studio", icon: Camera },
  { id: "fashion", label: "Fashion brand / designer", icon: Gem },
  { id: "ecommerce", label: "E-commerce catalogue", icon: ShoppingBag },
  { id: "agency", label: "Advertising agency", icon: Megaphone },
  { id: "enterprise", label: "Enterprise / corporate", icon: Briefcase },
];

export default function OnboardingPage() {
  const router = useRouter();
  const { accessToken, hydrated, theme, setTheme, setUser, setAdvancedMode } = useApp();
  const [step, setStep] = useState(0);
  const [useCase, setUseCase] = useState("creator");
  const [category, setCategory] = useState<string>("");
  const [advanced, setAdvanced] = useState(false);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const { data: categories } = useApi<Category[]>(accessToken ? "/categories" : null);

  useEffect(() => {
    if (hydrated && !accessToken) router.replace("/login");
  }, [hydrated, accessToken, router]);

  const finish = async () => {
    setSaving(true);
    try {
      const user = await api.patch<User>("/auth/me/settings", {
        theme,
        advanced_mode: advanced,
        preferences: { onboarding_complete: true, use_case: useCase, first_category: category || null },
      });
      setUser(user);
      setAdvancedMode(advanced);
      router.replace(category ? `/create?category=${category}` : "/dashboard");
    } catch (e) {
      setError(errorMessage(e));
    } finally {
      setSaving(false);
    }
  };

  return (
    <Card className="p-8">
      <div className="mb-6 flex items-center gap-2 text-primary">
        <Sparkles className="size-5" />
        <span className="text-sm font-medium">Step {step + 1} of 3</span>
      </div>
      {step === 0 && (
        <>
          <h1 className="text-xl font-semibold">What will you create?</h1>
          <p className="mb-4 text-sm text-muted-foreground">We tailor defaults and suggestions to your work.</p>
          <div className="grid grid-cols-2 gap-2">
            {USE_CASES.map((u) => (
              <button key={u.id} onClick={() => setUseCase(u.id)} className={cn("flex flex-col items-start gap-2 rounded-xl border p-3 text-left text-sm", useCase === u.id ? "border-primary bg-primary/10" : "border-border hover:bg-muted")}>
                <u.icon className="size-5 text-primary" />
                {u.label}
              </button>
            ))}
          </div>
        </>
      )}
      {step === 1 && (
        <>
          <h1 className="text-xl font-semibold">Your workspace</h1>
          <div className="mt-4 space-y-4">
            <div className="flex items-center justify-between rounded-xl border border-border p-3">
              <div>
                <p className="text-sm font-medium">Dark theme</p>
                <p className="text-xs text-muted-foreground">Recommended for image work</p>
              </div>
              <Switch checked={theme === "dark"} onCheckedChange={(v) => setTheme(v ? "dark" : "light")} />
            </div>
            <div className="flex items-center justify-between rounded-xl border border-border p-3">
              <div>
                <p className="text-sm font-medium">Advanced controls</p>
                <p className="text-xs text-muted-foreground">Show face, body, camera and sampler settings by default</p>
              </div>
              <Switch checked={advanced} onCheckedChange={setAdvanced} />
            </div>
          </div>
        </>
      )}
      {step === 2 && (
        <>
          <h1 className="text-xl font-semibold">Pick a first model category</h1>
          <p className="mb-4 text-sm text-muted-foreground">You can create in any category later.</p>
          <div className="space-y-2">
            {(categories ?? []).filter((c) => c.is_builtin).map((c) => (
              <button key={c.id} onClick={() => setCategory(c.id)} className={cn("w-full rounded-xl border p-3 text-left", category === c.id ? "border-primary bg-primary/10" : "border-border hover:bg-muted")}>
                <p className="text-sm font-medium">{c.name}</p>
                <p className="text-xs text-muted-foreground">{c.description}</p>
              </button>
            ))}
          </div>
        </>
      )}
      {error && <p className="mt-4 text-sm text-red-500">{error}</p>}
      <div className="mt-6 flex justify-between">
        <Button variant="ghost" disabled={step === 0} onClick={() => setStep(step - 1)}>
          Back
        </Button>
        {step < 2 ? (
          <Button onClick={() => setStep(step + 1)}>Continue</Button>
        ) : (
          <Button variant="gradient" loading={saving} onClick={finish}>
            Enter the studio
          </Button>
        )}
      </div>
    </Card>
  );
}
