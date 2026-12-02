/**
 * Typed wrappers for the desktop (Tauri 2) native commands.
 * The web app can copy/import this file; every function is a no-op-safe check via `isDesktop()`.
 * Command names and argument names MUST match apps/desktop/src-tauri/src/lib.rs (camelCase in JS).
 */
import { invoke } from "@tauri-apps/api/core";

export const isDesktop = (): boolean =>
  typeof window !== "undefined" && "__TAURI_INTERNALS__" in window;

export interface GpuInfo { name: string; vram_mb: number | null; driver: string | null; cuda: boolean }
export interface GpuReport { gpus: GpuInfo[]; cuda_available: boolean; system_memory_mb: number; source: string }
export interface AgentStatus {
  running: boolean; pid?: number | null; worker_id?: string | null; status?: string | null; detail?: string | null;
}
export interface DeviceCredentialsPublic { deviceId: string; apiUrl: string; hasSecret: boolean }
export interface CachedAsset { assetId: string; path: string; size_bytes: number }
export type Pool = "image" | "edit" | "training" | "cpu";

export const desktop = {
  detectGpus: () => invoke<GpuReport>("detect_gpus"),
  agentStatus: () => invoke<AgentStatus>("agent_status"),
  agentStart: (apiUrl: string, pools: Pool[]) => invoke<AgentStatus>("agent_start", { apiUrl, pools }),
  agentStop: () => invoke<void>("agent_stop"),
  listLocalModels: () => invoke<unknown>("list_local_models"),
  installLocalModel: (name: string) => invoke<unknown>("install_local_model", { name }),
  removeLocalModel: (name: string) => invoke<unknown>("remove_local_model", { name }),
  storeDeviceCredentials: (deviceId: string, deviceSecret: string, apiUrl: string) =>
    invoke<void>("store_device_credentials", { deviceId, deviceSecret, apiUrl }),
  getDeviceCredentials: () => invoke<DeviceCredentialsPublic | null>("get_device_credentials"),
  clearDeviceCredentials: () => invoke<void>("clear_device_credentials"),
  /** Exchanges stored device credentials for {access_token, refresh_token, user, org_id}. */
  deviceSignIn: () => invoke<Record<string, unknown>>("device_sign_in"),
  cacheAsset: (url: string, assetId: string, filename: string) =>
    invoke<{ path: string }>("cache_asset", { url, assetId, filename }),
  listCachedAssets: () => invoke<CachedAsset[]>("list_cached_assets"),
  openPath: (path: string) => invoke<void>("open_path", { path }),
  saveFileDialog: (defaultName: string, bytesBase64: string) =>
    invoke<{ path: string } | null>("save_file_dialog", { defaultName, bytesBase64 }),
  appInfo: () => invoke<{ version: string; platform: string; arch: string; desktop: true }>("app_info"),
};
