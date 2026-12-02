//! Local inference agent (`ims-agent`, Python package `ims_local_agent`) process management.
//!
//! The agent pulls jobs from the API using the same worker protocol as cloud GPU workers
//! (docs/api/worker-protocol.md), authenticated as this device. It never listens publicly:
//! its status endpoint binds to 127.0.0.1 only.

use std::path::PathBuf;
use std::process::{Child, Command, Stdio};
use std::sync::Mutex;
use std::time::{Duration, Instant};

use serde::Serialize;
use tauri::{AppHandle, Manager};

use crate::creds;
use crate::gpu::hidden;

pub const STATUS_PORT: u16 = 8765;

#[derive(Default)]
pub struct AgentState {
    pub child: Mutex<Option<Child>>,
}

#[derive(Debug, Serialize, Default)]
pub struct AgentStatus {
    pub running: bool,
    pub pid: Option<u32>,
    pub worker_id: Option<String>,
    pub status: Option<String>,
    pub detail: Option<String>,
}

fn exe_name() -> &'static str {
    if cfg!(windows) { "ims-agent.exe" } else { "ims-agent" }
}

/// Resolution order: IMS_AGENT_PATH env var -> bundled resource `agent/ims-agent(.exe)` -> PATH.
pub fn agent_path(app: &AppHandle) -> PathBuf {
    if let Ok(p) = std::env::var("IMS_AGENT_PATH") {
        let p = PathBuf::from(p);
        if p.is_file() {
            return p;
        }
    }
    if let Ok(res) = app.path().resource_dir() {
        let bundled = res.join("agent").join(exe_name());
        if bundled.is_file() {
            return bundled;
        }
    }
    PathBuf::from(exe_name())
}

fn status_url() -> String {
    let port = std::env::var("IMS_AGENT_STATUS_PORT").ok().and_then(|p| p.parse::<u16>().ok()).unwrap_or(STATUS_PORT);
    format!("http://127.0.0.1:{port}")
}

/// Returns the pid if the tracked child is still alive; reaps it otherwise.
fn live_pid(state: &AgentState) -> Option<u32> {
    let mut guard = state.child.lock().ok()?;
    let alive = match guard.as_mut() {
        Some(child) => matches!(child.try_wait(), Ok(None)),
        None => false,
    };
    if alive {
        guard.as_ref().map(|c| c.id())
    } else {
        *guard = None;
        None
    }
}

pub async fn status(state: &AgentState) -> AgentStatus {
    let pid = live_pid(state);
    let mut out = AgentStatus { running: pid.is_some(), pid, ..Default::default() };
    let client = match reqwest::Client::builder().timeout(Duration::from_millis(1500)).build() {
        Ok(c) => c,
        Err(_) => return out,
    };
    if let Ok(resp) = client.get(format!("{}/status", status_url())).send().await {
        if let Ok(v) = resp.json::<serde_json::Value>().await {
            let s = |k: &str| v.get(k).and_then(|x| x.as_str()).map(str::to_string);
            out.worker_id = s("worker_id");
            out.status = s("status");
            out.detail = s("status_detail").or_else(|| s("detail"));
            // An agent started outside the app (e.g. as a service) still counts as running.
            out.running = true;
        }
    }
    out
}

