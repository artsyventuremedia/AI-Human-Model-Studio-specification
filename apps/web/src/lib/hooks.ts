"use client";

import { websocketUrl, type Query } from "@ims/api-client";
import { useMutation, useQuery, useQueryClient, type UseQueryOptions } from "@tanstack/react-query";
import { useEffect, useRef, useState } from "react";
import { create } from "zustand";
import { api, errorMessage } from "./api";
import { useApp } from "./store";
import type { Job } from "./types";
import { TERMINAL } from "./utils";

// ---------------------------------------------------------------- toasts
export interface Toast {
  id: number;
  title: string;
  body?: string;
  tone: "info" | "success" | "error" | "warning";
}
interface ToastState {
  toasts: Toast[];
  push: (t: Omit<Toast, "id">) => void;
  dismiss: (id: number) => void;
}
let toastSeq = 0;
export const useToasts = create<ToastState>((set) => ({
  toasts: [],
  push: (t) => {
    const id = ++toastSeq;
    set((s) => ({ toasts: [...s.toasts.slice(-4), { ...t, id }] }));
    setTimeout(() => set((s) => ({ toasts: s.toasts.filter((x) => x.id !== id) })), t.tone === "error" ? 9000 : 4500);
  },
  dismiss: (id) => set((s) => ({ toasts: s.toasts.filter((x) => x.id !== id) })),
}));
export const toast = {
  success: (title: string, body?: string) => useToasts.getState().push({ title, body, tone: "success" }),
  error: (title: string, body?: string) => useToasts.getState().push({ title, body, tone: "error" }),
  info: (title: string, body?: string) => useToasts.getState().push({ title, body, tone: "info" }),
  warning: (title: string, body?: string) => useToasts.getState().push({ title, body, tone: "warning" }),
  fromError: (e: unknown, title = "Request failed") => useToasts.getState().push({ title, body: errorMessage(e), tone: "error" }),
};

// ---------------------------------------------------------------- queries
/** GET with org-scoped cache key so switching organization refetches everything. */
export function useApi<T>(
  path: string | null,
  query?: Query,
  options?: Omit<UseQueryOptions<T>, "queryKey" | "queryFn">,
) {
  const orgId = useApp((s) => s.orgId);
  return useQuery<T>({
    queryKey: [path, query ?? {}, orgId],
    queryFn: () => api.get<T>(path as string, query),
    enabled: !!path && (options?.enabled ?? true),
    ...options,
  });
}

/** Mutation with toast on error and automatic invalidation of the given path prefixes. */
export function useAction<TVars, TRes = unknown>(
  fn: (vars: TVars) => Promise<TRes>,
  opts: { invalidate?: string[]; success?: string | ((r: TRes) => string); onSuccess?: (r: TRes, v: TVars) => void } = {},
) {
  const qc = useQueryClient();
  return useMutation<TRes, unknown, TVars>({
    mutationFn: fn,
    onSuccess: (r, v) => {
      for (const p of opts.invalidate ?? []) {
        qc.invalidateQueries({ predicate: (q) => typeof q.queryKey[0] === "string" && (q.queryKey[0] as string).startsWith(p) });
      }
      if (opts.success) toast.success(typeof opts.success === "function" ? opts.success(r) : opts.success);
      opts.onSuccess?.(r, v);
    },
    onError: (e) => toast.fromError(e),
  });
}

/** Single job with polling until terminal (WebSocket pushes also update this cache entry). */
export function useJob(jobId: string | null | undefined) {
  return useApi<Job>(jobId ? `/generation/jobs/${jobId}` : null, undefined, {
    refetchInterval: (q) => {
      const d = q.state.data as Job | undefined;
      return d && TERMINAL.has(d.status) ? false : 3000;
    },
  });
}

/** Several jobs (e.g. photoshoot poses / batch try-on). */
export function useJobs(ids: string[]) {
  const orgId = useApp((s) => s.orgId);
  return useQuery<Job[]>({
    queryKey: ["/generation/jobs:batch", ids, orgId],
    queryFn: () => Promise.all(ids.map((id) => api.get<Job>(`/generation/jobs/${id}`))),
    enabled: ids.length > 0,
    refetchInterval: (q) => {
      const d = q.state.data as Job[] | undefined;
      return d && d.every((j) => TERMINAL.has(j.status)) ? false : 3000;
    },
  });
}

// ---------------------------------------------------------------- realtime
/** Connects to /api/v1/ws; on disconnect falls back to polling active jobs every 3 s. */
export function useRealtime() {
  const qc = useQueryClient();
  const { accessToken, orgId } = useApp();
  const [connected, setConnected] = useState(false);
  const retry = useRef(0);

  useEffect(() => {
    if (!accessToken) return;
    let ws: WebSocket | null = null;
    let closed = false;
    let timer: ReturnType<typeof setTimeout> | null = null;

    const connect = () => {
      try {
        ws = new WebSocket(websocketUrl(api, accessToken, orgId));
      } catch {
        setConnected(false);
        return;
      }
      ws.onopen = () => {
        retry.current = 0;
        setConnected(true);
      };
      ws.onmessage = (ev) => {
        try {
          const msg = JSON.parse(ev.data as string) as { type: string; job?: Job; notification?: { title: string; body: string; kind: string } };
          if (msg.type === "job" && msg.job) {
            const job = msg.job;
            qc.setQueryData([`/generation/jobs/${job.id}`, {}, orgId], (old: Job | undefined) => ({ ...old, ...job, images: old?.images }));
            if (TERMINAL.has(job.status)) {
              qc.invalidateQueries({ predicate: (q) => String(q.queryKey[0]).startsWith(`/generation/jobs/${job.id}`) });
              qc.invalidateQueries({ predicate: (q) => ["/dashboard", "/assets/images", "/generation/jobs"].some((p) => String(q.queryKey[0]).startsWith(p)) });
            }
          } else if (msg.type === "notification" && msg.notification) {
            const n = msg.notification;
            const tone = n.kind.endsWith("failed") || n.kind.startsWith("security") ? "warning" : "info";
            useToasts.getState().push({ title: n.title, body: n.body, tone });
            qc.invalidateQueries({ queryKey: ["/notifications"] });
          }
        } catch {
          /* ignore malformed */
        }
      };
      ws.onclose = () => {
        setConnected(false);
        if (closed) return;
        retry.current = Math.min(retry.current + 1, 6);
        timer = setTimeout(connect, 1000 * 2 ** retry.current);
      };
    };
    connect();
    const ping = setInterval(() => ws?.readyState === WebSocket.OPEN && ws.send("ping"), 25000);
    return () => {
      closed = true;
      clearInterval(ping);
      if (timer) clearTimeout(timer);
      ws?.close();
    };
  }, [accessToken, orgId, qc]);

  // Polling fallback while the socket is down.
  useApi<Job[]>(accessToken ? "/generation/jobs" : null, { active: true }, {
    refetchInterval: connected ? false : 3000,
  });
  return connected;
}
