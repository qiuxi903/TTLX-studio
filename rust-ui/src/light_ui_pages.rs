// Light-theme Smart Answer and Question Bank pages.

impl TtlxApp {
    fn render_smart_light(&mut self, ui: &mut egui::Ui) {
        let guard_active = self.guard.active;
        let mut do_run = false;
        let mut do_cancel = false;
        let mut do_cmd: Option<&'static str> = None;

        // ---- Controls
        card_frame().show(ui, |ui| {
            ui.set_min_width(ui.available_width());
            ui.horizontal(|ui| {
                ui.label(RichText::new("解题模式").size(12.6).color(MUTED));
                egui::ComboBox::from_id_source("smart_mode_light")
                    .selected_text(RichText::new(mode_label(&self.mode)).color(TEXT))
                    .width(136.0)
                    .show_ui(ui, |ui| {
                        ui.selectable_value(&mut self.mode, "bank_first".to_string(), "题库优先 + AI 补漏");
                        ui.selectable_value(&mut self.mode, "bank_only".to_string(), "仅本地题库");
                        ui.selectable_value(&mut self.mode, "ai_only".to_string(), "仅 AI 解题");
                    });
                ui.add_space(10.0);
                ui.label(RichText::new("扫描上限").size(12.6).color(MUTED));
                ui.add(egui::DragValue::new(&mut self.total).range(1..=200).speed(1));
                ui.add_space(10.0);
                l_checkbox(ui, &mut self.auto_answer, "解完自动写入客户端");
                ui.with_layout(Layout::right_to_left(Align::Center), |ui| {
                    if self.running {
                        if l_danger_btn(ui, "■  取消任务", 124.0).clicked() {
                            do_cancel = true;
                        }
                    } else {
                        ui.add_enabled_ui(!guard_active, |ui| {
                            if l_primary_btn(ui, "▶  一键智能答题", ACCENT, 186.0).clicked() {
                                do_run = true;
                            }
                        });
                    }
                });
            });
            ui.add_space(6.0);
            ui.horizontal(|ui| {
                let enabled = !self.running && self.connected && !guard_active;
                if l_small_btn(ui, "仅扫描", enabled).clicked() {
                    do_cmd = Some("scan");
                }
                if l_small_btn(ui, "仅解题", enabled && self.run_id.is_some()).clicked() {
                    do_cmd = Some("solve");
                }
                if l_small_btn(ui, "写入答案", enabled && self.run_id.is_some()).clicked() {
                    do_cmd = Some("answer");
                }
                if l_small_btn(ui, "回读校验", enabled && self.run_id.is_some()).clicked() {
                    do_cmd = Some("verify");
                }
                if l_small_btn(ui, "生成报告", enabled && self.run_id.is_some()).clicked() {
                    do_cmd = Some("report");
                }
                ui.add_space(6.0);
                if let Some(rid) = &self.run_id {
                    ui.label(RichText::new(format!("当前运行：{}", rid)).size(11.8).color(FAINT));
                }
            });
            if guard_active {
                ui.add_space(6.0);
                tinted_frame(AMBER_SOFT, AMBER_SOFT_BORDER).show(ui, |ui| {
                    ui.set_min_width(ui.available_width());
                    ui.label(RichText::new("Edge 练习保护运行中：练习客户端已暂停，答题功能已锁定。请到「工具箱」结束保护并恢复客户端后再操作。").size(12.2).color(AMBER));
                });
            }
        });
        ui.add_space(12.0);

        // ---- Progress
        let pct = (self.progress.clamp(0.0, 1.0) * 100.0).round() as i32;
        let verified_ok = self.verify_result.as_ref().map(|v| v.ok).unwrap_or(false);
        let progress_text = if self.progress_text.is_empty() { "尚未运行".to_string() } else { self.progress_text.clone() };
        card_frame().show(ui, |ui| {
            ui.set_min_width(ui.available_width());
            ui.horizontal(|ui| {
                ui.label(RichText::new("运行进度").size(14.2).strong().color(TEXT));
                chip(ui, &self.stage, if self.running { ACCENT } else if verified_ok { GREEN } else { MUTED });
                ui.with_layout(Layout::right_to_left(Align::Center), |ui| {
                    ui.label(RichText::new(format!("{}% · {}", pct, progress_text)).size(12.2).color(MUTED));
                });
            });
            ui.add_space(6.0);
            ui.add(
                egui::ProgressBar::new(self.progress.clamp(0.0, 1.0))
                    .desired_width(ui.available_width())
                    .fill(if verified_ok { GREEN } else { ACCENT })
                    .animate(self.running),
            );
        });
        ui.add_space(12.0);

        // ---- Results + detail
        let rows: Vec<Row> = self.rows.values().cloned().collect();
        let solved = rows.iter().filter(|r| r.status == "已解出" || r.status == "已点击").count();
        let unsolved = rows.iter().filter(|r| r.status == "未解出").count();
        let selected = self.selected_row.and_then(|q| self.rows.get(&q).cloned());
        let verify_chip = self.verify_result.as_ref().map(|v| (v.verified, v.total, v.ok));
        let avail_h = ui.available_height();
        let results_h = (avail_h - 242.0).max(220.0);
        let mut select_row: Option<i64> = None;

        ui.columns(2, |cols| {
            card_frame().show(&mut cols[0], |ui| {
                ui.set_min_width(ui.available_width());
                ui.set_min_height(results_h);
                ui.horizontal(|ui| {
                    ui.label(RichText::new("题目与作答结果").size(15.5).strong().color(TEXT));
                    ui.label(RichText::new(format!("{} 题 · 已解 {} · 未解 {}", rows.len(), solved, unsolved)).size(11.8).color(MUTED));
                });
                ui.add_space(6.0);
                if rows.is_empty() {
                    ui.add_space((results_h * 0.18).clamp(12.0, 42.0));
                    ui.vertical_centered(|ui| {
                        let (rect, _) = ui.allocate_exact_size(egui::vec2(52.0, 52.0), Sense::hover());
                        ui.painter().circle_filled(rect.center(), 26.0, ACCENT_SOFT);
                        ui.painter().text(rect.center(), Align2::CENTER_CENTER, "Q", FontId::new(22.0, FontFamily::Proportional), ACCENT);
                        ui.add_space(10.0);
                        ui.label(RichText::new("还没有题目").size(15.5).strong().color(TEXT_SOFT));
                        ui.add_space(4.0);
                        ui.label(RichText::new("打开天天乐学并进入选择题练习，然后点击「一键智能答题」或「仅扫描」。").size(12.4).color(MUTED));
                    });
                } else {
                    egui::ScrollArea::vertical().id_source("smart_rows_light").auto_shrink([false, false]).max_height(results_h - 66.0).show(ui, |ui| {
                        egui::Grid::new("smart_table_light").num_columns(5).spacing([10.0, 7.0]).show(ui, |ui| {
                            ui.label(RichText::new("题号").size(11.5).color(MUTED));
                            ui.label(RichText::new("题干").size(11.5).color(MUTED));
                            ui.label(RichText::new("答案").size(11.5).color(MUTED));
                            ui.label(RichText::new("来源").size(11.5).color(MUTED));
                            ui.label(RichText::new("校验").size(11.5).color(MUTED));
                            ui.end_row();
                            for row in &rows {
                                let sel = self.selected_row == Some(row.q);
                                if ui.selectable_label(sel, RichText::new(format!("Q{}", row.q)).size(12.8).strong().color(if sel { ACCENT_LIGHT } else { TEXT })).clicked() {
                                    select_row = Some(row.q);
                                }
                                ui.label(RichText::new(truncate_chars(&row.stem, 21)).size(12.4).color(TEXT_SOFT));
                                let ans_color = match row.status.as_str() {
                                    "已解出" | "已点击" => GREEN,
                                    "未解出" | "选项未找到" => RED,
                                    _ => FAINT,
                                };
                                ui.label(RichText::new(if row.answer.is_empty() { "—".to_string() } else { row.answer.clone() }).size(13.8).strong().color(ans_color));
                                let (src_text, src_color) = l_source_label(&row.source);
                                ui.label(RichText::new(src_text).size(12.0).color(src_color));
                                let (vt, vc) = verify_label(&row.verify, &row.status);
                                ui.label(RichText::new(vt).size(12.0).color(vc));
                                ui.end_row();
                            }
                        });
                    });
                }
            });

            card_frame().show(&mut cols[1], |ui| {
                ui.set_min_width(ui.available_width());
                ui.set_min_height(results_h);
                ui.horizontal(|ui| {
                    ui.label(RichText::new("题目详情").size(15.5).strong().color(TEXT));
                    if let Some((verified, total, ok)) = verify_chip {
                        ui.with_layout(Layout::right_to_left(Align::Center), |ui| {
                            chip(ui, &format!("落盘校验 {}/{}", verified, total), if ok { GREEN } else { AMBER });
                        });
                    }
                });
                ui.add_space(6.0);
                match selected {
                    None => {
                        ui.add_space(22.0);
                        ui.label(RichText::new("点击左侧题号查看题干、选项与解析。").size(12.8).color(FAINT));
                    }
                    Some(row) => {
                        egui::ScrollArea::vertical().id_source("smart_detail_light").auto_shrink([false, false]).max_height(results_h - 66.0).show(ui, |ui| {
                            ui.horizontal_wrapped(|ui| {
                                chip(ui, &format!("Q{}", row.q), ACCENT);
                                let (src_text, src_color) = l_source_label(&row.source);
                                if row.source != "none" {
                                    chip(ui, src_text, src_color);
                                }
                                let (vt, vc) = verify_label(&row.verify, &row.status);
                                chip(ui, vt, vc);
                            });
                            ui.add_space(8.0);
                            ui.label(RichText::new(&row.stem).size(14.8).strong().color(TEXT));
                            ui.add_space(8.0);
                            for opt in &row.options {
                                let is_pick = !row.pick.is_empty() && norm_text(&option_body_rs(opt)) == norm_text(&row.pick);
                                l_option_row(ui, opt, is_pick);
                            }
                            ui.add_space(6.0);
                            if !row.reason.is_empty() {
                                tinted_frame(AMBER_SOFT, AMBER_SOFT_BORDER).show(ui, |ui| {
                                    ui.set_min_width(ui.available_width());
                                    ui.label(RichText::new(format!("未解出原因：{}", row.reason)).size(12.4).color(AMBER));
                                });
                                ui.add_space(6.0);
                            }
                            if !row.explanation.is_empty() {
                                tinted_frame(CYAN_SOFT, CYAN_SOFT_BORDER).show(ui, |ui| {
                                    ui.set_min_width(ui.available_width());
                                    ui.label(RichText::new("解析").size(12.0).strong().color(CYAN));
                                    ui.add_space(3.0);
                                    ui.label(RichText::new(&row.explanation).size(13.2).color(TEXT_SOFT));
                                });
                                ui.add_space(8.0);
                            }
                            if !row.mnemonic.is_empty() {
                                tinted_frame(VIOLET_SOFT, VIOLET_SOFT_BORDER).show(ui, |ui| {
                                    ui.set_min_width(ui.available_width());
                                    ui.label(RichText::new("速记").size(12.0).strong().color(VIOLET));
                                    ui.add_space(3.0);
                                    ui.label(RichText::new(&row.mnemonic).size(13.2).color(TEXT_SOFT));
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
            });
        });
        if let Some(q) = select_row {
            self.selected_row = Some(q);
        }
        ui.add_space(12.0);

        // ---- Agent log
        let logs_snapshot = self.logs.clone();
        let report = self.last_report.clone();
        card_frame().show(ui, |ui| {
            ui.set_min_width(ui.available_width());
            ui.horizontal(|ui| {
                ui.label(RichText::new("Agent 日志").size(15.0).strong().color(TEXT));
                ui.label(RichText::new(format!("{} 条", logs_snapshot.len())).size(11.5).color(FAINT));
                ui.with_layout(Layout::right_to_left(Align::Center), |ui| {
                    if report.is_some() && l_secondary_btn(ui, "打开报告", 84.0).clicked() {
                        if let Some(p) = report.clone() {
                            self.open_path(&p);
                        }
                    }
                    if let Some(p) = &report {
                        ui.label(RichText::new(truncate_chars(p, 42)).size(11.0).color(FAINT));
                    }
                });
            });
            ui.add_space(6.0);
            soft_frame().show(ui, |ui| {
                ui.set_min_width(ui.available_width());
                egui::ScrollArea::vertical().id_source("agent_logs_light").auto_shrink([false, false]).max_height(110.0).stick_to_bottom(true).show(ui, |ui| {
                    if logs_snapshot.is_empty() {
                        ui.label(RichText::new("暂无日志。").size(12.0).color(FAINT));
                    }
                    for item in &logs_snapshot {
                        ui.label(RichText::new(format!("{}  {}", l_log_mark(item.level), item.text)).size(12.0).color(l_log_color(item.level)));
                    }
                });
            });
        });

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

    fn render_bank_paper_light(&mut self, ui: &mut egui::Ui) {
        let Some(bank) = self.bank.clone() else {
            card_frame().show(ui, |ui| {
                ui.label(RichText::new("题库尚未加载。请确认 Python Agent 已连接，或点击下方按钮重建题库。").color(MUTED));
                if l_secondary_btn(ui, "重建题库", 104.0).clicked() {
                    self.rebuild_bank();
                }
            });
            return;
        };
        let mut rebuild = false;
        card_frame().show(ui, |ui| {
            ui.set_min_width(ui.available_width());
            ui.horizontal(|ui| {
                ui.label(RichText::new(format!("{} 题", bank.stats.questions)).size(18.0).strong().color(TEXT));
                ui.label(RichText::new(format!("覆盖 {} 份练习卷 · 含解析 {} 题 · 去重题干 {}", bank.stats.question_papers, bank.stats.explained, bank.stats.unique_stems)).size(12.4).color(MUTED));
                ui.with_layout(Layout::right_to_left(Align::Center), |ui| {
                    if l_secondary_btn(ui, "重建题库", 88.0).clicked() {
                        rebuild = true;
                    }
                    ui.add(
                        egui::TextEdit::singleline(&mut self.bank_search)
                            .hint_text("搜索题干、选项或解析…")
                            .desired_width(238.0)
                            .margin(egui::Margin::symmetric(10.0, 7.0)),
                    );
                });
            });
        });
        if rebuild {
            self.rebuild_bank();
        }
        ui.add_space(12.0);

        let content_h = (ui.available_height() - 2.0).max(320.0);
        let inner_h = (content_h - 40.0).max(260.0);
        let query = self.bank_search.trim().to_lowercase();
        let results: Vec<(usize, usize)> = if query.is_empty() {
            Vec::new()
        } else {
            let mut out = Vec::new();
            for (pi, p) in bank.papers.iter().enumerate() {
                for (qi, q) in p.questions.iter().enumerate() {
                    if q.stem.to_lowercase().contains(&query) || q.options.iter().any(|o| o.to_lowercase().contains(&query)) || q.explanation.to_lowercase().contains(&query) {
                        out.push((pi, qi));
                    }
                }
            }
            out
        };
        let searching = !query.is_empty();
        let paper = bank.papers.get(self.bank_paper).cloned().unwrap_or_default();
        let question = if searching { None } else { paper.questions.get(self.bank_q).cloned() };

        ui.columns(3, |cols| {
            card_frame().show(&mut cols[0], |ui| {
                ui.set_min_width(ui.available_width());
                ui.set_min_height(inner_h);
                ui.label(RichText::new("试卷列表").size(15.0).strong().color(TEXT));
                ui.add_space(6.0);
                egui::ScrollArea::vertical().id_source("bank_papers_light").auto_shrink([false, false]).max_height(inner_h - 36.0).show(ui, |ui| {
                    for (pi, p) in bank.papers.iter().enumerate() {
                        let selected = pi == self.bank_paper && !searching;
                        let fill = if selected { ACCENT_SOFT } else { Color32::from_rgb(250, 251, 253) };
                        let stroke = if selected { Stroke::new(1.2_f32, ACCENT) } else { Stroke::new(1.0_f32, BORDER) };
                        let resp = egui::Frame::none()
                            .fill(fill)
                            .rounding(egui::Rounding::same(11.0))
                            .inner_margin(egui::Margin::same(12.0))
                            .stroke(stroke)
                            .show(ui, |ui| {
                                ui.set_min_width(ui.available_width());
                                ui.horizontal(|ui| {
                                    ui.label(RichText::new(&p.id).size(13.4).strong().color(if selected { ACCENT_LIGHT } else { TEXT }));
                                    ui.with_layout(Layout::right_to_left(Align::Center), |ui| {
                                        ui.label(RichText::new(format!("{} 题", p.count)).size(11.4).color(MUTED));
                                    });
                                });
                                ui.add_space(2.0);
                                ui.label(RichText::new(truncate_chars(&p.title, 26)).size(11.4).color(MUTED));
                                let exp = p.questions.iter().filter(|q| !q.explanation.is_empty()).count();
                                let tag = if p.kind == "answers_only" { "仅答案存档".to_string() } else if exp > 0 { format!("含解析 {}", exp) } else { "无解析".to_string() };
                                ui.label(RichText::new(tag).size(11.0).color(if exp > 0 { GREEN } else { FAINT }));
                            })
                            .response
                            .interact(Sense::click())
                            .on_hover_cursor(egui::CursorIcon::PointingHand);
                        if resp.clicked() {
                            self.bank_paper = pi;
                            self.bank_q = 0;
                            self.bank_search.clear();
                        }
                        ui.add_space(4.0);
                    }
                });
            });

            card_frame().show(&mut cols[1], |ui| {
                ui.set_min_width(ui.available_width());
                ui.set_min_height(inner_h);
                if searching {
                    ui.label(RichText::new(format!("搜索结果 · {} 题", results.len())).size(15.0).strong().color(TEXT));
                } else {
                    ui.label(RichText::new(format!("{} · 题目", paper.id)).size(15.0).strong().color(TEXT));
                }
                ui.add_space(6.0);
                egui::ScrollArea::vertical().id_source("bank_questions_light").auto_shrink([false, false]).max_height(inner_h - 36.0).show(ui, |ui| {
                    if searching {
                        if results.is_empty() {
                            ui.add_space(8.0);
                            ui.label(RichText::new("没有找到匹配的题目。").size(12.6).color(FAINT));
                        }
                        for (pi, qi) in &results {
                            let p = &bank.papers[*pi];
                            let q = &p.questions[*qi];
                            let selected = *pi == self.bank_paper && *qi == self.bank_q;
                            let label = format!("{} · Q{}  {}", p.id, q.q, truncate_chars(&q.stem, 14));
                            if ui.selectable_label(selected, RichText::new(label).size(12.4).color(if selected { ACCENT_LIGHT } else { TEXT_SOFT })).clicked() {
                                self.bank_paper = *pi;
                                self.bank_q = *qi;
                            }
                        }
                    } else if paper.questions.is_empty() {
                        ui.add_space(10.0);
                        ui.label(RichText::new("这份记录只保留了答案字母，没有保存题干扫描。").size(12.4).color(MUTED));
                    } else {
                        for (qi, q) in paper.questions.iter().enumerate() {
                            let selected = qi == self.bank_q;
                            let label = format!("Q{:<3}  {}", q.q, truncate_chars(&q.stem, 15));
                            if ui.selectable_label(selected, RichText::new(label).size(12.5).color(if selected { ACCENT_LIGHT } else { TEXT_SOFT })).clicked() {
                                self.bank_q = qi;
                            }
                        }
                    }
                });
            });

            card_frame().show(&mut cols[2], |ui| {
                ui.set_min_width(ui.available_width());
                ui.set_min_height(inner_h);
                if searching {
                    let hit = if results.contains(&(self.bank_paper, self.bank_q)) { Some((self.bank_paper, self.bank_q)) } else { results.first().copied() };
                    match hit {
                        Some((pi, qi)) => {
                            let p = &bank.papers[pi];
                            let q = &p.questions[qi];
                            l_bank_detail(ui, p, q, inner_h - 30.0);
                        }
                        None => {
                            ui.label(RichText::new("没有可显示的题目。").color(FAINT));
                        }
                    }
                } else if paper.questions.is_empty() {
                    ui.horizontal_wrapped(|ui| {
                        chip(ui, &paper.id, VIOLET);
                        chip(ui, "答案存档", AMBER);
                    });
                    ui.add_space(8.0);
                    ui.label(RichText::new(&paper.title).size(15.0).strong().color(TEXT));
                    ui.add_space(6.0);
                    ui.label(RichText::new("当天只保存了答案字母，没有题干与选项，因此无法按题干检索。").size(12.4).color(MUTED));
                    ui.add_space(8.0);
                    let mut keys: Vec<i64> = paper.answers.keys().filter_map(|k| k.parse::<i64>().ok()).collect();
                    keys.sort();
                    egui::ScrollArea::vertical().id_source("answers_only_light").auto_shrink([false, false]).max_height(inner_h - 140.0).show(ui, |ui| {
                        egui::Grid::new("answers_only_grid_light").num_columns(6).spacing([18.0, 8.0]).show(ui, |ui| {
                            for (i, k) in keys.iter().enumerate() {
                                let a = paper.answers.get(&k.to_string()).cloned().unwrap_or_default();
                                ui.label(RichText::new(format!("Q{:<2}  {}", k, a)).size(12.8).color(TEXT_SOFT));
                                if (i + 1) % 6 == 0 {
                                    ui.end_row();
                                }
                            }
                        });
                    });
                } else {
                    match &question {
                        Some(q) => l_bank_detail(ui, &paper, q, inner_h - 30.0),
                        None => {
                            ui.label(RichText::new("点击左侧题目查看详情。").color(FAINT));
                        }
                    }
                }
            });
        });
    }
}

fn l_source_label(source: &str) -> (&'static str, Color32) {
    match source {
        "bank" => ("题库", VIOLET),
        "ai" => ("AI", CYAN),
        "ai-cache" => ("AI 缓存", ACCENT_LIGHT),
        "none" => ("—", FAINT),
        _ => ("—", FAINT),
    }
}

fn l_bank_detail(ui: &mut egui::Ui, paper: &Paper, q: &Question, max_height: f32) {
    egui::ScrollArea::vertical().id_source("bank_detail_scroll_light").auto_shrink([false, false]).max_height(max_height.max(160.0)).show(ui, |ui| {
        ui.horizontal_wrapped(|ui| {
            chip(ui, &format!("Q{}", q.q), ACCENT);
            chip(ui, &paper.id, VIOLET);
            chip(ui, &format!("答案 {}", q.answer), GREEN);
        });
        ui.add_space(8.0);
        ui.label(RichText::new(&q.stem).size(14.8).strong().color(TEXT));
        ui.add_space(8.0);
        for opt in &q.options {
            let is_pick = norm_text(&option_body_rs(opt)) == norm_text(&q.pick);
            l_option_row(ui, opt, is_pick);
        }
        ui.add_space(6.0);
        if q.explanation.is_empty() && q.mnemonic.is_empty() {
            ui.label(RichText::new("这道题暂未收录解析与口诀。").size(12.4).color(FAINT));
        }
        if !q.explanation.is_empty() {
            tinted_frame(CYAN_SOFT, CYAN_SOFT_BORDER).show(ui, |ui| {
                ui.set_min_width(ui.available_width());
                ui.label(RichText::new("解析").size(12.0).strong().color(CYAN));
                ui.add_space(3.0);
                ui.label(RichText::new(&q.explanation).size(13.2).color(TEXT_SOFT));
            });
            ui.add_space(8.0);
        }
        if !q.mnemonic.is_empty() {
            tinted_frame(VIOLET_SOFT, VIOLET_SOFT_BORDER).show(ui, |ui| {
                ui.set_min_width(ui.available_width());
                ui.label(RichText::new("速记").size(12.0).strong().color(VIOLET));
                ui.add_space(3.0);
                ui.label(RichText::new(&q.mnemonic).size(13.2).color(TEXT_SOFT));
            });
            ui.add_space(8.0);
        }
        ui.label(RichText::new(format!("来源：{} · {}", paper.title, paper.subject)).size(11.0).color(FAINT));
    });
}
