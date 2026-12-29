// MySQL practical-practice workspace for WLKS / TTLX (offline-first).
//
// Layout: workflow toolbar on top, current question on the left and the
// saved / AI solution on the right.  Answers come from the local question
// bank first; AI is only needed once per question.

impl TtlxApp {
    /// Load a MySQL solution saved in the local question bank so the same
    /// question can be reviewed / applied offline without calling AI again.
    fn load_saved_mysql_answer(&mut self, q: &FlatQuestion) -> bool {
        if let Some(ans) = q.mysql_answer.as_ref() {
            if ans.plan_ready && !ans.truncated && !ans.steps.is_empty() {
                self.wlks_ai_markdown = ans.markdown.clone();
                self.wlks_ai_model = ans.model.clone();
                self.wlks_ai_latency_ms = ans.latency_ms;
                self.wlks_ai_plan_steps = ans.steps.len();
                self.wlks_ai_steps = ans.steps.clone();
                self.wlks_ai_apply_ready = true;
                self.wlks_ai_apply_confirm = false;
                self.wlks_ai_apply_result = None;
                self.wlks_verify_result = None;
                self.wlks_report_path = None;
                self.wlks_report_markdown.clear();
                self.wlks_ai_from_bank = true;
                return true;
            }
        }
        self.wlks_ai_from_bank = false;
        self.wlks_ai_steps.clear();
        false
    }

