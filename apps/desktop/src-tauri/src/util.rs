//! Pure helper functions (no Tauri types) so they can be unit-tested without a GUI.

use std::path::{Component, Path, PathBuf};

use serde::Serialize;

#[derive(Debug, Clone, Serialize, PartialEq)]
pub struct GpuInfo {
    pub name: String,
    pub vram_mb: Option<u64>,
    pub driver: Option<String>,
    pub cuda: bool,
}

/// Parse `nvidia-smi --query-gpu=name,memory.total,driver_version --format=csv,noheader,nounits`.
/// Example line: `NVIDIA GeForce RTX 4090, 24564, 551.86`
pub fn parse_nvidia_smi_csv(output: &str) -> Vec<GpuInfo> {
    output
        .lines()
        .map(str::trim)
        .filter(|l| !l.is_empty())
        .filter_map(|line| {
            // GPU names do not contain commas; split from the right to be safe anyway.
            let mut parts: Vec<&str> = line.rsplitn(3, ',').map(str::trim).collect();
            if parts.len() != 3 {
                return None;
            }
            parts.reverse();
            let name = parts[0].to_string();
            if name.is_empty() {
                return None;
            }
            Some(GpuInfo {
                name,
                vram_mb: parts[1].parse::<f64>().ok().map(|v| v as u64),
                driver: Some(parts[2].to_string()).filter(|d| !d.is_empty() && d != "[N/A]"),
                cuda: true,
            })
        })
        .collect()
}

/// Parse output of
/// `Get-CimInstance Win32_VideoController | Select-Object Name,AdapterRAM,DriverVersion | ConvertTo-Json -Compress`.
/// PowerShell emits an object for one adapter and an array for several.
pub fn parse_wmi_json(output: &str) -> Vec<GpuInfo> {
    let value: serde_json::Value = match serde_json::from_str(output.trim()) {
        Ok(v) => v,
        Err(_) => return Vec::new(),
    };
    let items: Vec<serde_json::Value> = match value {
        serde_json::Value::Array(a) => a,
        serde_json::Value::Object(_) => vec![value],
        _ => Vec::new(),
    };
    items
        .iter()
        .filter_map(|item| {
            let name = item.get("Name")?.as_str()?.trim().to_string();
            if name.is_empty() {
                return None;
            }
            // AdapterRAM is a uint32 in WMI and saturates at 4 GB; report it but it may under-count.
            let vram_mb = item
                .get("AdapterRAM")
                .and_then(|v| v.as_u64().or_else(|| v.as_f64().map(|f| f as u64)))
                .filter(|b| *b > 0)
                .map(|b| b / (1024 * 1024));
            let driver = item
                .get("DriverVersion")
                .and_then(|v| v.as_str())
                .map(|s| s.to_string())
                .filter(|s| !s.is_empty());
            let cuda = name.to_ascii_lowercase().contains("nvidia");
            Some(GpuInfo { name, vram_mb, driver, cuda })
        })
        .collect()
}

/// Accept only simple file names: no separators, no traversal, no reserved Windows names, bounded length.
pub fn sanitize_filename(name: &str) -> Result<String, String> {
    let trimmed = name.trim().trim_end_matches(&['.', ' '][..]);
    if trimmed.is_empty() || trimmed.len() > 180 {
        return Err("invalid file name length".into());
    }
    if trimmed == "." || trimmed == ".." {
        return Err("invalid file name".into());
    }
    let allowed = |c: char| c.is_ascii_alphanumeric() || matches!(c, '-' | '_' | '.' | ' ' | '(' | ')');
    if !trimmed.chars().all(allowed) {
        return Err("file name contains disallowed characters".into());
    }
    let stem = trimmed.split('.').next().unwrap_or("").to_ascii_uppercase();
    const RESERVED: [&str; 22] = [
        "CON", "PRN", "AUX", "NUL", "COM1", "COM2", "COM3", "COM4", "COM5", "COM6", "COM7", "COM8", "COM9",
        "LPT1", "LPT2", "LPT3", "LPT4", "LPT5", "LPT6", "LPT7", "LPT8", "LPT9",
    ];
    if RESERVED.contains(&stem.as_str()) {
        return Err("reserved file name".into());
    }
    Ok(trimmed.to_string())
}

/// Asset IDs are UUIDs (or similar opaque tokens): restrict to a safe charset.
pub fn validate_asset_id(id: &str) -> Result<(), String> {
    if !id.is_empty() && id.len() <= 64 && id.chars().all(|c| c.is_ascii_alphanumeric() || c == '-') {
        Ok(())
    } else {
        Err("invalid asset id".into())
    }
}

/// Model names passed to `ims-agent install/remove` (prevents option injection like `--foo`).
pub fn validate_model_name(name: &str) -> Result<(), String> {
    let ok = !name.is_empty()
        && name.len() <= 120
        && !name.starts_with('-')
        && name.chars().all(|c| c.is_ascii_alphanumeric() || matches!(c, '-' | '_' | '.' | ' ' | '/' | '(' | ')'));
    if ok { Ok(()) } else { Err("invalid model name".into()) }
}

/// Lexically normalise a path (resolves `.` and `..` without touching the filesystem).
pub fn normalize(path: &Path) -> PathBuf {
    let mut out = PathBuf::new();
    for comp in path.components() {
        match comp {
            Component::ParentDir => {
                out.pop();
            }
            Component::CurDir => {}
            other => out.push(other.as_os_str()),
        }
    }
    out
}

