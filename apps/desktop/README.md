# AI Human Model Studio — Windows Desktop (Tauri 2)

The desktop app wraps the **same Next.js UI** as the web client (static export from `apps/web`). It talks to the
**same versioned API** (`/api/v1/...`, WebSocket `/api/v1/ws`) and uses the **same generation job contracts**.
It adds native capabilities:

- **Local GPU agent.** Starts and stops `ims-agent` (`apps/local-agent`), which executes jobs on this PC's GPU using
  the worker protocol in `docs/api/worker-protocol.md`, so local and cloud workers stay interchangeable.
- **Execution mode.** Jobs submitted with `X-Execution-Mode: local` (optionally `X-Target-Device: <device id>`) run on
  this machine, while `auto` lets the scheduler pick a local or cloud worker.
- GPU detection, local model management, an offline asset cache, native save dialogs, secure device sign-in and
  auto-updates.

## Prerequisites (Windows 10/11 x64)

| Tool | Install |
|---|---|
| Rust stable (MSVC) | `winget install Rustlang.Rustup` then `rustup default stable-msvc` |
| C++ build tools | `winget install Microsoft.VisualStudio.2022.BuildTools` (workload "Desktop development with C++") |
| WebView2 | Preinstalled on Windows 11. The installer downloads the bootstrapper otherwise |
| Node.js 20+ | `winget install OpenJS.NodeJS.LTS` |
| Local agent (optional) | `pip install -e apps/local-agent`, or bundle `ims-agent.exe` (see below) |

## Develop

```powershell
cd apps/desktop
npm install
npm run dev          # starts `npm --prefix ../web run dev` (http://localhost:3000) and opens the desktop shell
npm run test:rust    # unit tests for GPU parsing, filename sanitisation, path containment and URL checks
```

## Build installers (NSIS `.exe` + MSI)

```powershell
# from repo root, checks prerequisites and builds both bundles:
.\scripts\build-desktop.ps1
# or manually:
cd apps/desktop; npm install; npx tauri build --bundles nsis,msi
```

Outputs land in `src-tauri/target/release/bundle/{nsis,msi}/`.

The build runs `npm --prefix ../web run build:export`, which must produce a static export in `apps/web/out`. If the web
app does not define `build:export`, edit `build.beforeBuildCommand` in `src-tauri/tauri.conf.json` to
`npx cross-env NEXT_OUTPUT=export npm --prefix ../web run build`. The Next config must honour `output: "export"`
when `NEXT_OUTPUT=export`.

**Icons:** the placeholder icons in `src-tauri/icons/` were generated so the project compiles. To replace them, run
`npm run icons` (`tauri icon src-tauri/icons/source.png`) with your 1024×1024 brand artwork.

**Bundling the agent:** to ship `ims-agent.exe` (for example a PyInstaller build of `apps/local-agent`) inside the
installer:
1. Add `"resources": {"../../local-agent/dist/ims-agent.exe": "agent/ims-agent.exe"}` to `bundle` in
   `tauri.conf.json`.
2. The app resolves the agent in this order: the `IMS_AGENT_PATH` env var, then `<resources>/agent/ims-agent.exe`,
   then `PATH`.

## Code signing & updater

1. Generate the updater key pair once and store the private key in your CI secret store:
   ```powershell
   npx tauri signer generate -w $HOME\.tauri\ims-updater.key
   ```
2. Put the **public** key in `plugins.updater.pubkey` and your update server in `plugins.updater.endpoints`
   (`tauri.conf.json`; placeholders are committed).
3. Build with signing:
   ```powershell
   $env:TAURI_SIGNING_PRIVATE_KEY = Get-Content $HOME\.tauri\ims-updater.key -Raw
   $env:TAURI_SIGNING_PRIVATE_KEY_PASSWORD = "<password>"
   npm run build:signed      # merges src-tauri/tauri.updater.conf.json -> createUpdaterArtifacts: true
   ```
4. Publish the generated `.nsis.zip`/`.msi.zip` plus their `.sig` files, and serve a JSON manifest from the endpoint
   (`{version, notes, pub_date, platforms: {"windows-x86_64": {signature, url}}}`).
5. Authenticode: set `bundle.windows.certificateThumbprint` (and `timestampUrl`), or sign in CI with `signtool`.

On startup the app checks for updates in the background. If one exists, it asks the user. Nothing is installed
without confirmation. An unconfigured or unreachable endpoint is only logged.

## Native command surface (used by the web UI when running in the desktop)

Typed wrappers live in `bridge/desktop-bridge.ts`.

| Command | Args (JS) | Returns |
|---|---|---|
| `detect_gpus` | – | `{gpus:[{name,vram_mb,driver,cuda}], cuda_available, system_memory_mb, source}` |
| `agent_status` | – | `{running, pid?, worker_id?, status?, detail?}` |
| `agent_start` | `{apiUrl, pools}` | status |
| `agent_stop` | – | – |
| `list_local_models` / `install_local_model` / `remove_local_model` | `{name}` | agent JSON |
| `store_device_credentials` | `{deviceId, deviceSecret, apiUrl}` | – |
| `get_device_credentials` | – | `{deviceId, apiUrl, hasSecret}` or null (**never the secret**) |
| `clear_device_credentials` | – | – (also stops the agent) |
| `device_sign_in` | – | API token response from `POST /api/v1/devices/token` |
| `cache_asset` | `{url, assetId, filename}` | `{path}` |
| `list_cached_assets` | – | `[{assetId, path, size_bytes}]` |
| `open_path` | `{path}` | – (app data dir only) |
| `save_file_dialog` | `{defaultName, bytesBase64}` | `{path}` or null |
| `app_info` | – | `{version, platform, arch, desktop}` |

Device registration flow:
1. The signed-in user calls `POST /api/v1/devices` with `agent_enabled: true`. The API returns `device_secret` once.
2. The UI immediately calls `store_device_credentials`.
3. Later launches use `device_sign_in`, which needs no password.

## Security model

- **Device secret.** Stored only in the Windows Credential Manager (`keyring`, service `ai-human-model-studio`),
  never on disk in plaintext. It is passed to the agent only through child-process environment variables (not
  argv), and the webview never reads it back. Revoking the device in the web UI invalidates it server-side.
- **No remote code.** The UI is bundled from `apps/web/out`, and capabilities grant IPC only to the local `main`
  window.
- **Least privilege.** The webview gets `core:default` and `log:default` only. Filesystem, dialog, shell and updater
  operations happen in audited Rust commands with input validation:
  - filename allow-list and reserved-name checks;
  - path containment inside the app data dir;
  - same-origin enforcement for asset downloads (against the configured API URL);
  - 512 MB download and 256 MB save caps;
  - model names that cannot start with `-`.
- **CSP.** Strict CSP in `tauri.conf.json`: `script-src 'self'`, where Tauri hashes the bundled inline scripts at
  build time. **Replace `https://api.example.com` with your API origin** in `img-src`, `media-src` and
  `connect-src` before release.
- **Local agent.** It makes outbound HTTPS connections only, and its status endpoint binds to `127.0.0.1`.
- **Shutdown.** On exit the app asks the agent to stop gracefully (`POST 127.0.0.1:8765/shutdown`) and terminates it
  after 8 s. A job interrupted that way is re-queued by the API's stale-job failover.
- **Logs.** Written to the app log dir (`%LOCALAPPDATA%\com.aihumanmodelstudio.desktop\logs`), including
  `ims-agent.log`.
