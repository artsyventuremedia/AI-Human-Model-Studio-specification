"use client";

import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { AlertTriangle, CheckCircle2, Info, X, XCircle } from "lucide-react";
import { useEffect, useState } from "react";
import { desktop, isDesktop } from "@/lib/desktop";
import { useToasts } from "@/lib/hooks";
import { useApp } from "@/lib/store";
import { cn } from "@/lib/utils";

function ThemeSync() {
  const theme = useApp((s) => s.theme);
  useEffect(() => {
    document.documentElement.classList.toggle("dark", theme === "dark");
    document.documentElement.style.colorScheme = theme;
  }, [theme]);
  return null;
}

/** Marks the persisted store as hydrated after mount (avoids SSR/CSR markup mismatch and TDZ issues). */
function HydrationGate() {
  useEffect(() => {
    const done = () => useApp.setState({ hydrated: true });
    if (useApp.persist.hasHydrated()) done();
    else return useApp.persist.onFinishHydration(done);
  }, []);
  return null;
}

/** Desktop: silent sign-in with stored device credentials (POST /devices/token). */
function DesktopSignIn() {
  const hydrated = useApp((s) => s.hydrated);
  useEffect(() => {
    if (!hydrated || !isDesktop() || useApp.getState().accessToken) return;
    (async () => {
      try {
        const creds = await desktop.getDeviceCredentials();
        if (!creds?.hasSecret) return;
        if (creds.apiUrl) useApp.getState().setApiUrl(creds.apiUrl);
        const res = await desktop.deviceSignIn();
        useApp.getState().setSession({ accessToken: res.access_token, refreshToken: res.refresh_token, user: res.user, orgId: res.org_id });
      } catch {
        /* fall back to manual sign-in */
      }
    })();
  }, [hydrated]);
  return null;
}

function Toaster() {
  const { toasts, dismiss } = useToasts();
  const icons = { info: Info, success: CheckCircle2, error: XCircle, warning: AlertTriangle };
  return (
    <div className="pointer-events-none fixed bottom-4 right-4 z-[100] flex w-[min(24rem,calc(100vw-2rem))] flex-col gap-2">
      {toasts.map((t) => {
        const Icon = icons[t.tone];
        return (
          <div
            key={t.id}
            role="status"
            className={cn(
              "pointer-events-auto flex gap-3 rounded-xl border bg-card p-3 shadow-xl",
              t.tone === "error" && "border-red-500/40",
              t.tone === "success" && "border-emerald-500/40",
              t.tone === "warning" && "border-amber-500/40",
            )}
          >
            <Icon
              className={cn(
                "mt-0.5 size-4 shrink-0",
                t.tone === "error" ? "text-red-500" : t.tone === "success" ? "text-emerald-500" : t.tone === "warning" ? "text-amber-500" : "text-sky-500",
              )}
            />
            <div className="min-w-0 flex-1 text-sm">
              <p className="font-medium">{t.title}</p>
              {t.body && <p className="mt-0.5 break-words text-muted-foreground">{t.body}</p>}
            </div>
            <button onClick={() => dismiss(t.id)} className="text-muted-foreground" aria-label="Dismiss">
              <X className="size-4" />
            </button>
          </div>
        );
      })}
    </div>
  );
}

export function Providers({ children }: { children: React.ReactNode }) {
  const [client] = useState(
    () =>
      new QueryClient({
        defaultOptions: {
          queries: {
            staleTime: 15_000,
            retry: (count, err) => {
              const status = (err as unknown as { status?: number })?.status;
              return count < 2 && !(status && status < 500);
            },
            refetchOnWindowFocus: false,
          },
        },
      }),
  );
  return (
    <QueryClientProvider client={client}>
      <HydrationGate />
      <ThemeSync />
      <DesktopSignIn />
      {children}
      <Toaster />
    </QueryClientProvider>
  );
}