/// True when `candidate` resolves inside `root`. Uses canonical paths when they exist so
/// symlinks/junctions cannot escape; otherwise falls back to lexical normalisation.
pub fn is_within(root: &Path, candidate: &Path) -> bool {
    let root_c = root.canonicalize().unwrap_or_else(|_| normalize(root));
    let cand_c = candidate.canonicalize().unwrap_or_else(|_| normalize(candidate));
    let lower = |p: &Path| p.to_string_lossy().replace('\\', "/").trim_start_matches("//?/").to_ascii_lowercase();
    let (r, c) = (lower(&root_c), lower(&cand_c));
    let r = r.trim_end_matches('/');
    c == r || c.starts_with(&format!("{r}/"))
}

/// Resolve a possibly relative API URL (e.g. `/api/v1/assets/files/...`) against the configured API base
/// and ensure the result stays on that origin.
pub fn resolve_asset_url(raw: &str, api_base: Option<&str>) -> Result<url::Url, String> {
    let base = api_base.map(url::Url::parse).transpose().map_err(|_| "invalid API URL".to_string())?;
    let parsed = match (url::Url::parse(raw), &base) {
        (Ok(u), _) => u,
        (Err(_), Some(b)) => b.join(raw).map_err(|_| "invalid asset URL".to_string())?,
        (Err(_), None) => return Err("relative URL requires a configured API URL".into()),
    };
    if !matches!(parsed.scheme(), "https" | "http") {
        return Err("only http(s) URLs are allowed".into());
    }
    match &base {
        Some(b) if parsed.origin() != b.origin() => Err("asset URL must be on the configured API origin".into()),
        None if parsed.scheme() != "https" => Err("https required when no API URL is configured".into()),
        _ => Ok(parsed),
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn nvidia_csv_single_and_multi() {
        let out = "NVIDIA GeForce RTX 4090, 24564, 551.86\nNVIDIA RTX A6000, 49140, 551.86\n";
        let gpus = parse_nvidia_smi_csv(out);
        assert_eq!(gpus.len(), 2);
        assert_eq!(gpus[0].name, "NVIDIA GeForce RTX 4090");
        assert_eq!(gpus[0].vram_mb, Some(24564));
        assert_eq!(gpus[0].driver.as_deref(), Some("551.86"));
        assert!(gpus[1].cuda);
    }

    #[test]
    fn nvidia_csv_garbage() {
        assert!(parse_nvidia_smi_csv("").is_empty());
        assert!(parse_nvidia_smi_csv("NVIDIA-SMI has failed").is_empty());
        let g = parse_nvidia_smi_csv("Tesla T4, [N/A], [N/A]");
        assert_eq!(g[0].vram_mb, None);
        assert_eq!(g[0].driver, None);
    }

    #[test]
    fn wmi_object_and_array() {
        let one = r#"{"Name":"Intel(R) Iris(R) Xe Graphics","AdapterRAM":1073741824,"DriverVersion":"31.0.101.4502"}"#;
        let g = parse_wmi_json(one);
        assert_eq!(g.len(), 1);
        assert_eq!(g[0].vram_mb, Some(1024));
        assert!(!g[0].cuda);
        let many = r#"[{"Name":"NVIDIA GeForce RTX 3060","AdapterRAM":4293918720,"DriverVersion":"x"},{"Name":"","AdapterRAM":null}]"#;
        let g = parse_wmi_json(many);
        assert_eq!(g.len(), 1);
        assert!(g[0].cuda);
        assert!(parse_wmi_json("not json").is_empty());
    }

    #[test]
    fn filename_rules() {
        assert_eq!(sanitize_filename("photo_01.png").unwrap(), "photo_01.png");
        assert!(sanitize_filename("../evil.png").is_err());
        assert!(sanitize_filename("a\\b.png").is_err());
        assert!(sanitize_filename("CON.txt").is_err());
        assert!(sanitize_filename("..").is_err());
        assert!(sanitize_filename("").is_err());
        assert!(sanitize_filename(&"a".repeat(200)).is_err());
        assert!(validate_asset_id("3f2c-11aa").is_ok());
        assert!(validate_asset_id("../x").is_err());
        assert!(validate_model_name("SDXL Base 1.0").is_ok());
        assert!(validate_model_name("--force").is_err());
    }

    #[test]
    fn containment() {
        let root = Path::new("/data/app/offline-assets");
        assert!(is_within(root, Path::new("/data/app/offline-assets/a/b.png")));
        assert!(is_within(root, Path::new("/data/app/offline-assets")));
        assert!(!is_within(root, Path::new("/data/app/offline-assets/../secrets.txt")));
        assert!(!is_within(root, Path::new("/data/app/offline-assets-evil/x.png")));
        assert!(!is_within(root, Path::new("/etc/passwd")));
    }

    #[test]
    fn asset_urls() {
        let base = Some("https://studio.example.com");
        assert!(resolve_asset_url("/api/v1/assets/files/a.png?sig=1", base).is_ok());
        assert!(resolve_asset_url("https://evil.example.com/x.png", base).is_err());
        assert!(resolve_asset_url("file:///c:/x", base).is_err());
        assert!(resolve_asset_url("http://plain.example.com/x", None).is_err());
        assert!(resolve_asset_url("/relative", None).is_err());
    }
}
