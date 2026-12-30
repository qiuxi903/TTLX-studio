// Light-theme Toolbox, Settings and Toast.

impl TtlxApp {
    fn render_tools_light(&mut self, ui: &mut egui::Ui) {
        egui::ScrollArea::vertical().id_source("tools_scroll_light").auto_shrink([false, false]).show(ui, |ui| {
            self.render_tools_inner_light(ui);
        });
    }

    fn render_tools_inner_light(&mut self, ui: &mut egui::Ui) {
        let guard = self.guard.clone();
        let connected = self.connected;
        let client_running = self.status.as_ref().map(|s| s.client.running).unwrap_or(false);
        let mut start_guard = false;
        let mut stop_guard = false;
        let mut browse_codec = false;
        let mut open_codec = false;
        let mut begin_restore = false;
        let mut confirm_restore = false;
        let mut cancel_confirm = false;

        // ---- Tool options bar
        l_card(16.0).show(ui, |ui| {
            ui.set_min_width(ui.available_width());
            ui.horizontal(|ui| {
                ui.label(RichText::new("工具选项栏").size(15.8).strong().color(TEXT));
                ui.label(RichText::new("选择要使用的练习辅助工具").size(12.0).color(FAINT));
                ui.with_layout(Layout::right_to_left(Align::Center), |ui| {
                    if guard.active {
                        chip(ui, "● Edge 保护运行中", AMBER);
                    } else {
                        chip(ui, "● 工具就绪", GREEN);
                    }
                });
            });
            ui.add_space(8.0);
            let opt_w = ((ui.available_width() - 12.0) / 2.0).max(260.0);
            ui.horizontal(|ui| {
                if l_tool_option(ui, self.tool == ToolKind::Edge, opt_w, "E", "Edge 练习兼容", "暂停客户端 · 保护 Edge 窗口 · 关闭后恢复", "进程保护").clicked() {
                    self.tool = ToolKind::Edge;
                }
                if l_tool_option(ui, self.tool == ToolKind::Codec, opt_w, "C", "TTLX 配置解码 / 还原", "解码为文本 · 编辑后还原原格式", "配置编辑").clicked() {
                    self.tool = ToolKind::Codec;
                }
            });
        });
        ui.add_space(12.0);

        match self.tool {
            ToolKind::Edge => {
                l_columns(ui, 2, |cols| {
                    card_frame().show(&mut cols[0], |ui| {
                        ui.set_min_width(ui.available_width());
                        ui.set_min_height(358.0);
                        ui.horizontal_wrapped(|ui| {
                            ui.label(RichText::new("Edge 练习兼容").size(17.0).strong().color(TEXT));
                            chip(ui, "进程级保护", AMBER);
                            chip(ui, "不改文件 / 注册表", GREEN);
                        });
                        ui.add_space(6.0);
                        ui.add(egui::Label::new(RichText::new("练习时客户端可能会自动关闭 Edge。保护模式会临时暂停 TTStuentExam 练习进程，让你可以正常查阅 Edge；关闭 Edge 后自动恢复练习客户端。").size(12.6).color(TEXT_SOFT)).wrap());
                        ui.add_space(14.0);
                        ui.horizontal(|ui| {
                            let (dot, _) = ui.allocate_exact_size(egui::vec2(14.0, 14.0), Sense::hover());
                            let state_color = if guard.active { AMBER } else if self.guard_starting { ACCENT } else { FAINT };
                            ui.painter().circle_filled(dot.center(), 6.0, state_color);
                            let state_text = if guard.active { "保护中" } else if self.guard_starting { "正在切换状态…" } else { "未启动" };
                            ui.label(RichText::new(state_text).size(20.0).strong().color(if guard.active { AMBER } else { TEXT }));
                            if guard.active && guard.elapsed > 0 {
                                ui.label(RichText::new(format!("已持续 {}", fmt_duration(guard.elapsed))).size(12.2).color(MUTED));
                            }
                        });
                        ui.add_space(4.0);
                        let last_msg = if guard.last_message.is_empty() { "启动后在这里显示实时状态".to_string() } else { guard.last_message.clone() };
                        ui.label(RichText::new(last_msg).size(12.4).color(if guard.active { ACCENT_LIGHT } else { MUTED }));
                        ui.add_space(12.0);
                        ui.horizontal(|ui| {
                            let can_start = connected && client_running && !guard.active && !self.guard_starting;
                            ui.add_enabled_ui(can_start, |ui| {
                                if l_primary_btn(ui, if self.guard_starting && !guard.active { "正在启动…" } else { "启动 Edge 练习保护" }, ACCENT, 186.0).clicked() {
                                    start_guard = true;
                                }
                            });
                            if guard.active {
                                ui.add_enabled_ui(!self.guard_starting, |ui| {
                                    if l_danger_btn(ui, "结束保护并恢复客户端", 190.0).clicked() {
                                        stop_guard = true;
                                    }
                                });
                            }
                        });
                        if !client_running && !guard.active {
                            ui.add_space(8.0);
                            tinted_frame(AMBER_SOFT, AMBER_SOFT_BORDER).show(ui, |ui| {
                                ui.set_min_width(ui.available_width());
                                ui.label(RichText::new("请先打开天天乐学学生端并进入练习，再启动保护。").size(12.2).color(AMBER));
                            });
                        }
                        if guard.active {
                            ui.add_space(8.0);
                            tinted_frame(AMBER_SOFT, AMBER_SOFT_BORDER).show(ui, |ui| {
                                ui.set_min_width(ui.available_width());
                                ui.label(RichText::new("保护期间客户端界面与计时会停住，属正常现象；请勿在保护期间答题。").size(12.2).color(AMBER));
                            });
                        }
                    });

                    card_frame().show(&mut cols[1], |ui| {
                        ui.set_min_width(ui.available_width());
                        ui.set_min_height(358.0);
                        ui.label(RichText::new("保护详情").size(16.0).strong().color(TEXT));
                        ui.add_space(8.0);
                        let pids = if guard.suspended_pids.is_empty() {
                            "无".to_string()
                        } else {
                            guard.suspended_pids.iter().map(|p| p.to_string()).collect::<Vec<_>>().join("、")
                        };
                        l_info_row(ui, "练习客户端", &format!("{} · {}", if guard.process_name.is_empty() { "TTStuentExam" } else { &guard.process_name }, if guard.active { "已暂停" } else { "未暂停" }), if guard.active { AMBER } else { GREEN });
                        l_info_row(ui, "已暂停 PID", &pids, if guard.active { AMBER } else { MUTED });
                        l_info_row(ui, "Edge 窗口", &format!("{} 个可见窗口", guard.edge_windows), if guard.edge_windows > 0 { ACCENT_LIGHT } else { MUTED });
                        l_info_row(ui, "Edge 程序", if guard.edge_exe.is_empty() { "未检测到 msedge.exe" } else { &guard.edge_exe }, if guard.edge_exe.is_empty() { RED } else { MUTED });
                        ui.add_space(8.0);
                        tinted_frame(BLUE_SOFT, BLUE_SOFT_BORDER).show(ui, |ui| {
                            ui.set_min_width(ui.available_width());
                            ui.label(RichText::new("工作原理").size(12.2).strong().color(ACCENT_LIGHT));
                            ui.add_space(4.0);
                            for line in [
                                "1. 启动时暂停练习客户端 TTStuentExam（仅挂起进程，不修改任何文件 / 注册表 / 考试数据）。",
                                "2. 若 Edge 尚未打开则自动启动；已有 Edge 窗口时直接保护。",
                                "3. 保护期间新出现的练习客户端进程也会被暂停。",
                                "4. 所有 Edge 窗口关闭约 2 秒，或点击「结束保护」，立即恢复被暂停的客户端。",
                            ] {
                                ui.label(RichText::new(line).size(12.0).color(TEXT_SOFT));
                                ui.add_space(2.0);
                            }
                        });
                    });
                });
                ui.add_space(12.0);
                card_frame().show(ui, |ui| {
                    ui.set_min_width(ui.available_width());
                    ui.horizontal(|ui| {
                        ui.label(RichText::new("保护日志").size(15.0).strong().color(TEXT));
                        ui.label(RichText::new("进程暂停 / 恢复与 Edge 窗口状态").size(11.5).color(FAINT));
                    });
                    ui.add_space(6.0);
                    soft_frame().show(ui, |ui| {
                        ui.set_min_width(ui.available_width());
                        if guard.logs.is_empty() {
                            ui.label(RichText::new("暂无保护日志。启动保护后会在这里实时显示。").size(12.2).color(FAINT));
                        } else {
                            egui::ScrollArea::vertical().id_source("guard_logs_light").auto_shrink([false, false]).max_height(150.0).stick_to_bottom(true).show(ui, |ui| {
                                for entry in &guard.logs {
                                    let color = match entry.level.as_str() {
                                        "error" => RED,
                                        "warn" => AMBER,
                                        _ => TEXT_SOFT,
                                    };
                                    ui.horizontal(|ui| {
                                        ui.label(RichText::new(&entry.time).size(11.8).color(FAINT));
                                        ui.label(RichText::new(&entry.text).size(12.2).color(color));
                                    });
                                }
                            });
                        }
                    });
                });
            }
            ToolKind::Codec => {
                l_card(18.0).show(ui, |ui| {
                    ui.set_min_width(ui.available_width());
                    ui.horizontal_wrapped(|ui| {
                        ui.label(RichText::new("TTLX 配置解码 / 还原").size(17.0).strong().color(TEXT));
                        chip(ui, "BinaryFormatter(List<string>)", ACCENT);
                        chip(ui, "自动备份 .bak", GREEN);
                        chip(ui, "写后回读校验", VIOLET);
                    });
                    ui.add_space(6.0);
                    ui.add(egui::Label::new(RichText::new("把考试数据文件（如 ...\\NET\\3\\Edge）解码成一行一项、可用记事本编辑的文本；改完再还原成原来的封装格式。还原时保留 List<string> 的内部容量与版本，未修改时生成文件与原文件字节级完全一致。").size(12.6).color(TEXT_SOFT)).wrap());
                    ui.add_space(3.0);
                    ui.label(RichText::new("封装：UTF-8 BOM → Base64 → gzip → Base64 → .NET BinaryFormatter(List<string>)。仅处理该类型；修改前请确认用途，建议只在练习 / 模拟环境使用。").size(11.3).color(FAINT));
                });
                ui.add_space(12.0);

                l_card(16.0).show(ui, |ui| {
                    ui.set_min_width(ui.available_width());
                    ui.label(RichText::new("选择文件").size(14.0).strong().color(TEXT));
                    ui.add_space(6.0);
                    ui.horizontal(|ui| {
                        let button_w = 88.0 + 128.0 + 24.0;
                        let edit_w = (ui.available_width() - button_w).max(220.0);
                        let resp = ui.add(
                            egui::TextEdit::singleline(&mut self.codec_path)
                                .hint_text(r"例如 C:\...\NET\3\Edge 或 Edge.edit.txt")
                                .desired_width(edit_w)
                                .margin(egui::Margin::symmetric(10.0, 7.0)),
                        );
                        let enter = resp.lost_focus() && ui.input(|i| i.key_pressed(egui::Key::Enter));
                        if l_secondary_btn(ui, "浏览…", 84.0).clicked() {
                            browse_codec = true;
                        }
                        ui.add_enabled_ui(!self.codec_busy, |ui| {
                            if l_primary_btn(ui, if self.codec_busy { "处理中…" } else { "载入 / 解码" }, ACCENT, 124.0).clicked() {
                                open_codec = true;
                            }
                        });
                        if enter {
                            open_codec = true;
                        }
                    });
                    ui.add_space(4.0);
                    ui.label(RichText::new("也可以直接把文件拖进窗口：编码文件自动解码；.edit.txt 自动进入还原模式。").size(11.4).color(FAINT));
                });
                ui.add_space(12.0);

                if !self.codec_error.is_empty() {
                    tinted_frame(RED_SOFT, RED_SOFT_BORDER).show(ui, |ui| {
                        ui.set_min_width(ui.available_width());
                        ui.label(RichText::new(format!("操作失败：{}", self.codec_error)).size(12.8).color(RED));
                    });
                    ui.add_space(12.0);
                }
                if let Some(res) = self.codec_result.clone() {
                    tinted_frame(GREEN_SOFT, GREEN_SOFT_BORDER).show(ui, |ui| {
                        ui.set_min_width(ui.available_width());
                        ui.horizontal_wrapped(|ui| {
                            ui.label(RichText::new("还原成功").size(14.8).strong().color(GREEN));
                            chip(ui, if res.byte_identical { "与原文件字节级完全一致" } else { "内容已更新" }, if res.byte_identical { GREEN } else { CYAN });
                            chip(ui, "回读校验通过", GREEN);
                        });
                        ui.add_space(4.0);
                        ui.label(RichText::new(&res.message).size(12.6).color(TEXT_SOFT));
                        ui.add_space(4.0);
                        l_info_row(ui, "写入目标", &res.target, TEXT);
                        l_info_row(ui, "写入项数", &format!("{} 项 · 容量 {} · 版本 {}", res.count, res.capacity.map(|v| v.to_string()).unwrap_or_else(|| "—".into()), res.version.map(|v| v.to_string()).unwrap_or_else(|| "—".into())), MUTED);
                        match &res.backup {
                            Some(b) => l_info_row(ui, "原文件备份", b, GREEN),
                            None => l_info_row(ui, "原文件备份", "目标原本不存在，本次为新建", MUTED),
                        }
                    });
                    ui.add_space(12.0);
                }

                if self.codec_loaded {
                    let target_exists = std::path::Path::new(&self.codec_target).exists();
                    let backup_path = format!("{}.bak", self.codec_target);
                    let confirm = self.codec_confirm;
                    let busy = self.codec_busy;
                    l_card(16.0).show(ui, |ui| {
                        ui.set_min_width(ui.available_width());
                        ui.horizontal(|ui| {
                            ui.label(RichText::new("可编辑内容").size(15.0).strong().color(TEXT));
                            ui.label(RichText::new("一行一项 · 空行会被忽略 · 行尾空格会原样保留").size(11.4).color(FAINT));
                            ui.with_layout(Layout::right_to_left(Align::Center), |ui| {
                                let lines = self.codec_text.lines().filter(|l| !l.trim().is_empty()).count();
                                ui.label(RichText::new(format!("当前 {} 行有效项", lines)).size(12.0).color(MUTED));
                            });
                        });
                        ui.add_space(8.0);
                        egui::ScrollArea::both().id_source("codec_editor_scroll_light").auto_shrink([false, false]).max_height(150.0).show(ui, |ui| {
                            ui.add(
                                egui::TextEdit::multiline(&mut self.codec_text)
                                    .code_editor()
                                    .desired_width(f32::INFINITY)
                                    .desired_rows(7)
                                    .margin(egui::Margin::same(8.0))
                                    .hint_text("解码后的内容会显示在这里，每行一项…"),
                            );
                        });
                        ui.add_space(8.0);
                        if confirm {
                            tinted_frame(AMBER_SOFT, AMBER_SOFT_BORDER).show(ui, |ui| {
                                ui.set_min_width(ui.available_width());
                                ui.label(RichText::new("确认写回原文件？").size(14.2).strong().color(AMBER));
                                ui.add_space(3.0);
                                ui.label(RichText::new(format!("目标：{}", self.codec_target)).size(12.4).color(TEXT_SOFT));
                                if target_exists {
                                    ui.label(RichText::new(format!("将把编辑后的 {} 行写回目标文件；原文件会先备份为 {}（同名旧备份会被替换），写入后自动回读逐项校验。", self.codec_text.lines().filter(|l| !l.trim().is_empty()).count(), backup_path)).size(12.4).color(TEXT_SOFT));
                                } else {
                                    ui.label(RichText::new(format!("目标文件尚不存在，将新建 {}（{} 行）。写入后自动回读逐项校验。", self.codec_target, self.codec_text.lines().filter(|l| !l.trim().is_empty()).count())).size(12.4).color(TEXT_SOFT));
                                }
                                ui.add_space(8.0);
                                ui.horizontal(|ui| {
                                    if l_primary_btn(ui, "确认写回", ACCENT, 128.0).clicked() {
                                        confirm_restore = true;
                                    }
                                    if l_secondary_btn(ui, "取消", 84.0).clicked() {
                                        cancel_confirm = true;
                                    }
                                });
                            });
                            ui.add_space(8.0);
                        }
                        ui.horizontal(|ui| {
                            ui.add_enabled_ui(!busy && !confirm, |ui| {
                                if l_primary_btn(ui, if busy { "正在处理…" } else { "还原并写回" }, ACCENT, 150.0).clicked() {
                                    begin_restore = true;
                                }
                            });
                            ui.label(RichText::new("写回前会二次确认；原文件自动备份为 .bak；写入后重新解码并与编辑内容逐项比对。").size(11.4).color(FAINT));
                        });
                    });
                    ui.add_space(12.0);
                    l_card(16.0).show(ui, |ui| {
                        ui.set_min_width(ui.available_width());
                        ui.horizontal_wrapped(|ui| {
                            if self.codec_kind == "encoded" {
                                chip(ui, "已解码 · 可编辑", GREEN);
                            } else {
                                chip(ui, "可编辑文本 · 待还原", AMBER);
                            }
                            chip(ui, &format!("{} 项", self.codec_count), ACCENT);
                            if let Some(cap) = self.codec_capacity {
                                chip(ui, &format!("容量 {}", cap), VIOLET);
                            }
                            if let Some(ver) = self.codec_version {
                                chip(ui, &format!("版本 {}", ver), VIOLET);
                            }
                        });
                        ui.add_space(6.0);
                        l_info_row(ui, "来源文件", &self.codec_source, TEXT);
                        l_info_row(ui, "还原目标", &self.codec_target, AMBER);
                        l_info_row(ui, "编辑文本", &self.codec_edit_path, MUTED);
                        if let Some(bak) = &self.codec_backup_edit {
                            l_info_row(ui, "旧编辑备份", bak, MUTED);
                        }
                        if !self.codec_type_name.is_empty() {
                            ui.label(RichText::new(format!("类型：{}", self.codec_type_name)).size(11.0).color(FAINT));
                        }
                    });
                } else if self.codec_error.is_empty() {
                    soft_frame().show(ui, |ui| {
                        ui.set_min_width(ui.available_width());
                        ui.add_space(12.0);
                        ui.vertical_centered(|ui| {
                            ui.label(RichText::new("尚未载入配置文件").size(15.5).strong().color(TEXT_SOFT));
                            ui.add_space(4.0);
                            ui.label(RichText::new("点击「浏览…」选择文件，或把 TTLX 配置文件 / .edit.txt 直接拖进窗口。").size(12.4).color(MUTED));
                            ui.add_space(4.0);
                            ui.label(RichText::new("解码不会改动原文件；只有点击「还原并写回」并确认后才会写入目标。").size(12.0).color(FAINT));
                        });
                        ui.add_space(12.0);
                    });
                }
            }
        }

        if start_guard {
            self.start_edge_guard();
        }
        if stop_guard {
            self.stop_edge_guard();
        }
        if browse_codec {
            self.codec_browse();
        }
        if open_codec {
            self.codec_open_path();
        }
        if begin_restore {
            self.codec_begin_restore();
        }
        if confirm_restore {
            self.codec_do_restore();
        }
        if cancel_confirm {
            self.codec_confirm = false;
        }
    }

