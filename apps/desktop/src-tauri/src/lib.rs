//! AI Human Model Studio desktop shell.
//!
//! The UI is the same Next.js application as the web client (static export), talking to the same
//! versioned REST/WebSocket API. Native capabilities are exposed only through the commands below.

mod agent;
mod assets;
mod creds;
mod gpu;
mod updater;
pub mod util;

use serde::Serialize;
use tauri::{AppHandle, Manager, RunEvent, State};
use tauri_plugin_dialog::DialogExt;
use tauri_plugin_opener::OpenerExt;

use agent::{AgentState, AgentStatus};
use creds::{DeviceCredentials, DeviceCredentialsPublic};

// ---------------------------------------------------------------- GPU / agent
#[tauri::command]
async fn detect_gpus() -> Result<gpu::GpuReport, String> {
    tauri::async_runtime::spawn_blocking(gpu::detect).await.map_err(|e| e.to_string())
}

#[tauri::command]
async fn agent_status(state: State<'_, AgentState>) -> Result<AgentStatus, String> {
    Ok(agent::status(&state).await)
}

#[tauri::command]
fn agent_start(app: AppHandle, state: State<'_, AgentState>, api_url: String, pools: Vec<String>) -> Result<AgentStatus, String> {
    agent::start(&app, &state, &api_url, &pools)
}

#[tauri::command]
async fn agent_stop(app: AppHandle) -> Result<(), String> {
    tauri::async_runtime::spawn_blocking(move || agent::stop_blocking(&app.state::<AgentState>()))
        .await
        .map_err(|e| e.to_string())?
}

async fn agent_cli(app: AppHandle, args: Vec<String>) -> Result<serde_json::Value, String> {
    tauri::async_runtime::spawn_blocking(move || {
        let refs: Vec<&str> = args.iter().map(String::as_str).collect();
        agent::run_cli(&app, &refs)
    })
    .await
    .map_err(|e| e.to_string())?
}

#[tauri::command]
async fn list_local_models(app: AppHandle) -> Result<serde_json::Value, String> {
    agent_cli(app, vec!["list".into()]).await
}

#[tauri::command]
async fn install_local_model(app: AppHandle, name: String) -> Result<serde_json::Value, String> {
    util::validate_model_name(&name)?;
    agent_cli(app, vec!["install".into(), name]).await
}

#[tauri::command]
async fn remove_local_model(app: AppHandle, name: String) -> Result<serde_json::Value, String> {
    util::validate_model_name(&name)?;
    agent_cli(app, vec!["remove".into(), name]).await
}

// ---------------------------------------------------------------- device credentials
#[tauri::command]
fn store_device_credentials(device_id: String, device_secret: String, api_url: String) -> Result<(), String> {
    if device_id.trim().is_empty() || device_secret.len() < 16 {
        return Err("invalid device credentials".into());
    }
    url::Url::parse(&api_url).map_err(|_| "invalid API URL".to_string())?;
    creds::store(&DeviceCredentials { device_id, device_secret, api_url })
}

/// Returns everything except the secret; the secret is only ever read by Rust (agent env, token exchange).
#[tauri::command]
fn get_device_credentials() -> Result<Option<DeviceCredentialsPublic>, String> {
    Ok(creds::load()?.map(|c| DeviceCredentialsPublic {
        device_id: c.device_id,
        api_url: c.api_url,
        has_secret: !c.device_secret.is_empty(),
    }))
}

#[tauri::command]
fn clear_device_credentials(state: State<'_, AgentState>) -> Result<(), String> {
    agent::stop_blocking(&state)?;
    creds::clear()
}

/// Silent sign-in: exchange stored device credentials for an API session (POST /api/v1/devices/token).
#[tauri::command]
async fn device_sign_in() -> Result<serde_json::Value, String> {
    let c = creds::load()?.ok_or("device not registered")?;
    let url = url::Url::parse(&c.api_url)
        .and_then(|u| u.join("/api/v1/devices/token"))
        .map_err(|_| "invalid API URL".to_string())?;
    let resp = reqwest::Client::new()
        .post(url)
        .json(&serde_json::json!({ "device_id": c.device_id, "device_secret": c.device_secret }))
        .send()
        .await
        .map_err(|e| format!("sign-in failed: {e}"))?;
    if !resp.status().is_success() {
        return Err(format!("sign-in failed: HTTP {}", resp.status()));
    }
    resp.json().await.map_err(|e| e.to_string())
}

