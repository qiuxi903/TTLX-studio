// Shared layout kit for the reworked Smart Answer / AI Monitor / MySQL pages.
// Included from app.rs (shares private state and helpers).
//
// Design rules:
// - one white panel per functional region, 16px inner padding, 12px rhythm between panels
// - toolbars keep the primary action in the top-right corner; steps live on their own row
// - two-pane workspaces fill the remaining window height instead of stacking cards
// - every list row is a real click target with a clear selected / hover state

fn l_panel(pad: f32) -> egui::Frame {
    egui::Frame::none()
        .fill(CARD)
        .rounding(egui::Rounding::same(14.0))
        .inner_margin(egui::Margin::same(pad))
        .stroke(Stroke::new(1.0_f32, BORDER))
        .shadow(egui::epaint::Shadow {
            offset: egui::vec2(0.0, 1.0),
            blur: 3.0,
            spread: 0.0,
            color: Color32::from_rgba_unmultiplied(15, 23, 42, 9),
        })
}

/// Quiet inset surface used for meta strips and read-only text blocks.
fn l_inset() -> egui::Frame {
    egui::Frame::none()
        .fill(Color32::from_rgb(247, 248, 251))
        .rounding(egui::Rounding::same(10.0))
        .inner_margin(egui::Margin::symmetric(12.0, 9.0))
        .stroke(Stroke::new(1.0_f32, Color32::from_rgb(237, 240, 245)))
}

fn l_alpha(color: Color32, alpha: u8) -> Color32 {
    Color32::from_rgba_unmultiplied(color.r(), color.g(), color.b(), alpha)
}

/// Nested section card used inside manager pages (settings / keys / models).
/// Slightly greyer than the page panel so each block has a visible boundary.
fn l_section(pad: f32) -> egui::Frame {
    egui::Frame::none()
        .fill(Color32::from_rgb(250, 251, 253))
        .rounding(egui::Rounding::same(12.0))
        .inner_margin(egui::Margin::same(pad))
        .stroke(Stroke::new(1.0_f32, BORDER))
}

/// Segmented control ("pill tabs"). Returns the newly selected value when it changed.
fn l_segmented(ui: &mut egui::Ui, _id: &str, options: &[(&str, &str)], current: &str) -> Option<String> {
    let mut clicked: Option<String> = None;
    ui.horizontal(|ui| {
        egui::Frame::none()
            .fill(Color32::from_rgb(240, 243, 248))
            .rounding(egui::Rounding::same(10.0))
            .inner_margin(egui::Margin::same(3.0))
            .stroke(Stroke::new(1.0_f32, BORDER))
            .show(ui, |ui| {
                ui.spacing_mut().item_spacing = egui::vec2(2.0, 2.0);
                for (value, label) in options {
                    let on = current == *value;
                    let color = if on { ACCENT_LIGHT } else { TEXT_SOFT };
                    let text = if on {
                        RichText::new(*label).size(12.6).strong().color(color)
                    } else {
                        RichText::new(*label).size(12.6).color(color)
                    };
                    let w = ui
                        .fonts(|f| f.layout_no_wrap(label.to_string(), FontId::new(12.6, FontFamily::Proportional), color).size().x)
                        + 22.0;
                    let btn = egui::Button::new(text)
                        .fill(if on { Color32::WHITE } else { Color32::TRANSPARENT })
                        .stroke(if on { Stroke::new(1.0_f32, BORDER_STRONG) } else { Stroke::NONE })
                        .rounding(egui::Rounding::same(7.0))
                        .min_size(egui::vec2(w, 26.0));
                    if ui.add(btn).on_hover_cursor(egui::CursorIcon::PointingHand).clicked() && !on {
                        clicked = Some((*value).to_string());
                    }
                }
            });
    });
    clicked
}

/// Circular glyph badge used in panel headers.
fn l_badge(ui: &mut egui::Ui, glyph: &str, color: Color32) {
    let (rect, _) = ui.allocate_exact_size(egui::vec2(28.0, 28.0), Sense::hover());
    ui.painter().circle_filled(rect.center(), 14.0, l_alpha(color, 24));
    ui.painter().text(rect.center(), Align2::CENTER_CENTER, glyph, FontId::new(12.6_f32, FontFamily::Proportional), color);
}

/// Compact secondary action for list rows (26px tall, minimal chrome).
fn l_tiny_btn(ui: &mut egui::Ui, text: &str, enabled: bool) -> egui::Response {
    let w = ui
        .fonts(|f| f.layout_no_wrap(text.to_string(), FontId::new(11.6, FontFamily::Proportional), TEXT).size().x)
        + 16.0;
    ui.add_enabled(
        enabled,
        egui::Button::new(RichText::new(text).size(11.6).color(TEXT_SOFT))
            .fill(Color32::WHITE)
            .stroke(Stroke::new(1.0_f32, BORDER_STRONG))
            .rounding(egui::Rounding::same(6.0))
            .min_size(egui::vec2(w.max(36.0), 24.0)),
    )
    .on_hover_cursor(egui::CursorIcon::PointingHand)
}

