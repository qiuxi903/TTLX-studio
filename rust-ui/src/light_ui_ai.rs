// v1.6.0: AI monitor page — live reasoning log, token/time/cost telemetry,
// durable call history, and multi-site / multi-key / multi-model management.
// Included from app.rs (shares private state and helpers).

fn ai_purpose_color(purpose: &str) -> Color32 {
    match purpose {
        "choice" => GREEN,
        "mysql" => CYAN,
        "test" => AMBER,
        _ => MUTED,
    }
}

fn fmt_tokens(n: u64) -> String {
    if n >= 1_000_000 {
        format!("{:.2}M", n as f64 / 1_000_000.0)
    } else if n >= 10_000 {
        format!("{:.1}k", n as f64 / 1_000.0)
    } else {
        n.to_string()
    }
}

fn fmt_cost(v: f64) -> String {
    if v <= 0.0 {
        "—".into()
    } else if v < 0.01 {
        format!("{:.4}", v)
    } else {
        format!("{:.3}", v)
    }
}

fn fmt_ms(ms: u64) -> String {
    if ms >= 60_000 {
        format!("{}分{:02}秒", ms / 60_000, (ms % 60_000) / 1000)
    } else if ms >= 1000 {
        format!("{:.2} s", ms as f64 / 1000.0)
    } else {
        format!("{} ms", ms)
    }
}

fn ai_clock(iso: &str) -> String {
    // "2026-12-30T12:34:56" -> "12-30 12:34:56"
    if iso.len() >= 19 {
        format!("{} {}", &iso[5..10], &iso[11..19])
    } else {
        iso.to_string()
    }
}

fn ai_provider_label(p: &str) -> &'static str {
    match p {
        "deepseek" => "DeepSeek",
        "openai" => "OpenAI",
        "ollama" => "Ollama 本地",
        _ => "OpenAI 兼容 / 自定义",
    }
}

fn ai_edit_style(edit: egui::TextEdit<'_>) -> egui::TextEdit<'_> {
    edit.margin(egui::Margin::symmetric(9.0, 6.0))
}

fn ai_purpose_label(purpose: &str) -> &'static str {
    match purpose {
        "choice" => "自动答题",
        "mysql" => "MySQL 解析",
        "test" => "连接测试",
        "chat" => "AI 调用",
        _ => "其他",
    }
}

impl TtlxApp {
    fn render_ai_light(&mut self, ui: &mut egui::Ui) {
        egui::ScrollArea::vertical()
            .id_source("ai_scroll_light")
            .auto_shrink([false, false])
            .show(ui, |ui| {
                self.render_ai_inner_light(ui);
            });
    }

