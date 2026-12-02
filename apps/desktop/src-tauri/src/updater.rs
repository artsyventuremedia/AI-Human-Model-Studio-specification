//! Non-blocking update check on startup; installation only after the user confirms.

use tauri::AppHandle;
use tauri_plugin_dialog::{DialogExt, MessageDialogButtons, MessageDialogKind};
use tauri_plugin_updater::UpdaterExt;

pub fn spawn_check(app: AppHandle) {
    tauri::async_runtime::spawn(async move {
        if let Err(e) = check(app).await {
            // Unconfigured endpoints/pubkey or offline: log and carry on, never block the user.
            log::warn!("update check skipped: {e}");
        }
    });
}

async fn check(app: AppHandle) -> Result<(), String> {
    let updater = app.updater().map_err(|e| e.to_string())?;
    let Some(update) = updater.check().await.map_err(|e| e.to_string())? else {
        log::info!("application is up to date");
        return Ok(());
    };
    let version = update.version.clone();
    let notes = update.body.clone().unwrap_or_default();
    let dialog_app = app.clone();
    let confirmed = tauri::async_runtime::spawn_blocking(move || {
        dialog_app
            .dialog()
            .message(format!("Version {version} is available.\n\n{notes}\n\nInstall now? The app will restart."))
            .title("Update available")
            .kind(MessageDialogKind::Info)
            .buttons(MessageDialogButtons::OkCancelCustom("Install and restart".into(), "Later".into()))
            .blocking_show()
    })
    .await
    .map_err(|e| e.to_string())?;
    if !confirmed {
        log::info!("user postponed update");
        return Ok(());
    }
    update
        .download_and_install(|_chunk, _total| {}, || log::info!("update downloaded"))
        .await
        .map_err(|e| e.to_string())?;
    app.restart();
}
