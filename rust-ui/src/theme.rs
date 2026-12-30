//! Light theme inspired by the DeepSeek desktop / DSH look:
//! white surfaces, soft cool-grey canvas, hairline borders and a calm blue accent.

use eframe::egui::{self, Color32, FontFamily, FontId, Stroke, TextStyle};

// ---- Canvas & surfaces
pub const BG: Color32 = Color32::from_rgb(246, 247, 250);
pub const SIDEBAR: Color32 = Color32::from_rgb(252, 252, 253);
pub const CARD: Color32 = Color32::from_rgb(255, 255, 255);
pub const CARD_ALT: Color32 = Color32::from_rgb(244, 246, 250);
pub const INPUT: Color32 = Color32::from_rgb(243, 245, 249);
pub const BORDER: Color32 = Color32::from_rgb(231, 234, 241);
pub const BORDER_STRONG: Color32 = Color32::from_rgb(216, 221, 232);
pub const TEXT: Color32 = Color32::from_rgb(29, 35, 48);
pub const TEXT_SOFT: Color32 = Color32::from_rgb(74, 85, 104);
pub const MUTED: Color32 = Color32::from_rgb(104, 115, 134);
pub const FAINT: Color32 = Color32::from_rgb(149, 158, 175);

// ---- Brand & semantic accents (dark enough for text on white)
pub const ACCENT: Color32 = Color32::from_rgb(77, 107, 254);
pub const ACCENT_HOVER: Color32 = Color32::from_rgb(61, 92, 240);
pub const ACCENT_PRESSED: Color32 = Color32::from_rgb(51, 80, 220);
pub const ACCENT_LIGHT: Color32 = Color32::from_rgb(61, 90, 232);
pub const ACCENT_SOFT: Color32 = Color32::from_rgb(238, 242, 255);
pub const ACCENT_SOFT_HOVER: Color32 = Color32::from_rgb(229, 235, 255);
pub const CYAN: Color32 = Color32::from_rgb(8, 145, 178);
pub const VIOLET: Color32 = Color32::from_rgb(124, 92, 250);
pub const GREEN: Color32 = Color32::from_rgb(5, 150, 105);
pub const AMBER: Color32 = Color32::from_rgb(194, 120, 3);
pub const RED: Color32 = Color32::from_rgb(220, 55, 66);
pub const PINK: Color32 = Color32::from_rgb(219, 39, 119);

// ---- Soft semantic surfaces
pub const BLUE_SOFT: Color32 = Color32::from_rgb(238, 243, 255);
pub const BLUE_SOFT_BORDER: Color32 = Color32::from_rgb(211, 222, 255);
pub const GREEN_SOFT: Color32 = Color32::from_rgb(236, 253, 245);
pub const GREEN_SOFT_BORDER: Color32 = Color32::from_rgb(178, 235, 214);
pub const AMBER_SOFT: Color32 = Color32::from_rgb(255, 248, 232);
pub const AMBER_SOFT_BORDER: Color32 = Color32::from_rgb(250, 220, 160);
pub const RED_SOFT: Color32 = Color32::from_rgb(254, 242, 243);
pub const RED_SOFT_BORDER: Color32 = Color32::from_rgb(250, 203, 207);
pub const VIOLET_SOFT: Color32 = Color32::from_rgb(244, 242, 255);
pub const VIOLET_SOFT_BORDER: Color32 = Color32::from_rgb(221, 214, 254);
pub const CYAN_SOFT: Color32 = Color32::from_rgb(236, 250, 253);
pub const CYAN_SOFT_BORDER: Color32 = Color32::from_rgb(190, 232, 240);

pub fn setup_fonts(ctx: &egui::Context) {
    let mut fonts = egui::FontDefinitions::default();
    // Latin / numerals: Segoe UI. Chinese: Microsoft YaHei (fallback DengXian).
    if let Ok(bytes) = std::fs::read(r"C:\Windows\Fonts\segoeui.ttf") {
        if bytes.len() > 1024 {
            fonts.font_data.insert("ttlx_latin".to_owned(), egui::FontData::from_owned(bytes).into());
            fonts.families.entry(FontFamily::Proportional).or_default().insert(0, "ttlx_latin".to_owned());
        }
    }
    let mut cjk: Option<Vec<u8>> = None;
    for path in [r"C:\Windows\Fonts\msyh.ttc", r"C:\Windows\Fonts\Deng.ttf", r"C:\Windows\Fonts\simhei.ttf"] {
        if let Ok(bytes) = std::fs::read(path) {
            if bytes.len() > 1024 {
                cjk = Some(bytes);
                break;
            }
        }
    }
    if let Some(bytes) = cjk {
        fonts.font_data.insert("ttlx_cjk".to_owned(), egui::FontData::from_owned(bytes).into());
        let prop = fonts.families.entry(FontFamily::Proportional).or_default();
        let at = if prop.first().map(|s| s == "ttlx_latin").unwrap_or(false) { 1 } else { 0 };
        prop.insert(at, "ttlx_cjk".to_owned());
        let mono = fonts.families.entry(FontFamily::Monospace).or_default();
        mono.push("ttlx_cjk".to_owned());
    }
    if let Ok(bytes) = std::fs::read(r"C:\Windows\Fonts\consola.ttf") {
        if bytes.len() > 1024 {
            fonts.font_data.insert("ttlx_mono".to_owned(), egui::FontData::from_owned(bytes).into());
            fonts.families.entry(FontFamily::Monospace).or_default().insert(0, "ttlx_mono".to_owned());
        }
    }
    ctx.set_fonts(fonts);
}

