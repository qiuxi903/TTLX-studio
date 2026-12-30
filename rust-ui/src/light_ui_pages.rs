// Light-theme Smart Answer and Question Bank pages.

impl TtlxApp {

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

        l_columns(ui, 3, |cols| {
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
