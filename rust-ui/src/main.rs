#![cfg_attr(not(debug_assertions), windows_subsystem = "windows")]
#![allow(dead_code, deprecated)]

mod app;
mod bridge;
mod models;
mod theme;

use app::TtlxApp;
use eframe::egui;

fn main() -> eframe::Result<()> {
    let mut viewport = egui::ViewportBuilder::default()
        .with_title("TTLX Studio · 智能练习助手")
        .with_inner_size([1360.0, 860.0])
        .with_min_inner_size([1120.0, 720.0])
        .with_app_id("ttlx-studio");
    if let Ok(icon) = eframe::icon_data::from_png_bytes(include_bytes!("../assets/logo-256.png")) {
        viewport = viewport.with_icon(icon);
    }
    let options = eframe::NativeOptions { viewport, ..Default::default() };
    eframe::run_native("TTLX Studio", options, Box::new(|cc| Ok(Box::new(TtlxApp::new(cc)))))
}
