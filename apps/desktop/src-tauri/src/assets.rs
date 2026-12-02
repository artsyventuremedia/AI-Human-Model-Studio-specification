//! Offline asset cache (app data dir `offline-assets/`) and native save dialog.

use std::path::PathBuf;

use base64::Engine;
use serde::Serialize;
use tauri::{AppHandle, Manager};

use crate::creds;
use crate::util::{is_within, resolve_asset_url, sanitize_filename, validate_asset_id};

/// Per-file cap for cached assets (generous headroom for large upscaled PNGs).
pub const MAX_ASSET_BYTES: u64 = 512 * 1024 * 1024;
/// Cap for in-memory save-dialog payloads coming over IPC.
pub const MAX_SAVE_BYTES: usize = 256 * 1024 * 1024;

#[derive(Debug, Serialize)]
#[serde(rename_all = "camelCase")]
pub struct CachedAsset {
    pub asset_id: String,
    pub path: String,
    pub size_bytes: u64,
}

pub fn cache_root(app: &AppHandle) -> Result<PathBuf, String> {
    let dir = app.path().app_data_dir().map_err(|e| e.to_string())?.join("offline-assets");
    std::fs::create_dir_all(&dir).map_err(|e| e.to_string())?;
    Ok(dir)
}

pub async fn cache(app: &AppHandle, url: &str, asset_id: &str, filename: &str) -> Result<String, String> {
    validate_asset_id(asset_id)?;
    let filename = sanitize_filename(filename)?;
    let api_url = creds::load().ok().flatten().map(|c| c.api_url);
    let target_url = resolve_asset_url(url, api_url.as_deref())?;

    let root = cache_root(app)?;
    let dir = root.join(asset_id);
    std::fs::create_dir_all(&dir).map_err(|e| e.to_string())?;
    let dest = dir.join(&filename);
    if !is_within(&root, &dest) {
        return Err("destination outside cache directory".into());
    }

    let client = reqwest::Client::builder()
        .timeout(std::time::Duration::from_secs(600))
        .build()
        .map_err(|e| e.to_string())?;
    let mut resp = client.get(target_url).send().await.map_err(|e| format!("download failed: {e}"))?;
    if !resp.status().is_success() {
        return Err(format!("download failed: HTTP {}", resp.status()));
    }
    if resp.content_length().is_some_and(|n| n > MAX_ASSET_BYTES) {
        return Err("asset exceeds the offline cache size limit".into());
    }
    let tmp = dest.with_extension("part");
    let mut written: u64 = 0;
    let mut buf: Vec<u8> = Vec::new();
    while let Some(chunk) = resp.chunk().await.map_err(|e| format!("download interrupted: {e}"))? {
        written += chunk.len() as u64;
        if written > MAX_ASSET_BYTES {
            return Err("asset exceeds the offline cache size limit".into());
        }
        buf.extend_from_slice(&chunk);
    }
    std::fs::write(&tmp, &buf).map_err(|e| e.to_string())?;
    std::fs::rename(&tmp, &dest).map_err(|e| e.to_string())?;
    Ok(dest.to_string_lossy().into_owned())
}

pub fn list(app: &AppHandle) -> Result<Vec<CachedAsset>, String> {
    let root = cache_root(app)?;
    let mut out = Vec::new();
    for dir in std::fs::read_dir(&root).map_err(|e| e.to_string())?.flatten() {
        let asset_id = dir.file_name().to_string_lossy().into_owned();
        if validate_asset_id(&asset_id).is_err() || !dir.path().is_dir() {
            continue;
        }
        for f in std::fs::read_dir(dir.path()).map_err(|e| e.to_string())?.flatten() {
            let p = f.path();
            if p.extension().is_some_and(|e| e == "part") {
                continue;
            }
            if let Ok(meta) = f.metadata() {
                if meta.is_file() {
                    out.push(CachedAsset {
                        asset_id: asset_id.clone(),
                        path: p.to_string_lossy().into_owned(),
                        size_bytes: meta.len(),
                    });
                }
            }
        }
    }
    Ok(out)
}

/// Only files/folders inside the app data directory may be opened with the OS shell.
pub fn ensure_openable(app: &AppHandle, path: &str) -> Result<PathBuf, String> {
    let data = app.path().app_data_dir().map_err(|e| e.to_string())?;
    let p = PathBuf::from(path);
    if !p.exists() || !is_within(&data, &p) {
        return Err("path is outside the application data directory".into());
    }
    Ok(p)
}

pub fn decode_payload(b64: &str) -> Result<Vec<u8>, String> {
    if b64.len() > MAX_SAVE_BYTES / 3 * 4 + 4 {
        return Err("file too large".into());
    }
    base64::engine::general_purpose::STANDARD.decode(b64).map_err(|_| "invalid base64 payload".to_string())
}
