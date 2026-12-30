// Light, DeepSeek-desktop-inspired rendering layer.
//
// Included from app.rs so it shares the same module scope and private state.
// All widgets use a strict 8px spacing rhythm and fixed-height rows so columns
// and labels line up cleanly.

// --------------------------------------------------------------------------- shared light widgets

fn l_card(pad: f32) -> egui::Frame {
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

fn l_primary_btn(ui: &mut egui::Ui, text: &str, color: Color32, min_width: f32) -> egui::Response {
    ui.add(
        egui::Button::new(RichText::new(text).size(13.8).strong().color(Color32::WHITE))
            .fill(color)
            .stroke(Stroke::NONE)
            .rounding(egui::Rounding::same(9.0))
            .min_size(egui::vec2(min_width, 36.0)),
    )
    .on_hover_cursor(egui::CursorIcon::PointingHand)
}

fn l_secondary_btn(ui: &mut egui::Ui, text: &str, min_width: f32) -> egui::Response {
    ui.add(
        egui::Button::new(RichText::new(text).size(13.0).color(TEXT_SOFT))
            .fill(Color32::WHITE)
            .stroke(Stroke::new(1.0_f32, BORDER_STRONG))
            .rounding(egui::Rounding::same(9.0))
            .min_size(egui::vec2(min_width, 34.0)),
    )
    .on_hover_cursor(egui::CursorIcon::PointingHand)
}

fn l_outline_accent_btn(ui: &mut egui::Ui, text: &str, min_width: f32) -> egui::Response {
    ui.add(
        egui::Button::new(RichText::new(text).size(13.2).color(ACCENT_LIGHT))
            .fill(Color32::WHITE)
            .stroke(Stroke::new(1.0_f32, Color32::from_rgb(190, 204, 255)))
            .rounding(egui::Rounding::same(9.0))
            .min_size(egui::vec2(min_width, 34.0)),
    )
    .on_hover_cursor(egui::CursorIcon::PointingHand)
}

fn l_small_btn(ui: &mut egui::Ui, text: &str, enabled: bool) -> egui::Response {
    ui.add_enabled(
        enabled,
        egui::Button::new(RichText::new(text).size(12.8).color(TEXT_SOFT))
            .fill(Color32::WHITE)
            .stroke(Stroke::new(1.0_f32, BORDER_STRONG))
            .rounding(egui::Rounding::same(8.0))
            .min_size(egui::vec2(82.0, 30.0)),
    )
    .on_hover_cursor(egui::CursorIcon::PointingHand)
}

fn l_danger_btn(ui: &mut egui::Ui, text: &str, min_width: f32) -> egui::Response {
    ui.add(
        egui::Button::new(RichText::new(text).size(13.8).strong().color(Color32::WHITE))
            .fill(RED)
            .stroke(Stroke::NONE)
            .rounding(egui::Rounding::same(9.0))
            .min_size(egui::vec2(min_width, 36.0)),
    )
    .on_hover_cursor(egui::CursorIcon::PointingHand)
}

/// Custom-drawn checkbox so the checked state is DeepSeek blue with a white tick
/// while the label stays in normal text colour.
fn l_checkbox(ui: &mut egui::Ui, checked: &mut bool, label: &str) -> bool {
    let mut changed = false;
    ui.horizontal(|ui| {
        let (rect, resp) = ui.allocate_exact_size(egui::vec2(18.0, 18.0), Sense::click());
        let resp = resp.on_hover_cursor(egui::CursorIcon::PointingHand);
        let box_rect = egui::Rect::from_center_size(rect.center(), egui::vec2(17.0, 17.0));
        if *checked {
            ui.painter().rect_filled(box_rect, egui::Rounding::same(5.0), ACCENT);
            let stroke = Stroke::new(1.9_f32, Color32::WHITE);
            let c = box_rect.center();
            ui.painter().line_segment([egui::pos2(box_rect.left() + 4.0, c.y + 0.3), egui::pos2(c.x - 1.2, box_rect.bottom() - 4.2)], stroke);
            ui.painter().line_segment([egui::pos2(c.x - 1.2, box_rect.bottom() - 4.2), egui::pos2(box_rect.right() - 4.0, box_rect.top() + 4.4)], stroke);
        } else {
            ui.painter().rect_filled(box_rect, egui::Rounding::same(5.0), Color32::WHITE);
            ui.painter().rect_stroke(box_rect, egui::Rounding::same(5.0), Stroke::new(1.2_f32, if resp.hovered() { ACCENT } else { BORDER_STRONG }));
        }
        if resp.clicked() {
            *checked = !*checked;
            changed = true;
        }
        let text_resp = ui.add(egui::Label::new(RichText::new(label).size(13.2).color(TEXT_SOFT)).sense(Sense::click()));
        if text_resp.clicked() {
            *checked = !*checked;
            changed = true;
        }
    });
    changed
}

/// Fixed-width label column + value column, both left aligned and vertically centred.
fn l_info_row(ui: &mut egui::Ui, label: &str, value: &str, value_color: Color32) {
    // Painter-based two-column row: guarantees the value column starts at the
    // exact same x for every row and both cells are vertically centred.
    // The value is truncated by measured width, so a long path can never paint
    // into a neighbouring card or button.
    const LABEL_W: f32 = 104.0;
    let (rect, _) = ui.allocate_exact_size(egui::vec2(ui.available_width(), 24.0), Sense::hover());
    let left = rect.left_center();
    let label_text = fit_text_width(ui, label, 12.6, LABEL_W - 6.0);
    ui.painter().text(left, Align2::LEFT_CENTER, label_text, FontId::new(12.6_f32, FontFamily::Proportional), MUTED);
    let max_value_w = (rect.width() - LABEL_W - 6.0).max(24.0);
    let fitted = fit_text_width(ui, value, 12.8, max_value_w);
    ui.painter().text(left + egui::vec2(LABEL_W, 0.0), Align2::LEFT_CENTER, fitted, FontId::new(12.8_f32, FontFamily::Proportional), value_color);
}

/// Truncate `text` (adding an ellipsis) so its measured width fits `max_width`.
fn fit_text_width(ui: &egui::Ui, text: &str, size: f32, max_width: f32) -> String {
    let font = FontId::new(size, FontFamily::Proportional);
    let full = ui.fonts(|fonts| fonts.layout_no_wrap(text.to_string(), font.clone(), Color32::WHITE));
    if full.size().x <= max_width {
        return text.to_string();
    }
    let ellipsis = "…";
    let mut out = String::new();
    for ch in text.chars() {
        let candidate = format!("{out}{ch}{ellipsis}");
        let galley = ui.fonts(|fonts| fonts.layout_no_wrap(candidate.clone(), font.clone(), Color32::WHITE));
        if galley.size().x > max_width {
            break;
        }
        out.push(ch);
    }
    if out.is_empty() {
        ellipsis.to_string()
    } else {
        format!("{out}{ellipsis}")
    }
}

fn l_stat_card(ui: &mut egui::Ui, label: &str, value: &str, sub: &str, color: Color32) {
    l_card(16.0).show(ui, |ui| {
        ui.set_min_width(ui.available_width());
        ui.set_min_height(78.0);
        ui.horizontal(|ui| {
            ui.label(RichText::new(label).size(12.6).color(MUTED));
            ui.with_layout(Layout::right_to_left(Align::Center), |ui| {
                let (dot, _) = ui.allocate_exact_size(egui::vec2(9.0, 9.0), Sense::hover());
                ui.painter().circle_filled(dot.center(), 4.2, color);
            });
        });
        ui.add_space(4.0);
        ui.label(RichText::new(value).size(29.0).strong().color(TEXT));
        ui.add_space(1.0);
        ui.label(RichText::new(sub).size(11.5).color(FAINT));
    });
}

fn l_tool_option(ui: &mut egui::Ui, selected: bool, width: f32, icon: &str, title: &str, subtitle: &str, badge: &str) -> egui::Response {
    let (rect, resp) = ui.allocate_exact_size(egui::vec2(width, 68.0), Sense::click());
    let resp = resp.on_hover_cursor(egui::CursorIcon::PointingHand);
    let bg = if selected {
        ACCENT_SOFT
    } else if resp.hovered() {
        Color32::from_rgb(246, 248, 253)
    } else {
        Color32::from_rgb(250, 251, 253)
    };
    ui.painter().rect_filled(rect, egui::Rounding::same(12.0), bg);
    ui.painter().rect_stroke(rect, egui::Rounding::same(12.0), Stroke::new(if selected { 1.5_f32 } else { 1.0_f32 }, if selected { ACCENT } else { BORDER }));
    let icon_rect = egui::Rect::from_min_size(rect.min + egui::vec2(14.0, 14.0), egui::vec2(40.0, 40.0));
    if selected {
        ui.painter().rect_filled(icon_rect, egui::Rounding::same(11.0), ACCENT);
    } else {
        ui.painter().rect_filled(icon_rect, egui::Rounding::same(11.0), CARD_ALT);
    }
    ui.painter().text(icon_rect.center(), Align2::CENTER_CENTER, icon, FontId::new(18.0_f32, FontFamily::Proportional), if selected { Color32::WHITE } else { MUTED });
    ui.painter().text(rect.min + egui::vec2(68.0, 23.0), Align2::LEFT_CENTER, title, FontId::new(15.8_f32, FontFamily::Proportional), if selected { ACCENT_LIGHT } else { TEXT });
    ui.painter().text(rect.min + egui::vec2(68.0, 43.0), Align2::LEFT_CENTER, subtitle, FontId::new(11.6_f32, FontFamily::Proportional), MUTED);
    let tag = if selected { "已选择" } else { badge };
    ui.painter().text(rect.max - egui::vec2(14.0, 18.0), Align2::RIGHT_CENTER, tag, FontId::new(11.0_f32, FontFamily::Proportional), if selected { ACCENT } else { FAINT });
    resp
}

fn l_option_row(ui: &mut egui::Ui, opt: &str, is_pick: bool) {
    let fill = if is_pick { GREEN_SOFT } else { Color32::TRANSPARENT };
    egui::Frame::none()
        .fill(fill)
        .rounding(egui::Rounding::same(8.0))
        .inner_margin(egui::Margin::symmetric(10.0, 6.0))
        .show(ui, |ui| {
            ui.set_min_width(ui.available_width());
            ui.horizontal(|ui| {
                if is_pick {
                    ui.label(RichText::new("√").size(13.0).color(GREEN));
                } else {
                    ui.add_space(12.0);
                }
                ui.label(RichText::new(opt).size(13.3).color(if is_pick { Color32::from_rgb(6, 118, 84) } else { TEXT_SOFT }));
            });
        });
}

fn l_log_color(level: LogLevel) -> Color32 {
    match level {
        LogLevel::Info => TEXT_SOFT,
        LogLevel::Success => GREEN,
        LogLevel::Warn => AMBER,
        LogLevel::Error => RED,
    }
}

fn l_log_mark(level: LogLevel) -> &'static str {
    match level {
        LogLevel::Info => "·",
        LogLevel::Success => "√",
        LogLevel::Warn => "!",
        LogLevel::Error => "×",
    }
}

