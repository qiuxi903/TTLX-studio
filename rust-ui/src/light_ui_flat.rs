// Flat, question-centric bank: one row per question, no paper list.

impl TtlxApp {
    fn render_bank_light(&mut self, ui: &mut egui::Ui) {
        let mut rebuild = false;
        let total = self.questions.len();
        let stats = self.questions_stats.clone();
        let explained_total = stats.explained + stats.mysql_answered;
        card_frame().show(ui, |ui| {
            ui.set_min_width(ui.available_width());
            ui.horizontal(|ui| {
                ui.label(RichText::new(format!("{} 道题", total)).size(18.0).strong().color(TEXT));
                ui.label(RichText::new(format!("单选 {} · MySQL 实操 {} · 含解析 {}", stats.choice, stats.mysql_practical, explained_total)).size(12.4).color(MUTED));
                ui.with_layout(Layout::right_to_left(Align::Center), |ui| {
                    if l_secondary_btn(ui, "重建题库", 88.0).clicked() {
                        rebuild = true;
                    }
                    ui.add(
                        egui::TextEdit::singleline(&mut self.bank_search)
                            .hint_text("搜索题目、选项、解析或来源…")
                            .desired_width(250.0)
                            .margin(egui::Margin::symmetric(10.0, 7.0)),
                    );
                });
            });
            ui.add_space(8.0);
            ui.horizontal(|ui| {
                let filters = [
                    ("all", "全部", total),
                    ("choice", "单选题", stats.choice as usize),
                    ("mysql", "MySQL 实操", stats.mysql_practical as usize),
                    ("explained", "含解析", explained_total as usize),
                ];
                for (key, label, count) in filters {
                    let selected = self.bank_filter == key;
                    let text = format!("{} {}", label, count);
                    let btn = egui::Button::new(RichText::new(text).size(12.6).color(if selected { ACCENT_LIGHT } else { TEXT_SOFT }))
                        .fill(if selected { ACCENT_SOFT } else { Color32::WHITE })
                        .stroke(Stroke::new(1.0_f32, if selected { ACCENT } else { BORDER }))
                        .rounding(egui::Rounding::same(18.0))
                        .min_size(egui::vec2(0.0, 30.0));
                    if ui.add(btn).on_hover_cursor(egui::CursorIcon::PointingHand).clicked() {
                        self.bank_filter = key.to_string();
                    }
                }
                ui.with_layout(Layout::right_to_left(Align::Center), |ui| {
                    ui.label(RichText::new("按题目组织 · 相同题目自动合并来源").size(11.4).color(FAINT));
                });
            });
        });
        if rebuild {
            self.rebuild_bank();
        }
        ui.add_space(12.0);

        let query = self.bank_search.trim().to_lowercase();
        let filter = self.bank_filter.clone();
        let has_saved_mysql_answer = |q: &FlatQuestion| -> bool {
            q.kind == "mysql_practical"
                && (q.guide_available
                    || q.mysql_answer
                        .as_ref()
                        .map(|a| a.plan_ready && !a.truncated && !a.steps.is_empty())
                        .unwrap_or(false))
        };
        let filtered: Vec<&FlatQuestion> = self
            .questions
            .iter()
            .filter(|q| match filter.as_str() {
                "choice" => q.kind == "choice",
                "mysql" => q.kind == "mysql_practical",
                "explained" => !q.explanation.is_empty() || has_saved_mysql_answer(q),
                _ => true,
            })
            .filter(|q| {
                if query.is_empty() {
                    return true;
                }
                q.title.to_lowercase().contains(&query)
                    || q.stem.to_lowercase().contains(&query)
                    || q.options.iter().any(|o| o.to_lowercase().contains(&query))
                    || q.explanation.to_lowercase().contains(&query)
                    || q.sources.iter().any(|s| s.to_lowercase().contains(&query))
                    || q.database.to_lowercase().contains(&query)
            })
            .collect();
        let selected_id = self
            .bank_selected
            .clone()
            .filter(|id| filtered.iter().any(|q| &q.id == id))
            .or_else(|| filtered.first().map(|q| q.id.clone()));
        let selected_q = selected_id.as_ref().and_then(|id| self.questions.iter().find(|q| &q.id == id)).cloned();
        let content_h = (ui.available_height() - 2.0).max(320.0);
        let inner_h = (content_h - 40.0).max(260.0);
        let mut select_id: Option<String> = None;
        let mut open_mysql: Option<String> = None;

        ui.columns(2, |cols| {
            card_frame().show(&mut cols[0], |ui| {
                ui.set_min_width(ui.available_width());
                ui.set_min_height(inner_h);
                ui.horizontal(|ui| {
                    ui.label(RichText::new("题目列表").size(15.0).strong().color(TEXT));
                    ui.label(RichText::new(format!("{} 道", filtered.len())).size(11.6).color(MUTED));
                });
                ui.add_space(6.0);
                egui::ScrollArea::vertical().id_source("flat_questions_light").auto_shrink([false, false]).max_height(inner_h - 36.0).show(ui, |ui| {
                    if filtered.is_empty() {
                        ui.add_space(8.0);
                        ui.label(RichText::new("没有符合条件的题目。").size(12.6).color(FAINT));
                    }
                    for q in &filtered {
                        let selected = selected_id.as_deref() == Some(q.id.as_str());
                        let label = if q.kind == "mysql_practical" {
                            let saved = q.mysql_answer.as_ref().map(|a| a.plan_ready && !a.steps.is_empty()).unwrap_or(false);
                            format!("MySQL 实操 · {} 项任务 · {}{}", q.tasks.len(), truncate_chars(&q.title, 18), if saved { " · 已存答案" } else { "" })
                        } else {
                            format!("单选 · {}", truncate_chars(&q.stem, 24))
                        };
                        if ui.selectable_label(selected, RichText::new(label).size(12.6).color(if selected { ACCENT_LIGHT } else { TEXT_SOFT })).clicked() {
                            select_id = Some(q.id.clone());
                        }
                    }
                });
            });

            card_frame().show(&mut cols[1], |ui| {
                ui.set_min_width(ui.available_width());
                ui.set_min_height(inner_h);
                match &selected_q {
                    None => {
                        ui.label(RichText::new("点击左侧题目查看详情。").size(12.8).color(FAINT));
                    }
                    Some(q) if q.kind == "mysql_practical" => {
                        egui::ScrollArea::vertical().id_source("flat_mysql_detail_light").auto_shrink([false, false]).max_height(inner_h - 30.0).show(ui, |ui| {
                            ui.horizontal_wrapped(|ui| {
                                chip(ui, "MySQL 实操", VIOLET);
                                if !q.database.is_empty() {
                                    chip(ui, &q.database, CYAN);
                                }
                                chip(ui, &format!("{} 项任务", q.tasks.len()), ACCENT);
                                if q.guide_available {
                                    chip(ui, "含参考解答", GREEN);
                                }
                                if q.mysql_answer.as_ref().map(|a| a.plan_ready && !a.steps.is_empty()).unwrap_or(false) {
                                    chip(ui, "已保存解答 · 离线可套用", GREEN);
                                    if let Some(ans) = q.mysql_answer.as_ref() {
                                        chip(ui, &format!("{} 步", ans.steps.len()), ACCENT);
                                    }
                                }
                            });
                            ui.add_space(8.0);
                            ui.label(RichText::new(&q.title).size(15.5).strong().color(TEXT));
                            ui.add_space(4.0);
                            if !q.answer_folder.is_empty() {
                                ui.label(RichText::new(format!("答题文件夹：{}", q.answer_folder)).size(11.6).color(FAINT));
                            }
                            ui.add_space(8.0);
                            for t in &q.tasks {
                                soft_frame().show(ui, |ui| {
                                    ui.set_min_width(ui.available_width());
                                    ui.horizontal(|ui| {
                                        chip(ui, &format!("{}", t.no), ACCENT);
                                    });
                                    ui.add_space(2.0);
                                    ui.add(egui::Label::new(RichText::new(&t.text).size(12.5).color(TEXT_SOFT)).wrap());
                                });
                                ui.add_space(6.0);
                            }
                            ui.add_space(4.0);
                            if let Some(ans) = q.mysql_answer.as_ref() {
                                if ans.plan_ready && !ans.truncated && !ans.steps.is_empty() {
                                    ui.add_space(4.0);
                                    tinted_frame(CYAN_SOFT, CYAN_SOFT_BORDER).show(ui, |ui| {
                                        ui.set_min_width(ui.available_width());
                                        ui.horizontal_wrapped(|ui| {
                                            ui.label(RichText::new("已保存的 MySQL 解答").size(13.0).strong().color(CYAN));
                                            chip(ui, "无需联网 · 直接套用", GREEN);
                                            if !ans.generated_at.is_empty() {
                                                ui.label(RichText::new(format!("保存于 {}", ans.generated_at)).size(10.8).color(FAINT));
                                            }
                                        });
                                        if !ans.model.is_empty() {
                                            ui.label(RichText::new(format!("生成模型：{}", ans.model)).size(10.8).color(FAINT));
                                        }
                                        ui.add_space(4.0);
                                        render_mysql_markdown(ui, &ans.markdown);
                                    });
                                    ui.add_space(8.0);
                                }
                            } else if !q.guide_available {
                                ui.label(RichText::new("这道 MySQL 题尚未保存解答。联网成功解析一次后会自动存入题库，下次相同题目可离线套用。").size(11.8).color(FAINT));
                                ui.add_space(6.0);
                            }
                            if l_primary_btn(ui, "打开 MySQL 实操  →", ACCENT, 178.0).clicked() {
                                open_mysql = Some(q.id.clone());
                            }
                        });
                    }
                    Some(q) => {
                        egui::ScrollArea::vertical().id_source("flat_choice_detail_light").auto_shrink([false, false]).max_height(inner_h - 30.0).show(ui, |ui| {
                            ui.horizontal_wrapped(|ui| {
                                chip(ui, "单选题", ACCENT);
                                if let Some(first) = q.sources.first() {
                                    chip(ui, &truncate_chars(first, 24), VIOLET);
                                }
                                chip(ui, &format!("答案 {}", q.answer), GREEN);
                                if q.sources.len() > 1 {
                                    chip(ui, &format!("{} 个来源", q.sources.len()), MUTED);
                                }
                            });
                            ui.add_space(8.0);
                            ui.label(RichText::new(&q.stem).size(14.8).strong().color(TEXT));
                            ui.add_space(8.0);
                            for opt in &q.options {
                                let is_pick = norm_text(&option_body_rs(opt)) == norm_text(&q.pick);
                                l_option_row(ui, opt, is_pick);
                            }
                            ui.add_space(6.0);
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
                            if q.explanation.is_empty() && q.mnemonic.is_empty() {
                                ui.label(RichText::new("这道题暂未收录解析与口诀。").size(12.4).color(FAINT));
                                ui.add_space(6.0);
                            }
                            if !q.sources.is_empty() {
                                ui.label(RichText::new(format!("来源：{}", q.sources.join(" · "))).size(11.0).color(FAINT));
                            }
                        });
                    }
                }
            });
        });
        if let Some(id) = select_id {
            self.bank_selected = Some(id);
        }
        if let Some(id) = open_mysql {
            self.bank_selected = Some(id.clone());
            self.wlks_load_collected(&id);
            self.tab = Tab::Mysql;
        }
    }
}