pub fn start(app: &AppHandle, state: &AgentState, api_url: &str, pools: &[String]) -> Result<AgentStatus, String> {
    if live_pid(state).is_some() {
        return Err("agent already running".into());
    }
    const VALID: [&str; 4] = ["image", "edit", "training", "cpu"];
    if pools.is_empty() || pools.iter().any(|p| !VALID.contains(&p.as_str())) {
        return Err(format!("pools must be a non-empty subset of {VALID:?}"));
    }
    let parsed = url::Url::parse(api_url).map_err(|_| "invalid API URL".to_string())?;
    if !matches!(parsed.scheme(), "https" | "http") {
        return Err("API URL must be http(s)".into());
    }
    if parsed.scheme() == "http" && !matches!(parsed.host_str(), Some("localhost") | Some("127.0.0.1")) {
        return Err("plain http is only allowed for localhost; use https".into());
    }
    let creds = creds::load()?.ok_or("this device is not registered; sign in and enable the local agent first")?;

    let log_dir = app.path().app_log_dir().map_err(|e| e.to_string())?;
    std::fs::create_dir_all(&log_dir).map_err(|e| e.to_string())?;
    let log_file = std::fs::OpenOptions::new()
        .create(true)
        .append(true)
        .open(log_dir.join("ims-agent.log"))
        .map_err(|e| e.to_string())?;
    let err_file = log_file.try_clone().map_err(|e| e.to_string())?;

    let mut cmd = Command::new(agent_path(app));
    cmd.args(["run", "--api-url", api_url, "--pools", &pools.join(",")])
        // Secrets go through the environment of the child only, never argv (visible in process lists).
        .env("IMS_DEVICE_ID", &creds.device_id)
        .env("IMS_DEVICE_SECRET", &creds.device_secret)
        .env("IMS_AGENT_STATUS_PORT", status_url().rsplit(':').next().unwrap_or("8765"))
        .stdin(Stdio::null())
        .stdout(Stdio::from(log_file))
        .stderr(Stdio::from(err_file));
    let child = hidden(&mut cmd)
        .spawn()
        .map_err(|e| format!("could not start ims-agent ({}): {e}", agent_path(app).display()))?;
    let pid = child.id();
    *state.child.lock().map_err(|_| "agent state poisoned")? = Some(child);
    log::info!("local agent started pid={pid} pools={pools:?}");
    Ok(AgentStatus { running: true, pid: Some(pid), status: Some("starting".into()), ..Default::default() })
}

/// Ask the agent to finish its current step and exit; kill it if it does not stop in time.
pub fn stop_blocking(state: &AgentState) -> Result<(), String> {
    let mut guard = state.child.lock().map_err(|_| "agent state poisoned")?;
    let Some(mut child) = guard.take() else { return Ok(()) };
    // Best-effort graceful shutdown request on the localhost-only control endpoint.
    let _ = blocking::Client.post(format!("{}/shutdown", status_url())).send();
    let deadline = Instant::now() + Duration::from_secs(8);
    while Instant::now() < deadline {
        if let Ok(Some(_)) = child.try_wait() {
            log::info!("local agent exited gracefully");
            return Ok(());
        }
        std::thread::sleep(Duration::from_millis(200));
    }
    child.kill().map_err(|e| e.to_string())?;
    let _ = child.wait();
    log::warn!("local agent did not exit in time and was terminated");
    Ok(())
}

/// Run `ims-agent <args>` and parse stdout as JSON.
pub fn run_cli(app: &AppHandle, args: &[&str]) -> Result<serde_json::Value, String> {
    let mut cmd = Command::new(agent_path(app));
    cmd.args(args).stdin(Stdio::null());
    if let Ok(Some(c)) = creds::load() {
        cmd.env("IMS_API_URL", c.api_url);
    }
    let out = hidden(&mut cmd).output().map_err(|e| format!("could not run ims-agent: {e}"))?;
    let stdout = String::from_utf8_lossy(&out.stdout);
    if !out.status.success() {
        let stderr = String::from_utf8_lossy(&out.stderr);
        return Err(format!("ims-agent {} failed: {}", args.join(" "), stderr.trim().chars().take(2000).collect::<String>()));
    }
    serde_json::from_str(stdout.trim()).or_else(|_| Ok(serde_json::json!({ "output": stdout.trim() })))
}

mod blocking {
    /// Tiny synchronous HTTP POST used only during shutdown (no tokio runtime guaranteed at that point).
    pub struct Client;
    pub struct Req(String);

    impl Client {
        pub fn post(&self, url: String) -> Req {
            Req(url)
        }
    }

    impl Req {
        pub fn send(self) -> std::io::Result<()> {
            use std::io::Write;
            use std::net::{TcpStream, ToSocketAddrs};
            use std::time::Duration;
            let rest = self.0.trim_start_matches("http://");
            let (hostport, path) = rest.split_once('/').map(|(h, p)| (h, format!("/{p}"))).unwrap_or((rest, "/".into()));
            let addr = hostport
                .to_socket_addrs()?
                .next()
                .ok_or_else(|| std::io::Error::new(std::io::ErrorKind::NotFound, "no address"))?;
            let mut s = TcpStream::connect_timeout(&addr, Duration::from_secs(1))?;
            s.set_write_timeout(Some(Duration::from_secs(1)))?;
            write!(s, "POST {path} HTTP/1.1\r\nHost: {hostport}\r\nContent-Length: 0\r\nConnection: close\r\n\r\n")
        }
    }
}

