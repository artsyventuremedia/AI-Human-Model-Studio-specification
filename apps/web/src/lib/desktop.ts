/**
 * Bridge to the Tauri 2 desktop shell (apps/desktop). Command names are a shared contract with the Rust side.
 * In a normal browser every call throws DesktopUnavailable and `isDesktop()` is false.
 */
export interface GpuInfo {
  name: string;
  vram_mb: number | null;
  driver: string | null;
  cuda: boolean;
}
export interface GpuReport {
  gpus: GpuInfo[];
  cuda_available: boolean;
  system_memory_mb?: number;
  source?: string;
}
export interface AgentStatus {
  running: boolean;
  pid?: number;
  worker_id?: string;
  status?: string;
  detail?: string;
}
export interface LocalModel {
  name: string;
  task: string;
  size_bytes: number;
  installed: boolean;
  commercial_use: string;
}
export interface DeviceCredentials {
  deviceId: string;
  deviceSecret: string;
  apiUrl: string;
}
/** The shell never hands the secret back to the webview. */
export interface DeviceCredentialsPublic {
  deviceId: string;
  apiUrl: string;
  hasSecret: boolean;
}
export interface DeviceSignInResult {
  access_token: string;
  refresh_token: string;
  user: import("./types").User;
  org_id?: string;
}
export interface CachedAsset {
  assetId: string;
  path: string;
  size_bytes: number;
}

export class DesktopUnavailable extends Error {
  constructor() {
    super("This feature is only available in the Windows desktop app");
  }
}

export function isDesktop(): boolean {
  return typeof window !== "undefined" && "__TAURI_INTERNALS__" in window;
}

async function invoke<T>(cmd: string, args?: Record<string, unknown>): Promise<T> {
  if (!isDesktop()) throw new DesktopUnavailable();
  const core = await import("@tauri-apps/api/core");
  return core.invoke<T>(cmd, args);
}

export const desktop = {
  detectGpus: () => invoke<GpuReport>("detect_gpus"),
  agentStatus: () => invoke<AgentStatus>("agent_status"),
  agentStart: (apiUrl: string, pools: string[]) => invoke<AgentStatus>("agent_start", { apiUrl, pools }),
  agentStop: () => invoke<AgentStatus>("agent_stop"),
  listLocalModels: () => invoke<LocalModel[]>("list_local_models"),
  installLocalModel: (name: string) => invoke<unknown>("install_local_model", { name }),
  removeLocalModel: (name: string) => invoke<unknown>("remove_local_model", { name }),
  storeDeviceCredentials: (c: DeviceCredentials) => invoke<void>("store_device_credentials", { ...c }),
  getDeviceCredentials: () => invoke<DeviceCredentialsPublic | null>("get_device_credentials"),
  /** Exchanges the stored device secret for a session inside the shell (POST /devices/token). */
  deviceSignIn: () => invoke<DeviceSignInResult>("device_sign_in"),
  appInfo: () => invoke<Record<string, string>>("app_info"),
  clearDeviceCredentials: () => invoke<void>("clear_device_credentials"),
  cacheAsset: (url: string, assetId: string, filename: string) => invoke<{ path: string }>("cache_asset", { url, assetId, filename }),
  listCachedAssets: () => invoke<CachedAsset[]>("list_cached_assets"),
  openPath: (path: string) => invoke<void>("open_path", { path }),
  saveFileDialog: (defaultName: string, bytesBase64: string) =>
    invoke<{ path: string } | null>("save_file_dialog", { defaultName, bytesBase64 }),
};