pub fn setup_style(ctx: &egui::Context) {
    // Pin light mode so a dark Windows system theme cannot replace our visuals.
    ctx.set_theme(egui::ThemePreference::Light);
    let mut style = (*ctx.style()).clone();
    style.visuals = egui::Visuals::light();
    style.visuals.override_text_color = Some(TEXT);
    style.visuals.panel_fill = BG;
    style.visuals.window_fill = CARD;
    style.visuals.extreme_bg_color = INPUT;
    style.visuals.faint_bg_color = CARD_ALT;
    style.visuals.code_bg_color = INPUT;
    style.visuals.window_stroke = Stroke::new(1.0, BORDER);
    style.visuals.window_rounding = egui::Rounding::same(14.0);
    style.visuals.menu_rounding = egui::Rounding::same(10.0);
    style.visuals.window_shadow = egui::epaint::Shadow {
        offset: egui::vec2(0.0, 8.0),
        blur: 24.0,
        spread: 0.0,
        color: Color32::from_rgba_unmultiplied(15, 23, 42, 26),
    };
    style.visuals.popup_shadow = egui::epaint::Shadow {
        offset: egui::vec2(0.0, 6.0),
        blur: 18.0,
        spread: 0.0,
        color: Color32::from_rgba_unmultiplied(15, 23, 42, 24),
    };

    let w = &mut style.visuals.widgets;
    w.noninteractive.bg_fill = CARD;
    w.noninteractive.weak_bg_fill = CARD_ALT;
    w.noninteractive.bg_stroke = Stroke::new(1.0, BORDER);
    w.noninteractive.fg_stroke = Stroke::new(1.0, TEXT);
    w.noninteractive.rounding = egui::Rounding::same(10.0);
    w.noninteractive.expansion = 0.0;

    w.inactive.bg_fill = Color32::WHITE;
    w.inactive.weak_bg_fill = Color32::from_rgb(245, 247, 250);
    w.inactive.bg_stroke = Stroke::new(1.0, BORDER_STRONG);
    w.inactive.fg_stroke = Stroke::new(1.0, TEXT);
    w.inactive.rounding = egui::Rounding::same(9.0);
    w.inactive.expansion = 0.0;

    w.hovered.bg_fill = Color32::from_rgb(244, 247, 255);
    w.hovered.weak_bg_fill = Color32::from_rgb(240, 244, 255);
    w.hovered.bg_stroke = Stroke::new(1.0, ACCENT);
    w.hovered.fg_stroke = Stroke::new(1.0, TEXT);
    w.hovered.rounding = egui::Rounding::same(9.0);
    w.hovered.expansion = 0.0;

    w.active.bg_fill = Color32::from_rgb(232, 238, 255);
    w.active.weak_bg_fill = Color32::from_rgb(232, 238, 255);
    w.active.bg_stroke = Stroke::new(1.0, ACCENT);
    w.active.fg_stroke = Stroke::new(1.0, TEXT);
    w.active.rounding = egui::Rounding::same(9.0);
    w.active.expansion = 0.0;

    w.open.bg_fill = Color32::from_rgb(245, 247, 250);
    w.open.weak_bg_fill = Color32::from_rgb(245, 247, 250);
    w.open.bg_stroke = Stroke::new(1.0, BORDER_STRONG);
    w.open.fg_stroke = Stroke::new(1.0, TEXT);
    w.open.rounding = egui::Rounding::same(9.0);

    style.visuals.selection.bg_fill = Color32::from_rgb(232, 239, 255);
    style.visuals.selection.stroke = Stroke::new(1.0, ACCENT);
    style.visuals.hyperlink_color = ACCENT;
    style.visuals.warn_fg_color = AMBER;
    style.visuals.error_fg_color = RED;
    style.visuals.text_cursor.stroke = Stroke::new(1.6, ACCENT);

    style.spacing.item_spacing = egui::vec2(8.0, 8.0);
    style.spacing.button_padding = egui::vec2(14.0, 8.0);
    style.spacing.interact_size = egui::vec2(40.0, 34.0);
    style.spacing.menu_margin = egui::Margin::same(6.0);
    style.spacing.scroll.bar_width = 6.0;
    style.spacing.scroll.floating = true;
    style.spacing.scroll.bar_inner_margin = 2.0;
    style.spacing.scroll.bar_outer_margin = 2.0;
    style.text_styles = [
        (TextStyle::Heading, FontId::new(24.0, FontFamily::Proportional)),
        (TextStyle::Body, FontId::new(14.5, FontFamily::Proportional)),
        (TextStyle::Button, FontId::new(14.0, FontFamily::Proportional)),
        (TextStyle::Small, FontId::new(12.0, FontFamily::Proportional)),
        (TextStyle::Monospace, FontId::new(13.0, FontFamily::Monospace)),
    ]
    .into();
    ctx.set_style(style);
}

