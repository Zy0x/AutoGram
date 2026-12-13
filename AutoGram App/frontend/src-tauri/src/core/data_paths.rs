//! Canonical runtime data & bundled asset path resolver for AutoGram Desktop.
//!
//! Enforces strict separation between pure source code (Git repository) and
//! mutable user/runtime data (sessions, SQLite DB, secrets, cache, temp, logs):
//!
//! Priority order for data root:
//! 1. `AUTOGRAM_DATA_DIR` env var (used for Prod `E:\Data\AutoGram-Data\prod` or
//!    isolated Sandbox `F:\AutoGram-Test`)
//! 2. Process-initialized Tauri `app.path().app_data_dir()` (standard installed
//!    Windows release build — `%APPDATA%\com.aliri.frontend`)
//! 3. Parent of `AUTOGRAM_SESSIONS_DIR` if explicitly set
//! 4. OS user data fallback (`%APPDATA%\AutoGram` on Windows) — never writes into CWD/repo.

use std::fs;
use std::path::{Path, PathBuf};
use std::sync::OnceLock;
use tauri::{AppHandle, Manager};

static INITIALIZED_DATA_ROOT: OnceLock<PathBuf> = OnceLock::new();

fn non_empty_env(key: &str) -> Option<PathBuf> {
    std::env::var(key).ok().and_then(|v| {
        let trimmed = v.trim();
        if trimmed.is_empty() {
            None
        } else {
            Some(PathBuf::from(trimmed))
        }
    })
}

fn os_fallback_data_root() -> PathBuf {
    #[cfg(windows)]
    {
        if let Some(appdata) = non_empty_env("APPDATA") {
            return appdata.join("AutoGram");
        }
    }
    if let Some(home) = non_empty_env("HOME").or_else(|| non_empty_env("USERPROFILE")) {
        return home.join(".autogram");
    }
    std::env::temp_dir().join("AutoGram")
}

/// Initialize canonical data directories once during Tauri `.setup()`.
/// Creates `sessions`, `database`, `secrets`, `cache`, `temp`, `logs`, `plugins`
/// and seeds `AUTOGRAM_DATA_DIR`, `AUTOGRAM_SESSIONS_DIR`, and `AUTOGRAM_DB_PATH`
/// when not already overridden by the caller.
pub fn init_from_app(app: &AppHandle) -> PathBuf {
    let root = non_empty_env("AUTOGRAM_DATA_DIR")
        .or_else(|| app.path().app_data_dir().ok())
        .unwrap_or_else(os_fallback_data_root);

    for sub in ["sessions", "database", "secrets", "cache", "temp", "logs", "plugins"] {
        let _ = fs::create_dir_all(root.join(sub));
    }

    let _ = INITIALIZED_DATA_ROOT.set(root.clone());

    if non_empty_env("AUTOGRAM_DATA_DIR").is_none() {
        std::env::set_var("AUTOGRAM_DATA_DIR", root.display().to_string());
    }
    if non_empty_env("AUTOGRAM_SESSIONS_DIR").is_none() {
        std::env::set_var(
            "AUTOGRAM_SESSIONS_DIR",
            root.join("sessions").display().to_string(),
        );
    }
    if non_empty_env("AUTOGRAM_DB_PATH").is_none() {
        std::env::set_var(
            "AUTOGRAM_DB_PATH",
            root.join("database")
                .join("telegram_migrator.db")
                .display()
                .to_string(),
        );
    }

    root
}

/// Resolve the active runtime data root directory.
pub fn resolve_data_root(app: Option<&AppHandle>) -> PathBuf {
    if let Some(env_dir) = non_empty_env("AUTOGRAM_DATA_DIR") {
        let _ = fs::create_dir_all(&env_dir);
        return env_dir;
    }
    if let Some(cached) = INITIALIZED_DATA_ROOT.get() {
        return cached.clone();
    }
    if let Some(handle) = app {
        if let Ok(app_dir) = handle.path().app_data_dir() {
            let _ = fs::create_dir_all(&app_dir);
            return app_dir;
        }
    }
    if let Some(sessions) = non_empty_env("AUTOGRAM_SESSIONS_DIR") {
        if let Some(parent) = sessions.parent() {
            return parent.to_path_buf();
        }
    }
    let fallback = os_fallback_data_root();
    let _ = fs::create_dir_all(&fallback);
    fallback
}

/// Resolve the canonical Telegram sessions directory.
pub fn resolve_sessions_dir(app: Option<&AppHandle>) -> PathBuf {
    if let Some(dir) = non_empty_env("AUTOGRAM_SESSIONS_DIR") {
        let _ = fs::create_dir_all(&dir);
        return dir;
    }
    let dir = resolve_data_root(app).join("sessions");
    let _ = fs::create_dir_all(&dir);
    dir
}

/// Resolve the canonical SQLite database file (`telegram_migrator.db`).
pub fn resolve_db_path() -> PathBuf {
    if let Some(p) = non_empty_env("AUTOGRAM_DB_PATH") {
        if let Some(parent) = p.parent() {
            let _ = fs::create_dir_all(parent);
        }
        return p;
    }
    let dir = resolve_data_root(None).join("database");
    let _ = fs::create_dir_all(&dir);
    dir.join("telegram_migrator.db")
}