    fn render_mysql_light(&mut self, ui: &mut egui::Ui) {
        let mut do_refresh = false;
        let mut do_read = false;
        let mut do_solve = false;
        let mut do_one_click = false;
        let mut do_ai_begin_apply = false;
        let mut do_ai_apply = false;
        let mut do_ai_cancel_apply = false;
        let mut do_verify = false;
        let mut do_report = false;
        let mut do_open_report = false;
        let mut do_load_last: Option<String> = None;

        let reset_scroll = self.mysql_scroll_reset > 0;
        if reset_scroll {
            self.mysql_scroll_reset = self.mysql_scroll_reset.saturating_sub(1);
        }

        let status = self.wlks_status.clone();
        let question = self.wlks_question.clone();
        let loading = self.wlks_loading;
        let ai_running = self.wlks_ai_running;
        let ai_started = self.wlks_ai_started;
        let ai_latency_ms = self.wlks_ai_latency_ms;
        let ai_from_bank = self.wlks_ai_from_bank;
        let ai_markdown = self.wlks_ai_markdown.clone();
        let ai_model = self.wlks_ai_model.clone();
        let ai_apply_ready = self.wlks_ai_apply_ready;
        let ai_apply_confirm = self.wlks_ai_apply_confirm;
        let ai_applying = self.wlks_ai_applying;
        let ai_plan_steps = self.wlks_ai_plan_steps;
        let ai_steps = self.wlks_ai_steps.clone();
        let ai_apply_result = self.wlks_ai_apply_result.clone();
        let verify_result = self.wlks_verify_result.clone();
        let verifying = self.wlks_verifying;
        let report_path = self.wlks_report_path.clone();
        let report_running = self.wlks_report_running;
        let ai_ready = self.status.as_ref().map(|s| s.ai.ready).unwrap_or(false);
        let history = self.wlks_history;
        let error = self.wlks_error.clone();
        let ttlx_running = self.client_flags.ttlx_running;
        let wlks_running = self.client_flags.wlks_running;

        // ---- Top workflow card (same controls as Smart Answer's scan/solve/write/verify/report)
        card_frame().show(ui, |ui| {
            ui.set_min_width(ui.available_width());
            ui.horizontal_wrapped(|ui| {
                ui.label(RichText::new("MySQL 智能答题").size(15.8).strong().color(TEXT));
                chip(ui, if ttlx_running { "● 天天乐学 运行中" } else { "● 天天乐学 未运行" }, if ttlx_running { GREEN } else { MUTED });
                chip(ui, if wlks_running { "● WLKS 运行中" } else { "● WLKS 未运行" }, if wlks_running { GREEN } else { MUTED });
                if let Some(st) = &status {
                    if st.mysql.connected {
                        chip(ui, &format!("● MySQL 已连接 :{}", st.mysql.port.unwrap_or(0)), GREEN);
                    } else if st.mysql.server_online {
                        chip(ui, &format!("● MySQL 在线 · 缺少 {}", st.mysql.database), AMBER);
                    } else {
                        chip(ui, "● MySQL 未连接", RED);
                    }
                    chip(ui, &format!("已收集 MySQL 题 {}", st.question_count), VIOLET);
                }
                ui.with_layout(Layout::right_to_left(Align::Center), |ui| {
                    ui.add_enabled_ui(!loading && !ai_running, |ui| {
                        if l_primary_btn(ui, if loading { "读取中…" } else { "▶  一键智能答题" }, ACCENT, 172.0).clicked() {
                            do_one_click = true;
                        }
                    });
                });
            });
            ui.add_space(8.0);
            ui.horizontal_wrapped(|ui| {
                ui.label(RichText::new("解题模式").size(12.6).color(MUTED));
                egui::ComboBox::from_id_source("mysql_mode_light")
                    .selected_text(RichText::new(mode_label(&self.mode)).color(TEXT))
                    .width(150.0)
                    .show_ui(ui, |ui| {
                        ui.selectable_value(&mut self.mode, "bank_first".to_string(), "题库优先 + AI 补漏");
                        ui.selectable_value(&mut self.mode, "bank_only".to_string(), "仅本地题库");
                        ui.selectable_value(&mut self.mode, "ai_only".to_string(), "仅 AI 解题");
                    });
                ui.add_space(6.0);
                l_checkbox(ui, &mut self.auto_answer, "解完自动写入数据库与答题文件");
                ui.add_space(6.0);
                if l_small_btn(ui, "刷新状态", true).clicked() {
                    do_refresh = true;
                }
            });
            ui.add_space(6.0);
            ui.horizontal_wrapped(|ui| {
                let busy = loading || ai_running || ai_applying || verifying || report_running;
                let can_solve = !busy && question.is_some() && self.connected;
                let can_write = !busy && question.is_some() && ai_apply_ready && self.connected;
                let can_check = !busy && question.is_some() && (ai_apply_ready || !ai_steps.is_empty()) && self.connected;
                if l_small_btn(ui, "仅扫描", !busy && self.connected).clicked() {
                    do_read = true;
                }
                if l_small_btn(ui, "仅解题", can_solve).clicked() {
                    do_solve = true;
                }
                if l_small_btn(ui, "写入答案", can_write).clicked() {
                    do_ai_begin_apply = true;
                }
                if l_small_btn(ui, if verifying { "校验中…" } else { "回读校验" }, can_check).clicked() {
                    do_verify = true;
                }
                if l_small_btn(ui, if report_running { "生成中…" } else { "生成报告" }, can_check).clicked() {
                    do_report = true;
                }
                ui.add_space(4.0);
                if ai_running {
                    ui.spinner();
                    let secs = ai_started.map(|t| t.elapsed().as_secs()).unwrap_or(0);
                    ui.label(RichText::new(format!("解题中… {secs}s")).size(12.0).color(ACCENT_LIGHT));
                } else if loading {
                    ui.label(RichText::new("正在从客户端读取题目…").size(12.0).color(ACCENT_LIGHT));
                } else if ai_applying {
                    ui.label(RichText::new("正在写入数据库与答题文件…").size(12.0).color(ACCENT_LIGHT));
                } else if report_running {
                    ui.label(RichText::new("正在生成报告…").size(12.0).color(ACCENT_LIGHT));
                } else {
                    ui.label(RichText::new("先进入天天乐学 / WLKS 的 MySQL 做题页，再点「一键智能答题」或「仅扫描」").size(11.6).color(FAINT));
                }
            });
            if let Some(st) = &status {
                if !st.mysql.connected {
                    ui.add_space(6.0);
                    let text = if st.mysql.server_online {
                        st.mysql.error.clone()
                    } else {
                        format!("MySQL 未连接：{}。请确认练习环境已启动（本地 MySQL 默认尝试端口 6033 / 3306）。", st.mysql.error)
                    };
                    tinted_frame(AMBER_SOFT, AMBER_SOFT_BORDER).show(ui, |ui| {
                        ui.set_min_width(ui.available_width());
                        ui.label(RichText::new(text).size(12.2).color(AMBER));
                    });
                }
            }
            if !error.is_empty() {
                ui.add_space(6.0);
                tinted_frame(RED_SOFT, RED_SOFT_BORDER).show(ui, |ui| {
                    ui.set_min_width(ui.available_width());
                    ui.label(RichText::new(&error).size(12.2).color(RED));
                });
            }
        });
        ui.add_space(12.0);

        // ---- Left: question | Right: answer
        let body_h = (ui.available_height() - 4.0).max(360.0);
        let inner_h = (body_h - 74.0).max(260.0);

        ui.columns(2, |cols| {
            // ============================ Left: question
            card_frame().show(&mut cols[0], |ui| {
                ui.set_min_width(ui.available_width());
                ui.set_min_height(body_h);
                ui.horizontal_wrapped(|ui| {
                    l_step_badge(ui, "题");
                    ui.label(RichText::new("当前题目").size(15.8).strong().color(TEXT));
                    if let Some(q) = &question {
                        chip(ui, &format!("{} 项任务", q.tasks.len()), ACCENT);
                        if !q.database.is_empty() {
                            chip(ui, &q.database, CYAN);
                        }
                        if history {
                            chip(ui, "上次收集 · 非实时", AMBER);
                        }
                    }
                });
                ui.add_space(6.0);
                match &question {
                    Some(q) => {
                        egui::ScrollArea::vertical()
                            .id_source("mysql_question_scroll_light")
                            .auto_shrink([false, false])
                            .max_height(inner_h)
                            .show(ui, |ui| {
                                ui.label(RichText::new(&q.title).size(15.0).strong().color(TEXT));
                                if !q.answer_folder.is_empty() {
                                    ui.add_space(2.0);
                                    ui.label(RichText::new(format!("答题文件夹：{}", q.answer_folder)).size(11.4).color(FAINT));
                                }
                                ui.add_space(8.0);
                                render_mysql_question_details(ui, q);
                            });
                    }
                    None => {
                        ui.add_space(18.0);
                        ui.label(RichText::new(if loading {
                            "正在读取 MySQL 当前题目…"
                        } else {
                            "还没有读取到题目。请先在天天乐学学生端或 WLKS K_CLIENT.EXE 进入 MySQL 做题页，再点击上方「一键智能答题」或「仅扫描」。"
                        }).size(12.6).color(if loading { ACCENT_LIGHT } else { MUTED }));
                        if let Some(last) = self.questions.iter().find(|q| q.kind == "mysql_practical").cloned() {
                            ui.add_space(10.0);
                            ui.horizontal_wrapped(|ui| {
                                if l_secondary_btn(ui, "载入上次收集的题目", 164.0).clicked() {
                                    do_load_last = Some(last.id.clone());
                                }
                                ui.label(RichText::new(format!("{} · {} 项任务（复习用）", last.title, last.tasks.len())).size(11.6).color(FAINT));
                            });
                        }
                    }
                }
            });

            // ============================ Right: answer
            card_frame().show(&mut cols[1], |ui| {
                ui.set_min_width(ui.available_width());
                ui.set_min_height(body_h);
                ui.horizontal_wrapped(|ui| {
                    l_step_badge(ui, "答");
                    ui.label(RichText::new(if ai_from_bank { "解答 · 题库保存" } else { "解答 · 答案与解析" }).size(15.8).strong().color(TEXT));
                    if ai_running {
                        chip(ui, "生成中…", ACCENT);
                    } else if ai_from_bank {
                        chip(ui, "离线可套用", GREEN);
                    } else if ai_apply_ready {
                        chip(ui, "AI 方案 · 已存题库", CYAN);
                    }
                    if !ai_model.is_empty() && !ai_running {
                        chip(ui, &ai_model, CYAN);
                    }
                    if let Some(ms) = ai_latency_ms {
                        if !ai_running {
                            chip(ui, &format!("耗时 {:.1}s", ms as f64 / 1000.0), MUTED);
                        }
                    }
                    ui.with_layout(Layout::right_to_left(Align::Center), |ui| {
                        if ai_apply_ready && !ai_running {
                            ui.add_enabled_ui(!ai_applying, |ui| {
                                if l_primary_btn(ui, if ai_applying { "写入中…" } else if ai_from_bank { "应用题库答案" } else { "写入答案" }, ACCENT, 128.0).clicked() {
                                    do_ai_begin_apply = true;
                                }
                            });
                        }
                    });
                });
                ui.add_space(6.0);
                egui::ScrollArea::vertical()
                    .id_source("mysql_answer_scroll_light")
                    .auto_shrink([false, false])
                    .max_height(inner_h)
                    .show(ui, |ui| {
                        if ai_running {
                            ui.add_space(16.0);
                            ui.horizontal(|ui| {
                                ui.spinner();
                                ui.label(RichText::new("正在生成结构化解答与可执行步骤，请稍候…").size(13.0).color(ACCENT_LIGHT));
                            });
                            ui.add_space(6.0);
                            ui.label(RichText::new("首次解题通常需要 30–120 秒；成功后会保存到题库，下次相同题目直接离线套用，无需再调用 AI。").size(11.8).color(MUTED));
                        } else if ai_markdown.is_empty() && ai_steps.is_empty() {
                            ui.add_space(12.0);
                            soft_frame().show(ui, |ui| {
                                ui.set_min_width(ui.available_width());
                                ui.label(RichText::new("还没有解答").size(14.0).strong().color(TEXT_SOFT));
                                ui.add_space(4.0);
                                ui.label(RichText::new("点击上方「一键智能答题」或「仅解题」：先查本地题库，命中就直接离线套用；未命中再调用 AI，并自动保存到题库。").size(12.2).color(MUTED));
                                ui.add_space(4.0);
                                ui.label(RichText::new("也可以点「仅扫描」只读取并收集当前题目，稍后再解题。").size(12.0).color(FAINT));
                            });
                            if !ai_ready {
                                ui.add_space(8.0);
                                ui.label(RichText::new("当前未配置 AI 模型：仍可读取题目、查看题库已保存答案；需要首次 AI 解题时请到「设置」填写 API Key。").size(11.6).color(FAINT));
                            }
                        } else {
                            if ai_apply_ready {
                                let desc = if ai_from_bank {
                                    format!("题库已保存的可执行方案：共 {} 步（含数据库 SQL / 答案文件），无需联网即可直接套用。点击右上角「应用题库答案」确认后写入。", ai_plan_steps)
                                } else {
                                    format!("已生成可执行方案：共 {} 步，并已保存到题库。点击右上角「写入答案」确认后执行数据库 SQL 并写回答题文件（原文件先备份）。", ai_plan_steps)
                                };
                                tinted_frame(if ai_from_bank { GREEN_SOFT } else { CYAN_SOFT }, if ai_from_bank { GREEN_SOFT_BORDER } else { CYAN_SOFT_BORDER }).show(ui, |ui| {
                                    ui.set_min_width(ui.available_width());
                                    ui.label(RichText::new(desc).size(12.0).color(TEXT_SOFT));
                                });
                                ui.add_space(8.0);
                            }
                            if !ai_steps.is_empty() {
                                ui.horizontal(|ui| {
                                    ui.label(RichText::new(format!("可执行步骤（按题号分区 · {} 步）", ai_steps.len())).size(13.2).strong().color(TEXT));
                                    chip(ui, "SQL 写入数据库 · 文件写入答题文件夹", MUTED);
                                });
                                ui.add_space(4.0);
                                render_mysql_plan_steps(ui, &ai_steps);
                                ui.add_space(8.0);
                            }
                            if !ai_markdown.is_empty() {
                                ui.label(RichText::new("解析说明").size(13.2).strong().color(TEXT));
                                ui.add_space(4.0);
                                soft_frame().show(ui, |ui| {
                                    ui.set_min_width(ui.available_width());
                                    render_mysql_markdown(ui, &ai_markdown);
                                });
                            }
                        }

                        if ai_apply_confirm {
                            ui.add_space(10.0);
                            tinted_frame(AMBER_SOFT, AMBER_SOFT_BORDER).show(ui, |ui| {
                                ui.set_min_width(ui.available_width());
                                ui.label(RichText::new(if ai_from_bank { "确认应用题库保存的答案并写回？" } else { "确认执行方案并写回？" }).size(14.0).strong().color(AMBER));
                                ui.add_space(3.0);
                                ui.label(RichText::new(format!("将按{}执行 {} 步：在当前练习数据库执行 SQL，并把答案文件写入答题文件夹。", if ai_from_bank { "题库保存的解答" } else { " AI 方案" }, ai_plan_steps)).size(12.2).color(TEXT_SOFT));
                                ui.label(RichText::new("原答题文件会先备份为 .bak-时间戳；数据库操作会立即提交。若数据库已是上次应用后的状态，重复执行可能提示对象已存在。").size(12.2).color(TEXT_SOFT));
                                ui.add_space(8.0);
                                ui.horizontal(|ui| {
                                    if l_primary_btn(ui, if ai_from_bank { "确认应用题库答案" } else { "确认执行并写回" }, ACCENT, 168.0).clicked() {
                                        do_ai_apply = true;
                                    }
                                    if l_secondary_btn(ui, "取消", 84.0).clicked() {
                                        do_ai_cancel_apply = true;
                                    }
                                });
                            });
                        }
                        if let Some(res) = &ai_apply_result {
                            ui.add_space(10.0);
                            let (fill, border, accent) = if res.ok { (GREEN_SOFT, GREEN_SOFT_BORDER, GREEN) } else { (AMBER_SOFT, AMBER_SOFT_BORDER, AMBER) };
                            tinted_frame(fill, border).show(ui, |ui| {
                                ui.set_min_width(ui.available_width());
                                ui.label(RichText::new(if res.ok { if ai_from_bank { "√ 题库答案写入完成" } else { "√ 方案写入完成" } } else { "! 方案写入未完全成功" }).size(13.8).strong().color(accent));
                                ui.label(RichText::new(&res.message).size(12.2).color(TEXT_SOFT));
                                if !res.ok {
                                    for step in &res.results {
                                        if !step.ok {
                                            ui.label(RichText::new(format!("第 {} 步 · {}：{}", step.no, step.title, step.detail)).size(12.0).color(RED));
                                        }
                                    }
                                }
                                if let Some(v) = &res.verification {
                                    ui.add_space(2.0);
                                    egui::CollapsingHeader::new(RichText::new(format!("查看写入详情 · {}/{} 项通过", v.checks.iter().filter(|c| c.ok).count(), v.checks.len())).size(12.0).color(accent))
                                        .id_source("wlks_ai_apply_verify_light")
                                        .default_open(!res.ok)
                                        .show(ui, |ui| {
                                            for c in &v.checks {
                                                render_mysql_check_row(ui, &c.name, c.ok, &c.detail);
                                            }
                                        });
                                }
                            });
                        }
                        if let Some(v) = &verify_result {
                            ui.add_space(10.0);
                            let (fill, border, accent) = if v.ok { (GREEN_SOFT, GREEN_SOFT_BORDER, GREEN) } else { (AMBER_SOFT, AMBER_SOFT_BORDER, AMBER) };
                            tinted_frame(fill, border).show(ui, |ui| {
                                ui.set_min_width(ui.available_width());
                                let passed = v.checks.iter().filter(|c| c.ok).count();
                                ui.horizontal_wrapped(|ui| {
                                    ui.label(RichText::new(if v.ok { "√ 回读校验通过" } else { "! 回读校验未完全通过" }).size(13.8).strong().color(accent));
                                    chip(ui, &format!("{}/{} 项", passed, v.checks.len()), accent);
                                    if let Some(port) = v.port {
                                        chip(ui, &format!("MySQL :{}", port), MUTED);
                                    }
                                });
                                ui.add_space(4.0);
                                for c in &v.checks {
                                    render_mysql_check_row(ui, &c.name, c.ok, &c.detail);
                                }
                            });
                        }
                        if let Some(path) = &report_path {
                            ui.add_space(10.0);
                            tinted_frame(VIOLET_SOFT, VIOLET_SOFT_BORDER).show(ui, |ui| {
                                ui.set_min_width(ui.available_width());
                                ui.horizontal_wrapped(|ui| {
                                    ui.label(RichText::new("√ 实操报告已生成").size(13.8).strong().color(VIOLET));
                                    if l_secondary_btn(ui, "打开报告", 88.0).clicked() {
                                        do_open_report = true;
                                    }
                                });
                                ui.label(RichText::new(path).size(11.2).color(FAINT));
                            });
                        }
                    });
            });
        });

        if self.wlks_ai_running {
            ui.ctx().request_repaint_after(Duration::from_millis(250));
        }
        if do_refresh {
            self.refresh_wlks();
        }
        if do_read {
            self.wlks_read();
        }
        if do_one_click {
            self.wlks_one_click();
        }
        if do_solve {
            self.wlks_solve_begin();
        }
        if do_ai_begin_apply {
            self.wlks_ai_begin_apply();
        }
        if do_ai_apply {
            self.wlks_ai_do_apply();
        }
        if do_ai_cancel_apply {
            self.wlks_ai_apply_confirm = false;
        }
        if do_verify {
            self.wlks_verify();
        }
        if do_report {
            self.wlks_report();
        }
        if do_open_report {
            if let Some(path) = &self.wlks_report_path {
                let path = path.clone();
                self.open_path(&path);
            }
        }
        if let Some(qid) = do_load_last {
            self.wlks_load_collected(&qid);
        }
    }
}

