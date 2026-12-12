#![cfg_attr(not(debug_assertions), windows_subsystem = "windows")]

use serde::Serialize;
use std::io::{BufRead, BufReader, Write};
use std::process::{Child, ChildStdin, ChildStdout, Command, Stdio};
use std::sync::{atomic::{AtomicBool, Ordering}, Mutex, OnceLock};
use std::time::Duration;
#[cfg(target_os = "windows")]
use std::os::windows::process::CommandExt;
use tauri::Manager;
use tauri::{Emitter, WebviewUrl, WebviewWindowBuilder};

#[derive(Serialize, serde::Deserialize)]
struct ResultData { bestmove: String, san: String, score: String, depth: u32, pv: Vec<String>, from: String, to: String, message: String }

struct DetectorProcess { child: Child, stdin: ChildStdin, stdout: BufReader<ChildStdout> }
static DETECTOR: OnceLock<Mutex<Option<DetectorProcess>>> = OnceLock::new();
static INITIAL_CAPTURE: AtomicBool = AtomicBool::new(false);

fn engine_command(app: &tauri::AppHandle) -> Command {
    let bundled = app.path().resource_dir().ok().and_then(|p| [p.join("tchess-engine.exe"), p.join("resources").join("tchess-engine.exe")].into_iter().find(|candidate| candidate.exists()));
    if let Some(path) = bundled { Command::new(path) } else { let mut c = Command::new("python"); c.args(["-m", "tchess_engine"]); c }
}

fn call_engine(app: &tauri::AppHandle, payload: serde_json::Value) -> Result<Vec<u8>, String> {
    let mut command = engine_command(app);
    #[cfg(target_os = "windows")]
    command.creation_flags(0x08000000);
    let mut child = command.stdin(Stdio::piped()).stdout(Stdio::piped()).stderr(Stdio::null()).spawn().map_err(|e| e.to_string())?;
    let mut input = child.stdin.take().ok_or("engine stdin unavailable")?;
    writeln!(input, "{}", payload).map_err(|e| e.to_string())?;
    drop(input);
    let output = child.wait_with_output().map_err(|e| e.to_string())?;
    if !output.status.success() { return Err(String::from_utf8_lossy(&output.stderr).to_string()); }
    Ok(output.stdout)
}

fn call_detector(app: &tauri::AppHandle, payload: serde_json::Value) -> Result<Vec<u8>, String> {
    let slot = DETECTOR.get_or_init(|| Mutex::new(None));
    let mut guard = slot.lock().map_err(|_| "detector lock unavailable")?;
    if guard.is_none() {
        let mut command = engine_command(app);
        #[cfg(target_os = "windows")]
        command.creation_flags(0x08000000);
        let mut child = command.stdin(Stdio::piped()).stdout(Stdio::piped()).stderr(Stdio::null()).spawn().map_err(|e| e.to_string())?;
        let stdin = child.stdin.take().ok_or("detector stdin unavailable")?;
        let stdout = child.stdout.take().ok_or("detector stdout unavailable")?;
        *guard = Some(DetectorProcess { child, stdin, stdout: BufReader::new(stdout) });
    }
    let detector = guard.as_mut().ok_or("detector did not start")?;
    if writeln!(detector.stdin, "{}", payload).and_then(|_| detector.stdin.flush()).is_err() {
        let _ = detector.child.kill(); *guard = None; return Err("detector process stopped".into());
    }
    let mut line = String::new();
    if detector.stdout.read_line(&mut line).is_err() || line.trim().is_empty() {
        let _ = detector.child.kill(); *guard = None; return Err("detector did not respond".into());
    }
    Ok(line.into_bytes())
}

#[tauri::command]
fn analyze(app: tauri::AppHandle, fen: String, depth: u32, multipv: u32, engine: String, maia_model: Option<String>, self_elo: Option<u32>) -> Result<ResultData, String> {
    let payload = serde_json::json!({"op":"analyze","fen":fen,"depth":depth,"multipv":multipv,"engine":engine,"maiaModel":maia_model.unwrap_or_else(|| "5M".into()),"selfElo":self_elo.unwrap_or(1200)});
    serde_json::from_slice(&call_engine(&app, payload)?).map_err(|e| e.to_string())
}

