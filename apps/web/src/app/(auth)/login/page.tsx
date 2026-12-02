"use client";

import { Boxes, KeyRound } from "lucide-react";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { useState } from "react";
import { Button, Card, Field, Input } from "@/components/ui/primitives";
import { api, ApiError, errorMessage } from "@/lib/api";
import { isDesktop } from "@/lib/desktop";
import { useApp } from "@/lib/store";
import type { AuthResponse } from "@/lib/types";

export default function LoginPage() {
  const router = useRouter();
  const params = useSearchParams();
  const { setSession, apiUrl, setApiUrl } = useApp();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [code, setCode] = useState("");
  const [needMfa, setNeedMfa] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);
  const [server, setServer] = useState(apiUrl);

  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    setLoading(true);
    try {
      if (server !== apiUrl) setApiUrl(server);
      const res = await api.post<AuthResponse>(
        "/auth/login",
        { email, password, mfa_code: needMfa ? code : undefined },
        { anonymous: true },
      );
      setSession({ accessToken: res.access_token, refreshToken: res.refresh_token, user: res.user });
      const onboarded = res.user.settings?.preferences?.onboarding_complete !== false;
      router.replace(onboarded ? params.get("next") || "/dashboard" : "/onboarding");
    } catch (err) {
      if (err instanceof ApiError && err.code === "mfa_required") {
        setNeedMfa(true);
        setError(null);
      } else {
        setError(errorMessage(err));
      }
    } finally {
      setLoading(false);
    }
  };

  return (
    <Card className="p-8">
      <div className="mb-6 flex items-center gap-3">
        <div className="flex size-10 items-center justify-center rounded-xl bg-gradient-to-br from-fuchsia-500 to-violet-600 text-white">
          <Boxes className="size-5" />
        </div>
        <div>
          <h1 className="text-xl font-semibold">Sign in</h1>
          <p className="text-sm text-muted-foreground">AI Human Model Studio</p>
        </div>
      </div>
      <form onSubmit={submit} className="space-y-4">
        <Field label="Email">
          <Input type="email" autoComplete="email" required value={email} onChange={(e) => setEmail(e.target.value)} />
        </Field>
        <Field label="Password">
          <Input type="password" autoComplete="current-password" required value={password} onChange={(e) => setPassword(e.target.value)} />
        </Field>
        {needMfa && (
          <Field label="Authenticator code" hint="Enter the 6-digit code from your authenticator app">
            <Input inputMode="numeric" pattern="[0-9]{6}" maxLength={6} autoFocus required value={code} onChange={(e) => setCode(e.target.value.replace(/\D/g, ""))} />
          </Field>
        )}
        {isDesktop() && (
          <Field label="Server URL" hint="Your studio API (cloud or private deployment)">
            <Input value={server} onChange={(e) => setServer(e.target.value)} />
          </Field>
        )}
        {error && <p className="rounded-lg bg-red-500/10 p-2 text-sm text-red-500">{error}</p>}
        <Button type="submit" variant="gradient" className="w-full" loading={loading}>
          {needMfa ? <KeyRound /> : null}
          {needMfa ? "Verify & sign in" : "Sign in"}
        </Button>
      </form>
      <p className="mt-6 text-center text-sm text-muted-foreground">
        New here?{" "}
        <Link href="/register" className="text-primary hover:underline">
          Create an account
        </Link>
      </p>
    </Card>
  );
}