fn mysql_intro_fallback(q: &FlatQuestion) -> String {
    let mut out: Vec<String> = Vec::new();
    for raw in q.stem.lines() {
        let line = raw.trim();
        if line.is_empty() {
            if !out.is_empty() && out.last().map(|s| !s.is_empty()).unwrap_or(false) {
                out.push(String::new());
            }
            continue;
        }
        if line.chars().count() >= 4
            && line.chars().all(|c| matches!(c, '-' | '_' | '=' | '—' | '─') || c.is_whitespace())
        {
            continue;
        }
        let starts_task = q.tasks.iter().any(|task| {
            let prefix = task.no.to_string();
            match line.strip_prefix(&prefix) {
                Some(rest) => {
                    let rest = rest.trim_start();
                    rest.starts_with('.') || rest.starts_with('．') || rest.starts_with('、')
                }
                None => false,
            }
        });
        if starts_task {
            break;
        }
        out.push(line.to_string());
    }
    while out.last().map(|s| s.is_empty()).unwrap_or(false) {
        out.pop();
    }
    out.join("\n")
}

fn mysql_intro_text(q: &FlatQuestion) -> String {
    let clean = q.intro.trim();
    if !clean.is_empty() {
        clean.to_string()
    } else {
        mysql_intro_fallback(q)
    }
}

