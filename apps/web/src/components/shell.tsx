"use client";

import type { ExecutionMode, QualityMode } from "@ims/api-client";
import { useQueryClient } from "@tanstack/react-query";
import {
  Bell,
  Boxes,
  Building2,
  Camera,
  ChevronsLeft,
  CreditCard,
  Cpu,
  FolderKanban,
  Images,
  LayoutDashboard,
  LogOut,
  Megaphone,
  Moon,
  Palette,
  ScanFace,
  Settings,
  Shield,
  Shirt,
  ShoppingBag,
  Sparkles,
  Star,
  Sun,
  Users,
  Wand2,
  Wifi,
  WifiOff,
} from "lucide-react";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useEffect, useMemo, useState } from "react";
import { DropdownContent, DropdownItem, DropdownLabel, DropdownMenu, DropdownSeparator, DropdownTrigger } from "@/components/ui/overlays";
import { Button, Spinner } from "@/components/ui/primitives";
import { api } from "@/lib/api";
import { isDesktop } from "@/lib/desktop";
import { toast, useAction, useApi, useRealtime } from "@/lib/hooks";
import { isAdmin, useApp } from "@/lib/store";
import type { NotificationItem, User } from "@/lib/types";
import { cn, timeAgo } from "@/lib/utils";

interface NavItem {
  href: string;
  label: string;
  icon: React.ComponentType<{ className?: string }>;
  show?: (u: User | null) => boolean;
}

const NAV: { group: string; items: NavItem[] }[] = [
  { group: "Overview", items: [{ href: "/dashboard", label: "Dashboard", icon: LayoutDashboard }] },
  {
    group: "Create",
    items: [
      { href: "/create", label: "Model Creation", icon: Sparkles },
      { href: "/models", label: "Model Library", icon: Users },
      { href: "/identity", label: "Identity Studio", icon: ScanFace },
      { href: "/photoshoot", label: "Photoshoot Studio", icon: Camera },
    ],
  },
  {
    group: "Fashion & Commerce",
    items: [
      { href: "/clothing", label: "Clothing Studio", icon: Shirt },
      { href: "/ecommerce", label: "E-commerce Studio", icon: ShoppingBag },
      { href: "/editor", label: "Image Editor", icon: Wand2 },
    ],
  },
  {
    group: "Brand & Social",
    items: [
      { href: "/influencers", label: "Influencer Studio", icon: Star },
      { href: "/brands", label: "Brand Ambassadors", icon: Palette },
      { href: "/campaigns", label: "Campaigns", icon: Megaphone },
    ],
  },
  {
    group: "Library",
    items: [
      { href: "/gallery", label: "Asset Gallery", icon: Images },
      { href: "/projects", label: "Projects", icon: FolderKanban },
    ],
  },
  {
    group: "Account",
    items: [
      { href: "/billing", label: "Billing", icon: CreditCard },
      { href: "/settings", label: "Settings", icon: Settings },
      { href: "/local", label: "Local GPU & Offline", icon: Cpu, show: () => isDesktop() },
      { href: "/admin", label: "Administration", icon: Shield, show: (u) => isAdmin(u) },
    ],
  },
];

function Sidebar() {
  const pathname = usePathname();
  const { sidebarCollapsed, toggleSidebar, user } = useApp();
  const [desktopReady, setDesktopReady] = useState(false);
  useEffect(() => setDesktopReady(true), []);
  return (
    <aside
      className={cn(
        "sticky top-0 hidden h-screen shrink-0 flex-col border-r border-border bg-sidebar transition-[width] md:flex",
        sidebarCollapsed ? "w-16" : "w-64",
      )}
    >
      <div className="flex h-14 items-center gap-2 border-b border-border px-4">
        <div className="flex size-8 items-center justify-center rounded-lg bg-gradient-to-br from-fuchsia-500 to-violet-600 text-white">
          <Boxes className="size-4" />
        </div>
        {!sidebarCollapsed && (
          <div className="leading-tight">
            <p className="text-sm font-semibold">Human Model Studio</p>
            <p className="text-[10px] uppercase tracking-widest text-muted-foreground">AI creative suite</p>
          </div>
        )}
      </div>
      <nav className="flex-1 space-y-4 overflow-y-auto px-2 py-4">
        {NAV.map((g) => {
          const items = g.items.filter((i) => !i.show || (desktopReady && i.show(user)));
          if (!items.length) return null;
          return (
            <div key={g.group}>
              {!sidebarCollapsed && <p className="mb-1 px-3 text-[10px] font-semibold uppercase tracking-widest text-muted-foreground">{g.group}</p>}
              {items.map((i) => {
                const active = pathname === i.href || pathname.startsWith(`${i.href}/`);
                return (
                  <Link
                    key={i.href}
                    href={i.href}
                    title={i.label}
                    className={cn(
                      "flex items-center gap-3 rounded-lg px-3 py-2 text-sm transition-colors",
                      active ? "bg-primary/15 text-primary" : "text-muted-foreground hover:bg-muted hover:text-foreground",
                    )}
                  >
                    <i.icon className="size-4 shrink-0" />
                    {!sidebarCollapsed && i.label}
                  </Link>
                );
              })}
            </div>
          );
        })}
      </nav>
      <button onClick={toggleSidebar} className="flex items-center gap-2 border-t border-border px-5 py-3 text-xs text-muted-foreground hover:text-foreground">
        <ChevronsLeft className={cn("size-4 transition-transform", sidebarCollapsed && "rotate-180")} />
        {!sidebarCollapsed && "Collapse"}
      </button>
    </aside>
  );
}

