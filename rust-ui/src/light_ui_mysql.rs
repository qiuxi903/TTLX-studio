// MySQL practical-practice workspace for WLKS / TTLX (offline-first).
//
// Three clear steps: 1) read the current WLKS / TTLX question, 2) study or apply the
// built-in worked guide, 3) practise SQL in the local runner.  Only the
// optional AI explanation needs the network; everything else runs locally.

impl TtlxApp {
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
                        let mut stem_scroll = egui::ScrollArea::vertical().id_source("wlks_stem_scroll_light").auto_shrink([false, false]).max_height(210.0);
                        if reset_scroll {
                            stem_scroll = stem_scroll.vertical_scroll_offset(0.0);
                        }
                        egui::CollapsingHeader::new(RichText::new("查看完整题干与全部任务").size(12.8).color(ACCENT_LIGHT))
                            .id_source("wlks_stem_fold_light")
                            .default_open(false)
                            .show(ui, |ui| {
                                soft_frame().show(ui, |ui| {
                                    ui.set_min_width(ui.available_width());
                                    stem_scroll.show(ui, |ui| {
                                        ui.add(egui::Label::new(RichText::new(&q.stem).size(12.3).color(TEXT_SOFT)).wrap());
                                    });
                                });
                            });
                        ui.add_space(6.0);
                        ui.horizontal(|ui| {
                            ui.add_enabled_ui(ai_ready && !ai_running, |ui| {
                                if l_secondary_btn(ui, if ai_running { "AI 解析中…" } else { "AI 解析（需联网）" }, 152.0).clicked() {
                                    do_ai = true;
                                }
                            });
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
                        ui.label(RichText::new("AI 解析").size(15.0).strong().color(TEXT));
                        chip(ui, "需联网", AMBER);
                        if !self.wlks_ai_model.is_empty() {
                            chip(ui, &self.wlks_ai_model, CYAN);
                        }
                        if ai_apply_ready {
                            ui.with_layout(Layout::right_to_left(Align::Center), |ui| {
                                ui.add_enabled_ui(!ai_applying, |ui| {
                                    if l_primary_btn(ui, if ai_applying { "AI 方案写入中…" } else { "一键写入 AI 方案" }, ACCENT, 168.0).clicked() {
                                        do_ai_begin_apply = true;
                                    }
                                });
                            });
                        }
                    });
                    if ai_apply_ready {
                        ui.label(RichText::new(format!("AI 已生成可执行方案：共 {} 步。点击右上角可先确认、再写入练习数据库与答题文件（原文件先备份）。", ai_plan_steps)).size(12.0).color(TEXT_SOFT));
                    }
                    ui.add_space(6.0);
                    soft_frame().show(ui, |ui| {
                        ui.set_min_width(ui.available_width());
                        egui::ScrollArea::vertical().id_source("wlks_ai_scroll_light").auto_shrink([false, false]).max_height(260.0).show(ui, |ui| {
                            ui.add(egui::Label::new(RichText::new(&self.wlks_ai_markdown).size(12.5).color(TEXT_SOFT)).wrap());
                        });
                    });
                    if ai_apply_confirm {
                        ui.add_space(8.0);
                        tinted_frame(AMBER_SOFT, AMBER_SOFT_BORDER).show(ui, |ui| {
                            ui.set_min_width(ui.available_width());
                            ui.label(RichText::new("确认执行 AI 方案并写回？").size(14.0).strong().color(AMBER));
                            ui.add_space(3.0);
                            ui.label(RichText::new(format!("将按 AI 方案执行 {} 步：在当前练习数据库执行 SQL，并把答案文件写入答题文件夹。", ai_plan_steps)).size(12.2).color(TEXT_SOFT));
                            ui.label(RichText::new("原答题文件会先备份为 .bak-时间戳；数据库操作会立即提交。AI 生成内容可能有误，请确认后再执行。").size(12.2).color(TEXT_SOFT));
                            ui.add_space(8.0);
                            ui.horizontal(|ui| {
                                if l_primary_btn(ui, "确认执行 AI 方案", ACCENT, 168.0).clicked() {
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
                            ui.label(RichText::new(if res.ok { "√ AI 方案写入完成" } else { "! AI 方案写入未完全成功" }).size(13.8).strong().color(accent));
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

/// Small numbered circle used to mark the three steps on the MySQL page.
fn l_step_badge(ui: &mut egui::Ui, n: &str) {
    let (rect, _) = ui.allocate_exact_size(egui::vec2(24.0, 24.0), Sense::hover());
    ui.painter().circle_filled(rect.center(), 12.0, ACCENT_SOFT);
    ui.painter().circle_stroke(rect.center(), 12.0, Stroke::new(1.0_f32, Color32::from_rgb(190, 204, 255)));
    ui.painter().text(rect.center(), Align2::CENTER_CENTER, n, FontId::new(12.5_f32, FontFamily::Proportional), ACCENT_LIGHT);
}