fn render_mysql_question_details(ui: &mut egui::Ui, q: &FlatQuestion) {
    let intro = mysql_intro_text(q);
    if !intro.is_empty() {
        ui.horizontal(|ui| {
            ui.label(RichText::new("题目说明").size(13.2).strong().color(ACCENT_LIGHT));
            chip(ui, "数据库信息 / 其他内容", MUTED);
        });
        ui.add_space(4.0);
        egui::Frame::none()
            .fill(CARD_ALT)
            .rounding(egui::Rounding::same(10.0))
            .inner_margin(egui::Margin::same(12.0))
            .stroke(Stroke::new(1.0_f32, BORDER))
            .show(ui, |ui| {
                ui.set_min_width(ui.available_width());
                ui.add(egui::Label::new(RichText::new(&intro).size(12.4).color(TEXT_SOFT)).wrap());
            });
        ui.add_space(10.0);
    }
    if q.tasks.is_empty() {
        if intro.is_empty() {
            soft_frame().show(ui, |ui| {
                ui.set_min_width(ui.available_width());
                ui.add(egui::Label::new(RichText::new(&q.stem).size(12.4).color(TEXT_SOFT)).wrap());
            });
        }
        return;
    }
    ui.horizontal(|ui| {
        ui.label(RichText::new(format!("全部任务（按题号分区 · {} 项）", q.tasks.len())).size(13.2).strong().color(ACCENT_LIGHT));
    });
    ui.add_space(4.0);
    for task in &q.tasks {
        egui::Frame::none()
            .fill(Color32::WHITE)
            .rounding(egui::Rounding::same(10.0))
            .inner_margin(egui::Margin::same(12.0))
            .stroke(Stroke::new(1.0_f32, BORDER))
            .show(ui, |ui| {
                ui.set_min_width(ui.available_width());
                ui.horizontal(|ui| {
                    let (rect, _) = ui.allocate_exact_size(egui::vec2(48.0, 24.0), Sense::hover());
                    ui.painter().rect_filled(rect, egui::Rounding::same(12.0), ACCENT_SOFT);
                    ui.painter().text(rect.center(), Align2::CENTER_CENTER, format!("题目 {:02}", task.no), FontId::new(11.5, FontFamily::Proportional), ACCENT_LIGHT);
                    ui.add_space(2.0);
                });
                ui.add_space(5.0);
                ui.add(egui::Label::new(RichText::new(task.text.trim()).size(12.6).color(TEXT_SOFT)).wrap());
            });
        ui.add_space(6.0);
    }
}

