// MySQL practical-practice workspace for WLKS / TTLX (offline-first).
//
// Three clear steps: 1) read the current WLKS / TTLX question, 2) study or apply the
// built-in worked guide, 3) practise SQL in the local runner.  Only the
// optional AI explanation needs the network; everything else runs locally.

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
                self.wlks_ai_apply_ready = true;
                self.wlks_ai_apply_confirm = false;
                self.wlks_ai_apply_result = None;
                self.wlks_ai_from_bank = true;
                return true;
            }
        }
        self.wlks_ai_from_bank = false;
        false
    }

    fn render_mysql_light(&mut self, ui: &mut egui::Ui) {
        let mut do_refresh = false;
        let mut do_read = false;
        let mut do_ai = false;
        let mut do_ai_begin_apply = false;
        let mut do_ai_apply = false;
        let mut do_ai_cancel_apply = false;
        let mut do_begin_apply = false;
        let mut do_apply = false;
        let mut do_cancel_apply = false;
        let mut do_sql = false;
        let mut do_load_last: Option<String> = None;

        let reset_scroll = self.mysql_scroll_reset > 0;
        if reset_scroll {
            self.mysql_scroll_reset = self.mysql_scroll_reset.saturating_sub(1);
        }
        let mut outer_scroll = egui::ScrollArea::vertical().id_source("mysql_scroll_light").auto_shrink([false, false]);
        if reset_scroll {
            outer_scroll = outer_scroll.vertical_scroll_offset(0.0);
        }
        outer_scroll.show(ui, |ui| {
            let status = self.wlks_status.clone();
            let question = self.wlks_question.clone();
            let guide = self.wlks_guide.clone();
            let apply_result = self.wlks_apply_result.clone();
            let applying = self.wlks_applying;
            let confirm = self.wlks_apply_confirm;
            let loading = self.wlks_loading;
            let ai_running = self.wlks_ai_running;
            let ai_started = self.wlks_ai_started;
            let ai_latency_ms = self.wlks_ai_latency_ms;
            let ai_from_bank = self.wlks_ai_from_bank;
            let ai_markdown = self.wlks_ai_markdown.clone();
            let ai_apply_ready = self.wlks_ai_apply_ready;
            let ai_apply_confirm = self.wlks_ai_apply_confirm;
            let ai_applying = self.wlks_ai_applying;
            let ai_plan_steps = self.wlks_ai_plan_steps;
            let ai_apply_result = self.wlks_ai_apply_result.clone();
            let ai_ready = self.status.as_ref().map(|s| s.ai.ready).unwrap_or(false);
            let sql_running = self.wlks_sql_running;
            let sql_output = self.wlks_sql_output.clone();
            let sql_ok = self.wlks_sql_ok;
            let history = self.wlks_history;

            // ---- Top bar: live status + primary action
            let top_resp = card_frame().show(ui, |ui| {
                ui.set_min_width(ui.available_width());
                ui.horizontal(|ui| {
                    if let Some(st) = &status {
                        let client_running = st.wlks_running || st.ttlx_running;
                        let client_label = if st.wlks_running && st.ttlx_running {
                            "● TTLX / K_CLIENT 运行中"
                        } else if st.ttlx_running {
                            "● TTLX 运行中"
                        } else if st.wlks_running {
                            "● K_CLIENT 运行中"
                        } else {
                            "● WLKS / TTLX 未运行"
                        };
                        chip(ui, client_label, if client_running { GREEN } else { RED });
                        if st.mysql.connected {
                            chip(ui, &format!("● MySQL 已连接 :{}", st.mysql.port.unwrap_or(0)), GREEN);
                        } else if st.mysql.server_online {
                            chip(ui, &format!("● MySQL 在线 · 缺少 {}", st.mysql.database), AMBER);
                        } else {
                            chip(ui, "● MySQL 未连接", RED);
                        }
                        chip(ui, &format!("已收集 MySQL 题 {}", st.question_count), VIOLET);
                    } else {
                        chip(ui, "正在读取状态…", MUTED);
                    }
                    ui.with_layout(Layout::right_to_left(Align::Center), |ui| {
                        ui.add_enabled_ui(!loading, |ui| {
                            if l_primary_btn(ui, if loading { "读取中…" } else { "读取当前题目" }, ACCENT, 130.0).clicked() {
                                do_read = true;
                            }
                        });
                        if l_secondary_btn(ui, "刷新状态", 84.0).clicked() {
                            do_refresh = true;
                        }
                    });
                });
                ui.add_space(6.0);
                ui.horizontal(|ui| {
                    chip(ui, "无需联网", GREEN);
                    ui.label(RichText::new("除「AI 解析」外全部在本机完成，不依赖互联网；SQL 练习台与一键应用需要本地 MySQL 服务运行中。").size(12.0).color(TEXT_SOFT));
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
                if !self.wlks_error.is_empty() {
                    ui.add_space(6.0);
                    tinted_frame(RED_SOFT, RED_SOFT_BORDER).show(ui, |ui| {
                        ui.set_min_width(ui.available_width());
                        ui.label(RichText::new(&self.wlks_error).size(12.2).color(RED));
                    });
                }
            });
            let anchor_rect = top_resp.response.rect;
            ui.add_space(12.0);

            // ---- Step 1: current question
            card_frame().show(ui, |ui| {
                ui.set_min_width(ui.available_width());
                ui.horizontal(|ui| {
                    l_step_badge(ui, "1");
                    ui.label(RichText::new("当前题目").size(15.8).strong().color(TEXT));
                    if let Some(q) = &question {
                        chip(ui, "MySQL 实操", VIOLET);
                        chip(ui, &format!("{} 项任务", q.tasks.len()), ACCENT);
                        if !q.database.is_empty() {
                            chip(ui, &q.database, CYAN);
                        }
                    }
                });
                ui.add_space(6.0);
                match &question {
                    Some(q) => {
                        ui.horizontal(|ui| {
                            ui.label(RichText::new(&q.title).size(15.0).strong().color(TEXT));
                            if history {
                                chip(ui, "上次收集 · 非实时", AMBER);
                            }
                        });
                        if !q.answer_folder.is_empty() {
                            ui.add_space(2.0);
                            ui.label(RichText::new(format!("答题文件夹：{}", q.answer_folder)).size(11.8).color(FAINT));
                        }
                        ui.add_space(6.0);
                        render_mysql_question_details(ui, q, reset_scroll);
                        ui.add_space(6.0);
                        ui.horizontal(|ui| {
                            ui.add_enabled_ui(ai_ready && !ai_running, |ui| {
                                let ai_label = if ai_running {
                                    let secs = ai_started.map(|t| t.elapsed().as_secs()).unwrap_or(0);
                                    format!("AI 解析中… {secs}s")
                                } else if ai_from_bank {
                                    "重新 AI 解析（需联网）".to_string()
                                } else {
                                    "AI 解析（需联网）".to_string()
                                };
                                if l_secondary_btn(ui, &ai_label, if ai_running { 172.0 } else if ai_from_bank { 188.0 } else { 152.0 }).clicked() {
                                    do_ai = true;
                                }
                            });
                            if let Some(ms) = ai_latency_ms {
                                chip(ui, &format!("上次耗时 {:.1}s", ms as f64 / 1000.0), MUTED);
                            }
                            if ai_running {
                                ui.spinner();
                                ui.label(RichText::new("模型正在生成结构化解析与可执行步骤，请稍候").size(11.4).color(ACCENT_LIGHT));
                            }
                            if !ai_ready {
                                ui.label(RichText::new("可选功能，未配置模型时可在「设置」填写 API Key；不影响下方参考解答与 SQL 练习台。").size(11.4).color(FAINT));
                            }
                        });
                    }
                    None => {
                        ui.label(RichText::new(if loading { "正在读取 MySQL 当前题目…" } else { "还没有读取到题目。请先在 WLKS K_CLIENT.EXE 或 TTLX 学生端进入 MySQL 做题页，再点击右上角「读取当前题目」。" }).size(12.6).color(if loading { ACCENT_LIGHT } else { MUTED }));
                        if let Some(last) = self.questions.iter().find(|q| q.kind == "mysql_practical").cloned() {
                            ui.add_space(6.0);
                            ui.horizontal(|ui| {
                                if l_secondary_btn(ui, "载入上次收集的题目", 164.0).clicked() {
                                    do_load_last = Some(last.id.clone());
                                }
                                ui.label(RichText::new(format!("{} · {} 项任务（复习用）", last.title, last.tasks.len())).size(11.6).color(FAINT));
                            });
                        }
                    }
                }
            });
            ui.add_space(12.0);

            // ---- AI analysis (optional, collapsible)
            if !self.wlks_ai_markdown.is_empty() {
                card_frame().show(ui, |ui| {
                    ui.set_min_width(ui.available_width());
                    ui.horizontal(|ui| {
                        ui.label(RichText::new(if ai_from_bank { "题库保存的 MySQL 解答" } else { "AI 解析" }).size(15.0).strong().color(TEXT));
                        chip(ui, if ai_from_bank { "题库缓存 · 离线可套用" } else { "需联网" }, if ai_from_bank { GREEN } else { AMBER });
                        if !self.wlks_ai_model.is_empty() {
                            chip(ui, &self.wlks_ai_model, CYAN);
                        }
                        if ai_apply_ready {
                            ui.with_layout(Layout::right_to_left(Align::Center), |ui| {
                                ui.add_enabled_ui(!ai_applying, |ui| {
                                    if l_primary_btn(ui, if ai_applying { "方案写入中…" } else if ai_from_bank { "应用题库答案" } else { "一键写入 AI 方案" }, ACCENT, 168.0).clicked() {
                                        do_ai_begin_apply = true;
                                    }
                                });
                            });
                        }
                    });
                    if ai_apply_ready {
                        if ai_from_bank {
                            ui.label(RichText::new(format!("这是题库已保存的可执行方案：共 {} 步（含数据库 SQL / 答案文件）。现在无需联网、无需重新调用 AI，点击右上角「应用题库答案」并确认即可写入（原文件先备份）。", ai_plan_steps)).size(12.0).color(TEXT_SOFT));
                        } else {
                            ui.label(RichText::new(format!("AI 已生成可执行方案：共 {} 步，并已保存到题库。点击右上角可先确认、再写入练习数据库与答题文件（原文件先备份）。", ai_plan_steps)).size(12.0).color(TEXT_SOFT));
                        }
                    }
                    ui.add_space(6.0);
                    soft_frame().show(ui, |ui| {
                        ui.set_min_width(ui.available_width());
                        egui::ScrollArea::vertical().id_source("wlks_ai_scroll_light").auto_shrink([false, false]).max_height(420.0).show(ui, |ui| {
                            render_mysql_markdown(ui, &ai_markdown);
                        });
                    });
                    if ai_apply_confirm {
                        ui.add_space(8.0);
                        tinted_frame(AMBER_SOFT, AMBER_SOFT_BORDER).show(ui, |ui| {
                            ui.set_min_width(ui.available_width());
                            ui.label(RichText::new(if ai_from_bank { "确认应用题库保存的答案并写回？" } else { "确认执行 AI 方案并写回？" }).size(14.0).strong().color(AMBER));
                            ui.add_space(3.0);
                            ui.label(RichText::new(format!("将按{}执行 {} 步：在当前练习数据库执行 SQL，并把答案文件写入答题文件夹。", if ai_from_bank { "题库保存的解答" } else { " AI 方案" }, ai_plan_steps)).size(12.2).color(TEXT_SOFT));
                            ui.label(RichText::new("原答题文件会先备份为 .bak-时间戳；数据库操作会立即提交。生成内容可能有误，且若数据库已经是上次应用后的状态，重复执行可能提示对象已存在，请确认后再执行。").size(12.2).color(TEXT_SOFT));
                            ui.add_space(8.0);
                            ui.horizontal(|ui| {
                                if l_primary_btn(ui, if ai_from_bank { "确认应用题库答案" } else { "确认执行 AI 方案" }, ACCENT, 168.0).clicked() {
                                    do_ai_apply = true;
                                }
                                if l_secondary_btn(ui, "取消", 84.0).clicked() {
                                    do_ai_cancel_apply = true;
                                }
                            });
                        });
                    }
                    if let Some(res) = &ai_apply_result {
                        ui.add_space(8.0);
                        let (fill, border, accent) = if res.ok { (GREEN_SOFT, GREEN_SOFT_BORDER, GREEN) } else { (AMBER_SOFT, AMBER_SOFT_BORDER, AMBER) };
                        tinted_frame(fill, border).show(ui, |ui| {
                            ui.set_min_width(ui.available_width());
                            ui.label(RichText::new(if res.ok { if ai_from_bank { "√ 题库答案写入完成" } else { "√ AI 方案写入完成" } } else { "! 方案写入未完全成功" }).size(13.8).strong().color(accent));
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
                                egui::CollapsingHeader::new(RichText::new(format!("查看执行详情 · {}/{} 项通过", v.checks.iter().filter(|c| c.ok).count(), v.checks.len())).size(12.0).color(accent))
                                    .id_source("wlks_ai_apply_verify_light")
                                    .default_open(!res.ok)
                                    .show(ui, |ui| {
                                        for c in &v.checks {
                                            ui.horizontal(|ui| {
                                                ui.label(RichText::new(if c.ok { "√" } else { "×" }).size(12.0).color(if c.ok { GREEN } else { RED }));
                                                ui.label(RichText::new(&c.name).size(12.0).color(TEXT_SOFT));
                                                if !c.ok && !c.detail.is_empty() {
                                                    ui.label(RichText::new(&c.detail).size(11.0).color(FAINT));
                                                }
                                            });
                                        }
                                    });
                            }
                        });
                    }
                });
                ui.add_space(12.0);
            }

            // ---- Step 2: worked guide
            card_frame().show(ui, |ui| {
                ui.set_min_width(ui.available_width());
                ui.horizontal(|ui| {
                    l_step_badge(ui, "2");
                    ui.label(RichText::new("参考解答").size(15.8).strong().color(TEXT));
                    match &guide {
                        Some(g) if g.available => {
                            chip(ui, &format!("{} 步", g.steps.len()), ACCENT);
                            chip(ui, "离线内置", GREEN);
                        }
                        _ => {}
                    }
                    if let Some(g) = &guide {
                        if g.available {
                            ui.with_layout(Layout::right_to_left(Align::Center), |ui| {
                                if applying {
                                    ui.label(RichText::new("正在执行参考解答…").size(12.4).color(ACCENT_LIGHT));
                                } else if l_primary_btn(ui, "一键应用参考解答", ACCENT, 164.0).clicked() {
                                    do_begin_apply = true;
                                }
                            });
                        }
                    }
                });
                ui.add_space(4.0);
                match &guide {
                    Some(g) if g.available => {
                        ui.label(RichText::new("按 1–9 顺序展开每一步，先看讲解再对照 SQL；也可以点右上角「一键应用参考解答」自动完成全部步骤（会先让你确认，并自动备份原答题文件）。").size(12.0).color(TEXT_SOFT));
                        if !g.answer_folder.is_empty() {
                            ui.add_space(2.0);
                            ui.label(RichText::new(format!("目标数据库：{} · 答题文件夹：{}", g.database, g.answer_folder)).size(11.4).color(FAINT));
                        }

                        if confirm {
                            ui.add_space(8.0);
                            tinted_frame(AMBER_SOFT, AMBER_SOFT_BORDER).show(ui, |ui| {
                                ui.set_min_width(ui.available_width());
                                ui.label(RichText::new("确认写入练习数据库与答题文件夹？").size(14.0).strong().color(AMBER));
                                ui.add_space(3.0);
                                ui.label(RichText::new("将依次执行 9 步：创建/修正 t_admin、写入司机 10031、更新 10019 线路、删除发车记录 10012、创建视图 v_attendance、创建触发器 driver_delete 与存储过程 pro_GetDriverName，并写入 tj11.txt、tj12.txt、trigger.txt、procedure.txt。").size(12.2).color(TEXT_SOFT));
                                ui.label(RichText::new("原答题文件会先备份为 .bak-时间戳；数据库操作会立即提交到当前练习 MySQL。").size(12.2).color(TEXT_SOFT));
                                ui.add_space(8.0);
                                ui.horizontal(|ui| {
                                    if l_primary_btn(ui, "确认执行并写回", ACCENT, 168.0).clicked() {
                                        do_apply = true;
                                    }
                                    if l_secondary_btn(ui, "取消", 84.0).clicked() {
                                        do_cancel_apply = true;
                                    }
                                });
                            });
                        }

                        if let Some(res) = &apply_result {
                            ui.add_space(8.0);
                            let (fill, border, accent) = if res.ok { (GREEN_SOFT, GREEN_SOFT_BORDER, GREEN) } else { (AMBER_SOFT, AMBER_SOFT_BORDER, AMBER) };
                            tinted_frame(fill, border).show(ui, |ui| {
                                ui.set_min_width(ui.available_width());
                                ui.horizontal_wrapped(|ui| {
                                    ui.label(RichText::new(if res.ok { "√ 执行完成 · 校验通过" } else { "! 执行未完全通过" }).size(13.8).strong().color(accent));
                                    ui.label(RichText::new(&res.message).size(12.2).color(TEXT_SOFT));
                                });
                                if !res.ok {
                                    ui.add_space(4.0);
                                    for step in &res.results {
                                        if !step.ok {
                                            ui.label(RichText::new(format!("第 {} 步 · {}：{}", step.no, step.title, step.detail)).size(12.0).color(RED));
                                        }
                                    }
                                }
                                if let Some(v) = &res.verification {
                                    ui.add_space(2.0);
                                    egui::CollapsingHeader::new(RichText::new(format!("查看校验详情 · {}/{} 项通过", v.checks.iter().filter(|c| c.ok).count(), v.checks.len())).size(12.0).color(accent))
                                        .id_source("wlks_apply_verify_light")
                                        .default_open(!res.ok)
                                        .show(ui, |ui| {
                                            for c in &v.checks {
                                                ui.horizontal(|ui| {
                                                    ui.label(RichText::new(if c.ok { "√" } else { "×" }).size(12.0).color(if c.ok { GREEN } else { RED }));
                                                    ui.label(RichText::new(&c.name).size(12.0).color(TEXT_SOFT));
                                                    if !c.ok && !c.detail.is_empty() {
                                                        ui.label(RichText::new(truncate_chars(&c.detail, 48)).size(11.0).color(FAINT));
                                                    }
                                                });
                                            }
                                        });
                                }
                            });
                        }

                        ui.add_space(8.0);
                        for step in &g.steps {
                            let kind_hint = match step.kind.as_str() {
                                "sql" => "SQL 操作",
                                "file" => "写答案文件",
                                _ => "SQL + 答案文件",
                            };
                            let title = format!("第 {} 步 · {}  （{}）", step.no, step.title, kind_hint);
                            egui::CollapsingHeader::new(RichText::new(title).size(13.2).strong().color(TEXT))
                                .id_source(("wlks_guide_step_light", step.no))
                                .default_open(false)
                                .show(ui, |ui| {
                                    ui.add_space(2.0);
                                    ui.add(egui::Label::new(RichText::new(&step.explain).size(12.4).color(TEXT_SOFT)).wrap());
                                    if !step.sql_display.is_empty() {
                                        ui.add_space(6.0);
                                        egui::Frame::none().fill(INPUT).rounding(egui::Rounding::same(8.0)).inner_margin(egui::Margin::same(10.0)).show(ui, |ui| {
                                            ui.set_min_width(ui.available_width());
                                            ui.label(RichText::new(&step.sql_display).monospace().size(12.0).color(TEXT));
                                        });
                                    }
                                    if let Some(file) = &step.file {
                                        ui.add_space(6.0);
                                        ui.label(RichText::new(format!("要写入的答案文件：{}", file)).size(11.8).strong().color(AMBER));
                                        if let Some(content) = &step.content {
                                            ui.add_space(3.0);
                                            egui::Frame::none().fill(INPUT).rounding(egui::Rounding::same(8.0)).inner_margin(egui::Margin::same(10.0)).show(ui, |ui| {
                                                ui.set_min_width(ui.available_width());
                                                ui.label(RichText::new(content.trim_matches('\n')).monospace().size(12.0).color(TEXT));
                                            });
                                        }
                                    }
                                    ui.add_space(4.0);
                                });
                        }
                    }
                    Some(g) if !g.message.is_empty() => {
                        ui.label(RichText::new(&g.message).size(12.4).color(MUTED));
                    }
                    _ => {
                        ui.label(RichText::new("读取题目后，这里会显示分步参考解答（离线内置）。").size(12.4).color(MUTED));
                    }
                }
            });
            ui.add_space(12.0);

            // ---- Step 3: SQL runner
            card_frame().show(ui, |ui| {
                ui.set_min_width(ui.available_width());
                ui.horizontal(|ui| {
                    l_step_badge(ui, "3");
                    ui.label(RichText::new("自己练一练").size(15.8).strong().color(TEXT));
                    chip(ui, "SQL 练习台", ACCENT);
                    chip(ui, "无需联网", GREEN);
                    if let Some(st) = &status {
                        if st.mysql.connected {
                            chip(ui, &format!("{} · :{}", st.mysql.database, st.mysql.port.unwrap_or(0)), GREEN);
                        } else if st.mysql.server_online {
                            chip(ui, &format!("缺少数据库 {}", st.mysql.database), AMBER);
                        } else {
                            chip(ui, "MySQL 未连接", RED);
                        }
                    }
                    ui.with_layout(Layout::right_to_left(Align::Center), |ui| {
                        ui.add_enabled_ui(!sql_running && !self.wlks_sql.trim().is_empty(), |ui| {
                            if l_primary_btn(ui, if sql_running { "执行中…" } else { "▶  执行 SQL" }, ACCENT, 118.0).clicked() {
                                do_sql = true;
                            }
                        });
                    });
                });
                ui.add_space(4.0);
                ui.label(RichText::new("自己动手写 SQL 并立即看到结果。只对当前练习 MySQL 生效；建议先用 SELECT 观察数据，再练习 UPDATE / DELETE / 建表等。").size(12.0).color(TEXT_SOFT));
                ui.add_space(6.0);
                egui::ScrollArea::both().id_source("wlks_sql_editor_light").auto_shrink([false, false]).max_height(130.0).show(ui, |ui| {
                    ui.add(
                        egui::TextEdit::multiline(&mut self.wlks_sql)
                            .code_editor()
                            .desired_width(f32::INFINITY)
                            .desired_rows(4)
                            .margin(egui::Margin::same(8.0))
                            .hint_text("例如：SELECT * FROM t_bus LIMIT 10;"),
                    );
                });
                if let Some(out) = &sql_output {
                    ui.add_space(8.0);
                    let (fill, border) = if sql_ok { (Color32::from_rgb(247, 248, 251), BORDER) } else { (RED_SOFT, RED_SOFT_BORDER) };
                    tinted_frame(fill, border).show(ui, |ui| {
                        ui.set_min_width(ui.available_width());
                        egui::ScrollArea::both().id_source("wlks_sql_output_light").auto_shrink([false, false]).max_height(190.0).show(ui, |ui| {
                            ui.label(RichText::new(out).monospace().size(12.0).color(if sql_ok { TEXT_SOFT } else { RED }));
                        });
                    });
                }
            });
            ui.add_space(12.0);
            if reset_scroll {
                // Keep the freshly loaded question anchored at the top for a few frames,
                // so focus changes in child widgets cannot leave the page half-scrolled.
                ui.scroll_to_rect(anchor_rect, Some(Align::TOP));
            }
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
        if do_ai {
            self.wlks_ai_analyze();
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
        if do_begin_apply {
            self.wlks_begin_apply();
        }
        if do_apply {
            self.wlks_do_apply();
        }
        if do_cancel_apply {
            self.wlks_apply_confirm = false;
        }
        if do_sql {
            self.wlks_run_sql();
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

fn render_mysql_question_details(ui: &mut egui::Ui, q: &FlatQuestion, reset_scroll: bool) {
    let heading = if q.tasks.is_empty() {
        "题目说明（完整题干）".to_string()
    } else {
        format!("题目说明与全部任务（{} 项 · 已按题号整理）", q.tasks.len())
    };
    egui::CollapsingHeader::new(RichText::new(heading).size(13.0).strong().color(ACCENT_LIGHT))
        .id_source("wlks_stem_fold_light")
        .default_open(true)
        .show(ui, |ui| {
            let mut details_scroll = egui::ScrollArea::vertical()
                .id_source("wlks_stem_scroll_light")
                .auto_shrink([false, false])
                .max_height(430.0);
            if reset_scroll {
                details_scroll = details_scroll.vertical_scroll_offset(0.0);
            }
            details_scroll.show(ui, |ui| {
                let intro = mysql_intro_text(q);
                if !intro.is_empty() {
                    ui.label(RichText::new("其他内容 · 题目说明 / 数据库信息").size(12.3).strong().color(ACCENT_LIGHT));
                    ui.add_space(3.0);
                    soft_frame().show(ui, |ui| {
                        ui.set_min_width(ui.available_width());
                        ui.add(egui::Label::new(RichText::new(&intro).size(12.2).color(TEXT_SOFT)).wrap());
                    });
                    ui.add_space(8.0);
                }
                if q.tasks.is_empty() {
                    if intro.is_empty() {
                        soft_frame().show(ui, |ui| {
                            ui.set_min_width(ui.available_width());
                            ui.add(egui::Label::new(RichText::new(&q.stem).size(12.2).color(TEXT_SOFT)).wrap());
                        });
                    }
                } else {
                    ui.label(RichText::new(format!("全部任务（逐题分开 · {} 项）", q.tasks.len())).size(12.3).strong().color(ACCENT_LIGHT));
                    ui.add_space(4.0);
                    for task in &q.tasks {
                        egui::Frame::none()
                            .fill(CARD_ALT)
                            .rounding(egui::Rounding::same(8.0))
                            .inner_margin(egui::Margin::same(9.0))
                            .show(ui, |ui| {
                                ui.set_min_width(ui.available_width());
                                ui.label(RichText::new(format!("题目 {:02}", task.no)).size(12.4).strong().color(ACCENT_LIGHT));
                                ui.add_space(3.0);
                                ui.add(egui::Label::new(RichText::new(task.text.trim()).size(12.4).color(TEXT_SOFT)).wrap());
                            });
                        ui.add_space(5.0);
                    }
                }
            });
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