    fn render_settings_light(&mut self, ui: &mut egui::Ui) {
        let mut save_clicked = false;
        let mut test_clicked = false;
        egui::ScrollArea::vertical().id_source("settings_scroll_light").auto_shrink([false, false]).show(ui, |ui| {
            card_frame().show(ui, |ui| {
                ui.set_min_width(ui.available_width());
                ui.horizontal(|ui| {
                    ui.label(RichText::new("AI 模型").size(17.0).strong().color(TEXT));
                    chip(ui, "OpenAI 兼容接口", CYAN);
                    ui.with_layout(Layout::right_to_left(Align::Center), |ui| {
                        if l_secondary_btn(ui, "DeepSeek 预设", 112.0).clicked() {
                            self.cfg_provider = "deepseek".into();
                            self.cfg_base_url = "https://api.deepseek.com/v1".into();
                            self.cfg_model = "deepseek-chat".into();
                        }
                        if l_secondary_btn(ui, "Ollama 本地预设", 132.0).clicked() {
                            self.cfg_provider = "ollama".into();
                            self.cfg_base_url = "http://127.0.0.1:11434/v1".into();
                            self.cfg_model = "qwen2.5:7b".into();
                        }
                    });
                });
                ui.add_space(6.0);
                ui.label(RichText::new("题库未命中的题目会调用这里配置的大模型。支持 DeepSeek、OpenAI 及任意 OpenAI 兼容服务（含本地 Ollama / vLLM）。").size(12.5).color(TEXT_SOFT));
                ui.add_space(12.0);
                egui::Grid::new("ai_settings_grid_light").num_columns(2).spacing([18.0, 12.0]).show(ui, |ui| {
                    ui.label(RichText::new("服务商").size(13.0).color(MUTED));
                    egui::ComboBox::from_id_source("ai_provider_light")
                        .selected_text(RichText::new(match self.cfg_provider.as_str() { "deepseek" => "DeepSeek", "ollama" => "Ollama 本地", "openai" => "OpenAI", _ => "OpenAI 兼容 / 自定义" }).color(TEXT))
                        .width(260.0)
                        .show_ui(ui, |ui| {
                            ui.selectable_value(&mut self.cfg_provider, "deepseek".to_string(), "DeepSeek");
                            ui.selectable_value(&mut self.cfg_provider, "openai".to_string(), "OpenAI");
                            ui.selectable_value(&mut self.cfg_provider, "ollama".to_string(), "Ollama 本地");
                            ui.selectable_value(&mut self.cfg_provider, "custom".to_string(), "OpenAI 兼容 / 自定义");
                        });
                    ui.end_row();

                    ui.label(RichText::new("接口地址").size(13.0).color(MUTED));
                    ui.add(egui::TextEdit::singleline(&mut self.cfg_base_url).hint_text("https://api.deepseek.com/v1").desired_width(420.0).margin(egui::Margin::symmetric(10.0, 7.0)));
                    ui.end_row();

                    ui.label(RichText::new("模型名称").size(13.0).color(MUTED));
                    ui.add(egui::TextEdit::singleline(&mut self.cfg_model).hint_text("deepseek-chat").desired_width(420.0).margin(egui::Margin::symmetric(10.0, 7.0)));
                    ui.end_row();

                    ui.label(RichText::new("API Key").size(13.0).color(MUTED));
                    ui.vertical(|ui| {
                        let hint = if self.cfg_key_set { format!("已保存 {}，留空则保持不变", self.cfg_key_hint) } else { "sk-…（仅保存在本机 data/config.json）".to_string() };
                        ui.add(egui::TextEdit::singleline(&mut self.cfg_api_key).password(true).hint_text(hint).desired_width(420.0).margin(egui::Margin::symmetric(10.0, 7.0)));
                        if self.cfg_key_set {
                            ui.label(RichText::new("为避免泄露，已保存的密钥不会回显到界面。").size(11.0).color(FAINT));
                        }
                    });
                    ui.end_row();

                    ui.label(RichText::new("请求超时").size(13.0).color(MUTED));
                    ui.horizontal(|ui| {
                        ui.add(egui::DragValue::new(&mut self.cfg_timeout).range(5.0..=300.0).speed(1.0));
                        ui.label(RichText::new("秒").size(12.5).color(MUTED));
                    });
                    ui.end_row();
                });
                ui.add_space(12.0);
                ui.horizontal(|ui| {
                    if l_outline_accent_btn(ui, if self.testing_ai { "测试中…" } else { "测试 AI 连接" }, 150.0).clicked() {
                        test_clicked = true;
                    }
                    if l_primary_btn(ui, "保存设置", ACCENT, 124.0).clicked() {
                        save_clicked = true;
                    }
                });
                if let Some(result) = &self.ai_test {
                    ui.add_space(8.0);
                    if result["ok"].as_bool().unwrap_or(false) {
                        tinted_frame(GREEN_SOFT, GREEN_SOFT_BORDER).show(ui, |ui| {
                            ui.set_min_width(ui.available_width());
                            ui.label(RichText::new(format!("连接成功 · {} ms · 模型回复：{}", result["latency_ms"], result["reply"].as_str().unwrap_or(""))).size(12.5).color(GREEN));
                        });
                    } else {
                        tinted_frame(RED_SOFT, RED_SOFT_BORDER).show(ui, |ui| {
                            ui.set_min_width(ui.available_width());
                            ui.label(RichText::new(format!("连接失败：{}", result["error"].as_str().unwrap_or("未知错误"))).size(12.5).color(RED));
                        });
                    }
                }
            });
            ui.add_space(14.0);

            card_frame().show(ui, |ui| {
                ui.set_min_width(ui.available_width());
                ui.label(RichText::new("默认解题策略").size(17.0).strong().color(TEXT));
                ui.add_space(10.0);
                egui::Grid::new("agent_settings_grid_light").num_columns(2).spacing([18.0, 12.0]).show(ui, |ui| {
                    ui.label(RichText::new("默认模式").size(13.0).color(MUTED));
                    egui::ComboBox::from_id_source("default_mode_light")
                        .selected_text(RichText::new(mode_label(&self.cfg_mode)).color(TEXT))
                        .width(260.0)
                        .show_ui(ui, |ui| {
                            ui.selectable_value(&mut self.cfg_mode, "bank_first".to_string(), "题库优先 + AI 补漏");
                            ui.selectable_value(&mut self.cfg_mode, "bank_only".to_string(), "仅本地题库");
                            ui.selectable_value(&mut self.cfg_mode, "ai_only".to_string(), "仅 AI 解题");
                        });
                    ui.end_row();
                    ui.label(RichText::new("扫描题号上限").size(13.0).color(MUTED));
                    ui.horizontal(|ui| {
                        ui.add(egui::DragValue::new(&mut self.cfg_total).range(1..=200).speed(1));
                        ui.label(RichText::new("客户端选择题不足该数量时会自动跳过不存在的题号").size(11.5).color(FAINT));
                    });
                    ui.end_row();
                    ui.label(RichText::new("自动作答").size(13.0).color(MUTED));
                    l_checkbox(ui, &mut self.cfg_auto, "所有题目解出后自动写入客户端（有任何未解题时不会点击）");
                    ui.end_row();
                });
                ui.add_space(10.0);
                if l_primary_btn(ui, "保存设置", ACCENT, 124.0).clicked() {
                    save_clicked = true;
                }
            });
            ui.add_space(14.0);

            card_frame().show(ui, |ui| {
                ui.set_min_width(ui.available_width());
                ui.label(RichText::new("运行环境").size(17.0).strong().color(TEXT));
                ui.add_space(8.0);
                if let Some(st) = &self.status {
                    l_info_row(ui, "Python Agent", &format!("v{} · Python {}", st.version, st.python), GREEN);
                    l_info_row(ui, "Rust 前端", &format!("v{} · egui / eframe 原生桌面", APP_VERSION), ACCENT_LIGHT);
                    l_info_row(ui, "工作目录", &self.root.to_string_lossy(), TEXT_SOFT);
                    l_info_row(ui, "客户端安装目录", &st.client.install_dir, TEXT_SOFT);
                    l_info_row(ui, "答题落盘目录", &st.client.answer_root, TEXT_SOFT);
                    l_info_row(ui, "历史题库来源", &st.legacy_dir, TEXT_SOFT);
                    l_info_row(ui, "32 位落盘解码", if st.saved_reader.available { "可用（TTLX.Model.dll）" } else { &st.saved_reader.message }, if st.saved_reader.available { GREEN } else { AMBER });
                } else {
                    ui.label(RichText::new("正在读取运行环境…").color(MUTED));
                }
                ui.add_space(8.0);
                ui.label(RichText::new("说明：本工具面向练习 / 模拟模式。AI 生成的内容可能存在错误，请以题目解析与官方答案为准。").size(11.8).color(FAINT));
            });
            ui.add_space(12.0);
        });
        if save_clicked {
            self.save_settings();
        }
        if test_clicked {
            self.test_ai();
        }
    }

