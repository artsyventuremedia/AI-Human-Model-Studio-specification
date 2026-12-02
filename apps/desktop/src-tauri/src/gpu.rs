//! GPU discovery: nvidia-smi first (accurate VRAM / driver), WMI fallback. Never panics.

use std::process::Command;

use serde::Serialize;
use sysinfo::System;

use crate::util::{parse_nvidia_smi_csv, parse_wmi_json, GpuInfo};

#[derive(Debug, Serialize)]
pub struct GpuReport {
    pub gpus: Vec<GpuInfo>,
    pub cuda_available: bool,
    pub system_memory_mb: u64,
    pub source: String,
}

pub(crate) fn hidden(cmd: &mut Command) -> &mut Command {
    #[cfg(windows)]
    {
        use std::os::windows::process::CommandExt;
        const CREATE_NO_WINDOW: u32 = 0x0800_0000;
        cmd.creation_flags(CREATE_NO_WINDOW);
    }
    cmd
}

fn run(program: &str, args: &[&str]) -> Option<String> {
    let mut cmd = Command::new(program);
    cmd.args(args);
    let out = hidden(&mut cmd).output().ok()?;
    if !out.status.success() {
        return None;
    }
    String::from_utf8(out.stdout).ok()
}

pub fn detect() -> GpuReport {
    let mut sys = System::new();
    sys.refresh_memory();
    let system_memory_mb = sys.total_memory() / (1024 * 1024);

    if let Some(out) = run(
        "nvidia-smi",
        &["--query-gpu=name,memory.total,driver_version", "--format=csv,noheader,nounits"],
    ) {
        let gpus = parse_nvidia_smi_csv(&out);
        if !gpus.is_empty() {
            return GpuReport { cuda_available: true, gpus, system_memory_mb, source: "nvidia-smi".into() };
        }
    }

    #[cfg(windows)]
    let wmi = run(
        "powershell",
        &[
            "-NoProfile",
            "-NonInteractive",
            "-Command",
            "Get-CimInstance Win32_VideoController | Select-Object Name,AdapterRAM,DriverVersion | ConvertTo-Json -Compress",
        ],
    );
    #[cfg(not(windows))]
    let wmi: Option<String> = None;

    let gpus = wmi.as_deref().map(parse_wmi_json).unwrap_or_default();
    // Without a working nvidia-smi we cannot confirm a usable CUDA driver, even if an NVIDIA adapter exists.
    GpuReport { gpus, cuda_available: false, system_memory_mb, source: "wmi".into() }
}
