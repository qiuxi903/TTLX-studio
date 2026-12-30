// Flat, question-centric bank: one row per question, no paper list.
//
// v1.5.0: data comes from SQLite via paged/filtered `get_questions`; this page
// adds in-place editing, single delete and multi-select bulk delete.

impl TtlxApp {
    fn render_bank_light(&mut self, ui: &mut egui::Ui) {
        let mut rebuild = false;
        let stats = self.questions_stats.clone();
        let explained_total = stats.explained + stats.mysql_answered;
        let mut do_search = false;
        let mut do_reload = false;
        let mut page_delta: i32 = 0;
        let mut filter_changed = false;

        card_frame().show(ui, |ui| {
            ui.set_min_width(ui.available_width());
            ui.horizontal(|ui| {
                ui.label(RichText::new(format!("{} 道题", stats.total)).size(18.0).strong().color(TEXT));
                ui.label(RichText::new(format!("单选 {} · MySQL 实操 {} · 含解析 {} · AI 学习 {}", stats.choice, stats.mysql_practical, explained_total, stats.ai_learned)).size(12.4).color(MUTED));
                ui.with_layout(Layout::right_to_left(Align::Center), |ui| {
                    if l_secondary_btn(ui, "重建题库", 88.0).clicked() {
                        rebuild = true;
                    }
                    if l_secondary_btn(ui, "刷新", 60.0).clicked() {
                        do_reload = true;
                    }
                    let resp = ui.add(
                        egui::TextEdit::singleline(&mut self.bank_search)
                            .hint_text("搜索题干、选项、解析或来源…（回车）")
                            .desired_width(260.0)
                            .margin(egui::Margin::symmetric(10.0, 7.0)),
                    );
                    if resp.lost_focus() && ui.input(|i| i.key_pressed(egui::Key::Enter)) {
                        do_search = true;
                    }
                });
            });
            ui.add_space(8.0);
            ui.horizontal(|ui| {
                let filters = [
                    ("all", "全部", stats.total as usize),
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
                    if ui.add(btn).on_hover_cursor(egui::CursorIcon::PointingHand).clicked() && !selected {
                        self.bank_filter = key.to_string();
                        self.bank_page = 1;
                        self.bank_checked.clear();
                        filter_changed = true;
                    }
                }
                ui.with_layout(Layout::right_to_left(Align::Center), |ui| {
                    if l_secondary_btn(ui, "搜索", 60.0).clicked() {
                        do_search = true;
                    }
                    if !self.bank_search.trim().is_empty() {
                        if l_small_btn(ui, "清空搜索", true).clicked() {
                            self.bank_search.clear();
                            self.bank_page = 1;
                            do_search = true;
                        }
                    }
                    ui.label(RichText::new("数据存于 data\\ttlx.db · 修改即时落库").size(11.4).color(FAINT));
                });
            });
        });
        if rebuild {
            self.rebuild_bank();
        }
        if do_search {
            self.bank_page = 1;
            self.bank_checked.clear();
            self.bank_request();
        } else if filter_changed || do_reload {
            self.bank_request();
        }
        ui.add_space(10.0);

        let selected_id = self
            .bank_selected
            .clone()
            .filter(|id| self.questions.iter().any(|q| &q.id == id))
            .or_else(|| self.questions.first().map(|q| q.id.clone()));
        let selected_q = selected_id.as_ref().and_then(|id| self.questions.iter().find(|q| &q.id == id)).cloned();
        let page = self.bank_page.max(1);
        let pages = self.bank_pages.max(1);
        let filtered = self.bank_filtered.max(self.questions.len() as u32);
        let content_h = (ui.available_height() - 2.0).max(320.0);
        let inner_h = (content_h - 40.0).max(260.0);
        let mut select_id: Option<String> = None;
        let mut open_mysql: Option<String> = None;
        let mut toggle_checked: Option<String> = None;

        // ---- toolbar: bulk selection / delete
        let checked_n = self.bank_checked.len();
        let mut do_delete_checked = false;
        let mut do_confirm_bulk = false;
        let mut do_cancel_bulk = false;
        let mut do_check_all = false;
        let mut do_clear_checked = false;
        card_frame().show(ui, |ui| {
            ui.set_min_width(ui.available_width());
            ui.horizontal_wrapped(|ui| {
                let page_ids: Vec<String> = self.questions.iter().map(|q| q.id.clone()).collect();
                let mut all_checked = !page_ids.is_empty() && page_ids.iter().all(|id| self.bank_checked.contains(id));
                if l_checkbox(ui, &mut all_checked, "全选本页") {
                    do_check_all = all_checked;
                }
                ui.add_space(6.0);
                ui.label(RichText::new(format!("已选 {} 道", checked_n)).size(12.4).color(if checked_n > 0 { ACCENT_LIGHT } else { MUTED }));
                ui.add_space(4.0);
                if checked_n > 0 && l_small_btn(ui, "清空选择", true).clicked() {
                    do_clear_checked = true;
                }
                ui.with_layout(Layout::right_to_left(Align::Center), |ui| {
                    if self.bank_confirm_bulk {
                        if l_danger_btn(ui, &format!("确认删除 {} 道", checked_n), 132.0).clicked() {
                            do_delete_checked = true;
                        }
                        if l_secondary_btn(ui, "取消", 60.0).clicked() {
                            do_cancel_bulk = true;
                        }
                    } else if l_small_btn(ui, "删除所选", checked_n > 0 && !self.bank_saving).clicked() {
                        do_confirm_bulk = true;
                    }
                    if l_small_btn(ui, "上一页", page > 1).clicked() {
                        page_delta = -1;
                    }
                    ui.label(RichText::new(format!("第 {} / {} 页", page, pages)).size(12.2).color(MUTED));
                    if l_small_btn(ui, "下一页", page < pages).clicked() {
                        page_delta = 1;
                    }
                    ui.add_space(6.0);
                    ui.label(RichText::new(format!("筛选结果 {} 道 · 本页 {} 道", filtered, self.questions.len())).size(11.6).color(FAINT));
                });
            });
        });
        if do_check_all {
            let ids: Vec<String> = self.questions.iter().map(|q| q.id.clone()).collect();
            for id in ids {
                self.bank_checked.insert(id);
            }
        }
        if do_clear_checked {
            self.bank_checked.clear();
        }
        if do_confirm_bulk {
            self.bank_confirm_bulk = true;
        }
        if do_cancel_bulk {
            self.bank_confirm_bulk = false;
        }
        if do_delete_checked {
            self.bank_delete_checked();
        }
        if page_delta != 0 {
            let target = (page as i32 + page_delta).clamp(1, pages as i32) as u32;
            if target != page {
                self.bank_page = target;
                self.bank_checked.clear();
                self.bank_request();
            }
        }
        ui.add_space(10.0);

        let mut do_begin_edit = false;
        let mut do_save_edit = false;
        let mut do_cancel_edit = false;
        let mut do_delete_one: Option<String> = None;
        let mut do_confirm_one: Option<String> = None;
        let mut do_cancel_one = false;

        ui.columns(2, |cols| {
            card_frame().show(&mut cols[0], |ui| {
                ui.set_min_width(ui.available_width());
                ui.set_min_height(inner_h);
                ui.horizontal(|ui| {
                    ui.label(RichText::new("题目列表").size(15.0).strong().color(TEXT));
                    ui.label(RichText::new(format!("{} 道", self.questions.len())).size(11.6).color(MUTED));
                });
                ui.add_space(6.0);
                egui::ScrollArea::vertical().id_source("flat_questions_light").auto_shrink([false, false]).max_height(inner_h - 36.0).show(ui, |ui| {
                    if self.questions.is_empty() {
                        ui.add_space(8.0);
                        let msg = if self.bank_search.trim().is_empty() {
                            "题库还是空的。使用 AI 解题或读取 MySQL 实操题后会自动收录到这里。".to_string()
                        } else {
                            format!("没有找到包含「{}」的题目。", self.bank_search.trim())
                        };
                        ui.label(RichText::new(msg).size(12.6).color(FAINT));
                    }
                    for q in &self.questions {
                        let selected = selected_id.as_deref() == Some(q.id.as_str());
                        let checked = self.bank_checked.contains(&q.id);
                        ui.horizontal(|ui| {
                            let mut c = checked;
                            if l_checkbox(ui, &mut c, "") && c != checked {
                                toggle_checked = Some(q.id.clone());
                            }
                            let label = if q.kind == "mysql_practical" {
                                let saved = q.mysql_answer.as_ref().map(|a| a.plan_ready && !a.steps.is_empty()).unwrap_or(false);
                                format!("MySQL 实操 · {} 项任务 · {}{}", q.tasks.len(), truncate_chars(&q.title, 18), if saved { " · 已存答案" } else { "" })
                            } else {
                                format!("单选 · {}", truncate_chars(&q.stem, 24))
                            };
                            if ui.selectable_label(selected, RichText::new(label).size(12.6).color(if selected { ACCENT_LIGHT } else { TEXT_SOFT })).clicked() {
                                select_id = Some(q.id.clone());
                            }
                        });
                    }
                });
            });

            card_frame().show(&mut cols[1], |ui| {
                ui.set_min_width(ui.available_width());
                ui.set_min_height(inner_h);
                match &selected_q {
                    None => {
                        ui.label(RichText::new("点击左侧题目查看详情；用左侧复选框可批量删除。").size(12.8).color(FAINT));
                    }
                    Some(q) => {
                        egui::ScrollArea::vertical().id_source("flat_detail_light").auto_shrink([false, false]).max_height(inner_h - 30.0).show(ui, |ui| {
                            // ---- header + actions
                            ui.horizontal_wrapped(|ui| {
                                if q.kind == "mysql_practical" {
                                    chip(ui, "MySQL 实操", VIOLET);
                                    if !q.database.is_empty() {
                                        chip(ui, &q.database, CYAN);
                                    }
                                    chip(ui, &format!("{} 项任务", q.tasks.len()), ACCENT);
                                    if q.mysql_answer.as_ref().map(|a| a.plan_ready && !a.steps.is_empty()).unwrap_or(false) {
                                        chip(ui, "已保存解答 · 离线可套用", GREEN);
                                    }
                                } else {
                                    chip(ui, "单选题", ACCENT);
                                    if let Some(first) = q.sources.first() {
                                        chip(ui, &truncate_chars(first, 24), VIOLET);
                                    }
                                    chip(ui, &format!("答案 {}", q.answer), GREEN);
                                    if q.sources.len() > 1 {
                                        chip(ui, &format!("{} 个来源", q.sources.len()), MUTED);
                                    }
                                }
                                ui.with_layout(Layout::right_to_left(Align::Center), |ui| {
                                    if self.bank_confirm_delete.as_deref() == Some(q.id.as_str()) {
                                        if l_danger_btn(ui, "确认删除", 84.0).clicked() {
                                            do_delete_one = Some(q.id.clone());
                                        }
                                        if l_secondary_btn(ui, "取消", 56.0).clicked() {
                                            do_cancel_one = true;
                                        }
                                    } else {
                                        if l_small_btn(ui, "删除", !self.bank_saving).clicked() {
                                            do_confirm_one = Some(q.id.clone());
                                        }
                                        if !self.bank_editing {
                                            if l_secondary_btn(ui, "编辑", 64.0).clicked() {
                                                do_begin_edit = true;
                                            }
                                        }
                                    }
                                });
                            });
                            if self.bank_confirm_delete.as_deref() == Some(q.id.as_str()) {
                                ui.add_space(4.0);
                                tinted_frame(RED_SOFT, RED_SOFT_BORDER).show(ui, |ui| {
                                    ui.set_min_width(ui.available_width());
                                    ui.label(RichText::new("删除后无法恢复（可在「备份」中找回历史数据库）。确认删除这道题？").size(12.0).color(RED));
                                });
                            }
                            ui.add_space(8.0);

                            // ---- edit form
                            if self.bank_editing {
                                let mut edit_ui = |ui: &mut egui::Ui, label: &str, value: &mut String, rows: usize| {
                                    ui.label(RichText::new(label).size(12.2).strong().color(TEXT_SOFT));
                                    ui.add(
                                        egui::TextEdit::multiline(value)
                                            .desired_rows(rows)
                                            .desired_width(ui.available_width())
                                            .margin(egui::Margin::symmetric(8.0, 6.0)),
                                    );
                                    ui.add_space(6.0);
                                };
                                if q.kind == "choice" {
                                    edit_ui(ui, "题干", &mut self.bank_edit_stem, 3);
                                    edit_ui(ui, "选项（每行一个）", &mut self.bank_edit_options, 4);
                                    ui.horizontal(|ui| {
                                        ui.label(RichText::new("正确答案").size(12.2).strong().color(TEXT_SOFT));
                                        egui::ComboBox::from_id_source("bank_edit_answer_combo")
                                            .selected_text(RichText::new(if self.bank_edit_answer.is_empty() { "选择".to_string() } else { self.bank_edit_answer.clone() }).color(TEXT))
                                            .width(72.0)
                                            .show_ui(ui, |ui| {
                                                for letter in ["A", "B", "C", "D", "E", "F"] {
                                                    ui.selectable_value(&mut self.bank_edit_answer, letter.to_string(), letter);
                                                }
                                            });
                                        ui.label(RichText::new("修改答案字母会自动重算正确选项文本，题目 ID 保持不变").size(11.0).color(FAINT));
                                    });
                                    ui.add_space(6.0);
                                } else {
                                    edit_ui(ui, "标题", &mut self.bank_edit_stem, 2);
                                }
                                edit_ui(ui, "解析", &mut self.bank_edit_explanation, 4);
                                edit_ui(ui, "速记 / 口诀", &mut self.bank_edit_mnemonic, 2);
                                if !self.bank_edit_error.is_empty() {
                                    tinted_frame(RED_SOFT, RED_SOFT_BORDER).show(ui, |ui| {
                                        ui.set_min_width(ui.available_width());
                                        ui.label(RichText::new(&self.bank_edit_error).size(12.0).color(RED));
                                    });
                                    ui.add_space(4.0);
                                }
                                ui.horizontal(|ui| {
                                    if l_primary_btn(ui, if self.bank_saving { "保存中…" } else { "保存修改" }, ACCENT, 104.0).clicked() {
                                        do_save_edit = true;
                                    }
                                    if l_secondary_btn(ui, "取消", 64.0).clicked() {
                                        do_cancel_edit = true;
                                    }
                                });
                                ui.add_space(8.0);
                            }

                            // ---- read-only detail
                            if q.kind == "mysql_practical" {
                                if !self.bank_editing {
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
                                    } else {
                                        ui.label(RichText::new("这道 MySQL 题尚未保存解答。联网成功解析一次后会自动存入题库，下次相同题目可离线套用。").size(11.8).color(FAINT));
                                        ui.add_space(6.0);
                                    }
                                    if l_primary_btn(ui, "打开 MySQL 实操  →", ACCENT, 178.0).clicked() {
                                        open_mysql = Some(q.id.clone());
                                    }
                                }
                            } else if !self.bank_editing {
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
                                    ui.label(RichText::new("这道题暂未收录解析与口诀，可点击右上角「编辑」补充。").size(12.4).color(FAINT));
                                    ui.add_space(6.0);
                                }
                                if !q.sources.is_empty() {
                                    ui.label(RichText::new(format!("来源：{}", q.sources.join(" · "))).size(11.0).color(FAINT));
                                }
                            }
                        });
                    }
                }
            });
        });

        if let Some(id) = toggle_checked {
            if !self.bank_checked.remove(&id) {
                self.bank_checked.insert(id);
            }
        }
        if let Some(id) = select_id {
            self.bank_selected = Some(id);
            self.bank_editing = false;
            self.bank_confirm_delete = None;
        }
        if do_begin_edit {
            if let Some(q) = &selected_q {
                let q = q.clone();
                self.bank_begin_edit(&q);
            }
        }
        if do_cancel_edit {
            self.bank_editing = false;
            self.bank_edit_error.clear();
        }
        if do_save_edit {
            if let Some(q) = &selected_q {
                let q = q.clone();
                self.bank_save_edit(&q);
            }
        }
        if let Some(id) = do_confirm_one {
            self.bank_confirm_delete = Some(id);
        }
        if do_cancel_one {
            self.bank_confirm_delete = None;
        }
        if let Some(id) = do_delete_one {
            self.bank_delete_one(&id);
        }
        if let Some(id) = open_mysql {
            self.bank_selected = Some(id.clone());
            self.wlks_load_collected(&id);
            self.tab = Tab::Mysql;
        }
    }
}