function MobileNav() {
  const pathname = usePathname();
  const items = NAV.flatMap((g) => g.items).filter((i) => !i.show);
  return (
    <div className="flex gap-1 overflow-x-auto border-b border-border px-2 py-2 md:hidden">
      {items.map((i) => (
        <Link key={i.href} href={i.href} className={cn("whitespace-nowrap rounded-lg px-3 py-1.5 text-xs", pathname.startsWith(i.href) ? "bg-primary/15 text-primary" : "text-muted-foreground")}>
          {i.label}
        </Link>
      ))}
    </div>
  );
}

function Notifications() {
  const router = useRouter();
  const { data } = useApi<{ unread: number; items: NotificationItem[] }>("/notifications", { limit: 15 }, { refetchInterval: 60_000 });
  const markRead = useAction(() => api.post("/notifications/read", {}), { invalidate: ["/notifications"] });
  return (
    <DropdownMenu>
      <DropdownTrigger asChild>
        <Button variant="ghost" size="icon" aria-label="Notifications" className="relative">
          <Bell />
          {!!data?.unread && (
            <span className="absolute -right-0.5 -top-0.5 flex h-4 min-w-4 items-center justify-center rounded-full bg-primary px-1 text-[10px] font-semibold text-white">
              {data.unread > 99 ? "99+" : data.unread}
            </span>
          )}
        </Button>
      </DropdownTrigger>
      <DropdownContent>
        <div className="flex w-80 items-center justify-between px-2.5 py-1.5">
          <span className="text-sm font-medium">Notifications</span>
          <button className="text-xs text-primary disabled:opacity-50" disabled={!data?.unread} onClick={() => markRead.mutate(undefined)}>
            Mark all read
          </button>
        </div>
        <DropdownSeparator />
        {!data?.items.length && <p className="px-2.5 py-4 text-center text-sm text-muted-foreground">No notifications</p>}
        {data?.items.map((n) => (
          <DropdownItem key={n.id} onSelect={() => n.link && router.push(n.link.startsWith("/jobs/") ? `/jobs?id=${n.link.split("/").pop()}` : n.link)}>
            <div className={cn("w-72", n.read && "opacity-60")}>
              <p className="truncate font-medium">{n.title}</p>
              {n.body && <p className="line-clamp-2 text-xs text-muted-foreground">{n.body}</p>}
              <p className="text-[10px] text-muted-foreground">{timeAgo(n.created_at)}</p>
            </div>
          </DropdownItem>
        ))}
      </DropdownContent>
    </DropdownMenu>
  );
}

const MODES: { value: ExecutionMode; label: string }[] = [
  { value: "auto", label: "Auto" },
  { value: "local", label: "Local GPU" },
  { value: "cloud", label: "Cloud GPU" },
  { value: "private", label: "Private infra" },
];
const QUALITY: { value: QualityMode; label: string }[] = [
  { value: "fast", label: "Fast" },
  { value: "balanced", label: "Balanced" },
  { value: "max_identity", label: "Max identity" },
];