    fn render_toast_light(&mut self, ctx: &egui::Context) {
        let Some(t) = &self.toast else { return };
        let age = t.at.elapsed();
        if age > Duration::from_secs(4) {
            self.toast = None;
            return;
        }
        let (accent, icon) = match t.kind {
            ToastKind::Info => (ACCENT, "i"),
            ToastKind::Success => (GREEN, "√"),
            ToastKind::Warn => (AMBER, "!"),
            ToastKind::Error => (RED, "×"),
        };
        let text = truncate_chars(&t.text, 96);
        egui::Area::new(egui::Id::new("ttlx_toast_light"))
            .anchor(Align2::RIGHT_BOTTOM, egui::vec2(-26.0, -24.0))
            .order(egui::Order::Foreground)
            .show(ctx, |ui| {
                egui::Frame::none()
                    .fill(Color32::WHITE)
                    .rounding(egui::Rounding::same(12.0))
                    .inner_margin(egui::Margin::symmetric(14.0, 10.0))
                    .stroke(Stroke::new(1.2_f32, accent))
                    .shadow(egui::epaint::Shadow {
                        offset: egui::vec2(0.0, 6.0),
                        blur: 20.0,
                        spread: 0.0,
                        color: Color32::from_rgba_unmultiplied(15, 23, 42, 38),
                    })
                    .show(ui, |ui| {
                        ui.horizontal(|ui| {
                            let (dot, _) = ui.allocate_exact_size(egui::vec2(22.0, 22.0), Sense::hover());
                            ui.painter().circle_filled(dot.center(), 11.0, Color32::from_rgba_unmultiplied(accent.r(), accent.g(), accent.b(), 28));
                            ui.painter().text(dot.center(), Align2::CENTER_CENTER, icon, FontId::new(13.0, FontFamily::Proportional), accent);
                            ui.label(RichText::new(text).size(12.8).color(TEXT));
                        });
                    });
            });
        ctx.request_repaint_after(Duration::from_millis(200));
    }
}