// --------------------------------------------------------------------------- app pages

impl TtlxApp {
    fn render_sidebar_light(&mut self, ctx: &egui::Context) {
        egui::SidePanel::left("ttlx_sidebar_light")
            .exact_width(228.0)
            .resizable(false)
            .frame(
                egui::Frame::none()
                    .fill(SIDEBAR)
                    .inner_margin(egui::Margin { left: 14.0, right: 14.0, top: 20.0, bottom: 16.0 })
                    .stroke(Stroke::new(1.0_f32, BORDER)),
            )
            .show(ctx, |ui| {
                ui.horizontal(|ui| {
                    if let Some(tex) = &self.logo_tex {
                        ui.add(
                            egui::Image::new(egui::load::SizedTexture::new(tex.id(), egui::vec2(40.0, 40.0)))
                                .fit_to_exact_size(egui::vec2(40.0, 40.0)),
                        );
                    } else {
                        let (rect, _) = ui.allocate_exact_size(egui::vec2(40.0, 40.0), Sense::hover());
                        ui.painter().rect_filled(rect, egui::Rounding::same(11.0), ACCENT);
                        ui.painter().text(rect.center(), Align2::CENTER_CENTER, "T", FontId::new(24.0, FontFamily::Proportional), Color32::WHITE);
                    }
                    ui.add_space(4.0);
                    ui.vertical(|ui| {
                        ui.label(RichText::new("TTLX Studio").size(18.5).strong().color(TEXT));
                        ui.label(RichText::new("智能练习助手").size(11.5).color(MUTED));
                    });
                });
                ui.add_space(24.0);
                ui.horizontal(|ui| {
                    ui.label(RichText::new("工作台").size(11.5).strong().color(FAINT));
                    ui.with_layout(Layout::right_to_left(Align::Center), |ui| {
                        ui.label(RichText::new("WORKSPACE").size(9.5).color(Color32::from_rgb(185, 192, 205)));
                    });
                });
                ui.add_space(4.0);
                let items = [
                    (Tab::Overview, "总览", "Overview", ACCENT),
                    (Tab::Smart, "智能答题", "Agent", GREEN),
                    (Tab::Mysql, "MySQL 实操", "MySQL", Color32::from_rgb(13, 148, 136)),
                    (Tab::Bank, "题库", "Bank", VIOLET),
                    (Tab::Tools, "工具箱", "Tools", CYAN),
                    (Tab::Ai, "AI 调用", "Calls", CYAN),
                    (Tab::Settings, "设置", "Settings", AMBER),
                    (Tab::About, "关于", "About", PINK),
                ];
                for (tab, title, sub, color) in items {
                    let selected = self.tab == tab;
                    let (rect, resp) = ui.allocate_exact_size(egui::vec2(ui.available_width(), 40.0), Sense::click());
                    let resp = resp.on_hover_cursor(egui::CursorIcon::PointingHand);
                    if selected {
                        ui.painter().rect_filled(rect, egui::Rounding::same(10.0), ACCENT_SOFT);
                    } else if resp.hovered() {
                        ui.painter().rect_filled(rect, egui::Rounding::same(10.0), CARD_ALT);
                    }
                    let dot = egui::pos2(rect.left() + 17.0, rect.center().y);
                    if selected {
                        ui.painter().circle_filled(dot, 3.6, color);
                    } else {
                        ui.painter().circle_filled(dot, 3.2, Color32::from_rgba_unmultiplied(color.r(), color.g(), color.b(), 105));
                    }
                    ui.painter().text(egui::pos2(rect.left() + 30.0, rect.center().y), Align2::LEFT_CENTER, title, FontId::new(14.3, FontFamily::Proportional), if selected { ACCENT_LIGHT } else { TEXT_SOFT });
                    ui.painter().text(egui::pos2(rect.right() - 12.0, rect.center().y), Align2::RIGHT_CENTER, sub, FontId::new(10.5, FontFamily::Proportional), if selected { Color32::from_rgba_unmultiplied(ACCENT.r(), ACCENT.g(), ACCENT.b(), 170) } else { FAINT });
                    if resp.clicked() {
                        self.tab = tab;
                    }
                }
                ui.add_space(18.0);
                ui.label(RichText::new("运行状态").size(11.5).strong().color(FAINT));
                ui.add_space(6.0);
                soft_frame().show(ui, |ui| {
                    ui.set_min_width(ui.available_width());
                    ui.horizontal(|ui| {
                        let (dot, _) = ui.allocate_exact_size(egui::vec2(9.0, 9.0), Sense::hover());
                        ui.painter().circle_filled(dot.center(), 4.0, if self.connected { GREEN } else { RED });
                        ui.label(RichText::new(if self.connected { "Python Agent 在线" } else { "Agent 未连接" }).size(12.5).color(if self.connected { TEXT } else { RED }));
                    });
                    ui.add_space(2.0);
                    ui.label(RichText::new(format!("Rust UI · v{}", APP_VERSION)).size(11.0).color(FAINT));
                });
                let avail = ui.available_height();
                if avail > 168.0 {
                    ui.add_space(avail - 168.0);
                }
                // At the minimum window height the full notice box would be clipped;
                // fall back to a single compact line instead of cutting text off.
                if ui.available_height() > 112.0 {
                    tinted_frame(AMBER_SOFT, AMBER_SOFT_BORDER).show(ui, |ui| {
                        ui.set_min_width(ui.available_width());
                        ui.label(RichText::new("练习 / 模拟模式").size(11.8).strong().color(AMBER));
                        ui.add_space(2.0);
                        ui.label(RichText::new("仅用于自主练习与错题复盘，请勿在真实考试中使用。").size(10.8).color(TEXT_SOFT));
                    });
                    ui.add_space(8.0);
                } else {
                    ui.label(RichText::new("练习 / 模拟模式 · 请勿用于真实考试").size(10.4).color(AMBER));
                    ui.add_space(4.0);
                }
                ui.label(RichText::new("Rust egui · Python Agent").size(10.5).color(FAINT));
            });
    }