// ---------------------------------------------------------------- offline assets & files
#[derive(Serialize)]
struct PathResult {
    path: String,
}

#[tauri::command]
async fn cache_asset(app: AppHandle, url: String, asset_id: String, filename: String) -> Result<PathResult, String> {
    Ok(PathResult { path: assets::cache(&app, &url, &asset_id, &filename).await? })
}

#[tauri::command]
fn list_cached_assets(app: AppHandle) -> Result<Vec<assets::CachedAsset>, String> {
    assets::list(&app)
}

#[tauri::command]
fn open_path(app: AppHandle, path: String) -> Result<(), String> {
    let p = assets::ensure_openable(&app, &path)?;
    app.opener().open_path(p.to_string_lossy(), None::<&str>).map_err(|e| e.to_string())
}

#[tauri::command]
async fn save_file_dialog(app: AppHandle, default_name: String, bytes_base64: String) -> Result<Option<PathResult>, String> {
    let name = util::sanitize_filename(&default_name)?;
    let bytes = assets::decode_payload(&bytes_base64)?;
    tauri::async_runtime::spawn_blocking(move || {
        let Some(picked) = app.dialog().file().set_file_name(&name).blocking_save_file() else {
            return Ok(None); // user cancelled
        };
        let path = picked.into_path().map_err(|e| e.to_string())?;
        std::fs::write(&path, &bytes).map_err(|e| format!("could not write file: {e}"))?;
        Ok(Some(PathResult { path: path.to_string_lossy().into_owned() }))
    })
    .await
    .map_err(|e| e.to_string())?
}

#[tauri::command]
fn app_info(app: AppHandle) -> serde_json::Value {
    serde_json::json!({
        "version": app.package_info().version.to_string(),
        "platform": std::env::consts::OS,
        "arch": std::env::consts::ARCH,
        "desktop": true,
    })
}

// ---------------------------------------------------------------- entrypoint
#[cfg_attr(mobile, tauri::mobile_entry_point)]
pub fn run() {
    let app = tauri::Builder::default()
        // Must be registered first: a second launch focuses the existing window instead.
        .plugin(tauri_plugin_single_instance::init(|app, _args, _cwd| {
            if let Some(w) = app.get_webview_window("main") {
                let _ = w.unminimize();
                let _ = w.set_focus();
            }
        }))
        .plugin(
            tauri_plugin_log::Builder::new()
                .target(tauri_plugin_log::Target::new(tauri_plugin_log::TargetKind::LogDir { file_name: None }))
                .target(tauri_plugin_log::Target::new(tauri_plugin_log::TargetKind::Stdout))
                .level(log::LevelFilter::Info)
                .build(),
        )
        .plugin(tauri_plugin_updater::Builder::new().build())
        .plugin(tauri_plugin_fs::init())
        .plugin(tauri_plugin_dialog::init())
        .plugin(tauri_plugin_shell::init())
        .plugin(tauri_plugin_opener::init())
        .manage(AgentState::default())
        .setup(|app| {
            log::info!("AI Human Model Studio desktop v{} starting", app.package_info().version);
            updater::spawn_check(app.handle().clone());
            Ok(())
        })
        .invoke_handler(tauri::generate_handler![
            detect_gpus,
            agent_status,
            agent_start,
            agent_stop,
            list_local_models,
            install_local_model,
            remove_local_model,
            store_device_credentials,
            get_device_credentials,
            clear_device_credentials,
            device_sign_in,
            cache_asset,
            list_cached_assets,
            open_path,
            save_file_dialog,
            app_info,
        ])
        .build(tauri::generate_context!())
        .expect("error while building AI Human Model Studio");

    app.run(|handle, event| {
        if let RunEvent::Exit = event {
            // Graceful local-agent shutdown so an in-flight job is reported/re-queued, not orphaned.
            if let Err(e) = agent::stop_blocking(&handle.state::<AgentState>()) {
                log::error!("agent shutdown failed: {e}");
            }
        }
    });
}
