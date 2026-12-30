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