fn render_mysql_plan_steps(ui: &mut egui::Ui, steps: &[serde_json::Value]) {
    for step in steps {
        let no = step.get("no").and_then(|v| v.as_i64()).unwrap_or(0);
        let title = step.get("title").and_then(|v| v.as_str()).unwrap_or("").trim().to_string();
        let sql: Vec<String> = step
            .get("sql")
            .and_then(|v| v.as_array())
            .map(|a| a.iter().filter_map(|x| x.as_str().map(|s| s.to_string())).collect())
            .unwrap_or_default();
        let file = step.get("file").and_then(|v| v.as_str()).unwrap_or("").trim().to_string();
        let content = step.get("content").and_then(|v| v.as_str()).unwrap_or("").to_string();
        egui::Frame::none()
            .fill(Color32::WHITE)
            .rounding(egui::Rounding::same(10.0))
            .inner_margin(egui::Margin::same(12.0))
            .stroke(Stroke::new(1.0_f32, BORDER))
            .show(ui, |ui| {
                ui.set_min_width(ui.available_width());
                ui.horizontal_wrapped(|ui| {
                    l_step_badge(ui, &no.to_string());
                    ui.label(RichText::new(format!("第 {} 题 · {}", no, if title.is_empty() { "操作步骤" } else { &title })).size(13.4).strong().color(TEXT));
                    if !sql.is_empty() {
                        chip(ui, &format!("SQL {} 条", sql.len()), ACCENT);
                    }
                    if !file.is_empty() {
                        chip(ui, &format!("文件 {}", file), AMBER);
                    }
                });
                for stmt in &sql {
                    ui.add_space(6.0);
                    ui.label(RichText::new("SQL · 写入 MySQL 数据库").size(11.0).color(MUTED));
                    ui.add_space(2.0);
                    egui::Frame::none()
                        .fill(INPUT)
                        .rounding(egui::Rounding::same(8.0))
                        .inner_margin(egui::Margin::same(10.0))
                        .show(ui, |ui| {
                            ui.set_min_width(ui.available_width());
                            ui.add(egui::Label::new(RichText::new(stmt.trim()).monospace().size(12.0).color(TEXT)).wrap());
                        });
                }
                if !file.is_empty() {
                    ui.add_space(6.0);
                    ui.label(RichText::new(format!("答案文件 · {}（写入答题文件夹）", file)).size(11.0).color(AMBER));
                    if !content.trim().is_empty() {
                        ui.add_space(2.0);
                        egui::Frame::none()
                            .fill(INPUT)
                            .rounding(egui::Rounding::same(8.0))
                            .inner_margin(egui::Margin::same(10.0))
                            .show(ui, |ui| {
                                ui.set_min_width(ui.available_width());
                                ui.add(egui::Label::new(RichText::new(content.trim_matches('\n')).monospace().size(12.0).color(TEXT)).wrap());
                            });
                    }
                }
            });
        ui.add_space(6.0);
    }
}

