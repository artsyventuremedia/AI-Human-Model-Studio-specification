//! Device credentials in the OS credential vault (Windows Credential Manager via `keyring`).
//! The device secret never touches disk in plaintext and is never exposed on a command line.

use serde::{Deserialize, Serialize};

pub const SERVICE: &str = "ai-human-model-studio";
const ACCOUNT: &str = "device";

#[derive(Debug, Clone, Serialize, Deserialize)]
#[serde(rename_all = "camelCase")]
pub struct DeviceCredentials {
    pub device_id: String,
    pub device_secret: String,
    pub api_url: String,
}

/// What the webview is allowed to read back: never the secret.
#[derive(Debug, Serialize)]
#[serde(rename_all = "camelCase")]
pub struct DeviceCredentialsPublic {
    pub device_id: String,
    pub api_url: String,
    pub has_secret: bool,
}

fn entry() -> Result<keyring::Entry, String> {
    keyring::Entry::new(SERVICE, ACCOUNT).map_err(|e| format!("credential store unavailable: {e}"))
}

pub fn store(c: &DeviceCredentials) -> Result<(), String> {
    let json = serde_json::to_string(c).map_err(|e| e.to_string())?;
    entry()?.set_password(&json).map_err(|e| format!("could not store credentials: {e}"))
}

pub fn load() -> Result<Option<DeviceCredentials>, String> {
    match entry()?.get_password() {
        Ok(json) => serde_json::from_str(&json).map(Some).map_err(|e| format!("corrupt credentials: {e}")),
        Err(keyring::Error::NoEntry) => Ok(None),
        Err(e) => Err(format!("could not read credentials: {e}")),
    }
}

pub fn clear() -> Result<(), String> {
    match entry()?.delete_credential() {
        Ok(()) | Err(keyring::Error::NoEntry) => Ok(()),
        Err(e) => Err(format!("could not clear credentials: {e}")),
    }
}