    fn render_ai_inner_light(&mut self, ui: &mut egui::Ui) {
        let stats = self.ai_stats.clone();
        let live = self.ai_live.clone();
        let calls = self.ai_calls.clone();
        let detail = self.ai_call_detail.clone();
        let selected = self.ai_selected_call.clone();
        let ai_cfg = self.ai_config.clone();

        // ---------------- top bar ----------------
        l_card(18.0).show(ui, |ui| {
            ui.set_min_width(ui.available_width());
            ui.horizontal(|ui| {
                let active = ai_cfg.sites.iter().find(|s| s.id == ai_cfg.active_site);
                match active {
                    Some(site) => {
                        let key_ok = site.keys.iter().find(|k| k.id == site.active_key).or_else(|| site.keys.first()).map(|k| k.api_key_set).unwrap_or(false);
                        ui.label(RichText::new("当前 AI 站点").size(12.4).color(MUTED));
                        ui.label(RichText::new(format!("{} · {}", site.name, if site.default_model.is_empty() { "未选择模型" } else { &site.default_model })).size(14.0).strong().color(TEXT));
                        chip(ui, if key_ok { "Key 已配置" } else { "缺少 Key" }, if key_ok { GREEN } else { AMBER });
                        chip(ui, if site.stream { "流式思考" } else { "非流式" }, if site.stream { CYAN } else { MUTED });
                    }
                    None => {
                        ui.label(RichText::new("尚未配置 AI 站点").size(13.0).color(AMBER));
                    }
                }
                ui.with_layout(Layout::right_to_left(Align::Center), |ui| {
                    if l_secondary_btn(ui, "刷新", 70.0).clicked() {
                        self.request_ai();
                    }
                    if l_outline_accent_btn(ui, if self.testing_ai { "测试中…" } else { "测试当前站点" }, 126.0).clicked() {
                        self.ai_test_site_id = ai_cfg.active_site.clone();
                        self.test_ai();
                    }
                });
            });
            ui.add_space(4.0);
            ui.label(RichText::new("AI 只用于自动答题与 MySQL 解析，不提供聊天。每次调用的思考过程、耗时与 token 用量都记录在本机 SQLite，可随时查看或清空。").size(12.0).color(FAINT));
        });
        ui.add_space(12.0);

        // ---------------- summary cards ----------------
        l_columns(ui, 4, |cols| {
            l_stat_card(&mut cols[0], "累计调用", &stats.calls.to_string(), &format!("成功 {} · 失败 {} · 今日 {}", stats.ok, stats.errors, stats.today_calls), ACCENT);
            l_stat_card(&mut cols[1], "累计 Token", &fmt_tokens(stats.total_tokens), &format!("输入 {} · 输出 {}", fmt_tokens(stats.prompt_tokens), fmt_tokens(stats.completion_tokens)), CYAN);
            l_stat_card(&mut cols[2], "平均耗时", &fmt_ms(stats.avg_latency_ms), &format!("累计 {} · 思考 {} tokens", fmt_ms(stats.latency_ms), fmt_tokens(stats.reasoning_tokens)), VIOLET);
            l_stat_card(&mut cols[3], "估算费用", &fmt_cost(stats.cost), &if stats.cost > 0.0 { format!("今日 {} · 按站点单价", fmt_cost(stats.today_cost)) } else { "未填写模型单价时不估算".into() }, AMBER);
        });
        ui.add_space(12.0);

        // ---------------- live / latest call ----------------
        l_card(18.0).show(ui, |ui| {
            ui.set_min_width(ui.available_width());
            let is_streaming = live.as_ref().map(|l| l.status == "streaming").unwrap_or(false);
            ui.horizontal(|ui| {
                ui.label(RichText::new(if is_streaming { "实时思考日志" } else { "最近一次 AI 调用" }).size(16.0).strong().color(TEXT));
                if let Some(l) = &live {
                    chip(ui, ai_purpose_label(&l.purpose), ai_purpose_color(&l.purpose));
                    if is_streaming {
                        chip(ui, "● 正在生成", CYAN);
                    } else if l.status == "ok" {
                        chip(ui, "● 完成", GREEN);
                    } else if l.status == "error" {
                        chip(ui, "● 失败", RED);
                    }
                }
                ui.with_layout(Layout::right_to_left(Align::Center), |ui| {
                    if !is_streaming && !self.ai_calls.is_empty() && l_secondary_btn(ui, "查看全部历史", 104.0).clicked() {
                        self.ai_selected_call = calls.first().map(|c| c.call_id.clone());
                    }
                });
            });
            ui.add_space(6.0);
            match &live {
                None => {
                    tinted_frame(Color32::from_rgb(247, 248, 251), BORDER).show(ui, |ui| {
                        ui.set_min_width(ui.available_width());
                        ui.label(RichText::new("还没有 AI 调用。启动「智能答题」或 MySQL AI 解析后，这里会实时显示模型的思考过程、回答内容、耗时与 token 用量。").size(12.6).color(MUTED));
                    });
                }
                Some(l) => {
                    let elapsed = l.started.map(|s| s.elapsed().as_millis() as u64).unwrap_or(l.latency_ms);
                    let shown_ms = if l.status == "streaming" { elapsed } else { l.latency_ms };
                    ui.horizontal_wrapped(|ui| {
                        ui.label(RichText::new(format!("{} · {}", if l.site_name.is_empty() { "默认站点" } else { &l.site_name }, if l.model.is_empty() { "—" } else { &l.model })).size(12.6).strong().color(TEXT_SOFT));
                        ui.label(RichText::new(format!("耗时 {}", fmt_ms(shown_ms))).size(12.4).color(MUTED));
                        if let Some(ft) = l.first_token_ms {
                            ui.label(RichText::new(format!("首 token {}", fmt_ms(ft))).size(12.4).color(MUTED));
                        }
                        if l.total_tokens > 0 {
                            let est = if l.usage_estimated { "（估算）" } else { "" };
                            ui.label(RichText::new(format!("token {}{}（输入 {} / 输出 {} / 思考 {}）", l.total_tokens, est, l.prompt_tokens, l.completion_tokens, l.reasoning_tokens)).size(12.4).color(MUTED));
                        }
                        if l.cost > 0.0 {
                            ui.label(RichText::new(format!("费用 ≈ {}", fmt_cost(l.cost))).size(12.4).color(AMBER));
                        }
                    });
                    if !l.preview.is_empty() {
                        ui.add_space(4.0);
                        ui.label(RichText::new(format!("题目：{}", truncate_chars(&l.preview, 120))).size(12.0).color(FAINT));
                    }
                    ui.add_space(8.0);
                    // Reasoning block
                    ui.horizontal(|ui| {
                        ui.label(RichText::new("思考过程").size(12.8).strong().color(VIOLET));
                        ui.label(RichText::new(if l.reasoning.is_empty() { "模型尚未返回思考内容（非推理模型不会输出）" } else { "模型返回的 reasoning_content，实时流式显示" }).size(11.6).color(FAINT));
                    });
                    ui.add_space(3.0);
                    egui::Frame::none()
                        .fill(VIOLET_SOFT)
                        .rounding(egui::Rounding::same(9.0))
                        .inner_margin(egui::Margin::same(10.0))
                        .stroke(Stroke::new(1.0_f32, VIOLET_SOFT_BORDER))
                        .show(ui, |ui| {
                            ui.set_min_width(ui.available_width());
                            let mut text = l.reasoning.clone();
                            if text.is_empty() && l.status == "streaming" { text = "等待模型开始思考…".into(); }
                            egui::ScrollArea::vertical().id_source("ai_live_reasoning").max_height(150.0).stick_to_bottom(true).show(ui, |ui| {
                                ui.add(egui::Label::new(RichText::new(if text.is_empty() { "（无思考内容）" } else { &text }).size(12.4).color(TEXT_SOFT)).wrap());
                            });
                        });
                    ui.add_space(8.0);
                    ui.horizontal(|ui| {
                        ui.label(RichText::new("回答内容").size(12.8).strong().color(GREEN));
                        if l.status == "error" {
                            ui.label(RichText::new("调用失败").size(11.6).color(RED));
                        } else {
                            ui.label(RichText::new("最终输出（自动答题为 JSON，MySQL 解析为方案 JSON）").size(11.6).color(FAINT));
                        }
                    });
                    ui.add_space(3.0);
                    egui::Frame::none()
                        .fill(Color32::from_rgb(247, 250, 248))
                        .rounding(egui::Rounding::same(9.0))
                        .inner_margin(egui::Margin::same(10.0))
                        .stroke(Stroke::new(1.0_f32, GREEN_SOFT_BORDER))
                        .show(ui, |ui| {
                            ui.set_min_width(ui.available_width());
                            if l.status == "error" && !l.error.is_empty() {
                                ui.add(egui::Label::new(RichText::new(format!("错误：{}", l.error)).size(12.4).color(RED)).wrap());
                            } else {
                                let mut text = l.content.clone();
                                if text.is_empty() && l.status == "streaming" { text = "等待模型生成回答…".into(); }
                                egui::ScrollArea::vertical().id_source("ai_live_content").max_height(130.0).stick_to_bottom(true).show(ui, |ui| {
                                    ui.add(egui::Label::new(RichText::new(if text.is_empty() { "（尚无输出）" } else { &text }).size(12.4).color(TEXT_SOFT)).wrap());
                                });
                            }
                        });
                }
            }
        });
        ui.add_space(12.0);

        // ---------------- site / key / model management ----------------
        self.render_ai_manage(ui, &ai_cfg);
        ui.add_space(12.0);

        // ---------------- history ----------------
        self.render_ai_history(ui, &calls, &detail, &selected);
        ui.add_space(10.0);
    }