fn render_mysql_check_row(ui: &mut egui::Ui, name: &str, ok: bool, detail: &str) {
    ui.horizontal_wrapped(|ui| {
        ui.label(RichText::new(if ok { "√" } else { "×" }).size(12.2).strong().color(if ok { GREEN } else { RED }));
        ui.label(RichText::new(name).size(12.2).color(TEXT_SOFT));
        if !ok && !detail.is_empty() {
            ui.label(RichText::new(format!("（{}）", truncate_chars(detail, 56))).size(11.2).color(FAINT));
        }
    });
}

fn markdown_is_rule(line: &str) -> bool {
    let chars: Vec<char> = line.chars().collect();
    chars.len() >= 3 && chars.iter().all(|c| matches!(c, '-' | '*' | '_' | ' '))
}

fn markdown_is_ordered_item(line: &str) -> bool {
    let mut chars = line.chars().peekable();
    let mut digits = 0usize;
    while let Some(c) = chars.peek() {
        if c.is_ascii_digit() {
            digits += 1;
            chars.next();
        } else {
            break;
        }
    }
    digits > 0 && matches!(chars.next(), Some('.' | '．' | '、' | ')'))
}

fn markdown_append_text(job: &mut egui::text::LayoutJob, text: &str, size: f32, color: Color32, strong: bool, code: bool) {
    if text.is_empty() {
        return;
    }
    let format = if code {
        egui::text::TextFormat {
            font_id: egui::FontId::monospace((size - 0.3).max(9.0)),
            color: TEXT,
            background: INPUT,
            ..Default::default()
        }
    } else {
        egui::text::TextFormat {
            font_id: egui::FontId::proportional(if strong { size + 0.25 } else { size }),
            color: if strong { TEXT } else { color },
            ..Default::default()
        }
    };
    job.append(text, 0.0, format);
}

