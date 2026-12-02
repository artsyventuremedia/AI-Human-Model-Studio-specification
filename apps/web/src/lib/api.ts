"use client";

import { ApiError, createApiClient } from "@ims/api-client";
import { useApp } from "./store";

export { ApiError };

export const api = createApiClient({
  baseUrl: () => useApp.getState().apiUrl,
  getTokens: () => {
    const s = useApp.getState();
    return s.accessToken && s.refreshToken ? { accessToken: s.accessToken, refreshToken: s.refreshToken } : null;
  },
  setTokens: (t) => useApp.getState().setTokens(t),
  getContext: () => {
    const s = useApp.getState();
    return {
      orgId: s.orgId,
      executionMode: s.executionMode,
      qualityMode: s.qualityMode,
      targetDeviceId: s.executionMode === "local" ? s.targetDeviceId : null,
    };
  },
  // AppShell's auth guard redirects to /login as soon as the session is cleared.
  onAuthFailure: () => useApp.getState().signOut(),
});

/** Absolute URL for API-relative signed file URLs. */
export const fileUrl = (u: string | null | undefined) => api.url(u);

export function errorMessage(e: unknown): string {
  if (e instanceof ApiError) {
    const reasons = e.policyReasons;
    if (reasons) return `Blocked by content policy (${reasons.join(", ") || "policy"}). ${e.message}`;
    return e.message;
  }
  if (e instanceof Error) return e.message;
  return String(e);
}

export async function downloadBlob(blob: Blob, filename: string) {
  const { isDesktop, desktop } = await import("./desktop");
  if (isDesktop()) {
    const buf = new Uint8Array(await blob.arrayBuffer());
    let bin = "";
    for (let i = 0; i < buf.length; i += 0x8000) bin += String.fromCharCode(...buf.subarray(i, i + 0x8000));
    await desktop.saveFileDialog(filename, btoa(bin));
    return;
  }
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = filename;
  document.body.appendChild(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 2000);
}