function Topbar({ connected }: { connected: boolean }) {
  const router = useRouter();
  const qc = useQueryClient();
  const s = useApp();
  const orgs = s.user?.organizations ?? [];
  const current = orgs.find((o) => o.id === s.orgId);
  const logout = async () => {
    try {
      if (s.refreshToken) await api.post("/auth/logout", { refresh_token: s.refreshToken }, { anonymous: true });
    } catch {
      /* ignore */
    }
    s.signOut();
    qc.clear();
    router.replace("/login");
  };
  const switchOrg = (id: string) => {
    s.setOrg(id);
    qc.clear();
    toast.info("Switched organization", orgs.find((o) => o.id === id)?.name);
  };
  return (
    <header className="sticky top-0 z-30 flex h-14 items-center gap-2 border-b border-border bg-background/80 px-4 backdrop-blur">
      <DropdownMenu>
        <DropdownTrigger asChild>
          <Button variant="outline" size="sm" className="max-w-56">
            <Building2 />
            <span className="truncate">{current?.name ?? "Select organization"}</span>
          </Button>
        </DropdownTrigger>
        <DropdownContent align="start">
          <DropdownLabel>Organizations</DropdownLabel>
          {orgs.map((o) => (
            <DropdownItem key={o.id} onSelect={() => switchOrg(o.id)}>
              <span className={cn("flex-1", o.id === s.orgId && "font-semibold text-primary")}>{o.name}</span>
              <span className="text-xs text-muted-foreground">{o.role}</span>
            </DropdownItem>
          ))}
          <DropdownSeparator />
          <DropdownItem onSelect={() => router.push("/settings?tab=organization")}>Manage organizations…</DropdownItem>
        </DropdownContent>
      </DropdownMenu>
      <div className="ml-auto flex items-center gap-2">
        <span title={connected ? "Live updates connected" : "Live updates offline — polling"} className="hidden text-muted-foreground sm:inline">
          {connected ? <Wifi className="size-4 text-emerald-500" /> : <WifiOff className="size-4 text-amber-500" />}
        </span>
        <label className="hidden items-center gap-1 text-xs text-muted-foreground lg:flex">
          Run on
          <select
            aria-label="Execution mode"
            className="h-8 rounded-lg border border-input bg-background px-2 text-xs text-foreground"
            value={s.executionMode}
            onChange={(e) => s.setExecutionMode(e.target.value as ExecutionMode)}
          >
            {MODES.map((m) => (
              <option key={m.value} value={m.value}>
                {m.label}
              </option>
            ))}
          </select>
        </label>
        <label className="hidden items-center gap-1 text-xs text-muted-foreground lg:flex">
          Quality
          <select
            aria-label="Quality mode"
            className="h-8 rounded-lg border border-input bg-background px-2 text-xs text-foreground"
            value={s.qualityMode}
            onChange={(e) => s.setQualityMode(e.target.value as QualityMode)}
          >
            {QUALITY.map((m) => (
              <option key={m.value} value={m.value}>
                {m.label}
              </option>
            ))}
          </select>
        </label>
        <Notifications />
        <Button variant="ghost" size="icon" aria-label="Toggle theme" onClick={() => s.setTheme(s.theme === "dark" ? "light" : "dark")}>
          {s.theme === "dark" ? <Sun /> : <Moon />}
        </Button>
        <DropdownMenu>
          <DropdownTrigger asChild>
            <button className="flex size-8 items-center justify-center rounded-full bg-gradient-to-br from-fuchsia-500 to-violet-600 text-sm font-semibold text-white" aria-label="Account menu">
              {(s.user?.full_name || s.user?.email || "?").charAt(0).toUpperCase()}
            </button>
          </DropdownTrigger>
          <DropdownContent>
            <DropdownLabel>{s.user?.email}</DropdownLabel>
            <DropdownItem onSelect={() => router.push("/settings")}>
              <Settings /> Settings
            </DropdownItem>
            <DropdownItem onSelect={() => router.push("/billing")}>
              <CreditCard /> Billing
            </DropdownItem>
            <DropdownSeparator />
            <DropdownItem onSelect={logout} danger>
              <LogOut /> Sign out
            </DropdownItem>
          </DropdownContent>
        </DropdownMenu>
      </div>
    </header>
  );
}

export function AppShell({ children }: { children: React.ReactNode }) {
  const router = useRouter();
  const pathname = usePathname();
  const { hydrated, accessToken, setUser } = useApp();
  const connected = useRealtime();
  const me = useApi<User>(accessToken ? "/auth/me" : null, undefined, { staleTime: 60_000 });

  useEffect(() => {
    if (hydrated && !accessToken) router.replace(`/login?next=${encodeURIComponent(pathname)}`);
  }, [hydrated, accessToken, router, pathname]);
  useEffect(() => {
    if (me.data) setUser(me.data);
  }, [me.data, setUser]);
  const mfaBlocked = useMemo(() => (me.error as { code?: string } | null)?.code === "mfa_required", [me.error]);

  if (!hydrated || !accessToken) {
    return (
      <div className="flex h-screen items-center justify-center">
        <Spinner />
      </div>
    );
  }
  return (
    <div className="flex min-h-screen">
      <Sidebar />
      <div className="flex min-w-0 flex-1 flex-col">
        <Topbar connected={connected} />
        <MobileNav />
        {mfaBlocked && (
          <div className="border-b border-amber-500/40 bg-amber-500/10 px-6 py-2 text-sm text-amber-500">
            Your organization requires two-factor authentication. <Link className="underline" href="/settings?tab=security">Enable it in Settings</Link>.
          </div>
        )}
        <main className="mx-auto w-full max-w-[1600px] flex-1 px-4 py-6 md:px-8">{children}</main>
      </div>
    </div>
  );
}