    fn render_header_light(&mut self, ui: &mut egui::Ui) {
        let (title, subtitle) = match self.tab {
            Tab::Overview => ("工作台总览", "客户端、题库与 AI 引擎的运行概况"),
            Tab::Smart => ("智能答题", "扫描题目 → 题库 / AI 解题 → 写入客户端 → 落盘校验"),
            Tab::Ai => ("AI 调用", "思考日志 · 耗时与 token · 调用历史 · 站点 / Key / 模型管理"),
            Tab::Mysql => ("MySQL 实操", "读取天天乐学 / WLKS 练习题目 · 题库与 AI 解答 · 写入数据库与答题文件"),
            Tab::Bank => ("练习题库", "来自历史练习记录的题干、答案与解析"),
            Tab::Tools => ("工具箱", "Edge 练习兼容 · TTLX 配置解码 / 还原"),
            Tab::Settings => ("设置", "AI 模型、客户端参数与默认解题策略"),
            Tab::About => ("关于", "版本信息、运行环境与更新记录"),
        };
        // Title/subtitle and the status chips live on separate rows.  Putting
        // the chips in a right_to_left child inside the title row made them
        // spill left over the subtitle when the window got narrow.
        ui.vertical(|ui| {
            ui.label(RichText::new(title).size(24.0).strong().color(TEXT));
            ui.add_space(1.0);
            ui.label(RichText::new(subtitle).size(12.6).color(MUTED));
        });
        ui.add_space(6.0);
        // The wrapping horizontal row gives the RTL group exactly one line of
        // height, so the chips stay pinned above the page body on the right.
        ui.horizontal(|ui| {
            ui.with_layout(Layout::right_to_left(Align::Center), |ui| {
                let connected = self.connected;
                let ai_ready = self.status.as_ref().map(|s| s.ai.ready).unwrap_or(false);
                let ttlx_running = self.client_flags.ttlx_running;
                let wlks_running = self.client_flags.wlks_running;
                if self.guard.active {
                    chip(ui, "● Edge 保护中", AMBER);
                }
                chip(ui, if wlks_running { "● WLKS 运行中" } else { "● WLKS 未运行" }, if wlks_running { GREEN } else { MUTED });
                chip(ui, if ttlx_running { "● 天天乐学 运行中" } else { "● 天天乐学 未运行" }, if ttlx_running { GREEN } else { MUTED });
                chip(ui, if ai_ready { "● AI 已配置" } else { "● AI 未配置" }, if ai_ready { CYAN } else { AMBER });
                chip(ui, if connected { "● Agent 在线" } else { "● Agent 离线" }, if connected { GREEN } else { RED });
            });
        });
    }

