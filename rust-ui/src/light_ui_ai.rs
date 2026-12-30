// v1.6.0: AI monitor page. v1.7.0: rebuilt as a tabbed workspace
// (Live call / Sites & models / Call history) with a compact summary bar and
// master-detail history.  State and bridge commands are unchanged.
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
        let ai_cfg = self.ai_config.clone();
        let stats = self.ai_stats.clone();

        // ---------------- active site summary ----------------
        l_panel(16.0).show(ui, |ui| {
            ui.set_min_width(ui.available_width());
            ui.horizontal(|ui| {
                l_badge(ui, "AI", CYAN);
                let active = ai_cfg.sites.iter().find(|s| s.id == ai_cfg.active_site);
                ui.vertical(|ui| {
                    match active {
                        Some(site) => {
                            let key_ok = site.keys.iter().find(|k| k.id == site.active_key).or_else(|| site.keys.first()).map(|k| k.api_key_set).unwrap_or(false);
                            ui.horizontal_wrapped(|ui| {
                                ui.label(RichText::new(&site.name).size(15.2).strong().color(TEXT));
                                chip(ui, if site.default_model.is_empty() { "未选择模型" } else { &site.default_model }, ACCENT_LIGHT);
                                chip(ui, if key_ok { "Key 已配置" } else { "缺少 Key" }, if key_ok { GREEN } else { AMBER });
                                chip(ui, if site.stream { "流式思考" } else { "非流式" }, if site.stream { CYAN } else { MUTED });
                            });
                            ui.label(RichText::new(format!("{} · {}", ai_provider_label(&site.provider), if site.base_url.is_empty() { "未填写接口地址" } else { &site.base_url })).size(11.2).color(FAINT));
                        }
                        None => {
                            ui.label(RichText::new("尚未配置 AI 站点").size(15.2).strong().color(AMBER));
                            ui.label(RichText::new("到「站点与模型」新建站点并填写 Key、模型后即可用于自动答题与 MySQL 解析。").size(11.4).color(MUTED));
                        }
                    }
                });
                ui.with_layout(Layout::right_to_left(Align::Center), |ui| {
                    if l_outline_accent_btn(ui, if self.testing_ai { "测试中…" } else { "测试当前站点" }, 124.0).clicked() {
                        self.ai_test_site_id = ai_cfg.active_site.clone();
                        self.test_ai();
                    }
                    if l_secondary_btn(ui, "刷新", 64.0).clicked() {
                        self.request_ai();
                    }
                });
            });
        });
        ui.add_space(12.0);

        // ---------------- summary cards (not needed on the settings tab) ----------------
        if self.ai_tab != 1 {
            l_columns(ui, 4, |cols| {
                l_stat_card(&mut cols[0], "累计调用", &stats.calls.to_string(), &format!("成功 {} · 失败 {} · 今日 {}", stats.ok, stats.errors, stats.today_calls), ACCENT);
                l_stat_card(&mut cols[1], "累计 Token", &fmt_tokens(stats.total_tokens), &format!("输入 {} · 输出 {}", fmt_tokens(stats.prompt_tokens), fmt_tokens(stats.completion_tokens)), CYAN);
                l_stat_card(&mut cols[2], "平均耗时", &fmt_ms(stats.avg_latency_ms), &format!("累计 {} · 思考 {} tokens", fmt_ms(stats.latency_ms), fmt_tokens(stats.reasoning_tokens)), VIOLET);
                l_stat_card(&mut cols[3], "估算费用", &fmt_cost(stats.cost), &if stats.cost > 0.0 { format!("今日 {} · 按站点单价", fmt_cost(stats.today_cost)) } else { "未填写模型单价时不估算".into() }, AMBER);
            });
            ui.add_space(10.0);
        }

        // ---------------- section tabs ----------------
        let current = match self.ai_tab {
            1 => "manage",
            2 => "history",
            _ => "live",
        };
        ui.horizontal(|ui| {
            if let Some(v) = l_segmented(ui, "ai_page_tabs", &[("live", "实时调用"), ("manage", "站点与模型"), ("history", "调用历史")], current) {
                self.ai_tab = match v.as_str() {
                    "manage" => 1,
                    "history" => 2,
                    _ => 0,
                };
            }
            ui.with_layout(Layout::right_to_left(Align::Center), |ui| {
                ui.label(RichText::new("AI 只用于自动答题与 MySQL 解析 · 调用记录仅保存在本机").size(11.2).color(FAINT));
            });
        });
        ui.add_space(10.0);

        match self.ai_tab {
            1 => {
                egui::ScrollArea::vertical().id_source("ai_manage_scroll").auto_shrink([false, false]).show(ui, |ui| {
                    self.render_ai_manage(ui, &ai_cfg);
                });
            }
            2 => {
                let calls = self.ai_calls.clone();
                let detail = self.ai_call_detail.clone();
                let selected = self.ai_selected_call.clone();
                self.render_ai_history(ui, &calls, &detail, &selected);
            }
            _ => {
                let live = self.ai_live.clone();
                self.render_ai_live_tab(ui, &live);
            }
        }
    }

    /// Tab 1: live streaming reasoning + answer, side by side, filling the window.
    fn render_ai_live_tab(&mut self, ui: &mut egui::Ui, live: &Option<AiLive>) {
        let body_h = (ui.available_height() - 2.0).max(180.0);
        l_panel(16.0).show(ui, |ui| {
            ui.set_min_width(ui.available_width());
            ui.set_min_height((body_h - 32.0).max(120.0));
            let is_streaming = live.as_ref().map(|l| l.status == "streaming").unwrap_or(false);
            ui.horizontal(|ui| {
                ui.label(RichText::new(if is_streaming { "实时思考日志" } else { "最近一次 AI 调用" }).size(15.2).strong().color(TEXT));
                if let Some(l) = live {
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
                    if live.is_some() && !self.ai_calls.is_empty() && l_secondary_btn(ui, "查看全部历史", 104.0).clicked() {
                        self.ai_tab = 2;
                        self.ai_selected_call = self.ai_calls.first().map(|c| c.call_id.clone());
                    }
                });
            });
            ui.add_space(10.0);

            match live {
                None => {
                    l_empty_state(ui, "AI", "还没有 AI 调用记录", "启动「智能答题」或 MySQL AI 解析后，这里会实时显示模型的思考过程、最终回答、耗时与 token 用量。", CYAN);
                    ui.add_space(8.0);
                    ui.horizontal(|ui| {
                        if l_secondary_btn(ui, "去智能答题", 104.0).clicked() {
                            self.tab = Tab::Smart;
                        }
                        if l_secondary_btn(ui, "去 MySQL 实操", 110.0).clicked() {
                            self.tab = Tab::Mysql;
                        }
                    });
                }
                Some(l) => {
                    let elapsed = l.started.map(|s| s.elapsed().as_millis() as u64).unwrap_or(l.latency_ms);
                    let shown_ms = if l.status == "streaming" { elapsed } else { l.latency_ms };
                    l_inset().show(ui, |ui| {
                        ui.set_min_width(ui.available_width());
                        ui.horizontal_wrapped(|ui| {
                            ui.label(RichText::new(format!("{} · {}", if l.site_name.is_empty() { "默认站点" } else { &l.site_name }, if l.model.is_empty() { "—" } else { &l.model })).size(12.4).strong().color(TEXT_SOFT));
                            ui.label(RichText::new(format!("耗时 {}", fmt_ms(shown_ms))).size(12.0).color(MUTED));
                            if let Some(ft) = l.first_token_ms {
                                ui.label(RichText::new(format!("首 token {}", fmt_ms(ft))).size(12.0).color(MUTED));
                            }
                            if l.total_tokens > 0 {
                                let est = if l.usage_estimated { "（估算）" } else { "" };
                                ui.label(RichText::new(format!("token {}{} · 输入 {} / 输出 {} / 思考 {}", l.total_tokens, est, l.prompt_tokens, l.completion_tokens, l.reasoning_tokens)).size(12.0).color(MUTED));
                            }
                            if l.cost > 0.0 {
                                ui.label(RichText::new(format!("费用 ≈ {}", fmt_cost(l.cost))).size(12.0).color(AMBER));
                            }
                        });
                        if !l.preview.is_empty() {
                            ui.add_space(2.0);
                            ui.label(RichText::new(format!("题目：{}", truncate_chars(&l.preview, 120))).size(11.4).color(FAINT));
                        }
                    });
                    ui.add_space(10.0);

                    let content_h = (ui.available_height() - 8.0).max(140.0);
                    let block_h = (content_h - 48.0).max(80.0);

                    let reasoning_text = {
                        let mut t = l.reasoning.clone();
                        if t.is_empty() && l.status == "streaming" {
                            t = "等待模型开始思考…".into();
                        }
                        if t.is_empty() {
                            t = "模型尚未返回思考内容（非推理模型不会输出 reasoning_content）".into();
                        }
                        t
                    };
                    let answer_text = if l.status == "error" && !l.error.is_empty() {
                        format!("错误：{}", l.error)
                    } else {
                        let mut t = l.content.clone();
                        if t.is_empty() && l.status == "streaming" {
                            t = "等待模型生成回答…".into();
                        }
                        if t.is_empty() {
                            t = "（尚无输出）".into();
                        }
                        t
                    };

                    l_columns(ui, 2, |cols| {
                        l_text_block(&mut cols[0], "思考过程", "reasoning_content · 实时流式", VIOLET, VIOLET_SOFT, VIOLET_SOFT_BORDER, &reasoning_text, block_h, "ai_live_reasoning", true);
                        l_text_block(&mut cols[1], "回答内容", if l.status == "error" { "调用失败" } else { "最终输出（答题为 JSON，MySQL 为方案 JSON）" }, if l.status == "error" { RED } else { GREEN }, Color32::from_rgb(247, 250, 248), GREEN_SOFT_BORDER, &answer_text, block_h, "ai_live_content", true);
                    });
                }
            }
        });
    }

    /// Tab 2: sites on the left, then a settings card followed by API Key and model cards.
    /// Section cards keep the page structured at any width; no bare columns stretched apart.
    fn render_ai_manage(&mut self, ui: &mut egui::Ui, ai_cfg: &AiConfig) {
        l_panel(18.0).show(ui, |ui| {
            ui.set_min_width(ui.available_width());
            ui.horizontal(|ui| {
                ui.label(RichText::new("站点与模型").size(15.2).strong().color(TEXT));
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
            ui.add_space(12.0);

            if ai_cfg.sites.is_empty() && !self.ai_creating_site {
                l_empty_state(ui, "＋", "还没有 AI 站点", "点击右上角「新建站点」，填写接口地址并保存后，再添加 API Key 与模型。", ACCENT);
                return;
            }

            let editing_existing = !self.ai_creating_site && ai_cfg.sites.iter().any(|s| s.id == self.ai_site_sel);
            let site = ai_cfg.sites.iter().find(|s| s.id == self.ai_site_sel).cloned();

            if !(self.ai_creating_site || editing_existing) {
                l_split(ui, 236.0, 16.0, |left, right| {
                    l_section(14.0).show(left, |ui| {
                        self.ai_render_site_list(ui, ai_cfg);
                    });
                    l_empty_state(right, "☝", "选择左侧站点开始编辑", "也可以点击右上角「新建站点」。", ACCENT);
                });
                return;
            }

            l_split(ui, 236.0, 16.0, |left, right| {
                l_section(14.0).show(left, |ui| {
                    self.ai_render_site_list(ui, ai_cfg);
                });
                self.ai_render_settings(right, ai_cfg, site.as_ref());
                if let Some(s) = site.as_ref() {
                    right.add_space(12.0);
                    if right.available_width() >= 640.0 {
                        l_columns(right, 2, |cols| {
                            self.ai_render_keys(&mut cols[0], s);
                            self.ai_render_models(&mut cols[1], s);
                        });
                    } else {
                        self.ai_render_keys(right, s);
                        right.add_space(12.0);
                        self.ai_render_models(right, s);
                    }
                }
            });

            if !self.ai_manage_msg.is_empty() {
                ui.add_space(8.0);
                ui.add(egui::Label::new(RichText::new(&self.ai_manage_msg).size(12.0).color(ACCENT_LIGHT)).wrap());
            }
        });
    }

    fn ai_render_site_list(&mut self, ui: &mut egui::Ui, ai_cfg: &AiConfig) {
        ui.horizontal(|ui| {
            ui.label(RichText::new("站点列表").size(12.0).strong().color(MUTED));
            ui.with_layout(Layout::right_to_left(Align::Center), |ui| {
                ui.label(RichText::new(format!("{}", ai_cfg.sites.len())).size(11.0).color(FAINT));
            });
        });
        ui.add_space(8.0);
        for site in &ai_cfg.sites {
            let selected = self.ai_site_sel == site.id;
            let is_active = ai_cfg.active_site == site.id;
            let (rect, resp) = ui.allocate_exact_size(egui::vec2(ui.available_width(), 58.0), Sense::click());
            let resp = resp.on_hover_cursor(egui::CursorIcon::PointingHand);
            let bg = if selected { ACCENT_SOFT } else if resp.hovered() { Color32::WHITE } else { Color32::from_rgb(244, 246, 250) };
            ui.painter().rect_filled(rect, egui::Rounding::same(10.0), bg);
            ui.painter().rect_stroke(rect, egui::Rounding::same(10.0), Stroke::new(if selected { 1.2_f32 } else { 1.0_f32 }, if selected { ACCENT } else { BORDER }));
            let dot_color = if is_active { ACCENT } else { Color32::from_rgb(196, 203, 214) };
            ui.painter().circle_filled(egui::pos2(rect.left() + 16.0, rect.top() + 19.0), 3.6, dot_color);
            let name = fit_text_width(ui, &site.name, 12.8, (rect.width() - 52.0).max(40.0));
            ui.painter().text(egui::pos2(rect.left() + 26.0, rect.top() + 19.0), Align2::LEFT_CENTER, name, FontId::new(12.8_f32, FontFamily::Proportional), if selected { ACCENT_LIGHT } else { TEXT });
            let sub = format!("{}{}", ai_provider_label(&site.provider), if site.default_model.is_empty() { String::new() } else { format!(" · {}", site.default_model) });
            let sub = fit_text_width(ui, &sub, 11.0, (rect.width() - 20.0).max(40.0));
            ui.painter().text(egui::pos2(rect.left() + 10.0, rect.top() + 41.0), Align2::LEFT_CENTER, sub, FontId::new(11.0_f32, FontFamily::Proportional), MUTED);
            if is_active {
                ui.painter().text(egui::pos2(rect.right() - 10.0, rect.top() + 19.0), Align2::RIGHT_CENTER, "当前", FontId::new(10.6_f32, FontFamily::Proportional), ACCENT);
            }
            if resp.clicked() {
                self.ai_creating_site = false;
                self.ai_site_sel = site.id.clone();
                self.populate_site_form(true);
                self.ai_manage_msg.clear();
            }
            ui.add_space(6.0);
        }
        if self.ai_creating_site {
            egui::Frame::none()
                .fill(BLUE_SOFT)
                .rounding(egui::Rounding::same(10.0))
                .inner_margin(egui::Margin::symmetric(12.0, 10.0))
                .stroke(Stroke::new(1.0_f32, BLUE_SOFT_BORDER))
                .show(ui, |ui| {
                    ui.set_min_width(ui.available_width());
                    ui.label(RichText::new("新站点 · 编辑中").size(12.0).strong().color(ACCENT_LIGHT));
                    ui.add_space(2.0);
                    ui.label(RichText::new("保存后再添加 Key 与模型").size(10.9).color(TEXT_SOFT));
                });
        }
    }

    fn ai_render_settings(&mut self, ui: &mut egui::Ui, ai_cfg: &AiConfig, site: Option<&AiSite>) {
        let is_active_site = site.map(|s| s.id == ai_cfg.active_site).unwrap_or(false);
        l_section(14.0).show(ui, |ui| {
            ui.set_min_width(ui.available_width());
            ui.horizontal_wrapped(|ui| {
                ui.label(RichText::new("站点设置").size(13.2).strong().color(TEXT));
                if self.ai_creating_site {
                    chip(ui, "未保存", AMBER);
                } else if is_active_site {
                    chip(ui, "当前启用站点", GREEN);
                }
                if !self.ai_creating_site && ai_cfg.sites.len() > 1 {
                    ui.with_layout(Layout::right_to_left(Align::Center), |ui| {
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
                    });
                }
            });
            ui.add_space(10.0);

            let w = ui.available_width();
            if w >= 1180.0 {
                // Wide: name / provider / endpoint share one row so the settings card stays short.
                let name_w = 280.0;
                let url_w = (w - name_w - 200.0 - 36.0 - 40.0).clamp(300.0, 640.0);
                ui.horizontal_top(|ui| {
                    ui.vertical(|ui| {
                        ui.label(RichText::new("站点名称").size(11.8).color(MUTED));
                        ui.add_space(4.0);
                        ui.add(ai_edit_style(egui::TextEdit::singleline(&mut self.ai_site_name)).hint_text("例如 DeepSeek 官方 / 备用中转").desired_width(name_w));
                    });
                    ui.add_space(18.0);
                    ui.vertical(|ui| {
                        ui.label(RichText::new("服务商").size(11.8).color(MUTED));
                        ui.add_space(4.0);
                        egui::ComboBox::from_id_source("ai_site_provider_cb")
                            .selected_text(RichText::new(ai_provider_label(&self.ai_site_provider)).color(TEXT))
                            .width(200.0)
                            .show_ui(ui, |ui| {
                                ui.selectable_value(&mut self.ai_site_provider, "deepseek".to_string(), "DeepSeek");
                                ui.selectable_value(&mut self.ai_site_provider, "openai".to_string(), "OpenAI");
                                ui.selectable_value(&mut self.ai_site_provider, "ollama".to_string(), "Ollama 本地");
                                ui.selectable_value(&mut self.ai_site_provider, "custom".to_string(), "OpenAI 兼容 / 自定义");
                            });
                    });
                    ui.add_space(18.0);
                    ui.vertical(|ui| {
                        ui.label(RichText::new("接口地址").size(11.8).color(MUTED));
                        ui.add_space(4.0);
                        ui.add(ai_edit_style(egui::TextEdit::singleline(&mut self.ai_site_base_url)).hint_text("https://api.deepseek.com/v1").desired_width(url_w));
                    });
                });
            } else if w >= 560.0 {
                ui.horizontal_top(|ui| {
                    ui.vertical(|ui| {
                        ui.label(RichText::new("站点名称").size(11.8).color(MUTED));
                        ui.add_space(4.0);
                        ui.add(ai_edit_style(egui::TextEdit::singleline(&mut self.ai_site_name)).hint_text("例如 DeepSeek 官方 / 备用中转").desired_width(((w - 20.0) * 0.5).clamp(180.0, 320.0)));
                    });
                    ui.add_space(20.0);
                    ui.vertical(|ui| {
                        ui.label(RichText::new("服务商").size(11.8).color(MUTED));
                        ui.add_space(4.0);
                        egui::ComboBox::from_id_source("ai_site_provider_cb")
                            .selected_text(RichText::new(ai_provider_label(&self.ai_site_provider)).color(TEXT))
                            .width(220.0)
                            .show_ui(ui, |ui| {
                                ui.selectable_value(&mut self.ai_site_provider, "deepseek".to_string(), "DeepSeek");
                                ui.selectable_value(&mut self.ai_site_provider, "openai".to_string(), "OpenAI");
                                ui.selectable_value(&mut self.ai_site_provider, "ollama".to_string(), "Ollama 本地");
                                ui.selectable_value(&mut self.ai_site_provider, "custom".to_string(), "OpenAI 兼容 / 自定义");
                            });
                    });
                });
                ui.add_space(10.0);
                ui.label(RichText::new("接口地址").size(11.8).color(MUTED));
                ui.add_space(4.0);
                ui.add(ai_edit_style(egui::TextEdit::singleline(&mut self.ai_site_base_url)).hint_text("https://api.deepseek.com/v1").desired_width(w.min(620.0)));
            } else {
                ui.label(RichText::new("站点名称").size(11.8).color(MUTED));
                ui.add_space(4.0);
                ui.add(ai_edit_style(egui::TextEdit::singleline(&mut self.ai_site_name)).hint_text("例如 DeepSeek 官方 / 备用中转").desired_width(w));
                ui.add_space(8.0);
                ui.label(RichText::new("服务商").size(11.8).color(MUTED));
                ui.add_space(4.0);
                egui::ComboBox::from_id_source("ai_site_provider_cb")
                    .selected_text(RichText::new(ai_provider_label(&self.ai_site_provider)).color(TEXT))
                    .width(w.min(260.0))
                    .show_ui(ui, |ui| {
                        ui.selectable_value(&mut self.ai_site_provider, "deepseek".to_string(), "DeepSeek");
                        ui.selectable_value(&mut self.ai_site_provider, "openai".to_string(), "OpenAI");
                        ui.selectable_value(&mut self.ai_site_provider, "ollama".to_string(), "Ollama 本地");
                        ui.selectable_value(&mut self.ai_site_provider, "custom".to_string(), "OpenAI 兼容 / 自定义");
                    });
                ui.add_space(8.0);
                ui.label(RichText::new("接口地址").size(11.8).color(MUTED));
                ui.add_space(4.0);
                ui.add(ai_edit_style(egui::TextEdit::singleline(&mut self.ai_site_base_url)).hint_text("https://api.deepseek.com/v1").desired_width(w));
            }
            ui.add_space(10.0);
            ui.horizontal_wrapped(|ui| {
                ui.label(RichText::new("温度").size(11.8).color(MUTED));
                ui.add(egui::DragValue::new(&mut self.ai_site_temperature).range(0.0..=2.0).speed(0.05));
                ui.add_space(10.0);
                ui.label(RichText::new("超时").size(11.8).color(MUTED));
                ui.add(egui::DragValue::new(&mut self.ai_site_timeout).range(5.0..=600.0).speed(1.0));
                ui.label(RichText::new("秒").size(11.2).color(FAINT));
                ui.add_space(12.0);
                l_checkbox(ui, &mut self.ai_site_stream, "流式输出（显示思考过程）");
            });
            ui.add_space(12.0);
            ui.horizontal_wrapped(|ui| {
                if l_primary_btn(ui, if self.ai_creating_site { "保存新站点" } else { "保存站点设置" }, ACCENT, 124.0).clicked() {
                    let mut site_json = json!({
                        "name": self.ai_site_name.trim(),
                        "provider": self.ai_site_provider,
                        "base_url": self.ai_site_base_url.trim(),
                        "temperature": self.ai_site_temperature,
                        "timeout": self.ai_site_timeout,
                        "stream": self.ai_site_stream,
                    });
                    if !self.ai_creating_site {
                        site_json["id"] = json!(self.ai_site_sel);
                    }
                    self.ai_manage_msg.clear();
                    self.send("ai_site_save", json!({"site": site_json}), Pending::AiSiteSave);
                }
                if !self.ai_creating_site {
                    if !is_active_site && l_secondary_btn(ui, "设为当前站点", 112.0).clicked() {
                        self.send("ai_site_activate", json!({"site_id": self.ai_site_sel}), Pending::AiSiteActivate);
                    }
                    if l_secondary_btn(ui, "测试连接", 86.0).clicked() {
                        self.ai_test_site_id = self.ai_site_sel.clone();
                        self.test_ai();
                    }
                } else if l_secondary_btn(ui, "取消新建", 86.0).clicked() {
                    self.ai_creating_site = false;
                    self.ai_site_sel = ai_cfg.active_site.clone();
                    self.ai_site_loaded.clear();
                    self.populate_site_form(true);
                }
            });
            if let Some(result) = &self.ai_test.clone() {
                if self.ai_test_site_id == self.ai_site_sel || self.ai_test_site_id == ai_cfg.active_site {
                    ui.add_space(8.0);
                    if result["ok"].as_bool().unwrap_or(false) {
                        tinted_frame(GREEN_SOFT, GREEN_SOFT_BORDER).show(ui, |ui| {
                            ui.set_min_width(ui.available_width());
                            ui.add(egui::Label::new(RichText::new(format!("连接成功 · {} · {} ms · {} tokens · 首 token {} · 回复：{}", result["model"].as_str().unwrap_or(""), result["latency_ms"], result["total_tokens"].as_u64().unwrap_or(0), result["first_token_ms"].as_u64().map(fmt_ms).unwrap_or_else(|| "—".into()), result["reply"].as_str().unwrap_or(""))).size(12.0).color(GREEN)).wrap());
                        });
                    } else {
                        tinted_frame(RED_SOFT, RED_SOFT_BORDER).show(ui, |ui| {
                            ui.set_min_width(ui.available_width());
                            ui.add(egui::Label::new(RichText::new(format!("连接失败：{}", result["error"].as_str().unwrap_or("未知错误"))).size(12.0).color(RED)).wrap());
                        });
                    }
                }
            }
        });
    }

    fn ai_render_keys(&mut self, ui: &mut egui::Ui, site: &AiSite) {
        l_section(14.0).show(ui, |ui| {
            ui.set_min_width(ui.available_width());
            ui.horizontal(|ui| {
                ui.label(RichText::new("API Key").size(13.2).strong().color(CYAN));
                ui.label(RichText::new(format!("{} 个 · 仅保存在本机", site.keys.len())).size(11.0).color(FAINT));
            });
            ui.add_space(6.0);
            for k in &site.keys {
                let active_key = site.active_key == k.id || (site.active_key.is_empty() && site.keys.first().map(|x| x.id == k.id).unwrap_or(false));
                egui::Frame::none()
                    .fill(if active_key { CYAN_SOFT } else { Color32::WHITE })
                    .rounding(egui::Rounding::same(9.0))
                    .inner_margin(egui::Margin::symmetric(12.0, 8.0))
                    .stroke(Stroke::new(1.0_f32, if active_key { CYAN_SOFT_BORDER } else { BORDER }))
                    .show(ui, |ui| {
                        ui.set_min_width(ui.available_width());
                        ui.horizontal(|ui| {
                            let name = fit_text_width(ui, &k.name, 12.6, (ui.available_width() - 64.0).max(40.0));
                            ui.label(RichText::new(name).size(12.6).strong().color(TEXT));
                            ui.with_layout(Layout::right_to_left(Align::Center), |ui| {
                                if active_key {
                                    chip(ui, "使用中", GREEN);
                                }
                            });
                        });
                        ui.add_space(4.0);
                        ui.horizontal(|ui| {
                            let hint = if k.api_key_set { format!("已保存 {}", k.api_key_hint) } else { "未设置密钥".into() };
                            let avail = (ui.available_width() - 96.0).max(40.0);
                            let hint = fit_text_width(ui, &hint, 11.2, avail);
                            ui.label(RichText::new(hint).size(11.2).color(if k.api_key_set { MUTED } else { AMBER }));
                            ui.with_layout(Layout::right_to_left(Align::Center), |ui| {
                                if site.keys.len() > 1 {
                                    if l_tiny_btn(ui, "删除", true).clicked() {
                                        self.send("ai_key_delete", json!({"site_id": site.id, "key_id": k.id}), Pending::AiKeyDelete);
                                    }
                                }
                                if !active_key && l_tiny_btn(ui, "启用", true).clicked() {
                                    self.send("ai_key_activate", json!({"site_id": site.id, "key_id": k.id}), Pending::AiKeyActivate);
                                }
                            });
                        });
                    });
                ui.add_space(4.0);
            }
            ui.add_space(0.0);
            let key_w = (ui.available_width() - 84.0).clamp(90.0, 300.0);
            ui.horizontal(|ui| {
                ui.add(ai_edit_style(egui::TextEdit::singleline(&mut self.ai_new_key_name)).hint_text("名称").desired_width(78.0));
                ui.add(ai_edit_style(egui::TextEdit::singleline(&mut self.ai_new_key_value)).password(true).hint_text("sk-… 新 API Key").desired_width(key_w));
            });
            ui.add_space(4.0);
            ui.horizontal_wrapped(|ui| {
                if l_secondary_btn(ui, "添加 Key", 78.0).clicked() {
                    if self.ai_new_key_value.trim().is_empty() {
                        self.ai_manage_msg = "API Key 不能为空".into();
                    } else {
                        self.send("ai_key_add", json!({"site_id": site.id, "name": self.ai_new_key_name.trim(), "key": self.ai_new_key_value.trim()}), Pending::AiKeyAdd);
                    }
                }
                ui.label(RichText::new("只写入本机配置，界面仅显示掩码").size(10.9).color(FAINT));
            });
        });
    }

    fn ai_render_models(&mut self, ui: &mut egui::Ui, site: &AiSite) {
        l_section(14.0).show(ui, |ui| {
            ui.set_min_width(ui.available_width());
            ui.horizontal_wrapped(|ui| {
                ui.label(RichText::new("模型").size(13.2).strong().color(VIOLET));
                ui.label(RichText::new(format!("{} 个 · 单价可选", site.models.len())).size(11.0).color(FAINT));
                ui.with_layout(Layout::right_to_left(Align::Center), |ui| {
                    if l_tiny_btn(ui, if self.ai_models_fetching { "获取中…" } else { "获取模型列表" }, true).clicked() {
                        self.ai_models_fetching = true;
                        self.ai_models_fetch_msg.clear();
                        self.send("ai_models_fetch", json!({"site_id": site.id}), Pending::AiModelsFetch);
                    }
                });
            });
            if !self.ai_models_fetch_msg.is_empty() {
                ui.add_space(4.0);
                ui.add(egui::Label::new(RichText::new(&self.ai_models_fetch_msg).size(11.4).color(CYAN)).wrap());
            }
            ui.add_space(6.0);
            egui::ScrollArea::vertical().id_source("ai_models_scroll").max_height(230.0).show(ui, |ui| {
                if site.models.is_empty() {
                    ui.label(RichText::new("还没有模型。点击「获取模型列表」或手动添加。").size(11.8).color(MUTED));
                }
                for m in &site.models {
                    let active_model = site.default_model == m.id;
                    egui::Frame::none()
                        .fill(if active_model { VIOLET_SOFT } else { Color32::WHITE })
                        .rounding(egui::Rounding::same(9.0))
                        .inner_margin(egui::Margin::symmetric(12.0, 7.0))
                        .stroke(Stroke::new(1.0_f32, if active_model { VIOLET_SOFT_BORDER } else { BORDER }))
                        .show(ui, |ui| {
                            ui.set_min_width(ui.available_width());
                            ui.horizontal(|ui| {
                                let reserve = if active_model { 56.0 } else { 116.0 };
                                let idw = (ui.available_width() - reserve).max(50.0);
                                let id = fit_text_width(ui, &m.id, 12.4, idw);
                                ui.label(RichText::new(id).size(12.4).strong().color(TEXT));
                                ui.with_layout(Layout::right_to_left(Align::Center), |ui| {
                                    if l_tiny_btn(ui, "删除", true).clicked() {
                                        self.send("ai_model_delete", json!({"site_id": site.id, "model_id": m.id}), Pending::AiModelDelete);
                                    }
                                    if active_model {
                                        chip(ui, "默认", GREEN);
                                    } else if l_tiny_btn(ui, "设为默认", true).clicked() {
                                        self.send("ai_model_activate", json!({"site_id": site.id, "model_id": m.id}), Pending::AiModelActivate);
                                    }
                                });
                            });
                            ui.add_space(2.0);
                            let price = if m.price_in > 0.0 || m.price_out > 0.0 { format!("输入 {} / 输出 {} / 百万 token", m.price_in, m.price_out) } else { "未设置单价".into() };
                            ui.add(egui::Label::new(RichText::new(price).size(10.9).color(FAINT)).wrap());
                        });
                    ui.add_space(4.0);
                }
            });
            ui.add_space(2.0);
            ui.horizontal_wrapped(|ui| {
                ui.add(ai_edit_style(egui::TextEdit::singleline(&mut self.ai_new_model_id)).hint_text("模型 ID，如 deepseek-chat").desired_width(160.0));
                ui.add(ai_edit_style(egui::TextEdit::singleline(&mut self.ai_new_model_price_in)).hint_text("输入单价").desired_width(66.0));
                ui.add(ai_edit_style(egui::TextEdit::singleline(&mut self.ai_new_model_price_out)).hint_text("输出单价").desired_width(66.0));
            });
            ui.add_space(4.0);
            ui.horizontal_wrapped(|ui| {
                if l_secondary_btn(ui, "添加 / 更新", 86.0).clicked() {
                    if self.ai_new_model_id.trim().is_empty() {
                        self.ai_manage_msg = "模型 ID 不能为空".into();
                    } else {
                        let pin: f64 = self.ai_new_model_price_in.trim().parse().unwrap_or(0.0);
                        let pout: f64 = self.ai_new_model_price_out.trim().parse().unwrap_or(0.0);
                        self.send("ai_model_add", json!({"site_id": site.id, "model_id": self.ai_new_model_id.trim(), "name": self.ai_new_model_name.trim(), "price_in": pin, "price_out": pout}), Pending::AiModelAdd);
                    }
                }
                ui.label(RichText::new("每百万 token，0 表示不估算").size(10.9).color(FAINT));
            });
        });
    }

    /// Tab 3: master-detail call history filling the window.
    fn render_ai_history(&mut self, ui: &mut egui::Ui, calls: &[AiCallRecord], detail: &Option<AiCallRecord>, selected: &Option<String>) {
        let body_h = (ui.available_height() - 2.0).max(180.0);
        l_panel(16.0).show(ui, |ui| {
            ui.set_min_width(ui.available_width());
            ui.set_min_height((body_h - 32.0).max(120.0));

            ui.horizontal(|ui| {
                ui.label(RichText::new("调用历史").size(15.2).strong().color(TEXT));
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
                    if self.ai_calls_loading {
                        ui.label(RichText::new("正在刷新…").size(11.4).color(FAINT));
                    }
                });
            });
            ui.add_space(8.0);
            ui.horizontal_wrapped(|ui| {
                let current = if self.ai_purpose_filter.is_empty() { "all" } else { self.ai_purpose_filter.as_str() };
                if let Some(key) = l_segmented(ui, "ai_purpose_filter", &[("all", "全部"), ("choice", "自动答题"), ("mysql", "MySQL 解析"), ("test", "连接测试")], current) {
                    self.ai_purpose_filter = key.clone();
                    self.ai_calls_loading = true;
                    let purpose = if key == "all" { String::new() } else { key };
                    self.send("ai_calls", json!({"limit": 80, "offset": 0, "purpose": purpose}), Pending::AiCalls);
                }
            });
            ui.add_space(10.0);

            if calls.is_empty() {
                l_empty_state(ui, "史", "暂无调用记录", "每次 AI 自动答题、MySQL 解析与连接测试都会保存在这里，可点击记录查看完整思考过程与回答。", CYAN);
                return;
            }

            let list_h = (body_h - 32.0 - 34.0 - 8.0 - 34.0 - 8.0 - 10.0 - 4.0).max(110.0);

            l_split(ui, 322.0, 14.0, |left, right| {
                // ---------------------------------------------- list
                egui::ScrollArea::vertical().id_source("ai_history_scroll").auto_shrink([false, false]).max_height(list_h).show(left, |ui| {
                    for c in calls {
                        let is_sel = selected.as_deref() == Some(c.call_id.as_str());
                        let ok = c.status == "ok";
                        let bg = if is_sel { ACCENT_SOFT } else { Color32::from_rgb(250, 251, 253) };
                        let border = if is_sel { Color32::from_rgb(190, 204, 255) } else { BORDER };
                        let row = egui::Frame::none()
                            .fill(bg)
                            .rounding(egui::Rounding::same(10.0))
                            .inner_margin(egui::Margin::symmetric(12.0, 8.0))
                            .stroke(Stroke::new(1.0_f32, border))
                            .show(ui, |ui| {
                                ui.set_min_width(ui.available_width());
                                ui.horizontal(|ui| {
                                    let (dot, _) = ui.allocate_exact_size(egui::vec2(9.0, 14.0), Sense::hover());
                                    ui.painter().circle_filled(dot.center(), 3.6, if ok { GREEN } else { RED });
                                    ui.label(RichText::new(ai_clock(&c.started_at)).size(11.2).color(MUTED));
                                    chip(ui, ai_purpose_label(&c.purpose), ai_purpose_color(&c.purpose));
                                    ui.with_layout(Layout::right_to_left(Align::Center), |ui| {
                                        ui.label(RichText::new(fmt_ms(c.latency_ms)).size(11.2).color(MUTED));
                                    });
                                });
                                ui.add_space(2.0);
                                let mut meta = format!("{} · {} tokens", if c.model.is_empty() { "—" } else { &c.model }, fmt_tokens(c.total_tokens));
                                if c.reasoning_chars > 0 {
                                    meta.push_str(&format!(" · 思考 {} 字", c.reasoning_chars));
                                }
                                if c.cost > 0.0 {
                                    meta.push_str(&format!(" · ≈{}", fmt_cost(c.cost)));
                                }
                                ui.add(egui::Label::new(RichText::new(meta).size(11.0).color(MUTED)).wrap());
                                if !ok {
                                    ui.add(egui::Label::new(RichText::new(format!("错误：{}", truncate_chars(&c.error, 60))).size(11.0).color(RED)).wrap());
                                }
                            })
                            .response
                            .interact(Sense::click())
                            .on_hover_cursor(egui::CursorIcon::PointingHand);
                        if row.clicked() {
                            self.ai_selected_call = Some(c.call_id.clone());
                            self.ai_call_detail = None;
                            self.ai_detail_loading = true;
                            self.send("ai_call_detail", json!({"call_id": c.call_id}), Pending::AiCallDetail);
                        }
                        ui.add_space(4.0);
                    }
                });

                // ---------------------------------------------- detail
                if self.ai_detail_loading {
                    right.label(RichText::new("正在加载调用详情…").size(12.0).color(MUTED));
                } else if let Some(d) = detail {
                    egui::ScrollArea::vertical().id_source("ai_detail_scroll").auto_shrink([false, false]).max_height(list_h).show(right, |ui| {
                        ui.horizontal_wrapped(|ui| {
                            ui.label(RichText::new("调用详情").size(14.0).strong().color(TEXT));
                            chip(ui, ai_purpose_label(&d.purpose), ai_purpose_color(&d.purpose));
                            if d.reasoning_text.is_empty() && d.content_text.is_empty() {
                                chip(ui, "无正文", FAINT);
                            }
                        });
                        ui.add_space(4.0);
                        ui.add(egui::Label::new(RichText::new(format!("{} · {}", d.call_id, if d.site_name.is_empty() { "默认站点" } else { &d.site_name })).size(11.2).color(FAINT)).wrap());
                        ui.add_space(6.0);
                        l_inset().show(ui, |ui| {
                            ui.set_min_width(ui.available_width());
                            ui.horizontal_wrapped(|ui| {
                                ui.label(RichText::new(format!("开始 {} · 耗时 {} · 首 token {}", ai_clock(&d.started_at), fmt_ms(d.latency_ms), d.first_token_ms.map(fmt_ms).unwrap_or_else(|| "—".into()))).size(11.4).color(MUTED));
                                ui.label(RichText::new(format!("token：输入 {} / 输出 {} / 思考 {} / 合计 {}{}", d.prompt_tokens, d.completion_tokens, d.reasoning_tokens, d.total_tokens, if d.usage_estimated { "（估算）" } else { "" })).size(11.4).color(MUTED));
                                if d.cost > 0.0 {
                                    ui.label(RichText::new(format!("估算费用 {}", fmt_cost(d.cost))).size(11.4).color(AMBER));
                                }
                            });
                            if !d.request_preview.is_empty() {
                                ui.add_space(3.0);
                                ui.add(egui::Label::new(RichText::new(format!("题目 / 请求：{}", truncate_chars(&d.request_preview, 200))).size(11.4).color(TEXT_SOFT)).wrap());
                            }
                            if !d.error.is_empty() {
                                ui.add_space(3.0);
                                ui.add(egui::Label::new(RichText::new(format!("错误：{}", d.error)).size(11.6).color(RED)).wrap());
                            }
                        });
                        ui.add_space(10.0);
                        l_text_block_plain(ui, "思考过程", "reasoning_content", VIOLET, VIOLET_SOFT, VIOLET_SOFT_BORDER, if d.reasoning_text.is_empty() { "（本次调用没有保存思考内容）" } else { &d.reasoning_text });
                        ui.add_space(10.0);
                        l_text_block_plain(ui, "回答内容", "最终输出", GREEN, Color32::from_rgb(247, 250, 248), GREEN_SOFT_BORDER, if d.content_text.is_empty() { "（本次调用没有保存回答内容）" } else { &d.content_text });
                    });
                } else {
                    l_empty_state(right, "细", "选择一条调用记录", "点击左侧任意一条记录，查看完整的思考过程、回答内容与 token 明细。", CYAN);
                }
            });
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