impl TtlxApp {
    fn render_about_light(&mut self, ui: &mut egui::Ui) {
        egui::ScrollArea::vertical().id_source("about_scroll_light").auto_shrink([false, false]).show(ui, |ui| {
            // ---- Version banner
            card_frame().show(ui, |ui| {
                ui.set_min_width(ui.available_width());
                ui.horizontal(|ui| {
                    if let Some(tex) = &self.logo_tex {
                        ui.add(
                            egui::Image::new(egui::load::SizedTexture::new(tex.id(), egui::vec2(54.0, 54.0)))
                                .fit_to_exact_size(egui::vec2(54.0, 54.0)),
                        );
                    } else {
                        let (rect, _) = ui.allocate_exact_size(egui::vec2(54.0, 54.0), Sense::hover());
                        ui.painter().rect_filled(rect, egui::Rounding::same(14.0), ACCENT);
                        ui.painter().text(rect.center(), Align2::CENTER_CENTER, "T", FontId::new(30.0, FontFamily::Proportional), Color32::WHITE);
                    }
                    ui.add_space(8.0);
                    ui.vertical(|ui| {
                        ui.horizontal(|ui| {
                            ui.label(RichText::new("TTLX Studio").size(21.0).strong().color(TEXT));
                            chip(ui, &format!("v{}", APP_VERSION), ACCENT);
                            if self.connected {
                                chip(ui, "● 运行中", GREEN);
                            } else {
                                chip(ui, "● 未连接", RED);
                            }
                        });
                        ui.add_space(2.0);
                        ui.label(RichText::new(format!("Rust 前端 v{} · Python Agent v{}", APP_VERSION, if self.agent_version.is_empty() { "—" } else { &self.agent_version })).size(12.4).color(MUTED));
                    });
                });
            });
            ui.add_space(12.0);

            // ---- Runtime environment
            card_frame().show(ui, |ui| {
                ui.set_min_width(ui.available_width());
                ui.horizontal(|ui| {
                    ui.label(RichText::new("运行环境").size(17.0).strong().color(TEXT));
                    ui.with_layout(Layout::right_to_left(Align::Center), |ui| {
                        if l_secondary_btn(ui, "打开程序目录", 108.0).clicked() {
                            let path = self.root.to_string_lossy().to_string();
                            self.open_path(&path);
                        }
                    });
                });
                ui.add_space(8.0);
                if let Some(st) = &self.status {
                    l_info_row(ui, "前端版本", &format!("v{} · Rust egui / eframe 0.29.1", APP_VERSION), ACCENT_LIGHT);
                    l_info_row(ui, "Agent 版本", &format!("v{} · Python {}", st.version, st.python), GREEN);
                    l_info_row(ui, "操作系统", &st.platform, TEXT_SOFT);
                    l_info_row(ui, "Python 运行时", &std::env::var("TTLX_PYTHON").unwrap_or_else(|_| "内置 / 自动探测".to_string()), TEXT_SOFT);
                    l_info_row(ui, "程序目录", &self.root.to_string_lossy(), TEXT_SOFT);
                    l_info_row(ui, "配置目录", &self.root.join("data").to_string_lossy(), TEXT_SOFT);
                    l_info_row(ui, "运行记录目录", &self.root.join("runs").to_string_lossy(), TEXT_SOFT);
                    l_info_row(ui, "客户端安装目录", if st.client.install_dir.is_empty() { "—" } else { &st.client.install_dir }, TEXT_SOFT);
                    l_info_row(ui, "答题落盘目录", if st.client.answer_root.is_empty() { "—" } else { &st.client.answer_root }, TEXT_SOFT);
                    l_info_row(ui, "32 位落盘解码", if st.saved_reader.available { "可用（TTLX.Model.dll）" } else { &st.saved_reader.message }, if st.saved_reader.available { GREEN } else { AMBER });
                    if st.storage.engine == "sqlite" {
                        l_info_row(ui, "数据存储", &format!("SQLite · schema v{} · {:.1} KB · {} 个备份", st.storage.schema_version.as_deref().unwrap_or("—"), st.storage.bytes as f64 / 1024.0, st.storage.backups), GREEN);
                        l_info_row(ui, "数据库文件", &st.storage.path, TEXT_SOFT);
                        if let Some(m) = st.storage.migrated_at.as_deref() {
                            if !m.is_empty() {
                                l_info_row(ui, "JSON 迁移时间", m, MUTED);
                            }
                        }
                    }
                    let ttlx_text = if self.client_flags.ttlx_running { format!("运行中 · PID {}", self.client_flags.ttlx_pid) } else { "未运行".to_string() };
                    let wlks_text = if self.client_flags.wlks_running { format!("运行中 · PID {}", self.client_flags.wlks_pid) } else { "未运行".to_string() };
                    l_info_row(ui, "天天乐学客户端", &ttlx_text, if self.client_flags.ttlx_running { GREEN } else { MUTED });
                    l_info_row(ui, "WLKS 客户端", &wlks_text, if self.client_flags.wlks_running { GREEN } else { MUTED });
                } else {
                    ui.label(RichText::new("正在读取运行环境…").color(MUTED));
                }
            });
            ui.add_space(12.0);

            // ---- Version history
            card_frame().show(ui, |ui| {
                ui.set_min_width(ui.available_width());
                ui.horizontal(|ui| {
                    ui.label(RichText::new("版本更新").size(17.0).strong().color(TEXT));
                    ui.label(RichText::new("最近版本的主要变更").size(11.8).color(FAINT));
                    ui.with_layout(Layout::right_to_left(Align::Center), |ui| {
                        if l_secondary_btn(ui, "打开完整更新日志", 134.0).clicked() {
                            let path = self.root.join("CHANGELOG.md").to_string_lossy().to_string();
                            self.open_path(&path);
                        }
                    });
                });
                ui.add_space(8.0);
                let releases: [(&str, &str, &[&str]); 8] = [
                    ("v1.5.2", "2026-12-30", &[
                        "程序内接入新的 TTLX Studio 矢量 Logo：侧边栏、关于页与窗口图标统一替换",
                        "Logo 资源内嵌（256×256 / 640×200 透明 PNG + SVG 源文件），无需额外图片文件",
                    ]),
                    ("v1.5.1", "2026-12-30", &[
                        "修复窄窗口下题库详情页标签芯片与「编辑 / 删除」按钮重叠",
                        "修复两栏页面长文本被两端对齐拉成异常字间距（新增非两端对齐分栏）",
                        "修正题库工具栏「上一页 / 下一页」顺序；长路径与按钮改为按宽度截断，绝不遮挡",
                    ]),
                    ("v1.5.0", "2026-12-30", &[
                        "存储从整文件 JSON 升级为 SQLite 单文件 data/ttlx.db：事务写入、索引、分页与搜索",
                        "旧 JSON 自动备份到 data/backup-json-pre-sqlite-<时间> 后迁移，原文件保留为只读备份",
                        "AI 缓存合并去重进题库；新增数据库自动备份与恢复命令",
                        "题库页支持搜索分页、编辑题目、单题删除、全选批量删除；CLI 支持 questions --edit/--delete/--export/--import",
                    ]),
                    ("v1.4.0", "2026-12-29", &[
                        "顶栏分别显示「天天乐学」与「WLKS」运行状态，启动哪个显示哪个",
                        "MySQL 实操页改为左题目 / 右答案双栏，题目说明与任务按题号分区卡片展示",
                        "MySQL 接入智能答题工作流：一键智能答题、解题模式、仅扫描、仅解题、写入答案、回读校验、生成报告",
                        "移除无用的内置参考解答与「自己练一练」SQL 练习台",
                        "侧边栏新增「关于」页：版本信息、运行环境与版本更新记录",
                    ]),
                    ("v1.3.1", "2026-12-29", &[
                        "修复 TTLX 计数题判分：统计类查询必须字面写 COUNT(*)",
                        "修复题库中 db_bus 已缓存答案的 COUNT(*) 写法",
                    ]),
                    ("v1.3.0", "2026-12-29", &[
                        "MySQL AI 解答持久化到题库，同题下次可离线套用",
                        "题库页展示已保存的 MySQL 解答与步数",
                    ]),
                    ("v1.2.2", "2026-12-29", &[
                        "修复 MySQL 状态误选旧题数据库导致报错",
                        "兼容 TTLX 对 TIMESTAMP 列的判分习惯",
                    ]),
                    ("v1.2.0", "2026-12-29", &[
                        "便携包内置 CPython 3.12.10，无 Python 环境设备可直接运行",
                    ]),
                ];
                for (i, (ver, date, items)) in releases.iter().enumerate() {
                    if i > 0 {
                        ui.add_space(6.0);
                        ui.separator();
                        ui.add_space(4.0);
                    }
                    ui.horizontal(|ui| {
                        chip(ui, ver, if i == 0 { ACCENT } else { MUTED });
                        ui.label(RichText::new(*date).size(11.6).color(FAINT));
                    });
                    ui.add_space(3.0);
                    for item in *items {
                        ui.horizontal_wrapped(|ui| {
                            ui.label(RichText::new("•").size(12.2).strong().color(ACCENT_LIGHT));
                            ui.label(RichText::new(*item).size(12.4).color(TEXT_SOFT));
                        });
                    }
                }
            });
            ui.add_space(12.0);

            // ---- Build / license info
            card_frame().show(ui, |ui| {
                ui.set_min_width(ui.available_width());
                ui.label(RichText::new("构建信息").size(17.0).strong().color(TEXT));
                ui.add_space(8.0);
                l_info_row(ui, "前端框架", "Rust · egui / eframe 0.29.1", TEXT_SOFT);
                l_info_row(ui, "Agent 运行时", "Python 3.12.10（便携版内置）", TEXT_SOFT);
                l_info_row(ui, "内置依赖", "comtypes 1.5.1 · PyMySQL", TEXT_SOFT);
                l_info_row(ui, "许可证", "MIT License · Copyright (c) 2026 邱息", TEXT_SOFT);
                l_info_row(ui, "界面语言", "简体中文", TEXT_SOFT);
                l_info_row(ui, "版本标识", &format!("TTLX Studio v{}", APP_VERSION), MUTED);
            });
            ui.add_space(12.0);
        });
    }
}