    fn render_overview_light(&mut self, ui: &mut egui::Ui) {
        egui::ScrollArea::vertical().id_source("overview_scroll_light").auto_shrink([false, false]).show(ui, |ui| {
            self.render_overview_inner_light(ui);
        });
    }

    fn render_overview_inner_light(&mut self, ui: &mut egui::Ui) {
        let bank_stats = self.bank.as_ref().map(|b| b.stats.clone()).unwrap_or_default();
        let status = self.status.clone();
        let runs_snapshot = self.runs.clone();

        // Hero banner: pale blue surface, dark typography, DeepSeek-blue primary action.
        egui::Frame::none()
            .fill(Color32::from_rgb(239, 244, 255))
            .rounding(egui::Rounding::same(16.0))
            .inner_margin(egui::Margin::same(20.0))
            .stroke(Stroke::new(1.0_f32, BLUE_SOFT_BORDER))
            .show(ui, |ui| {
                ui.set_min_width(ui.available_width());
                let total_w = ui.available_width();
                ui.horizontal(|ui| {
                    let left_w = (total_w - 148.0).max(360.0);
                    ui.allocate_ui_with_layout(egui::vec2(left_w, 144.0), Layout::top_down(Align::LEFT), |ui| {
                        ui.set_max_width(left_w - 8.0);
                        chip(ui, "AI × 题库 × 自动化", ACCENT);
                        ui.add_space(8.0);
                        ui.label(RichText::new("把重复留给 Agent，把时间留给理解。").size(24.0).strong().color(TEXT));
                        ui.add_space(6.0);
                        ui.add(egui::Label::new(RichText::new("本地题库优先命中，未收录题目交给大模型推理；作答后逐题回读客户端落盘文件，确认真实保存结果。").size(13.2).color(TEXT_SOFT)).wrap());
                        ui.add_space(14.0);
                        ui.horizontal(|ui| {
                            if l_primary_btn(ui, "开始智能答题  →", ACCENT, 168.0).clicked() {
                                self.tab = Tab::Smart;
                            }
                            if l_secondary_btn(ui, "浏览题库", 104.0).clicked() {
                                self.tab = Tab::Bank;
                            }
                            if l_secondary_btn(ui, "工具箱", 92.0).clicked() {
                                self.tab = Tab::Tools;
                            }
                            if l_secondary_btn(ui, "AI 调用", 98.0).clicked() {
                                self.tab = Tab::Ai;
                            }
                        });
                    });
                    ui.with_layout(Layout::right_to_left(Align::TOP), |ui| {
                        let (rect, _) = ui.allocate_exact_size(egui::vec2(128.0, 128.0), Sense::hover());
                        let c = rect.center();
                        ui.painter().circle_filled(c, 57.0, Color32::from_rgb(219, 230, 255));
                        ui.painter().circle_stroke(c, 57.0, Stroke::new(1.5_f32, Color32::from_rgb(183, 202, 255)));
                        ui.painter().circle_filled(c, 39.0, Color32::from_rgb(199, 216, 255));
                        ui.painter().text(c, Align2::CENTER_CENTER, "AI", FontId::new(36.0, FontFamily::Proportional), ACCENT);
                        ui.painter().circle_filled(c + egui::vec2(45.0, -39.0), 7.0, ACCENT);
                        ui.painter().circle_filled(c + egui::vec2(-51.0, 25.0), 5.0, CYAN);
                        ui.painter().circle_filled(c + egui::vec2(33.0, 51.0), 4.0, VIOLET);
                        ui.painter().circle_filled(c + egui::vec2(-27.0, -47.0), 3.5, Color32::from_rgb(147, 197, 253));
                    });
                });
            });
        ui.add_space(16.0);

        l_columns(ui, 4, |cols| {
            l_stat_card(&mut cols[0], "题库题目", &bank_stats.questions.to_string(), &format!("{} 道去重题干", bank_stats.unique_stems), ACCENT);
            l_stat_card(&mut cols[1], "可检索试卷", &bank_stats.question_papers.to_string(), &format!("另有 {} 份答案存档", bank_stats.papers.saturating_sub(bank_stats.question_papers)), VIOLET);
            l_stat_card(&mut cols[2], "含解析题目", &bank_stats.explained.to_string(), "解析 + 速记口诀", GREEN);
            l_stat_card(&mut cols[3], "历史运行", &self.runs.len().to_string(), "本地保存的报告与日志", AMBER);
        });
        ui.add_space(16.0);

        l_columns(ui, 2, |cols| {
            l_card(20.0).show(&mut cols[0], |ui| {
                ui.set_min_width(ui.available_width());
                ui.set_min_height(190.0);
                ui.horizontal(|ui| {
                    ui.label(RichText::new("客户端状态").size(16.0).strong().color(TEXT));
                    ui.with_layout(Layout::right_to_left(Align::Center), |ui| {
                        if l_secondary_btn(ui, "刷新", 64.0).clicked() {
                            self.refresh_status();
                        }
                    });
                });
                ui.add_space(8.0);
                match &status {
                    Some(st) => {
                        let c = &st.client;
                        l_info_row(ui, "进程", if c.running { "运行中" } else { "未运行" }, if c.running { GREEN } else { MUTED });
                        l_info_row(ui, "主窗口", if c.title.is_empty() { "—" } else { &c.title }, if c.hwnd > 0 { GREEN } else { FAINT });
                        l_info_row(ui, "安装目录", if c.installed { "已找到 TTLX 客户端" } else { "未找到" }, if c.installed { GREEN } else { AMBER });
                        l_info_row(ui, "落盘目录", if c.answer_root_exists { "已生成" } else { "尚未生成（进入练习后创建）" }, if c.answer_root_exists { GREEN } else { MUTED });
                        match &c.latest_paper {
                            Some(p) => l_info_row(ui, "最近练习卷", &format!("{} · {} 个文件", p.name, p.files), CYAN),
                            None => l_info_row(ui, "最近练习卷", "暂无", FAINT),
                        }
                        ui.add_space(4.0);
                        ui.label(RichText::new(format!("安装路径：{}", c.install_dir)).size(11.2).color(FAINT));
                    }
                    None => {
                        ui.label(RichText::new("正在读取状态…").color(MUTED));
                    }
                }
            });
            l_card(20.0).show(&mut cols[1], |ui| {
                ui.set_min_width(ui.available_width());
                ui.set_min_height(190.0);
                ui.horizontal(|ui| {
                    ui.label(RichText::new("AI 引擎").size(16.0).strong().color(TEXT));
                    ui.with_layout(Layout::right_to_left(Align::Center), |ui| {
                        if l_secondary_btn(ui, "AI 调用", 78.0).clicked() {
                            self.tab = Tab::Ai;
                        }
                    });
                });
                ui.add_space(8.0);
                match &status {
                    Some(st) => {
                        let ai = &st.ai;
                        l_info_row(ui, "状态", if ai.ready { "已配置，可自动解题" } else { "未配置（仅使用本地题库）" }, if ai.ready { GREEN } else { AMBER });
                        l_info_row(ui, "站点", if ai.site_name.is_empty() { "—" } else { &ai.site_name }, TEXT);
                        l_info_row(ui, "模型", if ai.model.is_empty() { "—" } else { &ai.model }, ACCENT_LIGHT);
                        l_info_row(ui, "接口地址", if ai.base_url.is_empty() { "—" } else { &ai.base_url }, MUTED);
                        l_info_row(ui, "API Key", if ai.api_key_set { "已保存在本机" } else { "未设置" }, if ai.api_key_set { GREEN } else { MUTED });
                        l_info_row(ui, "调用统计", &format!("{} 次 · {} tokens", ai.usage.calls, ai.usage.total_tokens), CYAN);
                        l_info_row(ui, "落盘回读", if st.saved_reader.available { "32 位解码器可用" } else { "不可用" }, if st.saved_reader.available { GREEN } else { AMBER });
                    }
                    None => {
                        ui.label(RichText::new("正在读取状态…").color(MUTED));
                    }
                }
            });
        });
        ui.add_space(16.0);

        l_card(20.0).show(ui, |ui| {
            ui.set_min_width(ui.available_width());
            ui.horizontal(|ui| {
                ui.label(RichText::new("最近运行").size(16.0).strong().color(TEXT));
                ui.label(RichText::new("每一次扫描、解题、作答与校验都会留下可追溯记录").size(11.8).color(FAINT));
                ui.with_layout(Layout::right_to_left(Align::Center), |ui| {
                    if l_secondary_btn(ui, "刷新记录", 86.0).clicked() {
                        self.refresh_runs();
                    }
                });
            });
            ui.add_space(6.0);
            if runs_snapshot.is_empty() {
                ui.add_space(2.0);
                ui.label(RichText::new("还没有运行记录。到「智能答题」页开始第一次练习吧。").size(12.8).color(MUTED));
            } else {
                for (i, run) in runs_snapshot.iter().take(6).enumerate() {
                    if i > 0 {
                        ui.separator();
                    }
                    ui.horizontal(|ui| {
                        let color = run_status_color(&run.status);
                        let (dot, _) = ui.allocate_exact_size(egui::vec2(10.0, 10.0), Sense::hover());
                        ui.painter().circle_filled(dot.center(), 4.0, color);
                        ui.label(RichText::new(&run.run_id).size(12.8).strong().color(TEXT));
                        chip(ui, run_status_text(&run.status), color);
                        ui.label(RichText::new(truncate_chars(if run.message.is_empty() { &run.created_at } else { &run.message }, 26)).size(12.0).color(MUTED));
                        ui.with_layout(Layout::right_to_left(Align::Center), |ui| {
                            if run.has_report && l_secondary_btn(ui, "打开报告", 78.0).clicked() {
                                let path = self.root.join("runs").join(&run.run_id).join("report.md");
                                self.open_path(&path.to_string_lossy());
                            }
                        });
                    });
                }
            }
        });
    }
}