/// Resolve the directory holding `secrets.enc` and `.master.key`.
/// When `AUTOGRAM_DATA_DIR` is explicitly set (prod or test sandbox), isolates
/// secrets inside `<data_root>/secrets` so test sandboxes never touch `%APPDATA%`.
/// In installed release mode (no `AUTOGRAM_DATA_DIR`), keeps `%APPDATA%/<app_id>`
/// directly for 100% backward compatibility with existing user installs.
pub fn resolve_secrets_dir(app: Option<&AppHandle>) -> PathBuf {
    if let Some(env_dir) = non_empty_env("AUTOGRAM_DATA_DIR") {
        let dir = env_dir.join("secrets");
        let _ = fs::create_dir_all(&dir);
        return dir;
    }
    let dir = resolve_data_root(app);
    let _ = fs::create_dir_all(&dir);
    dir
}

pub fn resolve_cache_dir(app: Option<&AppHandle>) -> PathBuf {
    let dir = resolve_data_root(app).join("cache");
    let _ = fs::create_dir_all(&dir);
    dir
}

pub fn resolve_temp_dir(app: Option<&AppHandle>) -> PathBuf {
    let dir = resolve_data_root(app).join("temp");
    let _ = fs::create_dir_all(&dir);
    dir
}

pub fn resolve_logs_dir(app: Option<&AppHandle>) -> PathBuf {
    let dir = resolve_data_root(app).join("logs");
    let _ = fs::create_dir_all(&dir);
    dir
}

pub fn resolve_plugins_dir(app: Option<&AppHandle>) -> PathBuf {
    let dir = resolve_data_root(app).join("plugins");
    let _ = fs::create_dir_all(&dir);
    dir
}

/// Locate a self-contained bundled binary inside Tauri's `resource_dir()`
/// (e.g. `ffmpeg.exe`, `ffprobe.exe`, `yt-dlp.exe`) so installed releases work
/// immediately with zero additional downloads.
pub fn resolve_bundled_binary(
    app: &AppHandle,
    plugin_name: &str,
    exe_name: &str,
) -> Option<PathBuf> {
    let resource = app.path().resource_dir().ok()?;
    let candidates = [
        resource.join("plugins").join(plugin_name).join("bin").join(exe_name),
        resource.join("plugins").join(plugin_name).join(exe_name),
        resource.join(plugin_name).join("bin").join(exe_name),
        resource.join(plugin_name).join(exe_name),
        // Tauri 2 on Windows may preserve `_up_` segments for `../../plugins/...`
        resource
            .join("_up_")
            .join("_up_")
            .join("plugins")
            .join(plugin_name)
            .join("bin")
            .join(exe_name),
        resource
            .join("_up_")
            .join("_up_")
            .join("plugins")
            .join(plugin_name)
            .join(exe_name),
    ];
    candidates.into_iter().find(|p| p.is_file())
}

/// Locate an asset binary from `AUTOGRAM_ASSETS_DIR` (dev/local build assets)
/// or standard `E:\Data\AutoGram-Data\assets`.
pub fn resolve_local_asset_binary(sub_dir: &str, exe_name: &str) -> Option<PathBuf> {
    let mut roots: Vec<PathBuf> = Vec::new();
    if let Some(env_assets) = non_empty_env("AUTOGRAM_ASSETS_DIR") {
        roots.push(env_assets);
    }
    #[cfg(windows)]
    {
        roots.push(PathBuf::from(r"E:\Data\AutoGram-Data\assets"));
    }
    for root in roots {
        for cand in [
            root.join(sub_dir).join(exe_name),
            root.join(sub_dir).join("bin").join(exe_name),
            root.join(exe_name),
        ] {
            if cand.is_file() {
                return Some(cand);
            }
        }
    }
    None
}

/// Helper for tests or tools that pass a path hint.
pub fn ensure_parent_dir(path: &Path) {
    if let Some(parent) = path.parent() {
        let _ = fs::create_dir_all(parent);
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::sync::Mutex;

    static ENV_LOCK: Mutex<()> = Mutex::new(());

    #[test]
    fn autogram_data_dir_isolates_all_subpaths() {
        let _guard = ENV_LOCK.lock().unwrap();
        let prev_data = std::env::var("AUTOGRAM_DATA_DIR").ok();
        let prev_sess = std::env::var("AUTOGRAM_SESSIONS_DIR").ok();
        let prev_db = std::env::var("AUTOGRAM_DB_PATH").ok();

        let tmp = std::env::temp_dir().join("autogram_data_paths_unit_test");
        let _ = fs::remove_dir_all(&tmp);

        std::env::set_var("AUTOGRAM_DATA_DIR", tmp.display().to_string());
        std::env::remove_var("AUTOGRAM_SESSIONS_DIR");
        std::env::remove_var("AUTOGRAM_DB_PATH");

        assert_eq!(resolve_data_root(None), tmp);
        assert_eq!(resolve_sessions_dir(None), tmp.join("sessions"));
        assert_eq!(
            resolve_db_path(),
            tmp.join("database").join("telegram_migrator.db")
        );
        assert_eq!(resolve_secrets_dir(None), tmp.join("secrets"));
        assert_eq!(resolve_cache_dir(None), tmp.join("cache"));
        assert_eq!(resolve_temp_dir(None), tmp.join("temp"));
        assert_eq!(resolve_logs_dir(None), tmp.join("logs"));

        // Restore env
        match prev_data {
            Some(v) => std::env::set_var("AUTOGRAM_DATA_DIR", v),
            None => std::env::remove_var("AUTOGRAM_DATA_DIR"),
        }
        match prev_sess {
            Some(v) => std::env::set_var("AUTOGRAM_SESSIONS_DIR", v),
            None => std::env::remove_var("AUTOGRAM_SESSIONS_DIR"),
        }
        match prev_db {
            Some(v) => std::env::set_var("AUTOGRAM_DB_PATH", v),
            None => std::env::remove_var("AUTOGRAM_DB_PATH"),
        }
        let _ = fs::remove_dir_all(&tmp);
    }
}