#[tauri::command]
fn detect_board(app: tauri::AppHandle, fen: Option<String>, flipped: Option<bool>) -> Result<serde_json::Value, String> {
    let first_capture = !INITIAL_CAPTURE.swap(true, Ordering::AcqRel) && fen.as_deref().unwrap_or_default().is_empty();
    let main = app.get_webview_window("main");
    if first_capture {
        if let Some(window) = &main { let _ = window.hide(); }
        std::thread::sleep(Duration::from_millis(90));
    }
    let payload = serde_json::json!({"op":"detect_board", "fen":fen.unwrap_or_default(), "flipped":flipped});
    let response = call_detector(&app, payload);
    if first_capture {
        if let Some(window) = &main { let _ = window.show(); }
    }
    serde_json::from_slice(&response.map_err(|e| e.to_string())?).map_err(|e| e.to_string())
}

#[tauri::command]
fn start_monitor() -> String { "Lövhə axtarılır…".into() }
#[tauri::command]
fn select_board() -> String { "Lövhə tapılmadı".into() }
#[tauri::command]
fn set_paused(_paused: bool) {}
#[tauri::command]
fn minimize_window(window: tauri::WebviewWindow) { let _ = window.minimize(); }

#[tauri::command]
fn show_overlay(app: tauri::AppHandle, from: String, to: String, x: f64, y: f64, size: f64, flipped: bool) -> Result<(), String> {
    let overlay = if let Some(window) = app.get_webview_window("overlay") { window } else {
        WebviewWindowBuilder::new(&app, "overlay", WebviewUrl::App("overlay.html".into()))
            .title("TCHESS arrow").decorations(false).transparent(true).always_on_top(true).skip_taskbar(true).resizable(false).focused(false).inner_size(size, size).position(x, y).build().map_err(|e| e.to_string())?
    };
    overlay.set_position(tauri::PhysicalPosition::new(x, y)).map_err(|e| e.to_string())?;
    overlay.set_size(tauri::PhysicalSize::new(size, size)).map_err(|e| e.to_string())?;
    overlay.set_ignore_cursor_events(true).map_err(|e| e.to_string())?;
    overlay.show().map_err(|e| e.to_string())?;
    let payload = serde_json::json!({"from":from,"to":to,"flipped":flipped});
    let _ = overlay.emit("arrow", &payload);
    std::thread::sleep(Duration::from_millis(80));
    overlay.emit("arrow", payload).map_err(|e| e.to_string())
}

#[tauri::command]
fn reposition_overlay(app: tauri::AppHandle, x: f64, y: f64, size: f64) -> Result<(), String> {
    if let Some(overlay) = app.get_webview_window("overlay") {
        overlay.set_position(tauri::PhysicalPosition::new(x, y)).map_err(|e| e.to_string())?;
        overlay.set_size(tauri::PhysicalSize::new(size, size)).map_err(|e| e.to_string())?;
    }
    Ok(())
}

#[tauri::command]
fn place_popup(app: tauri::AppHandle, board_x: f64, board_y: f64, board_size: f64) -> Result<(), String> {
    let window = app.get_webview_window("main").ok_or("main window unavailable")?;
    let monitor = window.current_monitor().map_err(|e| e.to_string())?.or_else(|| app.primary_monitor().ok().flatten()).ok_or("monitor unavailable")?;
    let monitor_pos = monitor.position();
    let monitor_size = monitor.size();
    let popup = window.outer_size().map_err(|e| e.to_string())?;
    let sw = monitor_size.width as i32;
    let sh = monitor_size.height as i32;
    let pw = popup.width as i32;
    let ph = popup.height as i32;
    let ox = monitor_pos.x;
    let oy = monitor_pos.y;
    let candidates = [
        (ox + 16, oy + 16),
        (ox + sw - pw - 16, oy + 16),
        (ox + 16, oy + sh - ph - 48),
        (ox + sw - pw - 16, oy + sh - ph - 48),
    ];
    let overlaps = |px: i32, py: i32| {
        let bx = board_x as i32;
        let by = board_y as i32;
        let bs = board_size as i32;
        px < bx + bs && px + pw > bx && py < by + bs && py + ph > by
    };
    let (x, y) = candidates.iter().copied().find(|(x, y)| !overlaps(*x, *y)).unwrap_or(candidates[1]);
    window.set_position(tauri::PhysicalPosition::new(x, y)).map_err(|e| e.to_string())
}

#[tauri::command]
fn hide_overlay(app: tauri::AppHandle) { if let Some(window) = app.get_webview_window("overlay") { let _ = window.hide(); } }

fn main() {
    tauri::Builder::default().invoke_handler(tauri::generate_handler![analyze, detect_board, start_monitor, select_board, set_paused, minimize_window, show_overlay, reposition_overlay, place_popup, hide_overlay]).run(tauri::generate_context!()).expect("TCHESS failed to start");
}
