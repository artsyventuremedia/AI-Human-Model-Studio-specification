"use client";

import type { ExecutionMode, QualityMode } from "@ims/api-client";
import { create } from "zustand";
import { createJSONStorage, persist } from "zustand/middleware";
import type { User } from "./types";

// NEXT_PUBLIC_API_URL: an absolute origin (e.g. https://api.example.com), or "same-origin" when the web app and API
// are served from one host behind a reverse proxy (Docker/NGINX deployment).
const ENV_API_URL = process.env.NEXT_PUBLIC_API_URL;
export const DEFAULT_API_URL =
  ENV_API_URL === "same-origin"
    ? typeof window !== "undefined" ? window.location.origin : ""
    : ENV_API_URL || "http://localhost:8000";

export interface AppState {
  accessToken: string | null;
  refreshToken: string | null;
  user: User | null;
  orgId: string | null;
  executionMode: ExecutionMode;
  qualityMode: QualityMode;
  targetDeviceId: string | null;
  theme: "dark" | "light";
  sidebarCollapsed: boolean;
  advancedMode: boolean;
  apiUrl: string;
  hydrated: boolean;
  setTokens: (t: { accessToken: string; refreshToken: string } | null) => void;
  setSession: (s: { accessToken: string; refreshToken: string; user: User; orgId?: string | null }) => void;
  setUser: (u: User) => void;
  setOrg: (id: string) => void;
  setExecutionMode: (m: ExecutionMode) => void;
  setQualityMode: (m: QualityMode) => void;
  setTargetDevice: (id: string | null) => void;
  setTheme: (t: "dark" | "light") => void;
  toggleSidebar: () => void;
  setAdvancedMode: (v: boolean) => void;
  setApiUrl: (url: string) => void;
  signOut: () => void;
}

export const useApp = create<AppState>()(
  persist(
    (set, get) => ({
      accessToken: null,
      refreshToken: null,
      user: null,
      orgId: null,
      executionMode: "auto",
      qualityMode: "balanced",
      targetDeviceId: null,
      theme: "dark",
      sidebarCollapsed: false,
      advancedMode: false,
      apiUrl: DEFAULT_API_URL,
      hydrated: false,
      setTokens: (t) =>
        t ? set({ accessToken: t.accessToken, refreshToken: t.refreshToken }) : set({ accessToken: null, refreshToken: null }),
      setSession: ({ accessToken, refreshToken, user, orgId }) => {
        const orgs = user.organizations ?? [];
        const keep = get().orgId && orgs.some((o) => o.id === get().orgId) ? get().orgId : null;
        set({
          accessToken,
          refreshToken,
          user,
          orgId: orgId ?? keep ?? user.active_org_id ?? orgs[0]?.id ?? null,
          advancedMode: user.settings?.advanced_mode ?? get().advancedMode,
          theme: user.settings?.theme ?? get().theme,
        });
      },
      setUser: (u) =>
        set((s) => ({
          user: { ...s.user, ...u, organizations: u.organizations ?? s.user?.organizations },
          advancedMode: u.settings?.advanced_mode ?? s.advancedMode,
        })),
      setOrg: (id) => set({ orgId: id }),
      setExecutionMode: (m) => set({ executionMode: m }),
      setQualityMode: (m) => set({ qualityMode: m }),
      setTargetDevice: (id) => set({ targetDeviceId: id }),
      setTheme: (t) => set({ theme: t }),
      toggleSidebar: () => set((s) => ({ sidebarCollapsed: !s.sidebarCollapsed })),
      setAdvancedMode: (v) => set({ advancedMode: v }),
      setApiUrl: (url) => set({ apiUrl: url.replace(/\/+$/, "") || DEFAULT_API_URL }),
      signOut: () => set({ accessToken: null, refreshToken: null, user: null, orgId: null }),
    }),
    {
      name: "ims-app",
      // Guard so server prerendering never touches storage.
      storage: createJSONStorage(() => (typeof window === "undefined" ? (undefined as unknown as Storage) : localStorage)),
      partialize: (s) => ({
        accessToken: s.accessToken,
        refreshToken: s.refreshToken,
        user: s.user,
        orgId: s.orgId,
        executionMode: s.executionMode,
        qualityMode: s.qualityMode,
        targetDeviceId: s.targetDeviceId,
        theme: s.theme,
        sidebarCollapsed: s.sidebarCollapsed,
        advancedMode: s.advancedMode,
        apiUrl: s.apiUrl,
      }),
      // `hydrated` is flipped by <HydrationGate/> after mount. Calling useApp.setState here is unsafe: with
      // synchronous localStorage the callback runs inside create(), before `useApp` is initialised.
    },
  ),
);

export function hasPermission(user: User | null, ...codes: string[]): boolean {
  const perms = user?.permissions ?? [];
  if (perms.includes("*")) return true;
  return codes.every((c) => perms.includes(c));
}

export function isAdmin(user: User | null): boolean {
  const perms = user?.permissions ?? [];
  return perms.includes("*") || perms.some((p) => p.startsWith("admin:") || p === "consent:verify");
}
