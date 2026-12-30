// v1.7.0: Smart Answer workspace, rebuilt around a compact toolbar and a
// full-height two-pane workspace (answer queue on the left, detail / log tabs
// on the right).  State machine and bridge commands are unchanged; only the
// presentation is new.  Included from app.rs.

impl TtlxApp {
    fn render_smart_light(&mut self, ui: &mut egui::Ui) {
        let guard_active = self.guard.active;
        let mut do_run = false;
        let mut do_cancel = false;
        let mut do_cmd: Option<&'static str> = None;

        let rows: Vec<Row> = self.rows.values().cloned().collect();
        let solved = rows.iter().filter(|r| r.status == "已解出" || r.status == "已点击").count();
        let unsolved = rows.iter().filter(|r| r.status == "未解出").count();
        let selected = self.selected_row.and_then(|q| self.rows.get(&q).cloned());
        let verify_chip = self.verify_result.as_ref().map(|v| (v.verified, v.total, v.ok));
        let logs_snapshot = self.logs.clone();
        let report = self.last_report.clone();
        let mut select_row: Option<i64> = None;

        // ---------------------------------------------------------- toolbar
        l_panel(16.0).show(ui, |ui| {
            ui.set_min_width(ui.available_width());

            // Row 1: title + primary action
            ui.horizontal(|ui| {
                l_badge(ui, "答", ACCENT);
                ui.vertical(|ui| {
                    ui.label(RichText::new("答题工作台").size(15.2).strong().color(TEXT));
                    ui.label(RichText::new(if self.running { "任务执行中，可在右侧「运行日志」查看实时进度" } else { "配置模式后一键开始，也可以按步骤单独执行" }).size(11.2).color(FAINT));
                });
                ui.with_layout(Layout::right_to_left(Align::Center), |ui| {
                    if self.running {
                        if l_danger_btn(ui, "■  取消任务", 122.0).clicked() {
                            do_cancel = true;
                        }
                        ui.spinner();
                    } else {
                        ui.add_enabled_ui(!guard_active, |ui| {
                            if l_primary_btn(ui, "▶  一键智能答题", ACCENT, 172.0).clicked() {
                                do_run = true;
                            }
                        });
                    }
                });
            });
            ui.add_space(10.0);

            // Row 2: mode switches
            ui.horizontal_wrapped(|ui| {
                ui.label(RichText::new("解题模式").size(12.4).color(MUTED));
                if let Some(v) = l_segmented(
                    ui,
                    "smart_mode_seg",
                    &[("bank_first", "题库优先 + AI 补漏"), ("bank_only", "仅本地题库"), ("ai_only", "仅 AI 解题")],
                    &self.mode,
                ) {
                    self.mode = v;
                }
                ui.add_space(8.0);
                ui.label(RichText::new("扫描上限").size(12.4).color(MUTED));
                ui.add(egui::DragValue::new(&mut self.total).range(1..=200).speed(1));
                ui.add_space(8.0);
                l_checkbox(ui, &mut self.auto_answer, "解完自动写入客户端");
                if let Some(rid) = &self.run_id {
                    ui.add_space(8.0);
                    ui.label(RichText::new(format!("当前运行 {rid}")).size(11.3).color(FAINT));
                }
            });
            ui.add_space(8.0);

            // Row 3: step-by-step actions
            ui.horizontal_wrapped(|ui| {
                let enabled = !self.running && self.connected && !guard_active;
                ui.label(RichText::new("分步操作").size(12.4).color(MUTED));
                if l_small_btn(ui, "① 仅扫描", enabled).clicked() {
                    do_cmd = Some("scan");
                }
                if l_small_btn(ui, "② 仅解题", enabled && self.run_id.is_some()).clicked() {
                    do_cmd = Some("solve");
                }
                if l_small_btn(ui, "③ 写入答案", enabled && self.run_id.is_some()).clicked() {
                    do_cmd = Some("answer");
                }
                if l_small_btn(ui, "④ 回读校验", enabled && self.run_id.is_some()).clicked() {
                    do_cmd = Some("verify");
                }
                if l_small_btn(ui, "⑤ 生成报告", enabled && self.run_id.is_some()).clicked() {
                    do_cmd = Some("report");
                }
            });
            ui.add_space(10.0);

            // Row 4: progress strip
            let pct = (self.progress.clamp(0.0, 1.0) * 100.0).round() as i32;
            let verified_ok = self.verify_result.as_ref().map(|v| v.ok).unwrap_or(false);
            let progress_text = if self.progress_text.is_empty() { "尚未运行".to_string() } else { self.progress_text.clone() };
            let right_text = format!("{}% · {}", pct, truncate_chars(&progress_text, 30));
            let right_w = ui
                .fonts(|f| f.layout_no_wrap(right_text.clone(), FontId::new(12.2, FontFamily::Proportional), MUTED).size().x)
                .clamp(60.0, 240.0);
            ui.horizontal(|ui| {
                ui.label(RichText::new("运行进度").size(12.4).color(MUTED));
                chip(ui, &self.stage, if self.running { ACCENT } else if verified_ok { GREEN } else { MUTED });
                let bar_w = (ui.available_width() - right_w - 12.0).max(100.0);
                ui.add(
                    egui::ProgressBar::new(self.progress.clamp(0.0, 1.0))
                        .desired_width(bar_w)
                        .desired_height(8.0)
                        .fill(if verified_ok { GREEN } else { ACCENT })
                        .animate(self.running),
                );
                ui.with_layout(Layout::right_to_left(Align::Center), |ui| {
                    ui.label(RichText::new(right_text).size(12.2).color(MUTED));
                });
            });

            if guard_active {
                ui.add_space(8.0);
                tinted_frame(AMBER_SOFT, AMBER_SOFT_BORDER).show(ui, |ui| {
                    ui.set_min_width(ui.available_width());
                    ui.label(RichText::new("Edge 练习保护运行中：练习客户端已暂停，答题功能已锁定。请到「工具箱」结束保护并恢复客户端后再操作。").size(12.2).color(AMBER));
                });
            }
        });
        ui.add_space(12.0);

        // ---------------------------------------------------- queue | detail
        let body_h = (ui.available_height() - 2.0).max(180.0);
        let pane_inner_h = (body_h - 32.0 - 30.0 - 10.0).max(120.0);

        l_columns(ui, 2, |cols| {
            // ============================ LEFT: answer queue
            l_panel(16.0).show(&mut cols[0], |ui| {
                ui.set_min_width(ui.available_width());
                ui.set_min_height((body_h - 32.0).max(120.0));
                ui.horizontal(|ui| {
                    ui.label(RichText::new("作答队列").size(15.0).strong().color(TEXT));
                    chip(ui, &format!("{} 题", rows.len()), ACCENT);
                    ui.with_layout(Layout::right_to_left(Align::Center), |ui| {
                        ui.label(RichText::new(format!("已解 {} · 未解 {}", solved, unsolved)).size(11.5).color(MUTED));
                    });
                });
                ui.add_space(10.0);
                if rows.is_empty() {
                    l_empty_state(ui, "Q", "还没有题目", "打开天天乐学并进入选择题练习，然后点击「一键智能答题」或「仅扫描」。", ACCENT);
                } else {
                    egui::ScrollArea::vertical().id_source("smart_rows_light").auto_shrink([false, false]).max_height(pane_inner_h).show(ui, |ui| {
                        for row in &rows {
                            let sel = self.selected_row == Some(row.q);
                            let (rect, resp) = ui.allocate_exact_size(egui::vec2(ui.available_width(), 52.0), Sense::click());
                            let resp = resp.on_hover_cursor(egui::CursorIcon::PointingHand);
                            let bg = if sel { ACCENT_SOFT } else if resp.hovered() { Color32::from_rgb(247, 249, 252) } else { Color32::TRANSPARENT };
                            ui.painter().rect_filled(rect, egui::Rounding::same(10.0), bg);
                            if sel {
                                ui.painter().rect_stroke(rect, egui::Rounding::same(10.0), Stroke::new(1.0_f32, Color32::from_rgb(190, 204, 255)));
                                let bar = egui::Rect::from_min_size(rect.min + egui::vec2(0.0, 10.0), egui::vec2(3.0, rect.height() - 20.0));
                                ui.painter().rect_filled(bar, egui::Rounding::same(2.0), ACCENT);
                            }
                            // Q badge
                            let qr = egui::Rect::from_min_size(rect.min + egui::vec2(12.0, 9.0), egui::vec2(36.0, 20.0));
                            ui.painter().rect_filled(qr, egui::Rounding::same(6.0), if sel { ACCENT } else { Color32::from_rgb(240, 243, 249) });
                            ui.painter().text(qr.center(), Align2::CENTER_CENTER, format!("Q{}", row.q), FontId::new(11.4_f32, FontFamily::Proportional), if sel { Color32::WHITE } else { TEXT_SOFT });
                            // answer pill
                            let ans_color = match row.status.as_str() {
                                "已解出" | "已点击" => GREEN,
                                "未解出" | "选项未找到" => RED,
                                _ => FAINT,
                            };
                            let ans_text = if row.answer.is_empty() { "—".to_string() } else { format!("答案 {}", row.answer) };
                            let pill_w = l_paint_pill(ui.painter(), egui::pos2(qr.right() + 8.0, rect.top() + 9.0), &ans_text, ans_color, l_alpha(ans_color, 22));
                            // source
                            let (src_text, src_color) = l_source_label(&row.source);
                            if row.source != "none" {
                                ui.painter().text(egui::pos2(qr.right() + 8.0 + pill_w + 8.0, rect.top() + 19.0), Align2::LEFT_CENTER, src_text, FontId::new(11.2_f32, FontFamily::Proportional), src_color);
                            }
                            // verify badge (right)
                            let (vt, vc) = verify_label(&row.verify, &row.status);
                            ui.painter().text(egui::pos2(rect.right() - 12.0, rect.top() + 19.0), Align2::RIGHT_CENTER, vt, FontId::new(11.2_f32, FontFamily::Proportional), vc);
                            // stem (second line, truncated to fit)
                            let stem = fit_text_width(ui, &row.stem, 12.3, (rect.width() - 30.0).max(60.0));
                            ui.painter().text(egui::pos2(rect.left() + 14.0, rect.top() + 39.0), Align2::LEFT_CENTER, stem, FontId::new(12.3_f32, FontFamily::Proportional), if sel { TEXT_SOFT } else { MUTED });
                            if resp.clicked() {
                                select_row = Some(row.q);
                            }
                            ui.add_space(3.0);
                        }
                    });
                }
            });

            // ============================ RIGHT: detail / logs tabs
            l_panel(16.0).show(&mut cols[1], |ui| {
                ui.set_min_width(ui.available_width());
                ui.set_min_height((body_h - 32.0).max(120.0));
                let logs_tab = self.smart_detail_tab == 1;
                ui.horizontal(|ui| {
                    if let Some(v) = l_segmented(ui, "smart_detail_tabs", &[("detail", "题目详情"), ("logs", "运行日志")], if logs_tab { "logs" } else { "detail" }) {
                        self.smart_detail_tab = if v == "logs" { 1 } else { 0 };
                    }
                    if let Some((verified, total, ok)) = verify_chip {
                        ui.with_layout(Layout::right_to_left(Align::Center), |ui| {
                            chip(ui, &format!("落盘校验 {}/{}", verified, total), if ok { GREEN } else { AMBER });
                        });
                    }
                });
                ui.add_space(10.0);

                if logs_tab {
                    ui.horizontal(|ui| {
                        ui.label(RichText::new(format!("{} 条日志", logs_snapshot.len())).size(11.6).color(MUTED));
                        ui.with_layout(Layout::right_to_left(Align::Center), |ui| {
                            if report.is_some() && l_secondary_btn(ui, "打开报告", 84.0).clicked() {
                                if let Some(p) = report.clone() {
                                    self.open_path(&p);
                                }
                            }
                            if let Some(p) = &report {
                                ui.label(RichText::new(truncate_chars(p, 44)).size(11.0).color(FAINT));
                            }
                        });
                    });
                    ui.add_space(8.0);
                    egui::ScrollArea::vertical().id_source("agent_logs_light").auto_shrink([false, false]).max_height((pane_inner_h - 34.0).max(100.0)).stick_to_bottom(true).show(ui, |ui| {
                        if logs_snapshot.is_empty() {
                            ui.label(RichText::new("暂无日志。运行任务后这里会实时记录每一步。").size(12.0).color(FAINT));
                        }
                        for item in &logs_snapshot {
                            ui.add(egui::Label::new(RichText::new(format!("{}  {}", l_log_mark(item.level), item.text)).size(12.0).color(l_log_color(item.level))).wrap());
                            ui.add_space(2.0);
                        }
                    });
                } else {
                    match selected {
                        None => {
                            l_empty_state(ui, "Q", "尚未选择题目", "点击左侧队列中的题号，查看题干、选项与解析。", ACCENT);
                        }
                        Some(row) => {
                            egui::ScrollArea::vertical().id_source("smart_detail_light").auto_shrink([false, false]).max_height(pane_inner_h).show(ui, |ui| {
                                ui.horizontal_wrapped(|ui| {
                                    chip(ui, &format!("Q{}", row.q), ACCENT);
                                    let (src_text, src_color) = l_source_label(&row.source);
                                    if row.source != "none" {
                                        chip(ui, src_text, src_color);
                                    }
                                    let (vt, vc) = verify_label(&row.verify, &row.status);
                                    chip(ui, vt, vc);
                                });
                                ui.add_space(10.0);
                                ui.add(egui::Label::new(RichText::new(&row.stem).size(14.6).strong().color(TEXT)).wrap());
                                ui.add_space(10.0);
                                for opt in &row.options {
                                    let is_pick = !row.pick.is_empty() && norm_text(&option_body_rs(opt)) == norm_text(&row.pick);
                                    l_option_row(ui, opt, is_pick);
                                    ui.add_space(2.0);
                                }
                                ui.add_space(8.0);
                                if !row.reason.is_empty() {
                                    tinted_frame(AMBER_SOFT, AMBER_SOFT_BORDER).show(ui, |ui| {
                                        ui.set_min_width(ui.available_width());
                                        ui.add(egui::Label::new(RichText::new(format!("未解出原因：{}", row.reason)).size(12.4).color(AMBER)).wrap());
                                    });
                                    ui.add_space(8.0);
                                }
                                if !row.explanation.is_empty() {
                                    tinted_frame(CYAN_SOFT, CYAN_SOFT_BORDER).show(ui, |ui| {
                                        ui.set_min_width(ui.available_width());
                                        ui.label(RichText::new("解析").size(12.0).strong().color(CYAN));
                                        ui.add_space(4.0);
                                        ui.add(egui::Label::new(RichText::new(&row.explanation).size(13.2).color(TEXT_SOFT)).wrap());
                                    });
                                    ui.add_space(8.0);
                                }
                                if !row.mnemonic.is_empty() {
                                    tinted_frame(VIOLET_SOFT, VIOLET_SOFT_BORDER).show(ui, |ui| {
                                        ui.set_min_width(ui.available_width());
                                        ui.label(RichText::new("速记").size(12.0).strong().color(VIOLET));
                                        ui.add_space(4.0);
                                        ui.add(egui::Label::new(RichText::new(&row.mnemonic).size(13.2).color(TEXT_SOFT)).wrap());
                                    });
                                    ui.add_space(8.0);
                                }
                                if !row.file.is_empty() {
                                    ui.label(RichText::new(format!("落盘文件：{}", row.file)).size(11.2).color(FAINT));
                                }
                                if row.no_write {
                                    ui.label(RichText::new("本次点击后无落盘变化：客户端认为该选项原本已被选中。").size(11.2).color(AMBER));
                                }
                                if !row.verify_msg.is_empty() {
                                    ui.label(RichText::new(&row.verify_msg).size(11.2).color(MUTED));
                                }
                            });
                        }
                    }
                }
            });
        });

        if let Some(q) = select_row {
            self.selected_row = Some(q);
            self.smart_detail_tab = 0;
        }
        if do_cancel {
            self.cancel_run();
        }
        if let Some(name) = do_cmd {
            self.start_command(name);
        }
        if do_run {
            self.start_run();
        }
    }
}