    fn render_ai_manage(&mut self, ui: &mut egui::Ui, ai_cfg: &AiConfig) {
        l_card(18.0).show(ui, |ui| {
            ui.set_min_width(ui.available_width());
            ui.horizontal(|ui| {
                ui.label(RichText::new("AI 站点 / Key / 模型管理").size(16.0).strong().color(TEXT));
                chip(ui, &format!("{} 个站点", ai_cfg.sites.len()), ACCENT);
                ui.with_layout(Layout::right_to_left(Align::Center), |ui| {
                    if l_outline_accent_btn(ui, "＋ 新建站点", 104.0).clicked() {
                        self.ai_creating_site = true;
                        self.ai_site_sel.clear();
                        self.ai_site_loaded.clear();
                        self.ai_site_name = "新站点".into();
                        self.ai_site_provider = "custom".into();
                        self.ai_site_base_url = "https://".into();
                        self.ai_site_temperature = 0.1;
                        self.ai_site_timeout = 60.0;
                        self.ai_site_stream = true;
                        self.ai_models_fetched.clear();
                        self.ai_models_fetch_msg.clear();
                        self.ai_manage_msg.clear();
                    }
                });
            });
            ui.add_space(8.0);

            // Site chips
            ui.horizontal_wrapped(|ui| {
                for site in &ai_cfg.sites {
                    let selected = self.ai_site_sel == site.id;
                    let is_active = ai_cfg.active_site == site.id;
                    let label = if is_active { format!("● {}", site.name) } else { site.name.clone() };
                    let btn = egui::Button::new(RichText::new(label).size(12.8).color(if selected { ACCENT_LIGHT } else { TEXT_SOFT }))
                        .fill(if selected { ACCENT_SOFT } else { Color32::WHITE })
                        .stroke(Stroke::new(1.0_f32, if selected { ACCENT } else { BORDER_STRONG }))
                        .rounding(egui::Rounding::same(8.0))
                        .min_size(egui::vec2(96.0, 32.0));
                    if ui.add(btn).clicked() {
                        self.ai_creating_site = false;
                        self.ai_site_sel = site.id.clone();
                        self.populate_site_form(true);
                        self.ai_manage_msg.clear();
                    }
                }
            });
            ui.add_space(8.0);

            if self.ai_creating_site {
                tinted_frame(BLUE_SOFT, BLUE_SOFT_BORDER).show(ui, |ui| {
                    ui.set_min_width(ui.available_width());
                    ui.label(RichText::new("新建站点").size(13.0).strong().color(ACCENT_LIGHT));
                    ui.label(RichText::new("填写站点信息并保存后，再添加 API Key 与模型。").size(11.8).color(TEXT_SOFT));
                });
                ui.add_space(6.0);
            }

            // Selected site editor
            let editing_existing = !self.ai_creating_site && ai_cfg.sites.iter().any(|s| s.id == self.ai_site_sel);
            if self.ai_creating_site || editing_existing {
                let selected_site = ai_cfg.sites.iter().find(|s| s.id == self.ai_site_sel).cloned();
                let is_active_site = selected_site.as_ref().map(|s| s.id == ai_cfg.active_site).unwrap_or(false);
                egui::Grid::new("ai_site_edit_grid").num_columns(2).spacing([14.0, 9.0]).show(ui, |ui| {
                    ui.label(RichText::new("站点名称").size(12.6).color(MUTED));
                    ui.add(ai_edit_style(egui::TextEdit::singleline(&mut self.ai_site_name)).hint_text("例如 DeepSeek 官方 / 备用中转").desired_width(360.0));
                    ui.end_row();
                    ui.label(RichText::new("服务商").size(12.6).color(MUTED));
                    egui::ComboBox::from_id_source("ai_site_provider_cb")
                        .selected_text(RichText::new(ai_provider_label(&self.ai_site_provider)).color(TEXT))
                        .width(220.0)
                        .show_ui(ui, |ui| {
                            ui.selectable_value(&mut self.ai_site_provider, "deepseek".to_string(), "DeepSeek");
                            ui.selectable_value(&mut self.ai_site_provider, "openai".to_string(), "OpenAI");
                            ui.selectable_value(&mut self.ai_site_provider, "ollama".to_string(), "Ollama 本地");
                            ui.selectable_value(&mut self.ai_site_provider, "custom".to_string(), "OpenAI 兼容 / 自定义");
                        });
                    ui.end_row();
                    ui.label(RichText::new("接口地址").size(12.6).color(MUTED));
                    ui.add(ai_edit_style(egui::TextEdit::singleline(&mut self.ai_site_base_url)).hint_text("https://api.deepseek.com/v1").desired_width(430.0));
                    ui.end_row();
                    ui.label(RichText::new("温度 / 超时").size(12.6).color(MUTED));
                    ui.horizontal(|ui| {
                        ui.add(egui::DragValue::new(&mut self.ai_site_temperature).range(0.0..=2.0).speed(0.05));
                        ui.label(RichText::new("温度").size(11.6).color(FAINT));
                        ui.add_space(8.0);
                        ui.add(egui::DragValue::new(&mut self.ai_site_timeout).range(5.0..=600.0).speed(1.0));
                        ui.label(RichText::new("秒").size(11.6).color(FAINT));
                        ui.add_space(10.0);
                        l_checkbox(ui, &mut self.ai_site_stream, "流式输出（显示思考过程）");
                    });
                    ui.end_row();
                });
                ui.add_space(8.0);
                ui.horizontal(|ui| {
                    if l_primary_btn(ui, if self.ai_creating_site { "保存新站点" } else { "保存站点设置" }, ACCENT, 124.0).clicked() {
                        let mut site = json!({
                            "name": self.ai_site_name.trim(),
                            "provider": self.ai_site_provider,
                            "base_url": self.ai_site_base_url.trim(),
                            "temperature": self.ai_site_temperature,
                            "timeout": self.ai_site_timeout,
                            "stream": self.ai_site_stream,
                        });
                        if !self.ai_creating_site {
                            site["id"] = json!(self.ai_site_sel);
                        }
                        self.ai_manage_msg.clear();
                        self.send("ai_site_save", json!({"site": site}), Pending::AiSiteSave);
                    }
                    if !self.ai_creating_site {
                        if is_active_site {
                            chip(ui, "当前启用站点", GREEN);
                        } else if l_secondary_btn(ui, "设为当前站点", 112.0).clicked() {
                            self.send("ai_site_activate", json!({"site_id": self.ai_site_sel}), Pending::AiSiteActivate);
                        }
                        if l_secondary_btn(ui, "测试连接", 86.0).clicked() {
                            self.ai_test_site_id = self.ai_site_sel.clone();
                            self.test_ai();
                        }
                        if ai_cfg.sites.len() > 1 {
                            if self.ai_confirm_delete_site.as_deref() == Some(self.ai_site_sel.as_str()) {
                                if l_danger_btn(ui, "确认删除", 88.0).clicked() {
                                    self.send("ai_site_delete", json!({"site_id": self.ai_site_sel}), Pending::AiSiteDelete);
                                }
                                if l_secondary_btn(ui, "取消", 60.0).clicked() {
                                    self.ai_confirm_delete_site = None;
                                }
                            } else if l_secondary_btn(ui, "删除站点", 86.0).clicked() {
                                self.ai_confirm_delete_site = Some(self.ai_site_sel.clone());
                            }
                        }
                    } else if l_secondary_btn(ui, "取消新建", 86.0).clicked() {
                        self.ai_creating_site = false;
                        self.ai_site_sel = ai_cfg.active_site.clone();
                        self.ai_site_loaded.clear();
                        self.populate_site_form(true);
                    }
                });
                ui.add_space(10.0);
                if let Some(result) = &self.ai_test.clone() {
                    if self.ai_test_site_id == self.ai_site_sel || self.ai_test_site_id == ai_cfg.active_site {
                        if result["ok"].as_bool().unwrap_or(false) {
                            tinted_frame(GREEN_SOFT, GREEN_SOFT_BORDER).show(ui, |ui| {
                                ui.set_min_width(ui.available_width());
                                ui.label(RichText::new(format!("连接成功 · {} · {} ms · {} tokens · 首 token {} · 回复：{}", result["model"].as_str().unwrap_or(""), result["latency_ms"], result["total_tokens"].as_u64().unwrap_or(0), result["first_token_ms"].as_u64().map(fmt_ms).unwrap_or_else(|| "—".into()), result["reply"].as_str().unwrap_or(""))).size(12.2).color(GREEN));
                            });
                        } else {
                            tinted_frame(RED_SOFT, RED_SOFT_BORDER).show(ui, |ui| {
                                ui.set_min_width(ui.available_width());
                                ui.label(RichText::new(format!("连接失败：{}", result["error"].as_str().unwrap_or("未知错误"))).size(12.2).color(RED));
                            });
                        }
                        ui.add_space(6.0);
                    }
                }

                if let Some(site) = &selected_site {
                    ui.separator();
                    ui.add_space(8.0);
                    l_columns(ui, 2, |cols| {
                        // ---- keys column ----
                        ui_heading(&mut cols[0], "API Key", &format!("{} 个 · 仅保存在本机", site.keys.len()), CYAN);
                        for k in &site.keys {
                            let active_key = site.active_key == k.id || (site.active_key.is_empty() && site.keys.first().map(|x| x.id == k.id).unwrap_or(false));
                            egui::Frame::none().fill(if active_key { CYAN_SOFT } else { Color32::from_rgb(250, 251, 253) })
                                .rounding(egui::Rounding::same(9.0))
                                .inner_margin(egui::Margin::symmetric(10.0, 7.0))
                                .stroke(Stroke::new(1.0_f32, if active_key { CYAN_SOFT_BORDER } else { BORDER }))
                                .show(&mut cols[0], |ui| {
                                    ui.set_min_width(ui.available_width());
                                    ui.horizontal(|ui| {
                                        ui.vertical(|ui| {
                                            ui.label(RichText::new(&k.name).size(12.8).strong().color(TEXT));
                                            ui.label(RichText::new(if k.api_key_set { format!("已保存 {}", k.api_key_hint) } else { "未设置密钥".into() }).size(11.2).color(if k.api_key_set { MUTED } else { AMBER }));
                                        });
                                        ui.with_layout(Layout::right_to_left(Align::Center), |ui| {
                                            if site.keys.len() > 1 {
                                                if small_action(ui, "删除", true).clicked() {
                                                    self.send("ai_key_delete", json!({"site_id": site.id, "key_id": k.id}), Pending::AiKeyDelete);
                                                }
                                            }
                                            if active_key {
                                                chip(ui, "使用中", GREEN);
                                            } else if small_action(ui, "启用", true).clicked() {
                                                self.send("ai_key_activate", json!({"site_id": site.id, "key_id": k.id}), Pending::AiKeyActivate);
                                            }
                                        });
                                    });
                                });
                            cols[0].add_space(5.0);
                        }
                        cols[0].add_space(3.0);
                        cols[0].horizontal(|ui| {
                            ui.add(ai_edit_style(egui::TextEdit::singleline(&mut self.ai_new_key_name)).hint_text("Key 名称").desired_width(92.0));
                            ui.add(ai_edit_style(egui::TextEdit::singleline(&mut self.ai_new_key_value)).password(true).hint_text("sk-… 新 API Key").desired_width(170.0));
                            if l_secondary_btn(ui, "添加 Key", 78.0).clicked() {
                                if self.ai_new_key_value.trim().is_empty() {
                                    self.ai_manage_msg = "API Key 不能为空".into();
                                } else {
                                    self.send("ai_key_add", json!({"site_id": site.id, "name": self.ai_new_key_name.trim(), "key": self.ai_new_key_value.trim()}), Pending::AiKeyAdd);
                                }
                            }
                        });

                        // ---- models column ----
                        ui_heading(&mut cols[1], "模型", &format!("{} 个 · 每百万 token 单价可选", site.models.len()), VIOLET);
                        cols[1].horizontal(|ui| {
                            if l_outline_accent_btn(ui, if self.ai_models_fetching { "获取中…" } else { "获取模型列表" }, 114.0).clicked() {
                                self.ai_models_fetching = true;
                                self.ai_models_fetch_msg.clear();
                                self.send("ai_models_fetch", json!({"site_id": site.id}), Pending::AiModelsFetch);
                            }
                            ui.label(RichText::new("GET /models（自动兼容 Ollama）").size(11.2).color(FAINT));
                        });
                        if !self.ai_models_fetch_msg.is_empty() {
                            cols[1].add_space(4.0);
                            cols[1].label(RichText::new(&self.ai_models_fetch_msg).size(11.8).color(CYAN));
                        }
                        cols[1].add_space(6.0);
                        egui::ScrollArea::vertical().id_source("ai_models_scroll").max_height(190.0).show(&mut cols[1], |ui| {
                            if site.models.is_empty() {
                                ui.label(RichText::new("还没有模型。点击「获取模型列表」或手动添加。").size(12.0).color(MUTED));
                            }
                            for m in &site.models {
                                let active_model = site.default_model == m.id;
                                egui::Frame::none().fill(if active_model { VIOLET_SOFT } else { Color32::from_rgb(250, 251, 253) })
                                    .rounding(egui::Rounding::same(9.0))
                                    .inner_margin(egui::Margin::symmetric(10.0, 6.0))
                                    .stroke(Stroke::new(1.0_f32, if active_model { VIOLET_SOFT_BORDER } else { BORDER }))
                                    .show(ui, |ui| {
                                        ui.set_min_width(ui.available_width());
                                        ui.horizontal(|ui| {
                                            ui.vertical(|ui| {
                                                ui.label(RichText::new(&m.id).size(12.6).strong().color(TEXT));
                                                let price = if m.price_in > 0.0 || m.price_out > 0.0 { format!("输入 {} / 输出 {} / 百万 token", m.price_in, m.price_out) } else { "未设置单价".into() };
                                                ui.label(RichText::new(price).size(11.0).color(FAINT));
                                            });
                                            ui.with_layout(Layout::right_to_left(Align::Center), |ui| {
                                                if small_action(ui, "删除", true).clicked() {
                                                    self.send("ai_model_delete", json!({"site_id": site.id, "model_id": m.id}), Pending::AiModelDelete);
                                                }
                                                if active_model {
                                                    chip(ui, "默认", GREEN);
                                                } else if small_action(ui, "设为默认", true).clicked() {
                                                    self.send("ai_model_activate", json!({"site_id": site.id, "model_id": m.id}), Pending::AiModelActivate);
                                                }
                                            });
                                        });
                                    });
                                ui.add_space(4.0);
                            }
                        });
                        cols[1].add_space(5.0);
                        cols[1].horizontal_wrapped(|ui| {
                            ui.add(ai_edit_style(egui::TextEdit::singleline(&mut self.ai_new_model_id)).hint_text("模型 ID，如 deepseek-chat").desired_width(150.0));
                            ui.add(ai_edit_style(egui::TextEdit::singleline(&mut self.ai_new_model_price_in)).hint_text("输入单价").desired_width(68.0));
                            ui.add(ai_edit_style(egui::TextEdit::singleline(&mut self.ai_new_model_price_out)).hint_text("输出单价").desired_width(68.0));
                            if l_secondary_btn(ui, "添加 / 更新", 86.0).clicked() {
                                if self.ai_new_model_id.trim().is_empty() {
                                    self.ai_manage_msg = "模型 ID 不能为空".into();
                                } else {
                                    let pin: f64 = self.ai_new_model_price_in.trim().parse().unwrap_or(0.0);
                                    let pout: f64 = self.ai_new_model_price_out.trim().parse().unwrap_or(0.0);
                                    self.send("ai_model_add", json!({"site_id": site.id, "model_id": self.ai_new_model_id.trim(), "name": self.ai_new_model_name.trim(), "price_in": pin, "price_out": pout}), Pending::AiModelAdd);
                                }
                            }
                        });
                        cols[1].add_space(3.0);
                        cols[1].label(RichText::new("单价为「每百万 token」，填写后调用记录会自动估算费用；留空 / 0 表示不估算。").size(11.0).color(FAINT));
                    });
                }
            } else {
                ui.label(RichText::new("请选择上方站点进行编辑，或点击「新建站点」。").size(12.4).color(MUTED));
            }
            if !self.ai_manage_msg.is_empty() {
                ui.add_space(6.0);
                ui.label(RichText::new(&self.ai_manage_msg).size(12.0).color(ACCENT_LIGHT));
            }
        });
    }

