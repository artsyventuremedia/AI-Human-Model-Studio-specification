"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { Button, Card, Checkbox, Field, Input } from "@/components/ui/primitives";
import { api, errorMessage } from "@/lib/api";
import { useApp } from "@/lib/store";
import type { AuthResponse } from "@/lib/types";
import { passwordProblems } from "@/lib/utils";

export default function RegisterPage() {
  const router = useRouter();
  const setSession = useApp((s) => s.setSession);
  const [form, setForm] = useState({ full_name: "", email: "", password: "" });
  const [accept, setAccept] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);
  const problems = passwordProblems(form.password);

  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    setLoading(true);
    try {
      const res = await api.post<AuthResponse>("/auth/register", { ...form, accept_terms: accept }, { anonymous: true });
      setSession({ accessToken: res.access_token, refreshToken: res.refresh_token, user: res.user });
      router.replace("/onboarding");
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setLoading(false);
    }
  };

  return (
    <Card className="p-8">
      <h1 className="text-xl font-semibold">Create your studio</h1>
      <p className="mb-6 text-sm text-muted-foreground">Includes a personal workspace with starter credits.</p>
      <form onSubmit={submit} className="space-y-4">
        <Field label="Full name">
          <Input value={form.full_name} onChange={(e) => setForm({ ...form, full_name: e.target.value })} />
        </Field>
        <Field label="Email">
          <Input type="email" required value={form.email} onChange={(e) => setForm({ ...form, email: e.target.value })} />
        </Field>
        <Field label="Password" hint={form.password && problems.length ? `Needs ${problems.join(", ")}` : "Strong password ✓"}>
          <Input type="password" autoComplete="new-password" required value={form.password} onChange={(e) => setForm({ ...form, password: e.target.value })} />
        </Field>
        <div className="space-y-2 rounded-lg border border-border bg-muted/40 p-3 text-xs text-muted-foreground">
          <p className="font-medium text-foreground">Responsible-use terms</p>
          <ul className="list-disc space-y-1 pl-4">
            <li>Create only fictional adult models (21+ appearance). Content involving minors is prohibited.</li>
            <li>No nudity, sexual or intimate imagery, and no non-consensual content.</li>
            <li>No impersonation of real people. Real-person likeness references require documented, verified consent.</li>
            <li>Disclose AI-generated content and paid partnerships; no deceptive endorsements.</li>
            <li>Outputs carry AI-generation labels; misuse may lead to suspension.</li>
          </ul>
        </div>
        <Checkbox checked={accept} onChange={setAccept} label="I accept the responsible-use terms" />
        {error && <p className="rounded-lg bg-red-500/10 p-2 text-sm text-red-500">{error}</p>}
        <Button type="submit" variant="gradient" className="w-full" loading={loading} disabled={!accept || problems.length > 0}>
          Create account
        </Button>
      </form>
      <p className="mt-6 text-center text-sm text-muted-foreground">
        Already have an account?{" "}
        <Link href="/login" className="text-primary hover:underline">
          Sign in
        </Link>
      </p>
    </Card>
  );
}