fn markdown_inline(ui: &mut egui::Ui, text: &str, size: f32, color: Color32) {
    let mut job = egui::text::LayoutJob::default();
    job.wrap.max_width = ui.available_width().max(120.0);
    let mut rest = text;
    let mut plain = String::new();
    while !rest.is_empty() {
        if let Some(after) = rest.strip_prefix("**") {
            if let Some(end) = after.find("**") {
                markdown_append_text(&mut job, &plain, size, color, false, false);
                plain.clear();
                markdown_append_text(&mut job, &after[..end], size, color, true, false);
                rest = &after[end + 2..];
                continue;
            }
        }
        if let Some(after) = rest.strip_prefix('`') {
            if let Some(end) = after.find('`') {
                markdown_append_text(&mut job, &plain, size, color, false, false);
                plain.clear();
                markdown_append_text(&mut job, &after[..end], size, color, false, true);
                rest = &after[end + 1..];
                continue;
            }
        }
        let ch = rest.chars().next().unwrap();
        plain.push(ch);
        rest = &rest[ch.len_utf8()..];
    }
    markdown_append_text(&mut job, &plain, size, color, false, false);
    if !job.sections.is_empty() {
        ui.add(egui::Label::new(job));
    }
}

fn render_mysql_markdown(ui: &mut egui::Ui, markdown: &str) {
    let lines: Vec<&str> = markdown.lines().collect();
    let mut i = 0usize;
    while i < lines.len() {
        let raw = lines[i];
        let trimmed = raw.trim();
        if let Some(after) = trimmed.strip_prefix("```") {
            let lang = after.trim();
            i += 1;
            let mut code: Vec<&str> = Vec::new();
            while i < lines.len() && !lines[i].trim_start().starts_with("```") {
                code.push(lines[i].trim_end());
                i += 1;
            }
            if i < lines.len() {
                i += 1;
            }
            if !lang.is_empty() {
                ui.label(RichText::new(lang).size(10.5).monospace().color(MUTED));
            }
            egui::Frame::none()
                .fill(INPUT)
                .rounding(egui::Rounding::same(8.0))
                .inner_margin(egui::Margin::same(10.0))
                .show(ui, |ui| {
                    ui.set_min_width(ui.available_width());
                    ui.add(egui::Label::new(RichText::new(code.join("\n")).monospace().size(12.0).color(TEXT)).wrap());
                });
            ui.add_space(5.0);
            continue;
        }
        if trimmed.is_empty() {
            ui.add_space(4.0);
            i += 1;
            continue;
        }
        if markdown_is_rule(trimmed) {
            ui.separator();
            i += 1;
            continue;
        }
        if trimmed.starts_with('|') {
            let mut rows: Vec<String> = Vec::new();
            while i < lines.len() && lines[i].trim().starts_with('|') {
                let row = lines[i].trim().trim_matches('|');
                i += 1;
                let cells: Vec<&str> = row.split('|').map(|c| c.trim()).collect();
                if cells.iter().all(|c| !c.is_empty() && c.chars().all(|ch| matches!(ch, '-' | ':' | ' '))) {
                    continue;
                }
                rows.push(cells.join("   │   "));
            }
            egui::Frame::none()
                .fill(INPUT)
                .rounding(egui::Rounding::same(6.0))
                .inner_margin(egui::Margin::same(8.0))
                .show(ui, |ui| {
                    ui.set_min_width(ui.available_width());
                    ui.add(egui::Label::new(RichText::new(rows.join("\n")).monospace().size(11.6).color(TEXT)).wrap());
                });
            ui.add_space(4.0);
            continue;
        }
        let heading_marks = trimmed.chars().take_while(|c| *c == '#').count();
        if (1..=6).contains(&heading_marks) && trimmed[heading_marks..].starts_with(' ') {
            let title = trimmed[heading_marks..].trim();
            let size = match heading_marks {
                1 => 16.5,
                2 => 14.8,
                3 => 13.6,
                _ => 12.8,
            };
            let color = if heading_marks <= 2 { TEXT } else { ACCENT_LIGHT };
            ui.add_space(4.0);
            ui.add(egui::Label::new(RichText::new(title).size(size).strong().color(color)).wrap());
            ui.add_space(1.0);
            i += 1;
            continue;
        }
        if let Some(rest) = trimmed.strip_prefix('>') {
            ui.horizontal_wrapped(|ui| {
                ui.label(RichText::new("▎").size(12.5).strong().color(ACCENT_LIGHT));
                markdown_inline(ui, rest.trim(), 12.3, TEXT_SOFT);
            });
            i += 1;
            continue;
        }
        let indent = raw.chars().take_while(|c| c.is_whitespace()).count();
        let level = (indent / 2).min(5);
        let bullet = ["- ", "* ", "• "].iter().find_map(|prefix| trimmed.strip_prefix(prefix));
        if let Some(rest) = bullet {
            ui.horizontal_wrapped(|ui| {
                ui.add_space(level as f32 * 12.0);
                ui.label(RichText::new("•").size(12.5).strong().color(ACCENT_LIGHT));
                markdown_inline(ui, rest.trim(), 12.5, TEXT_SOFT);
            });
        } else if markdown_is_ordered_item(trimmed) {
            ui.horizontal_wrapped(|ui| {
                ui.add_space(level as f32 * 12.0);
                markdown_inline(ui, trimmed, 12.5, TEXT_SOFT);
            });
        } else {
            markdown_inline(ui, trimmed, 12.5, TEXT_SOFT);
        }
        i += 1;
    }
}

/// Small numbered circle used to mark the three steps on the MySQL page.
fn l_step_badge(ui: &mut egui::Ui, n: &str) {
    let (rect, _) = ui.allocate_exact_size(egui::vec2(24.0, 24.0), Sense::hover());
    ui.painter().circle_filled(rect.center(), 12.0, ACCENT_SOFT);
    ui.painter().circle_stroke(rect.center(), 12.0, Stroke::new(1.0_f32, Color32::from_rgb(190, 204, 255)));
    ui.painter().text(rect.center(), Align2::CENTER_CENTER, n, FontId::new(12.5_f32, FontFamily::Proportional), ACCENT_LIGHT);
}