    fn render_ai_history(&mut self, ui: &mut egui::Ui, calls: &[AiCallRecord], detail: &Option<AiCallRecord>, selected: &Option<String>) {
        l_card(18.0).show(ui, |ui| {
            ui.set_min_width(ui.available_width());
            ui.horizontal(|ui| {
                ui.label(RichText::new("调用历史").size(16.0).strong().color(TEXT));
                chip(ui, &format!("{} 条", self.ai_calls_total), MUTED);
                ui.with_layout(Layout::right_to_left(Align::Center), |ui| {
                    if self.ai_clear_confirm {
                        if l_danger_btn(ui, "确认清空", 86.0).clicked() {
                            self.send("ai_calls_clear", json!({}), Pending::AiCallsClear);
                        }
                        if l_secondary_btn(ui, "取消", 58.0).clicked() {
                            self.ai_clear_confirm = false;
                        }
                    } else if l_secondary_btn(ui, "清空历史", 84.0).clicked() {
                        self.ai_clear_confirm = true;
                    }
                    if l_secondary_btn(ui, "刷新", 62.0).clicked() {
                        self.refresh_ai_calls();
                    }
                });
            });
            ui.add_space(6.0);
            ui.horizontal_wrapped(|ui| {
                for (key, label) in [("all", "全部"), ("choice", "自动答题"), ("mysql", "MySQL 解析"), ("test", "连接测试")] {
                    let on = self.ai_purpose_filter == key;
                    if ui.add(egui::Button::new(RichText::new(label).size(12.0).color(if on { ACCENT_LIGHT } else { TEXT_SOFT })).fill(if on { ACCENT_SOFT } else { Color32::WHITE }).stroke(Stroke::new(1.0_f32, if on { ACCENT } else { BORDER })).rounding(egui::Rounding::same(7.0)).min_size(egui::vec2(70.0, 28.0))).clicked() {
                        self.ai_purpose_filter = key.to_string();
                        self.ai_calls_loading = true;
                        let purpose = if key == "all" { String::new() } else { key.to_string() };
                        self.send("ai_calls", json!({"limit": 80, "offset": 0, "purpose": purpose}), Pending::AiCalls);
                    }
                }
                if self.ai_calls_loading {
                    ui.label(RichText::new("正在刷新…").size(11.5).color(FAINT));
                }
            });
            ui.add_space(8.0);

            if calls.is_empty() {
                ui.label(RichText::new("暂无调用记录。每次 AI 自动答题、MySQL 解析与连接测试都会保存在这里。").size(12.6).color(MUTED));
                return;
            }

            // list rows
            egui::ScrollArea::vertical().id_source("ai_history_scroll").max_height(260.0).show(ui, |ui| {
                for c in calls {
                    let is_sel = selected.as_deref() == Some(c.call_id.as_str());
                    let row_resp = egui::Frame::none()
                        .fill(if is_sel { ACCENT_SOFT } else { Color32::from_rgb(250, 251, 253) })
                        .rounding(egui::Rounding::same(9.0))
                        .inner_margin(egui::Margin::symmetric(10.0, 7.0))
                        .stroke(Stroke::new(1.0_f32, if is_sel { Color32::from_rgb(190, 204, 255) } else { BORDER }))
                        .show(ui, |ui| {
                            ui.set_min_width(ui.available_width());
                            ui.horizontal_wrapped(|ui| {
                                let ok = c.status == "ok";
                                let (dot, _) = ui.allocate_exact_size(egui::vec2(9.0, 9.0), Sense::hover());
                                ui.painter().circle_filled(dot.center(), 4.0, if ok { GREEN } else { RED });
                                ui.label(RichText::new(ai_clock(&c.started_at)).size(11.8).color(MUTED));
                                chip(ui, ai_purpose_label(&c.purpose), ai_purpose_color(&c.purpose));
                                ui.label(RichText::new(if c.model.is_empty() { "—" } else { &c.model }).size(12.4).strong().color(TEXT));
                                ui.label(RichText::new(format!("{} · {}", if c.site_name.is_empty() { "默认站点" } else { &c.site_name }, fmt_ms(c.latency_ms))).size(11.8).color(MUTED));
                                ui.label(RichText::new(format!("{} tokens", c.total_tokens)).size(11.8).color(CYAN));
                                if c.reasoning_chars > 0 {
                                    ui.label(RichText::new(format!("思考 {} 字", c.reasoning_chars)).size(11.8).color(VIOLET));
                                }
                                if c.cost > 0.0 {
                                    ui.label(RichText::new(format!("≈{}", fmt_cost(c.cost))).size(11.8).color(AMBER));
                                }
                                if !ok {
                                    ui.label(RichText::new(truncate_chars(&c.error, 36)).size(11.6).color(RED));
                                }
                            });
                        }).response;
                    let row_resp = row_resp.interact(Sense::click()).on_hover_cursor(egui::CursorIcon::PointingHand);
                    if row_resp.clicked() {
                        self.ai_selected_call = Some(c.call_id.clone());
                        self.ai_call_detail = None;
                        self.ai_detail_loading = true;
                        self.send("ai_call_detail", json!({"call_id": c.call_id}), Pending::AiCallDetail);
                    }
                    ui.add_space(4.0);
                }
            });

            // detail
            if self.ai_detail_loading {
                ui.add_space(6.0);
                ui.label(RichText::new("正在加载调用详情…").size(12.0).color(MUTED));
            } else if let Some(d) = detail {
                ui.add_space(8.0);
                ui.separator();
                ui.add_space(8.0);
                ui.horizontal(|ui| {
                    ui.label(RichText::new("调用详情").size(13.4).strong().color(TEXT));
                    ui.label(RichText::new(format!("{} · {} · {}", d.call_id, if d.site_name.is_empty() { "默认站点" } else { &d.site_name }, d.model)).size(11.6).color(FAINT));
                    ui.with_layout(Layout::right_to_left(Align::Center), |ui| {
                        if d.reasoning_text.is_empty() && d.content_text.is_empty() {
                            chip(ui, "无正文", FAINT);
                        }
                    });
                });
                ui.add_space(4.0);
                ui.horizontal_wrapped(|ui| {
                    ui.label(RichText::new(format!("开始 {} · 耗时 {} · 首 token {}", ai_clock(&d.started_at), fmt_ms(d.latency_ms), d.first_token_ms.map(fmt_ms).unwrap_or_else(|| "—".into()))).size(11.8).color(MUTED));
                    ui.label(RichText::new(format!("token：输入 {} / 输出 {} / 思考 {} / 合计 {}{}", d.prompt_tokens, d.completion_tokens, d.reasoning_tokens, d.total_tokens, if d.usage_estimated { "（估算）" } else { "" })).size(11.8).color(MUTED));
                    if d.cost > 0.0 {
                        ui.label(RichText::new(format!("估算费用 {}", fmt_cost(d.cost))).size(11.8).color(AMBER));
                    }
                });
                if !d.request_preview.is_empty() {
                    ui.add_space(3.0);
                    ui.label(RichText::new(format!("题目 / 请求：{}", truncate_chars(&d.request_preview, 160))).size(11.8).color(TEXT_SOFT));
                }
                if !d.error.is_empty() {
                    ui.add_space(4.0);
                    ui.label(RichText::new(format!("错误：{}", d.error)).size(12.0).color(RED));
                }
                ui.add_space(6.0);
                l_columns(ui, 2, |cols| {
                    cols[0].label(RichText::new("思考过程").size(12.4).strong().color(VIOLET));
                    cols[0].add_space(3.0);
                    egui::Frame::none().fill(VIOLET_SOFT).rounding(egui::Rounding::same(9.0)).inner_margin(egui::Margin::same(10.0)).stroke(Stroke::new(1.0_f32, VIOLET_SOFT_BORDER)).show(&mut cols[0], |ui| {
                        ui.set_min_width(ui.available_width());
                        egui::ScrollArea::vertical().id_source("ai_detail_reasoning").max_height(210.0).show(ui, |ui| {
                            ui.add(egui::Label::new(RichText::new(if d.reasoning_text.is_empty() { "（本次调用没有保存思考内容）" } else { &d.reasoning_text }).size(12.2).color(TEXT_SOFT)).wrap());
                        });
                    });
                    cols[1].label(RichText::new("回答内容").size(12.4).strong().color(GREEN));
                    cols[1].add_space(3.0);
                    egui::Frame::none().fill(Color32::from_rgb(247, 250, 248)).rounding(egui::Rounding::same(9.0)).inner_margin(egui::Margin::same(10.0)).stroke(Stroke::new(1.0_f32, GREEN_SOFT_BORDER)).show(&mut cols[1], |ui| {
                        ui.set_min_width(ui.available_width());
                        egui::ScrollArea::vertical().id_source("ai_detail_content").max_height(210.0).show(ui, |ui| {
                            ui.add(egui::Label::new(RichText::new(if d.content_text.is_empty() { "（本次调用没有保存回答内容）" } else { &d.content_text }).size(12.2).color(TEXT_SOFT)).wrap());
                        });
                    });
                });
            } else {
                ui.add_space(6.0);
                ui.label(RichText::new("点击上方任意一条调用记录，查看完整的思考过程、回答内容与 token 明细。").size(11.8).color(FAINT));
            }
        });
    }
}

fn ui_heading(ui: &mut egui::Ui, title: &str, sub: &str, color: Color32) {
    ui.horizontal(|ui| {
        ui.label(RichText::new(title).size(13.2).strong().color(color));
        ui.label(RichText::new(sub).size(11.2).color(FAINT));
    });
    ui.add_space(5.0);
}