/// Centered empty state: tinted circle glyph, title and one guidance paragraph.
fn l_empty_state(ui: &mut egui::Ui, glyph: &str, title: &str, body: &str, accent: Color32) {
    ui.vertical_centered(|ui| {
        ui.add_space(16.0);
        let (rect, _) = ui.allocate_exact_size(egui::vec2(46.0, 46.0), Sense::hover());
        ui.painter().circle_filled(rect.center(), 23.0, l_alpha(accent, 22));
        ui.painter().text(rect.center(), Align2::CENTER_CENTER, glyph, FontId::new(18.0_f32, FontFamily::Proportional), accent);
        ui.add_space(8.0);
        ui.label(RichText::new(title).size(14.4).strong().color(TEXT_SOFT));
        ui.add_space(3.0);
        ui.add(egui::Label::new(RichText::new(body).size(12.2).color(MUTED)).wrap());
    });
}

/// Two child UIs side by side: fixed-width left column, remaining width on the right.
/// Both use plain top-down left-aligned layout so wrapped Chinese text keeps normal spacing.
fn l_split(ui: &mut egui::Ui, left_width: f32, spacing: f32, add_contents: impl FnOnce(&mut egui::Ui, &mut egui::Ui)) {
    let total_w = ui.available_width();
    let left_w = left_width.min((total_w - spacing - 240.0).max(140.0)).max(120.0);
    let right_w = (total_w - left_w - spacing).max(200.0);
    let top_left = ui.cursor().min;
    let bottom = ui.max_rect().bottom();
    let left_rect = egui::Rect::from_min_max(top_left, egui::pos2(top_left.x + left_w, bottom));
    let right_rect = egui::Rect::from_min_max(egui::pos2(top_left.x + left_w + spacing, top_left.y), egui::pos2(top_left.x + left_w + spacing + right_w, bottom));
    let mut left = ui.new_child(
        egui::UiBuilder::new()
            .max_rect(left_rect)
            .layout(Layout::top_down(Align::LEFT)),
    );
    let mut right = ui.new_child(
        egui::UiBuilder::new()
            .max_rect(right_rect)
            .layout(Layout::top_down(Align::LEFT)),
    );
    add_contents(&mut left, &mut right);
    let max_bottom = left.min_rect().bottom().max(right.min_rect().bottom());
    let union = egui::Rect::from_min_max(top_left, egui::pos2(top_left.x + total_w, max_bottom));
    ui.advance_cursor_after_rect(union);
}

/// Small rounded text pill painted directly on a painter. Returns its width.
fn l_paint_pill(painter: &egui::Painter, top_left: egui::Pos2, text: &str, fg: Color32, bg: Color32) -> f32 {
    let galley = painter.layout_no_wrap(text.to_string(), FontId::new(11.4_f32, FontFamily::Proportional), fg);
    let w = galley.size().x + 14.0;
    let h = 20.0;
    let rect = egui::Rect::from_min_size(top_left, egui::vec2(w, h));
    painter.rect_filled(rect, egui::Rounding::same(10.0), bg);
    painter.galley(egui::pos2(top_left.x + 7.0, top_left.y + (h - galley.size().y) * 0.5), galley, fg);
    w
}

/// Titled read-only text block with its own scroll area (live reasoning / answer).
fn l_text_block(ui: &mut egui::Ui, title: &str, hint: &str, color: Color32, fill: Color32, border: Color32, text: &str, max_h: f32, scroll_id: &str, stick_bottom: bool) {
    ui.horizontal(|ui| {
        ui.label(RichText::new(title).size(12.6).strong().color(color));
        if !hint.is_empty() {
            ui.label(RichText::new(hint).size(11.2).color(FAINT));
        }
    });
    ui.add_space(3.0);
    egui::Frame::none()
        .fill(fill)
        .rounding(egui::Rounding::same(10.0))
        .inner_margin(egui::Margin::same(12.0))
        .stroke(Stroke::new(1.0_f32, border))
        .show(ui, |ui| {
            ui.set_min_width(ui.available_width());
            let mut sa = egui::ScrollArea::vertical().id_source(scroll_id).max_height(max_h.max(60.0));
            if stick_bottom {
                sa = sa.stick_to_bottom(true);
            }
            sa.show(ui, |ui| {
                ui.add(egui::Label::new(RichText::new(text).size(12.2).color(TEXT_SOFT)).wrap());
            });
        });
}

/// Same visual block without an inner scroll (put it inside one outer scroll).
fn l_text_block_plain(ui: &mut egui::Ui, title: &str, hint: &str, color: Color32, fill: Color32, border: Color32, text: &str) {
    ui.horizontal(|ui| {
        ui.label(RichText::new(title).size(12.6).strong().color(color));
        if !hint.is_empty() {
            ui.label(RichText::new(hint).size(11.2).color(FAINT));
        }
    });
    ui.add_space(3.0);
    egui::Frame::none()
        .fill(fill)
        .rounding(egui::Rounding::same(10.0))
        .inner_margin(egui::Margin::same(12.0))
        .stroke(Stroke::new(1.0_f32, border))
        .show(ui, |ui| {
            ui.set_min_width(ui.available_width());
            ui.add(egui::Label::new(RichText::new(text).size(12.2).color(TEXT_SOFT)).wrap());
        });
}

/// Thin status dot + label used in compact toolbar rows.
fn l_dot(ui: &mut egui::Ui, color: Color32) {
    let (rect, _) = ui.allocate_exact_size(egui::vec2(10.0, 10.0), Sense::hover());
    ui.painter().circle_filled(rect.center(), 4.0, color);
}