/// White card used for every content block. Subtle border + soft shadow, no heavy chrome.
pub fn card_frame() -> egui::Frame {
    egui::Frame::none()
        .fill(CARD)
        .rounding(egui::Rounding::same(14.0))
        .inner_margin(egui::Margin::same(20.0))
        .stroke(Stroke::new(1.0, BORDER))
        .shadow(egui::epaint::Shadow {
            offset: egui::vec2(0.0, 1.0),
            blur: 3.0,
            spread: 0.0,
            color: Color32::from_rgba_unmultiplied(15, 23, 42, 10),
        })
}

/// Quiet inset surface (info tiles, log panels, small callouts).
pub fn soft_frame() -> egui::Frame {
    egui::Frame::none()
        .fill(Color32::from_rgb(247, 248, 251))
        .rounding(egui::Rounding::same(10.0))
        .inner_margin(egui::Margin::same(12.0))
        .stroke(Stroke::new(1.0, Color32::from_rgb(237, 240, 245)))
}

/// Soft tinted callout frame with a border in the same hue.
pub fn tinted_frame(fill: Color32, border: Color32) -> egui::Frame {
    egui::Frame::none()
        .fill(fill)
        .rounding(egui::Rounding::same(11.0))
        .inner_margin(egui::Margin::same(14.0))
        .stroke(Stroke::new(1.0, border))
}

pub fn chip(ui: &mut egui::Ui, text: &str, color: Color32) {
    let galley = ui.painter().layout_no_wrap(text.to_string(), FontId::new(12.0, FontFamily::Proportional), color);
    let size = galley.size() + egui::vec2(18.0, 8.0);
    let (rect, _) = ui.allocate_exact_size(size, egui::Sense::hover());
    ui.painter().rect_filled(rect, egui::Rounding::same(20.0), Color32::from_rgba_unmultiplied(color.r(), color.g(), color.b(), 20));
    ui.painter().rect_stroke(rect, egui::Rounding::same(20.0), Stroke::new(1.0, Color32::from_rgba_unmultiplied(color.r(), color.g(), color.b(), 58)));
    ui.painter().galley(rect.min + egui::vec2(9.0, 4.0), galley, color);
}

/// Like [`egui::Ui::columns`] but with a normal (non-justified) vertical layout.
///
/// `Ui::columns` creates each column with `Layout::top_down_justified`, which
/// makes every wrapped label inside a card stretch its glyph spacing to fill
/// the line (visible as huge gaps between Chinese characters).  This variant
/// keeps the same geometry but uses plain left-aligned layout so wrapped text
/// looks normal.
pub fn l_columns<R>(ui: &mut egui::Ui, num_columns: usize, add_contents: impl FnOnce(&mut [egui::Ui]) -> R) -> R {
    let num_columns = num_columns.max(1);
    let spacing = ui.spacing().item_spacing.x;
    let total_spacing = spacing * (num_columns as f32 - 1.0);
    let column_width = ((ui.available_width() - total_spacing) / (num_columns as f32)).max(32.0);
    let top_left = ui.cursor().min;
    let bottom = ui.max_rect().bottom();
    let mut cols: Vec<egui::Ui> = (0..num_columns)
        .map(|idx| {
            let pos = top_left + egui::vec2(idx as f32 * (column_width + spacing), 0.0);
            let rect = egui::Rect::from_min_max(pos, egui::pos2(pos.x + column_width, bottom));
            ui.new_child(
                egui::UiBuilder::new()
                    .max_rect(rect)
                    .layout(egui::Layout::top_down(egui::Align::LEFT)),
            )
        })
        .collect();
    let ret = add_contents(&mut cols);
    let mut max_bottom = top_left.y;
    for col in &cols {
        max_bottom = max_bottom.max(col.min_rect().bottom());
    }
    // Advance the parent cursor once for the whole row. Advancing per column
    // would move the cursor down repeatedly and leave a gap below the row.
    let union = egui::Rect::from_min_max(
        top_left,
        egui::pos2(top_left.x + ui.available_width().max(column_width), max_bottom),
    );
    ui.advance_cursor_after_rect(union);
    ret
}
