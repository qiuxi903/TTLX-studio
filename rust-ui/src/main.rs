#![cfg_attr(not(debug_assertions), windows_subsystem = "windows")]
#![allow(dead_code, deprecated)]

mod app;
mod bridge;
mod models;
mod theme;

use app::TtlxApp;
use eframe::egui;

fn main() -> eframe::Result<()> {
    let options = eframe::NativeOptions {
        viewport: egui::ViewportBuilder::default()
            .with_title("TTLX Studio · 智能练习助手")
            .with_inner_size([1360.0, 860.0])
            .with_min_inner_size([1120.0, 720.0])
            .with_app_id("ttlx-studio"),
        ..Default::default()
    };
    eframe::run_native("TTLX Studio", options, Box::new(|cc| Ok(Box::new(TtlxApp::new(cc)))))
}
