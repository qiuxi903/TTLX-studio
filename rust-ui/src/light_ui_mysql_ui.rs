// v1.7.0: MySQL practical-practice workspace, rebuilt around one compact
// workflow toolbar and a full-height question | answer split.  Write / verify /
// report feedback now appears at the TOP of the answer pane so results are
// visible immediately after an action instead of below a long plan.
// Included from app.rs.

impl TtlxApp {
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

        if self.mysql_scroll_reset > 0 {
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
        let busy = loading || ai_running || ai_applying || verifying || report_running;

        // ---------------------------------------------------------- toolbar
        l_panel(16.0).show(ui, |ui| {
            ui.set_min_width(ui.available_width());

            // Row 1: title + clients + primary action
            ui.horizontal(|ui| {
                l_badge(ui, "M", CYAN);
                ui.vertical(|ui| {
                    ui.label(RichText::new("MySQL 智能答题").size(15.2).strong().color(TEXT));
                    ui.label(RichText::new(if busy { "任务执行中，请等待当前步骤完成" } else { "先进入天天乐学 / WLKS 的 MySQL 做题页，再开始读取或一键答题" }).size(11.2).color(FAINT));
                });
                ui.with_layout(Layout::right_to_left(Align::Center), |ui| {
                    ui.add_enabled_ui(!loading && !ai_running, |ui| {
                        if l_primary_btn(ui, if loading { "读取中…" } else { "▶  一键智能答题" }, ACCENT, 168.0).clicked() {
                            do_one_click = true;
                        }
                    });
                    if l_secondary_btn(ui, "刷新状态", 86.0).clicked() {
                        do_refresh = true;
                    }
                });
            });
            ui.add_space(8.0);

            // Row 2: live status chips
            ui.horizontal_wrapped(|ui| {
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
            });
            ui.add_space(10.0);

            // Row 3: mode + write-back option
            ui.horizontal_wrapped(|ui| {
                ui.label(RichText::new("解题模式").size(12.4).color(MUTED));
                if let Some(v) = l_segmented(ui, "mysql_mode_seg", &[("bank_first", "题库优先 + AI 补漏"), ("bank_only", "仅本地题库"), ("ai_only", "仅 AI 解题")], &self.mode) {
                    self.mode = v;
                }
                ui.add_space(8.0);
                l_checkbox(ui, &mut self.auto_answer, "解完自动写入数据库与答题文件");
            });
            ui.add_space(8.0);

            // Row 4: step-by-step workflow
            ui.horizontal_wrapped(|ui| {
                let can_solve = !busy && question.is_some() && self.connected;
                let can_write = !busy && question.is_some() && ai_apply_ready && self.connected;
                let can_check = !busy && question.is_some() && (ai_apply_ready || !ai_steps.is_empty()) && self.connected;
                ui.label(RichText::new("分步操作").size(12.4).color(MUTED));
                if l_small_btn(ui, "① 仅扫描", !busy && self.connected).clicked() {
                    do_read = true;
                }
                if l_small_btn(ui, "② 仅解题", can_solve).clicked() {
                    do_solve = true;
                }
                if l_small_btn(ui, "③ 写入答案", can_write).clicked() {
                    do_ai_begin_apply = true;
                }
                if l_small_btn(ui, if verifying { "④ 校验中…" } else { "④ 回读校验" }, can_check).clicked() {
                    do_verify = true;
                }
                if l_small_btn(ui, if report_running { "⑤ 生成中…" } else { "⑤ 生成报告" }, can_check).clicked() {
                    do_report = true;
                }
                if ai_running {
                    ui.add_space(4.0);
                    ui.spinner();
                    let secs = ai_started.map(|t| t.elapsed().as_secs()).unwrap_or(0);
                    ui.label(RichText::new(format!("解题中… {secs}s")).size(11.8).color(ACCENT_LIGHT));
                } else if ai_applying {
                    ui.label(RichText::new("正在写入数据库与答题文件…").size(11.8).color(ACCENT_LIGHT));
                } else if report_running {
                    ui.label(RichText::new("正在生成报告…").size(11.8).color(ACCENT_LIGHT));
                }
            });

            if let Some(st) = &status {
                if !st.mysql.connected {
                    ui.add_space(8.0);
                    let text = if st.mysql.server_online {
                        st.mysql.error.clone()
                    } else {
                        format!("MySQL 未连接：{}。请确认练习环境已启动（本地 MySQL 默认尝试端口 6033 / 3306）。", st.mysql.error)
                    };
                    tinted_frame(AMBER_SOFT, AMBER_SOFT_BORDER).show(ui, |ui| {
                        ui.set_min_width(ui.available_width());
                        ui.add(egui::Label::new(RichText::new(text).size(12.0).color(AMBER)).wrap());
                    });
                }
            }
            if !error.is_empty() {
                ui.add_space(8.0);
                tinted_frame(RED_SOFT, RED_SOFT_BORDER).show(ui, |ui| {
                    ui.set_min_width(ui.available_width());
                    ui.add(egui::Label::new(RichText::new(&error).size(12.0).color(RED)).wrap());
                });
            }
        });
        ui.add_space(12.0);

        // ---------------------------------------------------- question | answer
        let body_h = (ui.available_height() - 2.0).max(180.0);
        let pane_inner_h = (body_h - 32.0 - 56.0 - 10.0).max(120.0);

        l_columns(ui, 2, |cols| {
            // ============================ LEFT: question
            l_panel(16.0).show(&mut cols[0], |ui| {
                ui.set_min_width(ui.available_width());
                ui.set_min_height((body_h - 32.0).max(120.0));
                ui.horizontal(|ui| {
                    l_badge(ui, "题", ACCENT);
                    ui.label(RichText::new("当前题目").size(15.0).strong().color(TEXT));
                    if let Some(q) = &question {
                        ui.with_layout(Layout::right_to_left(Align::Center), |ui| {
                            chip(ui, &format!("{} 项任务", q.tasks.len()), ACCENT);
                        });
                    }
                });
                if let Some(q) = &question {
                    ui.horizontal_wrapped(|ui| {
                        if !q.database.is_empty() {
                            chip(ui, &q.database, CYAN);
                        }
                        if history {
                            chip(ui, "上次收集 · 非实时", AMBER);
                        }
                    });
                }
                ui.add_space(10.0);
                match &question {
                    Some(q) => {
                        egui::ScrollArea::vertical()
                            .id_source("mysql_question_scroll_light")
                            .auto_shrink([false, false])
                            .max_height(pane_inner_h)
                            .show(ui, |ui| {
                                ui.add(egui::Label::new(RichText::new(&q.title).size(14.6).strong().color(TEXT)).wrap());
                                if !q.answer_folder.is_empty() {
                                    ui.add_space(3.0);
                                    ui.label(RichText::new("答题文件夹").size(10.8).color(FAINT));
                                    ui.add(egui::Label::new(RichText::new(&q.answer_folder).size(11.0).color(MUTED)).wrap());
                                }
                                ui.add_space(10.0);
                                render_mysql_question_details(ui, q);
                            });
                    }
                    None => {
                        if loading {
                            l_empty_state(ui, "…", "正在读取题目", "正在从天天乐学 / WLKS 的 MySQL 做题页读取题干与任务，请稍候。", ACCENT);
                        } else {
                            l_empty_state(ui, "M", "还没有读取到题目", "先在天天乐学学生端或 WLKS K_CLIENT.EXE 进入 MySQL 做题页，再点击「一键智能答题」或「仅扫描」。", CYAN);
                            ui.add_space(6.0);
                            if let Some(last) = self.questions.iter().find(|q| q.kind == "mysql_practical").cloned() {
                                ui.horizontal(|ui| {
                                    if l_secondary_btn(ui, "载入上次收集的题目", 164.0).clicked() {
                                        do_load_last = Some(last.id.clone());
                                    }
                                    ui.label(RichText::new(format!("{} · {} 项任务（复习用）", last.title, last.tasks.len())).size(11.2).color(FAINT));
                                });
                            }
                        }
                    }
                }
            });

            // ============================ RIGHT: answer
            l_panel(16.0).show(&mut cols[1], |ui| {
                ui.set_min_width(ui.available_width());
                ui.set_min_height((body_h - 32.0).max(120.0));
                ui.horizontal(|ui| {
                    l_badge(ui, "答", GREEN);
                    ui.label(RichText::new(if ai_from_bank { "解答 · 题库保存" } else { "解答与解析" }).size(15.0).strong().color(TEXT));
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
                ui.add_space(4.0);
                ui.horizontal_wrapped(|ui| {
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
                    if ai_apply_ready {
                        chip(ui, &format!("{} 步", ai_plan_steps), VIOLET);
                    }
                });
                ui.add_space(10.0);

                egui::ScrollArea::vertical()
                    .id_source("mysql_answer_scroll_light")
                    .auto_shrink([false, false])
                    .max_height(pane_inner_h)
                    .show(ui, |ui| {
                        // ---- 1) confirmation prompt, always on top so it is never buried
                        if ai_apply_confirm {
                            tinted_frame(AMBER_SOFT, AMBER_SOFT_BORDER).show(ui, |ui| {
                                ui.set_min_width(ui.available_width());
                                ui.label(RichText::new(if ai_from_bank { "确认应用题库保存的答案并写回？" } else { "确认执行方案并写回？" }).size(13.6).strong().color(AMBER));
                                ui.add_space(3.0);
                                ui.add(egui::Label::new(RichText::new(format!("将按{}执行 {} 步：在当前练习数据库执行 SQL，并把答案文件写入答题文件夹。原答题文件会先备份为 .bak-时间戳；数据库操作立即提交。", if ai_from_bank { "题库保存的解答" } else { "AI 方案" }, ai_plan_steps)).size(12.0).color(TEXT_SOFT)).wrap());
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
                            ui.add_space(10.0);
                        }

                        // ---- 2) apply result
                        if let Some(res) = &ai_apply_result {
                            let (fill, border, accent) = if res.ok { (GREEN_SOFT, GREEN_SOFT_BORDER, GREEN) } else { (AMBER_SOFT, AMBER_SOFT_BORDER, AMBER) };
                            tinted_frame(fill, border).show(ui, |ui| {
                                ui.set_min_width(ui.available_width());
                                ui.label(RichText::new(if res.ok { if ai_from_bank { "√ 题库答案写入完成" } else { "√ 方案写入完成" } } else { "! 方案写入未完全成功" }).size(13.6).strong().color(accent));
                                ui.add(egui::Label::new(RichText::new(&res.message).size(12.0).color(TEXT_SOFT)).wrap());
                                if !res.ok {
                                    for step in &res.results {
                                        if !step.ok {
                                            ui.add(egui::Label::new(RichText::new(format!("第 {} 步 · {}：{}", step.no, step.title, step.detail)).size(11.8).color(RED)).wrap());
                                        }
                                    }
                                }
                                if let Some(v) = &res.verification {
                                    ui.add_space(2.0);
                                    egui::CollapsingHeader::new(RichText::new(format!("查看写入详情 · {}/{} 项通过", v.checks.iter().filter(|c| c.ok).count(), v.checks.len())).size(11.8).color(accent))
                                        .id_source("wlks_ai_apply_verify_light")
                                        .default_open(!res.ok)
                                        .show(ui, |ui| {
                                            for c in &v.checks {
                                                render_mysql_check_row(ui, &c.name, c.ok, &c.detail);
                                            }
                                        });
                                }
                            });
                            ui.add_space(10.0);
                        }

                        // ---- 3) verification result
                        if let Some(v) = &verify_result {
                            let (fill, border, accent) = if v.ok { (GREEN_SOFT, GREEN_SOFT_BORDER, GREEN) } else { (AMBER_SOFT, AMBER_SOFT_BORDER, AMBER) };
                            tinted_frame(fill, border).show(ui, |ui| {
                                ui.set_min_width(ui.available_width());
                                let passed = v.checks.iter().filter(|c| c.ok).count();
                                ui.horizontal_wrapped(|ui| {
                                    ui.label(RichText::new(if v.ok { "√ 回读校验通过" } else { "! 回读校验未完全通过" }).size(13.6).strong().color(accent));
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
                            ui.add_space(10.0);
                        }

                        // ---- 4) report
                        if let Some(path) = &report_path {
                            tinted_frame(VIOLET_SOFT, VIOLET_SOFT_BORDER).show(ui, |ui| {
                                ui.set_min_width(ui.available_width());
                                ui.horizontal_wrapped(|ui| {
                                    ui.label(RichText::new("√ 实操报告已生成").size(13.6).strong().color(VIOLET));
                                    if l_secondary_btn(ui, "打开报告", 88.0).clicked() {
                                        do_open_report = true;
                                    }
                                });
                                ui.add(egui::Label::new(RichText::new(path).size(11.0).color(FAINT)).wrap());
                            });
                            ui.add_space(10.0);
                        }

                        // ---- 5) answer body
                        if ai_running {
                            ui.add_space(8.0);
                            ui.horizontal(|ui| {
                                ui.spinner();
                                ui.label(RichText::new("正在生成结构化解答与可执行步骤，请稍候…").size(12.8).color(ACCENT_LIGHT));
                            });
                            ui.add_space(6.0);
                            ui.add(egui::Label::new(RichText::new("首次解题通常需要 30–120 秒；成功后会保存到题库，下次相同题目直接离线套用，无需再调用 AI。").size(11.6).color(MUTED)).wrap());
                        } else if ai_markdown.is_empty() && ai_steps.is_empty() {
                            l_empty_state(ui, "答", "还没有解答", "点击上方「一键智能答题」或「仅解题」：先查本地题库，命中就直接离线套用；未命中再调用 AI 并自动保存到题库。也可以先「仅扫描」只收集题目。", GREEN);
                            if !ai_ready {
                                ui.add_space(6.0);
                                ui.label(RichText::new("当前未配置 AI 模型：仍可读取题目、查看题库已保存答案；需要首次 AI 解题时请到「站点与模型」填写 API Key。").size(11.4).color(FAINT));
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
                                    ui.add(egui::Label::new(RichText::new(desc).size(11.8).color(TEXT_SOFT)).wrap());
                                });
                                ui.add_space(10.0);
                            }
                            if !ai_steps.is_empty() {
                                ui.horizontal(|ui| {
                                    ui.label(RichText::new(format!("可执行步骤 · {} 步", ai_steps.len())).size(13.0).strong().color(TEXT));
                                    ui.with_layout(Layout::right_to_left(Align::Center), |ui| {
                                        chip(ui, "SQL 写入数据库 · 文件写入答题文件夹", MUTED);
                                    });
                                });
                                ui.add_space(6.0);
                                render_mysql_plan_steps(ui, &ai_steps);
                                ui.add_space(8.0);
                            }
                            if !ai_markdown.is_empty() {
                                ui.label(RichText::new("解析说明").size(13.0).strong().color(TEXT));
                                ui.add_space(4.0);
                                soft_frame().show(ui, |ui| {
                                    ui.set_min_width(ui.available_width());
                                    render_mysql_markdown(ui, &ai_markdown);
                                });
                            }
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